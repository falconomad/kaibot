"""Soak of 4 Dec 2026 (run 47377580681 on main 4cc1d58; seeds 797402129, 797402385, 797402715, 797402814): invariant 7b,
"executions not booked" and "the ledger's cash differs from the venue's", execution 20260803195000::1.

The chain #865's generator now draws (#807's ingredients): D1's 15:50 buy of B fills, its activity is hidden 1500
minutes; the owner presses "Flatten and stop" on D2 at 15:51, the command waits for the unbooked buy (#533); the engine
pauses over D2's close and the watchdog sells the venue's B. The venue then held no B, so `_nothing_to_sell` ended the
run at once ("unbooked shares the venue does not hold leave nothing to sell"). With the run ended nothing read the
fills again: the buy's late activity and the watchdog's sale (booked only once the ledger holds its shares, #855) were
never booked, and the ledger's cash stayed short by the difference. An engine fault, older than the live release
rel-20261204-1 (f672068 fails the seeds too); the generator change of #865 only drew it. The run now waits for the
buy's booking (`Engine._om_unbooked_buy`), then books the sale and ends.
"""

from __future__ import annotations

import pytest
from scenarios import quiet
from world import D1, D2, Outage, et, run_scenario

from kaibot.broker.faulty import Forced
from kaibot.engine.core import Engine

# Audit 6 (E36-2 #1539, E36-7 #1544): these seeds' story is a fail-safe stop on the live rule, which the fail-safes no
# longer place (and the engine now cancels at its next sync): the world they were found in (tests/conftest.py)
pytestmark = pytest.mark.usefixtures("failsafes_before_audit6")


def _scenario(book_loop: bool):
    return quiet({D1: ("B",)}, watchdog=True, flatten=et(D2, "15:51"), book_loop=book_loop,
                 outages=(Outage(et(D2, "15:58"), 2, kill=False),),
                 forced=(Forced("fill_dropped", "|B|buy", 1500),))


@pytest.mark.parametrize("book_loop", [True, False])
def test_flatten_and_stop_waits_for_a_buy_a_fail_safe_sold_before_its_activity_came(book_loop):
    res = run_scenario(_scenario(book_loop))
    assert res.ok, res.report()
    assert any('"closed": ["B"]' in t for t in res.trace), res.report()


def test_ending_the_run_on_the_venue_s_shares_alone_loses_both_bookings(monkeypatch):
    """The teeth: without the wait for the buy, invariant 7b breaks as in the soak."""
    monkeypatch.setattr(Engine, "_om_unbooked_buy", lambda self: False)
    res = run_scenario(_scenario(True))
    assert any("executions are not booked" in v for v in res.violations), res.report()
    assert any("ledger's cash moved" in v for v in res.violations), res.report()

