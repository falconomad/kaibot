"""Audit 8, round 9 (nightly soak of 24 Dec 2026, run 51494891696, seed 16091833). Written with the fix.

The journal's disk failed for one write in the pass that read "Flatten and stop": the command was closed with the error
and the shares stayed. A protective command (`commands.NEVER_GIVEN_UP`) now stays pending and is carried out again."""

from __future__ import annotations

import sqlite3

from test_failsafe_drills import daily_account
from test_m9_flatten_stop import _cmd, _events, _refuse_sales, _row


def _held(tmp_path, monkeypatch):
    a = daily_account(tmp_path, monkeypatch)
    a.day1()
    a.ticks(a.open2, 0, 10)
    return a


def _fail(monkeypatch, obj, name, times=1, only=None):
    """`obj.name` fails `times` times (for `only`, its first argument) with sqlite's disk error."""
    real, left = getattr(obj, name), [times]

    def f(*a, **k):
        if left[0] > 0 and (only is None or a[0] == only):
            left[0] -= 1
            raise sqlite3.OperationalError("disk I/O error")
        return real(*a, **k)

    monkeypatch.setattr(obj, name, f)


def test_a_flatten_whose_first_write_fails_is_carried_out_on_the_next_pass(tmp_path, monkeypatch):
    a = _held(tmp_path, monkeypatch)
    _cmd(a.store, "flatten_and_stop", {}, "k9")
    _fail(monkeypatch, a.eng.journal, "append", only="command_waiting")
    a.eng.apply_commands()
    row = _row(a.store, "k9")
    assert row["applied_at"] is None and "error" not in row["payload"]
    assert a.eng.entry_block() is not None and not a.eng._may_enter(60)
    assert [e["payload"].get("state") for e in _events(a.store, "command_waiting")] == ["failed"]
    a.eng.apply_commands()
    kinds = [k for _s, _t, k, _b in a.eng.journal.entries(kinds=("command_waiting",))]
    assert kinds == ["command_waiting"]  # a restart keeps the block: the entry that failed is written now
    a.ticks(a.open2, 10, 12)
    a.eng.apply_commands()
    assert len(a.sells("B")) == 1 and "B" not in a.broker.pos
    assert a.store.tables["run"][0]["status"] == "stopped" and _row(a.store, "k9")["applied_at"] is not None
    assert a.eng._cmd_waiting == {} and not _events(a.store, "command_rejected")


def test_the_same_error_on_every_pass_is_said_once_and_an_unwritable_event_never_stops_the_pass(tmp_path, monkeypatch):
    a = _held(tmp_path, monkeypatch)
    _cmd(a.store, "flatten_and_stop", {}, "k9")
    _fail(monkeypatch, a.eng.journal, "append", times=4, only="command_waiting")
    _fail(monkeypatch, a.store, "event", times=1, only="command_waiting")
    for _ in range(4):
        a.eng.apply_commands()
        assert _row(a.store, "k9")["applied_at"] is None and a.eng.entry_block() is not None
    assert [e["payload"].get("state") for e in _events(a.store, "command_waiting")] == ["failed"]


def test_a_pause_that_fails_blocks_buys_and_is_applied_on_the_next_pass(tmp_path, monkeypatch):
    a = _held(tmp_path, monkeypatch)
    _cmd(a.store, "pause", {}, "p1")
    _cmd(a.store, "resume", {}, "p2")  # sent after it: waits behind it, never applied before it
    _fail(monkeypatch, a.store, "update", only="run")
    a.eng.apply_commands()
    assert _row(a.store, "p1")["applied_at"] is None and _row(a.store, "p2")["applied_at"] is None
    assert a.eng.entry_block() is not None
    a.eng.apply_commands()
    assert _row(a.store, "p1")["applied_at"] is not None and _row(a.store, "p2")["applied_at"] is not None
    assert a.eng.run["status"] == "running" and a.eng.entry_block() is None and a.eng._cmd_waiting == {}


def test_a_failure_after_the_command_was_applied_leaves_no_block(tmp_path, monkeypatch):
    a = _held(tmp_path, monkeypatch)
    _cmd(a.store, "pause", {}, "p1")
    _fail(monkeypatch, a.store, "event", only="command_pause")
    a.eng.apply_commands()
    assert a.eng.run["status"] == "paused" and _row(a.store, "p1")["applied_at"] is not None
    assert a.eng._cmd_waiting == {}


def test_a_mark_that_fails_after_the_run_ended_is_written_on_the_next_pass(tmp_path, monkeypatch):
    a = _held(tmp_path, monkeypatch)
    venue = _refuse_sales(a.broker, "B")
    venue["down"] = False
    _cmd(a.store, "flatten_and_stop", {}, "k9")
    a.eng.apply_commands()
    a.ticks(a.open2, 10, 12)
    _fail(monkeypatch, a.store, "mark_applied")
    a.eng.apply_commands()
    assert a.eng.run is None and _row(a.store, "k9")["applied_at"] is None
    a.eng.apply_commands()
    assert _row(a.store, "k9")["applied_at"] is not None and a.eng._cmd_waiting == {}
    assert len(a.sells("B")) == 1


def test_another_command_that_fails_is_still_closed_with_its_error(tmp_path, monkeypatch):
    a = _held(tmp_path, monkeypatch)
    _cmd(a.store, "resume", {}, "p3")
    _fail(monkeypatch, a.store, "update", only="run")
    a.eng.apply_commands()
    assert "disk I/O error" in _row(a.store, "p3")["payload"]["error"] and _events(a.store, "command_rejected")
