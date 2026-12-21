"""Nightly soaks of 18-21 Dec 2026 (runs 50259424242, 50465554300, 50603316491, 50771637537, all on main c15cac9;
issue #1510): red every night since audit 6 T-3 (#1684, bab9693) made the seeds draw the events that were hand-written
only (`world.SEED_EVENTS`). Every one of the 35 failing seeds passes in its week without those events (`--week`).
Two of the causes are the simulation's own, fixed here; each test below fails without its fix (the teeth).

1. A split of a stock halted that week (seeds 282837909, 966654469, 114316623, ...): `World._on_action` made the daily
   store again from the feed's minute frames, which lack the halted minutes, so a session's last bar was read past
   the frame's end (IndexError: index 4289 is out of bounds for axis 0 with size 4286). The store is made from every
   minute (`whole`, a halt's day keeps its daily bar); a split now divides the kept minutes as the venue divides its
   own, and the store is made again from them.
2. Invariants 12a and 12d counted as chances to send the passes a drawn host event stops by design (seeds
   282637701, 282837713, 760524323): the Mac's clock off (`clock_back`: no order while the clocks disagree, M9 1.10;
   invariant 11 already excused it), the journal's disk failing (`journal_fail`: no order goes out before its intent
   is journalled) and a halt of the stock (the venue rests its orders, the engine reads the halt feed).
"""

from __future__ import annotations

import pytest
import world
from world import Checker, run_seed


def test_a_split_of_a_stock_halted_that_week_keeps_the_daily_store_whole():
    res = run_seed(966654469)  # march_gap: D halted 03-10 15:56-15:59 ET, then a split of D
    assert res.ok, res.report()
    assert res.scenario.host and res.scenario.host[0][0] == "halt"
    assert any("split" in str(a) for a in res.stats.get("corporate_actions", [])), res.stats


def test_the_split_made_from_the_halted_feed_reads_past_its_end(monkeypatch):
    """The teeth: the daily store made again from the feed's frames, as before."""
    monkeypatch.setattr(world.World, "_on_action", _on_action_from_feed)
    with pytest.raises(IndexError):
        run_seed(966654469)


def _on_action_from_feed(self, a: dict) -> None:
    if a["kind"] in ("split", "spin_off"):
        world.daily_from(self.history.frames, self.week, self.stocks, self._shapes)


@pytest.mark.parametrize("seed,why", [
    (282637701, "clock_back: the Mac's clock 150 s fast through D2's window (march_gap, 03-10)"),
    (282837713, "journal_fail: the journal's disk fails 15:50-16:00 on D2 (new_year, 12-31)"),
    (760524323, "halt: B halted from 15:45 on D2 to the next morning (october_gap, 11-02)"),
])
def test_a_window_a_host_event_stops_is_no_chance_to_send(seed, why):
    res = run_seed(seed)
    assert res.ok, f"{why}\n{res.report()}"


@pytest.mark.parametrize("seed,teeth", [
    (282637701, "host"),
    (282837713, "host"),
    (760524323, "halt"),
])
def test_counting_those_passes_as_chances_fails_12a(monkeypatch, seed, teeth):
    """The teeth: the passes counted as chances again, as before: 12a fails for the stopped sale."""
    if teeth == "host":
        monkeypatch.setattr(Checker, "_host_off", lambda self, now: False)
    else:
        monkeypatch.setattr(Checker, "halted", lambda self, now: frozenset())
    res = run_seed(seed)
    assert any(v.startswith("invariant 12a: the due sale of ") for v in res.violations), res.report()
