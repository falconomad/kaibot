"""M38 B3 part 2 (#1907, decision 31 section 4): the engine reads the run's profile at the session open.

- A run without a profile is never asked about one (`kb_engine_run_profile` is not called): today's session exactly.
- The profile version in force AT THE OPEN is read (point-in-time: `p_as_of` is the session's open).
- Unreadable (the call fails, a malformed answer, or no version in force for a run that names a profile): the session
  start fails and is tried again (buys wait), never run on a guess.
- A Custom book relaxed past the hard ceilings: on paper it runs, `session_start` lists the relaxed fields and the
  nets off (newly off against the previous session: `nets_off_new`); on a broker that is not provably paper the
  session is refused (entries off: a `config` halt row), and the book falls back to the level's.
- A net switched on again is named in the next session's `session_start` (`nets_on_again`). (The save itself is the
  server's `safety_net_off` / `safety_net_on` rows in `kaibot.run_profile_event`, migration 0103.)
- Kaibo default / Guided: `session_start` names the profile, nothing relaxed, nothing off.
"""

from __future__ import annotations

from datetime import datetime

import pytest
from test_m10_book_loop import LiveAccount

from kaibot.engine import run_profile as rp
from kaibot.engine.config import PAPER_TRADING_URL
from kaibot.strategies import registry


def _answer(run_id, kind="custom", version=1, settings=None, nets_off=(), level="balanced"):
    s = dict(settings or {})
    return {"run_id": run_id, "profile_id": 7, "kind": kind, "version": version, "settings": s,
            "effective": {"level": level, **s}, "nets_off": list(nets_off), "market_filter_off": False}


class _Store:
    def __init__(self, answer=None, fail=None):
        self.calls, self.answer, self.fail = [], answer, fail

    def rpc_public(self, fn, args):
        self.calls.append((fn, args))
        if self.fail:
            raise self.fail
        return self.answer


# ------------------------------------------------------------------ the reader alone


def test_a_run_without_a_profile_is_never_asked():
    st = _Store()
    assert rp.read(st, {"id": 3, "profile_id": None}, datetime(2026, 8, 3, 13, 30)) is None
    assert rp.read(st, {"id": 3}, datetime(2026, 8, 3, 13, 30)) is None
    assert st.calls == []


def test_the_version_in_force_at_the_open_is_asked_for():
    st = _Store(_answer(3, settings={"max_name_pct": 12}))
    t = datetime.fromisoformat("2026-08-03T13:30:00+00:00")
    p = rp.read(st, {"id": 3, "profile_id": 7}, t)
    assert st.calls == [("kb_engine_run_profile", {"p_run": 3, "p_as_of": t.isoformat()})]
    assert p.kind == "custom" and p.version == 1 and p.book_settings() == {"max_name_pct": 12}


@pytest.mark.parametrize("answer", [None, [], [None], {"kind": "custom"}, {**_answer(3), "kind": "bold"},
                                    {**_answer(3), "run_id": 4}, {**_answer(3), "nets_off": "max_name_pct"},
                                    {**_answer(3), "settings": [1]}])
def test_an_unreadable_profile_fails_closed(answer):
    with pytest.raises(rp.ProfileUnreadable):
        rp.read(_Store(answer), {"id": 3, "profile_id": 7}, datetime(2026, 8, 3))


def test_a_failed_call_fails_closed():
    with pytest.raises(rp.ProfileUnreadable, match="ConnectionError"):
        rp.read(_Store(fail=ConnectionError("down")), {"id": 3, "profile_id": 7}, datetime(2026, 8, 3))


def test_only_custom_has_book_settings_and_only_read_nets_count():
    g = rp.parse(_answer(3, kind="guided", settings={"level": "aggressive"}), 3)
    assert g.book_settings() is None and g.nets_in_force() == ()
    c = rp.parse(_answer(3, settings={"max_name_pct": None, "net_failsafe_stops": False, "rule": "trend_momentum"},
                         nets_off=("max_name_pct", "net_failsafe_stops")), 3)
    assert c.book_settings() == {"max_name_pct": None}  # the rule and the nets are not book numbers
    assert c.nets_in_force() == ("max_name_pct",)
    assert c.not_read() == ("net_failsafe_stops",)  # saved off, not honoured yet (#1908): never reported as off


# ------------------------------------------------------------------ the engine at the session open


def _account(tmp_path, monkeypatch, answer=None, base=PAPER_TRADING_URL, fail=None, **kw):
    a = LiveAccount(tmp_path, monkeypatch, **kw)
    a.broker.base = base
    # the drills' broker is a SimBroker (paper by definition): here it is judged by its base URL alone, as the
    # Alpaca adapter is
    from kaibot.engine import profile_limits

    monkeypatch.setattr(profile_limits, "broker_is_paper", lambda b: getattr(b, "base", None) == PAPER_TRADING_URL)
    a.eng.run["profile_id"] = 7
    # the harness's levels list no rule (its rule is handed straight to the daily path): the session's book rule
    a.eng.live_strategies = lambda: (registry.get("trend_momentum"),)
    real = a.store.rpc
    a.rpc_calls = []
    a.answer = answer
    a.fail = fail

    def rpc(fn, args):
        if fn == "kb_engine_run_profile":
            a.rpc_calls.append(args)
            if a.fail:
                raise a.fail
            return a.answer(args) if callable(a.answer) else a.answer
        return real(fn, args)

    a.store.rpc = rpc
    return a


def _ev(a, kind):
    return [e["payload"] for e in a.store.tables.get("event", []) if e["type"] == kind]


def _halts(a):
    return [h for h in a.store.tables.get("halt", []) if h["kind"] == "config"]


def test_no_profile_no_call_and_session_start_unchanged(tmp_path, monkeypatch):
    a = LiveAccount(tmp_path, monkeypatch)
    calls = []
    real = a.store.rpc
    a.store.rpc = lambda fn, args: calls.append(fn) or real(fn, args)
    a.ticks(a.open1, 0, 2)
    (start,) = _ev(a, "session_start")
    assert "profile" not in start and "relaxed" not in start and "nets_off" not in start
    assert "kb_engine_run_profile" not in calls
    assert a.eng.profile_book() == (None, None, False)


@pytest.mark.parametrize("kind", ["default", "guided", "flexible"])
def test_profiles_one_to_three_name_the_profile_and_nothing_off(tmp_path, monkeypatch, kind):
    a = _account(tmp_path, monkeypatch)
    a.answer = _answer(a.rid, kind=kind)
    a.ticks(a.open1, 0, 2)
    (start,) = _ev(a, "session_start")
    assert start["profile"] == {"id": 7, "kind": kind, "version": 1}
    assert start["relaxed"] == [] and start["nets_off"] == []
    assert a.rpc_calls[0]["p_as_of"] == a.eng.day.open_utc.isoformat()  # point-in-time: the session's open
    assert start["nets_off_new"] == [] and not _halts(a)
    assert a.eng.profile_book() == (None, None, False)  # the level's book exactly


def test_custom_relaxed_on_paper_runs_and_says_what_is_off(tmp_path, monkeypatch):
    a = _account(tmp_path, monkeypatch)
    a.answer = _answer(a.rid, settings={"max_name_pct": None, "net_failsafe_stops": False},
                       nets_off=("max_name_pct", "net_failsafe_stops"))
    a.ticks(a.open1, 0, 2)
    (start,) = _ev(a, "session_start")
    assert start["profile"]["kind"] == "custom"
    assert "max_name_pct" in start["relaxed"]
    assert start["nets_off"] == ["max_name_pct"] and start["nets_off_not_read"] == ["net_failsafe_stops"]
    assert start["nets_off_new"] == ["max_name_pct"] and start["nets_on_again"] == []
    assert not _halts(a) and a.eng.day.refused is None
    key, custom, paper = a.eng.profile_book()
    assert key == (7, 1, True) and custom == {"max_name_pct": None} and paper is True


def test_custom_relaxed_is_refused_on_a_broker_that_is_not_provably_paper(tmp_path, monkeypatch):
    a = _account(tmp_path, monkeypatch, base="https://broker.example.invalid")
    a.answer = _answer(a.rid, settings={"max_name_pct": None}, nets_off=("max_name_pct",))
    a.ticks(a.open1, 0, 2)
    (h,) = _halts(a)
    assert "need the paper broker" in h["reason"]
    assert a.eng.day.refused and a.eng.day.profile_refused
    assert a.eng.profile_book() == (None, None, False)  # the level's own book manages what is held
    (start,) = _ev(a, "session_start")
    assert start["profile_refused"] is True


def test_a_broker_that_does_not_say_is_not_paper(tmp_path, monkeypatch):
    a = _account(tmp_path, monkeypatch)
    del a.broker.base
    a.answer = _answer(a.rid, settings={"run_end_pct": None}, nets_off=("run_end_pct",))
    a.ticks(a.open1, 0, 2)
    assert len(_halts(a)) == 1 and a.eng.day.profile_refused


def test_custom_within_the_hard_ceilings_runs_anywhere_on_the_hard_set(tmp_path, monkeypatch):
    a = _account(tmp_path, monkeypatch, base="https://broker.example.invalid")
    a.answer = _answer(a.rid, settings={"max_name_pct": 8, "max_names": 12})
    a.ticks(a.open1, 0, 2)
    assert not _halts(a)
    (start,) = _ev(a, "session_start")
    assert start["relaxed"] == [] and start["nets_off"] == []
    assert a.eng.profile_book() == ((7, 1, False), {"max_name_pct": 8, "max_names": 12}, False)


def test_custom_numbers_out_of_range_refuse_the_session(tmp_path, monkeypatch):
    a = _account(tmp_path, monkeypatch)
    a.answer = _answer(a.rid, settings={"max_exposure_pct": None})  # not off-able: refused, never clamped
    a.ticks(a.open1, 0, 2)
    (h,) = _halts(a)
    assert "rejected" in h["reason"] and a.eng.day.profile_refused


def test_an_unreadable_profile_holds_the_start_and_it_is_tried_again(tmp_path, monkeypatch):
    a = _account(tmp_path, monkeypatch, fail=ConnectionError("supabase down"))
    a.ticks(a.open1, 0, 1, catch=True)
    assert not _ev(a, "session_start") and a.eng.day.started is False
    a.fail = None
    a.answer = _answer(a.rid, kind="guided")
    a.ticks(a.open1, 1, 3, catch=True)
    assert len(_ev(a, "session_start")) == 1 and a.eng.day.started is True


def test_a_net_on_again_is_named_at_the_next_session(tmp_path, monkeypatch):
    a = _account(tmp_path, monkeypatch)
    a.answer = _answer(a.rid, settings={"max_name_pct": None, "run_end_pct": None},
                       nets_off=("max_name_pct", "run_end_pct"))
    a.ticks(a.open1, 0, 2)
    a.after_close(a.open1)
    (s1,) = _ev(a, "session_start")
    assert s1["nets_off_new"] == ["max_name_pct", "run_end_pct"]
    a.answer = _answer(a.rid, version=2, settings={"run_end_pct": None}, nets_off=("run_end_pct",))
    a.ticks(a.open2, 0, 2)
    s2 = _ev(a, "session_start")[-1]
    assert s2["profile"]["version"] == 2 and s2["nets_off"] == ["run_end_pct"]
    assert s2["nets_on_again"] == ["max_name_pct"] and s2["nets_off_new"] == []  # run_end_pct stayed off


def test_the_daily_paths_rules_follow_the_profile_version(tmp_path, monkeypatch):
    """`for_engine`'s rules (no rules handed in): the level's book without a profile, Custom's book with one, and
    built again when the version changes."""
    from kaibot.engine import live_daily as ld
    from kaibot.risk.gate import BOOK_HARD_CEILINGS, CUSTOM_PAPER_CEILINGS

    a = _account(tmp_path, monkeypatch)
    a.answer = _answer(a.rid, settings={"max_name_pct": None}, nets_off=("max_name_pct",))
    a.ticks(a.open1, 0, 2)
    daily = ld.for_engine(a.eng, a.load)
    (r,) = daily.rules
    assert r.builder.limits.max_name_pct == 100.0 and r.builder.ceilings is CUSTOM_PAPER_CEILINGS
    a.eng.day.profile = rp.parse(_answer(a.rid, version=2, settings={"max_name_pct": 9}), a.rid)
    a.eng.day.profile_relaxed = ()
    (r2,) = daily.rules
    assert r2.builder.limits.max_name_pct == 9.0 and r2.builder.ceilings is BOOK_HARD_CEILINGS
    a.eng.day.profile = None
    (r3,) = daily.rules
    assert r3.builder.limits.max_name_pct == 15.0 and r3.builder.ceilings is None  # balanced: today's book


def test_the_real_store_asks_the_public_schema():
    """0103's function is `public.kb_engine_run_profile`; the store's own calls go to schema `kaibot`, where
    PostgREST does not find it (PGRST202): every session start of a run with a profile would have failed."""
    from kaibot.engine.store import Store

    s, seen = Store("https://x.supabase.co", "k"), []

    def call(self, method, path, params=None, body=None, **kw):
        seen.append((method, path, self.h["Accept-Profile"], self.h["Content-Profile"], body))
        return _answer(3)

    mp = pytest.MonkeyPatch()
    mp.setattr(Store, "_call", call)
    try:
        p = rp.read(s, {"id": 3, "profile_id": 7}, datetime(2026, 8, 3, 13, 30))
    finally:
        mp.undo()
    assert p.profile_id == 7
    assert seen == [("POST", "rpc/kb_engine_run_profile", "public", "public",
                     {"p_run": 3, "p_as_of": "2026-08-03T13:30:00"})]
    assert s.h["Accept-Profile"] == "kaibot"  # the store's own calls stay on kaibot


# ------------------------------------------------------------------ QA-Ops on #1961: nothing unreadable switches a net


@pytest.mark.parametrize("part", ["nets_off", "settings", "effective", "version", "kind", "profile_id"])
@pytest.mark.parametrize("bad", ["gone", None, "x", 1.5])
def test_every_part_of_the_answer_is_required_and_typed(part, bad):
    a = _answer(3, settings={"daily_loss_pct": None}, nets_off=("daily_loss_pct",))
    a = {k: v for k, v in a.items() if k != part} if bad == "gone" else {**a, part: bad}
    with pytest.raises(rp.ProfileUnreadable):
        rp.parse(a, 3)


@pytest.mark.parametrize(("settings", "net"), [
    ({"daily_loss_pct": None}, "daily_loss_pct"), ({"trend_exit": False}, "trend_exit"),
    ({"pass_cap": False}, "pass_cap"), ({"net_auto_halts": False}, "net_auto_halts"),
    ({"net_deadman": False}, "net_deadman"), ({"run_end_pct": None}, "run_end_pct")])
def test_a_net_that_only_the_settings_switch_off_needs_paper_and_is_named(tmp_path, monkeypatch, settings, net):
    """The list says nothing is off, the settings say otherwise: the settings are what the engine would act on."""
    a = _account(tmp_path / "x", monkeypatch, base="https://broker.example.invalid")
    a.answer = _answer(a.rid, settings=settings, nets_off=())
    a.ticks(a.open1, 0, 2)
    (h,) = _halts(a)
    assert net in h["reason"] and "need the paper broker" in h["reason"]
    assert a.eng.day.profile_refused and a.eng.daily_loss_cap() == a.eng.policy().max_daily_loss_pct
    b = _account(tmp_path / "y", monkeypatch)
    b.answer = _answer(b.rid, settings=settings, nets_off=())
    b.ticks(b.open1, 0, 2)
    assert not _halts(b) and _ev(b, "session_start")[0]["nets_off"] == [net]


def test_a_switch_the_list_and_the_settings_disagree_on_stays_on():
    """`pass_cap` and the automatic halts act only when both say off."""
    p = rp.parse(_answer(3, settings={}, nets_off=("pass_cap",)), 3)
    assert p.engine_nets_off() == frozenset()
    p = rp.parse(_answer(3, settings={"pass_cap": False}, nets_off=()), 3)
    assert p.engine_nets_off() == frozenset() and p.nets_in_force() == ("pass_cap",)


@pytest.mark.parametrize("pct", [None, 10])
def test_the_daily_loss_cap_is_the_levels_whenever_the_broker_is_not_proven_paper(tmp_path, monkeypatch, pct):
    a = _account(tmp_path, monkeypatch)
    a.answer = _answer(a.rid, settings={"daily_loss_pct": pct}, nets_off=() if pct else ("daily_loss_pct",))
    a.ticks(a.open1, 0, 2)
    assert a.eng.daily_loss_cap() == pct
    a.broker.base = "https://broker.example.invalid"
    assert a.eng.daily_loss_cap() == a.eng.policy().max_daily_loss_pct
