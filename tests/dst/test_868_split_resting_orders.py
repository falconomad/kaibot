"""#868 (audit 3 T-16, simulator half): what the simulated venue does to a resting plain GTC order at a split.

The rule is a switch on the venue (`FaultyBroker.split_orders`), so the answer to the owner's question to Alpaca
(owner step B5: "On a Trading API paper account, is a resting GTC sell stop order's stop price and quantity adjusted
at a forward split, and is it cancelled at a reverse split?") is a one-word change of SPLIT_ORDERS_DEFAULT:
- "unadjusted" (the default until Alpaca answers, the harsher case): the stop keeps its old price and quantity, so a
  2-for-1 split elects it at the open and sells half the new shares (tests/dst/test_822_split_and_failsafe_sale.py);
- "adjusted" (Alpaca's Broker API rule): price / ratio and quantity x ratio at a forward split; every GTC order of
  the symbol cancelled at a reverse split; bracket legs never touched.
"""

from __future__ import annotations

import pandas as pd
import pytest
from world import D1, D2, Venue, et, minute_frames

from kaibot.broker import faulty
from kaibot.broker.faulty import NO_FAULTS, FaultyBroker, Forced
from kaibot.broker.protocol import OrderRequest
from kaibot.engine.clock import SimClock
from kaibot.replay.history import HistoricalData

STOP_COID = "kbwd-B-20260803-x.g0"


def venue_with_a_resting_stop(rule: str | None, ratio: float = 2):
    """B bought (10 shares) on D1, a GTC sell stop for all 10 well under the price, then B splits before D2's
    first bar."""
    frames = dict(minute_frames(1))
    clock = SimClock(et(D1, "09:40", 7))
    data = HistoricalData(frames, clock)
    sim = Venue(data.history, clock)
    b = FaultyBroker(sim, 1, NO_FAULTS, forced=(Forced("ca_split", f"B|{D2}", ratio),))
    if rule is not None:
        b.split_orders = rule
    b.advance(pd.Timestamp(et(D1, "09:39")))
    b.submit(OrderRequest("B", "buy", 10, "market", "day", "kb1-s-B-20260803-buy-1"))
    b.advance(pd.Timestamp(et(D1, "09:40")))
    px = float(sim.fills[0]["price"])
    stop = round(px * 0.8, 2)
    o = b.submit(OrderRequest("B", "sell", 10, "stop", "gtc", STOP_COID, stop_price=stop))
    clock.set(et(D2, "09:30", 7))
    b.advance(pd.Timestamp(et(D2, "09:30")))  # the corporate actions come before D2's first bar
    return b, sim, sim.orders[o["id"]], stop


def test_the_default_is_the_harsher_case_until_alpaca_answers():
    assert faulty.SPLIT_ORDERS_DEFAULT == faulty.SPLIT_UNADJUSTED
    b, sim, o, stop = venue_with_a_resting_stop(None)
    assert b.split_orders == "unadjusted"
    # the stop kept 10 shares at the old price: at D2's open, far below it, it is elected and sells half the 20
    assert o["status"] == "filled" and float(o["qty"]) == 10 and float(o["stop_price"]) == stop
    assert sim.pos["B"]["qty"] == 10


def test_adjusted_a_forward_split_divides_the_stop_price_and_multiplies_the_quantity():
    b, sim, o, stop = venue_with_a_resting_stop(faulty.SPLIT_ADJUSTED)
    assert sim.pos["B"]["qty"] == 20
    assert o["status"] == "new" and o["qty"] == 20 and float(o["stop_price"]) == pytest.approx(stop / 2, abs=0.01)
    assert not [f for f in sim.fills if f.get("side") == "sell"], "the adjusted stop is still under the price"


def test_adjusted_a_reverse_split_cancels_the_symbols_gtc_orders():
    b, sim, o, _ = venue_with_a_resting_stop(None, ratio=2)
    o = b.submit(OrderRequest("B", "sell", 5, "stop", "gtc", "kbdm-B-20260804-x.g0", stop_price=1.0))
    day = b.submit(OrderRequest("B", "sell", 1, "limit", "day", "kb1-s-B-20260804-sell-1", limit_price=10_000.0))
    b.split_orders = faulty.SPLIT_ADJUSTED
    assert b.split_resting_orders("B", 0.5) == [o["id"]]
    assert sim.orders[o["id"]]["status"] == "canceled" and sim.orders[day["id"]]["status"] == "new"


def test_adjusted_leaves_other_symbols_day_orders_and_bracket_legs_alone():
    b, sim, _, _ = venue_with_a_resting_stop(None)
    b.split_orders = faulty.SPLIT_ADJUSTED
    day = b.submit(OrderRequest("B", "sell", 1, "stop", "day", "kb1-s-B-20260804-stop-1", stop_price=1.0))
    other = b.submit(OrderRequest("C", "buy", 1, "limit", "gtc", "kb1-s-C-20260804-buy-1", limit_price=1.0))
    assert b.split_resting_orders("B", 2) == []
    assert sim.orders[day["id"]]["stop_price"] == "1.00" and sim.orders[other["id"]]["limit_price"] == "1.00"


def test_an_unknown_rule_is_refused():
    b, _, _, _ = venue_with_a_resting_stop(None)
    b.split_orders = "maybe"
    with pytest.raises(ValueError, match="split_orders"):
        b.split_resting_orders("B", 2)
