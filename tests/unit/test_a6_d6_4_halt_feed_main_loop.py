"""#1525 (audit 6, D6-4), the engine half: the main loop reads the trade-halt feed on every pass (not only when a
send pass has orders), writes its health events (`halt_feed_unknown` once per session after 10 minutes unknown
inside the window, `halt_feed_ok` on recovery) the way it writes the news poller's, and the heartbeat carries the
feed's `halts` block. The data half (HaltFeed.poll/status/take_events) is tests/unit/test_halt_feed_health_d6_4.py.
Recorded-style bodies only; no network."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from fakes import FakeStore
from test_halt_feed_health_d6_4 import feed_body

from kaibot.engine import __main__ as M
from kaibot.engine import event_names as en
from kaibot.ingest import trade_halts as th

ET = ZoneInfo("America/New_York")
DAY = date(2026, 12, 14)


def et(h: int, m: int, s: int = 0, d: date = DAY) -> datetime:
    return datetime(d.year, d.month, d.day, h, m, s, tzinfo=ET)


class Eng:
    """The parts of the engine the halt step reads: its clock, its store, its run id and the feed."""

    def __init__(self, feed, t: datetime):
        self.store = FakeStore()
        self.halt_feed = feed
        self.t = t

    def now(self) -> datetime:
        return self.t

    def _rid(self) -> int:
        return 7


def _world(t: datetime):
    state = {"down": False, "calls": 0}

    def fetch() -> bytes:
        state["calls"] += 1
        if state["down"]:
            raise OSError("blocked")
        return feed_body(["AAPL"], eng.t)

    eng = Eng(th.HaltFeed(fetch=fetch, alarm_after=timedelta(minutes=10)), t)
    return eng, state


def _events(eng) -> list[str]:
    return [r["type"] for r in eng.store.tables.get("event", [])]


def test_d6_4_a_pass_polls_the_feed_even_without_orders_and_the_heartbeat_carries_halts():
    eng, state = _world(et(10, 0))
    out = M.halt_feed_step(eng, {"state": "ok"})
    assert state["calls"] == 1  # read on a pass with no send at all
    assert out["state"] == "ok" and out["halts"]["state"] == "ok" and out["halts"]["known"] is True
    eng.t += timedelta(seconds=10)  # the next pass inside the minute: no second request (one a minute)
    M.halt_feed_step(eng, {"state": "ok"})
    assert state["calls"] == 1
    eng.t += timedelta(minutes=1)
    M.halt_feed_step(eng, {"state": "ok"})
    assert state["calls"] == 2
    assert _events(eng) == []


def test_d6_4_unknown_for_ten_minutes_writes_one_halt_feed_unknown_and_recovery_writes_halt_feed_ok():
    eng, state = _world(et(10, 0))
    state["down"] = True
    for _ in range(9):
        out = M.halt_feed_step(eng, {"state": "ok"})
        eng.t += timedelta(minutes=1)
    assert _events(eng) == [] and out["halts"]["state"] == "unknown"
    for _ in range(15):  # 10 minutes and beyond: one event for the session, never one a pass
        out = M.halt_feed_step(eng, {"state": "ok"})
        eng.t += timedelta(minutes=1)
    assert _events(eng) == ["halt_feed_unknown"]
    assert out["halts"]["state"] == "alarm"
    row = eng.store.tables["event"][0]
    assert row["run_id"] == 7 and row["payload"]["known"] is False and row["payload"]["unknown_minutes"] >= 10
    state["down"] = False
    out = M.halt_feed_step(eng, {"state": "ok"})
    assert _events(eng) == ["halt_feed_unknown", "halt_feed_ok"]
    assert out["halts"]["state"] == "ok"


def test_d6_4_outside_the_window_nothing_is_read_and_the_block_says_idle():
    eng, state = _world(et(8, 0))
    out = M.halt_feed_step(eng, {"state": "market_closed"})
    assert state["calls"] == 0 and out["halts"]["state"] == "idle" and _events(eng) == []


def test_d6_4_no_feed_or_a_failing_feed_changes_nothing_and_never_raises():
    class NoFeed:
        halt_feed = None

    assert M.halt_feed_step(NoFeed(), {"state": "ok"}) == {"state": "ok"}

    class Broken:
        def poll(self, now):
            raise RuntimeError("boom")

        def take_events(self):
            return []

    eng = Eng(Broken(), et(10, 0))
    assert M.halt_feed_step(eng, {"state": "ok"}) == {"state": "ok"}
    assert M.halt_feed_step(eng, "not a dict") == "not a dict"


def test_d6_4_the_engine_exposes_the_daily_paths_feed():
    feed = th.HaltFeed(fetch=lambda: b"")

    class Daily:
        halts = feed

    class E:
        daily = Daily()

    assert M.halt_feed_of(E()) is feed

    class Off:
        daily = None

    assert M.halt_feed_of(Off()) is None


def test_d6_4_the_two_events_are_registered_health_events():
    assert en.severity("halt_feed_unknown") == "warn" and en.severity("halt_feed_ok") == "info"
    assert {"halt_feed_unknown", "halt_feed_ok"} <= set(en.HEALTH_NAMES)
