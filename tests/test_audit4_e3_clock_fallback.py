"""Audit 4, E-3 (P1): one failed read of the broker's clock cost the whole minute, sales included.

`Engine._broker_clock` is the tick's first call. It had no fallback: a failure (the 20 s deadline, a burst of 401s
from the venue's front end, as on 12 Dec 2026 08:57 UTC) raised out of the tick, so nothing was synced or sent that
minute, and three such minutes set the `engine_errors` halt that five clean ticks cleared: most of the seven-minute
send window. Now the local NYSE calendar (#746) answers the clock for that tick (`_local_clock`, marked
`clock_local`, one `calendar_local` event per session with step `clock`), the tick goes on, and an `engine_errors`
kill made only of failed venue calls clears after one clean tick.
"""

from __future__ import annotations

import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from test_live_daily_engine import SEND, DailyAccount

from kaibot.broker.protocol import BrokerError
from kaibot.engine import core, session_hours
from kaibot.engine import live_daily as ld

sys.path.insert(0, str(Path(__file__).resolve().parent / "dst"))


def _decided(tmp_path, monkeypatch) -> DailyAccount:
    a = DailyAccount(tmp_path, monkeypatch)
    a.ticks(a.open1, 0, 390)
    a.after_close(a.open1)
    a.ticks(a.open2, 0, SEND)
    assert a.md_orders() == [] and a.eng.entry_block() is None
    return a


def clock_down(a, status: int = 401) -> list:
    calls = []

    def clock():
        calls.append(status)
        raise BrokerError(status, "<html>401 Authorization Required</html>", f"Alpaca {status}")

    a.broker.clock = clock
    return calls


def _events(a, kind):
    return [e["payload"] for e in a.store.tables["event"] if e["type"] == kind]


# ---------------------------------------------------------------- the tick goes on
def test_a_clock_down_through_the_window_still_sends_the_due_orders(tmp_path, monkeypatch):
    a = _decided(tmp_path, monkeypatch)
    calls = clock_down(a)
    errors = a.ticks(a.open2, SEND, SEND + 7, catch=True)  # 15:50-15:56: every clock read fails
    assert calls and errors == [], "no tick raised: the local calendar answered the clock"
    (o,) = a.md_orders()
    assert o["side"] == "buy" and o["symbol"] == "B"
    assert a.eng.kill is None and a.eng.error_streak == 0
    assert a.eng.clock_local is not None and "401" in a.eng.clock_local["error"]
    said = _events(a, "calendar_local")
    assert len(said) == 1 and said[0]["step"] == "clock", "once per session, not per tick"
    st = a.eng.tick()
    assert st["clock"].startswith("clock from local table"), st


def test_the_clock_back_ends_the_mark(tmp_path, monkeypatch):
    a = _decided(tmp_path, monkeypatch)
    real = a.broker.clock
    clock_down(a)
    a.ticks(a.open2, SEND, SEND + 1)
    assert a.eng.clock_local is not None
    a.broker.clock = real
    a.ticks(a.open2, SEND + 1, SEND + 2)
    assert a.eng.clock_local is None and "clock" not in a.eng.tick()


def test_outside_the_local_calendar_a_failed_clock_read_still_raises(tmp_path, monkeypatch):
    a = _decided(tmp_path, monkeypatch)
    for module in (session_hours, ld):  # its own calls, and the names re-exported to the engine's
        monkeypatch.setattr(module, "local_session", lambda d: None)
    clock_down(a, 0)
    errors = a.ticks(a.open2, SEND, SEND + 3, catch=True)
    assert len(errors) == 3 and all(isinstance(e, BrokerError) for e in errors)
    assert a.md_orders() == [] and a.eng.kill == "engine_errors"


@pytest.mark.parametrize(("utc", "is_open", "next_open", "next_close"), [
    # winter (EST, UTC-5): 15:50 ET on Wed 16 Dec is 20:50 UTC
    (datetime(2026, 12, 16, 20, 50, 10, tzinfo=UTC), True, "2026-12-17T09:30:00-05:00", "2026-12-16T16:00:00-05:00"),
    (datetime(2026, 12, 16, 21, 0, 0, tzinfo=UTC), False, "2026-12-17T09:30:00-05:00", "2026-12-17T16:00:00-05:00"),
    (datetime(2026, 12, 16, 14, 29, 0, tzinfo=UTC), False, "2026-12-16T09:30:00-05:00", "2026-12-16T16:00:00-05:00"),
    # an early close (Christmas Eve, 13:00 ET) and the holiday after it
    (datetime(2026, 12, 24, 17, 55, 0, tzinfo=UTC), True, "2026-12-28T09:30:00-05:00", "2026-12-24T13:00:00-05:00"),
    (datetime(2026, 12, 24, 18, 5, 0, tzinfo=UTC), False, "2026-12-28T09:30:00-05:00", "2026-12-28T16:00:00-05:00"),
    # summer (EDT, UTC-4): 15:50 ET is 19:50 UTC; a Saturday
    (datetime(2026, 8, 4, 19, 50, 7, tzinfo=UTC), True, "2026-08-05T09:30:00-04:00", "2026-08-04T16:00:00-04:00"),
    (datetime(2026, 8, 8, 15, 0, 0, tzinfo=UTC), False, "2026-08-10T09:30:00-04:00", "2026-08-10T16:00:00-04:00"),
])
def test_the_local_clock_in_both_offsets_and_on_an_early_close(tmp_path, monkeypatch, utc, is_open, next_open,
                                                                next_close):
    a = DailyAccount(tmp_path, monkeypatch)
    a.clock.t = utc
    clock_down(a)
    clk = a.eng._broker_clock()
    assert (clk["is_open"], clk["next_open"], clk["next_close"]) == (is_open, next_open, next_close)
    assert clk["timestamp"] is None and clk["source"] == "local"


# ---------------------------------------------------------------- the error halt
def _errors(eng, *errs):
    for e in errs:
        eng.on_tick_error(e)


def test_a_halt_of_failed_venue_calls_clears_after_one_clean_tick_in_the_window(tmp_path, monkeypatch):
    a = DailyAccount(tmp_path, monkeypatch)
    a.clock.t = a.open2 + timedelta(minutes=SEND, seconds=67)  # 15:50:07 ET on DAY2
    assert a.eng._in_send_window()
    _errors(a.eng, BrokerError(0, "giving up"), BrokerError(401, "x"), TimeoutError("read"))
    assert a.eng.kill == "engine_errors"
    (h,) = [e for e in _events(a, "halt") if e["kind"] == "engine_errors"]
    assert h["read_failures_only"] is True
    a.eng.on_tick_ok()
    assert a.eng.kill is None
    (c,) = _events(a, "halt_cleared")
    assert c["clean_ticks"] == core.READ_ERRORS_CLEAN_TICKS == 1 and "broker" in c["why"]


def test_outside_the_window_the_same_halt_keeps_the_five_clean_ticks(tmp_path, monkeypatch):
    a = DailyAccount(tmp_path, monkeypatch)
    a.clock.t = a.open2 + timedelta(minutes=60)  # 10:31 ET
    assert not a.eng._in_send_window()
    _errors(a.eng, *(BrokerError(0, "x"),) * 3)
    for _ in range(core.CLEAN_TICKS_TO_CLEAR - 1):
        a.eng.on_tick_ok()
    assert a.eng.kill == "engine_errors"
    a.eng.on_tick_ok()
    assert a.eng.kill is None


def test_a_full_outage_is_no_clock_fallback(tmp_path, monkeypatch):
    """The clock and the account both fail (the host's network or the whole venue is down): the tick raises the
    clock's error as before and three such ticks set `engine_errors`."""
    a = _decided(tmp_path, monkeypatch)
    clock_down(a, 0)

    def account():
        raise ConnectionError("network down")

    a.broker.open_orders = account
    errors = a.ticks(a.open2, SEND, SEND + 3, catch=True)
    assert len(errors) == 3 and all(isinstance(e, BrokerError) for e in errors)
    assert a.md_orders() == [] and a.eng.kill == "engine_errors" and a.eng.clock_local is None


@pytest.mark.parametrize("errs", [
    (RuntimeError("bug"), RuntimeError("bug"), RuntimeError("bug")),
    (BrokerError(0, "x"), RuntimeError("bug"), BrokerError(0, "x")),
])
def test_any_other_error_in_the_streak_keeps_the_five_clean_ticks(tmp_path, monkeypatch, errs):
    a = DailyAccount(tmp_path, monkeypatch)
    _errors(a.eng, *errs)
    assert a.eng.kill == "engine_errors"
    for _ in range(core.CLEAN_TICKS_TO_CLEAR - 1):
        a.eng.on_tick_ok()
    assert a.eng.kill == "engine_errors"
    a.eng.on_tick_ok()
    assert a.eng.kill is None


def test_a_bug_after_a_read_only_halt_takes_its_fast_recovery_away(tmp_path, monkeypatch):
    a = DailyAccount(tmp_path, monkeypatch)
    a.clock.t = a.open2 + timedelta(minutes=SEND, seconds=67)
    _errors(a.eng, *(BrokerError(0, "x"),) * 3)
    a.eng.on_tick_error(RuntimeError("bug"))
    a.eng.on_tick_ok()
    assert a.eng.kill == "engine_errors"


def test_read_failure():
    assert core.read_failure(BrokerError(401, "x")) and core.read_failure(TimeoutError()) \
        and core.read_failure(ConnectionResetError())
    assert not core.read_failure(RuntimeError()) and not core.read_failure(KeyError("x"))


# ---------------------------------------------------------------- the DST world (the live process's book loop)
def test_dst_the_clock_endpoint_down_through_the_send_window_due_orders_still_go(monkeypatch):
    """The audit's scenario in the DST world: the broker's clock answers 401 from 15:45 to 16:05 ET on D2 (sell B,
    buy C due at 15:50). Both orders go out at 15:50, no tick fails, no halt is set."""
    import world
    from scenarios import quiet
    from world import D1, D2, NY, World, et

    from kaibot.engine.core import Engine
    from kaibot.risk.profiles import load_profiles

    none = {level: [] for level in load_profiles()}
    monkeypatch.setattr(world, "Engine", lambda *a, **k: Engine(*a, intraday=False, strategies=none, **k))
    w = World(quiet({D1: ("B",), D2: ("C",)}))
    real, failed = w.sim.clock, []

    def clock():
        if et(D2, "15:45") <= w.clock() < et(D2, "16:05"):
            failed.append(w.clock())
            raise BrokerError(401, "<html>401 Authorization Required</html>", "Alpaca 401")
        return real()

    w.broker.clock = clock
    res = w.run()
    assert res.ok, res.report()
    assert failed and res.stats["tick_errors"] == 0
    sent = [o for o in w.sim.orders.values() if f"-{D2.replace('-', '')}-" in str(o.get("client_order_id"))]
    assert {(o["symbol"], o["side"]) for o in sent} == {("B", "sell"), ("C", "buy")}, sent
    assert {datetime.fromisoformat(o["submitted_at"]).astimezone(NY).strftime("%H:%M") for o in sent} == {"15:50"}
    halts = [r for r in w.replica.tables.get("event", []) if r.get("type") == "halt"]
    assert not [h for h in halts if h["payload"]["kind"] == "engine_errors"]
