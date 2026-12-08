"""#876 (audit 3 S-6, S-7, S-17) and #875 (S-5): the gate v3.1 re-score queued after the 5 Dec cost re-run.

The runner's `spy-cost-rerun-intraday-2026-12-05` wrote the first engine-path SPY report whose daily file carries
`exposure_intraday`. These tests build the three engine-path SPY reports the research Mac holds (21 Nov spy_engine and
26 Nov spy_cost_rerun without the column, 5 Dec spy_cost_rerun with it) in the layout the scripts write, and check
that the re-score reads the 5 Dec run as the engine-path intraday row: scored against SPY held for its time-weighted
exposure (not skipped, not against T-bills), labelled as the one-instrument run it is, with its block sensitivity and
power line printed. Nothing is run; the files are synthetic."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import pytest
from test_daily_exposure_writers import IDX, SPY, engine_rows

from kaibot.engine.config import ROOT
from kaibot.evaluation import results

sys.path.insert(0, str(ROOT / "scripts"))
import gate_v3_rescore as rescore  # noqa: E402
import research_runner as rr  # noqa: E402

TIME_WEIGHTED = 0.1316  # what the fixture's 5 Dec daily file says; the real figure is whatever the Mac's file holds


def engine_path_report(folder: Path, set_: str, stamp: str, intraday: float | None) -> None:
    tag = f"{set_}_balanced_{stamp}"
    (folder / tag).mkdir()
    sc = "v2idx" if set_ == "spy_cost_rerun" else "v2"
    d = pd.DataFrame(engine_rows(40))
    if intraday is not None:
        d["exposure_intraday"] = intraday
    rel = f"{tag}/daily_spy_noise_band_{sc}.csv"
    d.to_csv(folder / rel, index=False)
    if set_ == "spy_engine":  # the folder's SPY series
        pd.DataFrame({"date": IDX, "ret": SPY, "ret_total": SPY}).to_csv(folder / tag / "spy_daily.csv", index=False)
    row = {"label": f"spy_noise_band|{sc}", "spec": "spy_noise_band", "cost": sc, "trades": 888,
           "files": {"daily": rel}}
    run_at = f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:8]}T{stamp[9:11]}:{stamp[11:13]}:{stamp[13:15]}+00:00"
    rep = {"set": set_, "rule": "spy_noise_band", "run_at": run_at, "rows": [row], "row": row,
           "window": [str(IDX[0].date()), str(IDX[-1].date())]}
    if set_ == "spy_cost_rerun":  # scripts/spy_cost_rerun.py's own keys
        rep |= {"scenario": "v2idx", "bucket": {"half_bp": 0.2}}
    (folder / f"{tag}.json").write_text(json.dumps(rep))


@pytest.fixture
def data(tmp_path: Path) -> Path:
    reports = tmp_path / "reports"
    reports.mkdir()
    engine_path_report(reports, "spy_engine", "20261121T172654", None)
    engine_path_report(reports, "spy_cost_rerun", "20261126T153719", None)
    engine_path_report(reports, "spy_cost_rerun", "20261205T223538", TIME_WEIGHTED)
    (tmp_path / "trials.jsonl").write_text("")
    return tmp_path


def _engine_rows(res: dict) -> list[dict]:
    return [r for r in res["rows"] if r["rule"] == "spy_noise_band" and r["run"].startswith("spy_cost_rerun")]


def test_the_rescore_reads_the_5_dec_cost_rerun_as_the_engine_path_intraday_row(data: Path):
    res = rescore.rescore(data)
    rows = _engine_rows(res)
    assert [r["report"] for r in rows] == ["spy_cost_rerun_balanced_20261205T223538.json"], "the newest run only"
    st = rows[0]["gate_v3"]["statistics"]
    assert st["mean_intraday_exposure"] == pytest.approx(TIME_WEIGHTED)
    assert st["mean_exposure"] == pytest.approx(TIME_WEIGHTED), "the benchmark holds SPY for the same time"
    marks = rows[0]["gate_v3"]["marks"]
    for k in ("s1", "s2", "s4"):  # no longer unknown for want of the column (the 26 Nov run's reason)
        assert "exposure_intraday" not in (marks[k]["why"] or ""), k
    assert marks["s4"]["met"] is not True, "an unregistered fixture family cannot pass S4"
    line = next(x for x in rescore.render(res).splitlines() if x.startswith("| spy_noise_band | spy_cost_rerun"))
    assert line.split(" | ")[2] == "13%", "the Exposure column shows the time-weighted exposure"


def test_the_cost_rerun_is_labelled_as_the_one_instrument_run_it_is(data: Path):
    """S-17: SPY has no stock list, so the cost re-run is point-in-time as spy_engine is (S5 no longer reads 'no run
    on the point-in-time universe was supplied' for it)."""
    f = data / "reports" / "spy_cost_rerun_balanced_20261205T223538.json"
    assert results._meta(f, json.loads(f.read_text()))["universe_mode"] == "point_in_time"
    row = _engine_rows(rescore.rescore(data))[0]
    assert row["run"] == "spy_cost_rerun, point_in_time, costs v2_index, v2idx"
    assert "no run on the point-in-time universe" not in (row["gate_v3"]["marks"]["s5"]["why"] or "")


def test_the_same_run_prints_block_sensitivity_and_the_power_lines(data: Path):
    text = rescore.render(rescore.rescore(data))
    sens = text.split("## Bootstrap block sensitivity", 1)[1].split("\n## ", 1)[0]
    assert "| spy_noise_band | spy_cost_rerun, point_in_time, costs v2_index, v2idx |" in sens
    power = text.split("## Power of each verdict", 1)[1].split("\n## ", 1)[0]
    assert "| spy_noise_band | spy_cost_rerun, point_in_time, costs v2_index, v2idx |" in power


def test_the_rescore_job_is_queued_after_the_cost_rerun_and_needs_it():
    cfg = rr.load_allowed()
    jobs = rr.load_queue()
    ids = [j["id"] for j in jobs]
    job = rr.check_job(next(j for j in jobs if j["id"] == "gate-v3-1-rescore-876-2026-12-08"), cfg)
    assert job.spec.target == "scripts/gate_v3_rescore.py" and job.args == () and job.issue == 876
    assert job.needs == ("spy-cost-rerun-intraday-2026-12-05",)
    assert ids.index(job.id) > ids.index("spy-cost-rerun-intraday-2026-12-05")
