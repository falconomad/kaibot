"""#546 (weekly mutation testing), target `decision` (engine/daily.py): the decision core shared by the research
runner and the live daily path, function by function: the momentum book limits and builder, `ended_buys` (how
the latest decision's buys ended), `carry_targets` (#363: what is sent again between two decisions),
`plan_session` and `builder_sizing`. Written for the survivors of the weekly run (#546, 7 Dec 2026)."""

from __future__ import annotations

import math
from datetime import date
from types import SimpleNamespace

import numpy as np
import pytest

from kaibot.engine import daily_report as dr
from kaibot.engine.daily import (
    CARRY,
    UNBOOKED,
    DailyData,
    Plan,
    builder_sizing,
    carry_targets,
    ended_buys,
    momentum_builder,
    momentum_limits,
    plan_session,
)
from kaibot.engine.lease import NOT_PROVED
from kaibot.engine.orders import OrderRecord, St
from kaibot.engine.targets import Target
from kaibot.risk.gate import BOOK_HARD_CEILINGS
from kaibot.strategies.base import TargetList

RULE = SimpleNamespace(atr_risk=0.002, max_names=25, market_filter=False)
POL = SimpleNamespace(max_position_pct=15)


# ------------------------------------------------------------------ momentum_limits, momentum_builder
def test_momentum_limits_are_the_rules_own_within_the_hard_ceilings():
    lim = momentum_limits(RULE, POL, 80)
    assert (lim.atr_risk_pct, lim.max_name_pct, lim.max_gross_pct, lim.max_overnight_pct, lim.max_names,
            lim.max_index_pct) == (0.2, 15.0, 80.0, 80.0, 25, 0.0)
    assert isinstance(lim.max_names, int) and isinstance(lim.max_gross_pct, float)
    # the rest are the hard ceilings: the sector cap, the cash floor, the gap cap
    assert (lim.max_sector_pct, lim.min_cash_pct, lim.max_gap_loss_pct) == (
        BOOK_HARD_CEILINGS.max_sector_pct, BOOK_HARD_CEILINGS.min_cash_pct, BOOK_HARD_CEILINGS.max_gap_loss_pct)


def test_momentum_builder_is_the_ranked_fill_with_the_rules_k_the_buffer_and_the_reserve():
    b = momentum_builder(RULE, POL, 80)
    assert (b.k, b.band, b.fill, b.cash_reserve, b.index_symbol) == (0.002, 0.10, "ranked", 0.03, None)
    assert b.limits == momentum_limits(RULE, POL, 80)


# ------------------------------------------------------------------ ended_buys
S1, S2, S3 = "2026-08-03", "2026-08-04", "2026-08-05"
_n = [0]


def rec(symbol, side="buy", state=St.FILLED, session=S1, purpose="target", strategy="mom", booked=0.0, cum=None,
        reason=None, created="", **kw):
    _n[0] += 1
    r = OrderRecord(coid=f"kb7-{strategy}-{symbol}-{session.replace('-', '')}-{purpose}-{_n[0]}", strategy=strategy,
                    symbol=symbol, side=side, qty=10.0, purpose=purpose, session=session, state=state,
                    booked=booked, cum=booked if cum is None else cum, reason=reason, created=created, **kw)
    return r


def om(*records, failsafe=None):
    return SimpleNamespace(orders={r.coid: r for r in records}, failsafe_sales=failsafe or {})


def ended(*records, since=S1, before=S3, **kw):
    return ended_buys(om(*records), "mom", since, before, **kw)


def test_the_latest_buy_of_the_window_wins_and_other_rules_and_sessions_are_left_out():
    assert ended(rec("A", state=St.CANCELED, session=S1), rec("A", state=St.FILLED, session=S2, booked=10)) == {
        "A": "filled"}
    # order by session, then the intent's time within a session
    assert ended(rec("B", state=St.FILLED, created="2026-08-03T19:51", booked=10),
                 rec("B", state=St.EXPIRED, created="2026-08-03T19:50")) == {"B": "filled"}
    assert ended(rec("C", strategy="other"), rec("D", session=S3), rec("E", session="2026-08-02")) == {}
    assert ended(rec("F", session=S1), since=S1, before=S1) == {}  # `before` is excluded


def test_a_buy_refused_as_lost_or_unproved_does_not_count():
    assert ended(rec("A", state=St.REJECTED, reason="lost: never reached the venue")) == {}
    assert ended(rec("A", state=St.REJECTED, reason=f"403: fenced: {NOT_PROVED}")) == {}
    assert ended(rec("A", state=St.REJECTED, reason="429: not taken (rate limit): slow down")) == {}
    assert ended(rec("A", state=St.REJECTED, reason="insufficient buying power")) == {"A": "rejected"}
    assert ended(rec("A", state=St.REJECTED)) == {"A": "rejected"}


def test_a_buy_the_watchdog_cancelled_does_not_count():
    r = rec("A", state=St.CANCELED, order_id="o1", ids=["o1", "leg"], client_ids=["alias"])
    for mark in (r.coid, "o1", "leg", "alias"):
        assert ended(r, failsafe_cancels=[mark]) == {}
    assert ended(r, failsafe_cancels=["other"]) == {"A": "canceled"}
    assert ended(r) == {"A": "canceled"}
    f = rec("B", state=St.FILLED, order_id="o2", booked=10)
    assert ended(f, failsafe_cancels=["o2"]) == {"B": "filled"}  # only a cancel is the watchdog's


def test_a_sale_in_the_window_marks_the_name_sold():
    assert ended(rec("A", booked=10), rec("A", side="sell", session=S2)) == {"A": "sold"}
    assert ended(rec("A", side="sell", session=S3)) == {}  # on `before`: not in the window
    assert ended(rec("A", side="sell", session="2026-08-02")) == {}


def test_a_stop_is_a_sale_once_it_sold_up_to_and_including_before():
    assert ended(rec("A", side="sell", purpose="stop", session=S3, booked=10)) == {"A": "sold"}
    assert ended(rec("A", side="sell", purpose="stop", session=S2, booked=0.0)) == {}  # resting
    assert ended(rec("A", side="sell", purpose="stop", session="2026-08-06", booked=10)) == {}
    assert ended(rec("A", side="sell", purpose="stop", session="2026-08-02", booked=10)) == {}
    assert ended(rec("A", side="buy", purpose="stop", session=S2, booked=10)) == {}  # a buy stop is no buy


def test_a_finished_buy_with_unbooked_fills_is_unbooked():
    assert ended(rec("A", state=St.FILLED, booked=4, cum=10)) == {"A": UNBOOKED}
    assert ended(rec("A", state=St.PARTIAL, booked=4, cum=10)) == {"A": "partially_filled"}  # still working
    assert ended(rec("A", state=St.FILLED, booked=10, cum=10)) == {"A": "filled"}


def test_a_failsafe_sale_of_the_rule_in_the_window_marks_the_name_sold():
    fs = {"a1": ({"session": S3, "symbol": "A"}, [("mom", "5"), ("other", 2.0)], set())}
    assert ended_buys(om(rec("A", booked=10), failsafe=fs), "mom", S1, S3) == {"A": "sold"}
    other = {"a1": ({"session": S2, "symbol": "A"}, [("other", 5.0), ("mom", 0.0)], set())}
    assert ended_buys(om(failsafe=other), "mom", S1, S3) == {}
    late = {"a1": ({"session": "2026-08-06", "symbol": "A"}, [("mom", 5.0)], set())}
    assert ended_buys(om(failsafe=late), "mom", S1, S3) == {}
    early = {"a1": ({"session": "2026-08-02", "symbol": "A"}, [("mom", 5.0)], set())}
    assert ended_buys(om(failsafe=early), "mom", S1, S3) == {}
    assert ended_buys(SimpleNamespace(orders={}), "mom", S1, S3) == {}  # a manager without the record


def test_shares_lost_since_the_decision_mark_the_name_sold():
    buy = rec("A", booked=10)
    assert ended(buy, base={"A": 5}, held={"A": 15}) == {"A": "filled"}
    assert ended(buy, base={"A": 5}, held={"A": 14}) == {"A": "sold"}
    assert ended(base={"B": 5}, held={}) == {"B": "sold"}  # a name of the base no longer held
    assert ended(base={"B": 5}, held={"B": 5.0000001}) == {}
    assert ended(buy, base={"A": 5}) == {"A": "filled"}  # without `held` only the orders are read


# ------------------------------------------------------------------ carry_targets
@pytest.fixture(scope="module")
def data():
    m, _ = dr.load_fixture()
    return DailyData.from_market(m)


def rule(data, *, universe=None, score=None, sell=None, market_filter=False):
    n = len(data.symbols)
    u = np.ones(n, dtype=bool) if universe is None else universe
    s = np.ones(n) if score is None else score

    def signals(v):
        return s, u, (lambda j: (sell or {}).get(data.symbols[j]))

    return SimpleNamespace(signals=signals, market_filter=market_filter)


def carry(data, plan, held=None, *, ended=None, fill_i=300, k=305, **kw):
    return carry_targets(rule(data, **kw), "mom", plan, held or {}, data, fill_i, k, ended or {})


def test_carry_sends_the_plans_buys_still_missing_at_the_plans_own_shares(data):
    plan = [("P00", 50, "buy"), ("P01", 30, "resize"), ("P02", 20, CARRY), ("P03", 0, "sell"), ("P04", 10, "buy")]
    out, note = carry(data, plan, {"P00": 10, "P04": 10})
    assert out == [Target("mom", "P00", 50, CARRY, {"why": CARRY}), Target("mom", "P01", 30, CARRY, {"why": CARRY}),
                   Target("mom", "P02", 20, CARRY, {"why": CARRY})]
    assert note == {"of": str(data.day(300)), "carried": [["P00", 50, 10.0], ["P01", 30, 0.0], ["P02", 20, 0.0]],
                    "skipped": {}, "risk_off": False}


def test_carry_nothing_wanted_is_no_note(data):
    assert carry(data, [("P00", 50, "buy")], {"P00": 50}) == ([], {})
    assert carry(data, [("P00", 50, "sell")]) == ([], {})


def test_carry_market_filter_off_skips_every_buy(data):
    spy = data.spy
    # the fixture's SPY at k: whether it is above its 200-day average decides; compare with the rule's own check
    from kaibot.strategies.momentum import SMA_MARKET, market_on

    for k in (305, 450, 520):
        v = data.view(k)
        on = market_on(v.close(SMA_MARKET)[:, v.spy])
        out, note = carry(data, [("P00", 50, "buy"), ("P01", 5, "buy")], k=k, market_filter=True)
        if on:
            assert [t.symbol for t in out] == ["P00", "P01"] and note["risk_off"] is False
        else:
            assert out == [] and note == {"of": str(data.day(300)), "carried": [], "risk_off": True,
                                          "skipped": {"P00": "market filter off", "P01": "market filter off"}}
    assert spy == 30


def test_carry_reasons_in_their_order(data):
    plan = [("ZZZ", 5, "buy"), ("P08", 5, "buy"), ("P01", 5, "buy"), ("P02", 5, "buy"), ("P03", 5, "buy"),
            ("P04", 5, "buy"), ("P05", 5, "buy"), ("P06", 5, "buy"), ("P07", 5, "buy")]
    ended_ = {"P01": "sold", "P02": UNBOOKED, "P03": "canceled", "P04": "rejected", "P08": "sold",
              "P05": "filled"}
    out, note = carry(data, plan, ended=ended_, fill_i=527, k=530)
    assert note["skipped"] == {"ZZZ": "not in the daily view", "P08": "no bar on the fill day",
                               "P01": "sold since the decision",
                               "P02": "a fill the venue reported is not booked yet", "P03": "order canceled",
                               "P04": "order rejected"}
    assert [t.symbol for t in out] == ["P05", "P06", "P07"]


def test_carry_a_split_since_the_fill_session_is_not_carried(data):
    j = data.col("P26")
    assert data.split[400, j] == 4.0
    out, note = carry(data, [("P26", 5, "buy"), ("P00", 5, "buy")], fill_i=399, k=401)
    assert note["skipped"] == {"P26": "split since the decision"} and [t.symbol for t in out] == ["P00"]
    out, note = carry(data, [("P26", 5, "buy")], fill_i=400, k=402)  # the split was on the fill day: sized for it
    assert note["skipped"] == {} and [t.symbol for t in out] == ["P26"]
    out, note = carry(data, [("P26", 5, "buy")], fill_i=397, k=399)  # before the split
    assert note["skipped"] == {}


def test_carry_the_rules_own_universe_score_and_buy_conditions(data):
    n = len(data.symbols)
    u = np.ones(n, dtype=bool)
    u[data.col("P01")] = False
    s = np.ones(n)
    s[data.col("P02")] = math.nan
    plan = [("P01", 5, "buy"), ("P02", 5, "buy"), ("P03", 5, "buy"), ("P04", 5, "buy")]
    out, note = carry(data, plan, universe=u, score=s, sell={"P03": "below its 100-day average"})
    assert note["skipped"] == {"P01": "not buyable: universe", "P02": "not buyable: no score",
                               "P03": "not buyable: below its 100-day average"}
    assert [t.symbol for t in out] == ["P04"]


# ------------------------------------------------------------------ plan_session, builder_sizing
def test_plan_session_without_a_list_sends_the_pending_sales():
    plan, targets = plan_session(None, None, "mom", {}, {"A": "stop", "B": "rank"}, None, 5, 1.0, 1.0)
    assert plan is None
    assert targets == [Target("mom", "A", 0, "sell", {"why": "stop"}), Target("mom", "B", 0, "sell", {"why": "rank"})]


def test_plan_session_orders_sales_resizes_and_buys_and_leaves_out_a_forced_resize(monkeypatch):
    from kaibot.engine import daily

    p = Plan(sell={"S": "rank"}, resize=[("R1", 12.0), ("R2", 7.0)], buy=[("B", 3.0)])
    monkeypatch.setattr(daily, "builder_sizing", lambda *a: p)
    tl = TargetList("mom", date(2026, 8, 4), {})
    plan, targets = plan_session(None, tl, "mom", {}, {}, None, 5, 1.0, 1.0, forced={"R2"})
    assert plan is p
    assert targets == [Target("mom", "S", 0, "sell", {"why": "rank"}), Target("mom", "R1", 12, "resize", {"why": 12.0}),
                       Target("mom", "B", 3, "buy", {"why": 3.0})]


def test_builder_sizing_on_the_fixture(data):
    i = 450
    k = i - 1
    b = momentum_builder(RULE, POL, 100)
    held = {"P00": (20.0, float(data.px[k, data.col("P00")])), "P01": (30.0, 1.0), "P05": (5.0, 1.0)}
    tl = TargetList("mom", data.day(i), {"P00": 1.0, "P02": 1.0, "P03": 1.0, "P04": 1.0},
                    features={"sell": {"P01": "rank"}})
    plan = builder_sizing(b, tl, held, {"P05": "stop", "P04": "split"}, data, i, 100_000.0, 100_000.0)
    # sales: P01 (the list's reason), P05 (pending, kept with its own reason); P04 is pending and not bought
    assert plan.sell == {"P01": "rank", "P05": "stop"}
    assert [s for s, _ in plan.buy] == ["P02", "P03"] and all(q >= 1 for _, q in plan.buy)
    assert [s for s, _ in plan.resize] in ([], ["P00"])
    assert plan.basis_gaps == ["P01", "P05"]  # their marks are not the sizing close; P00's is
    assert plan.skipped == 0 and plan.guarded == {}
    # sizes: equity x k / ATR, whole, under the 15% name cap and the price
    for s, q in plan.buy:
        j = data.col(s)
        atr, px = float(data.atr20[k, j]), float(data.px[k, j])
        assert q == min(math.floor(100_000 * 0.002 / atr), math.floor(15_000 / px))


def test_carry_a_forward_split_since_the_fill_session_journals_its_skip(data):
    """#1308 (Amendment 12 item 6): a buy still short on the plan's basis whose holding a forward split lifted above
    the plan's old-basis target (here 3 held x 4 = 12 > 5) is skipped with its reason, not dropped silently. Nothing
    is carried either way; a plan already complete on its own basis stays no note."""
    j = data.col("P26")
    assert data.split[400, j] == 4.0
    out, note = carry(data, [("P26", 5, "buy")], {"P26": 12}, fill_i=399, k=401)
    assert out == [] and note["skipped"] == {"P26": "split since the decision"}
    assert carry(data, [("P26", 5, "buy")], {"P26": 20}, fill_i=399, k=401) == ([], {})  # 5 x 4: complete
