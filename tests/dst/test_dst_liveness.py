"""Audit 3, T-5 (M25 11.3, #860): a due-send check for buys (invariant 12d) and a liveness mode.

Before this, a buy that left a session late was invisible: invariant 11 needs only that the send is journalled, 12a
is for sales, and the end state is judged after a last session in which every fault was healed, when the carry buys
whatever the earlier sessions lost. The audit's planted bug "withhold every buy until the last session" passed 0 of
40 seeds. 12d (world.Checker): a buy the journalled send wants, with two chances or more for that stock in the
window and no `md_withheld` for it, reaches the venue in the window.

The liveness mode (`run_seed(..., liveness=True)`, `Scenario.keep`): the last session is healed but for two faults,
kept until 30 minutes after its close: the cancels of the stock whose fail-safe stop rests at the venue are lost, and
one read endpoint stays down. Every other stock's due sale (12a) and every due buy that does not need the kept read
(12d) must still go out in that window. TigerBeetle's simulator makes the same split between a safety mode that heals
everything and a liveness mode that keeps some failures for good.
"""

from __future__ import annotations

import os

import pytest
from scenarios import buys_withheld_to_the_last_session, quiet, whole_send_behind_one_stop
from test_822_stop_and_flatten import market_orders
from world import D1, D2, D3, KNOWN, Outage, Scenario, World, et, run_scenario, run_seed

from kaibot.broker.faulty import Forced

LIVENESS_SEEDS = int(os.environ.get("KAIBOT_DST_LIVENESS_SEEDS", "2"))
FIRST = int(os.environ.get("KAIBOT_DST_FIRST", "1"))


def stops_at_the_last_session(keep: tuple = (("cancel", "stop"),)) -> Scenario:
    """D1 buys B and C; the engine pauses at 15:56 on D2, after the window, and the watchdog stops both; the stops
    rest into D3, the last session, whose decision sells B and C and buys D. Kept: B's cancels are lost all window
    (B is the first stock with a resting stop at the heal)."""
    return quiet({D1: ("B", "C"), D3: ("D",)}, watchdog=True, book_loop=True,
                 outages=(Outage(et(D2, "15:56"), 3, kill=False),), keep=keep)


def test_the_stop_whose_cancel_is_lost_waits_and_the_rest_of_the_last_send_goes_out():
    w = World(stops_at_the_last_session())
    res = w.run()
    assert res.ok, res.report()
    assert w.faulty.cancel_of == "B" and any("cancel_lost o3 kept" in t for t in res.trace), res.report()
    sent = {(s, side) for s, side, t in market_orders(w, D3) if "15:50" <= t < "15:57"}
    assert ("C", "sell") in sent and ("D", "buy") in sent, sent
    assert ("B", "sell") not in sent, sent  # never sent against its own resting stop


@pytest.mark.parametrize("endpoint", ["positions", "account"])
def test_with_a_read_kept_down_too_the_other_due_sale_goes_out(endpoint):
    """A read the buys wait for by design is down all of D3 as well: D waits (excused), C is still sold (#737)."""
    w = World(stops_at_the_last_session(keep=(("cancel", "stop"), ("endpoint", endpoint))))
    res = w.run()
    assert res.ok, res.report()
    sent = {(s, side) for s, side, t in market_orders(w, D3) if "15:50" <= t < "15:57"}
    assert ("C", "sell") in sent and ("B", "sell") not in sent, sent


def test_the_healed_last_session_cannot_see_a_send_held_behind_one_stop(monkeypatch):
    """Why the liveness mode exists: #822 class 1 planted back (one open stop holds the whole send). On a healed last
    session B's cancel works at the first try, so the planted bug passes every invariant; with B's cancel kept lost
    it holds C's sale and D's buy, and 12a and 12d say so."""
    whole_send_behind_one_stop(monkeypatch)
    healed = run_scenario(stops_at_the_last_session(keep=()))
    assert healed.ok, healed.report()
    res = run_scenario(stops_at_the_last_session())
    assert not res.ok
    assert any("invariant 12a: the due sale of C" in v for v in res.violations), res.report()
    assert any("invariant 12d: the due buy of D" in v for v in res.violations), res.report()


def test_a_buy_withheld_to_the_last_session_breaks_12d(monkeypatch):
    """The audit's planted bug on a quiet buy: the end state is right (the healed D3 carries it), only 12d sees it."""
    buys_withheld_to_the_last_session(monkeypatch)
    res = run_scenario(quiet({D1: ("B",)}))
    assert [v for v in res.violations if "invariant 12d" in v] == res.violations, res.report()
    assert any("the due buy of B on 2026-08-03" in v for v in res.violations), res.report()


@pytest.mark.xfail(strict=True, reason="#926: a down single-order read holds sales behind cancelled stops")
def test_a_down_order_read_does_not_hold_sales_behind_cancelled_stops(monkeypatch):
    """#926, found by the liveness mode: only the single-order read is down on D3. The venue cancels both stops at
    once, the engine cannot confirm it, and B's and C's due sales wait the whole window, although the open-orders
    list shows that neither stop is open. Without the KNOWN entry the oracle says so."""
    monkeypatch.delitem(KNOWN, 926)
    res = run_scenario(stops_at_the_last_session(keep=(("endpoint", "order"),)))
    assert res.ok, res.report()


@pytest.mark.xfail(strict=True, reason="#929: one failed account read skips every buy of the session")
def test_one_failed_account_read_does_not_cost_the_sessions_buys(monkeypatch):
    """#929, found by 12d (seed 110): the send's once-a-session shorting read meets one 429 at D1 15:50; shorting
    counts as on (fail closed) and is not read again that session, so B is skipped at every pass of the window.
    Without the KNOWN entry 12d says so."""
    monkeypatch.delitem(KNOWN, 929)
    res = run_scenario(quiet({D1: ("B",)}, forced=(Forced("rate_limit", "account|20260803T1950"),)))
    assert res.ok, res.report()


def test_the_liveness_mode_is_drawn_on_its_own_stream():
    """The same seed in the liveness mode is the same scenario plus the kept faults (on the live build)."""
    for seed in range(1, 41):
        a, b = Scenario.from_seed(seed), Scenario.from_seed(seed, liveness=True)
        assert a.keep == () and b.keep[0] == ("cancel", "stop") and b.keep[1][0] == "endpoint"
        assert b.book_loop and (a.plan, a.ready, a.outages, a.flatten, a.week) == (b.plan, b.ready, b.outages,
                                                                                  b.flatten, b.week)


@pytest.mark.parametrize("seed", range(FIRST, FIRST + LIVENESS_SEEDS))
def test_the_invariants_hold_in_the_liveness_mode(seed):
    res = run_seed(seed, liveness=True)
    assert res.ok, res.report()
