"""Audit 6 O6-7 (#1555) and E36-9 (#1592): the Mac's stall alarm (scripts/healthcheck.py Monitor) was blind after a
tick in the send window (session minutes 380-387, 15:50-15:57 ET) and in minutes 200-209, and kept sending success
pings while the engine process was alive but not ticking. Now the session's real close (local NYSE calendar) decides
which silence is the close, and no success ping goes out while a session is open and no tick came for 10 minutes, or
while the engine's last pass raised."""

from __future__ import annotations

import importlib.util
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("kaibot_hc_o6_7", ROOT / "scripts" / "healthcheck.py")
hc = importlib.util.module_from_spec(_spec)
sys.modules["kaibot_hc_o6_7"] = hc
_spec.loader.exec_module(hc)
ET = ZoneInfo("America/New_York")
FULL = (2026, 12, 16)  # a Wednesday, a full session
EARLY = (2026, 11, 27)  # the day after Thanksgiving: 13:00 close


def at(day, hh, mm, ss=7):
    return datetime(*day, hh, mm, ss, tzinfo=ET).timestamp()


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


class Pings(list):
    def __call__(self, kind, body=""):
        self.append((kind, body))

    def kinds(self):
        return [k for k, _ in self]


def tick(minute):
    return f"2026-12-16 15:52:07,123 INFO tick {{'state': 'managing', 'minute': {minute}, 'halted': False}}\n"


def hang_after(day, minute, silence_min=15):
    """The engine logs a tick for `minute` of `day`'s session, then nothing for `silence_min` minutes."""
    t0 = at(day, 9, 30) + minute * 60
    p, c = Pings(), Clock(t0 - 60)
    m = hc.Monitor(p, now=c)
    c.t = t0
    m.line(tick(minute))
    for _ in range(silence_min):
        c.t += 60
        m.periodic(True)
    return p


@pytest.mark.parametrize("minute", [380, 383, 386, 203, 205, 209, 100, 379])
def test_o6_7_a_hang_in_the_send_window_or_minutes_200_209_is_a_stall(minute):
    """The audit's repro: minute 100 or 379 paged; 380, 383, 386 or 203 sent a success ping and no /fail."""
    p = hang_after(FULL, minute)
    assert "fail" in p.kinds() and "stalled" in next(b for k, b in p if k == "fail"), p
    assert "success" not in p.kinds()[p.kinds().index("fail"):], p  # none once stalled


def test_o6_7_a_hang_at_15_52_pages_by_the_close():
    """Minute 382 (15:52): paged from 15:59 (close minus 1 minute), not 10 minutes later."""
    p, c = Pings(), Clock(at(FULL, 15, 52))
    m = hc.Monitor(p, now=c)
    m.line(tick(382))
    c.t = at(FULL, 15, 58, 30)
    m.periodic(True)
    assert "fail" not in p.kinds()
    c.t = at(FULL, 15, 59, 1)
    m.periodic(True)
    assert p.kinds()[-1] == "fail"


@pytest.mark.parametrize(("day", "minute"), [(FULL, 388), (FULL, 389), (EARLY, 208), (EARLY, 209)])
def test_o6_7_silence_after_the_last_ticks_is_the_close(day, minute):
    p = hang_after(day, minute, silence_min=60)
    assert "fail" not in p.kinds() and "success" in p.kinds(), p


def test_o6_7_on_an_early_close_minute_203_is_a_stall_too():
    assert "fail" in hang_after(EARLY, 203).kinds()


def test_o6_7_a_short_gap_is_no_stall():
    """A slow tick (a send-window pass with many orders) is not paged under 5 minutes of silence."""
    assert "fail" not in hang_after(FULL, 386, silence_min=4).kinds()


def test_o6_7_without_the_calendar_the_send_window_is_still_watched(monkeypatch):
    monkeypatch.setattr(hc, "_CAL", [None])
    assert "fail" in hang_after(FULL, 383).kinds()
    assert "fail" not in hang_after(FULL, 388, silence_min=60).kinds()


def test_o6_7_the_local_calendar_loads():
    cal = hc.calendar()
    assert cal is not None and cal.early_close(date(*EARLY)) and not cal.is_session(date(2026, 12, 25))


def test_e36_9_no_success_ping_while_the_engine_ticks_nothing_in_a_session():
    """The process lives but has logged no tick for 10 minutes of an open session (none since this watcher
    started): no success ping, so the check turns red by itself. After the close, alive is enough."""
    p, c = Pings(), Clock(at(FULL, 11, 0))
    m = hc.Monitor(p, now=c)
    for _ in range(30):
        c.t += 60
        m.periodic(True)
    assert p.kinds() == ["success"], p  # at minute 5; from minute 10 on, none
    p2, c2 = Pings(), Clock(at(FULL, 17, 0))
    m2 = hc.Monitor(p2, now=c2)
    for _ in range(30):
        c2.t += 60
        m2.periodic(True)
    assert p2.kinds().count("success") == 6


def test_e36_9_no_success_ping_while_every_pass_raises():
    p, c = Pings(), Clock(at(FULL, 11, 0))
    m = hc.Monitor(p, now=c)
    m.line(tick(90))
    for _ in range(12):
        c.t += 60
        m.line("2026-12-16 11:01:07,000 ERROR loop error (will retry)\n")
        m.periodic(True)
    assert "success" not in p.kinds(), p
    m.line(tick(103))
    c.t += 300
    m.periodic(True)
    assert p.kinds()[-1] == "success"
