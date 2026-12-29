"""Engine audit A1-D1 (24 Dec 2026): the engine's momentum report logged only the absolute Sharpe of each run, so S4
found no spread of the family's active Sharpes and judged against its floor, 1/(T-1). Every row now carries
`daily_active_sharpe_ann`, from `gate_v3.active_sharpe_ann`. It can only raise S4's hurdle."""

from __future__ import annotations

import json
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from kaibot.engine import daily_report as dr
from kaibot.evaluation import gate_v3 as g3
from kaibot.evaluation import trials as trials_mod

GATE = g3.GateV3.load()


def book(rets, dates, exposure=0.5):
    eq, rows = 100_000.0, []
    for d, r in zip(dates, rets, strict=True):
        rows.append({"date": d.date(), "start": eq, "pnl": eq * r, "exposure": exposure})
        eq *= 1 + r
    return SimpleNamespace(daily=rows)


def test_the_engine_report_logs_each_runs_active_sharpe(tmp_path):
    market, info = dr.load_fixture()
    path = tmp_path / "trials.jsonl"
    dr.report("trend_momentum", market, info, universe="fixture", control_runs=0, trials=path,
              prereg={"sha256": "ab" * 32}, log=lambda *_: None)
    rows = [json.loads(x) for x in path.read_text().splitlines()]
    assert len(rows) == 9
    got = [r["metrics"][trials_mod.ACTIVE_SHARPE] for r in rows]
    assert all(np.isfinite(x) for x in got) and len(set(got)) > 1
    assert got != [r["metrics"]["daily_sharpe_ann"] for r in rows]


def test_the_number_is_the_sharpe_above_spy_at_the_runs_own_exposure():
    rng = np.random.default_rng(1)
    days = pd.bdate_range("2020-01-02", periods=400)
    r, spy = rng.normal(0.0005, 0.01, 400), rng.normal(0.0004, 0.011, 400)
    want = r - np.r_[0.0, np.full(399, 0.5)] * spy
    assert dr.active_sharpe_of(book(r, days), "trend_momentum", spy) == pytest.approx(
        want.mean() / want.std(ddof=1) * np.sqrt(252))


def test_hold_out_sessions_never_enter_the_number():
    rng = np.random.default_rng(2)
    days = pd.bdate_range("2024-06-03", periods=300)
    r, spy = rng.normal(0, 0.01, 300), rng.normal(0, 0.01, 300)
    a = dr.active_sharpe_of(book(r, days), "trend_momentum", spy)
    r2 = np.where(days >= "2025-01-01", 0.05, r)
    assert dr.active_sharpe_of(book(r2, days), "trend_momentum", spy) == a
    late = pd.bdate_range("2025-01-02", periods=60)
    assert dr.active_sharpe_of(book(r[:60], late), "trend_momentum", spy[:60]) is None


def test_s4_uses_the_measured_spread_and_its_hurdle_only_rises():
    rng = np.random.default_rng(3)
    active = pd.Series(rng.normal(0.0009, 0.01, 1900), index=pd.bdate_range("2017-05-01", periods=1900))

    def rows(key: bool):
        return [{"strategy": "trend_momentum", "trial_id": f"t{i}", "n_trials": 1, "params": {"i": i},
                 "metrics": {"daily_sharpe_ann": 0.5 + s, **({trials_mod.ACTIVE_SHARPE: s} if key else {})}}
                for i, s in enumerate(np.random.default_rng(4).normal(0, 0.7, 40))]

    without = g3.s4(GATE, "trend_momentum", active, trials_mod.Registry(rows(False)))["numbers"]
    with_ = g3.s4(GATE, "trend_momentum", active, trials_mod.Registry(rows(True)))["numbers"]
    assert without["variance_floor_binds"] and not with_["variance_floor_binds"]
    assert with_["hurdle"] > without["hurdle"] and with_["dsr"] < without["dsr"]
    assert without["trial_sharpes_absolute_only_flagged"] == 40 and with_["trial_sharpes_absolute_only_flagged"] == 0
