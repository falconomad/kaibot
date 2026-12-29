"""`trend_momentum_ensemble` (docs/prereg/trend_momentum_ensemble.md) and the pieces its script shares with
`trend_momentum_band`'s (`evaluation/research_runs.py`). Synthetic prices only."""

from __future__ import annotations

import copy
import json
import math
import sys

import numpy as np
import pandas as pd
import pytest

from kaibot.engine import daily_report as dr
from kaibot.engine.config import ROOT
from kaibot.engine.daily import DailyData, decide_after_close
from kaibot.evaluation import prereg
from kaibot.evaluation import research_runs as rr
from kaibot.strategies import momentum as mom
from kaibot.strategies.momentum_ensemble import NEIGHBOURS, TrendMomentumEnsemble, mean_rank

sys.path.insert(0, str(ROOT / "scripts"))
import trend_momentum_ensemble as script  # noqa: E402


@pytest.fixture(scope="module")
def fx():
    m, info = dr.load_fixture(dr.FIXTURE)
    data = DailyData.from_market(m)
    return data, int(np.searchsorted(data.dates, np.datetime64(info["window"][0]))), len(data.dates) - 1


def decisions(rule, data, i0, i1):
    return [k for k in range(i0, i1) if rule.decision_day(data.day(k), data.day(k + 1))]


# ---------------------------------------------------------------- the rule


def test_the_frozen_settings_are_the_parents_but_for_the_windows():
    r, p = TrendMomentumEnsemble(), mom.VERSIONS["trend_momentum"]
    assert r.windows == (60, 90, 125) and r.rule == r.name == "trend_momentum_ensemble"
    skip = {"name", "windows"}
    assert {k: v for k, v in vars(r).items() if k not in skip} == {k: v for k, v in vars(p).items() if k not in skip}
    declared = prereg.load("trend_momentum_ensemble", ROOT, committed=False).neighbours
    assert declared == tuple(NEIGHBOURS) and [n.name.split("~")[1] for n in r.neighbours()] == list(declared)
    # the lookback neighbours shift every window by the parent's own proportions, 60/90 and 125/90
    assert NEIGHBOURS["short"]["windows"] == tuple(round(w * 60 / 90) for w in r.windows) == (40, 60, 83)
    assert NEIGHBOURS["long"]["windows"] == tuple(round(w * 125 / 90) for w in r.windows) == (83, 125, 174)
    same = ("exit30", "nofilter", "risk15")
    assert {n: NEIGHBOURS[n] for n in same} == {n: mom.NEIGHBOURS["trend_momentum"][n] for n in same}


def test_the_mean_rank_by_hand():
    """Four stocks are ranked: E has no third score, F is not in the universe. Ranks are quarters; C and D tie on the
    second score (places 1 and 2: 1.5 / 4)."""
    nan = float("nan")
    a = np.array([0.9, 0.5, 0.2, 0.1, 5.0, 9.0])  # 1, .75, .5, .25
    b = np.array([0.4, 0.8, 0.1, 0.1, 5.0, 9.0])  # .75, 1, .375, .375
    c = np.array([-0.3, 0.0, 0.7, 0.6, nan, 9.0])  # .25, .5, 1, .75
    got = mean_rank([a, b, c], np.array([True] * 5 + [False]))
    assert got[:4] == pytest.approx([2.0 / 3, 2.25 / 3, 1.875 / 3, 1.375 / 3]) and np.isnan(got[4:]).all()


def test_the_scores_against_an_independent_calculation(fx):
    data, i0, _ = fx
    k = i0 + 20
    got, ok, _ = TrendMomentumEnsemble().signals(data.view(k))
    rows = {}
    for j in np.flatnonzero(data.ok[k]):
        want = []
        for n in (60, 90, 125):
            y, x = np.log(data.sig_c[k - n + 1:k + 1, j]), np.arange(n)
            want.append((math.exp(250 * np.polyfit(x, y, 1)[0]) - 1) * np.corrcoef(x, y)[0, 1] ** 2)
        if np.isfinite(want).all():
            rows[j] = want
    want = pd.DataFrame.from_dict(rows, orient="index").rank(pct=True).mean(axis=1)
    assert len(want) > 10 and np.isfinite(got).sum() == len(want)
    assert got[want.index.to_numpy()] == pytest.approx(want.to_numpy())


def test_with_the_90_session_window_alone_it_is_trend_momentum(fx):
    data, i0, i1 = fx
    one, p = TrendMomentumEnsemble(windows=(90,)), mom.VERSIONS["trend_momentum"]
    ks = decisions(p, data, i0, i1)
    held = {s: 1.0 for s in data.symbols[:6]}
    differs = 0
    for k in ks:
        a, b, full = (decide_after_close(r, data, k, data.day(k + 1), held) for r in (one, p, TrendMomentumEnsemble()))
        assert (list(a.weights), a.reasons, a.resize) == (list(b.weights), b.reasons, b.resize)
        differs += list(full.weights) != list(b.weights)
    assert len(ks) > 40 and differs > 0  # and the three windows do change the choice


def test_tomorrows_prices_change_nothing(fx):
    data, i0, i1 = fx
    r = TrendMomentumEnsemble()
    k = decisions(r, data, i0, i1)[10]
    later = copy.copy(data)
    later.sig_c, later.ok = data.sig_c.copy(), data.ok.copy()
    later.sig_c[k + 1:] *= 7.0
    later.ok[k + 1:] = False
    held = {data.symbols[1]: 1.0}
    a, b = (decide_after_close(r, d, k, data.day(k + 1), held) for d in (data, later))
    assert a == b and a.features["ranked"] > 0


def test_nothing_live_can_switch_it_on():
    from kaibot.strategies import registry

    assert "trend_momentum_ensemble" not in mom.VERSIONS
    for reg in (getattr(registry, "MULTI_DAY", {}), getattr(registry, "STRATEGIES", {})):
        assert "trend_momentum_ensemble" not in set(reg)


# ---------------------------------------------------------------- the shared numbers


def test_turnover_by_hand():
    """252 sessions, $1,000 traded each, equity 100,000, half invested: 2.52 times the equity, 5.04 times the money
    invested."""
    rows = [{"traded": 1_000.0, "end": 100_000.0, "exposure": 0.5}] * 252
    assert rr.turnover(rows) == pytest.approx(2.52) and rr.turnover_invested(rows) == pytest.approx(5.04)
    assert rr.turnover(rows[:126]) == pytest.approx(2.52)  # a year's rate, whatever the length
    assert math.isnan(rr.turnover([])) and math.isnan(rr.turnover_invested([{**rows[0], "exposure": 0.0}]))


def test_active_and_by_year_by_hand():
    idx = pd.DatetimeIndex(["2020-12-30", "2020-12-31", "2021-01-04"])
    net, expo, spy = (pd.Series(x, index=idx) for x in ([0.0, 0.02, -0.01], [0.5, 1.0, 0.0], [0.03, 0.02, -0.03]))
    # yesterday's exposure times today's SPY: 0, 0.5 x 2%, 1.0 x -3%
    assert rr.active(net, expo, spy).tolist() == pytest.approx([0.0, 0.01, 0.02])
    a, b = rr.by_year(net, expo, spy)
    assert (a["year"], a["sessions"], b["year"], b["sessions"]) == (2020, 2, 2021, 1)
    assert a["return"] == pytest.approx(0.02) and a["spy"] == pytest.approx(1.03 * 1.02 - 1)
    assert a["active"] == pytest.approx(0.01) and b["active"] == pytest.approx(0.02)
    assert b["max_drawdown"] == pytest.approx(0.01) and a["exposure"] == pytest.approx(0.75)


def test_the_spread_and_its_interval_by_hand():
    assert rr.spread([4.5, 8.0, 6.9]) == pytest.approx(3.5) and math.isnan(rr.spread([1.0, float("nan")]))
    flat = [pd.Series(np.full(252, g)) for g in (0.0, 0.0001)]
    wide = [pd.Series(np.full(252, g)) for g in (0.0, 0.0004)]
    paths = np.random.default_rng(3).integers(0, 252, (50, 252))
    want = (1.0001**252 - 1) / (1.0004**252 - 1)  # constant returns: every resample gives the same ratio
    got = rr.spread_interval(flat, wide, paths)
    assert got["interval"] == pytest.approx([want, want]) and got["share_at_or_below_mark"] == 1.0
    assert rr.spread_interval(wide, flat, paths)["share_at_or_below_mark"] == 0.0


def test_the_primary_metric_by_hand():
    ours, parents = (6.0, 5.0, 7.0, 6.5, 6.2, 5.8), (8.0, 4.5, 6.9, 7.8, 7.5, 7.2)
    cagr = dict(zip((*script.MINE, *script.THEIRS), (*ours, *parents), strict=True))
    net = {k: pd.Series(np.full(300, v / 25200)) for k, v in cagr.items()}
    paths = np.random.default_rng(3).integers(0, 300, (20, 300))
    p = script.primary(cagr, net, paths)
    assert (p["spread_pts"], p["parent_spread_pts"]) == (2.0, 3.5) and p["met"]  # 0.571
    assert p["lookbacks_only"]["ratio"] == pytest.approx(2.0 / 3.5) and p["lookbacks_only"]["judged"] is False
    assert not script.primary({**cagr, "neighbour|risk15": 4.6}, net, paths)["met"]  # 2.4 / 3.5 = 0.686


# ---------------------------------------------------------------- the script


def test_the_script_on_the_fixture(tmp_path):
    trials = tmp_path / "t.jsonl"
    out = script.main(["--fixture", "--data", str(tmp_path), "--out", str(tmp_path / "o"), "--trials", str(trials),
                       "--control-runs", "20"])
    rows = [json.loads(x) for x in trials.read_text().splitlines()]
    counted = {r["label"].removeprefix("engine "): r["strategy"] for r in rows if r["n_trials"]}
    assert len(rows) == 15 and len(counted) == 11 and "parent|1x" not in counted
    assert sum(s == "trend_momentum" for s in counted.values()) == 5
    assert {r["cost_model"] for r in rows} == {"v2"} and out["source"]["fill"] == "at_1550"
    # Amendment 1, item 2: only configurations that count enter S4's spread
    assert all(("daily_active_sharpe_ann" in r["metrics"]) == bool(r["n_trials"]) for r in rows)
    rep = out["gate_v3_sleeve"]
    assert rep["tier"] != "evidence_based" and rep["marks"]["s6"]["met"] is not None
    assert rep["family"] == "cross_sectional_momentum" and "20 runs, 2000 needed" in rep["marks"]["s3"]["why"]
    assert out["rejected"] == (not (out["primary"]["met"] and rep["marks"]["s1"]["met"]))
    md = next((tmp_path / "o").glob("*.md")).read_text()
    assert "no evidence of skill" in md and "by calendar year" in md and "Sortino" in md
