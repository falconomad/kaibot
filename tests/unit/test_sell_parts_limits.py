"""Custom's part sales, the wait before buying back and the limits on new buys (addenda/sell_parts_limits.md): one
set of functions for the replay, side runs and the live path. Off is exactly the run without them."""

from __future__ import annotations

from dataclasses import replace
from datetime import date

import numpy as np
import pytest
from test_live_daily import I0, I1, Harness, reference, venue_fills, venue_orders
from test_live_daily import data as _data
from test_price_exits import Down, builder, path
from test_profile_rules import one
from test_side_runs import Server, _any_time_of_day, custom, evening  # noqa: F401  (the autouse fixture too)
from test_side_runs import fx as _fx

from kaibot.engine import live_daily as ld
from kaibot.engine import profile_rules as pr
from kaibot.engine.daily import DayState, decide_after_close, price_exits, run_daily
from kaibot.engine.ledger import PART_SALES, Ledger
from kaibot.engine.owner_limits import Past, at_most, past_of, paused, split_exits, with_parts
from kaibot.engine.targets import Target
from kaibot.evaluation import side_runs as sr
from kaibot.strategies import momentum as mom

data, fx = _data, _fx
TREND = mom.VERSIONS["trend_momentum"]
HALF = replace(TREND, stop_part="half", profit_part="half")


def split_of(d, parts=None, paid=100.0, **kw):
    s = replace(HALF, **kw)
    lots = {"A": (paid, str(d.dates[1]), parts)}
    whole, part = split_exits(s, price_exits(s, d, len(d.dates) - 1, lots), lots)
    return whole.get("A") or (part.get("A") or [None])[0]


# ------------------------------------------------------------------ part sales


def test_the_first_stop_sells_half_and_the_rest_needs_a_further_fall_of_its_size():
    kw = {"stop_loss": 0.10}
    assert split_of(path([100, 100, 89]), **kw) == "half_stop"
    parts = {"stop": str(path([0] * 4).dates[3])}  # its half was sold in session 3, at a close of 88
    assert split_of(path([100, 100, 89, 88]), parts, **kw) is None  # still below the old level: not every day again
    assert split_of(path([100, 100, 89, 88, 79.3]), parts, **kw) is None
    assert split_of(path([100, 100, 89, 88, 79.2]), parts, **kw) == "stop_loss"  # 10% below 88: all the rest


def test_every_stop_starts_anew_from_the_close_of_that_sale():
    parts = {"stop": str(path([0] * 4).dates[3])}
    trail = {"trailing_stop": 0.10}
    assert split_of(path([100, 100, 120, 105]), parts, **trail) is None  # 120 was before the sale
    assert split_of(path([100, 100, 120, 105, 110, 99]), parts, **trail) == "trailing_stop"
    swings = {"stop_swings": 3}  # 6% of the price at the buy
    assert split_of(path([100, 100, 95, 93, 87.5]), parts, **swings) is None
    assert split_of(path([100, 100, 95, 93, 87.4]), parts, **swings) == "stop_swings"
    even = {"break_even": 0.10}
    assert split_of(path([100, 100, 112, 99, 98]), parts, **even) is None
    assert split_of(path([100, 100, 112, 99, 111, 100]), parts, **even) == "break_even"


def test_another_stop_does_not_sell_the_rest_the_day_after():
    d = path([100, 100, 130, 88, 87])
    every = {"stop_loss": 0.10, "break_even": 0.10, "trailing_stop": 0.10, "stop_swings": 3}
    assert split_of(d, {"stop": str(d.dates[3])}, **every) is None


def test_a_split_after_the_half_sale_is_no_fall():
    parts = {"stop": str(path([0] * 4).dates[3])}
    d = path([50, 50, 45, 44, 43], raw=[100, 100, 90, 88, 43])  # two for one before the last session
    assert split_of(d, parts, paid=50.0, stop_loss=0.10) is None
    d = path([50, 50, 45, 44, 39], raw=[100, 100, 90, 88, 39])
    assert split_of(d, parts, paid=50.0, stop_loss=0.10) == "stop_loss"


def test_take_profit_fires_once_and_the_rest_still_has_its_stops():
    d = path([100, 100, 130, 140])
    assert split_of(d, take_profit=0.25) == "half_profit"
    assert split_of(d, take_profit=0.25, profit_part="third") == "third_profit"
    done = {"profit": str(d.dates[2])}
    assert split_of(d, done, take_profit=0.25) is None
    assert split_of(path([100, 100, 130, 100]), done, take_profit=0.25, trailing_stop=0.2) == "half_stop"
    assert split_of(d, done, take_profit=0.25, max_hold=2) == "max_hold"  # sold whole, whatever the parts


@pytest.mark.parametrize("held,purpose,rest", [(100, "half_stop", 50), (3, "half_stop", 1), (1, "half_profit", 0),
                                               (3, "third_profit", 2), (100, "third_profit", 66),
                                               (1, "third_profit", 0), (100.4, "half_stop", 50)])
def test_whole_shares_are_left_and_one_share_is_sold(held, purpose, rest):
    (t,) = with_parts("x", [], {"A": [purpose, "why"]}, {"A": held})
    assert (t.shares, t.purpose, t.meta) == (rest, purpose if rest else "sell", {"why": "why"})


def test_a_whole_sale_wins_and_other_orders_of_the_name_give_way():
    t = lambda s, n, p: Target("x", s, n, p)  # noqa: E731
    plan = [t("S", 0, "sell"), t("A", 30, "resize"), t("B", 200, "resize"), t("N", 5, "buy")]
    parts = {s: ["half_stop", "w"] for s in ("S", "A", "B", "Z", "F")}
    got = with_parts("x", plan, parts, {"S": 10, "A": 100, "B": 100, "F": 8}, skip={"F"})
    assert [(g.symbol, g.shares, g.purpose) for g in got] == [
        ("S", 0, "sell"), ("A", 30, "half_stop"), ("B", 50, "half_stop"), ("N", 5, "buy")]


def fill(side, qty, px, session, sym="A", purpose=None, **kw):
    return ("fill", {"run_id": 1, "strategy": "s", "symbol": sym, "side": side, "qty": qty, "px": px, "fees": 0.0,
                     "session": session, **({"purpose": purpose} if purpose else {}), **kw})


def test_the_ledger_remembers_the_parts_and_books_a_holding_once_it_is_gone():
    log = [("run", {"run_id": 1, "amount": 1000.0}), fill("buy", 10, 10, "2026-01-05"),
           fill("sell", 2, 8, "2026-01-07", purpose="half_stop"), fill("sell", 3, 8, "2026-01-07", purpose="half_stop"),
           ("symbol_change", {"run_id": 1, "symbol": "A", "new_symbol": "B", "ex_date": "2026-01-08"})]
    s = Ledger.fold(log).book(1).sleeves[("s", "B")]
    assert s.parts == {"stop": "2026-01-07"} and s.realized == pytest.approx(-10) and s.qty == 5
    b = Ledger.fold([*log, fill("sell", 5, 13, "2026-01-09", "B"), fill("buy", 1, 10, "2026-01-12", "B")]).book(1)
    assert b.sold == [("s", "B", "2026-01-09", pytest.approx(5.0))]  # the whole holding: a gain
    assert b.sleeves[("s", "B")].parts is None and past_of(b, "s").sales == (("2026-01-09", "B", pytest.approx(5.0)),)
    assert past_of(b, "other").sales == ()


def test_the_rest_is_not_resized(data):
    k = next(k for k in range(I0, I1) if TREND.resize_week(data.day(k + 1)) and TREND.decision_day(data.day(k),
                                                                                                   data.day(k + 1)))
    free = replace(TREND, trend_exit=False, exit_top=1.0)
    names = [data.symbols[int(j)] for j in mom.ranking(*TREND.signals(data.view(k))[:2])[:2]]
    held, day = {s: (1.0, float(data.raw_c[k, data.col(s)])) for s in names}, data.day(k + 1)
    lots = {names[0]: (1.0, str(data.day(k)), {"profit": str(data.day(k))}), names[1]: (1.0, str(data.day(k)), None)}
    tl = decide_after_close(free, data, k, day, {s: 1.0 for s in names}, lots)
    assert tl.features["runs_on"] == [names[0]]
    from kaibot.engine.daily import builder_sizing
    p = builder_sizing(builder(free), tl, held, {}, data, k + 1, 100_000.0, 90_000.0)
    assert names[1] in dict(p.resize) and names[0] not in dict(p.resize)
    # R1-ENGINE-4: it is in the plan as it is, so the record does not call it left out for missing data
    assert names[0] not in p.left_out and names[0] not in p.cut and p.px[names[0]] == held[names[0]][1]


# ------------------------------------------------------------------ limits on new buys


def week_past(*v, amount=100.0):  # closes from Monday 5 January 2026 on
    days = [str(d) for d in np.arange("2026-01-05", "2026-04-01", dtype="datetime64[D]") if np.is_busday(d)]
    return Past(amount, tuple(zip(days, map(float, v), strict=False)))


def test_a_weeks_loss_pauses_until_monday_also_after_a_recovery():
    s = replace(TREND, week_loss=0.04)
    p = week_past(100, 96, 99, 99, 99, 95.05, 95.04)
    d = lambda n: date(2026, 1, n)  # noqa: E731
    assert [paused(s, p, d(n)) for n in (5, 6, 7, 8, 9)] == [None, None, *["week_loss"] * 3]
    assert [paused(s, p, d(n)) for n in (12, 13, 14)] == [None, None, "week_loss"]  # against Friday's 99
    assert paused(s, Past(100.0, (("2026-01-07", 95.0),)), d(8)) == "week_loss"  # the run began in this week
    assert paused(TREND, p, d(7)) is None


def test_a_months_loss_pauses_until_the_next_month():
    s = replace(TREND, month_loss=0.10)
    p = week_past(*[100] * 10, 90, *[95] * 9, 86, 85.4)
    assert paused(s, p, date(2026, 1, 19)) is None
    assert paused(s, p, date(2026, 1, 20)) == paused(s, p, date(2026, 1, 30)) == "month_loss"
    assert [paused(s, p, date(2026, 2, n)) for n in (2, 3, 4)] == [None, None, "month_loss"]  # against January's 95
    assert paused(s, week_past(*[100] * 20, 89), date(2026, 2, 3)) == "month_loss"


def test_the_week_across_new_year_is_one_week():
    p = Past(200.0, (("2025-12-26", 100.0), ("2025-12-30", 95.0)))
    assert paused(replace(TREND, week_loss=0.05), p, date(2026, 1, 2)) == "week_loss"


def test_a_row_of_losing_sales_pauses_five_sessions_and_starts_again():
    s = replace(TREND, losing_sales=3)
    days = [d for d, _ in week_past(*[100] * 40).closes]

    def why(sales, i):  # the plan of session i, with every close before it
        return paused(s, replace(week_past(*[100] * i), sales=tuple((days[k], f"S{n}", r) for n, (k, r) in
                                                                    enumerate(sales))), date.fromisoformat(days[i]))
    row = [(1, -1), (2, -1), (4, -1)]
    assert [why(row, i) for i in (4, 5, 9, 10)] == [None, "losing_sales", "losing_sales", None]
    assert why([(1, -1), (2, 0.0), (4, -1), (4, -1)], 5) is None  # no loss ends the row
    assert why([(1, -1), (2, -1), (4, -1), (4, 5)], 5) is None  # of one session the winner counts first
    assert why([(4, -1), (4, 5), (4, -1), (4, -1)], 5) == "losing_sales"
    assert why([*row, (5, -1), (6, -1)], 11) is None and why([*row, (5, -1), (6, -1), (9, -1)], 11) == "losing_sales"


@pytest.mark.parametrize("n,want", [(None, "SARBN"), (9, "SARBN"), (4, "SARB"), (3, "SAR"), (1, "SA"), (2, "SA")])
def test_sales_and_trims_always_go_out_and_count_first(n, want):
    held = {"S": 5, "A": 5, "R": 5}
    plan = [Target("x", s, q, p) for s, q, p in (("S", 0, "sell"), ("A", 2, "half_stop"), ("R", 9, "resize"),
                                                 ("B", 3, "buy"), ("N", 3, "buy"))]
    assert "".join(t.symbol for t in at_most(plan, held, n)) == want


def test_a_sold_stock_waits_and_another_takes_its_place(data):
    s = replace(TREND, rebuy_wait=5, new_names=2)
    k = next(k for k in range(I0 + 6, I1) if len((decide_after_close(TREND, data, k, data.day(k + 1), {}) or
                                                  mom.TargetList("x", None, {})).weights) > 3)
    decide = lambda n: decide_after_close(  # noqa: E731
        s, data, k, data.day(k + 1), {}, {}, Past(1.0, sales=((str(data.day(k + 1 - n)), first[0], 1.0),)))
    first = list(decide_after_close(TREND, data, k, data.day(k + 1), {}).weights)
    assert list(decide(6).weights) == first[:2]  # five sessions out, then it may
    assert list(decide(5).weights) == first[1:3] == list(decide(1).weights)


# ------------------------------------------------------------------ the profile


def test_the_profiles_settings_reach_the_rule_and_the_defaults_change_nothing():
    off = {"rebuy_wait_days": None, "stop_sell_part": "all", "profit_sell_part": "all", "week_loss_pct": None,
           "month_loss_pct": None, "losing_sales_max": None, "orders_max": 120}
    assert one(off).strategy == TREND
    for rule in ("trend_momentum", "mom_12_1_band"):
        s = one({"rule": rule, "rebuy_wait_days": 10, "stop_sell_part": "half", "profit_sell_part": "third",
                 "week_loss_pct": 4.5, "month_loss_pct": 8, "losing_sales_max": 5, "orders_max": 7}).strategy
        assert (s.rebuy_wait, s.stop_part, s.profit_part, s.week_loss, s.month_loss, s.losing_sales, s.orders) == \
            (10, "half", "third", 0.045, 0.08, 5, 7)


@pytest.mark.parametrize("bad", [{"rebuy_wait_days": 0}, {"rebuy_wait_days": 251}, {"rebuy_wait_days": 1.5},
                                 {"stop_sell_part": "third"}, {"stop_sell_part": None}, {"profit_sell_part": "quarter"},
                                 {"week_loss_pct": 0.5}, {"week_loss_pct": 41}, {"month_loss_pct": 61},
                                 {"month_loss_pct": True}, {"losing_sales_max": 1}, {"losing_sales_max": 21},
                                 {"orders_max": 0}, {"orders_max": 121}, {"orders_max": None}])
def test_a_bad_value_is_refused(bad):
    with pytest.raises(ValueError):
        one(bad)


# ------------------------------------------------------------------ the replay, the live path and side runs


STOP = {"stop_loss": 0.04, "trailing_stop": 0.06, "take_profit": 0.06}
EVERY = {
    "parts": replace(TREND, stop_part="half", profit_part="third", **STOP),
    "wait": replace(TREND, rebuy_wait=20, **STOP),
    "week": replace(TREND, week_loss=0.004, **STOP),
    "month": replace(TREND, month_loss=0.005),
    "row": replace(TREND, losing_sales=2, **STOP),
    "orders": replace(TREND, orders=2, **STOP),
    "all": replace(TREND, stop_part="half", profit_part="half", rebuy_wait=10, week_loss=0.004, month_loss=0.02,
                   losing_sales=3, orders=4, **STOP),
}


def live(data, s, tmp_path, crash=None):
    ref = reference(data, s, builder(s))
    h = Harness(data, s, builder(s), tmp_path, crash=crash)
    h.run()
    assert venue_orders(h.broker) == venue_orders(ref.broker) and venue_fills(h.broker) == venue_fills(ref.broker)
    return ref, h


@pytest.mark.parametrize("which", EVERY)
def test_the_live_path_and_the_replay_agree_and_the_setting_bites(data, tmp_path, which):
    s = EVERY[which]
    ref, h = live(data, s, tmp_path)
    off = replace(s, stop_part="all", profit_part="all", rebuy_wait=None, week_loss=None, month_loss=None,
                  losing_sales=None, orders=None)
    assert venue_fills(ref.broker) != venue_fills(reference(data, off, builder(off)).broker)
    sends = [b for *_, b in h.journal.entries(kinds=("md_send",))]
    if which in ("week", "month", "row"):
        why = {"week": "week_loss", "month": "month_loss", "row": "losing_sales"}[which]
        held_back = [b for b in sends if b.get("paused")]
        assert held_back and {b["paused"]["why"] for b in held_back} == {why}
        assert any(b["paused"]["due"] for b in held_back)
        days = {b["session"] for b in held_back}
        assert not [f for f in venue_fills(h.broker) if f[0] in days and f[2] == "buy"]
        assert [f for f in venue_fills(h.broker) if f[0] in days and f[2] == "sell"]  # it never stops a sale
    if which == "orders":
        by_day = {}
        for d, _, side, *_ in venue_orders(h.broker):
            by_day.setdefault(d, []).append(side)
        assert all(len(v) <= 2 or set(v) == {"sell"} for v in by_day.values())
        assert any(len(v) > 2 for v in by_day.values())


@pytest.mark.parametrize("kw", [{"losing_sales": 2, "stop_loss": 0.05, "max_names": 3},
                                {"week_loss": 0.01, "stop_loss": 0.03, "max_names": 8}])
def test_a_postponed_buy_that_no_longer_fits_is_left_out_of_the_replay_too(data, tmp_path, kw):
    """Audit 8, F2: the replay and the side runs bought what the live path's check for carried buys drops."""
    s = replace(TREND, size_by="score", **kw)
    ref, h = live(data, s, tmp_path)
    left = [(b["session"], sym) for k, b in h.events if k == "multi_day_carry"
            for sym, why in b["skipped"].items() if why == "above the per-name cap at the last close"]
    assert left
    assert not [f for f in ref.fills if f["side"] == "buy" and (str(data.day(f["i"])), f["symbol"]) in left]


def test_without_a_pause_nothing_is_carried(data):
    for which in ("parts", "wait", "orders"):
        assert reference(data, EVERY[which], builder(EVERY[which])).carried == []
    assert reference(data, EVERY["week"], builder(EVERY["week"])).carried


def test_no_holding_is_sold_in_part_more_than_once_for_each_kind(data):
    ref = reference(data, EVERY["parts"], builder(EVERY["parts"]))
    seen, qty, kinds = {}, {}, set()
    for f in ref.ledger.entries:
        if f[0] != "fill":
            continue
        e = f[1]
        s = e["symbol"]
        if e["side"] == "buy":
            assert not seen.get(s), "the rest of a part sale was added to"
            qty[s] = qty.get(s, 0) + e["qty"]
            continue
        if (p := e.get("purpose")) in PART_SALES:
            kind, share = PART_SALES[p]
            assert kind not in seen.setdefault(s, set()) and qty[s] - e["qty"] == int(qty[s] * (1 - share) + 1e-9)
            seen[s].add(kind)
            kinds.add(kind)
        elif seen.get(s) and e["reason"] not in ("cash_in_lieu",):
            assert e["qty"] == qty[s]  # the rest goes whole
        qty[s] -= e["qty"]
        if qty[s] <= 0:
            seen.pop(s, None)
    assert kinds == {"stop", "profit"}


@pytest.mark.parametrize("where", ["after_decision", "after_send", "before_booking"])
def test_a_restart_every_few_days_changes_nothing(data, tmp_path, where):
    _, h = live(data, EVERY["all"], tmp_path / "a", crash={where: set(range(I0, I1, 3))})
    assert h.restarts > 10
    _, whole = live(data, EVERY["all"], tmp_path / "b")
    assert h.account.lots(TREND.name) == whole.account.lots(TREND.name)
    assert h.account.past(TREND.name) == whole.account.past(TREND.name)


def test_a_part_whose_sale_was_booked_late_is_not_sold_twice(data, tmp_path):
    s = EVERY["parts"]
    h = Harness(data, s, builder(s), tmp_path)
    h.run()
    sym, kind = next((sym, next(iter(lot[2]))) for sym, lot in h.account.lots(s.name).items() if lot[2])
    day = data.day(I1)
    dec = {"part_exits": {sym: [f"half_{kind}", "why"]}}
    h.live._due_exits = lambda *a: ({}, dec["part_exits"])
    h.live._plan_base = lambda *a: {"targets": []}
    assert h.live._plan(h.live.rules[0], day, 1)["targets"] == []
    dec["part_exits"] = {sym: [f"half_{({'stop', 'profit'} - {kind}).pop()}", "why"]}
    assert [t[0] for t in h.live._plan(h.live.rules[0], day, 1)["targets"]] == [sym]  # the other kind still is


def test_a_missed_window_never_cancels_a_part_sale(data, tmp_path):
    s = EVERY["parts"]
    for d in "ab":
        (tmp_path / d).mkdir()
    _, whole = live(data, s, tmp_path / "a")
    dec = [b for *_, b in whole.journal.entries(kinds=("md_decision",)) if b.get("part_exits")]
    i = next(i for b in dec if I0 < (i := data.index_of(date.fromisoformat(b["fill_session"]))) < I1)
    h = Down(data, s, builder(s), tmp_path / "b")
    h.days = frozenset({i})
    h.run()
    got = {b["fill_session"]: b for *_, b in h.journal.entries(kinds=("md_decision",))}[str(data.day(i))]["part_exits"]
    fills = [b for *_, b in h.journal.entries(kinds=("fill",)) if b["session"] == str(data.day(i + 1))]
    assert got and set(got) <= {b["symbol"] for b in fills if b["side"] == "sell"}
    for sym in got:
        assert len([b for *_, b in h.journal.entries(kinds=("fill",)) if b["symbol"] == sym
                    and b.get("purpose") == got[sym][0] and b["session"] <= str(data.day(i + 3))]) <= 1


def due(entries, held):
    live = object.__new__(ld.LiveDaily)
    live._entries = lambda kind: [{"run_id": 1, "strategy": "r", **b} for k, b in entries if k == kind]
    return live._due_exits("r", date(2026, 8, 6), 1, held)


def test_what_is_still_due_after_missed_windows():
    def dec(day, **kw):
        return "md_decision", {"fill_session": f"2026-08-0{day}", **kw}

    half, third = ["half_stop", "trailing_stop"], ["third_profit", "take_profit"]
    mon, tue = dec(4, exits={"A": "stop_loss"}, part_exits={"B": half}), dec(5, part_exits={"B": third, "C": third})
    assert due([mon, tue], "ABC") == ({"A": "stop_loss"}, {"B": half, "C": third})  # the larger part, not the later
    assert due([dec(4, part_exits={"B": third}), dec(5, part_exits={"B": half})], "B")[1] == {"B": half}
    profit = ["half_profit", "take_profit"]
    assert due([dec(4, part_exits={"B": half}), dec(5, part_exits={"B": profit})], "B")[1] == {"B": half}
    assert due([mon, ("md_send", {"session": "2026-08-04"}), tue], "ABC") == ({}, {"B": third, "C": third})
    new = [("symbol_change", {"symbol": "A", "new_symbol": "AA"}),
           ("stock_merger", {"symbol": "B", "new_symbol": "BB"})]
    assert due([mon, tue, *new], ["AA", "BB", "C"]) == ({"AA": "stop_loss"}, {"BB": half, "C": third})
    assert due([mon, *new], "AB")[0] == {"A": "stop_loss"}  # still held under the name it was decided for
    late = dec(5, part_exits={"BB": third})  # decided again under the new ticker: still the larger one
    assert due([mon, late, *new], ["AA", "BB"])[1] == {"BB": half}
    assert due([dec(4, part_exits={"B": third}), dec(5, part_exits={"BB": half}), *new], ["BB"])[1] == {"BB": half}


def test_the_alarm_names_a_stop_whose_window_was_missed(data, tmp_path):
    s = EVERY["parts"]
    h = Harness(data, s, builder(s), tmp_path)
    h.run()
    day, live = data.day(I1), h.live
    held = {sym: q for sym, (q, _) in h.account.held(s.name).items() if q >= 4}
    a, b = list(held)[:2]
    live._due_exits = lambda *x: ({a: "stop_loss"}, {b: ["half_stop", "trailing_stop"]})
    live._send_entry, live._decision_for, live.orders_of = lambda *x: None, lambda *x: {"target": None}, lambda *x: []
    live._window_left, live._unsent_said = lambda now: 0, None
    h.events.clear()
    live._unsent_sales(day)
    (said,) = [e for k, e in h.events if k == "multi_day_error"]
    assert {(x[1], x[3]) for x in said["sales"]} == {(a, 0), (b, held[b] // 2)}
    lots = live._lots(live.rules[0], held)  # the part's sale is booked meanwhile: no longer named
    live._lots = lambda *x: {**lots, b: (*lots[b][:2], {"stop": str(day)})}
    live._unsent_said = None
    h.events.clear()
    live._unsent_sales(day)
    assert [x[1] for k, e in h.events if k == "multi_day_error" for x in e["sales"]] == [a]


SIDE = {"stop_loss_pct": 4, "trailing_stop_pct": 6, "take_profit_pct": 6, "stop_sell_part": "half",
        "profit_sell_part": "third",
        "rebuy_wait_days": 10, "week_loss_pct": 1, "month_loss_pct": 5, "losing_sales_max": 3, "orders_max": 4}


def test_a_side_run_carries_the_state_from_evening_to_evening(fx, monkeypatch):
    d, i0 = fx
    monkeypatch.setattr(sr, "MAX_SESSIONS", 60)
    srv = Server(custom(d, i0, **SIDE))
    for i in range(i0 + 5, i0 + 41, 5):
        evening(srv, d, i)
    rule, pol, p = sr.rule_for(srv.runs[1], srv.runs[1]["versions"][0], False)
    assert (rule.strategy.stop_part, rule.strategy.orders, rule.strategy.week_loss) == ("half", 4, 0.01)
    ref = run_daily(rule.strategy, pr.profile_view(p, d), pol, i0, i0 + 40, equity0=25_000.0, builder=rule.builder,
                    keep_open=True)
    fills = [(x["symbol"], x["side"], x["qty"]) for day in srv.days[1] for x in day["ledger"] if x["kind"] == "fill"]
    assert fills == [(f["symbol"], f["side"], f["qty"]) for f in ref.fills]
    assert any(e.get("purpose") in PART_SALES for k, e in ref.ledger.entries if k == "fill")
    st = srv.runs[1]["state"]["past"]
    assert st["amount"] == 25_000.0 and [tuple(x[:2]) for x in st["sales"]] == \
        [x[:2] for x in ref.state.past.sales] and len(st["closes"]) == min(41, 40)


def test_a_book_recorded_before_these_settings_is_still_read():
    old = {"v": 1, "equity": 90.0, "cash": 10.0, "positions": [
        {"symbol": "A", "qty": 1, "cost": 80.0, "mark": 80.0, "entry": "2026-01-05", "fill": 80.0, "mid": 80.0,
         "half": 0.0, "imp": 0.0, "risk": 1.0, "equity": 90.0, "dividends": 0.0}], "target": None, "pending": [],
        "plan": None}
    st = sr.state_from(old)
    assert isinstance(st, DayState) and st.past is None and st.positions[0].parts is None and st.part_sales == {}
