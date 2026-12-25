"""The description of the two momentum rules on record: numbers by hand, labels that read no future, zero trials."""

from __future__ import annotations

import json
import sys

import numpy as np
import pytest

from kaibot.engine import daily_report as dr
from kaibot.engine.config import ROOT
from kaibot.engine.daily import DailyData
from kaibot.evaluation import describe as ds
from kaibot.evaluation import screen as sc

sys.path.insert(0, str(ROOT / "scripts"))
import momentum_description as md  # noqa: E402


def test_decay_and_top_fifth_by_hand():
    score = np.array([[5.0, 4, 3, 2, 1], [5, 4, 3, 2, 1]])
    fwd = {5: np.array([[0.05, 0.04, 0.03, 0.02, 0.01]] * 2), 21: np.array([[0.05, 0.04, 0.03, 0.02, 0.01],
                                                                            [0.01, 0.02, 0.03, 0.04, 0.05]])}
    got = ds.decay(score, fwd.get, (5, 21), min_stocks=5)
    assert got[5]["mean"] == pytest.approx(1.0) and got[5]["above_zero"] == 1.0
    assert got[5]["top_fifth_over_all"] == pytest.approx(0.02)  # 5% against a mean of 3%
    assert got[21]["mean"] == pytest.approx(0.0) and got[21]["se"] == pytest.approx(1.0)  # +1 and -1: sd 1.414 / 1.414
    assert got[21]["top_fifth_over_all"] == pytest.approx(0.0)


def test_likeness_by_hand():
    a = np.array([[1.0, 2, 3, 4, 5, np.nan]])
    b = np.array([[1.0, 2, 3, 5, 4, 9]])
    got = ds.likeness(a, b, ["2020"], min_stocks=5)
    assert got["mean"] == pytest.approx(0.9) and got["by_year"] == {"2020": pytest.approx(0.9)}
    assert got["top_fifth_shared"] == 0.0 and got["decisions"] == 1


def test_regime_labels_by_hand_and_without_the_future():
    n = 400
    r = np.where(np.arange(n) % 2, 0.002, -0.001)
    r[300:] *= 8  # the last 100 sessions are wild
    c = np.column_stack([100 * np.cumprod(1 + r), *[100 * np.cumprod(1 + s * r) for s in (1, 1, -1)]])
    ok = np.ones_like(c, dtype=bool)
    lab = ds.regimes(c, ok, 0, 250, 399)
    assert lab["volatility"][299] == "low" and lab["volatility"][380] == "high"
    assert lab["trend"][299] == "above" and lab["trend"][198] is None  # 199 closes are no 200-session average
    assert lab["breadth"][299] == "wide"  # two of three
    ok[299, 1] = False
    assert ds.regimes(c, ok, 0, 250, 399)["breadth"][299] == "wide"  # one of two: at least half
    ok[299, 1:3] = False
    assert ds.regimes(c, ok, 0, 250, 399)["breadth"][299] == "narrow"
    later = c.copy()
    later[351:] *= 0.5
    again = ds.regimes(later, np.ones_like(ok), 0, 250, 351)
    same = ds.regimes(c, np.ones_like(ok), 0, 250, 351)
    assert all(np.array_equal(again[k][:351], same[k][:351]) for k in ds.LABELS)


def test_by_regime_splits_every_observation_once():
    lab = {"volatility": np.array(["high", "low", "low", None], dtype=object),
           "trend": np.array(["above"] * 4, dtype=object), "breadth": np.array(["wide", "narrow"] * 2, dtype=object)}
    got = {(x["regime"], x["side"]): x for x in ds.by_regime(lab, {"x": np.array([1.0, 2.0, 4.0, 8.0])})}
    assert got["volatility", "low"]["x"] == {"n": 2, "mean": 3.0, "se": pytest.approx(1.0)}
    assert got["volatility", "high"]["x"]["mean"] == 1.0 and got["trend", "below"]["observations"] == 0
    assert got["trend", "below"]["x"]["mean"] is None and got["breadth", "wide"]["x"]["mean"] == 2.5


def test_the_scores_are_the_rules_own_and_read_no_future():
    data = DailyData.from_market(dr.load_fixture(dr.FIXTURE)[0])
    rows = np.array([400, 450])
    for rule in md.RULES:
        a = md.scores_of(rule, data, rows)
        assert np.isfinite(a).sum() > 20
        saved = data.sig_c
        data.sig_c = saved.copy()
        data.sig_c[451:] *= 3
        assert np.array_equal(md.scores_of(rule, data, rows), a, equal_nan=True)
        data.sig_c = saved
    got = md.scores_of("trend_momentum", data, rows[:1])[0]
    want = sc.SIGNALS["trend_slope"](window=90)(data.sig_c, 400)
    assert got[data.ok[400]] == pytest.approx(want[data.ok[400]], nan_ok=True)


def test_the_command_logs_zero_trials_and_gives_no_verdict(tmp_path):
    t = tmp_path / "t.jsonl"
    rep = md.main(["--fixture", "--data", str(tmp_path), "--trials", str(t), "--out", str(tmp_path / "o")])
    rows = [json.loads(x) for x in t.read_text().splitlines()]
    assert [r["strategy"] for r in rows] == list(md.RULES) and all(r["n_trials"] == 0 for r in rows)
    assert all(r["variant"] == "description" and r["metrics"] == {} and len(r["prereg_sha256"]) == 64 for r in rows)
    text = next((tmp_path / "o").glob("*.md")).read_text()
    assert "DESCRIPTION ONLY, NEVER SELECTION" in text and rep["judged"] is False
    assert set(rep["decay"]["trend_momentum"]) == set(ds.HORIZONS) and len(rep["regimes_daily"]) == 6
    sessions = {x["regime"]: 0 for x in rep["regimes_daily"]}
    for x in rep["regimes_daily"]:
        sessions[x["regime"]] += x["observations"]
    assert len(set(sessions.values())) == 1  # every session has one side of each regime
    assert "mark_1_gate_v2" not in rep["accounts"]["trend_momentum"]
