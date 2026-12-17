"""Audit 6, E26-6 and E26-7 (#1591). Written before the fix.

E26-6: a command's action and its "applied" mark are separate journal entries. A crash between them left the
command pending, and the restart ran it again: a second new run (the first one ended as "replaced by a new run"), a
second segment row for a level change. Now `command_started` is journalled before the action, and a pending command
whose action is found done is only marked applied.

E26-7: behind a `new_run` that waits for the old book to be sold, a later `set_level` or `pause` was applied to the
OLD run in the same pass and marked applied: once the new run started, the owner's change was gone. Now the
commands are applied in order: behind one that waits, the later ones wait (accepting a reconcile difference
excepted)."""

from __future__ import annotations

import pytest
from test_failsafe_drills import Account, daily_account
from test_m9_commands import _cmd, _events, _row
from test_m9_flatten_stop import _refuse_sales


class Killed(BaseException):
    """The process dies here (not an Exception: no handler of the engine catches it)."""


def _kill_at_mark(a, monkeypatch):
    real = a.eng.store.mark_applied

    def mark(cmd_id, payload_update=None):
        monkeypatch.setattr(a.eng.store, "mark_applied", real)
        raise Killed

    monkeypatch.setattr(a.eng.store, "mark_applied", mark)


def test_E26_6_a_new_run_done_before_a_crash_is_not_made_again(tmp_path, monkeypatch):
    a = Account(tmp_path)
    _cmd(a, "new_run", {"amount_usd": 8000, "level": "aggressive"}, "nr")
    _kill_at_mark(a, monkeypatch)
    with pytest.raises(Killed):
        a.eng.apply_commands()
    made = a.eng.run["id"]
    assert made != a.rid and _row(a, "nr")["applied_at"] is None  # the run was made, the mark was not
    a.restart()
    assert a.eng.run["id"] == made
    a.eng.apply_commands()
    assert _row(a, "nr")["applied_at"] is not None and a.eng.run["id"] == made  # not replaced by a second run
    assert len(a.store.tables["run"]) == 2 and [r["status"] for r in a.store.tables["run"]][-1] != "ended"
    assert len(_events(a, "command_new_run")) == 2  # the first run's command and this one, once each


def test_E26_6_a_level_change_done_before_a_crash_writes_one_segment(tmp_path, monkeypatch):
    a = Account(tmp_path)
    a.ticks(a.open1, 0, 3)
    _cmd(a, "set_level", {"level": "conservative"}, "lv")
    segs = len(a.store.tables["segment"])
    _kill_at_mark(a, monkeypatch)
    with pytest.raises(Killed):
        a.eng.apply_commands()
    assert len(a.store.tables["segment"]) == segs + 1
    a.restart()
    a.eng.apply_commands()
    assert _row(a, "lv")["applied_at"] is not None and len(a.store.tables["segment"]) == segs + 1
    assert len(_events(a, "command_set_level")) == 1


def test_E26_6_a_command_started_but_not_done_still_runs(tmp_path):
    a = Account(tmp_path)
    a.ticks(a.open1, 0, 3)
    c = _cmd(a, "set_level", {"level": "conservative"}, "lv")
    a.eng._cmd_started(c, "set_level")  # the crash came before the segment was written
    segs = len(a.store.tables["segment"])
    a.restart()
    a.eng.apply_commands()
    assert _row(a, "lv")["applied_at"] is not None and len(a.store.tables["segment"]) == segs + 1


def test_E26_7_commands_behind_a_waiting_new_run_wait_for_it(tmp_path, monkeypatch):
    a = daily_account(tmp_path, monkeypatch)
    a.day1()
    a.ticks(a.open2, 0, 10)
    venue = _refuse_sales(a.broker, "B")
    _cmd(a, "new_run", {"amount_usd": 8000, "level": "balanced"}, "nr")
    _cmd(a, "set_level", {"level": "conservative"}, "lv")
    _cmd(a, "pause", {}, "pa")
    segs = len(a.store.tables["segment"])
    a.eng.apply_commands()
    assert _row(a, "nr")["applied_at"] is None  # waits for the old book to be sold
    assert _row(a, "lv")["applied_at"] is None and _row(a, "pa")["applied_at"] is None
    assert a.eng.run["id"] == a.rid and a.eng.run["status"] == "running"  # the old run is not paused
    assert len(a.store.tables["segment"]) == segs
    venue["down"] = False
    a.ticks(a.open2, 10, 11)
    for k in range(11, 14):
        a.eng.apply_commands()
        a.ticks(a.open2, k, k + 1)
    a.eng.apply_commands()
    new = a.eng.run
    assert new["id"] != a.rid and _row(a, "nr")["applied_at"] is not None
    assert _row(a, "lv")["applied_at"] is not None and _row(a, "pa")["applied_at"] is not None
    assert new["status"] == "paused"  # the owner's pause is the NEW run's
    seg = [s for s in a.store.tables["segment"] if s["run_id"] == new["id"]]
    assert seg[-1]["level"] == "conservative"


def test_E26_7_accepting_a_difference_is_not_held(tmp_path, monkeypatch):
    a = daily_account(tmp_path, monkeypatch)
    a.day1()
    a.ticks(a.open2, 0, 10)
    _refuse_sales(a.broker, "B")
    seen = []
    monkeypatch.setattr(type(a.eng), "_accept_reconcile", lambda self, pl: seen.append(pl))
    _cmd(a, "flatten_and_stop", {}, "fs")
    _cmd(a, "accept_reconcile", {"reason": "checked"}, "ar")
    a.eng.apply_commands()
    assert _row(a, "fs")["applied_at"] is None and _row(a, "ar")["applied_at"] is not None
    assert seen == [{"reason": "checked"}]
