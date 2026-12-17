"""S6-6 (#1570), the research path's remainder: `engine/daily_report.report` wrote the report (`<tag>.json` and its
CSVs) before it appended the run's trial rows, the pattern #1733 fixed in the research scripts. A crash between the
two left a result on disk, which someone may read, with no trial row. Now the rows are appended first and the
report is written after them; a failed append writes no report."""

from __future__ import annotations

import pytest

from kaibot.engine import daily_report as dr
from kaibot.evaluation import trials as trials_registry


def test_s6_6_the_trial_rows_are_appended_before_the_report_is_written(tmp_path, monkeypatch):
    market, info = dr.load_fixture()
    out, trials = tmp_path / "reports", tmp_path / "trials.jsonl"
    seen = []
    real = trials_registry.append

    def append(path, row):
        seen.append(sorted(p.name for p in out.glob("*.json")) if out.exists() else [])
        return real(path, row)

    monkeypatch.setattr(trials_registry, "append", append)
    rep = dr.report("trend_momentum", market, info, universe="fixture", control_runs=0, out_dir=out, trials=trials,
                    prereg={"sha256": "ab" * 32})
    assert seen and all(x == [] for x in seen)  # before: the report's json was already there
    assert (out / f"{rep['tag']}.json").exists() if "tag" in rep else list(out.glob("*.json"))


def test_s6_6_a_failed_append_writes_no_report(tmp_path, monkeypatch):
    market, info = dr.load_fixture()
    out, trials = tmp_path / "reports", tmp_path / "trials.jsonl"

    def append(path, row):
        raise OSError("disk full")

    monkeypatch.setattr(trials_registry, "append", append)
    with pytest.raises(OSError):
        dr.report("trend_momentum", market, info, universe="fixture", control_runs=0, out_dir=out, trials=trials,
                  prereg={"sha256": "ab" * 32})
    assert not list(out.glob("*.json")) if out.exists() else True
