# ruff: noqa: F811
"""R9-ENGINE-1: records that nobody can fetch or make again are in the nightly backup, and the restore drill checks them
or says that they are not there. Without the hold-out access log a restored Mac counts its reads from zero, so a used-up
opening is allowed again; the new-listing watch's "first seen" dates are the night of the collection.

Every record here is written by the code that writes it on the Mac (holdout.check, listings.collect, the calendar's
write_snapshot, databento's record_spend, append_revisions), not by hand."""

from __future__ import annotations

import json
import os
import re
import shutil
import tarfile
from datetime import UTC, date, datetime
from pathlib import Path

import pandas as pd
import pytest
from test_backup_restore import SCRIPTS, backup, drill, mac, names, sh  # noqa: F401 (mac: a fixture)
from test_backup_runner_perms_837 import _mode
from test_listings import three_nights

from kaibot.evaluation import holdout
from kaibot.ingest import daily_bars, databento_hist, earnings_calendar, listings_pit

OPENING = "2026-11-30.trend_momentum.gate_c_tracking"  # config/holdout.yaml: 13 reads
NOW = datetime(2026, 12, 20, 12, tzinfo=UTC)
CHECK = holdout.check  # the real one: tests/conftest.py replaces it in every test


def read(data: Path) -> str:
    try:
        CHECK("2026-12-24", script="tracking_report.py", rule="trend_momentum", opening=OPENING, data=data,
              root=holdout.ROOT, argv=[])
    except holdout.HoldoutUsedUp:
        return "used up"
    return "allowed"


def runner_data(home: Path) -> Path:
    return home / "Projects" / "kaibot-runner" / "data"


@pytest.fixture
def records(mac):
    """The Mac with every record that cannot be made again."""
    r, env, home = mac
    d = r / "data"
    assert [read(runner_data(home)) for _ in range(14)] == ["allowed"] * 13 + ["used up"]
    assert read(d) == "allowed"
    three_nights(d)
    (d / "listings" / "ipos.parquet").rename(d / "listings" / "build.json")  # the fixture's is no parquet file
    (d / "alt" / "_meta" / "sec_company_tickers.json").write_text("{}")  # downloaded again
    (d / "alt" / "finra_regsho").mkdir()
    (d / "alt" / "finra_regsho" / "old.parquet").write_text("switched off, to be deleted")  # store.DISABLED
    (d / "alt" / "listings" / ".part-1.parquet.tmp").write_text("half a file")
    (d / "alt" / "listings" / ".lock").write_text("")
    snap = pd.DataFrame([{c: None for c in earnings_calendar.COLUMNS}])
    earnings_calendar.write_snapshot(snap, d / "earnings" / "calendar", date(2026, 12, 20))
    (d / "earnings" / "announcements.parquet").write_text("from EDGAR again")
    req = databento_hist.Request.make(["SPY"], datetime(2026, 10, 1, tzinfo=UTC), datetime(2026, 10, 2, tzinfo=UTC),
                                      now=NOW)
    databento_hist.record_spend(d, req, 7.5, NOW)
    daily_bars.append_revisions(d / "daily", [dict.fromkeys(daily_bars.REVISION_COLUMNS, "x")])
    (d / "universe").mkdir()
    (d / "universe" / "holdings_state.json").write_text('{"first_seen": {"not_held:A": "2026-12-01"}}')
    (d / "HOLD").write_text("2026-12-20T12:00:00Z\n")
    (d / "AUTO_RELEASE_OFF").write_text("")
    (d / "auto_release").mkdir()
    (d / "auto_release" / "refused").write_text("rel-20261204-1 2026-12-04T18:14:00Z cause=code it did not start\n")
    (d / "auto_release" / "lock").write_text("")
    return r, env, home


def archive(home: Path) -> Path:
    (a,) = (home / "Projects" / "kaibot-backups").glob("kaibot-*.tar.gz")
    return a


def without(home: Path, tmp_path: Path, *gone: str) -> Path:
    """The archive again, as an older version of the backup would have written it: without some of its files."""
    work = tmp_path / "older"
    with tarfile.open(archive(home)) as t:
        t.extractall(work, filter="data")
    top = work / "kaibot"
    for g in gone:
        shutil.rmtree(top / g) if (top / g).is_dir() else (top / g).unlink()
    man = top / "MANIFEST.sha256"
    man.write_text("".join(ln + "\n" for ln in man.read_text().splitlines() if (top / ln.split(None, 1)[1]).is_file()))
    out = tmp_path / "kaibot-older.tar.gz"
    with tarfile.open(out, "w:gz") as t:
        t.add(top, arcname="kaibot")
    return out


def test_a_restored_mac_still_knows_that_the_opening_is_used_up(records, tmp_path):
    r, env, home = records
    backup(r, env)
    y = drill(r, env, "--keep", "--into", str(tmp_path / "new"))
    assert y.returncode == 0, y.stdout + y.stderr
    assert read(tmp_path / "new" / "kaibot-runner" / "data") == "used up"
    assert re.search(r"ok    runner: holdout_access.jsonl: 13 rows, .*the same as", y.stdout), y.stdout
    assert re.search(r"ok    engine: holdout_access.jsonl: 1 rows, .*the same as", y.stdout), y.stdout
    # the watch answers as before, and what was on hold still is
    new = tmp_path / "new" / "kaibot" / "data"
    before, after = (listings_pit.Listings.load(x).table(datetime(2026, 11, 21, tzinfo=UTC)) for x in (r / "data", new))
    assert len(before) and before.equals(after)
    assert (new / "HOLD").is_file() and (new / "AUTO_RELEASE_OFF").is_file()


def test_the_archive_holds_the_records_and_not_what_can_be_fetched_again(records):
    r, env, home = records
    backup(r, env)
    got = names(archive(home))
    for want in ("data/holdout_access.jsonl", "runner/data/holdout_access.jsonl", "data/alt/_meta/listings_state.json",
                 "data/earnings/calendar/snapshot=2026-12-20.parquet", "data/databento/ledger.jsonl",
                 "data/daily/revisions.csv", "data/universe/holdings_state.json", "data/HOLD", "data/AUTO_RELEASE_OFF",
                 "data/auto_release/refused"):
        assert f"kaibot/{want}" in got, want
    parts = {str(p.relative_to(r)) for p in (r / "data" / "alt" / "listings").rglob("part-*.parquet")}
    assert parts and {f"kaibot/{p}" for p in parts} <= set(got)
    assert not [n for n in got for s in ("finra_regsho", "sec_company_tickers", ".tmp", ".lock", "/lock",
                                         "announcements", "data/daily/SPY", "healthchecks_url") if s in n]


def test_a_mac_without_these_records_backs_up_and_the_drill_says_there_were_none(mac):
    r, env, home = mac
    backup(r, env)
    y = drill(r, env, "--no-code")
    assert y.returncode == 0, y.stdout + y.stderr
    line = next(ln for ln in y.stdout.splitlines() if "not on that Mac" in ln)
    for n in ("data/holdout_access.jsonl", "runner/data/holdout_access.jsonl", "data/alt", "data/earnings/calendar"):
        assert n in line, line


def test_an_archive_from_before_restores_and_the_drill_says_what_it_lacks(records, tmp_path):
    r, env, home = records
    backup(r, env)
    old = without(home, tmp_path, "RECORDS", "data/holdout_access.jsonl", "runner/data/holdout_access.jsonl",
                  "data/alt", "data/earnings")
    y = drill(r, env, "--archive", str(old), "--no-code", "--keep", "--into", str(tmp_path / "new"))
    assert y.returncode == 1 and "FAILED (1)" in y.stdout, y.stdout  # one finding, and everything else restored
    (line,) = [ln for ln in y.stdout.splitlines() if ln.startswith("FAIL")]
    assert "a release that did not keep them yet" in line and "backup_restore.md" in line
    for n in ("data/holdout_access.jsonl", "runner/data/holdout_access.jsonl", "data/alt", "data/earnings/calendar"):
        assert n in line, line
    assert "ok    journal: verified" in y.stdout and "ok    runner: done.json restored" in y.stdout


@pytest.mark.parametrize("gone", ["runner/data/holdout_access.jsonl", "data/alt/listings"])
def test_a_record_that_the_backup_had_and_the_archive_has_not_fails(records, tmp_path, gone):
    r, env, home = records
    backup(r, env)
    y = drill(r, env, "--archive", str(without(home, tmp_path, gone)), "--no-code")
    assert y.returncode == 1 and "FAIL  record " in y.stdout and gone.replace("/listings", "") in y.stdout, y.stdout


def test_reads_logged_after_the_backup_are_counted_and_another_log_fails(records):
    r, env, home = records
    backup(r, env)
    assert read(r / "data") == "allowed"
    y = drill(r, env, "--no-code")
    assert y.returncode == 0 and "has 2 (1 appended since the backup)" in y.stdout, y.stdout
    (runner_data(home) / "holdout_access.jsonl").write_text('{"opening": "another"}\n')
    y = drill(r, env, "--no-code")
    assert y.returncode == 1 and "FAIL  runner: holdout_access.jsonl: 13 rows" in y.stdout, y.stdout


def test_a_damaged_record_fails(records):
    r, env, home = records
    (r / "data" / "alt" / "_meta" / "listings_state.json").write_text("[not json")
    backup(r, env)
    y = drill(r, env, "--no-code")
    assert y.returncode == 1 and "FAIL  record data/alt" in y.stdout and "listings_state.json" in y.stdout, y.stdout


def test_the_log_the_runner_left_behind_when_it_moved_is_kept_too(records, tmp_path):
    """#837: install_runner.sh --daemon did not copy the hold-out log: the reads until 12 Dec may be only there."""
    r, env, home = records
    new = tmp_path / "runner-home"
    shutil.copytree(runner_data(home), new / "data", symlinks=True)
    (new / "data" / "holdout_access.jsonl").write_text('{"opening": "a later one"}\n')
    env = {**env, "KAIBOT_RUNNER_CHECKOUT": str(new)}
    backup(r, env)
    with tarfile.open(archive(home)) as t:
        old = t.extractfile("kaibot/runner-old/data/holdout_access.jsonl").read()
    assert old == (runner_data(home) / "holdout_access.jsonl").read_bytes()
    y = drill(r, env, "--no-code", "--runner-checkout", str(new))
    assert y.returncode == 0 and "ok    runner's old hold-out log: 13 reads kept" in y.stdout, y.stdout


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads every file; CI runs this as an ordinary user")
def test_a_runner_log_this_user_cannot_read_is_a_warning_and_the_drill_fails(records):
    r, env, home = records
    f = runner_data(home) / "holdout_access.jsonl"
    f.chmod(0o000)
    x = backup(r, env)
    assert "cannot be read" in x.stdout and "data/holdout_access.jsonl" in x.stdout
    f.chmod(0o644)
    y = drill(r, env, "--no-code")
    assert y.returncode == 1 and "FAIL  record runner/data/holdout_access.jsonl" in y.stdout, y.stdout


def test_fix_perms_makes_the_runners_log_readable(records):
    import getpass
    import grp

    r, env, home = records
    shutil.copy(SCRIPTS / "install_runner.sh", r / "scripts")
    f = runner_data(home) / "holdout_access.jsonl"
    f.chmod(0o600)
    x = sh(["bash", "scripts/install_runner.sh", "--fix-perms", "--user", getpass.getuser()], r,
           {**env, "KAIBOT_RUNNER_CHECKOUT": str(f.parents[1]), "KAIBOT_RUNNER_HOME": str(home),
            "KAIBOT_ENGINE_CHECKOUT": str(r), "KAIBOT_RUNNER_GROUP": grp.getgrgid(os.getegid()).gr_name})
    assert x.returncode == 0, x.stdout + x.stderr
    assert _mode(f) == 0o640


def test_the_list_in_the_archive_names_every_record(records):
    r, env, home = records
    backup(r, env)
    with tarfile.open(archive(home)) as t:
        rows = dict(reversed(ln.split(None, 1)) for ln in t.extractfile("kaibot/RECORDS").read().decode().splitlines())
    assert rows.pop("data/alt") == str(1 + len(list((r / "data" / "alt" / "listings").rglob("part-*.parquet"))))
    assert set(rows.values()) == {"1"} and json.dumps(sorted(rows)) == json.dumps(sorted([
        "data/holdout_access.jsonl", "runner/data/holdout_access.jsonl", "data/earnings/calendar",
        "data/databento/ledger.jsonl", "data/daily/revisions.csv", "data/universe/holdings_state.json", "data/HOLD",
        "data/AUTO_RELEASE_OFF", "data/auto_release/refused"]))


# ---------------------------------------------------------------- what cannot be read, and what is taken from data/alt


def no_cp(tmp_path, env, *names_):
    """A `cp` that cannot read these files: root reads every file, so a mode alone tests nothing there."""
    b = tmp_path / "no_cp"
    b.mkdir()
    real = shutil.which("cp")
    case = "|".join(f"*{n}*" for n in names_)
    (b / "cp").write_text(f'#!/bin/sh\ncase "$*" in {case}) echo "cp: Permission denied" >&2; exit 1 ;; esac\n'
                          f'exec {real} "$@"\n')
    (b / "cp").chmod(0o755)
    return {**env, "PATH": f"{b}{os.pathsep}{os.environ['PATH']}"}


@pytest.mark.parametrize("name", ["data/databento/ledger.jsonl", "data/alt"])
def test_a_record_that_cannot_be_read_is_a_warning_and_the_archive_is_written(records, tmp_path, name):
    r, env, home = records
    bad = "part-" if name == "data/alt" else name
    x = sh(["bash", "scripts/backup_local.sh"], r, no_cp(tmp_path, env, bad))
    assert x.returncode == 3 and "Permission denied" not in x.stderr, x.stdout + x.stderr
    (warn,) = [ln for ln in x.stdout.splitlines() if "cannot be read by" in ln]
    assert warn.startswith("backup: WARNING ") and name in warn and "sudo chown" in warn, warn
    got = names(archive(home))
    assert "kaibot/data/holdout_access.jsonl" in got and "kaibot/data/live/journal.sqlite" in got
    assert not [n for n in got if bad in n and "/data/alt/" in n]
    y = drill(r, env, "--no-code")
    assert y.returncode == 1 and f"FAIL  record {name}: the backup could not read it" in y.stdout, y.stdout


def test_a_record_unreadable_on_the_third_night_in_a_row_fails_and_a_clean_night_resets(records, tmp_path):
    r, env, home = records
    days = home / "Projects" / "kaibot-backups" / ".records-unreadable-days"
    days.parent.mkdir(parents=True)
    days.write_text("2026-12-01\n2026-12-02\n")
    why = tmp_path / "why"
    x = sh(["bash", "scripts/backup_local.sh"], r,
           {**no_cp(tmp_path, env, "ledger.jsonl"), "KAIBOT_BACKUP_WHY_FILE": str(why)})
    assert x.returncode == 1 and "unreadable on 3 days in a row (since 2026-12-01)" in x.stderr, x.stdout + x.stderr
    assert why.read_text().split() == ["records"] and archive(home).is_file()
    backup(r, env)
    assert not days.exists()


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads every file; CI runs this as an ordinary user")
@pytest.mark.parametrize("store", ["data/alt/listings", "data/alt", "data/databento"])
def test_a_folder_of_records_that_cannot_be_opened_is_named(records, store):
    r, env, home = records
    (r / store).chmod(0o000)
    try:
        x = sh(["bash", "scripts/backup_local.sh"], r, env)
    finally:
        (r / store).chmod(0o755)
    assert x.returncode == 3 and f" {store}/ " in x.stdout, x.stdout + x.stderr
    y = drill(r, env, "--no-code")
    assert y.returncode == 1 and "the backup could not read it" in y.stdout, y.stdout


def test_every_collector_that_may_run_is_in_the_backup_by_its_name():
    """The script names what it takes from data/alt, so that a source that is switched off is nowhere in it. A new
    collector's store must be added there, or its nights are in no backup."""
    from kaibot.ingest.alt import form4, gdelt, listings, store

    line = next(ln for ln in (SCRIPTS / "backup_local.sh").read_text().splitlines() if ln.startswith("ALT_HERE="))
    here = {p.removeprefix("data/alt/") for p in line.split('"')[1].split()}
    assert here == {listings.SOURCE, form4.SOURCE, form4.LEDGER, gdelt.SOURCE, "_meta"}
    assert not here & set(store.DISABLED)
    mods = {p.stem for p in Path(store.__file__).parent.glob("*.py")} - {"__init__", "store", "finra"}
    assert mods == {"listings", "form4", "gdelt"}
