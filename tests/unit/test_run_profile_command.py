"""M38 B1 (#1905, migration 0103): a new_run command that names a profile starts a run that names it too.

kb_new_run(p_amount, p_level, p_idem, p_profile) queues {"amount_usd", "level", "profile_id", "profile_version"};
the engine writes the two ids on the run row (kaibot.run.profile_id / profile_version, 0103) so the dashboard and
the engine's session-open read (kb_engine_run_profile) find the run's profile. A command without them starts a run
as before (no new columns written: a database without 0103 keeps working). A malformed id is refused before
anything is sold, like a bad pot or level."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_engine import make, synth_frames  # noqa: E402

from kaibot.engine.commands import profile_refusal  # noqa: E402


def _start(tmp_path, payload_extra: dict):
    eng, broker, clock, store, open_utc = make(tmp_path, synth_frames())
    store.insert("command", {"kind": "new_run", "idempotency_key": "k2", "applied_at": None,
                             "payload": {"amount_usd": 3000, "level": "aggressive", **payload_extra}})
    eng.apply_commands()
    return eng, store


def test_a_profile_run_names_its_profile_and_version(tmp_path):
    eng, store = _start(tmp_path, {"profile_id": 7, "profile_version": 3})
    run = store.active_run()
    assert run["level"] == "aggressive" and run["profile_id"] == 7 and run["profile_version"] == 3


def test_a_level_change_queued_behind_a_waiting_new_run_is_for_the_new_run(tmp_path):
    """Audit 8 round 4: kb_profile_save queues it behind the profile's waiting new run (0103)."""
    eng, broker, clock, store, open_utc = make(tmp_path, synth_frames())
    old = store.active_run()["id"]
    for k, kind, pl in (("k2", "new_run", {"amount_usd": 3000, "level": "aggressive", "profile_id": 7,
                                           "profile_version": 1}), ("k3", "set_level", {"level": "conservative"})):
        store.insert("command", {"kind": kind, "idempotency_key": k, "applied_at": None, "payload": pl})
    flat, eng._flat_for_command = eng._flat_for_command, lambda c, kind: False  # the old book is being sold
    eng.apply_commands()
    assert store.active_run()["id"] == old
    assert not store.select("segment", {"run_id": f"eq.{old}", "level": "eq.conservative"})
    eng._flat_for_command = flat
    eng.apply_commands()
    new = store.active_run()["id"]
    assert new != old
    assert [s["level"] for s in store.select("segment", {"run_id": f"eq.{new}"})] == ["aggressive", "conservative"]


def test_a_run_without_a_profile_writes_no_profile_columns(tmp_path):
    eng, store = _start(tmp_path, {})
    run = store.active_run()
    assert run["level"] == "aggressive" and "profile_id" not in run and "profile_version" not in run


@pytest.mark.parametrize("extra", [{"profile_id": "7", "profile_version": 1}, {"profile_id": 7},
                                   {"profile_id": True, "profile_version": 1}, {"profile_id": 0, "profile_version": 1},
                                   {"profile_id": 7, "profile_version": -1}, {"profile_version": 2},
                                   {"profile_id": 7.5, "profile_version": 1}])
def test_a_malformed_profile_is_refused_before_anything_is_done(tmp_path, extra):
    eng, store = _start(tmp_path, extra)
    cmd = next(c for c in store.tables["command"] if c["idempotency_key"] == "k2")
    assert cmd["applied_at"] is not None and "profile" in cmd["payload"]["error"]
    assert store.active_run()["level"] == "balanced"  # the first run (make's command) is still the run
    assert any(e["type"] == "command_rejected" for e in store.tables["event"])


def test_profile_refusal():
    assert profile_refusal({}) is None
    assert profile_refusal({"profile_id": 1, "profile_version": 1}) is None
    assert profile_refusal({"profile_id": None, "profile_version": None}) is None
    assert profile_refusal({"profile_id": 1}) is not None
