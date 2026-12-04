"""#848 (audit 3, D-7 and D-14): a "fetch complete" marker the loader requires, one lock for every writer, and a
shorter answer never replaces a longer file. Offline (`FakeAlpaca`); the loader half is in test_live_daily.py.

- A run of scripts/fetch_daily.py that does not come through fetch_daily.sh takes data/fetch_daily.lock itself: with
  another fetch holding it, it asks nothing and says so (fetch_daily.sh and the engine's fetch hold the lock and
  pass --lock-held).
- An answer with fewer sessions than the stored file is refused: the file stays as it was, the run ends 1, and
  nothing is marked complete. --allow-shorter is the deliberate repair.
- Only a full run writes `daily/fetch_complete.json` ({"through": the last complete session}). A temporary file has
  this process's own name, so two writers never share one."""

from __future__ import annotations

import argparse
import os

import pytest
from daily_helpers import FakeAlpaca, bars, load_script, run, sessions

from kaibot.ingest import daily_bars as db

FROM = "2026-01-02"
DAYS = sessions(FROM)


@pytest.fixture
def alpaca(monkeypatch):
    fake = FakeAlpaca()
    monkeypatch.setattr("urllib.request.urlopen", fake)
    fake.add("SPY", bars(DAYS, [600.0] * len(DAYS)))
    fake.add("AAA", bars(DAYS, [50.0 + i * 0.1 for i in range(len(DAYS))]))
    return fake


def store(tmp_path):
    return tmp_path / "data" / "daily"


def test_a_shorter_answer_leaves_the_file_unchanged_and_the_run_fails(tmp_path, alpaca, capsys):
    assert run(tmp_path, "--symbols", "AAA", "--no-actions", start=FROM) == 0
    p = db.bars_path(store(tmp_path), "AAA")
    before = (p.read_bytes(), db.read_meta(p)["rows"])
    assert before[1] == len(DAYS) > 150
    short = DAYS[100:]  # a fake answer 100 sessions short
    alpaca.add("AAA", bars(short, [50.0] * len(short)))
    assert run(tmp_path, "--symbols", "AAA", "--no-actions", "--refresh", start=FROM) == 1
    out = capsys.readouterr().out
    assert "AAA: REFUSED a shorter answer, the stored file is kept" in out and "FAILED: 1 key(s)" in out
    assert (p.read_bytes(), db.read_meta(p)["rows"]) == before
    assert not db.complete_path(store(tmp_path)).exists()
    assert run(tmp_path, "--symbols", "AAA", "--no-actions", "--refresh", "--allow-shorter", start=FROM) == 0
    assert db.read_meta(p)["rows"] == len(short)  # the deliberate repair


def test_a_second_fetch_does_not_start_while_another_holds_the_lock(tmp_path, alpaca, capsys):
    mod = load_script()
    store(tmp_path).mkdir(parents=True)
    with mod.fetch_lock(store(tmp_path)) as got:
        assert got
        assert run(tmp_path, "--symbols", "AAA", "--no-actions", start=FROM) == 0
        assert "Another daily fetch is running" in capsys.readouterr().out
        assert alpaca.bar_requests() == [] and not db.store_keys(store(tmp_path))
        # the wrappers hold the lock themselves and say so: then the run goes ahead
        assert run(tmp_path, "--symbols", "AAA", "--no-actions", "--lock-held", start=FROM) == 0
    assert db.store_keys(store(tmp_path)) == ["AAA", "SPY"]


def test_only_a_full_run_marks_the_store_complete(tmp_path, alpaca):
    full = load_script().full_run
    ns = dict(symbols="", no_universe=False, key=None, no_actions=False, pit_universe=True, symbols_file=None)
    assert full(argparse.Namespace(**ns))
    assert full(argparse.Namespace(**{**ns, "pit_universe": False, "symbols_file": ["f.csv"]}))
    for change in ({"symbols": "AAA"}, {"no_universe": True}, {"key": ["X@2026-11-05"]}, {"no_actions": True},
                   {"pit_universe": False}):
        assert not full(argparse.Namespace(**{**ns, **change})), change
    assert run(tmp_path, "--symbols", "AAA", "--no-actions", start=FROM) == 0  # a subset: no marker
    assert db.read_complete(store(tmp_path)) is None
    from datetime import UTC, date, datetime

    db.write_complete(store(tmp_path), date(2026, 11, 11), datetime(2026, 11, 12, 3, tzinfo=UTC), 726)
    assert db.read_complete(store(tmp_path)) == {"through": "2026-11-11", "keys": 726,
                                                 "finished_at": "2026-11-12T03:00:00+00:00"}


def test_the_temporary_file_is_this_processs_own():
    assert db._tmp(db.bars_path("/x", "AAA")).name == f"symbol=AAA.parquet.{os.getpid()}.tmp"


def test_the_wrappers_say_they_hold_the_lock(monkeypatch, tmp_path):
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    sh = (root / "scripts" / "fetch_daily.sh").read_text()
    assert 'scripts/fetch_daily.py --env "$ENV_FILE" --per-min "$PER_MIN" --lock-held' in sh
    from kaibot.engine import fetch as ef

    monkeypatch.setattr(ef, "SCRIPT", tmp_path / "no_such.sh")  # the image: the downloader under fetch_lock.py
    assert " --lock-held --pit-universe && " in ef.default_cmd(tmp_path)[-1]
