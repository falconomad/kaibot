"""Audit 4, T-7 (#1215), part 1: cash dividends at the simulated venue (tests/dst/dividends.py).

The venue (`Dividends` over the DST world's `FaultyBroker`) declares a dividend for an ex-date, entitles the shares it
holds at that session's open, and pays one to three sessions later with a `DIV` activity: sometimes a different net
amount, sometimes listed twice. The engine accrues it at the ex-date from its ex-date source (`ex_dividends`, as
`engine/dividends.ExDateDividends` serves it live) and matches the payment to the accrual (S78, #118).

Part 2 (after the soak-checker PRs on world.py): the world wires the venue and its ex-date record into its engine, its
cash checks (the ledger's cash against its journalled fills, invariants 7 and 7b) count the dividends booked and the
accruals not yet paid, its seeds draw `ca_dividend`, and two planted bugs (a dropped dividend, a payment booked again
over its accrual) are shown caught. A first run of that wiring (12 Dec 2026) also showed an engine gap: a payment at a
different net amount leaves the ledger's cash at the accrued amount (only a `dividend_difference` event).
"""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest
from dividends import Dividends
from world import D1, D2, D3, Venue, et, minute_frames

from kaibot.broker.faulty import NO_FAULTS, FaultyBroker, Forced
from kaibot.broker.protocol import OrderRequest
from kaibot.engine.clock import SimClock
from kaibot.replay.history import HistoricalData


class DividendBroker(Dividends, FaultyBroker):
    pass


def venue(*forced: Forced):
    """B bought on D1 (10 shares), then the first bar of D2: the dividend of D2 is entitled before it."""
    frames = dict(minute_frames(1))
    clock = SimClock(et(D1, "09:40", 7))
    data = HistoricalData(frames, clock)
    sim = Venue(data.history, clock)
    b = DividendBroker(sim, 1, NO_FAULTS, forced=forced)
    b.advance(pd.Timestamp(et(D1, "09:39")))
    b.submit(OrderRequest("B", "buy", 10, "market", "day", "kb1-s-B-20260803-buy-1"))
    b.advance(pd.Timestamp(et(D1, "09:40")))
    assert sim.pos["B"]["qty"] == 10
    return b, sim, clock


def to(b, clock, day: str) -> None:
    clock.set(et(day, "09:30", 7))
    b.advance(pd.Timestamp(et(day, "09:30")))


def test_no_dividend_unless_forced_or_drawn():
    b, sim, clock = venue()
    to(b, clock, D2)
    to(b, clock, D3)
    assert b.ex_dividends(date.fromisoformat(D2), ["B"]) == [] and not b.receivable()
    assert not [a for a in sim.non_trade if a["activity_type"] == "DIV"]


def test_the_ex_date_is_known_before_the_open_and_the_payment_comes_sessions_later():
    b, sim, clock = venue(Forced("ca_dividend", f"B|{D2}", 0.25), Forced("ca_dividend_pay", f"B|{D2}", 2))
    asked = b.ex_dividends(date.fromisoformat(D2), ["B", "C"])  # the engine may ask before the venue's first bar
    assert [(x.symbol, x.ex_date, x.per_share) for x in asked] == [("B", D2, 0.25)]
    cash = sim.cash
    to(b, clock, D2)
    assert b.receivable() == 2.5 and sim.cash == cash  # entitled at the ex-date, not paid
    assert b.ex_dividends(date.fromisoformat(D2), ["B"]) == asked  # the same answer after the open
    to(b, clock, D3)
    assert not [a for a in sim.non_trade if a["activity_type"] == "DIV"]  # two sessions: not on D3
    nxt = asked[0].pay_date
    assert nxt > D3
    to(b, clock, nxt)
    rows = [a for a in sim.non_trade if a["activity_type"] == "DIV"]
    assert len(rows) == 1 and rows[0]["date"] == nxt and rows[0]["symbol"] == "B"
    assert float(rows[0]["net_amount"]) == 2.5 and sim.cash == pytest.approx(cash + 2.5)
    assert b.receivable() == 0
    assert [f for _, f, _ in b.log] == ["ca_dividend"]


def test_a_different_net_amount_and_a_row_listed_twice():
    b, sim, clock = venue(Forced("ca_dividend", f"B|{D2}", 0.5), Forced("ca_dividend_pay", f"B|{D2}", 1),
                          Forced("ca_dividend_net", f"B|{D2}", 0.9), Forced("ca_dividend_twice", f"B|{D2}", True))
    cash = sim.cash
    to(b, clock, D2)
    to(b, clock, D3)
    assert sim.cash == pytest.approx(cash + 4.5)  # 90% of 5.00, credited once
    rows = [a for a in b.activities(None, types=("DIV",))]
    assert len(rows) == 2 and rows[0] == rows[1] and rows[0]["net_amount"] == "4.5"
    assert len([a for a in sim.non_trade if a["activity_type"] == "DIV"]) == 1  # one payment at the venue


def test_a_symbol_not_held_at_the_open_earns_nothing():
    b, sim, clock = venue(Forced("ca_dividend", f"C|{D2}", 0.25))
    to(b, clock, D2)
    assert not b.receivable() and [f for _, f, _ in b.log] == []


def test_the_draw_is_the_seeds_and_stops_when_disarmed():
    b, sim, clock = venue()
    b.dividend_p = 1.0
    x = b.declared("B", D2)
    assert x is not None and x.per_share in (0.12, 0.25, 0.37, 0.5) and b.declared("B", D2) is x
    b2, _, _ = venue()
    b2.dividend_p, b2.armed = 1.0, False
    assert b2.declared("B", D2) is None
