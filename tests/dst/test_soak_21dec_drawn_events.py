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


# The owner's ruling of 21 Dec 2026 (#1510): the checker learns the end states of the drawn events too.
# 3. A ticker change or stock merger: the engine sells the new ticker at the first send after the action
#    (`not_in_daily_view`); `held_by_action` keeps only a new ticker no journalled send has listed since.
# 4. The last session's window could not trade a name (fewer than two passes without a drawn host event or a halt of
#    it): the run ends that evening, so its end state is not judged (`stuck_at_end`); 12a/12d judged every other window.
# 5. "Flatten and stop" with a stock halted from the press through the close: only that stock may stay held, and the
#    run open for it (`halted_through`); anything else left is still a violation.
@pytest.mark.parametrize("seed,why", [
    (282937778, "stock merger B->BQ on D2; the engine sold BQ in D2's and D3's windows"),
    (966654722, "ticker change D->DN on D2"),
    (114316854, "C halted through D3's whole window"),
    (282737818, "the Mac's clock 30 s fast through D3's window"),
    (349854283, "journal_fail 15:50-15:53 on D3: the error halt holds D's buy for the rest of the window"),
    (282837662, "Flatten and stop with C halted from 15:10 to the next morning"),
    (760424639, "Flatten and stop at 15:55 with D halted from 15:52 to the next morning"),
])
def test_the_end_state_follows_the_drawn_event(seed, why):
    res = run_seed(seed)
    assert res.ok, f"{why}\n{res.report()}"


def test_judging_the_last_window_it_could_not_trade_fails_the_end_state(monkeypatch):
    """The teeth of 4: the stuck names judged again, as before."""
    monkeypatch.setattr(Checker, "stuck_at_end", lambda self, names, buys=(): set())
    res = run_seed(114316854)
    assert any(v.startswith("at the end the book holds") for v in res.violations), res.report()


def test_a_flatten_waits_only_for_the_halted_stock(monkeypatch):
    """The teeth of 5: no halt excused, as before: invariant 14 fails."""
    monkeypatch.setattr(Checker, "halted_through", lambda self, start, until: set())
    res = run_seed(760424639)
    assert any(v.startswith("invariant 14:") for v in res.violations), res.report()
