"""Audit 6, E26-11 (#1591). Written before the fix.

`started_on` was written only when the run was still `scheduled` at its first session start. A `pause` or `resume`
before that session changed the status, so the run never got it (the dashboard picks the default run by it, and its
settings said "This run starts at the next open" for ever). Now it is written at the first session start whenever
it is empty, whatever the status; a run that has it keeps it."""

from __future__ import annotations

from test_failsafe_drills import Account
from test_m9_commands import _cmd


def _run_row(a):
    (r,) = [r for r in a.store.tables["run"] if r["id"] == a.rid]
    return r


def test_E26_11_a_run_resumed_before_its_first_session_gets_started_on(tmp_path):
    a = Account(tmp_path)
    assert a.eng.run["status"] == "scheduled" and not _run_row(a).get("started_on")
    _cmd(a, "pause", {}, "p")
    _cmd(a, "resume", {}, "r")
    a.eng.apply_commands()
    assert a.eng.run["status"] == "running"
    a.ticks(a.open1, 0, 3)
    day = str(a.open1.date())
    assert _run_row(a)["started_on"] == day and a.eng.run["started_on"] == day


def test_E26_11_started_on_is_written_once(tmp_path):
    a = Account(tmp_path)
    a.ticks(a.open1, 0, 3)
    first = _run_row(a)["started_on"]
    assert first == str(a.open1.date())
    a.day1()
    a.ticks(a.open2, 0, 3)
    assert _run_row(a)["started_on"] == first
