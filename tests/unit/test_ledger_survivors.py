"""#546 (weekly mutation testing): `engine/ledger.py`, the rules the ledger's tests passed through without pinning
(the weekly run 47782157104: 216 survivors). Pure folds, so every expectation is a number worked out by hand:

- a fill: a buy's cost and cash with its fees, a sale's realised result (also of shares the ledger never had), the
  realised result per strategy, the last share's removal, the refusals (zero or negative quantity, a price at or
  below zero, any value or cash a float cannot hold) and what the refusal's log line names;
- an imported position, a dividend (per share or an amount split by shares, per strategy), a split with and without
  cash in lieu, a spin-off (also of a parent already sold), a symbol change and a stock merger;
- the day's close (`mark`): its full record, the positions it lists, the day's realised result;
- a corporate action without a ref is booked once by its own fields;
- `fees_from_activities`, `actions_from_activities` and `actions_from_daily_store`: which rows are read, and how.
"""

from __future__ import annotations

import logging
import math
from dataclasses import asdict

import pandas as pd
import pytest

from kaibot.engine.ledger import Action, Ledger, actions_from_activities, actions_from_daily_store, fees_from_activities

RUN = 3
BIG = 1e308


def lg_with(amount=10_000.0, *entries, **run_kw):
    lg = Ledger()
    lg.apply("run", {"run_id": RUN, "amount": amount, **run_kw})
    for kind, body in entries:
        lg.apply(kind, {"run_id": RUN, **body})
    return lg


def buy(sym, qty, px, strategy="trend", fees=0.0, **kw):
    return "fill", {"strategy": strategy, "symbol": sym, "side": "buy", "qty": qty, "px": px, "fees": fees, **kw}


def sell(sym, qty, px, strategy="trend", fees=0.0, **kw):
    return "fill", {"strategy": strategy, "symbol": sym, "side": "sell", "qty": qty, "px": px, "fees": fees, **kw}


def apply(lg, kind, **body):
    lg.apply(kind, {"run_id": RUN, **body})


# ------------------------------------------------------------------ the run and the book
def test_a_run_opens_a_book_with_its_id_and_the_brokers_starting_cash():
    lg = lg_with(5_000.0, broker_cash0=4_321.0)
    b = lg.book(RUN)
    assert b.run_id == RUN and b.amount == 5_000.0 and b.cash == 5_000.0 and b.broker_cash0 == 4_321.0
    assert lg_with().book(RUN).broker_cash0 is None
    assert lg.book(None) is None and lg.book(str(RUN)) is b


def test_the_start_equity_is_the_last_close_even_when_something_was_booked_after_it():
    lg = lg_with(10_000.0)
    assert lg.start_equity(RUN) == 10_000.0 and lg.start_equity(99) is None
    apply(lg, "mark", session="2026-12-01", prices={})
    apply(lg, "fee", amount=-2.0, date="2026-12-02", ref="f1")
    assert lg.book(RUN).equity({}) == 9_998.0
    assert lg.start_equity(RUN) == 10_000.0


def test_the_snapshot_names_cash_sleeves_by_strategy_and_symbol_and_closes_with_their_change():
    lg = lg_with(1_000.0, buy("AAPL", 2, 10.0, strategy="band", session="s1"))
    apply(lg, "mark", session="s1", prices={"band|AAPL": 12.0})
    snap = lg.snapshot(RUN)
    assert set(snap) == {"cash", "sleeves", "closes"}
    assert snap["cash"] == 980.0
    assert list(snap["sleeves"]) == ["band|AAPL"]
    assert snap["sleeves"]["band|AAPL"]["qty"] == 2
    assert snap["closes"][0]["change"] == pytest.approx(4.0)


def test_equity_takes_the_prices_given_before_the_mark_and_the_cost():
    lg = lg_with(1_000.0, buy("AAPL", 2, 10.0), buy("MSFT", 1, 50.0))
    apply(lg, "mark", session="s1", prices={"trend|AAPL": 11.0})  # MSFT unpriced: held at its cost
    b = lg.book(RUN)
    assert b.equity({}) == pytest.approx(1_002.0)
    assert b.equity({("trend", "AAPL"): 15.0}) == pytest.approx(1_010.0)
    assert b.equity({("trend", "MSFT"): 40.0}) == pytest.approx(992.0)


def test_holders_are_the_sleeves_with_shares_even_a_fraction():
    lg = lg_with(1_000.0, buy("AAPL", 0.5, 10.0, strategy="a"), ("position", {"strategy": "b", "symbol": "AAPL",
                                                                              "qty": 0, "px": 10.0}))
    assert [s.strategy for s in lg.book(RUN).holders("AAPL")] == ["a"]


# ------------------------------------------------------------------ fills
def test_a_buy_costs_its_value_and_fees_and_opens_the_sleeve_in_its_session():
    lg = lg_with(1_000.0, buy("AAPL", 3, 10.0, fees=0.5, session="2026-12-01"))
    b = lg.book(RUN)
    s = b.sleeves[("trend", "AAPL")]
    assert (s.strategy, s.symbol, s.qty, s.cost, s.opened) == ("trend", "AAPL", 3.0, 30.5, "2026-12-01")
    assert b.cash == 969.5


def test_a_sale_realises_against_the_average_cost_per_strategy_and_adds_up():
    lg = lg_with(1_000.0, buy("AAPL", 4, 10.0), buy("MSFT", 2, 20.0, strategy="band"),
                 sell("AAPL", 1, 12.0, fees=0.25), sell("AAPL", 1, 13.0), sell("MSFT", 1, 25.0, strategy="band"))
    b = lg.book(RUN)
    assert b.realized_venue == pytest.approx(1.75 + 3.0 + 5.0)
    assert b.day_realized == pytest.approx(9.75)
    assert b.realized_by == pytest.approx({"trend": 4.75, "band": 5.0})
    assert b.cash == pytest.approx(1_000 - 40 - 40 + 11.75 + 13 + 25)
    assert b.strategy_pnl(["trend"], {("trend", "AAPL"): 10.0}) == pytest.approx(4.75)


def test_a_sale_of_shares_the_ledger_never_had_realises_only_its_fees():
    lg = lg_with(1_000.0, sell("AAPL", 10, 5.0, fees=1.0))
    b = lg.book(RUN)
    assert b.realized_venue == pytest.approx(-1.0) and b.realized_by == {"trend": pytest.approx(-1.0)}
    assert b.cash == pytest.approx(1_049.0) and b.sleeves == {}


def test_a_sale_down_to_a_billionth_of_a_share_closes_the_sleeve_and_one_share_left_keeps_it():
    lg = lg_with(1_000.0, buy("A", 2e-9, 10.0), sell("A", 1e-9, 10.0), buy("B", 3, 10.0), sell("B", 2, 10.0))
    b = lg.book(RUN)
    assert ("trend", "A") not in b.sleeves
    assert b.sleeves[("trend", "B")].qty == 1.0


@pytest.mark.parametrize("bad", [{"qty": 0}, {"qty": -1}, {"px": 0}, {"px": -2.0}, {"fees": -0.1},
                                 {"qty": math.inf}, {"px": math.nan}, {"fees": math.inf}])
def test_a_fill_that_is_not_a_real_fill_is_not_booked(bad):
    lg = lg_with(1_000.0, ("fill", {"strategy": "t", "symbol": "A", "side": "buy", "qty": 1, "px": 5.0, **bad}))
    assert lg.book(RUN).sleeves == {} and lg.book(RUN).cash == 1_000.0


def test_a_fill_below_a_dollar_is_booked():
    lg = lg_with(1_000.0, buy("PENNY", 100, 0.5))
    assert lg.book(RUN).sleeves[("trend", "PENNY")].cost == 50.0


@pytest.mark.parametrize("cash0, qty, px, fees", [
    (-BIG, 1.0, BIG, 0.0),                  # the cash after a buy is beyond a number
    (BIG, 1.0, BIG, 0.0),                   # the cash after a sale is beyond a number
    (0.5 * BIG, 1.0, BIG, BIG),             # the fill's value with its fees is beyond a number
    (-BIG, 1.0, 0.5 * BIG, 0.5 * BIG),      # a buy's value and fees take the cash beyond a number
])
def test_a_fill_whose_value_or_cash_after_it_a_float_cannot_hold_is_not_booked(cash0, qty, px, fees):
    lg = lg_with(cash0, buy("A", qty, px, fees=fees))
    assert lg.book(RUN).sleeves == {} and lg.book(RUN).cash == cash0


def test_a_fill_with_large_fees_the_cash_can_still_hold_is_booked():
    lg = lg_with(1.7 * BIG, buy("A", 1.0, 1.0, fees=BIG))
    assert lg.book(RUN).sleeves[("trend", "A")].qty == 1.0


def test_a_refused_fill_is_logged_with_its_numbers_and_its_activity_or_order(caplog):
    with caplog.at_level(logging.ERROR, logger="kaibot.engine.ledger"):
        lg_with(1_000.0, ("fill", {"strategy": "t", "symbol": "A", "side": "short", "qty": 2, "px": 3,
                                   "fees": 0.1, "activity": "a1", "coid": "c1"}),
                ("fill", {"strategy": "t", "symbol": "A", "side": "buy", "qty": 0, "px": 3, "fees": 0,
                          "coid": "c2"}))
    assert caplog.messages == [
        "ledger: fill entry not booked (side 'short', qty 2, px 3, fees 0.1): a1",
        "ledger: fill entry not booked (side 'buy', qty 0, px 3, fees 0): c2",
    ]


# ------------------------------------------------------------------ an imported position
def test_imported_positions_add_up_with_their_session_and_mark():
    lg = lg_with(1_000.0, ("position", {"strategy": "t", "symbol": "A", "qty": 2, "px": 10.0, "session": "s0"}),
                 ("position", {"strategy": "t", "symbol": "A", "qty": 3, "px": 20.0, "session": "s9",
                               "mark": 21.0}))
    s = lg.book(RUN).sleeves[("t", "A")]
    assert (s.qty, s.cost, s.opened, s.mark) == (5.0, 80.0, "s0", 21.0)
    assert lg.book(RUN).cash == 920.0


# ------------------------------------------------------------------ dividends
def test_dividends_add_up_per_sleeve_and_per_strategy_also_for_a_fraction_of_a_share():
    lg = lg_with(1_000.0, buy("KO", 0.5, 10.0, strategy="a"), buy("KO", 2, 10.0, strategy="b"),
                 buy("KO", 1, 10.0, strategy="b2"))
    apply(lg, "dividend", symbol="KO", ex_date="d1", per_share=1.0, ref="r1")
    apply(lg, "dividend", symbol="KO", ex_date="d2", amount=7.0, ref="r2")
    b = lg.book(RUN)
    assert b.sleeves[("a", "KO")].dividends == pytest.approx(0.5 + 1.0)
    assert b.sleeves[("b", "KO")].dividends == pytest.approx(2.0 + 4.0)
    assert b.dividends_by == pytest.approx({"a": 1.5, "b": 6.0, "b2": 3.0})
    assert b.strategy_pnl(["a"], {("a", "KO"): 10.0}) == pytest.approx(1.5)


def test_a_fractional_holding_alone_gets_its_dividend():
    lg = lg_with(1_000.0, buy("KO", 0.5, 10.0))
    apply(lg, "dividend", symbol="KO", ex_date="d1", amount=3.0, ref="r")
    assert lg.book(RUN).dividends_total == 3.0


def test_corporate_actions_without_a_ref_are_told_apart_by_their_own_fields():
    lg = lg_with(1_000.0, buy("KO", 10, 10.0))
    for _ in range(2):
        apply(lg, "dividend", symbol="KO", ex_date="d1", per_share=0.1)
        apply(lg, "dividend", symbol="KO", ex_date="d1", per_share=0.2)
        apply(lg, "dividend", symbol="KO", ex_date="d1", amount=3.0)
        apply(lg, "dividend", symbol="KO", ex_date="d1", amount=4.0)
    assert lg.book(RUN).dividends_total == pytest.approx(1.0 + 2.0 + 3.0 + 4.0)
    for _ in range(2):
        apply(lg, "split", symbol="KO", ex_date="d2", ratio=2.0)
        apply(lg, "split", symbol="KO", ex_date="d2", ratio=3.0)
    assert lg.book(RUN).sleeves[("trend", "KO")].qty == 60.0
    assert lg.book(RUN).booked == {"KO:d1:None:0.1:None", "KO:d1:None:0.2:None", "KO:d1:None:None:3.0",
                                   "KO:d1:None:None:4.0", "KO:d2:2.0:None:None", "KO:d2:3.0:None:None"}


# ------------------------------------------------------------------ splits
@pytest.mark.parametrize("ratio", [0.0, -2.0, math.inf])
def test_a_split_without_a_real_ratio_changes_nothing(ratio):
    lg = lg_with(1_000.0, buy("A", 10, 10.0))
    apply(lg, "mark", session="s1", prices={"trend|A": 10.0})
    apply(lg, "split", symbol="A", ex_date="d", ratio=ratio, price=5.0, ref="r")
    s = lg.book(RUN).sleeves[("trend", "A")]
    assert (s.qty, s.cost, s.mark) == (10.0, 100.0, 10.0)


def test_a_whole_split_with_a_price_pays_no_cash():
    lg = lg_with(1_000.0, buy("A", 10, 10.0))
    apply(lg, "split", symbol="A", ex_date="d", ratio=2.0, price=5.0, ref="r")
    assert lg.book(RUN).sleeves[("trend", "A")].qty == 20.0 and lg.book(RUN).cash == 900.0


def test_a_split_that_lands_a_hair_below_a_whole_share_pays_no_cash():
    lg = lg_with(1_000.0, buy("A", 49, 1.0))
    apply(lg, "split", symbol="A", ex_date="d", ratio=1 / 49, price=100.0, ref="r")
    assert lg.book(RUN).cash == 951.0 and lg.book(RUN).realized_venue == 0.0


def test_cash_in_lieu_of_a_split_fraction_is_a_sale_of_it_added_to_the_realised_results():
    lg = lg_with(1_000.0, buy("A", 3, 10.0, strategy="a"), buy("X", 1, 10.0, strategy="a"),
                 sell("X", 1, 12.0, strategy="a"))  # realised 2 before the split
    apply(lg, "split", symbol="A", ex_date="d", ratio=0.5, price=40.0, ref="r")  # 1.5 shares: 1 and 0.5 in cash
    b = lg.book(RUN)
    s = b.sleeves[("a", "A")]
    assert s.qty == 1.0 and s.cost == pytest.approx(20.0)
    assert b.cash == pytest.approx(1_000 - 30 - 10 + 12 + 20.0)
    assert b.realized_venue == pytest.approx(2.0 + 10.0)  # 0.5 x 40 for 10 of cost
    assert b.realized_by == pytest.approx({"a": 12.0})
    assert b.day_realized == pytest.approx(12.0)
    apply(lg, "mark", session="s1", prices={})
    assert lg.book(RUN).closes[-1].realized_venue == pytest.approx(12.0)


# ------------------------------------------------------------------ spin-offs
def spin(lg, qty=10.0, cost=30.0, **kw):
    apply(lg, "spinoff", symbol="P", new_symbol="C", ex_date="2026-12-01", qty=qty, cost=cost, ref="sp", **kw)


def test_a_spin_off_credits_the_holders_by_shares_and_opens_the_new_sleeve_on_the_ex_date():
    lg = lg_with(1_000.0, buy("P", 1, 100.0, strategy="a"), buy("P", 3, 100.0, strategy="b"))
    spin(lg, qty=8.0, cost=40.0, sleeves={"a": 1, "b": 3})  # parents held: `sleeves` is not the sold-parent path
    b = lg.book(RUN)
    ca, cb = b.sleeves[("a", "C")], b.sleeves[("b", "C")]
    assert (ca.qty, ca.cost, ca.opened, ca.origin) == (2.0, 10.0, "2026-12-01", "spin_off:P")
    assert (cb.qty, cb.cost) == (6.0, 30.0)
    assert b.sleeves[("a", "P")].cost == 90.0


@pytest.mark.parametrize("qty", [0.0, -1.0])
def test_a_spin_off_of_no_shares_credits_nothing(qty):
    lg = lg_with(1_000.0, buy("P", 1, 100.0))
    spin(lg, qty=qty)
    assert ("trend", "C") not in lg.book(RUN).sleeves and lg.book(RUN).sleeves[("trend", "P")].cost == 100.0


def test_a_spin_off_of_half_a_share_to_half_a_parent_share_is_credited_to_its_holder():
    lg = lg_with(1_000.0, buy("P", 0.5, 100.0))
    spin(lg, qty=0.5, cost=10.0, sleeves={"other": 1})  # the parent is held: `sleeves` is not read
    assert lg.book(RUN).sleeves[("trend", "C")].qty == 0.5 and ("other", "C") not in lg.book(RUN).sleeves


def test_a_spin_off_of_a_parent_already_sold_goes_to_the_sleeves_that_held_it():
    lg = lg_with(1_000.0)
    spin(lg, qty=6.0, cost=0.0, sleeves={"a": 1, "b": 2, "z": 0})
    b = lg.book(RUN)
    assert {k: v.qty for k, v in b.sleeves.items()} == {("a", "C"): 2.0, ("b", "C"): 4.0}


def test_a_spin_off_of_a_parent_held_at_no_cost_keeps_its_mark():
    lg = lg_with(1_000.0, ("position", {"strategy": "t", "symbol": "P", "qty": 2, "px": 0.0, "mark": 5.0}))
    spin(lg, qty=2.0, cost=0.0)
    b = lg.book(RUN)
    assert b.sleeves[("t", "P")].mark == 5.0
    assert b.sleeves[("t", "C")].mark == 0.0 and b.sleeves[("t", "C")].qty == 2.0


def test_a_spin_off_of_a_parent_held_below_a_dollar_of_cost_moves_its_value():
    lg = lg_with(1_000.0, ("position", {"strategy": "t", "symbol": "P", "qty": 1, "px": 0.5, "mark": 4.0}))
    spin(lg, qty=1.0, cost=0.25)
    b = lg.book(RUN)
    assert b.sleeves[("t", "P")].mark == pytest.approx(2.0)  # half the basis moved: half the value
    assert b.sleeves[("t", "C")].mark == pytest.approx(2.0)


def test_a_spin_off_into_a_sleeve_already_held_adds_to_it_and_blends_the_marks():
    lg = lg_with(1_000.0, buy("P", 1, 100.0, strategy="a"), buy("P", 1, 100.0, strategy="b"),
                 buy("C", 2, 5.0, strategy="a"))
    apply(lg, "mark", session="s1", prices={"a|P": 100.0, "b|P": 100.0})  # a|C unpriced: held at cost 5
    lg.book(RUN).sleeves[("a", "C")].mark = None  # bought after that close, never marked
    spin(lg, qty=4.0, cost=50.0)
    b = lg.book(RUN)
    c = b.sleeves[("a", "C")]
    assert c.qty == 4.0 and c.cost == 10.0 + 25.0
    assert c.mark == pytest.approx((0.0 * 2 + 25.0) / 4.0)  # an unmarked sleeve adds no value
    assert b.sleeves[("b", "C")].qty == 2.0


# ------------------------------------------------------------------ symbol changes and mergers
def test_a_symbol_change_merges_into_a_sleeve_of_the_new_symbol():
    lg = lg_with(1_000.0, buy("OLD", 2, 10.0), buy("NEW", 3, 20.0))
    lg.book(RUN).sleeves[("trend", "OLD")].dividends = 1.0
    lg.book(RUN).sleeves[("trend", "NEW")].dividends = 0.5
    apply(lg, "symbol_change", symbol="OLD", new_symbol="NEW", ex_date="d", ref="sc")
    s = lg.book(RUN).sleeves[("trend", "NEW")]
    assert (s.qty, s.cost, s.dividends) == (5.0, 80.0, 1.5) and ("trend", "OLD") not in lg.book(RUN).sleeves


def test_a_symbol_change_replayed_after_a_new_buy_of_the_old_symbol_is_booked_once():
    lg = lg_with(1_000.0, buy("OLD", 2, 10.0))
    apply(lg, "symbol_change", symbol="OLD", new_symbol="NEW", ex_date="d", ref="sc")
    lg.apply("fill", {"run_id": RUN, **buy("OLD", 1, 10.0)[1]})
    apply(lg, "symbol_change", symbol="OLD", new_symbol="NEW", ex_date="d", ref="sc")
    assert lg.book(RUN).sleeves[("trend", "OLD")].qty == 1.0


def merge(lg, **kw):
    body = {"symbol": "T", "new_symbol": "A", "ex_date": "d", "ratio": 0.5, "qty": 2.0, "ref": "m", **kw}
    apply(lg, "stock_merger", **body)


def test_a_merger_moves_the_sleeves_to_the_acquirer_with_the_mark_by_the_ratio():
    lg = lg_with(1_000.0, buy("T", 4, 10.0))
    apply(lg, "mark", session="s1", prices={"trend|T": 12.0})
    merge(lg)
    s = lg.book(RUN).sleeves[("trend", "A")]
    assert (s.symbol, s.qty, s.cost, s.mark) == ("A", 2.0, 40.0, 24.0)


@pytest.mark.parametrize("kw", [{"qty": 0.0}, {"ratio": 0.0}, {"ratio": -1.0}, {"ratio": math.nan}])
def test_a_merger_of_no_shares_or_without_a_real_ratio_is_not_booked(kw):
    lg = lg_with(1_000.0, buy("T", 4, 10.0))
    apply(lg, "mark", session="s1", prices={"trend|T": 12.0})
    merge(lg, **kw)
    assert ("trend", "T") in lg.book(RUN).sleeves and ("trend", "A") not in lg.book(RUN).sleeves


def test_a_merger_of_fractions_is_booked():
    lg = lg_with(1_000.0, buy("T", 1, 10.0))
    merge(lg, ratio=0.5, qty=0.5)
    assert lg.book(RUN).sleeves[("trend", "A")].qty == 0.5


def test_a_merger_replayed_after_a_new_buy_of_the_old_symbol_is_booked_once():
    lg = lg_with(1_000.0, buy("T", 4, 10.0))
    merge(lg)
    lg.apply("fill", {"run_id": RUN, **buy("T", 2, 10.0)[1]})
    merge(lg)
    assert lg.book(RUN).sleeves[("trend", "T")].qty == 2.0 and lg.book(RUN).sleeves[("trend", "A")].qty == 2.0


def test_a_merger_pays_cash_in_lieu_only_with_a_fraction_and_cash():
    lg = lg_with(1_000.0, buy("T", 4, 10.0))
    merge(lg, cash=7.0)  # 4 x 0.5 = 2 whole shares: no fraction, the cash is not booked
    assert lg.book(RUN).cash == 960.0 and lg.book(RUN).sleeves[("trend", "A")].cost == 40.0
    lg = lg_with(1_000.0, buy("T", 5, 10.0))
    merge(lg, qty=2.0)  # 2.5 shares, 2 credited, no cash given: nothing sold, the cost kept
    assert lg.book(RUN).cash == 950.0 and lg.book(RUN).sleeves[("trend", "A")].cost == 50.0
    assert lg.book(RUN).realized_venue == 0.0


def test_cash_in_lieu_of_a_merger_fraction_is_split_by_shares_and_realised():
    lg = lg_with(1_000.0, buy("T", 1, 10.0, strategy="a"), buy("T", 4, 10.0, strategy="b"),
                 buy("X", 1, 10.0, strategy="a"), sell("X", 1, 11.0, strategy="a"))  # realised 1 before
    merge(lg, qty=2.0, cash=0.5)  # 2.5 shares, 2 credited: 0.5 in cash, a fifth of each cost
    b = lg.book(RUN)
    assert b.cash == pytest.approx(1_000 - 50 - 10 + 11 + 0.5)
    assert b.sleeves[("a", "A")].qty == pytest.approx(0.4) and b.sleeves[("b", "A")].qty == pytest.approx(1.6)
    assert b.sleeves[("a", "A")].cost == pytest.approx(8.0) and b.sleeves[("b", "A")].cost == pytest.approx(32.0)
    assert b.realized_by == pytest.approx({"a": 1.0 + 0.1 - 2.0, "b": 0.4 - 8.0})
    assert b.realized_venue == pytest.approx(1.0 + 0.5 - 10.0)
    assert b.day_realized == pytest.approx(1.0 + 0.5 - 10.0)


def test_a_merger_into_a_sleeve_of_the_acquirer_adds_shares_cost_and_dividends():
    lg = lg_with(1_000.0, buy("T", 1, 10.0, strategy="a"), buy("T", 3, 10.0, strategy="b"),
                 buy("A", 1, 30.0, strategy="a"))
    lg.book(RUN).sleeves[("a", "T")].dividends = 2.0
    lg.book(RUN).sleeves[("a", "A")].dividends = 1.0
    merge(lg)
    s = lg.book(RUN).sleeves[("a", "A")]
    assert (s.qty, s.cost, s.dividends) == (1.5, 40.0, 3.0)


# ------------------------------------------------------------------ the close
def test_the_close_records_the_day_and_every_position():
    lg = lg_with(1_000.0, buy("A", 2, 10.0, session="s1"), buy("B", 1, 50.0, strategy="band", session="s1"),
                 sell("A", 1, 12.0))
    apply(lg, "dividend", symbol="B", ex_date="s1", per_share=1.0, ref="d")
    apply(lg, "mark", session="s1", prices={"trend|A": 11.0}, pnl_venue=3.0, pnl_shadow=2.0, ts="t1")
    c = lg.book(RUN).closes[0]
    assert asdict(c) == {
        "session": "s1", "start_equity": 1_001.0, "close_equity": pytest.approx(1_000 + 2.0 + 1.0 + 1.0),
        "close_equity_venue": pytest.approx(943.0 + 11.0 + 50.0), "cash": pytest.approx(943.0),
        "invested": pytest.approx(61.0), "realized_venue": pytest.approx(2.0), "pnl_venue": 3.0, "pnl_shadow": 2.0,
        "dividends": 1.0, "ts": "t1", "official": False,
        "positions": [{"strategy": "trend", "symbol": "A", "qty": 1.0, "avg_cost": 10.0, "mark": 11.0,
                       "priced": True, "opened": "s1", "dividends": 0.0},
                      {"strategy": "band", "symbol": "B", "qty": 1.0, "avg_cost": 50.0, "mark": 50.0,
                       "priced": False, "opened": "s1", "dividends": 1.0}]}
    assert lg.book(RUN).days == [2.0] and lg.book(RUN).day_realized == 0.0


def test_a_close_without_results_reports_zero():
    lg = lg_with(1_000.0)
    apply(lg, "mark", session="s1", prices={})
    c = lg.book(RUN).closes[0]
    assert (c.pnl_venue, c.pnl_shadow, c.ts) == (0.0, 0.0, None) and lg.book(RUN).days == [0.0]


# ------------------------------------------------------------------ the venue's activities
def fee_row(**kw):
    return {"activity_type": "FEE", "id": "f1", "net_amount": "-0.02", "date": "2026-12-01", **kw}


def test_fee_rows_are_read_in_order_past_the_ones_that_cannot_be_booked():
    rows = [{"activity_type": "DIV", "net_amount": "1"}, fee_row(id="a", net_amount=""),
            fee_row(id="b", net_amount=None),
            fee_row(id="c", status="canceled"), fee_row(id="d", net_amount="0"), fee_row(id="e", net_amount="nan"),
            fee_row(id=None, created_at=None), fee_row(id="g", net_amount="1")]
    assert fees_from_activities(rows) == [{"amount": 1.0, "date": "2026-12-01", "ref": "alpaca:g"}]


def test_a_fee_row_without_an_id_is_named_by_its_time_and_its_date_is_the_day():
    rows = [fee_row(id=None, created_at="2026-12-01T20:00:00Z", date="2026-12-01T00:00:00Z"),
            fee_row(id=None, created_at="t2", activity_sub_type="TAF", date=None)]
    assert fees_from_activities(rows) == [
        {"amount": -0.02, "date": "2026-12-01", "ref": "alpaca-fee:2026-12-01T20:00:00Z::-0.02"},
        {"amount": -0.02, "date": "", "ref": "alpaca-fee:t2:TAF:-0.02", "sub_type": "TAF"}]


def test_split_rows_without_the_record_infer_the_ratio_from_both_share_counts():
    rows = [{"activity_type": "SPLIT", "symbol": s, "id": s, "date": "2026-12-01T00:00:00Z"} for s in "ABCD"]
    got = actions_from_activities(rows, {"A": 1.0, "B": 2.0, "C": 0.0}, {"A": 2.0, "B": 1.0, "C": 5.0, "D": 4.0})
    assert got == [Action("A", "2026-12-01", "split", ratio=2.0, ref="alpaca:A"),
                   Action("B", "2026-12-01", "split", ratio=0.5, ref="alpaca:B")]


def test_split_rows_with_the_record_take_its_ratio_and_other_rows_are_not_splits():
    rows = [{"activity_type": "SPLIT", "symbol": "A", "id": "1", "date": "2026-12-01"},
            {"activity_type": "JNLC", "symbol": "B", "id": "2", "date": "2026-12-01"}]
    unbooked: list = []
    got = actions_from_activities(rows, {"A": 10.0, "B": 5.0}, {"A": 15.0, "B": 5.0},
                                  announced={"A": [("2026-12-01", 2.0)]}, unbooked=unbooked)
    assert got == [Action("A", "2026-12-01", "split", ratio=2.0, ref="split:A:2026-12-01:2", row_ref="alpaca:1")]
    assert unbooked == []


def test_a_dividend_row_without_a_date_has_an_empty_day():
    got = actions_from_activities([{"activity_type": "DIV", "symbol": "KO", "id": "9", "net_amount": "1.5"}], {}, {})
    assert got == [Action("KO", "", "dividend", amount=1.5, ref="alpaca:9")]


def test_the_daily_store_rows_of_the_session_are_read_past_duplicates():
    assert actions_from_daily_store(None, "2026-12-01") == []
    assert actions_from_daily_store(pd.DataFrame(), "2026-12-01") == []
    df = pd.DataFrame([
        {"id": 1, "symbol": "A", "type": "forward_split", "ex_date": "2026-12-01", "ratio": 2.0, "dup": True},
        {"id": 2, "symbol": "B", "type": "forward_split", "ex_date": "2026-12-01 00:00:00", "ratio": 3.0,
         "dup": False},
        {"id": 3, "symbol": "C", "type": "cash_dividend", "ex_date": "2026-12-02", "cash": 1.0, "dup": False}])
    assert actions_from_daily_store(df, "2026-12-01") == [Action("B", "2026-12-01", "split", ratio=3.0,
                                                                 ref="daily:2")]


def test_a_spin_off_of_a_parent_already_sold_opens_marked_sleeves_on_the_ex_date_and_adds_to_held_ones():
    lg = lg_with(1_000.0, buy("C", 1, 4.0, strategy="a"))
    spin(lg, qty=6.0, cost=3.0, sleeves={"a": 1, "b": 2})
    b = lg.book(RUN)
    a, bb = b.sleeves[("a", "C")], b.sleeves[("b", "C")]
    assert (a.qty, a.cost, a.origin) == (3.0, 5.0, "spin_off:P")
    assert (bb.qty, bb.cost, bb.opened, bb.origin) == (4.0, 2.0, "2026-12-01", "spin_off:P")
    spin(lg, qty=6.0, cost=3.0, sleeves={"a": 1, "b": 2})  # the same entry again: booked once
    assert b.sleeves[("b", "C")].qty == 4.0


@pytest.mark.parametrize("qty", [0.0, -1.0])
def test_a_spin_off_of_no_shares_of_a_parent_already_sold_credits_nothing(qty):
    lg = lg_with(1_000.0)
    spin(lg, qty=qty, sleeves={"a": 1})
    assert lg.book(RUN).sleeves == {}


def test_a_spin_off_of_a_parent_already_sold_counts_fractions_and_an_entry_naming_no_shares_keeps_its_ref():
    lg = lg_with(1_000.0)
    spin(lg, qty=0.5, sleeves={"a": 0.5})
    assert lg.book(RUN).sleeves[("a", "C")].qty == 0.5
    lg = lg_with(1_000.0)
    spin(lg, qty=2.0, sleeves={"a": 0})
    spin(lg, qty=2.0, sleeves={"a": 1})
    assert lg.book(RUN).sleeves[("a", "C")].qty == 2.0


def test_cash_in_lieu_of_a_split_is_realised_for_a_strategy_with_nothing_realised_before():
    lg = lg_with(1_000.0, buy("A", 3, 10.0, strategy="new"))
    apply(lg, "split", symbol="A", ex_date="d", ratio=0.5, price=40.0, ref="r")
    assert lg.book(RUN).realized_by == pytest.approx({"new": 10.0})


def test_the_pnl_of_some_strategies_takes_the_price_given_else_the_mark_else_the_cost():
    lg = lg_with(1_000.0, buy("A", 2, 10.0, strategy="x"), buy("B", 1, 20.0, strategy="x"),
                 buy("C", 1, 30.0, strategy="y"), buy("D", 1, 5.0, strategy="x"), sell("D", 1, 6.0, strategy="x"))
    apply(lg, "mark", session="s1", prices={"x|A": 11.0})  # B unpriced: marked at its cost
    lg.book(RUN).sleeves[("x", "B")].mark = 25.0
    b = lg.book(RUN)
    assert b.strategy_pnl(["x"]) == pytest.approx(1.0 + 2.0 + 5.0)
    assert b.strategy_pnl(["x"], {("x", "A"): 15.0}) == pytest.approx(1.0 + 10.0 + 5.0)
    assert b.strategy_pnl(["x"], {("x", "B"): 10.0, ("y", "C"): 99.0}) == pytest.approx(1.0 + 2.0 - 10.0)
    assert b.strategy_pnl(["y"]) == pytest.approx(0.0)
    assert b.strategy_pnl(["A", "B"]) == 0.0  # strategies, not symbols
    lg.apply("fill", {"run_id": RUN, **buy("E", 2, 7.0, strategy="z")[1]})
    assert lg.book(RUN).strategy_pnl(["z"]) == 0.0  # never marked: at its cost


def test_a_refused_fill_beyond_a_number_is_logged_with_its_numbers_and_its_activity_or_order(caplog):
    with caplog.at_level(logging.ERROR, logger="kaibot.engine.ledger"):
        lg_with(BIG, ("fill", {"strategy": "t", "symbol": "A", "side": "sell", "qty": 2.0, "px": BIG, "fees": 0,
                               "activity": "a1", "coid": "c1"}),
                ("fill", {"strategy": "t", "symbol": "A", "side": "sell", "qty": 2.0, "px": BIG, "fees": 0,
                          "coid": "c2"}))
    assert caplog.messages == [
        f"ledger: fill entry not booked (its value 2.0 x {BIG!r} is beyond a number): a1",
        f"ledger: fill entry not booked (its value 2.0 x {BIG!r} is beyond a number): c2",
    ]


def split_row(sym="A", day="2026-12-01"):
    return {"activity_type": "SPLIT", "symbol": sym, "id": sym, "date": day}


def test_a_split_row_named_by_the_record_is_booked_only_for_shares_the_ledger_holds_and_a_real_change():
    ann = {s: [("2026-12-01", r)] for s, r in (("A", 1.0), ("B", 2.0), ("C", 2.0), ("D", 2.0))}
    got = actions_from_activities([split_row(s) for s in "ABCD"], {"A": 10.0, "B": 0.5, "D": 0.0}, {},
                                  announced=ann)
    assert got == [Action("B", "2026-12-01", "split", ratio=2.0, ref="split:B:2026-12-01:2", row_ref="alpaca:B")]


def test_the_announced_split_is_the_nearest_record_within_five_days_with_a_real_ratio():
    from kaibot.engine.ledger import announced_split

    day = "2026-12-10"
    assert announced_split({}, "A", day) is None
    assert announced_split({"A": [("2026-12-15T00:00:00Z", 2.0)]}, "A", day) == 2.0  # five days, a time on it
    assert announced_split({"A": [("2026-12-16", 2.0)]}, "A", day) is None  # six days
    assert announced_split({"A": [("2026-12-20", 2.0)]}, "A", day) is None
    for bad in (0.0, -2.0, math.inf, math.nan):
        assert announced_split({"A": [("2026-12-10", bad)]}, "A", day) is None
    assert announced_split({"A": [("2026-12-10", 0.5)]}, "A", day) == 0.5  # a reverse split
    assert announced_split({"A": [("2026-12-09", 3.0), ("2026-12-11", 4.0)]}, "A", day) == 3.0  # a tie: the first
    assert announced_split({"A": [("2026-12-11", 10.0), ("2026-12-13", 4.0)]}, "A", day) == 10.0
    assert announced_split({"A": [("2026-12-13", 4.0), ("2026-12-11", 10.0)]}, "A", day) == 10.0
    assert announced_split({"A": [("not a date", 4.0), ("2026-12-10", 5.0)]}, "A", day) == 5.0
