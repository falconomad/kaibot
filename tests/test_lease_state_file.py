"""#1175: the engine writes its lease's state to data/live/lease_state.json; the Mac's auto-release job reads it.

engine.log has a lease line only at a start or a change of the lease, and an engine that ran longer than
KAIBOT_LOG_KEEP days (14) without one left none: auto_release.py's lease pre-check (#1164) then waited for ever.
Covered: every state of `EngineLease` (confirmed, failing, reducing_only, lost, released) is written atomically, an
unchanged state is written again once a minute (its ts stays fresh) and not more often, a file that cannot be
written never stops the engine, the engine passes its data folder, and the job reads what the engine writes:
fresh and confirmed is OK, fresh and anything else waits, missing, unreadable or stale falls back to engine.log."""

from __future__ import annotations

import importlib.util
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fakes import FakeStore

from kaibot.engine import lease as lease_mod
from kaibot.engine.config import ROOT
from kaibot.engine.lease import STATE_EVERY_S, STATE_FILE, STATES, EngineLease, LeaseLost

T0 = datetime(2026, 12, 12, 22, 0, tzinfo=UTC)


def load_ar():
    spec = importlib.util.spec_from_file_location("kaibot_auto_release_1175", ROOT / "scripts/auto_release.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["kaibot_auto_release_1175"] = mod  # its dataclasses look their module up
    spec.loader.exec_module(mod)
    return mod


ar = load_ar()


class Time:
    def __init__(self):
        self.s = 0.0

    def db(self):
        return T0 + timedelta(seconds=self.s)

    def mono(self):
        return self.s

    def wall(self):
        return T0.timestamp() + self.s


def lease_in(tmp_path, journal=None):
    t, store = Time(), FakeStore()
    store.lease_now = t.db
    live = tmp_path / "data/live"
    live.mkdir(parents=True, exist_ok=True)
    lease = EngineLease(store, "holder-a", "host-a", mono=t.mono, wall=t.wall, journal=journal, machine="m-a",
                        state_dir=live)
    return t, store, lease, live / STATE_FILE


def read(p: Path) -> dict:
    return json.loads(p.read_text())


# ---------------------------------------------------------------- the engine's side
def test_no_state_dir_writes_nothing(tmp_path):
    t, store = Time(), FakeStore()
    store.lease_now = t.db
    a = EngineLease(store, "h", "host", mono=t.mono, wall=t.wall, machine="m")
    a.acquire()
    assert a.state_path is None and not list(tmp_path.rglob(STATE_FILE))


def test_acquire_writes_confirmed_with_epoch_and_time_atomically(tmp_path):
    t, store, a, p = lease_in(tmp_path)
    assert not p.exists() and a.state() == "released"
    a.acquire()
    got = read(p)
    assert got["state"] == "confirmed" and got["host"] == "host-a" and isinstance(got["pid"], int)
    assert got["epoch"] == a.epoch
    assert datetime.fromisoformat(got["ts"]) == T0
    assert [q.name for q in p.parent.iterdir()] == [STATE_FILE]  # no temporary file left behind


def test_a_failed_renewal_writes_failing_and_a_good_one_confirmed_again(tmp_path):
    t, store, a, p = lease_in(tmp_path)
    a.acquire()
    store.lease_fail = True
    t.s += 10
    assert a.renew() is False and read(p)["state"] == "failing"
    store.lease_fail = False
    t.s += 10
    assert a.renew() is True and read(p) == {**read(p), "state": "confirmed", "ts": (T0 + timedelta(seconds=20))
                                             .isoformat(timespec="seconds")}


def test_an_unchanged_state_is_written_again_once_a_minute_not_at_every_renewal(tmp_path):
    t, store, a, p = lease_in(tmp_path)
    a.acquire()
    first = read(p)["ts"]
    for _ in range(5):  # every heartbeat (10 s) renews
        t.s += 10
        assert a.renew() is True
    assert read(p)["ts"] == first
    t.s += STATE_EVERY_S
    a.renew()
    assert datetime.fromisoformat(read(p)["ts"]) == T0 + timedelta(seconds=t.s)


def test_a_lease_lost_is_written_lost(tmp_path):
    t, store, a, p = lease_in(tmp_path)
    a.acquire()
    store.lease_renew = lambda *x: False
    with pytest.raises(LeaseLost):
        a.renew(force=True)
    assert read(p)["state"] == "lost"


def test_a_clean_stop_is_written_released(tmp_path):
    t, store, a, p = lease_in(tmp_path)
    a.acquire()
    assert a.release() is True and read(p)["state"] == "released"


def test_a_degraded_start_is_reducing_only_until_activated(tmp_path):
    t, store, a, p = lease_in(tmp_path)
    a.start_degraded("Supabase unreachable")
    assert read(p)["state"] == "reducing_only"
    a.acquire()  # taken, journal not verified yet: still reducing only
    assert read(p)["state"] == "reducing_only" and not a.ok
    a.activate()
    assert read(p)["state"] == "confirmed" and a.ok


def test_every_state_is_one_the_job_knows():
    assert set(STATES) == {"confirmed", "failing", "reducing_only", "lost", "released"}


def test_a_state_file_that_cannot_be_written_never_stops_the_engine(tmp_path, caplog):
    t, store = Time(), FakeStore()
    store.lease_now = t.db
    gone = tmp_path / "no/such/folder"
    a = EngineLease(store, "h", "host", mono=t.mono, wall=t.wall, machine="m", state_dir=gone)
    with caplog.at_level("WARNING", logger="kaibot.engine"):
        a.acquire()
        t.s += 10
        assert a.renew() is True and a.ok
        t.s += STATE_EVERY_S
        assert a.renew() is True
    assert caplog.text.count("lease state file") == 1  # said once, not at every try
    assert not gone.exists()


def test_the_engine_passes_its_data_folder():
    src = (ROOT / "src/kaibot/engine/__main__.py").read_text()
    assert "state_dir=settings.data_dir" in src
    assert lease_mod.STATE_FILE == "lease_state.json"
    assert f"data/live/{lease_mod.STATE_FILE}" == ar.LEASE_STATE_FILE


# ---------------------------------------------------------------- the job's side (scripts/auto_release.py)
def no_log(tmp_path) -> Path:
    logs = tmp_path / "logs"
    logs.mkdir(exist_ok=True)
    (logs / "engine.log").write_text("2026-12-12 00:01:00 INFO a quiet day, 15 days after the start\n")
    return logs


def test_the_job_reads_what_the_engine_writes(tmp_path):
    """The case of #1175: no lease line left in any log, the file says confirmed: the promotion goes on."""
    logs = no_log(tmp_path)
    t, store, a, p = lease_in(tmp_path)
    assert "no lease line" in ar.lease_unconfirmed(logs, tmp_path, now=T0)
    a.acquire()
    assert ar.lease_unconfirmed(logs, tmp_path, now=T0 + timedelta(minutes=1)) is None
    store.lease_fail = True
    t.s += 10
    a.renew()
    why = ar.lease_unconfirmed(logs, tmp_path, now=T0 + timedelta(minutes=1))
    assert "not confirmed now" in why and "says failing" in why


@pytest.mark.parametrize("state", ["failing", "reducing_only", "lost", "released", "odd"])
def test_a_fresh_file_that_is_not_confirmed_waits_whatever_the_log_says(tmp_path, state):
    logs = no_log(tmp_path)
    (logs / "engine.log").write_text("INFO engine lease confirmed and journal verified at start (host m)\n")
    live = tmp_path / "data/live"
    live.mkdir(parents=True)
    (live / STATE_FILE).write_text(json.dumps({"state": state, "epoch": 7, "ts": T0.isoformat()}))
    assert f"says {state}" in ar.lease_unconfirmed(logs, tmp_path, now=T0 + timedelta(minutes=2))


def test_a_stale_file_falls_back_to_the_log(tmp_path, monkeypatch):
    logs = no_log(tmp_path)
    live = tmp_path / "data/live"
    live.mkdir(parents=True)
    (live / STATE_FILE).write_text(json.dumps({"state": "confirmed", "epoch": 7, "ts": T0.isoformat()}))
    late = T0 + timedelta(minutes=ar.LEASE_STATE_MAX_AGE_MIN + 1)
    why = ar.lease_unconfirmed(logs, tmp_path, now=late)
    assert "is stale" in why and "no lease line" in why
    (logs / "engine.log").write_text("ERROR engine lease renewal failed (x): no new entries\n")
    assert "engine.log says" in ar.lease_unconfirmed(logs, tmp_path, now=late)
    (logs / "engine.log").write_text("INFO engine lease renewed again: entries allowed\n")
    assert ar.lease_unconfirmed(logs, tmp_path, now=late) is None
    # the limit is the owner's to set
    monkeypatch.setenv("KAIBOT_LEASE_STATE_MAX_AGE_MIN", "30")
    (logs / "engine.log").write_text("ERROR engine lease renewal failed (x): no new entries\n")
    assert ar.lease_unconfirmed(logs, tmp_path, now=late) is None


def test_a_stale_reducing_only_file_falls_back_to_the_log_too(tmp_path):
    logs = no_log(tmp_path)
    live = tmp_path / "data/live"
    live.mkdir(parents=True)
    (live / STATE_FILE).write_text(json.dumps({"state": "reducing_only", "ts": T0.isoformat()}))
    (logs / "engine.log").write_text("INFO engine lease confirmed and journal verified at start (host m)\n")
    assert ar.lease_unconfirmed(logs, tmp_path, now=T0 + timedelta(hours=1)) is None


def test_a_time_far_in_the_future_is_not_trusted(tmp_path):
    logs = no_log(tmp_path)
    live = tmp_path / "data/live"
    live.mkdir(parents=True)
    (live / STATE_FILE).write_text(json.dumps({"state": "confirmed", "ts": (T0 + timedelta(hours=1)).isoformat()}))
    assert "is stale" in ar.lease_unconfirmed(logs, tmp_path, now=T0)


@pytest.mark.parametrize("body", ["", "not json", "[]", '{"state": "confirmed"}', '{"ts": "2026-12-12T22:00:00+00:00"}',
                                  '{"state": "confirmed", "ts": "yesterday"}',
                                  '{"state": "confirmed", "ts": "2026-12-12T22:00:00"}'])
def test_an_unreadable_file_falls_back_to_the_log(tmp_path, body):
    logs = no_log(tmp_path)
    live = tmp_path / "data/live"
    live.mkdir(parents=True)
    (live / STATE_FILE).write_text(body)
    assert "no lease line" in ar.lease_unconfirmed(logs, tmp_path, now=T0)
    (logs / "engine.log").write_text("INFO engine lease taken (host m, 90 s)\n")
    assert ar.lease_unconfirmed(logs, tmp_path, now=T0) is None


def test_without_a_checkout_only_the_log_is_read(tmp_path):
    logs = no_log(tmp_path)
    assert "no lease line" in ar.lease_unconfirmed(logs)
