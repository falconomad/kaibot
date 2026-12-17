"""#546 (weekly mutation testing), target `watchdog` (engine/watchdog.py), third pass: the pieces #1073 and #1085 did
not reach: the lock (`WatchdogLock`), the close record's sync (`_sync_file`), the session's close, and the rest of
the heartbeat read, the local evidence, the plan, the beat and the book. On the fakes of test_watchdog_survivors.py.
Written for the survivors of the branch trial 47869304796 (#1085) and a local run of those pieces."""

from __future__ import annotations

import json
import logging
import os
import socket
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from test_watchdog_survivors import CLOSE, MD, NOW, Broker, book, dog

from kaibot.engine import failsafe
from kaibot.engine import watchdog as wd
from kaibot.engine.watchdog import WATCHDOG_LOCK, WatchdogLock

# Audit 6 (E36-2 #1539, E36-7 #1544): this module tests the fail-safes' stop and intraday-sale machinery, which runs for
# a rule pre-registered with a stop and with the intraday path on (tests/conftest.py)
pytestmark = pytest.mark.usefixtures("md_rule_has_stop", "intraday_on")



# ------------------------------------------------------------------ WatchdogLock
def test_a_lock_is_this_hosts_and_this_processs_by_default(tmp_path):
    lk = WatchdogLock(tmp_path)
    assert (lk.host, lk.pid) == (socket.gethostname(), os.getpid())


def test_the_lock_file_names_its_holder_and_when_it_started_in_utc(tmp_path):
    WatchdogLock(tmp_path, host="mac", pid=10, sleep=lambda s: None).claim()
    b = json.loads((tmp_path / WATCHDOG_LOCK).read_text())
    started = datetime.fromisoformat(b["started"])
    assert (b["pid"], b["host"]) == (10, "mac") and started.utcoffset() == timedelta(0)
    assert abs((datetime.now(UTC) - started).total_seconds()) < 60


def test_a_claim_waits_the_settle_time_after_its_write(tmp_path):
    sleeps = []
    lk = WatchdogLock(tmp_path, host="mac", pid=10, is_watchdog=lambda p: False, settle_s=0.25, sleep=sleeps.append)
    assert lk.claim() is None and sleeps == [0.25]


def test_keep_leaves_another_hosts_file_alone(tmp_path):
    """Docker: the container's watchdog holds the file under its own host name; it cannot be checked from here."""
    theirs = json.dumps({"pid": 10, "host": "container"})
    (tmp_path / WATCHDOG_LOCK).write_text(theirs)
    lk = WatchdogLock(tmp_path, host="mac", pid=20, is_watchdog=lambda p: True, sleep=lambda s: None)
    assert lk.keep() is None and (tmp_path / WATCHDOG_LOCK).read_text() == theirs


def test_keep_does_not_rewrite_its_own_file(tmp_path):
    lk = WatchdogLock(tmp_path, host="mac", pid=10, is_watchdog=lambda p: False, sleep=lambda s: None)
    assert lk.claim() is None
    mine = (tmp_path / WATCHDOG_LOCK).read_text()
    assert lk.keep() is None and (tmp_path / WATCHDOG_LOCK).read_text() == mine


def test_release_of_a_file_already_gone_is_quiet(tmp_path, monkeypatch):
    lk = WatchdogLock(tmp_path, host="mac", pid=10)
    monkeypatch.setattr(lk, "_read", lambda: (10, "mac"))  # read just before another process removed it
    lk.release()
    assert not (tmp_path / WATCHDOG_LOCK).exists()


# ------------------------------------------------------------------ _sync_file (#855)
class Fcntl:
    def __init__(self, full=None, fail=False):
        self.calls, self.fail = [], fail
        if full is not None:
            self.F_FULLFSYNC = full

    def fcntl(self, fd, op):
        self.calls.append((fd, op))
        if self.fail:
            raise OSError("not supported by the drive")


def sync(monkeypatch, fake):
    import sys

    synced = []
    monkeypatch.setitem(sys.modules, "fcntl", fake)
    monkeypatch.setattr(wd.os, "fsync", synced.append)
    wd._sync_file(7)
    return synced


def test_a_record_is_flushed_to_the_drive_with_full_fsync_where_there_is_one(monkeypatch):
    f = Fcntl(full=51)
    assert sync(monkeypatch, f) == [] and f.calls == [(7, 51)]


def test_a_drive_that_refuses_full_fsync_gets_fsync(monkeypatch):
    f = Fcntl(full=51, fail=True)
    assert sync(monkeypatch, f) == [7] and f.calls == [(7, 51)]


def test_without_full_fsync_the_record_gets_fsync(monkeypatch):
    f = Fcntl()
    assert sync(monkeypatch, f) == [7] and f.calls == []


# ------------------------------------------------------------------ session_close
def test_the_session_day_is_new_yorks_whatever_the_machines_zone():
    """22:30 in New York is already the next day in UTC: the calendar is read for New York's day."""
    days = []
    b = Broker()
    b.calendar = lambda day: days.append(day) or {"close": "16:00"}
    late = datetime(2026, 8, 5, 2, 30, tzinfo=UTC)  # 22:30 ET on 4 Aug
    dog(broker=b).session_close({"next_close": "2026-08-05T20:00:00Z"}, late)
    assert days == ["2026-08-04"]


def test_a_calendar_close_keeps_its_minutes():
    b = Broker()
    b.calendar = lambda day: {"close": "13:30"}
    assert dog(broker=b).session_close({"next_close": CLOSE.isoformat()}, NOW - timedelta(hours=4)) == datetime(
        2026, 8, 4, 17, 30, tzinfo=UTC)


def test_the_flatten_window_warning_is_written_once_a_day(caplog):
    w = dog(broker=SimpleNamespace(calendar=lambda day: {"close": "16:00"}))
    t = CLOSE - timedelta(minutes=5)
    with caplog.at_level(logging.WARNING):
        for _ in range(3):
            w.session_close({"next_close": CLOSE.isoformat()}, t)
    assert caplog.text.count("calendar not read inside the flatten window") == 1



# ------------------------------------------------------------------ _plan
def test_a_stop_sent_a_moment_ago_leaves_the_other_sleeves_stops_planned(monkeypatch):
    monkeypatch.setattr(failsafe, "multi_day_names", lambda: ("trend_momentum",))
    w = dog(broker=Broker(positions={"A": 10, "C": 5}), book=book(MD, ("trend_momentum", "C", 5.0, 40.0)))
    assert sorted(s.symbol for s in w._plan(False, []).stops) == ["A", "C"]
    for first in ("A", "C"):
        w._sent = {("trend_momentum", first): (NOW, 10)}
        assert [s.symbol for s in w._plan(False, []).stops] == [{"A": "C", "C": "A"}[first]]


# ------------------------------------------------------------------ #546 last pass (9 Dec 2026): the survivors of the
# branch trial 48253165788 on main @ bcb87e0 (watchdog: 27 of 1,174). The rest are `[[equivalent]]` entries.
def _local(tmp_path, pid, alive):
    (tmp_path / wd.PID_FILE).write_text(json.dumps({"pid": pid, "host": "h"}))
    return wd.LocalEngine(tmp_path, host="h", pid_alive=alive)


def test_a_gone_engine_of_pid_1_is_gone_too(tmp_path):
    """Only a pid of 0 or below is no pid; pid 1 (a container's first process) is checked like any other."""
    assert _local(tmp_path, 1, lambda p: False).process_gone() == 1
    assert _local(tmp_path, 1, lambda p: True).process_gone() is None


def test_the_process_check_asks_about_the_pid_of_the_file(tmp_path):
    asked = []
    assert _local(tmp_path, 4242, lambda p: asked.append(p) or p != 4242).process_gone() == 4242
    assert asked == [4242]


def test_the_cancel_and_close_records_are_synced_by_their_own_file(tmp_path, monkeypatch, caplog):
    """Each record is forced to the disk through the descriptor of the file it was written to."""
    synced = []
    monkeypatch.setattr(wd, "_sync_file", lambda fd: synced.append(os.fstat(fd).st_ino))
    w = dog(cancel_log=tmp_path / "c.jsonl")
    with caplog.at_level(logging.ERROR):
        w._note_cancel({"id": "x", "symbol": "A"}, 5.0)
        w._note_close("A", {"id": "o1", "qty": "3"})
    assert "not written" not in caplog.text
    assert synced == [os.stat(tmp_path / "c.jsonl").st_ino, os.stat(tmp_path / wd.CLOSES_FILE).st_ino]
