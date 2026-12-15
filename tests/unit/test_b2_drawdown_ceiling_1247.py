"""#1247 (audit 4 R-8; owner decision #1273 option D, decision 24 section 8.3 and decision 30): B2 also judges the
book's maximum drawdown. B2 holds only when the book's total return is strictly above SPY's over the same sessions
AND its maximum drawdown is no deeper than 1.1 x SPY's over the same sessions. The ceiling may only be tightened."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
import yaml

from kaibot.engine.config import ROOT
from kaibot.evaluation import gate_v3 as g3
from kaibot.evaluation import mtm

GATE = g3.GateV3.load(ROOT)
IDX = pd.bdate_range("2017-05-01", "2024-12-31")


def spy() -> pd.Series:
    return pd.Series(np.random.default_rng(16).normal(0.0005, 0.011, len(IDX)), index=IDX)


def b2(net: pd.Series, s: pd.Series, gate: g3.GateV3 = GATE, n: int | None = 1) -> dict:
    return g3.b2(gate, net, s, intervals=False, configurations=n)


def gate_with_b2(value) -> g3.GateV3:
    cfg = yaml.safe_load((ROOT / "config" / "gate_v3.yaml").read_text())
    cfg["book"]["b2_spy"] = value
    return g3.GateV3.from_bytes(yaml.safe_dump(cfg).encode())


# ---------------------------------------------------------------- the configuration


def test_the_config_carries_the_owners_ceiling():
    assert GATE.cfg["book"]["b2_spy"] == {"statistic": "total_return_over_spy", "above_points": 0.0,
                                          "max_drawdown_vs_spy_max": 1.1}
    assert g3.B2_DRAWDOWN_CEILING_MAX == 1.1


@pytest.mark.parametrize("bad", [
    {"statistic": "total_return_over_spy", "above_points": 0.0},  # the ceiling is missing
    {"statistic": "total_return_over_spy", "above_points": 0.0, "max_drawdown_vs_spy_max": None},
    {"statistic": "total_return_over_spy", "above_points": 0.0, "max_drawdown_vs_spy_max": 1.2},  # looser
    {"statistic": "total_return_over_spy", "above_points": 0.0, "max_drawdown_vs_spy_max": 1.1000001},
    {"statistic": "total_return_over_spy", "above_points": 0.0, "max_drawdown_vs_spy_max": 0.0},
    {"statistic": "total_return_over_spy", "above_points": 0.0, "max_drawdown_vs_spy_max": -1.0},
    {"statistic": "total_return_over_spy", "above_points": 0.0, "max_drawdown_vs_spy_max": True},
    {"statistic": "total_return_over_spy", "above_points": 0.0, "max_drawdown_vs_spy_max": "1.1"},
    {"statistic": "total_return_over_spy", "above_points": 0.0, "max_drawdown_vs_spy_max": float("nan")},
])
def test_the_loader_refuses_a_missing_or_looser_ceiling(bad):
    with pytest.raises(ValueError, match="b2_spy"):
        gate_with_b2(bad)


@pytest.mark.parametrize("tighter", [1.0, 0.75, 1.1])
def test_a_tighter_or_equal_ceiling_loads(tighter):
    g = gate_with_b2({"statistic": "total_return_over_spy", "above_points": 0.0, "max_drawdown_vs_spy_max": tighter})
    assert g.cfg["book"]["b2_spy"]["max_drawdown_vs_spy_max"] == tighter


# ---------------------------------------------------------------- the mark


def test_a_book_ahead_of_spy_with_a_deeper_drawdown_than_the_ceiling_fails():
    """The book of #731's test: ahead of SPY at 1.39x its drawdown. It held under decision 24 alone; it fails now."""
    s = spy()
    m = b2(1.6 * s + 0.0002, s)
    n = m["numbers"]
    assert n["beats_spy"] is True and n["chance"]["met"] is True
    assert n["max_drawdown_vs_spy"] > 1.1
    assert n["drawdown_within_ceiling"] is False and m["met"] is False
    assert "drawdown" in m["why"] and "1.1" in m["why"]
    assert m["limit"]["max_drawdown_vs_spy_max"] == 1.1


def test_a_book_ahead_of_spy_inside_the_ceiling_holds():
    s = spy()
    m = b2(1.03 * s + 0.0001, s)
    n = m["numbers"]
    assert n["beats_spy"] is True and n["max_drawdown_vs_spy"] <= 1.1
    assert n["drawdown_within_ceiling"] is True and m["met"] is True and m["why"] == ""


def test_a_shallow_drawdown_does_not_rescue_a_book_behind_spy():
    s = spy()
    m = b2(0.6 * s + 0.00008, s)
    assert m["numbers"]["drawdown_within_ceiling"] is True and m["numbers"]["beats_spy"] is False
    assert m["met"] is False


def test_the_ceiling_is_inclusive_and_judged_on_the_same_sessions():
    """'No deeper than 1.1 x SPY's': exactly at the ceiling holds; one hair deeper fails."""
    s = spy()
    dds = mtm.max_drawdown(s)
    gate_at = gate_with_b2({"statistic": "total_return_over_spy", "above_points": 0.0,
                            "max_drawdown_vs_spy_max": 1.1})
    net = 1.03 * s + 0.0001
    dd = mtm.max_drawdown(net)
    exact = dd / dds  # a ceiling set exactly at this book's ratio holds it ...
    if exact <= 1.1:
        at = gate_with_b2({"statistic": "total_return_over_spy", "above_points": 0.0,
                           "max_drawdown_vs_spy_max": exact})
        assert b2(net, s, at)["numbers"]["drawdown_within_ceiling"] is True
        below = gate_with_b2({"statistic": "total_return_over_spy", "above_points": 0.0,
                              "max_drawdown_vs_spy_max": exact * 0.999})
        assert b2(net, s, below)["numbers"]["drawdown_within_ceiling"] is False
        assert b2(net, s, below)["met"] is False
    assert b2(net, s, gate_at)["numbers"]["spy_max_drawdown"] == pytest.approx(dds)


def test_spy_without_a_drawdown_leaves_room_only_for_a_book_without_one():
    s = pd.Series(0.0004, index=IDX)  # SPY only rises: no drawdown
    flat_up = pd.Series(0.0005, index=IDX)
    assert b2(flat_up, s)["numbers"]["drawdown_within_ceiling"] is True
    dipping = flat_up.copy()
    dipping.iloc[100] = -0.01
    m = b2(dipping, s)
    assert m["numbers"]["drawdown_within_ceiling"] is False and m["met"] is False


@pytest.mark.parametrize("seed", range(8))
def test_b2_never_holds_with_a_drawdown_deeper_than_the_ceiling(seed):
    rng = np.random.default_rng(100 + seed)
    s = pd.Series(rng.normal(0.0005, 0.011, len(IDX)), index=IDX)
    book = rng.uniform(0.5, 1.8) * s + rng.normal(rng.uniform(-0.0002, 0.0008), 0.002, len(IDX))
    for n in (1, 12):
        m = b2(book, s, n=n)
        if m["met"] is True:
            assert m["numbers"]["beats_spy"] is True
            assert mtm.max_drawdown(book) <= 1.1 * mtm.max_drawdown(s)


def test_b3_applies_the_whole_new_b2_at_doubled_costs():
    s = spy()
    net = 1.6 * s + 0.0002  # ahead of SPY at a drawdown deeper than 1.1x
    costs = pd.Series(0.000001, index=IDX)
    acc = g3.Account(net, s, costs=costs, universe="point_in_time")
    reg = g3.Registry(tuple({"trial_id": f"b{i}", "strategy": "x", "n_trials": 1} for i in range(6)), ("t",), 0)
    rep = g3.evaluate_book(GATE, book="x", account=acc, sleeves={}, registry=reg)
    assert rep["marks"]["b2"]["met"] is False and rep["marks"]["b3"]["met"] is False
    assert "drawdown" in rep["marks"]["b3"]["why"]
    text = g3.render_book(rep)
    assert "1.1" in text and "drawdown" in text.lower()
    assert "B2. Total return above SPY's and drawdown no deeper than 1.1x SPY's" in text
