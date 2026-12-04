"""Audit 3, T-7 (M25 11.5, #862): a realistic simulated book with an independent size check.

Before this, the simulated book was one to three names of three, at under 10% of equity each, so cash never bound,
and invariant 5 compared the venue with the largest journalled target: the engine's own number. Planted sizing bugs
(every buy at half, at three times, at one share) passed every seed but a few that the end state caught by luck.

The big book (`Scenario.from_seed(seed, book=80)`, `world.big_plan`): 80 synthetic tickers; a decision wants 20-30 of
them in rank order (and later decisions keep most, drop some and add new ones); the run's $50,000 binds, so the
ranked fill buys the best-ranked names until the room runs out. Invariant 15 (`Checker.size_side`) recomputes every
new name's size from the evening's view and the pre-registered sizing's parameters, never from the plan:

    ideal = min(equity x k / ATR(20), equity x per-name cap / close)
    15a no buy above it, 15b no buy but the last below it (a tolerance of 20% for the check's own ATR and equity,
    and one share), 15c the buys within the cash, the plan's sales and the 3% reserve.

Not here yet: the real rule's filters and resize weeks (the scripted rule decides), and a view keyed by dated store
keys (the world gives the engine a view by ticker; the live path's key mapping is the data layer's, T-1).
"""

from __future__ import annotations

import os

import pytest
import reach
from scenarios import buys_halved, buys_tripled, one_share_buys, quiet
from world import BOOK_NAMES, SUMMER, World, big_plan, run_scenario, run_seed

BOOK_SEEDS = int(os.environ.get("KAIBOT_DST_BOOK_SEEDS", "1"))
FIRST = int(os.environ.get("KAIBOT_DST_FIRST", "1"))
QUIET_PLAN = big_plan(1, SUMMER, BOOK_NAMES)  # D1: 29 names in rank order; D2, D3 drawn


def quiet_book():
    return quiet(QUIET_PLAN, book=BOOK_NAMES, book_loop=True)


def test_a_quiet_big_book_buys_the_best_ranked_names_until_the_cash_runs_out():
    w = World(quiet_book())
    res = w.run()
    assert res.ok, res.report()
    d1 = w.week.sessions[0]
    bought = [o["symbol"] for o in sorted(w.sim.orders.values(), key=lambda o: int(str(o["id"])[1:]))
              if o["side"] == "buy" and str(o["created_at"]).startswith(d1)]
    wanted = list(QUIET_PLAN[d1])
    assert len(wanted) >= 20 and 10 <= len(bought) < len(wanted), (bought, wanted)  # the cash binds
    assert bought == wanted[:len(bought)], (bought, wanted)  # best first, in rank order
    assert w.check.sized and w.check.sized[0] == (d1, len(bought))  # invariant 15 judged the send


@pytest.mark.parametrize(("plant", "word"), [(buys_halved, "invariant 15b"), (buys_tripled, "invariant 15a"),
                                              (one_share_buys, "invariant 15b")],
                         ids=["half", "triple", "one_share"])
def test_a_planted_sizing_bug_breaks_invariant_15(plant, word, monkeypatch):
    """The ticket's done-when: the three planted sizing bugs of the audit fail."""
    plant(monkeypatch)
    res = run_scenario(quiet_book())
    assert any(v.startswith(word) for v in res.violations), res.report()


def test_on_the_three_stocks_the_sizing_bugs_go_unseen(monkeypatch):
    """Why the big book: the same plant on the three-stock world's quiet buy passes every other invariant."""
    from world import D1

    one_share_buys(monkeypatch)
    assert run_scenario(quiet({D1: ("B",)})).ok


@pytest.mark.parametrize("seed", range(FIRST, FIRST + BOOK_SEEDS))
def test_the_invariants_hold_on_the_big_book(seed):
    res = run_seed(seed, book=BOOK_NAMES)
    reach.note(f"book-{seed}", res)  # audit 3 T-9 (#865): what the seed reached
    assert res.ok, res.report()
