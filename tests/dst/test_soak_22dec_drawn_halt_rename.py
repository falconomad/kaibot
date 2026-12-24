"""Soak of 22 Dec 2026 on main e60fbe8f (run 51005450262, dispatched by QA-Ops; seed 516450405, new_year week).

The seed draws a rename (C becomes CN before the 31 Dec open) and a halt of C from 15:10 ET on the run's last
session to the next morning. The rename's buy was booked late (its fill activity hidden for 1500 minutes), so the
engine sells CN at the first send after the booking, 4 Jan 15:50 ET. The company is halted then: the venue trades CN
on C's bars and the halt took them away, so the sale rests and expires at the close. The run ends that evening.

Nothing is wrong in the engine: it sent the sale in its window. The checker's excuse for a stock the last window
could not trade (`Checker.stuck_at_end`, `halted_through`) looked the halt up by the old ticker only, so it called the
held CN a violation ("at the end the book holds ('B', 'CN', 'D'); the latest decision wanted ('B', 'D')"). A halt is
the company's: it now covers the tickers a rename or a stock merger gave it.

Also fixed: the report's "run it again" named the week. A named week draws no events (audit 6 T-3, #1684), so that
command passed. A seed with drawn events is now reproduced without --week, and its regression-line hint says to guard
it with a test like this one."""

from __future__ import annotations

from world import Checker, Scenario, run_seed

SEED = 516450405


def test_a_halt_follows_the_company_through_its_ticker_change():
    res = run_seed(SEED)
    assert res.ok, res.report()
    s = res.scenario
    assert s.drawn and s.week.name == "new_year" and [h[:2] for h in s.host] == [("halt", "C")]
    assert "symbol_change" in res.stats["corporate_actions"]


def test_without_following_the_rename_the_held_ticker_is_a_violation(monkeypatch):
    """Teeth: the excuse is what the rename changes, nothing else."""
    monkeypatch.setattr(Checker, "_with_new_tickers", lambda self, syms: frozenset(syms))
    res = run_seed(SEED)
    assert not res.ok and any("('B', 'CN', 'D')" in v for v in res.violations), res.report()


def test_a_drawn_seed_is_reproduced_without_the_week():
    s = Scenario.from_seed(SEED)
    assert s.drawn
    line = next(ln for ln in run_seed(SEED).report().splitlines() if ln.startswith("run it again"))
    assert "--week" not in line and f"run_seed.py {SEED} --book-loop" in line
    named = Scenario.from_seed(SEED, week=s.week)
    assert not named.drawn and not named.host  # a named week replays the scenario without its drawn events
