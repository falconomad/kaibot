"""The brief's diagnostics: pure, hand-computed, shown in the engine report and read by no gate."""

from __future__ import annotations

import inspect
import math
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from kaibot.engine import daily_report as dr
from kaibot.engine.config import ROOT
from kaibot.evaluation import diagnostics as dg
from kaibot.evaluation import gate_v2, gate_v3


def series(r, start="2020-01-01"):
    return pd.Series(r, index=pd.bdate_range(start, periods=len(r)), dtype=float)


def test_sortino_by_hand():
    r = [0.02, -0.01, 0.03, -0.02]  # mean 0.005; downside sqrt((0.0001 + 0.0004) / 4)
    assert dg.sortino(r) == pytest.approx(0.005 / math.sqrt(0.0005 / 4) * math.sqrt(252))
    assert dg.sortino(r, target=0.005) == pytest.approx(0.0, abs=1e-12)
    assert dg.sortino([0.01, 0.02]) is None and dg.sortino([]) is None
    with pytest.raises(ValueError):
        dg.sortino([0.01, math.nan])


def test_calmar_by_hand():
    r = [0.10, -0.20, 0.25]  # 1.1, 0.88, 1.1: fall 20%, growth 10% in 3 sessions
    assert dg.calmar(r, periods=3) == pytest.approx(0.10 / 0.20)
    assert dg.calmar([0.01, 0.0]) is None


def test_recovery_by_hand():
    #         1.1   0.88   0.968  1.1      1.045 (open)
    r = [0.10, -0.20, 0.10, 1.1 / 0.968 - 1, -0.05]
    assert dg.recovery(r) == {"deepest_recovery": 2, "longest_under_water": 2, "under_water_now": 1}
    assert dg.recovery([-0.1, 0.05]) == {"deepest_recovery": None, "longest_under_water": 2, "under_water_now": 2}
    assert dg.recovery([0.1, 0.0]) == {"deepest_recovery": None, "longest_under_water": 0, "under_water_now": 0}


def test_expected_shortfall_by_hand():
    r = np.full(200, 0.001)
    r[[3, 50, 90, 120, 199]] = [-0.01, -0.02, -0.03, -0.04, -0.05]
    assert dg.expected_shortfall(r) == pytest.approx(0.03)  # 2.5% of 200 is 5 days
    r = np.r_[r, np.full(20, 0.001)]  # 5.5 days: the sixth counts by half
    assert dg.expected_shortfall(r) == pytest.approx((0.15 - 0.0005) / 5.5)
    assert dg.expected_shortfall(np.full(199, -0.01)) is None  # under 5 days in the tail
    with pytest.raises(ValueError):
        dg.expected_shortfall(r, level=1.0)


def row(s, entry, out, pnl, hold, reason="exit", dividends=0.0):
    return SimpleNamespace(symbol=s, date=np.datetime64(entry), exit_date=np.datetime64(out), hold_days=hold, pnl=pnl,
                           reason=reason, dividends=dividends)


TRADES = [row("A", "2024-01-02", "2024-01-20", -30.0, 12, "resize"), row("A", "2024-01-02", "2024-03-01", 90.0, 40),
          row("B", "2024-02-01", "2024-02-10", -20.0, 6), row("C", "2024-02-01", "2024-02-10", -5.0, 6, dividends=6.0),
          row("D", "2024-05-01", "2024-06-03", 500.0, 22, "resize"),  # still open: not a closed position
          row("E", "2024-12-20", "2025-01-10", 999.0, 14)]


def test_positions_join_partial_sales_count_dividends_and_stop_at_the_research_end():
    got = dg.positions(TRADES, last="2024-12-31")  # A +60, B -20, C +1
    assert got == {"closed": 3, "win_rate": pytest.approx(2 / 3), "profit_factor": pytest.approx(61 / 20),
                   "hold_sessions_mean": pytest.approx(52 / 3), "hold_sessions_median": 6.0}
    assert dg.positions(TRADES)["closed"] == 4
    assert dg.positions([])["win_rate"] is None
    assert dg.positions([row("A", "2024-01-02", "2024-01-03", 1.0, 1)])["profit_factor"] is None  # never infinite


def test_the_hold_out_never_changes_a_diagnostic():
    r = series(np.random.default_rng(1).normal(0.0003, 0.01, 600), "2023-06-01")
    r = r[r.index <= "2025-06-30"]
    assert (r.index > "2024-12-31").any()
    a = dg.diagnostics(r, TRADES, last="2024-12-31")
    other = r.copy()
    other[other.index > "2024-12-31"] = -0.5
    assert a == dg.diagnostics(other, TRADES, last="2024-12-31") and a["last_session"] <= "2024-12-31"
    assert a["judged"] is False


def test_the_engine_report_shows_them_and_no_gate_reads_them():
    rep = dr.report("trend_momentum", *dr.load_fixture(), universe="fixture", control_runs=0, log=lambda *a: None)
    base = next(r for r in rep["rows"] if r["label"] == rep["base_label"])
    d = base["diagnostics"]
    assert d["judged"] is False and d["sessions"] > 0 and d["closed"] > 0
    assert d["last_session"] <= "2024-12-31"
    text = dr.summary(rep)
    assert "information only" in text and "Profit factor" in text and "Expected" not in text.split("Diagnostics")[0]
    for m in (gate_v2, gate_v3):
        assert "diagnostics" not in inspect.getsource(m)
    assert "sortino" not in (ROOT / "config" / "gate_v3.yaml").read_text().lower()
