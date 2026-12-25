"""Audit 6, E36-4 (#1541): the watchdog goes on with the local NYSE calendar when the broker's clock cannot be read.

Before, every poll began with `broker.clock()` and had no fallback: a clock that raised (bursts of 401s or timeouts on
/v2/clock, the case audit 4 recorded) ended the poll before the heartbeat check, the entry cancels, the stop check and
the close-minus-5 pass, and the watchdog wrote no heartbeat of its own either. The engine got a local-calendar fallback
for the same fault (audit 4 E-3, core.Engine._local_clock); now the watchdog has one too: open or closed and today's
close from engine/live_daily.local_hours, and its heartbeat says the clock came from the local table.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from kaibot.engine import failsafe
from kaibot.engine.watchdog import Watchdog

TUE_1000 = datetime(2026, 12, 15, 15, 0, tzinfo=UTC)  # Tuesday 10:00 ET, a regular session
TUE_1556 = datetime(2026, 12, 15, 20, 56, 10, tzinfo=UTC)  # 15:56 ET, inside the close-minus-5 window
SAT_1200 = datetime(2026, 12, 19, 17, 0, tzinfo=UTC)  # Saturday


class Broker:
    def __init__(self):
        self.canceled, self.closed = [], []

    def clock(self):
        raise RuntimeError("401 from /v2/clock")

    def positions(self):
        return {"A": {"qty": "5", "current_price": "100"}}

    def open_orders(self):
        return [{"id": "b1", "symbol": "B", "side": "buy", "type": "market", "qty": "3", "filled_qty": "0",
                 "status": "new", "client_order_id": "kb7-trend_momentum-B-20261215-target-1"}]

    def calendar(self, d):
        raise RuntimeError("401 from /v2/calendar")

    def order_by_client_id(self, c):
        return None

    def activities(self, after=None, types=()):
        return []

    def cancel_order(self, oid):
        self.canceled.append(oid)

    def close_position(self, sym):
        self.closed.append(sym)
        return {"id": f"c-{sym}"}

    def submit(self, req):
        return {"id": "x"}


class Store:
    def __init__(self, ts):
        self.ts, self.beats, self.events = ts, [], []

    def select(self, t, p):
        return [{"ts": self.ts}]

    def heartbeat(self, process, detail):
        self.beats.append((process, detail))

    def event(self, k, d):
        self.events.append(k)

    def insert(self, *a, **k):
        pass


def _dog(now, store):
    return Watchdog(Broker(), store, now=lambda: now, book=lambda: failsafe.BookView([], "journal", 7))


def test_e36_4_an_unreadable_clock_still_cancels_the_entries_of_a_silent_engine():
    st = Store("2026-12-15T14:50:00+00:00")  # 10 minutes old
    w = _dog(TUE_1000, st)
    out = w.step()
    assert out["state"] == "engine_stale" and w.broker.canceled == ["b1"]
    assert st.beats and st.beats[-1][1]["clock"] == "local"
    assert "401" in st.beats[-1][1]["clock_error"]


def test_e36_4_an_unreadable_clock_still_runs_the_close_minus_5_pass():
    st = Store("2026-12-15T20:40:00+00:00")
    w = _dog(TUE_1556, st)
    out = w.step()
    assert out["state"] == "engine_stale" and "watchdog_flatten" in st.events
    assert out["closed"] == ["A"] or out.get("unexplained") == {"A": 5.0}  # the pass ran (what it sells: E36-7)


def test_e36_4_an_unreadable_clock_on_a_weekend_is_market_closed_and_the_watchdog_still_beats():
    st = Store("2026-12-18T21:00:00+00:00")
    w = _dog(SAT_1200, st)
    assert w.step() == {"state": "market_closed", "clock": "local"}
    assert st.beats[-1][1]["state"] == "waiting" and st.beats[-1][1]["clock"] == "local"
    assert w.broker.canceled == []


def test_e36_4_a_fresh_engine_with_an_unreadable_clock_is_left_alone():
    st = Store("2026-12-15T14:59:50+00:00")
    w = _dog(TUE_1000, st)
    assert w.step()["state"] == "ok" and w.broker.canceled == []


def test_e36_4_outside_the_local_calendar_the_error_is_raised_after_a_beat(monkeypatch):
    from kaibot.engine import live_daily, session_hours

    for module in (session_hours, live_daily):  # its own calls, and the name the watchdog imports
        monkeypatch.setattr(module, "local_session", lambda day: None)
    st = Store("2026-12-15T14:50:00+00:00")
    with pytest.raises(RuntimeError, match="401"):
        _dog(TUE_1000, st).step()
    assert st.beats and "401" in st.beats[-1][1]["clock_error"]
