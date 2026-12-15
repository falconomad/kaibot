"""#731 A1 (decision 24, the owner on 8 Dec 2026): B2, the book test's goal metric, is "the book beats SPY outright":
its total return over the judged sessions above SPY's over the same sessions. Gate v2 mark 2's two branches (SPY - 2
points at <= 0.75x drawdown; SPY + 1 point at <= 1.1x) are replaced. The chance test of gate v3.1 still applies."""

from __future__ import annotations

import re

import numpy as np
import pandas as pd
import pytest
import yaml

from kaibot.engine.config import ROOT
from kaibot.evaluation import gate_v3 as g3
from kaibot.evaluation import prereg as pr

GATE = g3.GateV3.load(ROOT)
IDX = pd.bdate_range("2017-05-01", "2024-12-31")
DECISION = ROOT / "docs" / "decisions" / "24_b2_beat_spy.md"
OWNER = ("Stricter: the book must beat the S&P 500 outright** — pass only if the book's total\nreturn over the "
         "judged period exceeds SPY's total return over the same period")


def spy() -> pd.Series:
    return pd.Series(np.random.default_rng(16).normal(0.0005, 0.011, len(IDX)), index=IDX)


def b2(net: pd.Series, s: pd.Series, n: int | None = 1, intervals: bool = False) -> dict:
    return g3.b2(GATE, net, s, intervals=intervals, configurations=n)


def gate_with_b2(value) -> g3.GateV3:
    cfg = yaml.safe_load((ROOT / "config" / "gate_v3.yaml").read_text())
    cfg["book"]["b2_spy"] = value
    return g3.GateV3.from_bytes(yaml.safe_dump(cfg).encode())


# ---------------------------------------------------------------- the configuration


def test_the_config_holds_the_owners_mark_and_names_the_decision():
    assert GATE.cfg["book"]["b2_spy"] == {"statistic": "total_return_over_spy", "above_points": 0.0,
                                          "max_drawdown_vs_spy_max": 1.1}  # #1247: decision 24 s.8.3
    assert "docs/decisions/24_b2_beat_spy.md" in GATE.cfg["amended_by"]
    assert GATE.cfg["book"]["b2_chance"]["dsr_min"] == 0.90  # the chance test is unchanged


@pytest.mark.parametrize("bad", [
    {"defensive": {"cagr_vs_spy_points_min": -2.0, "max_drawdown_vs_spy_max": 0.75},
     "growth": {"cagr_vs_spy_points_min": 1.0, "max_drawdown_vs_spy_max": 1.1}},  # the old branches
    {"statistic": "total_return_over_spy", "above_points": -1.0},  # a loosening
    {"statistic": "cagr_over_spy", "above_points": 0.0},
    {"statistic": "total_return_over_spy"},
    {"statistic": "total_return_over_spy", "above_points": True},
])
def test_the_loader_refuses_any_other_or_a_looser_b2(bad):
    with pytest.raises(ValueError, match="b2_spy"):
        gate_with_b2(bad)


def test_a_stricter_b2_loads():
    assert gate_with_b2({"statistic": "total_return_over_spy", "above_points": 1.0,
                         "max_drawdown_vs_spy_max": 1.1}).cfg["book"]["b2_spy"]["above_points"] == 1.0


# ---------------------------------------------------------------- the mark


def test_a_book_behind_spy_with_a_shallow_drawdown_now_fails():
    """CAGR about 0.8 points behind SPY at 0.59x its drawdown, with a clear Sharpe gain: the old defensive branch
    and the chance test both held, so B2 passed. Behind SPY, it fails now."""
    s = spy()
    m = b2(0.6 * s + 0.00008, s)
    n = m["numbers"]
    assert -2.0 < n["cagr_vs_spy_points"] < 0.0 and n["max_drawdown_vs_spy"] <= 0.75  # the old defensive branch
    assert n["chance"]["met"] is True
    assert n["beats_spy"] is False and m["met"] is False
    assert "total return" in m["why"] and "is not above SPY's" in m["why"]


def test_a_book_ahead_of_spy_passes_only_inside_the_drawdown_ceiling():
    """#1247 (owner decision #1273 option D, decision 24 s.8.3): ahead of SPY at 1.39x its drawdown held under
    decision 24 alone; with the 1.1x ceiling it fails. Ahead of SPY inside the ceiling, it holds."""
    s = spy()
    m = b2(1.6 * s + 0.0002, s)
    n = m["numbers"]
    assert n["max_drawdown_vs_spy"] > 1.1 and n["beats_spy"] is True and m["met"] is False and "drawdown" in m["why"]
    m = b2(1.03 * s + 0.0001, s)
    n = m["numbers"]
    assert n["max_drawdown_vs_spy"] <= 1.1 and n["beats_spy"] is True and m["met"] is True and m["why"] == ""
    assert m["limit"]["statistic"] == "total_return_over_spy" and m["limit"]["above_points"] == 0.0
    assert m["limit"]["max_drawdown_vs_spy_max"] == 1.1


def test_a_tie_with_spy_is_not_a_win():
    s = spy()
    m = b2(s.copy(), s)
    assert m["numbers"]["total_return_vs_spy_points"] == pytest.approx(0.0)
    assert m["numbers"]["beats_spy"] is False and m["met"] is False


@pytest.mark.parametrize("c", [0.00008, 0.0001, 0.00012, 0.0003, -0.0001])
def test_total_return_and_cagr_say_the_same_over_the_same_sessions(c):
    s = spy()
    n = b2(0.6 * s + c, s)["numbers"]
    assert n["beats_spy"] == (n["total_return"] > n["spy_total_return"]) == (n["cagr"] > n["spy_cagr"])
    assert n["total_return_vs_spy_points"] == pytest.approx((n["total_return"] - n["spy_total_return"]) * 100)


def test_beating_spy_is_not_enough_without_the_chance_test():
    s = spy()
    m = b2(1.03 * s + 0.0001, s, n=None)  # #1247: a book inside the drawdown ceiling, so only N is missing
    assert m["numbers"]["beats_spy"] is True and m["numbers"]["drawdown_within_ceiling"] is True
    assert m["met"] is None and "cannot count N" in m["why"]


@pytest.mark.parametrize("seed", range(6))
def test_b2_never_holds_unless_the_book_beats_spy(seed):
    rng = np.random.default_rng(seed)
    s = pd.Series(rng.normal(0.0005, 0.011, len(IDX)), index=IDX)
    book = rng.uniform(0.3, 1.5) * s + rng.normal(rng.uniform(-0.0003, 0.0006), 0.002, len(IDX))
    for n in (1, 12):
        m = b2(book, s, n)
        assert m["met"] is not True or m["numbers"]["beats_spy"] is True


def test_the_intervals_print_the_total_return_and_the_share_beating_spy():
    s = spy()
    n = b2(0.6 * s + 0.00012, s, intervals=True)["numbers"]
    lo, hi = n["total_return_vs_spy_points_interval"]
    assert lo < n["total_return_vs_spy_points"] < hi
    assert 0.0 < n["bootstrap_share_beating_spy"] < 1.0
    assert "bootstrap_share_meeting" not in n and "branch" not in n


def test_b3_asks_the_book_to_beat_spy_at_doubled_costs_and_the_report_prints_it():
    s = spy()
    net = 0.6 * s + 0.00012  # ahead of SPY by about 0.3 points a year
    costs = pd.Series(0.00005, index=IDX)  # about 1.3 points a year: at 2x costs it falls behind SPY
    acc = g3.Account(net, s, costs=costs, universe="point_in_time")
    reg = g3.Registry(tuple({"trial_id": f"b{i}", "strategy": "x", "n_trials": 1} for i in range(6)), ("t",), 0)
    rep = g3.evaluate_book(GATE, book="x", account=acc, sleeves={}, registry=reg)
    assert rep["marks"]["b2"]["met"] is True
    assert rep["marks"]["b3"]["met"] is False and "is not above SPY's" in rep["marks"]["b3"]["why"]
    text = g3.render_book(rep)
    assert "B2. Total return above SPY's" in text and "| Total return |" in text
    assert "the book beats SPY" in text


# ---------------------------------------------------------------- the record


def test_decision_24_records_the_owners_words_and_the_hashes():
    text = DECISION.read_text()
    assert "Owner decision, 8 Dec 2026" in text and OWNER in text
    assert 'the "SPY − 2 points at ≤ 0.75×\ndrawdown" and "SPY + 1 point" routes are replaced' in text
    sha = re.findall(r"^config/gate_v3\.yaml sha256: `([0-9a-f]{64})`$", text, re.M)
    assert sha == [GATE.sha]
    assert "previous config/gate_v3.yaml sha256: `9f4d5957" in text  # #1247 changed the gate after #1248
    assert "`7c7ac565dc0e0ee2d064025fcf1a26f586b4490b81d4c817ae70e510169847fe`" in text  # the hash before decision 24
    for phrase in ("#731", "#875", "#710", "#897", "Unaffected", "no trial row", "hindsight"):
        assert phrase in text, phrase


@pytest.mark.parametrize("book", ["index_core", "index_core_trend_momentum"])
def test_each_book_prereg_carries_the_amendment(book):
    p = pr.load(book, ROOT)
    head = next(h for h in p.amendments if h.startswith("## Amendment 7"))
    assert "decision 24" in head and "beat SPY outright" in head
    text = (ROOT / "docs" / "prereg" / f"{book}.md").read_text()
    assert text.index(head) > text.index("## Pass marks")
    assert "Owner decision, 8 Dec 2026" in text and OWNER in text
    assert "**Trials.** None." in text.split(head)[1]


def test_the_sensitivity_addendum_names_the_new_shares():
    text = (ROOT / "docs" / "prereg" / "addenda" / "gate_v3_bootstrap_blocks.md").read_text()
    assert "## Amendment 1 (8 Dec 2026" in text and "the share of resamples in which the book beats SPY" in text
