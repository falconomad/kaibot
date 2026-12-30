"""29 Dec 2026: a runner job of 35 minutes ended with PermissionError on data/trials/<run>.csv (the folder belonged to
another macOS user) after one of its trial rows, without a report. A series that cannot be saved is a warning now, after
all rows; the report's folder is tried before the run."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from kaibot.engine import daily_report as dr
from kaibot.engine import research


@pytest.fixture
def runs(monkeypatch):
    monkeypatch.setattr(dr, "daily_returns", lambda book: [0.0, 0.01])
    r = SimpleNamespace(book=SimpleNamespace(daily=[{"date": "2024-01-02"}, {"date": "2024-01-03"}]))
    return {"a|base|1x": (r, {}, {}), "a~nofilter|base|1x": (r, {}, {})}


def test_the_series_are_saved_when_the_folder_takes_them(tmp_path, runs):
    assert dr._save_series(tmp_path, "t", runs) is None
    assert sorted(p.name for p in tmp_path.iterdir()) == ["t_a-nofilter_base_1x.csv", "t_a_base_1x.csv"]


def test_no_folder_no_series(tmp_path, runs):
    assert dr._save_series(tmp_path / "none", "t", runs) is None


def test_a_refused_series_is_said_not_raised(tmp_path, runs, monkeypatch):
    def refused(*_a, **_k):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(dr.pd.DataFrame, "to_csv", refused)
    assert "PermissionError" in dr._save_series(tmp_path, "t", runs)


def test_the_report_goes_to_data_reports_else_to_the_runners_own_folder(tmp_path, monkeypatch):
    assert research.reports_dir(tmp_path) == tmp_path / "reports"
    real = research.tempfile.TemporaryFile

    def shut(*dirs):
        def f(dir):
            if dir in dirs:
                raise PermissionError(13, "Permission denied")
            return real(dir=dir)

        monkeypatch.setattr(research.tempfile, "TemporaryFile", f)

    shut(tmp_path / "reports")
    assert research.reports_dir(tmp_path) == tmp_path / "runner" / "reports"
    shut(tmp_path / "reports", tmp_path / "runner" / "reports")
    with pytest.raises(SystemExit, match="nothing was run"):
        research.reports_dir(tmp_path)
