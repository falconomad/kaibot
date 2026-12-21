"""Audit 6, T6-9 (#1688): the gate's property tests drew only clean numbers, and a NaN peak approved.

`evaluate` took `run_peak_equity=nan` (or inf) as "no run drawdown" (`max(0.0, nan)` is 0.0), approved a buy with
a negative stop, a negative `open_positions` or `entries_today`, and raised `ValueError` out of `math.floor` for a
NaN equity instead of refusing. Now any number of the snapshot or the proposal that is not finite, or is negative
(or zero) where it cannot be, is one FAIL check `inputs_finite`: never approved, never raises."""

from __future__ import annotations

import math

import pytest

from kaibot.risk.gate import Proposal, RiskPolicy, Side, Snapshot, State, evaluate

POL = RiskPolicy(risk_per_trade_pct=0.5, max_position_pct=10, max_open_risk_pct=2, max_daily_loss_pct=1.5,
                 max_positions=8)
BAD = (math.nan, math.inf, -math.inf)


def snap(**kw) -> Snapshot:
    base = dict(equity=100_000.0, day_start_equity=100_000.0, open_positions=0, symbol_exposure=0.0, open_risk=0.0,
                quote_age_s=1.0, kill_switch=False, reconciled=True, market_open=True)
    base.update(kw)
    return Snapshot(**base)


def _refused(v) -> bool:
    return not v.approved and v.qty == 0 and any(c.rule == "inputs_finite" and c.state is State.FAIL
                                                 for c in v.checks)


def test_t6_9_a_clean_buy_still_approves():
    v = evaluate(Proposal("X", Side.BUY, 100.0, 95.0), snap(), POL)
    assert v.approved and v.qty > 0 and all(c.rule != "inputs_finite" or c.state is State.PASS for c in v.checks)


@pytest.mark.parametrize("peak", BAD)
def test_t6_9_a_non_finite_peak_is_refused(peak):
    assert _refused(evaluate(Proposal("X", Side.BUY, 100.0, 95.0), snap(run_peak_equity=peak), POL))


@pytest.mark.parametrize("field", ["equity", "day_start_equity", "symbol_exposure", "open_risk", "quote_age_s",
                                   "buying_power", "gross_exposure", "overnight_exposure", "sector_exposure",
                                   "gap_loss"])
@pytest.mark.parametrize("bad", BAD)
def test_t6_9_a_non_finite_snapshot_number_is_refused_not_raised(field, bad):
    assert _refused(evaluate(Proposal("X", Side.BUY, 100.0, 95.0), snap(**{field: bad}), POL))


@pytest.mark.parametrize("kw", [dict(open_positions=-1), dict(entries_today=-3), dict(equity=0.0),
                                dict(equity=-5.0), dict(day_start_equity=0.0), dict(run_peak_equity=-1.0),
                                dict(symbol_exposure=-1.0), dict(open_risk=-1.0), dict(quote_age_s=-1.0)])
def test_t6_9_impossible_snapshot_numbers_are_refused(kw):
    assert _refused(evaluate(Proposal("X", Side.BUY, 100.0, 95.0), snap(**kw), POL))


@pytest.mark.parametrize("p", [Proposal("X", Side.BUY, 10.0, -5.0), Proposal("X", Side.BUY, 10.0, 0.0),
                               Proposal("X", Side.BUY, math.nan, 9.0), Proposal("X", Side.BUY, 10.0, math.nan),
                               Proposal("X", Side.BUY, math.inf, 9.0), Proposal("X", Side.BUY, -10.0, -11.0),
                               Proposal("X", Side.BUY, 10.0, 9.0, target=math.nan)])
def test_t6_9_impossible_proposal_numbers_are_refused(p):
    assert _refused(evaluate(p, snap(), POL))


def test_t6_9_property_non_finite_numbers_never_approve_and_never_raise():
    hyp = pytest.importorskip("hypothesis")
    st = hyp.strategies
    num = st.floats(allow_nan=True, allow_infinity=True)

    @hyp.settings(max_examples=300, deadline=None)
    @hyp.given(equity=num, peak=st.none() | num, entry=num, stop=num, exposure=num, open_risk=num, age=num,
               positions=st.integers(-5, 20), entries=st.integers(-5, 40))
    def prop(equity, peak, entry, stop, exposure, open_risk, age, positions, entries):
        s = snap(equity=equity, day_start_equity=100_000.0, run_peak_equity=peak, symbol_exposure=exposure,
                 open_risk=open_risk, quote_age_s=age, open_positions=positions, entries_today=entries)
        v = evaluate(Proposal("X", Side.BUY, entry, stop), s, POL)  # never raises
        nums = [equity, entry, stop, exposure, open_risk, age] + ([] if peak is None else [peak])
        if not all(math.isfinite(x) for x in nums) or positions < 0 or entries < 0 or not equity > 0 \
                or not entry > 0 or not stop > 0 or (peak is not None and not peak > 0):
            assert _refused(v)
        if v.approved:
            assert v.qty > 0 and math.isfinite(v.max_loss)

    prop()
