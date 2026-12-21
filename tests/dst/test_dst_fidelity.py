"""Audit 3 T-16 (simulator half) and T-17 (#868): the simulated world's watchdog and the checker's count.

T-16. The real watchdog acts on a heartbeat older than STALE_S (90 s): nine missed beats of a loop that beats every
ten seconds. The world moves its clock in steps, and its watchdog used to read the heartbeat the last PASS wrote: on
the morning of Fri 27 Nov (seed 796779796) the world's 09:25 pass was followed by the session's first minute at
09:31, and the watchdog put an emergency stop on a live engine's position ("engine heartbeat 360 s old"). Now a live
loop's beat is written before every poll (`World.watchdog`), so only an engine that is down, paused, asleep or
reducing only (no heartbeat: engine/__main__.make_beat) goes stale.

The other half of T-16, what Alpaca does to a resting stop at a split, is not settled here: Alpaca's order
documentation says non-marketable GTC limit orders are price-adjusted at corporate actions, trailing stops may be
cancelled or adjusted at splits, and bracket legs carry DNR/DNC (never adjusted), but it says nothing of a plain GTC
stop such as the fail-safes' `kbwd-`/`kbdm-` stops. The simulator keeps its stop unadjusted (the harsher case,
tests/dst/test_822_split_and_failsafe_sale.py) until Alpaca answers.

T-17. One defect was reported as many violations: seed 796863339 with the split's ratio inferred (#822 class 3, the
fix taken away; in the world it was found in, whose watchdog read the last pass's heartbeat) gave four, the same
share count off at two sessions' 7b checks, at quiescence and in the engine's own reconciliation. `World.bad` now
takes what a violation is a symptom of; one seen again goes to the trace.
"""

from __future__ import annotations

from dataclasses import replace

import pytest
from scenarios import quiet, silent_tick
from world import D1, D2, WEEKS, Outage, Scenario, World, et, run_scenario, run_seed, share_defects

from kaibot.engine.corporate import CorporateActions
from kaibot.engine.journal import JournalStore
from kaibot.engine.live_daily import UNCONFIRMED, LiveDaily

# Audit 6 (E36-2 #1539, E36-7 #1544): many of these worlds rest a fail-safe stop on the live rule, which the
# fail-safes no longer place (and the engine now cancels at its next sync): they run in the world they were written
# for (tests/conftest.py `failsafes_before_audit6`); the new behaviour: tests/test_audit6_e36_2_e36_7_failsafe_rule.py
pytestmark = pytest.mark.usefixtures("failsafes_before_audit6")

TG = next(w for w in WEEKS if w.name == "thanksgiving_no_calendar")
OCT = next(w for w in WEEKS if w.name == "october_gap")


def test_the_watchdog_does_not_act_on_a_live_engine(monkeypatch):
    """Seed 796779796: no watchdog act while the engine's loop is running."""
    acts: list[tuple[str, bool]] = []
    poll = World.watchdog

    def watched(self, beat=True):
        before = self.stats["watchdog_acts"]
        alive = self.alive() and beat
        poll(self, beat)
        if self.stats["watchdog_acts"] > before:
            acts.append((str(self.clock()), alive))

    monkeypatch.setattr(World, "watchdog", watched)
    res = run_seed(796779796, week=TG, book_loop=True)
    assert res.ok, res.report()
    assert not [a for a in acts if a[1]], acts
    assert not any("watchdog:" in t and "11-27 09:31" in t for t in res.trace), res.report()


def test_the_watchdog_still_acts_on_a_paused_engine():
    """The other side: a pause of five minutes (no beat) is acted on, as before."""
    res = World(quiet({D1: ("B",)}, watchdog=True, book_loop=True,
                      outages=(Outage(et(D2, "10:00"), 5, kill=False),))).run()
    assert res.ok, res.report()
    assert res.stats["watchdog_acts"] >= 1, res.report()


def test_one_defect_is_reported_once(monkeypatch):
    """Seed 796863339 with the split's ratio inferred again (the #822 class 3 fix taken away): one violation, the
    first sighting; the later ones are in the trace."""
    monkeypatch.setattr(CorporateActions, "_announced_splits", lambda self, today, rows: None)
    # in the world the seed was found in: its watchdog read the last pass's heartbeat (before T-16's fix above, the
    # watchdog's stop that sells under the split came from that; with the fix the seed no longer meets the split
    # under a stop at all)
    monkeypatch.setattr(World, "watchdog", lambda self, beat=True: None if self.dog is None or self.healed
                        or self.mac_asleep is not None else self.poll())
    # and whose drift check read the engine's own lagging fill of D on 30 Oct as drift (#1126): the halt that put
    # the watchdog's stop under the split. With #1126's fix the seed books the inferred split without a stop's sale
    monkeypatch.setattr(LiveDaily, "unbooked_shares", lambda self: {})
    # the world the seed was found in, before the final tests audit's draws (findings 5, 6): no network spell, the
    # unadjusted split rule, forward splits only, per-call 429 minutes, one-execution partial fills; and its settle
    # read held to POLL_EVERY before the auction (#822, seed 797259961): with that fix the engine books the fill in
    # time and the seed meets no stop under the split
    monkeypatch.setattr(LiveDaily, "_due_before_auction", staticmethod(lambda om, settle: any(
        r.state in UNCONFIRMED or r.tif != "cls" for r in om.live.values())))
    # and whose venue applied the split at once (#1179's paper venue that keeps the old count is not this test's)
    # and whose engine did not beat from inside a tick (E-1, #1196: the send's beats and the history load's): they
    # move the heartbeat the watchdog reads, and with them the seed no longer meets the split under its stop
    silent_tick(monkeypatch)
    # and whose heartbeat shared the one breaker of every Supabase call (audit 6, E36-3 #1540 gave it its own: a
    # failed read no longer skips the beat, which moves the heartbeat the watchdog reads)
    shared = JournalStore._remote
    monkeypatch.setattr(JournalStore, "_remote", lambda self, fn, beat=False: shared(self, fn))
    sc = Scenario.from_seed(796863339, week=OCT, book_loop=True)
    res = run_scenario(replace(sc, profile=replace(sc.profile, network_down=0.0), split_orders="unadjusted",
                               reverse_splits=False, audit_v1_venue=False, paper_split=None))
    assert len(res.violations) == 1, res.report()
    assert "are not the venue's" in res.violations[0]
    assert sum("(the same defect again)" in t for t in res.trace) >= 2, res.report()


def test_bad_counts_a_defect_once_and_a_new_one_again():
    w = World(quiet({D1: ("B",)}))
    try:
        w.bad("7b: shares {'D': 15.0} vs {'D': 30.0}", share_defects({"D": 15.0}, {"D": 30.0}))
        w.bad("quiescence: shares {'D': 15.0} vs {'D': 30.0}", share_defects({"D": 15.0}, {"D": 30.0, "C": 0.0}))
        w.bad("quiescence: shares {'D': 15.0, 'C': 2.0} vs {'D': 30.0}", share_defects({"D": 15.0, "C": 2.0},
                                                                                       {"D": 30.0}))
        w.bad("no defect named: always counted")
        w.bad("no defect named: always counted")  # (the same text is still one violation, as before)
    finally:
        import shutil
        shutil.rmtree(w.root, ignore_errors=True)
    assert w.violations == ["7b: shares {'D': 15.0} vs {'D': 30.0}",
                            "quiescence: shares {'D': 15.0, 'C': 2.0} vs {'D': 30.0}",
                            "no defect named: always counted"]


@pytest.mark.parametrize(("mine", "theirs", "n"), [({"D": 15.0}, {"D": 15.0}, 0), ({"D": 15.0}, {}, 1),
                                                   ({}, {"D": 0.0}, 0), ({"B": 1.0, "D": 2.0}, {"D": 3.0}, 2)])
def test_share_defects(mine, theirs, n):
    assert len(share_defects(mine, theirs)) == n


def test_the_hand_written_split_under_a_stop_reports_its_defect_once(monkeypatch):
    """#822 class 3's minimal case (a paused engine, so the stop is a real one), the fix taken away: one violation."""
    from test_822_split_and_failsafe_sale import SPLIT_UNDER_STOP

    monkeypatch.setattr(CorporateActions, "_announced_splits", lambda self, today, rows: None)
    # and the late retry's split credit on a flat book (seeds 2797239635 / 2797244405) taken away too: it adopts the
    # split's 23 new shares left after the stop's sale from Alpaca's record (correct books), which heals the planted
    # defect by another path; the check's teeth are what this test proves
    monkeypatch.setattr(CorporateActions, "_late_credits_flat", lambda self, b: None)
    res = World(SPLIT_UNDER_STOP).run()
    assert len([v for v in res.violations if "are not the venue's" in v or "reconciliation" in v]) == 1, \
        res.report()
