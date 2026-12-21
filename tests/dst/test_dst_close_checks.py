"""Audit 3, T-6 (M25 11.4, #861): a flatten completes the same session (invariant 14), and the books equal the venue
at every session's close (invariant 7b), not only once after the healed last session.

Before this, the fault-free scenario of #822 class 2 (a send at 15:50, "Flatten and stop" at 15:51) was "OK" to every
invariant when another session followed: the fills were booked and the just-bought shares sold at 09:31-09:32 the
next session, and the end state was right. It failed only on the last simulated session, where no session followed,
and the generator drew the flatten on D2 twice as often as on D3. #910 fixed the engine; these checks make the
simulation see the class on any session.
"""

from __future__ import annotations

from datetime import timedelta

import pytest
from scenarios import quiet
from world import D1, D2, D3, NY, World, et, run_scenario, run_seed

from kaibot.engine import live_daily as ld
from kaibot.engine.orders import OrderManager

# Audit 6 (E36-2 #1539, E36-7 #1544): many of these worlds rest a fail-safe stop on the live rule, which the
# fail-safes no longer place (and the engine now cancels at its next sync): they run in the world they were written
# for (tests/conftest.py `failsafes_before_audit6`); the new behaviour: tests/test_audit6_e36_2_e36_7_failsafe_rule.py
pytestmark = pytest.mark.usefixtures("failsafes_before_audit6")

FLATTEN_AFTER_SEND = {day: {D1: ("B",), day: ("C",)} for day in (D2, D3)}  # sell B, buy C at 15:50; flatten 15:51


def settle_read_waits_a_day(mp) -> None:
    """#910's class-2 fix taken away: a finished order's unbooked fill is read again only after a day (the old
    behaviour: with no order of the path open, nothing read the activities until the next session)."""
    mp.setattr(ld, "SETTLE_EVERY", timedelta(days=2))


def fills_booked_next_morning(mp) -> None:
    """A planted booking fault the end state cannot see: the order manager reads the venue only before 15:00 New
    York, so a fill of the send window is booked at the next session's open. Every other invariant holds."""
    sync = OrderManager.sync

    def morning_only(self, *a, **kw):
        if self.now().astimezone(NY).hour >= 15:
            return None
        return sync(self, *a, **kw)

    mp.setattr(OrderManager, "sync", morning_only)


@pytest.mark.parametrize("book_loop", [True, False], ids=["book_loop", "intraday"])
@pytest.mark.parametrize("day", [D2, D3], ids=["a_session_follows", "last_session"])
def test_a_flatten_a_minute_after_the_send_is_judged_at_that_close(day, book_loop):
    w = World(quiet(FLATTEN_AFTER_SEND[day], flatten=et(day, "15:51"), book_loop=book_loop))
    res = w.run()
    assert res.ok, res.report()
    assert w.check.close_judged[day] == ["14", "7b"], w.check.close_judged
    assert w.check.close_judged[D1] == ["7b"]


@pytest.mark.parametrize("book_loop", [True, False], ids=["book_loop", "intraday"])
def test_a_flatten_finished_a_session_late_breaks_14_when_a_session_follows(book_loop, monkeypatch):
    """The issue's done-when: the fault-free flatten scenario fails on the second session too, with #910's fix
    planted away (before invariant 14 that run was OK: the next session finished the flatten)."""
    settle_read_waits_a_day(monkeypatch)
    res = run_scenario(quiet(FLATTEN_AFTER_SEND[D2], flatten=et(D2, "15:51"), book_loop=book_loop))
    assert not res.ok
    assert any(v.startswith("invariant 14: the owner pressed Flatten and stop at 15:51 on 2026-08-04")
               for v in res.violations), res.report()


def test_fills_booked_the_next_morning_break_7b_only(monkeypatch):
    """7b's teeth: the books lag the venue every evening and catch up every morning, so the run ends right."""
    fills_booked_next_morning(monkeypatch)
    res = run_scenario(quiet({D1: ("B",), D2: ("C",)}))
    assert not res.ok
    assert all(v.startswith("invariant 7b") for v in res.violations), res.report()
    assert any("at 2026-08-03's close plus 30 minutes the ledger's shares {} are not the venue's {'B': 23.0}" in v
               for v in res.violations), res.report()


def test_a_fail_safe_stop_that_fills_while_the_engine_runs_is_booked_that_session():
    """#911's split under a resting watchdog stop: the stop sells 23 B at D2's open, while the engine runs. Since #939
    (`LiveDaily._adopt_filled_stops`) the fill is booked at the next read of the fills (09:31), so the books equal
    the venue at D2's close."""
    from test_822_split_and_failsafe_sale import SPLIT_UNDER_STOP

    w = World(SPLIT_UNDER_STOP)
    res = w.run()
    assert res.ok, res.report()
    assert "7b" in w.check.close_judged["2026-08-04"], w.check.close_judged


def test_without_adopting_a_filled_stop_the_books_differ_at_that_close(monkeypatch):
    """The teeth, #939's adoption planted away: the fill waits for the next send, and only 7b sees it at D2's close
    (the end state is right: the next session books it). Found while writing 7b: issue #940, fixed by #939."""
    from test_822_split_and_failsafe_sale import SPLIT_UNDER_STOP

    monkeypatch.setattr(ld.LiveDaily, "_adopt_filled_stops", lambda self, om: [])
    res = run_scenario(SPLIT_UNDER_STOP)
    assert any(v.startswith("invariant 7b: at 2026-08-04's close plus 30 minutes the ledger's shares {'B': 46.0}")
               for v in res.violations), res.report()


def test_a_session_with_an_outage_or_a_late_fault_is_not_judged():
    """The conditions: a pause over D2's window takes D2 out of 7b, the other sessions are judged."""
    from world import Outage

    w = World(quiet({D1: ("B",), D2: ("C",)}, outages=(Outage(et(D2, "15:40"), 30, kill=False),)))
    res = w.run()
    assert res.ok, res.report()
    assert not w.check.close_judged.get(D2) and w.check.close_judged[D1] == ["7b"], w.check.close_judged
    assert w.check.close_judged[D3] == ["7b"]


def test_the_seeds_reach_both_checks():
    """Over the first 30 seeds 7b is judged on many sessions; 14 needs a flatten with a clean rest of session."""
    seen = {"7b": 0, "14": 0}
    for seed in range(1, 31):
        res = run_seed(seed)
        assert res.ok, res.report()
        for c in res.stats["close_checks"]:
            seen[c] += 1
    assert seen["7b"] >= 10, seen
