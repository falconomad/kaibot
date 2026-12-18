"""#1687 T6-6 items 1 and 2 (audit 6): where SimBroker was not like the paper account. Written before the fix.

1. With `near_close` (the research venue), a DAY market order sent AFTER the close (16:05 ET) was worked as a
   closing-print order of the NEXT session and filled at the next close. Alpaca queues it for the next OPEN.
   Now `near_close` applies only to an order submitted inside its own session.
2. A market order in a stock with no print in the minute filled at once at the last close with zero volume (a
   carried bar): a stock that is not trading (a halt) does not trade. Now a market order waits for a real print.

Go/no-go numbers from the engine with SimBroker may move (decision 15): an after-close order now fills at the next
open, and a market order in a minute with no print fills at the next minute that trades."""

from __future__ import annotations

from datetime import time

import pandas as pd
from test_sim_broker import DAY, NEXT, bar, buy, et, flat, run, venue

OPEN_NEXT, CLOSE_NEXT = 110.0, 120.0


def _two_days():
    nxt = flat(NEXT, edits={0: {"o": OPEN_NEXT}, 389: {"c": CLOSE_NEXT, "h": CLOSE_NEXT + 0.05}})
    return {"A": pd.concat([flat(DAY), nxt], ignore_index=True)}


def test_t6_6_1_an_after_close_day_market_order_fills_at_the_next_open():
    b, clock = venue(_two_days(), start=et(DAY, "16:05", 7), near_close=time(15, 50))
    o = buy(b, qty=10)
    run(b, clock, 0, 389, day=NEXT)
    o = b.orders[o["id"]]
    assert o["status"] == "filled" and float(o["filled_avg_price"]) == OPEN_NEXT, o


def test_t6_6_1_a_near_close_order_inside_its_session_still_fills_at_the_close():
    b, clock = venue(_two_days(), start=et(NEXT, "15:52", 7), near_close=time(15, 50))
    o = buy(b, qty=10)
    run(b, clock, 382, 389, day=NEXT)
    o = b.orders[o["id"]]
    assert o["status"] == "filled" and float(o["filled_avg_price"]) == CLOSE_NEXT, o


def test_t6_6_2_a_market_order_waits_for_a_real_print():
    # no prints from 10:00 to 10:59 (minutes 30..89): the order sent at 10:00 fills at 11:00's open, not at once
    frames = {"A": pd.concat([flat(DAY, edits={90: {"o": 101.0}}, drop=range(30, 90)), flat(NEXT)],
                             ignore_index=True)}
    b, clock = venue(frames, start=et(DAY, "10:00", 7))
    o = buy(b, qty=10)
    run(b, clock, 30, 89)
    assert b.orders[o["id"]]["status"] == "new"
    run(b, clock, 90, 90)
    o = b.orders[o["id"]]
    assert o["status"] == "filled" and float(o["filled_avg_price"]) == 101.0
    assert bar(90) is not None
