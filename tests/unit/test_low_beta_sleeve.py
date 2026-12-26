"""`low_beta_sleeve` (docs/prereg/low_beta_sleeve.md): the beta by hand, no look-ahead, the frozen settings, the sector
cap, the primary metric by hand and the script on the committed fixture."""

from __future__ import annotations

import json
import re
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from kaibot.engine import daily_report as dr
from kaibot.engine.config import ROOT
from kaibot.engine.daily import DailyData, momentum_builder, run_daily
from kaibot.evaluation import gate_v3 as g3
from kaibot.evaluation import prereg
from kaibot.risk.profiles import load_profiles
from kaibot.strategies.low_beta import NEIGHBOURS, LowBetaSleeve, beta

sys.path.insert(0, str(ROOT / "scripts"))
import low_beta_sleeve as script  # noqa: E402


@pytest.fixture(scope="module")
def data():
    return DailyData.from_market(dr.load_fixture(dr.FIXTURE)[0])


def test_beta_by_hand():
    """SPY's returns +10%, -10%, +10%, -10% (mean 0, squares 0.04). Column 1 moves twice as much: beta 2. Column 2
    moves +10%, +10%, -10%, -10%: products 0.01 - 0.01 - 0.01 + 0.01 = 0. Column 3 is the opposite of SPY: -1."""
    r = np.array([[.1, .2, .1, -.1], [-.1, -.2, .1, .1], [.1, .2, -.1, -.1], [-.1, -.2, -.1, .1]])
    c = np.vstack([np.full(4, 100.0), 100 * np.cumprod(1 + r, axis=0)])
    np.testing.assert_allclose(beta(c, 0), [1, 2, 0, -1], atol=1e-12)
    # an uneven mean: SPY 0, 0, 3% (deviations -1, -1, 2; squares 6), stock 1%, 0, 2% (deviations 0, -1, 1): 3 / 6
    r = np.array([[0, .01], [0, 0], [.03, .02]])
    c = np.vstack([np.full(2, 50.0), 50 * np.cumprod(1 + r, axis=0)])
    np.testing.assert_allclose(beta(c, 0), [1, 0.5], atol=1e-12)


def test_a_missing_close_gives_no_beta():
    c = 100 * np.cumprod(1 + np.random.default_rng(1).normal(0, .01, (10, 3)), axis=0)
    gap = c.copy()
    gap[4, 2] = np.nan
    b = beta(gap, 0)
    assert np.isnan(b[2]) and b[1] == pytest.approx(beta(c, 0)[1])
    gap[4, 0] = np.nan
    assert np.isnan(beta(gap, 0)).all()  # no SPY close, no beta at all
    flat = c.copy()
    flat[:, 0] = 5.0
    assert np.isnan(beta(flat, 0)).all()


def test_the_score_is_minus_the_beta_of_253_closes_up_to_the_decision(data):
    k = 300
    score, ok, own_exit = LowBetaSleeve().signals(data.view(k))
    np.testing.assert_array_equal(score, -beta(data.sig_c[k - 252:k + 1], data.spy))
    assert ok is not None and own_exit(3) is None
    # nothing after row k is read: every later price changed, the same scores
    import copy

    later = copy.copy(data)
    later.sig_c = data.sig_c.copy()
    later.sig_c[k + 1:] *= 3.0
    np.testing.assert_array_equal(LowBetaSleeve().signals(later.view(k))[0], score)


def test_the_settings_are_the_registered_ones():
    s = LowBetaSleeve()
    assert (s.beta_window, s.enter_top, s.exit_top, s.max_names, s.max_sector_pct, s.atr_risk, s.size_by,
            s.market_filter) == (252, .20, .20, 30, 25.0, .001, "swings", False)
    assert s.warmup == 253 and s.max_hold is None
    pre = prereg.load("low_beta_sleeve")
    assert set(pre.neighbours) == set(NEIGHBOURS) and pre.design_saw_holdout is False
    assert [n.name for n in s.neighbours()] == [f"low_beta_sleeve~{n}" for n in NEIGHBOURS]
    by = dict(zip(NEIGHBOURS, s.neighbours(), strict=True))
    assert by["beta126"].beta_window == 126 and by["beta126"].warmup == 200
    assert by["lowest10"].exit_top == .10 and by["lowest30"].enter_top == .30
    assert by["sector40"].max_sector_pct == 40.0 and by["spyfilter"].market_filter is True


def test_it_decides_before_the_first_session_of_a_month_only():
    s = LowBetaSleeve()
    assert s.own_day(date(2024, 1, 31), date(2024, 2, 1)) and s.resize_week(date(2024, 2, 1))
    assert not s.own_day(date(2024, 2, 1), date(2024, 2, 2))
    assert s.own_day(date(2023, 12, 29), date(2024, 1, 2))


def test_the_sector_cap_only_tightens():
    pol = load_profiles()["balanced"]
    s = LowBetaSleeve()
    base = momentum_builder(s, pol, 100.0)
    assert s.builder(base).limits.max_sector_pct == 25.0
    wide = s.with_params(max_sector_pct=90.0)
    assert wide.builder(base).limits.max_sector_pct == base.limits.max_sector_pct == 40.0
    a, b = s.builder(base), base
    assert {k: v for k, v in vars(a.limits).items() if k != "max_sector_pct"} == \
        {k: v for k, v in vars(b.limits).items() if k != "max_sector_pct"}


def test_the_engine_run_holds_low_beta_names_and_keeps_the_sector_cap(data):
    import copy

    d = copy.copy(data)
    d.sector = {s: "one" for s in d.symbols}  # every stock in one sector: 25% of equity is all it may hold
    s, pol = LowBetaSleeve(), load_profiles()["balanced"]
    r = run_daily(s, d, pol, 270, 330, builder=s.builder(momentum_builder(s, pol, 100.0)), cost_model="v2")
    exposure = [x["exposure"] for x in r.book.daily]
    assert 0.15 < max(exposure) < 0.27  # bought up to the cap; prices drift a little after the buy
    first = min(r.targets)
    v = d.view(first - 1)
    score, ok, _ = s.signals(v)
    can = [j for j in np.argsort(-score, kind="stable") if ok[j] and np.isfinite(score[j])]
    fifth = {d.symbols[j] for j in can[:int(np.ceil(.2 * len(can)))]}
    assert set(r.targets[first].weights) <= fifth
    assert all((d.day(i).month != d.day(i - 1).month) for i, t in r.targets.items() if t.features.get("buy"))


def test_the_correlation_by_hand():
    """x = 1, 2, 3, 4 and y = 1, 3, 2, 4 (deviations -1.5 -.5 .5 1.5 and -1.5 .5 -.5 1.5): 4 / 5 = 0.8."""
    gate = g3.GateV3.load(ROOT)
    day = pd.bdate_range("2020-01-01", periods=40)
    x = pd.Series(np.tile([1., 2, 3, 4], 10), index=day)
    y = pd.Series(np.tile([1., 3, 2, 4], 10), index=day)
    spy = pd.Series(np.tile([1., -1, -1, 1], 10), index=day)  # unrelated to both
    got = script.correlation(gate, {"active": x, "spy": spy}, {"active": y})
    assert got["correlation"] == pytest.approx(.8) and got["without_spy"] == pytest.approx(.8)
    assert got["met"] is False and got["interval_90"][0] < .8 < got["interval_90"][1]
    # common sessions only
    assert script.correlation(gate, {"active": x, "spy": spy}, {"active": y[8:]})["sessions"] == 32
    # two series that share nothing but SPY: taking it out takes the correlation out
    a, b = np.tile([1., 1, -1, -1], 10), np.tile([1., -1, 1, -1], 10)
    m = {"active": pd.Series(a + 3 * spy.to_numpy(), index=day), "spy": spy}
    got = script.correlation(gate, m, {"active": pd.Series(b + 3 * spy.to_numpy(), index=day)})
    assert got["correlation"] == pytest.approx(.9) and got["without_spy"] == pytest.approx(0, abs=1e-12)


def test_the_script_logs_six_trials_before_it_judges(tmp_path, monkeypatch):
    order = []
    log, judge = script.sr.log_trials, script.g3.evaluate_sleeve
    monkeypatch.setattr(script.sr, "log_trials", lambda *a, **k: (order.append("log"), log(*a, **k))[1])
    monkeypatch.setattr(script.g3, "evaluate_sleeve", lambda *a, **k: (order.append("judge"), judge(*a, **k))[1])
    out = script.main(["--fixture", "--data", str(tmp_path), "--out", str(tmp_path / "r"), "--control-runs", "3",
                       "--trials", str(tmp_path / "t.jsonl")])
    assert order == ["log", "judge"]
    rows = [json.loads(x) for x in (tmp_path / "t.jsonl").read_text().splitlines()]
    assert sum(r["n_trials"] for r in rows if r["strategy"] == "low_beta_sleeve") == 6
    assert [r["strategy"] for r in rows].count("trend_momentum") == 1 and rows[-1]["n_trials"] == 0
    assert {r["prereg_sha256"] for r in rows[:-1]} == {prereg.load("low_beta_sleeve").sha256}
    rep = json.loads(Path(out["file"]).read_text())
    assert rep["source"]["fill"] == "close" and rep["by_year"] and rep["rows"][0]["diagnostics"]
    s1 = rep["gate_v3_sleeve"]["marks"]["s1"]["met"]
    assert rep["rejected"] is not (rep["primary"]["correlation"] <= .3 and s1)
    assert Path(out["file"]).with_suffix(".md").is_file()


def test_nothing_that_trades_imports_the_sleeve_runner():
    """`evaluation/sleeve_run.py` reads the research harness and the 15:50 research prices: scripts only."""
    src = ROOT / "src" / "kaibot"
    hits = [p.relative_to(src).as_posix() for p in src.rglob("*.py")
            if p.name != "sleeve_run.py" and re.search(r"\bimport .*\bsleeve_run\b|\bsleeve_run import\b",
                                                     p.read_text())]
    assert hits == []
