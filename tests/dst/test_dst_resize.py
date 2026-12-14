"""Audit 4, T-7 (#1215): the scripted rule resizes.

Until now `world.Scripted` always returned `resize=False`, so only the real-rule big-book seeds (8 a pull request, one
soak seed in 20) could resize, and only in an even week. Now a share of the scripted seeds (`RESIZE_SHARE`, their own
stream) mark one later decision that keeps a held name as a resize, and that name opens far up in the session before
it (`Scenario.spikes`: one opening print): its 20-session ATR jumps, its size falls outside the 10% buffer, and the
send trades it down. Invariant 15f (`Checker.resize_side`) judges the resize against a size it computes itself from
the bars and the journalled fills; `end_shares` judges the book's count at the end against the resized target (a
resize down whose sale did not go out is no longer excused as "more shares and no buy since").
"""

from __future__ import annotations

import pytest
import world
from scenarios import quiet
from world import D1, D2, Scenario, World

from kaibot.engine import daily

# B is bought on D1 (23 shares); D2's decision keeps it and resizes; B opens D1 at 1.5 times its price (one print),
# so at D1's close its ATR(20) is well over what it was and its size a fraction of the 23 shares held
RESIZE = quiet({D1: ("B",), D2: ("B",)}, resize=(D2,), spikes=(("B", D1, 1.5),), book_loop=True)


def run(scenario: Scenario):
    w = World(scenario)
    return w, w.run()


def resized(w: World) -> list[tuple]:
    return [x for x in w.check.sleeve_purpose.items() if x[1] == "resize"]


def test_a_scripted_resize_trades_the_held_name_to_its_new_size():
    w, res = run(RESIZE)
    assert res.ok, res.report()
    assert resized(w) == [(("trend_momentum", "B"), "resize")], w.check.sleeve_purpose
    target = w.check.sleeve_targets[("trend_momentum", "B")]
    assert 0 < target < 23 and float(w.sim.pos["B"]["qty"]) == target, (target, w.sim.pos)
    sells = [t for t in res.trace if " om_intent " in t and "side=sell" in t and "-B-" in t]
    assert len(sells) == 1 and f"-{D2.replace('-', '')}-resize-" in sells[0], sells


def test_without_the_resize_flag_the_name_is_kept():
    """The same list with `resize=False`: the held B keeps its 23 shares and no check minds (not a resize session)."""
    w, res = run(quiet({D1: ("B",), D2: ("B",)}, spikes=(("B", D1, 1.5),), book_loop=True))
    assert res.ok, res.report()
    assert not resized(w) and float(w.sim.pos["B"]["qty"]) == 23


def test_a_resize_the_sizing_drops_is_caught(monkeypatch):
    """Plant: the daily path's sizing ignores the list's `resize` (the builder keeps every held name)."""
    from dataclasses import replace

    real = daily.builder_sizing
    monkeypatch.setattr(daily, "builder_sizing", lambda b, tl, *a, **kw: real(b, replace(tl, resize=False), *a, **kw))
    _, res = run(RESIZE)
    assert not res.ok, f"the dropped resize went unnoticed\n{res.report()}"
    assert any("invariant 15f" in v and "kept" in v for v in res.violations), res.report()


def test_a_wrong_size_resize_is_caught(monkeypatch):
    """T-6's plant 8 on the scripted book: the resize target overshoots by the whole difference (a reduction from 23
    to t goes to 2t - 23 shares)."""
    real = daily.builder_sizing

    def overshoot(b, tl, held, *a, **kw):
        plan = real(b, tl, held, *a, **kw)
        plan.resize = [(s, max(1.0, 2 * t - held[s][0])) for s, t in plan.resize]
        return plan

    monkeypatch.setattr(daily, "builder_sizing", overshoot)
    _, res = run(RESIZE)
    assert not res.ok, f"the wrong-size resize went unnoticed\n{res.report()}"
    assert any("invariant 15f" in v and "resized from 23" in v for v in res.violations), res.report()


def test_a_share_of_the_scripted_seeds_resizes_from_its_own_stream(monkeypatch):
    """About RESIZE_SHARE of the seeds whose plan keeps a held name resize one later decision (never on the big book
    or the retired intraday build), with a gap of the kept name before it; nothing else the seed draws moves."""
    drawn = [s for s in range(1, 401) if Scenario.from_seed(s).resize]
    assert 0.07 * 400 < len(drawn) < 0.25 * 400, len(drawn)
    for s in drawn[:15]:
        sc = Scenario.from_seed(s)
        (fill,) = sc.resize
        ((name, before, factor),) = sc.spikes
        assert sc.plan[fill] is not None and name in sc.plan[fill] and before < fill and factor > 1
        assert not Scenario.from_seed(s, book_loop=False).resize
    monkeypatch.setattr(world, "RESIZE_SHARE", 0.0)
    for s in drawn[:15]:
        a, b = Scenario.from_seed(s), world.Scenario.from_seed(s)
        assert not b.resize and not b.spikes
        assert (b.plan, b.ready, b.outages, b.flatten, b.profile, b.watchdog, b.dividend_p) == (
            Scenario.from_seed(s).plan, a.ready, a.outages, a.flatten, a.profile, a.watchdog, a.dividend_p)


@pytest.mark.parametrize("seed", [s for s in range(1, 60) if Scenario.from_seed(s).resize][:4])
def test_a_resize_seed_keeps_every_invariant(seed):
    res = world.run_seed(seed)
    assert res.ok, res.report()
