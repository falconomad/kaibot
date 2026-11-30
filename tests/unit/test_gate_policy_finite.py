"""Audit 3 E-11 (#857, M24 10D.6): `validate_policy` refuses "not a number", infinity and negative limits.

Before: it compared each limit with its ceiling by `>` only, so `nan > c` (False) let a NaN through, as it did a
negative `risk_per_trade_pct` or `max_positions` (audit run at b580907). Now every numeric field of `RiskPolicy` must
be a finite number >= 0, as `validate_book` already requires of `BookLimits`; `warn_fraction` must also be at most 1
and `allow_short` a bool. A ceiling that is not a usable number refuses the policy (fail closed). Written before the
code (CLAUDE.md: tests first for risk/gate.py)."""

import math
from dataclasses import fields, replace

import pytest

from kaibot.risk.gate import HARD_CEILINGS, RiskPolicy, validate_policy
from kaibot.risk.profiles import load_profiles

hyp = pytest.importorskip("hypothesis")
st = hyp.strategies

NUMERIC = [f.name for f in fields(RiskPolicy) if f.name != "allow_short"]
BAD_FIXED = [math.nan, math.inf, -math.inf, -1, -0.5, -1e-9]


def test_every_numeric_field_of_the_policy_is_covered():
    """The test below goes over every field; a new field of RiskPolicy must join it (or be named here)."""
    assert NUMERIC == ["risk_per_trade_pct", "max_position_pct", "max_open_risk_pct", "max_daily_loss_pct",
                       "max_positions", "max_entries_per_day", "run_drawdown_end_pct", "max_quote_age_s",
                       "warn_fraction"]


@pytest.mark.parametrize("name", NUMERIC)
@pytest.mark.parametrize("bad", BAD_FIXED, ids=repr)
def test_nan_infinity_and_negatives_are_refused_in_every_field(name, bad):
    with pytest.raises(ValueError, match=name):
        validate_policy(replace(HARD_CEILINGS, **{name: bad}))


@hyp.settings(max_examples=400, deadline=None)
@hyp.given(name=st.sampled_from(NUMERIC),
           bad=st.one_of(st.floats(max_value=-1e-12, allow_nan=False), st.integers(max_value=-1),
                         st.sampled_from([math.nan, math.inf, -math.inf])))
def test_property_a_limit_that_is_not_finite_or_is_negative_is_refused(name, bad):
    with pytest.raises(ValueError, match=name):
        validate_policy(replace(HARD_CEILINGS, **{name: bad}))


@hyp.settings(max_examples=400, deadline=None)
@hyp.given(name=st.sampled_from(NUMERIC), frac=st.floats(0, 1))
def test_property_a_finite_limit_between_zero_and_its_ceiling_passes(name, frac):
    v = getattr(HARD_CEILINGS, name) * frac
    if name in ("max_positions", "max_entries_per_day"):
        v = int(v)
    validate_policy(replace(HARD_CEILINGS, **{name: v}))


@pytest.mark.parametrize("name", NUMERIC)
@pytest.mark.parametrize("bad", [True, None, "3", [1]], ids=repr)
def test_a_limit_that_is_not_a_number_is_refused_with_a_value_error(name, bad):
    with pytest.raises(ValueError, match=name):
        validate_policy(replace(HARD_CEILINGS, **{name: bad}))


def test_warn_fraction_is_at_most_one():
    validate_policy(replace(HARD_CEILINGS, warn_fraction=1.0))
    with pytest.raises(ValueError, match="warn_fraction"):
        validate_policy(replace(HARD_CEILINGS, warn_fraction=1.01))


@pytest.mark.parametrize("bad", [1, "no", None], ids=repr)
def test_allow_short_must_be_a_bool(bad):
    with pytest.raises(ValueError, match="allow_short"):
        validate_policy(replace(HARD_CEILINGS, allow_short=bad))


@pytest.mark.parametrize("name", [n for n in NUMERIC if n != "warn_fraction"])
@pytest.mark.parametrize("bad", [math.nan, -1.0], ids=repr)
def test_a_ceiling_that_is_not_a_usable_number_refuses_the_policy(name, bad):
    """userconfig measures the owner's policy against the level's (`validate_policy(pol, level_policy)`): a NaN
    there must not open the check."""
    with pytest.raises(ValueError, match=name):
        validate_policy(HARD_CEILINGS, replace(HARD_CEILINGS, **{name: bad}))


def test_the_ceilings_and_every_level_still_pass():
    validate_policy(HARD_CEILINGS)
    for pol in load_profiles().values():
        validate_policy(pol)
