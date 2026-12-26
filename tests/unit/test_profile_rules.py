"""M38 B5 (#1909, decision 31 G6/G7): Custom's stocks and rule settings, per run. Written before the code (size per
stock is sizing). Pure functions first (`engine/profile_rules.py`, also what the side runs call), then the engine.

- No profile, Kaibo default, Guided, Flexible, and a Custom with nothing set: the registered rule object and today's
  book, exactly.
- Each field in its range sets exactly its setting; a value out of range or of the wrong type is refused, never
  clamped. Size per stock past the hard ceiling (0.25%) is a relaxed limit: paper only.
- The rule: trend_momentum or mom_12_1_band. With mom_12_1_band the settings the dashboard shows run (the effective
  ones), and the book is the level's live book. A rule is not changed while the other rule's stocks are held.
- Stocks: the point-in-time index, its sectors, never-hold stocks. A choice that leaves nothing decides nothing.
- The daily loss cap (Product, 22 Dec): not set = the level's own daily stop, as today; a number replaces it; off means
  off, on paper only, a net like the others. It stops buys for the day and sells nothing of the book.
- A Custom run is never labelled a paper experiment."""

from __future__ import annotations

from datetime import date

import numpy as np
import pytest
from test_engine_reads_run_profile import _account, _answer, _ev, _halts

from kaibot.engine import live_daily as ld
from kaibot.engine import profile_rules as pr
from kaibot.engine import run_profile as rp
from kaibot.risk.gate import BOOK_HARD_CEILINGS, CUSTOM_PAPER_CEILINGS
from kaibot.risk.profiles import load_profiles
from kaibot.strategies import registry
from kaibot.strategies.base import Event
from kaibot.strategies.momentum import DailyContext

POL = load_profiles()["balanced"]
TM = ("trend_momentum",)
DEFAULTS = {"level": "balanced", "universe": "sp500", "universe_sectors": [], "universe_exclude": [],
            "rule": "trend_momentum", "max_names": 30, "enter_top_pct": 20, "exit_top_pct": 20, "atr_risk_pct": 0.1,
            "schedule": "weekly", "market_filter": True, "trend_exit": True, "daily_loss_pct": None}


def prof(settings=None, kind="custom", rid=1, version=1, nets_off=()):
    a = _answer(rid, kind=kind, version=version, settings=settings or {}, nets_off=nets_off)
    return rp.parse({**a, "effective": {**DEFAULTS, **(settings or {})}}, rid)


def one(settings=None, *, paper=True, **kw):
    (r,) = pr.profile_rules(prof(settings, **kw), TM, POL, "balanced", paper=paper)
    return r


# ------------------------------------------------------------------ unchanged without settings


@pytest.mark.parametrize("p", [None, prof(kind="default"), prof(kind="guided"), prof(kind="flexible"), prof()])
def test_nothing_set_is_the_registered_rule_and_todays_book(p):
    (r,) = pr.profile_rules(p, TM, POL, "balanced", paper=True)
    (t,) = ld.rules_for(TM, POL, "balanced")
    assert r.strategy is t.strategy and r.builder == t.builder and r.nets_off == frozenset()


def test_another_kind_never_gets_customs_settings():
    p = prof({"enter_top_pct": 40, "atr_risk_pct": 1, "rule": "mom_12_1_band", "universe_exclude": ["A"]},
             kind="flexible")
    (r,) = pr.profile_rules(p, TM, POL, "balanced", paper=True)
    assert r.strategy is registry.get("trend_momentum")
    data = object()
    assert pr.profile_view(p, data) is data


# ------------------------------------------------------------------ the fields


def test_each_field_sets_its_own_setting_only():
    base = registry.get("trend_momentum")
    for key, value, attr, want in (("enter_top_pct", 35, "enter_top", 0.35), ("exit_top_pct", 60, "exit_top", 0.60),
                                   ("max_names", 12, "max_names", 12), ("trend_exit", False, "trend_exit", False),
                                   ("schedule", "monthly", "cadence", "monthly"),
                                   ("atr_risk_pct", 0.05, "atr_risk", 0.0005),
                                   ("stop_loss_pct", 8, "stop_loss", 0.08),
                                   ("take_profit_pct", 25, "take_profit", 0.25),
                                   ("trailing_stop_pct", 12, "trailing_stop", 0.12),
                                   ("break_even_pct", 10, "break_even", 0.10),
                                   ("stop_swings", 2.5, "stop_swings", 2.5), ("max_hold_days", 60, "max_hold", 60),
                                   ("min_hold_days", 5, "min_hold", 5),
                                   ("trend_exit_days", "200", "trend_days", 200),
                                   ("size_by", "same", "size_by", "same"), ("resize_off_pct", 15, "resize_off", 0.15),
                                   ("max_traded_pct", 0.5, "max_traded", 0.5)):
        s = one({key: value, **({"exit_top_pct": 35} if key == "enter_top_pct" else {})}).strategy
        assert getattr(s, attr) == pytest.approx(want) and s.name == base.name
        same = {f for f in base.__dataclass_fields__ if f not in (attr, "exit_top")}
        assert all(getattr(s, f) == getattr(base, f) for f in same if f != "cadence" or key != "schedule"), key


@pytest.mark.parametrize("bad", [{"enter_top_pct": 4}, {"enter_top_pct": 51}, {"exit_top_pct": 101},
                                 {"enter_top_pct": 30, "exit_top_pct": 20}, {"atr_risk_pct": 0.01},
                                 {"atr_risk_pct": 1.5}, {"atr_risk_pct": True}, {"enter_top_pct": "20"},
                                 {"schedule": "daily"}, {"trend_exit": None}, {"rule": "dip_reversal"},
                                 {"max_names": 51}, {"max_names": 0}, {"exit_top_pct": float("nan")},
                                 {"trailing_stop_pct": 51}, {"break_even_pct": 0},
                                 {"stop_swings": 0.1}, {"max_hold_days": 1}, {"max_hold_days": 9.5},
                                 {"min_hold_days": 20, "max_hold_days": 10}, {"trend_exit_days": 100},
                                 {"trend_exit_days": "90"}, {"stop_loss_pct": 0.5}, {"stop_loss_pct": 51},
                                 {"take_profit_pct": 1}, {"take_profit_pct": 501}, {"stop_loss_pct": True},
                                 {"stop_loss_pct": "8"}, {"take_profit_pct": float("nan")},
                                 {"daily_loss_pct": 0.1}, {"daily_loss_pct": 21}, {"universe": "picked"},
                                 {"universe": "list"}, {"universe": "list", "universe_list_id": 3},
                                 {"universe": "picked", "universe_symbols": list("ABCD")},
                                 {"universe": "list", "universe_symbols": list("ABCDE"), "universe_exclude": ["A"]},
                                 {"universe": "picked", "universe_symbols": list("ABCDEA")},
                                 {"size_by": "atr"}, {"size_by": None}, {"resize_off_pct": 0.5},
                                 {"resize_off_pct": 101}, {"resize_off_pct": True}, {"max_traded_pct": 0.05},
                                 {"max_traded_pct": 11}, {"max_traded_pct": "1"}, {"universe": "sectors"},
                                 {"universe": "sectors", "universe_sectors": ["XXX"]}, {"universe_exclude": "A"}])
def test_out_of_range_or_not_built_is_refused_never_clamped(bad):
    with pytest.raises(ValueError):
        one(bad)


def test_the_size_per_stock_is_the_builders_k_and_past_the_hard_ceiling_needs_paper():
    r = one({"atr_risk_pct": 0.2})
    assert r.builder.k == pytest.approx(0.002) and r.builder.limits.atr_risk_pct == pytest.approx(0.2)
    assert r.builder.ceilings is BOOK_HARD_CEILINGS
    big = one({"atr_risk_pct": 0.5})
    assert big.builder.k == pytest.approx(0.005) and big.builder.ceilings is CUSTOM_PAPER_CEILINGS
    with pytest.raises(ValueError, match="paper"):
        one({"atr_risk_pct": 0.5}, paper=False)
    assert one({"atr_risk_pct": 0.2}, paper=False).builder.k == pytest.approx(0.002)


def test_mom_runs_the_settings_the_dashboard_shows_on_the_levels_book():
    r = one({"rule": "mom_12_1_band"})
    s = r.strategy
    assert (s.name, s.enter_top, s.exit_top, s.max_names, s.cadence, s.atr_risk) == (
        "mom_12_1_band", 0.20, 0.20, 30, "weekly", 0.001)
    lim = r.builder.limits
    (t,) = ld.rules_for(TM, POL, "balanced")
    assert (lim.max_gross_pct, lim.run_drawdown_end_pct, lim.max_name_pct, lim.max_names) == (
        t.builder.limits.max_gross_pct, t.builder.limits.run_drawdown_end_pct, t.builder.limits.max_name_pct, 30)
    assert pr.profile_rules(prof({"rule": "mom_12_1_band"}), (), POL, "balanced", paper=True) == []  # multi-day off


def test_weekly_and_monthly_decide_on_their_own_days():
    week, month = (date(2026, 8, 4), date(2026, 8, 5)), (date(2026, 7, 31), date(2026, 8, 3))
    w, m = one({"enter_top_pct": 19}).strategy, one({"schedule": "monthly"}).strategy
    assert w.decision_day(*week) and not w.decision_day(*month)
    assert m.decision_day(*month) and not m.decision_day(*week)
    assert one({"rule": "mom_12_1_band"}).strategy.decision_day(*week)
    reg = registry.get("mom_12_1_band")
    assert reg.decision_day(*month) and not reg.decision_day(*week)


# ------------------------------------------------------------------ on real decisions (the committed fixture)


@pytest.fixture(scope="module")
def fx():
    from kaibot.engine import daily_report as dr
    from kaibot.engine.daily import DailyData

    m, info = dr.load_fixture(dr.FIXTURE)
    data = DailyData.from_market(m)
    i0 = int(np.searchsorted(data.dates, np.datetime64(info["window"][0])))
    return data, i0, len(data.dates) - 1


def _decide(s, data, k, held=()):
    return s.on_event(DailyContext(Event.AFTER_CLOSE, data.day(k), data.day(k + 1), data.view(k),
                                   dict.fromkeys(held, 1.0)))


def _broken(data, i0, i1):
    """A decision day and a ranked stock whose trend is broken."""
    s = registry.get("trend_momentum")
    for k in range(i0, i1):
        if s.decision_day(data.day(k), data.day(k + 1)):
            _, ok, sell_if = s.signals(data.view(k))
            for j in np.flatnonzero(ok):
                if sell_if(int(j)) == "trend":
                    return k, data.symbols[j]
    raise AssertionError("the fixture has no broken trend")


def test_trend_exit_off_keeps_a_broken_trend_but_never_buys_it(fx):
    k, sym = _broken(*fx)
    on, off = one({"exit_top_pct": 100}).strategy, one({"exit_top_pct": 100, "trend_exit": False}).strategy
    assert _decide(on, fx[0], k, [sym]).features["sell"] == {sym: "trend"}
    kept = _decide(off, fx[0], k, [sym])
    assert sym in kept.weights and sym not in kept.features["sell"]
    assert [x["code"] for x in kept.features["sell_when"][sym]] == ["rank"]  # the page never names an exit that is off
    assert sym not in _decide(off, fx[0], k).weights


def _view_data(fx):
    data, i0, i1 = fx
    names = [data.symbols[j] for j in np.flatnonzero(data.ok[i1])]
    import copy

    d = copy.copy(data)
    d.sector = {s: ("XLK" if n % 2 else "XLE") for n, s in enumerate(names)}
    return d, names, i1


def test_the_view_keeps_only_the_chosen_sectors_and_drops_the_never_hold_stocks(fx):
    d, names, k = _view_data(fx)
    v = pr.profile_view(prof({"universe": "sectors", "universe_sectors": ["XLK"], "universe_exclude": [names[1]]}), d)
    left = {v.symbols[j] for j in np.flatnonzero(v.ok[k])}
    assert left == {s for s in names if d.sector[s] == "XLK"} - {names[1]}
    assert v.symbols == d.symbols and v.sector == d.sector and np.array_equal(v.raw_c, d.raw_c, equal_nan=True)
    assert {d.symbols[j] for j in np.flatnonzero(d.ok[k])} == set(names)  # the shared view is not changed
    assert (v.ok <= d.ok).all()  # never a stock the point-in-time index did not have
    same = pr.profile_view(prof(), d)
    assert same is d


@pytest.mark.parametrize("why", ["never", "sector", "list"])
def test_a_stock_in_dispute_the_owner_took_away_is_not_kept_for_the_dispute(fx, why):
    """NO-3: named in `in_doubt`, a held stock is kept as it is, so the owner's own choice never sold it."""
    d, names, _ = _view_data(fx)
    d.notes = {**d.notes, "in_doubt": {names[1]: "a", names[2]: "b"}}
    d.sector = {**d.sector, names[1]: "XLE", names[2]: "XLK"}
    s = {"never": {"universe_exclude": [names[1]]},
         "sector": {"universe": "sectors", "universe_sectors": ["XLK"]},
         "list": {"universe": "picked", "universe_symbols": [n for n in names if n != names[1]][:20]}}[why]
    v = pr.profile_view(prof(s), d)
    assert v.notes == {**d.notes, "in_doubt": {names[2]: "b"}}
    assert set(d.notes["in_doubt"]) == {names[1], names[2]}  # the shared view is not changed


def test_a_choice_that_leaves_no_stock_is_no_decision_not_a_sale_of_everything(fx):
    d, _, _ = _view_data(fx)
    with pytest.raises(ValueError, match="no stock"):
        pr.profile_view(prof({"universe": "sectors", "universe_sectors": ["XLU"]}), d)


# ------------------------------------------------------------------ the engine


def _start(tmp_path, monkeypatch, settings, **kw):
    a = _account(tmp_path, monkeypatch, **kw)
    a.eng.strategies = {"balanced": ["trend_momentum"]}
    a.answer = {**_answer(a.rid, settings=settings), "effective": {**DEFAULTS, **settings}}
    a.ticks(a.open1, 0, 2)
    return a


def test_the_session_runs_the_profiles_rule_and_never_calls_it_an_experiment(tmp_path, monkeypatch):
    a = _start(tmp_path, monkeypatch, {"rule": "mom_12_1_band", "max_names": 10, "universe_exclude": ["B"]})
    daily = ld.for_engine(a.eng, a.load)
    (r,) = daily.rules
    assert r.name == "mom_12_1_band" and r.builder.limits.max_names == 10 and not _halts(a)
    (start,) = _ev(a, "session_start")
    rows = start["experiments"]
    assert [x["strategy"] for x in rows] == ["mom_12_1_band"]
    assert rows[0]["experiment"] is False and rows[0]["label"] == "Custom paper run: not tested"
    assert start["custom"] == {"rule": "mom_12_1_band", "max_names": 10, "universe_exclude": ["B"]}


def test_a_bad_setting_refuses_the_session(tmp_path, monkeypatch):
    a = _start(tmp_path, monkeypatch, {"universe": "picked", "universe_symbols": ["A"]})
    (h,) = _halts(a)
    assert "universe_symbols" in h["reason"] and a.eng.day.profile_refused


def test_a_big_size_is_refused_off_paper(tmp_path, monkeypatch):
    a = _start(tmp_path, monkeypatch, {"atr_risk_pct": 0.5}, base="https://broker.example.invalid")
    assert len(_halts(a)) == 1 and a.eng.day.profile_refused


def test_the_rule_is_not_changed_while_the_other_rules_stocks_are_held(tmp_path, monkeypatch):
    a = _account(tmp_path, monkeypatch)
    a.eng.strategies = {"balanced": ["trend_momentum"]}
    a.eng._md_sleeves = lambda run_id=None: {("mom_12_1_band", "A"): object()}
    a.answer = {**_answer(a.rid, settings={"max_names": 9}), "effective": {**DEFAULTS, "max_names": 9}}
    relaxed, why = a.eng._judge_profile(prof({"max_names": 9}, rid=a.rid))
    assert "mom_12_1_band" in why and "start a new run" in why
    a.eng._off_profile = ((a.rid, None), prof({"max_names": 9}, rid=a.rid), relaxed, True)
    (r,) = ld.for_engine(a.eng, a.load).rules
    assert r.name == "mom_12_1_band"  # the held rule still manages (sells) its stocks


def test_a_refused_version_keeps_the_stops_of_the_one_before_it(tmp_path, monkeypatch):
    """Audit 8, round 7: the owner adds a check to a rule that holds stocks. The run buys nothing more, and the stop,
    the exits, the stocks and the limits stay those of the version that bought them, also after a restart in the
    evening and on every later refused day; a version that is accepted again takes over."""
    a = _account(tmp_path, monkeypatch)
    a.eng.strategies = {"balanced": ["trend_momentum"]}
    one = {"stop_loss_pct": 8, "max_names": 9, "universe_exclude": ["ZZZ"], "daily_loss_pct": 1.5, "trend_exit": False,
           "market_filter": False}
    two = {"rule": "own_rule", "own_signal": "trend_90", "check_price_min": 20}
    v = {1: {**_answer(a.rid, settings=one, nets_off=("trend_exit",)), "effective": {**DEFAULTS, **one}},
         2: {**_answer(a.rid, version=2, settings=two), "effective": {**DEFAULTS, **two}},
         3: {**_answer(a.rid, version=3, settings={"stop_loss_pct": 5}), "effective": {**DEFAULTS, "stop_loss_pct": 5}}}
    day1 = a.eng._session_hours(a.open1.date(), "t")[0].isoformat()
    now = [2]
    a.answer = lambda args: v[1] if args["p_as_of"] == day1 else v[now[0]]
    a.ticks(a.open1, 0, 2)
    a.after_close(a.open1)
    assert not _halts(a)
    a.eng._held_rules = lambda: {"trend_momentum"}
    a.ticks(a.open2, 0, 2)
    (h,) = _halts(a)
    assert "start a new run" in h["reason"] and "version 1's stops, exits and limits hold" in h["reason"]
    assert a.eng.day.refused and a.eng.entry_reason() is not None  # no buys

    def held():
        (r,) = ld.for_engine(a.eng, a.load).rules
        assert (r.name, r.strategy.stop_loss, r.strategy.trend_exit) == ("trend_momentum", 0.08, False)
        assert r.builder.limits.max_names == 9 and a.eng.daily_loss_cap() == 1.5
        assert a.eng.session_profile()[0].version == 1 and a.eng.profile_nets_off() == frozenset()

    held()
    start = _ev(a, "session_start")[-1]
    assert start["profile"]["version"] == 2 and start["profile_refused"] is True and start["profile_kept"] == 1
    assert start["nets_off"] == ["trend_exit"] and start["market_filter"] == "off"
    assert start["custom"] == {k: x for k, x in one.items() if k != "market_filter"}
    assert a.eng.trading_detail()["profile"]["market_filter"] == "off"
    rows = [e for e in a.store.tables["event"] if e["type"] == "session_start"]
    assert len(rows) == 2 and a.eng._last_in_force()[0].version == 1  # the refused day is not the last in force
    d, a.eng.day = a.eng.day, None  # a restart after the close
    a.eng._closed_cache = (None, a.open2.date())
    a.eng.run["started_on"] = str(a.open1.date())
    a.eng._profile_off_session(a.eng.now())
    held()
    a.eng.day, now[0] = d, 3
    a.eng._load_profile(d)
    assert not d.profile_refused and d.profile_kept is None and a.eng.session_profile()[0].version == 3


def test_a_refused_version_with_none_before_it_runs_on_the_levels_own_rules(tmp_path, monkeypatch):
    a = _start(tmp_path, monkeypatch, {"universe": "picked", "universe_symbols": ["A"]})
    assert a.eng.day.profile_refused and a.eng.day.profile_kept is None and a.eng.session_profile() == (None, False)
    assert "profile_kept" not in _ev(a, "session_start")[0]


def test_the_daily_loss_cap_replaces_the_levels_stop_only_when_set(tmp_path, monkeypatch):
    lvl = POL.max_daily_loss_pct
    a = _start(tmp_path, monkeypatch, {"max_names": 9})
    assert a.eng.daily_loss_cap() == lvl
    d = a.eng.day
    a.eng._risk_halts(5, d.start_equity * (1 - (lvl - 0.1) / 100))
    assert not d.halted
    d.profile = prof({"daily_loss_pct": 0.5}, rid=a.rid)
    a.eng._risk_halts(5, d.start_equity * 0.9949)
    assert d.halted and a.eng.entry_reason()[0] == "daily_stop"
    (h,) = [h for h in a.store.tables["halt"] if h["kind"] == "daily_stop"]
    assert "0.5%" in h["reason"]


@pytest.mark.parametrize("settings,says", [({"max_names": 9}, POL.max_daily_loss_pct), ({"daily_loss_pct": 0.5}, 0.5),
                                           ({"daily_loss_pct": 10}, 10), ({"daily_loss_pct": None}, None)])
def test_the_heartbeat_says_the_daily_stop_that_holds(tmp_path, monkeypatch, settings, says):
    """Audit 8, E8-7 (#2071): it said "none" for every run, while buying stops for the day at the level's number."""
    a = _account(tmp_path, monkeypatch)
    off = tuple(k for k, v in settings.items() if v is None)
    a.answer = {**_answer(a.rid, settings=settings, nets_off=off), "effective": {**DEFAULTS, **settings}}
    a.ticks(a.open1, 0, 2)
    assert a.eng.daily.limits_block()["daily_stop"] == says == a.eng.daily_loss_cap()


def test_a_daily_loss_cap_looser_than_the_levels_needs_paper(tmp_path, monkeypatch):
    a = _start(tmp_path / "x", monkeypatch, {"daily_loss_pct": 10}, base="https://broker.example.invalid")
    assert a.eng.day.profile_refused and a.eng.daily_loss_cap() == POL.max_daily_loss_pct
    b = _start(tmp_path / "y", monkeypatch, {"daily_loss_pct": 10})
    assert b.eng.daily_loss_cap() == 10 and "max_daily_loss_pct" in _ev(b, "session_start")[0]["relaxed"]


def test_the_daily_loss_cap_off_is_really_off_and_said_like_every_net(tmp_path, monkeypatch):
    a = _account(tmp_path, monkeypatch)
    a.answer = {**_answer(a.rid, settings={"daily_loss_pct": None}, nets_off=("daily_loss_pct",)),
                "effective": {**DEFAULTS, "daily_loss_pct": None}}
    a.ticks(a.open1, 0, 2)
    assert a.eng.daily_loss_cap() is None and not _halts(a)
    d = a.eng.day
    a.eng._risk_halts(5, d.start_equity * 0.95)
    assert not d.halted and not [h for h in a.store.tables.get("halt", []) if h["kind"] == "daily_stop"]
    r = a.eng.entry_reason()
    assert r is None or r[0] != "daily_stop"
    start = _ev(a, "session_start")[0]
    assert start["nets_off"] == ["daily_loss_pct"] and start["nets_off_new"] == ["daily_loss_pct"]
    d.profile = None  # the same day without the profile: the level's stop holds again
    a.eng._risk_halts(6, d.start_equity * 0.95)
    assert d.halted


def test_the_daily_loss_cap_off_needs_paper(tmp_path, monkeypatch):
    a = _account(tmp_path, monkeypatch, base="https://broker.example.invalid")
    a.answer = {**_answer(a.rid, settings={"daily_loss_pct": None}, nets_off=("daily_loss_pct",)),
                "effective": {**DEFAULTS, "daily_loss_pct": None}}
    a.ticks(a.open1, 0, 2)
    (h,) = _halts(a)
    assert "daily_loss_pct" in h["reason"] and a.eng.daily_loss_cap() == POL.max_daily_loss_pct


def test_with_the_cap_off_the_stops_of_earlier_days_do_not_pause_the_run(tmp_path, monkeypatch):
    for off in (False, True):
        a = _account(tmp_path / str(off), monkeypatch)
        s = {"daily_loss_pct": None} if off else {}
        a.answer = {**_answer(a.rid, settings=s, nets_off=("daily_loss_pct",) if off else ()),
                    "effective": {**DEFAULTS, **s}}
        for day in ("2026-07-29", "2026-07-30", "2026-07-31"):
            a.store.insert("halt", {"run_id": a.rid, "kind": "daily_stop", "reason": "x", "session": day})
        a.ticks(a.open1, 0, 2)
        assert (a.eng.run["status"] == "paused") is not off
