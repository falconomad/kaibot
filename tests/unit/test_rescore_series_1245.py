"""#1245 (audit 4 R-6): every scored row of the gate v3 re-score commits the daily series it was judged on (research
window only, named by its sha256), and CI re-derives S1, S2 and B1 to B3 from the committed files alone."""

from __future__ import annotations

import gzip
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from kaibot.engine.config import ROOT
from kaibot.evaluation import gate_v3 as g3
from kaibot.evaluation import rescore_series as rs
from kaibot.evaluation import tbill

sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(Path(__file__).parent))
import gate_v3_rescore  # noqa: E402
import test_daily_exposure_writers as w  # noqa: E402

GATE = g3.GateV3.load(ROOT)


@pytest.fixture
def data(tmp_path: Path) -> Path:
    """Sleeve reports of four writers (test_daily_exposure_writers), a bill-rate file, an empty registry."""
    d = tmp_path / "data"
    (d / "reports").mkdir(parents=True)
    w.walkforward_report(d / "reports")
    w.oneshots_report(d / "reports")
    w.engine_report(d / "reports", "spy_engine", ("v2", "0.5", "1"))
    (d / "trials.jsonl").write_text("")
    obs = [{"date": x.date().isoformat(), "value": "4.25"} for x in pd.bdate_range("2016-01-04", "2025-06-30")]
    tbill.write_cache(d / tbill.FILE, obs)
    return d


def test_each_scored_row_commits_its_series_and_ci_rederives_it(data: Path, tmp_path: Path):
    out = tmp_path / "results"
    res = gate_v3_rescore.main(["--data", str(data), "--out", str(out)])
    assert res["rows"] and all(r["series"] for r in res["rows"])
    assert res["series_rates"] and res["series_rates"]["first"] < "2017-05-01"
    e = res["rows"][0]["series"]
    df = rs.read(out / rs.FOLDER, e)
    assert df.index[-1] <= GATE.window[1] and (df.index >= GATE.window[0]).sum() == df.shape[0] - (
        df.index < GATE.window[0]).sum()
    assert e["last"] <= "2024-12-31"  # never a hold-out session
    got = rs.check(out, ROOT)
    assert got["problems"] == [] and got["checked"] == len(res["rows"]) == got["rows"]
    assert "Series (#1245):" in (out / "gate_v3_rescore.md").read_text()


def test_a_changed_series_or_number_is_caught(data: Path, tmp_path: Path):
    out = tmp_path / "results"
    res = gate_v3_rescore.main(["--data", str(data), "--out", str(out)])
    js = json.loads((out / "gate_v3_rescore.json").read_text())
    js["rows"][0]["gate_v3"]["marks"]["s1"]["numbers"]["annualised"] += 0.01
    (out / "gate_v3_rescore.json").write_text(json.dumps(js))
    assert any("s1.annualised" in p for p in rs.check(out, ROOT)["problems"])
    f = out / rs.FOLDER / res["rows"][1]["series"]["file"]
    f.write_bytes(gzip.compress(gzip.decompress(f.read_bytes()) + b"2024-12-31,0.5,0,0,,\n", mtime=0))
    assert any("does not match the sha256" in p for p in rs.check(out, ROOT)["problems"])


def test_a_rerun_writes_the_same_files_and_prunes_old_ones(data: Path, tmp_path: Path):
    out = tmp_path / "results"
    gate_v3_rescore.main(["--data", str(data), "--out", str(out)])
    first = sorted(p.name for p in (out / rs.FOLDER).iterdir())
    (out / rs.FOLDER / "0000000000000000.csv.gz").write_bytes(b"old")
    gate_v3_rescore.main(["--data", str(data), "--out", str(out)])
    assert sorted(p.name for p in (out / rs.FOLDER).iterdir()) == first


def test_books_are_rederived_from_their_series():
    idx = pd.bdate_range("2017-04-20", "2024-12-31")
    rng = np.random.default_rng(1245)
    net, spy = (pd.Series(rng.normal(0.0004, 0.01, idx.size), index=idx) for _ in range(2))
    costs = pd.Series(0.0001, index=idx)
    acc = g3.Account(net, spy, None, costs, None, "point_in_time")
    want = {k: m["numbers"] for k, m in g3._book_1_to_3(GATE, acc, 18).items()}
    df = rs.frame(GATE, acc)
    assert df.index[0] < GATE.window[0] <= df.index[1]
    got = rs.rederive_book(GATE, df, 18)
    assert rs.differences(rs._plain(want), rs._plain(got)) == []


def test_the_table_on_main_rederives_from_its_committed_series():
    """The CI check proper. A table written before #1245 names no series; then nothing is re-derived (the runner's
    next re-score, job gate-v3-rescore-cash-1248-2026-12-12, writes them)."""
    got = rs.check(ROOT / "docs" / "research" / "results", ROOT)
    assert got["problems"] == []
    assert got["checked"] == got["rows"]
