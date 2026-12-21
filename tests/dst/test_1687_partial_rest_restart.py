"""#1687 (audit 6, T6-6 item 3): an order's rest fills LATER in the same window, with an engine restart between the
two partial fills (what the paper account usually does with a partly filled market order).

Until now every partial fill in the fakes left the rest to expire at the close; only the drawn profile made 2 or 3
executions a bar apart. `Forced("partial_rest", key, bars)` (kaibot.broker.faulty) makes a forced partial fill's
rest fill `bars` minutes after its last execution. The DST case: D1's buy of B fills half at once, the engine is
killed and is back before the rest fills; the restarted engine must adopt the working order (never send a second
buy), book both executions once, and hold exactly the target: the run has no violation."""

from __future__ import annotations

from datetime import timedelta

import pandas as pd
import pytest
from scenarios import quiet
from world import D1, Outage, Venue, et, minute_frames, run_scenario

from kaibot.broker.faulty import NO_FAULTS, FaultyBroker, Forced
from kaibot.broker.protocol import OrderRequest
from kaibot.engine.clock import SimClock
from kaibot.replay.history import HistoricalData

BUY = f"-B-{D1.replace('-', '')}-buy-"  # D1's buy of B


def _venue(*forced: Forced):
    clock = SimClock(et(D1, "09:40") + timedelta(seconds=7))
    sim = Venue(HistoricalData(minute_frames(1), clock).history, clock)
    return FaultyBroker(sim, 1, NO_FAULTS, forced=forced), sim, clock


def _step(b, clock, minutes=1):
    for _ in range(minutes):
        b.advance(pd.Timestamp(clock().replace(second=0, microsecond=0)))
        clock.advance(minutes=1)


def test_a_forced_partial_fills_its_rest_the_named_minutes_later():
    b, sim, clock = _venue(Forced("partial_fill", "", 0.5), Forced("partial_rest", "", 4))
    o = b.submit(OrderRequest("B", "buy", 40, "market", "day", "kb1-s-B-20260803-buy-1"))
    _step(b, clock, 2)
    assert b.order(o["id"])["status"] == "partially_filled" and [float(f["qty"]) for f in sim.fills] == [20.0]
    _step(b, clock, 2)
    assert b.order(o["id"])["status"] == "partially_filled"
    _step(b, clock, 2)
    assert b.order(o["id"])["status"] == "filled" and [float(f["qty"]) for f in sim.fills] == [20.0, 20.0]
    first, rest = (pd.Timestamp(f["transaction_time"]) for f in sim.fills)
    assert rest - first == pd.Timedelta(minutes=4)
    assert len({f["id"] for f in sim.fills}) == 2  # two executions, each its own activity id
    assert any("partial_rest" in line for line in b.log)


def test_without_partial_rest_the_rest_still_never_fills():
    b, sim, clock = _venue(Forced("partial_fill", "", 0.5))
    o = b.submit(OrderRequest("B", "buy", 40, "market", "day", "kb1-s-B-20260803-buy-1"))
    _step(b, clock, 10)
    assert b.order(o["id"])["status"] == "partially_filled" and [float(f["qty"]) for f in sim.fills] == [20.0]


def _scenario(kill: str, down: int, rest: int, book_loop: bool = False):
    return quiet({D1: ("B",)}, forced=(Forced("partial_fill", BUY, 0.5), Forced("partial_rest", BUY, rest)),
                 outages=(Outage(et(D1, kill), down),), book_loop=book_loop)


@pytest.mark.parametrize("kill, down, rest, book_loop",
                         [("15:51", 2, 5, False), ("15:52", 2, 6, False), ("15:52", 2, 6, True)],
                         ids=["killed-before-the-first-fill-is-booked", "killed-after-the-first-fill-is-booked",
                              "book-loop"])
def test_the_rest_fills_after_a_restart_between_the_two_partial_fills(kill, down, rest, book_loop):
    res = run_scenario(_scenario(kill, down, rest, book_loop))
    trace = "\n".join(res.trace)
    assert "partial_fill" in trace and "partial_rest" in trace, res.report()
    assert res.stats["kills"] == 1, res.report()
    up = max(i for i, t in enumerate(res.trace) if t.endswith("engine up"))
    fills = [i for i, t in enumerate(res.trace) if " fill coid=" in t and BUY in t]
    assert len(fills) == 2 and fills[-1] > up, res.report()  # both executions booked once; the rest after the restart
    intents = [t for t in res.trace if "om_intent" in t and BUY in t]
    assert len(intents) == 1, res.report()  # the restarted engine adopted the working order: no second buy
    assert res.ok, res.report()


def test_a_restart_in_the_send_minute_and_the_rest_in_the_last_bar_of_the_window():
    res = run_scenario(_scenario("15:50", 1, 8))
    assert res.stats["kills"] == 1, res.report()
    fills = [t for t in res.trace if " fill coid=" in t and BUY in t]
    assert len(fills) == 2 and "activity=20260803195900::2" in fills[-1], res.report()  # 15:59 New York
    assert res.ok, res.report()
