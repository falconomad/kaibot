"""#851 (10C.9): the read-only runner job that prints the hole log's rows for WBD and CTRA and ELV's dividends under
ANTM (`scripts/report_851_rows.py`), its allow-list entry (no flags, no keys, no writes) and its queue entry."""

from __future__ import annotations

import csv
import sys
from datetime import date

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from kaibot.engine.config import ROOT
from kaibot.ingest import daily_bars as db
from kaibot.ingest import sp500_pit as pit

sys.path.insert(0, str(ROOT / "scripts"))
import report_851_rows as rep  # noqa: E402
import research_runner as rr  # noqa: E402

SCRIPT = "scripts/report_851_rows.py"


def hole(company, key, kind, first="2016-01-04"):
    return {"company": company, "key": key, "spell_start": "2016-01-04", "spell_end": "2026-12-04",
            "first_bar": first, "last_bar": "2026-12-04", "kind": kind, "member_days_lost": "3",
            "terminal_return": "", "note": ""}


def write_data(root, hole_rows, years=range(2016, 2023), symbol="ANTM"):
    pit.write_hole_log(hole_rows, root / "universe" / "holes.csv")
    rows = [{"key": "ELV", "symbol": symbol, "type": "cash_dividend", "ex_date": date(y, 3, 5), "ratio": None,
             "cash": 1.0, "special": False, "foreign": False} for y in years]
    rows += [{"key": "ELV", "symbol": "ELV", "type": "cash_dividend", "ex_date": date(2023, 3, 5), "ratio": None,
              "cash": 1.0, "special": False, "foreign": False},
             {"key": "AAPL", "symbol": "ANTM", "type": "cash_dividend", "ex_date": date(2017, 3, 5), "ratio": None,
              "cash": 1.0, "special": False, "foreign": False}]
    names = ["key", "symbol", "type", "ex_date", "ratio", "cash", "special", "foreign"]
    schema = pa.schema([db.ACTIONS_SCHEMA.field(n) for n in names])
    (root / "daily").mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pylist(rows, schema=schema), root / "daily" / "corporate_actions.parquet")


def snapshot(root):
    return {p: (p.stat().st_mtime_ns, p.stat().st_size) for p in sorted(root.rglob("*"))}


def test_both_checks_pass_and_nothing_is_written(tmp_path, capsys):
    write_data(tmp_path, [hole("WBD", "WBD@2026-09-28", "ends_early"), hole("HWM", "HWM", "starts_late", "2020-04-01")])
    before = snapshot(tmp_path)
    assert rep.main(["--data", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert snapshot(tmp_path) == before
    assert "1 rows for WBD and CTRA" in out and "WBD WBD@2026-09-28 ends_early" in out and "HWM" not in out
    assert "cash_dividend with symbol ANTM: 7 rows under ELV, ex-dates 2016-03-05..2022-03-05" in out
    assert "2016 1, 2017 1, 2018 1, 2019 1, 2020 1, 2021 1, 2022 1" in out
    assert out.rstrip().splitlines()[-1] == "#851: OK: hole log pass, ANTM dividends pass"


def test_a_late_start_for_ctra_or_a_missing_year_is_not_met(tmp_path, capsys):
    write_data(tmp_path, [hole("CTRA", "CTRA", "starts_late", "2018-11-12")], years=range(2016, 2021))
    assert rep.main(["--data", str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert "NOT MET: starts_late rows for CTRA" in out and "NOT MET: no ANTM dividend for 2021, 2022" in out
    assert out.rstrip().splitlines()[-1] == "#851: NOT MET: hole log not met, ANTM dividends not met"


def test_missing_files_are_named_not_a_crash(tmp_path, capsys):
    assert rep.main(["--data", str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert "holes.csv not found" in out and "corporate_actions.parquet not found" in out
    assert list(tmp_path.iterdir()) == []


def test_the_hole_log_header_is_the_one_the_nightly_check_writes(tmp_path):
    write_data(tmp_path, [])
    with (tmp_path / "universe" / "holes.csv").open() as fh:
        assert next(csv.reader(fh)) == pit.HOLE_COLUMNS


def test_the_allow_list_entry_is_read_only_and_takes_no_argument():
    spec = rr.load_allowed().specs[SCRIPT]
    assert spec.flags == {} and not spec.env and not spec.writes and not spec.sec and spec.timeout_min <= 5
    assert not spec.holdout_opening and not spec.engine_journal
    assert rr.check_args(spec, []) == ()
    for args in (["--data", "/"], ["--env", "x"], ["x"]):
        with pytest.raises(rr.JobError):
            rr.check_args(spec, args)


def test_the_job_is_queued_and_posts_on_851():
    cfg = rr.load_allowed()
    (j,) = [rr.check_job(j, cfg) for j in rr.load_queue() if j["id"].startswith("report-851-rows-")]
    assert j.spec.target == SCRIPT and j.args == () and j.issue == 851 and j.needs == ()
