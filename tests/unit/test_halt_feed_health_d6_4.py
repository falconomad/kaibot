"""#1525 (audit 6, D6-4): one unreadable symbol no longer makes the whole halt feed unknown, and an unknown feed
inside the window is reported (heartbeat `status()`, `halt_feed_unknown` / `halt_feed_ok` through `take_events()`).
Recorded-style bodies only; no network."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from kaibot.ingest import trade_halts as th

ET = ZoneInfo("America/New_York")
DAY = date(2026, 12, 14)


def et(h: int, m: int, s: int = 0, d: date = DAY) -> datetime:
    return datetime(d.year, d.month, d.day, h, m, s, tzinfo=ET)


def feed_body(symbols: list[str], pub: datetime, declared: bool = True) -> bytes:
    items = "".join(
        f"<item><title>{s}</title><ndaq:IssueSymbol>{s}</ndaq:IssueSymbol><ndaq:ReasonCode>LUDP</ndaq:ReasonCode>"
        f"<ndaq:HaltDate>12/14/2026</ndaq:HaltDate><ndaq:HaltTime>10:02:00</ndaq:HaltTime>"
        f"<ndaq:ResumptionDate></ndaq:ResumptionDate><ndaq:ResumptionTradeTime></ndaq:ResumptionTradeTime></item>"
        for s in symbols)
    n = f"<ndaq:numItems>{len(symbols)}</ndaq:numItems>" if declared else ""
    stamp = pub.astimezone(ZoneInfo("UTC")).strftime("%a, %d %b %Y %H:%M:%S GMT")
    return (f'<rss version="2.0" xmlns:ndaq="http://www.nasdaqtrader.com/"><channel><title>halts</title>'
            f"<pubDate>{stamp}</pubDate>{n}{items}</channel></rss>").encode()


@pytest.mark.parametrize("odd", ["BAC-L", "ABC+", "XYZ^", "GS$A", "ABCDEFGH"])
def test_d6_4_one_unreadable_symbol_is_skipped_and_counted_not_the_whole_feed(odd):
    now = et(15, 50)
    s = th.status_from_body(feed_body([odd, "AAPL"], now), now)
    assert s.known, s.why
    assert s.halted("AAPL") is True and s.halted("MSFT") is False
    assert s.skipped == 1 and s.skipped_symbols == (odd,)


def test_d6_4_readable_class_symbols_are_not_skipped():
    now = et(15, 50)
    s = th.status_from_body(feed_body(["SOAR.WS", "BRK B", "ALL PRB", "AAPL"], now), now)
    assert s.known and s.skipped == 0 and {"BRK.B", "SOAR.WS", "AAPL"} <= s.symbols


def test_d6_4_mostly_unreadable_symbols_look_like_a_layout_change_and_stay_unknown():
    now = et(15, 50)
    s = th.status_from_body(feed_body(["A-A", "B-B", "C-C", "D-D", "E-E", "AAPL"], now), now)
    assert not s.known and "layout" in s.why and s.halted("AAPL") is None


class Fetch:
    def __init__(self, make):
        self.make = make
        self.calls = 0

    def __call__(self) -> bytes:
        self.calls += 1
        return self.make()


def _feed(state: dict) -> th.HaltFeed:
    def make() -> bytes:
        if state["down"]:
            raise OSError("blocked")
        return feed_body(["AAPL"], state["now"])
    return th.HaltFeed(fetch=Fetch(make), alarm_after=timedelta(minutes=10))


def test_d6_4_unknown_all_session_raises_one_event_and_a_heartbeat_state():
    state = {"down": True, "now": et(9, 25)}
    feed = _feed(state)
    assert feed.status(et(9, 0))["state"] == "idle"
    kinds = []
    for minute in range(0, 60):  # 09:25 .. 10:24, unknown throughout
        state["now"] = et(9, 25) + timedelta(minutes=minute)
        st = feed.poll(state["now"])
        kinds += [k for k, _ in feed.take_events()]
        if minute < 10:
            assert st["state"] == "unknown"
    assert kinds == ["halt_feed_unknown"]  # once per session, not every minute
    st = feed.status(state["now"])
    assert st["state"] == "alarm" and st["known"] is False and "feed not read" in st["why"]
    assert st["unknown_since"].startswith("2026-12-14T14:25") and st["unknown_minutes"] >= 59


def test_d6_4_recovery_writes_halt_feed_ok_and_the_next_session_can_alarm_again():
    state = {"down": True, "now": et(9, 25)}
    feed = _feed(state)
    for minute in range(0, 12):
        state["now"] = et(9, 25) + timedelta(minutes=minute)
        feed.poll(state["now"])
    events = feed.take_events()
    assert [k for k, _ in events] == ["halt_feed_unknown"]
    assert events[0][1]["unknown_minutes"] >= 10 and events[0][1]["known"] is False
    state["down"], state["now"] = False, et(9, 40)
    st = feed.poll(state["now"])
    assert st["state"] == "ok" and st["halted"] == 1
    assert [k for k, _ in feed.take_events()] == ["halt_feed_ok"]
    # the next session: down again -> a new event that day
    nxt = date(2026, 12, 15)
    state["down"] = True
    for minute in range(0, 12):
        state["now"] = et(9, 25, d=nxt) + timedelta(minutes=minute)
        feed.poll(state["now"])
    assert [k for k, _ in feed.take_events()] == ["halt_feed_unknown"]


def test_d6_4_a_short_outage_raises_nothing():
    state = {"down": True, "now": et(11, 0)}
    feed = _feed(state)
    for minute in range(0, 5):
        state["now"] = et(11, 0) + timedelta(minutes=minute)
        feed.poll(state["now"])
    state["down"] = False
    state["now"] = et(11, 6)
    feed.poll(state["now"])
    assert feed.take_events() == []


def test_d6_4_reads_outside_the_window_are_not_counted_as_unknown():
    state = {"down": True, "now": et(8, 0)}
    feed = _feed(state)
    for minute in range(0, 90):  # 08:00 .. 09:29: only 09:25..09:29 are inside the window
        state["now"] = et(8, 0) + timedelta(minutes=minute)
        feed.poll(state["now"])
    assert feed.take_events() == []
    assert feed.status(state["now"])["state"] == "unknown"


def test_d6_4_the_poisoned_feed_scenario_keeps_the_halt_check_on():
    """The audit's scenario: XYZ-A pauses at 10:02; at 15:50 a held stock is halted: it is seen as halted."""
    state = {"now": et(15, 50)}
    feed = th.HaltFeed(fetch=lambda: feed_body(["XYZ-A", "HELD"], state["now"]))
    s = feed.read(state["now"])
    assert s.known and s.halted("HELD") is True
    st = feed.status(state["now"])
    assert st["state"] == "ok" and st["skipped"] == 1 and st["skipped_symbols"] == ["XYZ-A"]
    assert feed.take_events() == []
