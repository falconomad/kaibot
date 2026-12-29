"""Engine audit A3, D6: the gate's flags are type-checked, an absurd ATR drops that one name instead of the whole build,
and a room that is no number is no room."""

from __future__ import annotations

import math
from dataclasses import fields

import pytest
from test_a6_t6_9_gate_finite import POL, _refused, snap
from test_portfolio import mk, tl

from kaibot.engine.execution import WITHHELD, name_ceiling_cut
from kaibot.risk import gate
from kaibot.risk.gate import BOOK_HARD_CEILINGS, Proposal, Side, Snapshot, evaluate
from kaibot.risk.portfolio import MIN_ATR_PCT, PortfolioBuilder

BUY = Proposal("X", Side.BUY, 100.0, 95.0)


def test_every_flag_of_the_snapshot_is_checked():
    assert set(gate.SNAPSHOT_FLAGS) == {f.name for f in fields(Snapshot) if f.type in ("bool", bool)}


@pytest.mark.parametrize("flag", gate.SNAPSHOT_FLAGS)
@pytest.mark.parametrize("bad", [math.nan, None, "5", 1, 0, "", []])
def test_a_flag_that_is_not_true_or_false_is_refused(flag, bad):
    """Before: `reconciled=nan`, `market_open="5"`, `data_ok=nan` read as true and `kill_switch=None` as off."""
    v = evaluate(BUY, snap(**{flag: bad}), POL)
    assert _refused(v) and flag in v.checks[0].actual


@pytest.mark.parametrize(("p", "kw"), [(Proposal("X", Side.BUY, 1e-323, 5e-324), {}),
                                       (Proposal("X", Side.BUY, 1e-300, 5e-301), dict(equity=1e300)),
                                       (Proposal("X", Side.BUY, 1e-300, 5e-301), {}),
                                       (BUY, dict(equity=1e308, day_start_equity=1e308))])
def test_an_extreme_number_never_raises(p, kw):
    v = evaluate(p, snap(**kw), POL)
    assert v.approved in (True, False) and v.qty >= 0


@pytest.mark.parametrize("room", [math.nan, math.inf, -math.inf])
def test_a_room_that_is_not_a_number_is_no_room(room):
    why = name_ceiling_cut(10, 100.0, room)
    assert isinstance(why, str) and why.startswith(WITHHELD)


BUILDERS = {"ranked": dict(fill="ranked", cash_reserve=0.03, band=0.1), "pro_rata": {}}


@pytest.mark.parametrize("kind", BUILDERS)
@pytest.mark.parametrize("atr", [5e-324, 1e-300, 1e-9, 100.0 * MIN_ATR_PCT / 100 * 0.99])
def test_an_absurd_atr_drops_that_name_and_builds_the_rest(kind, atr):
    """Before: 5e-324 raised OverflowError out of the build, so the plan's sales did not go out either; 1e-9 bought the
    name at its full cap."""
    b = PortfolioBuilder(BOOK_HARD_CEILINGS, k=0.001, **BUILDERS[kind])
    market = {"OLD": mk(), "BAD": mk(atr=atr), "GOOD": mk(), "HELD": mk(atr=atr)}
    plan = b.build([tl("m", {"BAD": 1.0, "GOOD": 1.0, "HELD": 1.0}, resize=True)],
                   {("m", "OLD"): 10, ("m", "HELD"): 7}, market, equity=100_000.0, cash=90_000.0)
    assert plan.targets[("m", "OLD")] == 0 and plan.targets[("m", "GOOD")] == 50
    assert ("m", "BAD") not in plan.orders and plan.targets[("m", "HELD")] == 7  # a held one stays as it is
    assert {s.symbol for s in plan.skipped if s.reason == "no_data"} == {"BAD", "HELD"}


def test_a_quiet_stock_is_still_sized():
    b = PortfolioBuilder(BOOK_HARD_CEILINGS, k=0.001, **BUILDERS["ranked"])
    plan = b.build([tl("m", {"Q": 1.0})], {}, {"Q": mk(atr=0.05)}, equity=100_000.0, cash=100_000.0)  # 0.05% of 100
    assert plan.targets[("m", "Q")] == 200  # the per-name cap, 20%
