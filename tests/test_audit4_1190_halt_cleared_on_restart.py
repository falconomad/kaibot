"""#1190 (audit 4, W4-04, engine side): an `engine_errors` halt lives in the process's memory. A restart drops it
(the new process starts without a kill) but, before this fix, wrote no `halt_cleared`, so every reader of the event
log saw an open halt for the rest of the day. Now the start writes one `halt_cleared` (reason restart) for the run's
last `engine_errors` halt that no `halt_cleared` of its kind followed. Written before the fix."""

from __future__ import annotations

from test_failsafe_drills import Account

from kaibot.engine import core


def _cleared(a, kind="engine_errors"):
    return [e["payload"] for e in a.store.tables.get("event", [])
            if e["type"] == "halt_cleared" and (e["payload"] or {}).get("kind") == kind]


def _blip(a):
    for _ in range(core.MAX_ERROR_STREAK):
        a.eng.on_tick_error(RuntimeError("alpaca: 401"))


def test_a_restart_after_an_engine_errors_halt_writes_halt_cleared_once(tmp_path):
    a = Account(tmp_path)
    a.ticks(a.open1, 0, 10)
    _blip(a)
    assert a.eng.kill == "engine_errors" and _cleared(a) == []
    eng = a.restart()
    assert eng.kill is None
    (c,) = _cleared(a)
    assert c["reason"] == "restart" and c["day"] == "2026-08-03"
    kinds = [e["type"] for e in a.store.tables["event"]]
    assert kinds.index("halt_cleared", kinds.index("halt")) > len(kinds) - 3  # after this start's engine_start
    a.restart()  # a second start finds the halt cleared: nothing new
    assert len(_cleared(a)) == 1


def test_a_halt_the_clean_ticks_cleared_gets_no_second_clear_at_restart(tmp_path):
    a = Account(tmp_path)
    a.ticks(a.open1, 0, 10)
    _blip(a)
    for k in range(10, 10 + core.CLEAN_TICKS_TO_CLEAR):
        a.ticks(a.open1, k, k + 1)
        a.eng.on_tick_ok()
    assert a.eng.kill is None and len(_cleared(a)) == 1
    a.restart()
    assert len(_cleared(a)) == 1


def test_a_second_halt_after_a_clear_is_cleared_at_restart(tmp_path):
    a = Account(tmp_path)
    a.ticks(a.open1, 0, 10)
    _blip(a)
    for k in range(10, 10 + core.CLEAN_TICKS_TO_CLEAR):
        a.ticks(a.open1, k, k + 1)
        a.eng.on_tick_ok()
    _blip(a)  # a second halt, its own row
    assert a.eng.kill == "engine_errors"
    a.restart()
    assert len(_cleared(a)) == 2 and _cleared(a)[-1]["reason"] == "restart"


def test_a_start_without_any_halt_writes_no_clear(tmp_path):
    a = Account(tmp_path)
    a.ticks(a.open1, 0, 10)
    a.restart()
    assert [e for e in a.store.tables["event"] if e["type"] == "halt_cleared"] == []
