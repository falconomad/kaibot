"""Audit 3, T-7 and T-11's "real rule" (M25 11.5, #862): a realistic simulated book with an independent size check,
decided by the real trend_momentum rule.

Before this, the simulated book was one to three names of three, at under 10% of equity each, so cash never bound,
and invariant 5 compared the venue with the largest journalled target: the engine's own number. Planted sizing bugs
(every buy at half, at three times, at one share) passed every seed but a few that the end state caught by luck.

The big book (`Scenario.from_seed(seed, book=80)`): 80 synthetic tickers, each with its own year of daily history
(`world.history_shapes`: most trend up at their own rate, some down, some flat, one in ten with a day of 16-25%), and
trend_momentum itself deciding (`world.Real`): its regression ranking, the universe, trend, gap and market filters,
its weekly decision day (the first session of a week that is a Wednesday or later) and its resize weeks (the even
ones). The world adds one decision day: the run's first session, so that the week's own decision day finds a book
the rule bought. The plan the oracle reads is what the rule decides (`world.real_plan`). The run's $50,000 binds:
the ranked fill buys the best-ranked names until the room runs out.

Invariant 15 recomputes from the evening's bars and the pre-registered parameters, never from the engine's numbers:

    ideal = min(equity x k / ATR(20), equity x per-name cap / close)
    15a no buy above it, 15b no buy but the last below it (a tolerance of 20% for the check's own ATR and equity,
    and one share), 15c the buys within the cash, the plan's sales and the 3% reserve;
    15d a target list only on the rule's decision days, and one on each;
    15e every wanted name passes the filters and ranks in the top 20% (the check's own regression), nothing new while
    SPY is not above its 200-day average, and every buyable top-20% name is wanted;
    15f a resize only in a resize week; there, a held name outside the 10% buffer is resized to its size, and a
    resize lands on it (5% for the check's own arithmetic, and one share).

The scripted plan (`world.big_plan`, `Scenario.rule == "scripted"`) stays for the full-index book (#849,
test_dst_wide_universe.py) and for the regression line found under it (`scripted_book`). A view keyed by dated store
keys is that book's (#849).
"""

from __future__ import annotations

import os

import pytest
import reach
from scenarios import (
    buys_halved,
    buys_tripled,
    decides_every_day,
    market_filter_ignored,
    never_resizes,
    one_share_buys,
    quiet,
    quiet_in,
    resizes_every_week,
    stock_filters_ignored,
)
from world import (
    BOOK_NAMES,
    MARCH_GAP,
    SUMMER,
    Real,
    World,
    book_names,
    daily_from,
    history_shapes,
    minute_frames,
    real_plan,
    run_scenario,
    run_seed,
)

BOOK_SEEDS = int(os.environ.get("KAIBOT_DST_BOOK_SEEDS", "1"))
FIRST = int(os.environ.get("KAIBOT_DST_FIRST", "1"))


def real_book(week=SUMMER, moves=()):
    return quiet_in(week, {}, book=BOOK_NAMES, rule="real", moves=moves)


def best(week) -> list[str]:
    """The opening decision's names, best first, as the world works them out from its bars (nothing is run)."""
    stocks = book_names(BOOK_NAMES)
    daily = daily_from(minute_frames(0, week, stocks), week, stocks, history_shapes(0, stocks))
    return list(real_plan(Real(opening=week.sessions[0]), daily, week)[week.sessions[0]])


TOP = best(SUMMER)  # the summer book's opening decision: 12 names, best first; the cash buys the first 7
D1, D2, D3 = SUMMER.sessions


def eventful():
    """The summer book (Mon 3 Aug the opening decision, Wed 5 Aug the rule's weekly one, an odd week: no resize):
    on Tue 4 Aug the best-ranked holding opens 20% up (a gap day: the next decision sells it), the second 12% up
    (its size falls by more than the 10% buffer, but this week does not resize), and SPY 30% down (below its 200-day
    average: the next decision buys nothing new)."""
    return real_book(SUMMER, moves=((TOP[0], D2, 1.2), (TOP[1], D2, 1.12), ("SPY", D2, 0.7)))


def test_the_real_rule_decides_the_big_book():
    w = World(eventful())
    res = w.run()
    assert res.ok, res.report()
    bought = [o["symbol"] for o in sorted(w.sim.orders.values(), key=lambda o: int(str(o["id"])[1:]))
              if o["side"] == "buy" and str(o["created_at"]).startswith(D1)]
    assert len(TOP) >= 10 and 5 <= len(bought) < len(TOP), (bought, TOP)  # the cash binds
    assert bought == TOP[:len(bought)], (bought, TOP)  # best first, in rank order
    assert w.check.sized and w.check.sized[0] == (D1, len(bought))  # invariant 15 judged the send
    assert w.s.plan[D2] is None  # Tuesday: not a decision day
    # Wednesday: the gap holding sold, nothing new with SPY down, and no resize in an odd week; 15e judged both
    sold = {o["symbol"] for o in w.sim.orders.values() if o["side"] == "sell" and str(o["created_at"]).startswith(D3)}
    assert sold == {TOP[0]}, sold
    assert [(d, m) for d, _, m in w.check.ruled] == [(D1, True), (D3, False)]
    assert set(w.check.ruled[1][1]) == set(bought) - {TOP[0]}, (w.check.ruled, bought)  # what it holds, less the gap
    assert not w.check.resized


def test_a_resize_week_resizes_a_holding_outside_its_buffer():
    """The March week (Mon 9 Mar the opening decision, Wed 11 Mar the weekly one, an even week): the best-ranked
    holding opens 12% up on Tue 10 Mar, so its size falls by more than the 10% buffer, and it is resized down."""
    top = best(MARCH_GAP)
    w = World(real_book(MARCH_GAP, moves=((top[0], MARCH_GAP.sessions[1], 1.12),)))
    res = w.run()
    assert res.ok, res.report()
    down = [(s, h, q) for d, s, h, q in w.check.resized if d == MARCH_GAP.sessions[2] and s == top[0]]
    assert down and down[0][2] < down[0][1], w.check.resized


@pytest.mark.parametrize(("plant", "word"), [(buys_halved, "invariant 15b"), (buys_tripled, "invariant 15a"),
                                              (one_share_buys, "invariant 15b")],
                         ids=["half", "triple", "one_share"])
def test_a_planted_sizing_bug_breaks_invariant_15(plant, word, monkeypatch):
    """The ticket's done-when: the three planted sizing bugs of the audit fail."""
    plant(monkeypatch)
    res = run_scenario(eventful())
    assert any(v.startswith(word) for v in res.violations), res.report()


@pytest.mark.parametrize(("plant", "word"), [(decides_every_day, "invariant 15d"),
                                              (stock_filters_ignored, "invariant 15e"),
                                              (market_filter_ignored, "invariant 15e"),
                                              (resizes_every_week, "invariant 15f")],
                         ids=["rhythm", "stock_filters", "market_filter", "resize_rhythm"])
def test_a_bug_planted_in_the_rule_breaks_invariant_15(plant, word, monkeypatch):
    """#862: the decision path is the real rule's, so a bug in trend_momentum itself is seen."""
    plant(monkeypatch)
    res = run_scenario(eventful())
    assert any(v.startswith(word) for v in res.violations), res.report()


def test_a_rule_that_never_resizes_breaks_15f(monkeypatch):
    never_resizes(monkeypatch)
    top = best(MARCH_GAP)
    res = run_scenario(real_book(MARCH_GAP, moves=((top[0], MARCH_GAP.sessions[1], 1.12),)))
    assert any(v.startswith("invariant 15f") for v in res.violations), res.report()


def test_on_the_three_stocks_the_sizing_bugs_go_unseen(monkeypatch):
    """Why the big book: the same plant on the three-stock world's quiet buy passes every other invariant."""
    one_share_buys(monkeypatch)
    assert run_scenario(quiet({D1: ("B",)})).ok


@pytest.mark.parametrize("seed", range(FIRST, FIRST + BOOK_SEEDS))
def test_the_invariants_hold_on_the_big_book(seed):
    res = run_seed(seed, book=BOOK_NAMES)
    reach.note(f"book-{seed}", res)  # audit 3 T-9 (#865): what the seed reached
    assert res.ok, res.report()
