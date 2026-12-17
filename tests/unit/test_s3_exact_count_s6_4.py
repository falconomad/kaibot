"""S6-4 (#1568): S3's p-value was rebuilt from `sharpe_percentile`, a share rounded to 0.1. At 2,000 runs one run is
0.05 points, so the count of random portfolios at or above the rule came out even, up to one too small (3 read as
2, 9 as 8), and a two-rule family's Holm could flip to a pass. The exact count is kept now."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from kaibot.evaluation import gate_v3 as g3
from kaibot.evaluation import random_control as rc

RUNS = 2000


def block(at_or_above: int, *, sim_at_or_above: int | None = None, exact: bool = False, nested: bool = True) -> dict:
    """An engine control block as `multiday_core.exposure_matched_control` writes it."""
    pct = (RUNS - at_or_above) / RUNS * 100.0
    sim = None if sim_at_or_above is None else (RUNS - sim_at_or_above) / RUNS * 100.0
    used = pct if sim is None else min(pct, sim)
    c = {"kind": "exposure_matched", "runs": RUNS, "matched": True, "sharpe_percentile": round(used, 1)}
    if nested:
        c["control_result"] = {"percentile": pct, "percentile_simulated": sim, "runs": RUNS,
                               "p_value": (1 + at_or_above) / (RUNS + 1)}
    if exact:
        c["sharpe_p_value"] = rc.p_from_percentile(used, RUNS)
    return c


@pytest.mark.parametrize("k", [1, 3, 9])
def test_s6_4_the_p_value_keeps_the_exact_count(k):
    want = (1 + k) / (RUNS + 1)
    assert rc.p_from_percentile(round((RUNS - k) / RUNS * 100, 1), RUNS) != pytest.approx(want)  # the old bug
    assert g3.control_numbers(block(k))["p_value"] == pytest.approx(want)  # the nested unrounded share
    assert g3.control_numbers(block(k, exact=True, nested=False))["p_value"] == pytest.approx(want)  # a row copy


def test_s6_4_the_lower_percentile_decides_with_its_exact_count():
    """The replayed names sit lower (more random portfolios at or above): their exact p-value is used."""
    n = g3.control_numbers(block(3, sim_at_or_above=9))
    assert n["p_value"] == pytest.approx(10 / (RUNS + 1))
    assert g3.control_numbers(block(9, sim_at_or_above=3))["p_value"] == pytest.approx(10 / (RUNS + 1))


def test_s6_4_holm_in_a_two_rule_family_no_longer_flips():
    """9 at or above (p 0.0050) fails the limit 0.00455 of a two-rule family with 11 families; read as 8 it passed."""
    limit = 0.05 / 11
    p = g3.control_numbers(block(9))["p_value"]
    assert 2 * p > limit


def test_s6_4_only_a_rounded_share_still_works():
    """A block with nothing but the rounded share (an old row copy) keeps the old reading."""
    c = block(3, nested=False)
    assert g3.control_numbers(c)["p_value"] == pytest.approx(rc.p_from_percentile(c["sharpe_percentile"], RUNS))


def test_s6_4_the_engine_block_stores_the_exact_count():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_core_pit import I0, POL, N, raw_market  # the synthetic market of #127

    from kaibot.replay import multiday_core as mc

    panel, stocks = raw_market()
    m = mc.Market.from_panel(panel, stocks, "SPY")
    spec = mc.VERSIONS["trend_momentum"]
    book, rule = m.run(POL, spec, I0, N - 1)
    c = mc.exposure_matched_control(m, POL, spec, book, rule, I0, N - 1, runs=7, seed=3)
    r = c["control_result"]
    used = min(r["percentile"], r["percentile_simulated"])
    k = round(7 * (1 - used / 100))
    assert c["sharpe_at_or_above"] == k and c["sharpe_p_value"] == pytest.approx((1 + k) / 8)
    assert g3.control_numbers(c)["p_value"] == pytest.approx((1 + k) / 8)
