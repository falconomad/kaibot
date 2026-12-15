"""#1420 (seed 765383800, summer, book loop, liveness): Flatten and stop ended the run while the watchdog's sale of B
was still unbooked, so the ended run's ledger kept B 23 and missed the sale's cash for good.

The chain: D1's 15:50 buy of B (23) fills and its activity is hidden 1500 minutes. On D2 the owner presses "Flatten and
stop" at 15:53 and the engine is killed for 1100 minutes. The watchdog closes B at 15:55, so the venue holds nothing.
On D3 the engine starts: its start-up sync books the late buy (ledger B 23), and the watchdog's sale waits in the
order manager's `foreign` (#855 books such a sale once the ledger holds its shares). Only the reconciliation's read
(`recon_view`) and an order sync with work to do booked it. The start-up reconciliation failed on the account read
(kept down), and the sync had nothing open, so the sale stayed unbooked. `_nothing_to_sell` then saw a venue with
no B and ended the run. The fix has three parts:
- the start-up books a fail-safe's sale as soon as its shares are booked;
- every sync books one, also with no order open;
- the stopped engine retries a failed reconciliation (closed market and idle passes too)."""

from __future__ import annotations

from scenarios import quiet
from world import D1, D2, Outage, et, run_scenario

from kaibot.broker.faulty import Forced


def _scenario():
    return quiet({D1: ("B",)}, watchdog=True, flatten=et(D2, "15:53"), book_loop=True,
                 outages=(Outage(et(D2, "15:53"), 1100),),
                 forced=(Forced("fill_dropped", "|B|buy", 1500),), keep=(("endpoint", "account"),))


def test_the_watchdogs_sale_made_while_the_engine_was_down_is_booked_before_the_run_ends():
    res = run_scenario(_scenario())
    assert res.ok, res.report()
    assert not any("ledger's shares" in v or "ledger's cash" in v for v in res.violations), res.report()


def test_the_stopped_engine_retries_its_failed_reconciliation():
    """The start-up reconciliation failed on the kept account read (its `reconcile_blocked` event; a check that
    raised journals no row) and the run is ended (a stopped engine). Within RECHECK_MINUTES it is tried again and,
    with no run to compare, succeeds: the stale failure does not stay on the heartbeat for good. Before #1420 no
    pass of a stopped engine ever checked again."""
    res = run_scenario(_scenario())
    d3 = [t.strip() for t in res.trace if t.strip().startswith("08-05")]
    up = next(i for i, t in enumerate(d3) if t.endswith("engine up"))
    rechecks = [t for t in d3[up:] if "reconcile when=recheck ok=True" in t]
    assert rechecks and rechecks[0][6:11] <= "10:30", res.report()
