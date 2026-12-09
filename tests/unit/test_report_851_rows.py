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
    (j,) = [rr.check_job(j, cfg) for j in rr.load_queue() if j["id"] == "report-851-rows-2026-12-08"]
    assert j.spec.target == SCRIPT and j.args == () and j.issue == 851 and j.needs == ()


# ---------------------------------------------------------------- WBD's DISCA years (the 8 Dec run: WBD starts_late)

WBD_KEY = "WBD@2026-09-28"  # the membership's proposal: WBD left on 2026-10-06, as of 7 days before its last day
END_WBD, END_CTRA = date(2026, 10, 5), date(2026, 5, 6)


def n_sessions(first, last):
    from kaibot.ingest import nyse_sessions

    return len(nyse_sessions.sessions(first, last))


def wbd_store(root, dated_first):
    """The plain WBD key from the rename (2022-04-11), WBD@2026-09-28 from `dated_first`, CTRA on time; a manifest."""
    import pit_store_helpers as h

    h.build_store(root, {"WBD": END_WBD}, last=h.LAST, sessions=n_sessions(date(2022, 4, 11), END_WBD))
    h.build_store(root, {WBD_KEY: END_WBD}, last=h.LAST, sessions=n_sessions(dated_first, END_WBD))
    store = h.build_store(root, {"CTRA@2026-04-29": END_CTRA}, last=h.LAST,
                          sessions=n_sessions(date(2016, 1, 4), END_CTRA))
    db.write_manifest(store, h.NOW)
    return store


def test_the_wbd_key_job_asks_the_key_the_view_reads_and_the_report_waits_for_it():
    """#851: one key only, the one the membership names for WBD (DISCA -> WBD is one company from 2016), with
    --retry-holes at 40 a minute, posting on #851; then the report again under a new id, needing that job."""
    import test_fetch_daily_key as fk

    cfg = rr.load_allowed()
    queue = rr.load_queue()
    ids = [j["id"] for j in queue]
    (key,) = [rr.check_job(j, cfg) for j in queue if j["id"] == "daily-key-wbd-851-2026-12-09"]
    assert key.spec.target == "scripts/fetch_daily.py" and key.issue == 851
    assert key.args == ("--key", WBD_KEY, "--retry-holes", "--per-min", "40")
    m = pit.Membership.load()
    assert m.spells["WBD"][-1].tickers == ("DISCA", "WBD") and m.spells["WBD"][0].start == date(2016, 1, 1)
    assert m.keys("WBD") == ["WBD", WBD_KEY] and m.company_of_key(WBD_KEY) == "WBD"
    assert WBD_KEY in fk.load_script().pit_keys()
    (rep_job,) = [rr.check_job(j, cfg) for j in queue if j["id"] == "report-851-rows-after-wbd-key-2026-12-09"]
    assert rep_job.spec.target == SCRIPT and rep_job.args == () and rep_job.issue == 851
    assert rep_job.needs == (key.id,) and ids.index(rep_job.id) > ids.index(key.id)


def test_a_wbd_key_with_the_disca_years_passes_at_once_although_holes_csv_is_from_before(tmp_path, capsys):
    """The report recomputes WBD's and CTRA's rows from the store (the nightly check's function), so the key job's
    bars count before the night rewrites holes.csv; the file's old row is still shown, and the store keys listed."""
    store = wbd_store(tmp_path, date(2016, 1, 4))
    write_data(tmp_path, [hole("WBD", "WBD", "starts_late", "2022-04-11")])
    before = snapshot(tmp_path)
    assert rep.main(["--data", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert snapshot(tmp_path) == before
    assert "WBD WBD starts_late" in out  # the file as written
    assert "Hole log recomputed from the store now" in out and "0 rows for WBD and CTRA" in out
    assert f"WBD {WBD_KEY}: bars, bars 2016-01-04..2026-10-05" in out and "WBD WBD: bars, bars 2022-04-11.." in out
    assert "CTRA CTRA@2026-04-29: bars, bars 2016-01-04..2026-05-06" in out
    assert str(store) in out and out.rstrip().splitlines()[-1] == "#851: OK: hole log pass, ANTM dividends pass"


def test_a_wbd_key_without_the_disca_years_stays_not_met_and_says_where_its_bars_begin(tmp_path, capsys):
    """Alpaca's as-of answer begins at the rename too: the plain key stays the view's key, the row a real hole."""
    wbd_store(tmp_path, date(2022, 4, 11))
    write_data(tmp_path, [])
    assert rep.main(["--data", str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert "WBD WBD starts_late: spell 2016-01-01..2026-10-05, bars 2022-04-11..2026-10-05" in out
    assert f"WBD {WBD_KEY}: bars, bars 2022-04-11..2026-10-05" in out
    assert out.rstrip().splitlines()[-1] == "#851: NOT MET: hole log not met, ANTM dividends pass"


def test_a_hole_marker_for_the_wbd_key_is_listed_with_its_reason(tmp_path, capsys):
    import pit_store_helpers as h

    store = wbd_store(tmp_path, date(2016, 1, 4))
    db.bars_path(store, WBD_KEY).unlink()
    db._write_json(db.bars_path(store, WBD_KEY).with_suffix(".empty"), {"key": WBD_KEY, "reason": "no_bars"})
    db.write_manifest(store, h.NOW)
    write_data(tmp_path, [])
    assert rep.main(["--data", str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert f"WBD {WBD_KEY}: hole (no_bars), bars -..-" in out and "WBD WBD starts_late" in out


def test_the_hole_log_can_be_read_for_named_companies_only(tmp_path):
    store = wbd_store(tmp_path, date(2022, 4, 11))
    m = pit.Membership.load(store=store)
    rows = pit.hole_log(m, store, companies=("WBD",))
    assert {r["company"] for r in rows} == {"WBD"} and [r["kind"] for r in rows] == ["starts_late"]
    assert [r for r in pit.hole_log(m, store) if r["company"] == "WBD"] == rows
