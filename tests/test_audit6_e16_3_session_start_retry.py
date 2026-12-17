"""#1532 (audit 6, E16-3): a session start that fails part-way is run again, and the account check fails closed.

Before: `_start_day` set `self.day` before its fifteen steps; one raising step failed the tick, and every later tick
saw `day.day == today` and skipped the start for the rest of the session (no session-start reconciliation, a stale
`account_clean`, no `session_start` event). `check_account` read the broker without a guard. Written before the fix.
"""

from __future__ import annotations

from datetime import timedelta

from test_m10_book_loop import LiveAccount as Account

from kaibot.engine import core


def _events(a, kind):
    if kind in ("session_start_error", "account_check_failed"):
        step = "session_start" if kind == "session_start_error" else "account_check"
        return [e["payload"] for e in a.store.tables.get("event", []) if e["type"] == "engine_error"
                and (e["payload"] or {}).get("step") == step]
    return [e["payload"] for e in a.store.tables.get("event", []) if e["type"] == kind]


def _code(a):
    r = core.Engine.entry_reason(a.eng)
    return r[0] if r is not None else None


def _fail_once(eng, name):
    exc = RuntimeError("venue read timed out")
    real, n = getattr(eng, name), {"calls": 0}

    def flaky(*args, **kw):
        n["calls"] += 1
        if n["calls"] == 1:
            raise exc
        return real(*args, **kw)

    setattr(eng, name, flaky)
    return n


def test_e16_3_a_session_start_step_that_raises_is_run_again_at_a_later_tick(tmp_path, monkeypatch):
    a = Account(tmp_path, monkeypatch)
    n = _fail_once(a.eng, "_account_fees")
    a.ticks(a.open1, 0, 1, catch=True)
    assert n["calls"] == 1
    assert _events(a, "session_start") == []
    (err,) = _events(a, "session_start_error")
    assert "venue read timed out" in err["error"]
    assert a.eng.day is not None and a.eng.day.started is False
    assert _code(a) == "session_start_incomplete"  # buys wait for a complete start (sales go on)
    a.ticks(a.open1, 1, 3, catch=True)
    assert n["calls"] >= 2
    assert len(_events(a, "session_start")) == 1
    assert a.eng.day.started is True
    assert _code(a) != "session_start_incomplete"
    a.ticks(a.open1, 3, 6)
    assert len(_events(a, "session_start")) == 1  # a complete start is never run twice
    assert len(_events(a, "session_start_error")) == 1


def test_e16_3_the_retry_keeps_a_halt_raised_after_the_first_attempt_cleared_yesterdays(tmp_path, monkeypatch):
    a = Account(tmp_path, monkeypatch)
    _fail_once(a.eng, "_check_recent_stops")  # after the reset of yesterday's halt
    a.ticks(a.open1, 0, 1, catch=True)
    assert a.eng.day.started is False
    a.eng.kill = "drift"  # raised by a tick between the failed start and its retry
    a.ticks(a.open1, 1, 3, catch=True)
    assert a.eng.day.started is True
    assert a.eng.kill == "drift"


def test_e16_3_dividends_booked_by_the_failed_attempt_stay_in_the_days_equity(tmp_path, monkeypatch):
    a = Account(tmp_path, monkeypatch)
    _fail_once(a.eng, "_account_fees")
    real = a.eng._corporate_actions

    def books_a_dividend(today):
        real(today)
        if a.eng.day.adjust == 0.0 and not getattr(a, "_paid", False):
            a._paid = True
            a.eng.day.adjust += 12.5  # what `_book_action` adds for a dividend booked once (never again)

    a.eng._corporate_actions = books_a_dividend
    a.ticks(a.open1, 0, 1, catch=True)
    a.ticks(a.open1, 1, 3, catch=True)
    assert a.eng.day.started is True and a.eng.day.adjust == 12.5


def test_e16_3_the_retry_waits_a_minute_between_attempts(tmp_path, monkeypatch):
    a = Account(tmp_path, monkeypatch)
    calls = {"n": 0}
    real = a.eng._account_fees

    def always(today):
        calls["n"] += 1
        raise RuntimeError("down")

    a.eng._account_fees = always
    a.ticks(a.open1, 0, 1, catch=True)
    a.clock.t += timedelta(seconds=10)
    a.eng.tick()
    assert calls["n"] == 1  # 10 s later: not tried again yet
    a.eng._account_fees = real
    a.ticks(a.open1, 2, 3, catch=True)
    assert calls["n"] == 1 and a.eng.day.started is True
    assert len(_events(a, "session_start_error")) == 1  # the same error is said once


def test_e16_3_check_account_fails_closed_on_a_read_failure_and_is_read_again(tmp_path, monkeypatch):
    a = Account(tmp_path, monkeypatch)
    real = a.broker.positions
    state = {"down": True}

    def positions():
        if state["down"]:
            raise RuntimeError("positions: timed out")
        return real()

    a.broker.positions = positions
    a.eng.account_clean = True  # yesterday's value
    a.ticks(a.open1, 0, 1)  # never raises
    assert a.eng.account_clean is False
    assert _code(a) == "account_unread"
    (ev,) = _events(a, "account_check_failed")
    assert "timed out" in ev["error"]
    state["down"] = False
    a.ticks(a.open1, 1, 3, catch=True)
    assert a.eng.account_clean is True and _code(a) != "account_unread"
    assert len(_events(a, "session_start")) == 1


def test_e16_3_a_positions_timeout_at_the_session_start_still_runs_its_reconciliation(tmp_path, monkeypatch):
    a = Account(tmp_path, monkeypatch)
    real, n = a.broker.positions, {"calls": 0}
    recon = []
    real_recon = a.eng._startup_reconcile

    def positions():
        n["calls"] += 1
        if n["calls"] == 1:
            raise RuntimeError("positions: timed out")
        return real()

    def spy(when="startup"):
        recon.append(when)
        return real_recon(when)

    a.broker.positions = positions
    a.eng._startup_reconcile = spy
    a.ticks(a.open1, 0, 1, catch=True)
    assert "session_start" in recon
    assert len(_events(a, "session_start")) == 1
    assert a.eng.account_clean is False  # fail closed until a read succeeds
    a.ticks(a.open1, 1, 3, catch=True)
    assert a.eng.account_clean is True
