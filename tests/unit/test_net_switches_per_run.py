"""M38 B4 (#1908, decision 31 G5), engine part: per-run switches for the safety nets, Custom on paper only.

Written before the code (CLAUDE.md: the order path and the gate's halts). Properties:
- Only a Custom profile's nets count (the server lets no other kind save one off; a stray answer is ignored).
- `pass_cap` off: that run's send pass has no order or value cap; on (or no profile): the configured cap, unchanged.
- `net_auto_halts` off: the automatic halts that are risk preferences (the kill switch's trip after loop errors,
  the stale event calendar), the daily-data checks (market and stock) and the guard against announced corporate
  actions do not stop buys; each is asked as before and said once a session as `halt_skipped`, never as a halt or a
  block (nothing was stopped). Integrity halts stay ON whatever the switch: reconciliation drift, the account check,
  the lease, the clock-skew hold, the LLM budget (money).
- Every switch ON = today's behaviour (no profile: the same objects and numbers).
- The owner's Stop and sell (flatten_and_stop) sells everything with every net off.
"""

from __future__ import annotations

import math

import pytest
from test_engine_reads_run_profile import _account, _answer, _ev, _halts

from kaibot.engine import live_daily as ld
from kaibot.engine import run_profile as rp
from kaibot.risk.profiles import load_profiles

POL = load_profiles()["balanced"]
ALL_OFF = {"pass_cap": False, "net_auto_halts": False, "net_failsafe_stops": False}


def _custom(rid, off=("pass_cap", "net_auto_halts"), kind="custom", version=1):
    s = {k: False for k in off}
    return _answer(rid, kind=kind, version=version, settings=s, nets_off=off)


# ------------------------------------------------------------------ the profile


def test_only_custom_nets_count():
    assert rp.parse(_custom(1), 1).engine_nets_off() == frozenset({"pass_cap", "net_auto_halts"})
    assert rp.parse(_custom(1, kind="flexible"), 1).engine_nets_off() == frozenset()
    assert rp.parse(_custom(1, off=()), 1).engine_nets_off() == frozenset()


def test_the_switches_are_engine_read():
    assert {"pass_cap", "net_auto_halts"} <= rp.ENGINE_READS


# ------------------------------------------------------------------ the pass cap


def test_rules_carry_their_nets_off_and_none_by_default():
    (r,) = ld.rules_for(("trend_momentum",), POL, "balanced")
    assert r.nets_off == frozenset()
    (r2,) = ld.rules_for(("trend_momentum",), POL, "balanced", nets_off=frozenset({"pass_cap"}))
    assert r2.nets_off == frozenset({"pass_cap"}) and r2.builder.limits == r.builder.limits


class _Acct:
    def equity(self):
        return 100_000.0


def _cap(nets_off):
    ld_ = ld.LiveDaily.__new__(ld.LiveDaily)
    ld_.pass_cap, ld_.account = (120, 1.5), _Acct()
    (r,) = ld.rules_for(("trend_momentum",), POL, "balanced", nets_off=nets_off)
    return ld.LiveDaily._pass_cap(ld_, r, None)


def test_the_pass_cap_on_is_the_configured_cap():
    c = _cap(frozenset())
    assert c.max_orders == 120 and c.max_value == pytest.approx(150_000.0)


def test_the_pass_cap_off_has_no_cap():
    c = _cap(frozenset({"pass_cap"}))
    assert c.max_orders >= 10**9 and math.isinf(c.max_value)


# ------------------------------------------------------------------ the automatic halts


def test_auto_halts_off_does_not_stop_buys_after_loop_errors(tmp_path, monkeypatch):
    a = _account(tmp_path, monkeypatch)
    a.answer = _custom(a.rid)
    a.ticks(a.open1, 0, 2)
    a.eng._halt_entries("engine_errors", "5 loop errors in a row")
    assert a.eng.kill is None
    r = a.eng.entry_reason()
    assert r is None or r[0] != "halted"


@pytest.mark.parametrize("kind", ["drift", "llm_budget"])
def test_integrity_halts_stop_buys_whatever_the_switch(tmp_path, monkeypatch, kind):
    a = _account(tmp_path, monkeypatch)
    a.answer = _custom(a.rid)
    a.ticks(a.open1, 0, 2)
    a.eng._halt_entries(kind, "integrity")
    assert a.eng.kill == kind


def test_auto_halts_on_stops_buys_as_today(tmp_path, monkeypatch):
    a = _account(tmp_path, monkeypatch)
    a.answer = _custom(a.rid, off=("pass_cap",))
    a.ticks(a.open1, 0, 2)
    a.eng._halt_entries("engine_errors", "5 loop errors in a row")
    assert a.eng.kill == "engine_errors"
    assert a.eng.entry_reason()[0] == "halted"


def test_no_profile_keeps_every_net(tmp_path, monkeypatch):
    from test_m10_book_loop import LiveAccount

    a = LiveAccount(tmp_path, monkeypatch)
    a.ticks(a.open1, 0, 2)
    assert a.eng.profile_nets_off() == frozenset()
    a.eng._halt_entries("engine_errors", "x")
    assert a.eng.kill == "engine_errors"


def test_session_start_names_the_switches_off(tmp_path, monkeypatch):
    a = _account(tmp_path, monkeypatch)
    a.answer = _custom(a.rid)
    a.ticks(a.open1, 0, 2)
    (start,) = _ev(a, "session_start")
    assert set(start["nets_off"]) == {"pass_cap", "net_auto_halts"} and not _halts(a)


# ------------------------------------------------------------------ Stop and sell is always on


def test_stop_and_sell_sells_everything_with_every_net_off(tmp_path, monkeypatch):
    from test_failsafe_drills import MD, daily_account

    a = daily_account(tmp_path, monkeypatch)
    a.eng.run["profile_id"] = 7
    real = a.store.rpc
    off = ("pass_cap", "net_auto_halts", "net_failsafe_stops", "net_watchdog", "net_deadman", "max_name_pct",
           "run_end_pct", "max_sector_pct", "min_cash_pct", "max_gap_loss_pct")
    ans = _answer(a.rid, settings={k: (False if k.startswith(("net_", "pass")) else None) for k in off},
                  nets_off=off)
    a.store.rpc = lambda fn, args: ans if fn == "kb_engine_run_profile" else real(fn, args)
    a.day1()
    a.ticks(a.open2, 0, 10)
    assert a.eng.profile_nets_off() >= {"pass_cap", "net_auto_halts"}
    a.store.insert("command", {"kind": "flatten_and_stop", "payload": {}, "idempotency_key": "k9",
                               "applied_at": None})
    a.eng.apply_commands()
    a.ticks(a.open2, 10, 13)
    a.eng.apply_commands()
    assert a.store.tables["run"][0]["status"] == "stopped"
    assert "B" not in a.broker.pos
    assert (MD, "B") not in a.eng.ledger.book(a.rid).sleeves


# ------------------------------------------------------------------ QA-Ops on #1940


def test_nets_off_are_refused_on_a_broker_that_is_not_proven_paper(tmp_path, monkeypatch):
    """Decision 31 guardrail 1: no relaxed limit here, only switches off: the session is refused all the same."""
    a = _account(tmp_path, monkeypatch, base="https://broker.example.invalid")
    a.answer = _custom(a.rid)
    a.ticks(a.open1, 0, 2)
    (h,) = _halts(a)
    assert "need the paper broker" in h["reason"] and "net_auto_halts" in h["reason"]
    assert a.eng.day.profile_refused and a.eng.profile_nets_off() == frozenset()
    (start,) = _ev(a, "session_start")
    assert start["profile_refused"] is True and start["nets_off"] == []  # the engine runs with every net
    a.eng._halt_entries("engine_errors", "x")
    assert a.eng.kill == "engine_errors"


def test_the_switches_stop_counting_when_the_broker_is_no_longer_proven_paper(tmp_path, monkeypatch):
    a = _account(tmp_path, monkeypatch)
    a.answer = _custom(a.rid)
    a.ticks(a.open1, 0, 2)
    assert a.eng.profile_nets_off()
    a.broker.base = "https://broker.example.invalid"
    assert a.eng.profile_nets_off() == frozenset()


def test_a_skipped_halt_is_one_event_a_session_and_never_a_halt(tmp_path, monkeypatch):
    a = _account(tmp_path, monkeypatch)
    a.answer = _custom(a.rid)
    a.ticks(a.open1, 0, 2)
    for _ in range(3):
        a.eng._halt_entries("engine_errors", "5 loop errors in a row")
    assert not [h for h in a.store.tables.get("halt", []) if h["kind"] == "engine_errors"]
    assert not [e for e in _ev(a, "halt") if e["kind"] == "engine_errors"]
    (ev,) = _ev(a, "halt_skipped")
    assert ev["kind"] == "engine_errors" and ev["net_off"] == "net_auto_halts" and "5 loop" in ev["reason"]


class _Block:
    def __init__(self, code, symbol=None):
        self.code, self.symbol, self.detail = code, symbol, "d"

    def text(self):
        return f"data check {self.code}: d"


class _Checks:
    def market_blocks(self, now, expected):
        return [_Block("spy_late")]

    def stock_blocks(self, symbol):
        return [_Block("stock_stale", symbol)]

    def status(self):
        return {}


def test_a_skipped_data_check_is_asked_and_said_once_per_session_and_code(tmp_path, monkeypatch):
    a = _account(tmp_path, monkeypatch)
    a.answer = _custom(a.rid)
    a.ticks(a.open1, 0, 2)
    a.eng.daily = ld.for_engine(a.eng, a.load, entry_checks=_Checks())
    for _ in range(2):
        assert a.eng.daily.data_block() is None
        assert a.eng.daily.data_block("A") is None and a.eng.daily.data_block("B") is None
    ev = _ev(a, "halt_skipped")
    assert sorted(e["code"] for e in ev) == ["spy_late", "stock_stale"]
    assert all(e["net_off"] == "net_auto_halts" and e["kind"] == "data_check" for e in ev)
    assert not _ev(a, "data_entry_block")  # "new buys blocked" would not be true


def test_the_data_checks_block_as_today_with_the_net_on(tmp_path, monkeypatch):
    a = _account(tmp_path, monkeypatch)
    a.answer = _custom(a.rid, off=("pass_cap",))
    a.ticks(a.open1, 0, 2)
    a.eng.daily = ld.for_engine(a.eng, a.load, entry_checks=_Checks())
    assert "spy_late" in a.eng.daily.data_block() and "stock_stale" in a.eng.daily.data_block("A")
    assert _ev(a, "data_entry_block") and not _ev(a, "halt_skipped")


@pytest.mark.parametrize("fail", [False, True])
def test_the_corporate_action_guard_is_asked_and_said_but_not_applied(tmp_path, monkeypatch, fail):
    from test_live_daily_ca_guard import SPIN_B, Feed, GuardedAccount, _sends
    from test_live_daily_engine import SEND

    a = GuardedAccount(tmp_path, monkeypatch, Feed(None if fail else SPIN_B, fail=fail))
    a.eng.daily.auto_halts_off = lambda: True
    a.ticks(a.open1, 0, 390)
    a.after_close(a.open1)
    a.ticks(a.open2, 0, SEND + 2)
    (o,) = a.md_orders()
    assert o["symbol"] == "B" and o["side"] == "buy" and "ca_skipped" not in _sends(a)[0]
    (ev,) = [e for e in _ev(a, "halt_skipped") if e["kind"] == "corporate_action"]
    assert ev["code"] == ("unread" if fail else "B") and ev["net_off"] == "net_auto_halts"
    assert not _ev(a, "multi_day_ca_skip") and not _ev(a, "multi_day_ca_unread")
