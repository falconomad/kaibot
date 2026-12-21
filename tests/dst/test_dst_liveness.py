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
import reach
from scenarios import buys_withheld_to_the_last_session, quiet, whole_send_behind_one_stop
from test_822_stop_and_flatten import market_orders
from world import D1, D2, D3, WEEKS, KeptBroker, Outage, Scenario, World, et, run_scenario, run_seed

from kaibot.broker.faulty import Forced

# Audit 6 (E36-2 #1539, E36-7 #1544): many of these worlds rest a fail-safe stop on the live rule, which the
# fail-safes no longer place (and the engine now cancels at its next sync): they run in the world they were written
# for (tests/conftest.py `failsafes_before_audit6`); the new behaviour: tests/test_audit6_e36_2_e36_7_failsafe_rule.py
pytestmark = pytest.mark.usefixtures("failsafes_before_audit6")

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


def test_a_down_order_read_does_not_hold_sales_behind_cancelled_stops():
    """#926, found by the liveness mode: only the single-order read is down on D3. The venue cancels both stops at
    once; the engine confirms the cancels from the open-orders list (neither stop is listed), the activities (no
    fill) and the position, and B's and C's due sales go out in the window."""
    res = run_scenario(stops_at_the_last_session(keep=(("endpoint", "order"),)))
    assert res.ok, res.report()


def test_one_failed_account_read_does_not_cost_the_sessions_buys():
    """#929, found by 12d (seed 110): the send's shorting read meets one 429 at D1 15:50; shorting counts as on for
    that pass (fail closed) and the account is read again at the next pass, so B is bought in its window."""
    res = run_scenario(quiet({D1: ("B",)}, forced=(Forced("rate_limit", "account|20260803T1950"),)))
    assert res.ok, res.report()


def test_a_buy_sent_after_a_failed_account_read_and_called_lost_is_not_sent_again():
    """#929 with #959/#967: the shorting read fails at D1 15:50, so B's buy goes out at a later pass; the venue
    takes it, the answer is lost and the lookups lag until the manager calls it lost. The read tried again must not
    open a way around the rule: a buy whose submit had no answer is never sent again on its day (one client id)."""
    buy = f"-B-{D1.replace('-', '')}-buy-1"
    res = run_scenario(quiet({D1: ("B",)}, book_loop=True, forced=(
        Forced("rate_limit", "account|20260803T1950"), Forced("submit_timeout_accepted", buy),
        Forced("lookup_lag", buy, 10), Forced("listing_lag", buy), Forced("hold", buy, 6))))
    assert res.ok, res.report()
    assert any(t.startswith("08-03 15:50") and "fault rate_limit account" in t for t in res.trace), res.report()
    assert any(buy in t and "reason=lost" in t for t in res.trace), res.report()  # called lost inside the window
    assert not any(buy in t and "resent" in t for t in res.trace), res.report()
    assert len({t.split("coid=")[1].split()[0] for t in res.trace if " om_intent " in t and "-B-20260803-buy-" in t}) \
        == 1, res.report()


def test_a_sale_whose_submit_was_lost_goes_again_under_its_own_id_while_the_account_read_fails():
    """#929 with #967: on D2 every pass's account read fails (shorting stays on: buys wait, sales go out); B's sale
    is taken by the venue, its answer lost and called lost. It is sent again only under its own client id."""
    sale = f"-B-{D2.replace('-', '')}-sell-1"
    res = run_scenario(quiet({D1: ("B",), D2: ()}, book_loop=True, forced=(
        *(Forced("rate_limit", f"account|20260804T{m}") for m in ("1950", "1951", "1952", "1953", "1954", "1955",
                                                                   "1956")),
        Forced("submit_timeout_accepted", sale + "|"), Forced("lookup_lag", sale + "|", 10),
        Forced("listing_lag", sale + "|"), Forced("hold", sale + "|", 6))))
    assert res.ok, res.report()
    assert sum(t.startswith("08-04 15:5") and "fault rate_limit account" in t for t in res.trace) >= 2, res.report()
    assert any(sale in t and "resent: called lost" in t for t in res.trace), res.report()
    assert len({t.split("coid=")[1].split()[0] for t in res.trace if " om_intent " in t and "-B-20260804-sell-" in t}) \
        == 1, res.report()


def test_the_liveness_mode_is_drawn_on_its_own_stream():
    """The same seed in the liveness mode is the same scenario plus the kept faults (on the live build). (Not a seed
    the ordinary mode draws into #807's watchdog close, audit 3 T-9: that focus is the ordinary mode's only.)"""
    for seed in range(1, 41):
        a, b = Scenario.from_seed(seed), Scenario.from_seed(seed, liveness=True)
        if a.forced:
            assert not b.forced
            continue
        assert a.keep == () and b.keep[0] == ("cancel", "stop") and b.keep[1][0] == "endpoint"
        assert b.book_loop and (a.plan, a.ready, a.outages, a.flatten, a.week) == (b.plan, b.ready, b.outages,
                                                                                  b.flatten, b.week)


@pytest.mark.parametrize("seed", range(FIRST, FIRST + LIVENESS_SEEDS))
def test_the_invariants_hold_in_the_liveness_mode(seed):
    res = run_seed(seed, liveness=True)
    reach.note(f"liveness-{seed}", res)  # audit 3 T-9 (#865): what the seed reached
    assert res.ok, res.report()


# ---------------------------------------------------------------- soak of 30 Nov 2026 (run 46421465873)
def test_flatten_and_stop_waits_only_for_the_stock_whose_stop_cancels_are_kept_lost():
    """Seed 797043064: the owner presses "Flatten and stop" at 14:41 on the last session; D is sold, but B's shares
    rest behind the watchdog's stop, every cancel of which the liveness mode loses until 30 minutes after the close
    (and the single-order read stays down). The venue refuses a sale of shares a working stop holds, so the flatten
    cannot finish in that session: the run stays open for B, and for B alone (the end state's own excuse)."""
    res = run_seed(797043064, week=next(w for w in WEEKS if w.name == "summer"), book_loop=True, liveness=True)
    assert res.ok, res.report()
    waits = [t for t in res.trace if "the run has not ended: Flatten and stop waits for" in t]
    assert waits and "['B']" in waits[0], res.report()


def test_without_the_kept_record_the_unfinished_flatten_is_a_violation(monkeypatch):
    """The teeth: the same run, the kept cancels no longer recorded as kept (so B is not the excused stock): the run
    that has not ended is a violation again, as it is for any stock the liveness mode did not keep."""
    real = KeptBroker._note

    def unmarked(self, fault, what):
        return real(self, fault, what.removesuffix(" kept") if fault == "cancel_lost" else what)

    monkeypatch.setattr(KeptBroker, "_note", unmarked)
    res = run_seed(797043064, week=next(w for w in WEEKS if w.name == "summer"), book_loop=True, liveness=True)
    assert "the owner pressed Flatten and stop and the run has not ended" in res.violations, res.report()
