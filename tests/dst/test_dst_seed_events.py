"""Audit 6, T-3 (#1684): the seeds draw the kinds of event that existed only as hand-written single cases.

`world.seed_events` gives a share of the seeds (live process's engine, three stocks, the new weeks, the ordinary
mode) one or two of `SEED_EVENTS`: a trade halt with the halt feed on, a refused buy, a 401 burst, a duplicate answer,
a ticker change, a stock merger, a failing journal, a clock step. Its own stream, so nothing else a seed draws moves.
And the three dividend switches are on (their defects #1395, #1307, #1394 are fixed): a share of the seeds draws
dividends, a net that differs and a row listed twice. What the seeds reach is checked by tests/dst/reach.py.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import replace

import pytest
import reach
import world
from world import SEED_EVENTS, SUMMER, Scenario, dividend_draw

PER_PR = range(1, 201)  # the `dst` workflow's seeds of every pull request


def _kinds(sc: Scenario) -> set[str]:
    named = {"submit_refused": "refused_buy", "auth_burst": "auth_burst", "duplicate_answer": "duplicate_answer",
             "ca_rename": "ca_rename", "ca_stock_merger": "ca_stock_merger"}
    out = {named[f.fault] for f in sc.forced if f.fault in named}
    return out | {h[0] for h in sc.host}


def test_t6_3_the_per_pr_seeds_draw_every_kind():
    seen = Counter(k for s in PER_PR for k in _kinds(Scenario.from_seed(s)))
    assert set(seen) == set(SEED_EVENTS), seen
    assert min(seen.values()) >= 3, seen


def test_t6_3_a_halt_comes_with_the_feed_and_only_where_the_draw_allows():
    for s in PER_PR:
        sc = Scenario.from_seed(s)
        if any(h[0] == "halt" for h in sc.host):
            assert sc.halt_feed
        if _kinds(sc):
            assert sc.week is not SUMMER and sc.book_loop and not sc.book
    for s in range(1, 40):  # never in the liveness mode nor on the big book
        assert not _kinds(Scenario.from_seed(s, liveness=True))
        assert not _kinds(Scenario.from_seed(s, book=80, rule="scripted"))


def test_t6_3_the_draw_moves_nothing_else_a_seed_draws(monkeypatch):
    drawn = [s for s in PER_PR if _kinds(Scenario.from_seed(s))][:25]
    on = {s: Scenario.from_seed(s) for s in drawn}
    monkeypatch.setattr(world, "SEED_EVENTS_SHARE", 0.0)
    for s in drawn:
        off = Scenario.from_seed(s)
        assert not _kinds(off) and not off.halt_feed and off.host == ()
        assert set(off.forced) <= set(on[s].forced)
        assert replace(on[s], forced=off.forced, host=(), halt_feed=False) == off, s


def test_t6_3_the_dividend_switches_are_on():
    assert world.DIVIDEND_IN_SEEDS and world.DIVIDEND_NET_IN_SEEDS and world.DIVIDEND_TWICE_IN_SEEDS
    drawn = [s for s in PER_PR if dividend_draw(s)[0] > 0]
    sc = [Scenario.from_seed(s) for s in drawn]
    live = [x for x in sc if x.book_loop and not x.book]
    assert live and all(x.dividend_p > 0 for x in live)
    assert any(x.dividend_net for x in live) and any(x.dividend_twice for x in live)


@pytest.mark.parametrize("row", ["fault submit_refused", "fault auth_burst", "fault duplicate_answer",
                                 "halt_with_feed", "journal_fail", "clock_back", "ca_rename", "ca_stock_merger",
                                 "dividend"])
def test_t6_3_the_reach_check_requires_the_new_kinds(row):
    assert row in reach.REQUIRED and row not in reach.NOT_REQUIRED
