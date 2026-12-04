"""#994 (found by audit 3 T-11, #867): a Mac clock stepped back and left slow. The engine compares its clock with the
broker's at every tick (M9 1.10, tests/test_clock_skew.py) and keeps the broker's time less the monotonic clock. When
this machine's clock falls behind the broker's while the broker's kept pace with the monotonic clock since the last
read, it is this machine's clock that moved: the engine keeps time by the broker's clock (`Engine.now`,
`clock_offset`) and the send window and the official close are met. Everything else stays a skew with no new order:
no earlier read to compare with, a broker clock that moved against the monotonic one, a fast clock (it may be a
sleep), an offset beyond CLOCK_CORRECT_MAX_S."""

from __future__ import annotations

from datetime import timedelta

import pytest
from test_clock_skew import _decided, _events
from test_live_daily_engine import SEND, DailyAccount

from kaibot.engine.core import CLOCK_CORRECT_MAX_S


class Host:
    """This machine's wall clock: the true time (the test's clock, which the broker and the data follow) plus
    `fast` seconds (negative: slow). The monotonic clock follows the true time unless `asleep` (seconds it missed)."""

    def __init__(self, a: DailyAccount):
        self.a, self.fast, self.asleep = a, 0.0, 0.0
        a.eng.now = self
        a.eng.monotonic = lambda: a.clock.t.timestamp() - self.asleep

    def __call__(self):
        return self.a.clock.t + timedelta(seconds=self.fast)


def _sends(a: DailyAccount) -> list:
    return [(o["client_order_id"], o["side"]) for o in a.md_orders()]


def test_a_clock_stepped_back_and_left_slow_sends_in_the_window_by_the_brokers_clock(tmp_path, monkeypatch):
    a = _decided(tmp_path, monkeypatch)
    host = Host(a)
    a.ticks(a.open2, SEND - 3, SEND - 1)  # agreeing reads: the monotonic clock's reference
    host.fast = -150.0  # NTP steps the Mac back 150 s and it stays there
    a.ticks(a.open2, SEND - 1, SEND + 1)
    assert a.eng.clock_skew is None and a.eng.clock_offset["seconds"] == pytest.approx(-150.0)
    assert a.eng.now() == a.clock.t, "the engine keeps the broker's time"
    assert len(a.md_orders()) == 1, "sent at 15:50 by the broker's clock (15:47:37 on this machine's)"
    assert a.eng.entry_block() is None
    (ev,) = _events(a)
    assert ev["state"] == "ok" and ev["corrected_s"] == pytest.approx(-150.0) and "broker" in ev["action"]
    a.ticks(a.open2, SEND + 1, 389)
    assert len(a.md_orders()) == 1, "sent once"
    assert len(_events(a)) == 1, "one event for the whole correction"


def test_a_step_back_inside_the_window_after_the_send_sends_nothing_again(tmp_path, monkeypatch):
    """The engine lives no minute twice: its clock stays the broker's, so the window's passes are not repeated."""
    a = _decided(tmp_path, monkeypatch)
    host = Host(a)
    a.ticks(a.open2, SEND, SEND + 2)
    sent = _sends(a)
    assert len(sent) == 1
    host.fast = -150.0
    a.ticks(a.open2, SEND + 2, 389)
    assert _sends(a) == sent
    assert [o["status"] for o in a.md_orders()] == ["filled"]


def test_the_correction_ends_when_this_machines_clock_is_set(tmp_path, monkeypatch):
    a = _decided(tmp_path, monkeypatch)
    host = Host(a)
    a.ticks(a.open2, SEND - 3, SEND - 2)
    host.fast = -150.0
    a.ticks(a.open2, SEND - 2, SEND - 1)
    assert a.eng.clock_offset is not None
    host.fast = -3.0  # within five seconds, but a correction under way goes on to within one
    a.ticks(a.open2, SEND - 1, SEND)
    assert a.eng.clock_offset["seconds"] == pytest.approx(-3.0)
    host.fast = 0.0
    a.ticks(a.open2, SEND, SEND + 1)
    assert a.eng.clock_offset is None and a.eng.clock_skew is None and a.eng.now() == a.clock.t
    assert [e["state"] for e in _events(a)] == ["ok", "ok"] and "corrected_s" not in _events(a)[1]
    assert len(a.md_orders()) == 1


def test_a_clock_already_slow_at_the_start_is_a_skew(tmp_path, monkeypatch):
    """No read before it to tell which clock moved: no new order, as before (M9 1.10)."""
    a = _decided(tmp_path, monkeypatch)
    a.eng._venue_mono = None  # a new process: nothing read yet
    host = Host(a)
    host.fast = -150.0
    a.ticks(a.open2, SEND, SEND + 3)
    assert a.md_orders() == [] and a.eng.clock_offset is None
    (ev,) = _events(a)
    assert ev["state"] == "skewed" and ev["seconds"] == pytest.approx(-150.0) and "no earlier read" in ev["monotonic"]
    assert "clock" in a.eng.entry_block()


def test_a_broker_clock_that_moved_against_the_monotonic_one_is_a_skew(tmp_path, monkeypatch):
    """This machine's clock and the monotonic one agree; the broker's jumps 150 s ahead: it is the broker's that
    moved, and nothing is corrected by it."""
    from test_clock_skew import skewed

    a = _decided(tmp_path, monkeypatch)
    Host(a)
    a.ticks(a.open2, SEND - 2, SEND)
    skewed(a, 150.0)
    a.ticks(a.open2, SEND, SEND + 3)
    assert a.md_orders() == [] and a.eng.clock_offset is None
    (ev,) = _events(a)
    assert ev["state"] == "skewed" and "moved +150.0 s" in ev["monotonic"]


def test_a_fast_clock_is_not_corrected(tmp_path, monkeypatch):
    """A wall clock ahead of the monotonic one may be a Mac that slept (its monotonic clock stops then): a fast clock
    stays a skew, and nothing goes out early."""
    a = _decided(tmp_path, monkeypatch)
    host = Host(a)
    a.ticks(a.open2, SEND - 4, SEND - 3)
    host.fast = 150.0  # 15:48:37 by the broker is 15:51:07 on this machine
    a.ticks(a.open2, SEND - 3, SEND)
    assert a.md_orders() == [] and a.eng.clock_offset is None
    (ev,) = _events(a)
    assert ev["state"] == "skewed" and "only a slow clock" in ev["monotonic"]


def test_a_clock_too_far_behind_is_a_skew(tmp_path, monkeypatch):
    a = _decided(tmp_path, monkeypatch)
    host = Host(a)
    a.ticks(a.open2, SEND - 2, SEND)
    host.fast = -(CLOCK_CORRECT_MAX_S + 60)
    a.ticks(a.open2, SEND, SEND + 3)
    assert a.md_orders() == [] and a.eng.clock_offset is None
    (ev,) = _events(a)
    assert ev["state"] == "skewed" and "beyond the 900 s correction" in ev["monotonic"]


def test_a_sleep_during_a_correction_stops_new_orders_and_keeps_the_engines_time(tmp_path, monkeypatch):
    """The Mac sleeps while its clock is corrected: the broker's clock no longer matches the monotonic one, so it is
    a skew (no new order) and the engine's clock keeps the last offset (it does not step back 150 s)."""
    a = _decided(tmp_path, monkeypatch)
    host = Host(a)
    a.ticks(a.open2, SEND - 4, SEND - 3)
    host.fast = -150.0
    a.ticks(a.open2, SEND - 3, SEND - 2)
    host.asleep = 120.0  # two minutes the monotonic clock did not count
    a.ticks(a.open2, SEND - 2, SEND + 2)
    assert a.md_orders() == [] and a.eng.clock_skew["state"] == "skewed"
    assert a.eng.clock_offset["seconds"] == pytest.approx(-150.0) and a.eng.now() == a.clock.t
    assert [e["state"] for e in _events(a)] == ["ok", "skewed"]


def test_an_unreadable_broker_clock_during_a_correction_keeps_the_offset_and_sends_nothing(tmp_path, monkeypatch):
    from test_clock_skew import skewed

    a = _decided(tmp_path, monkeypatch)
    host = Host(a)
    a.ticks(a.open2, SEND - 3, SEND - 2)
    host.fast = -150.0
    a.ticks(a.open2, SEND - 2, SEND - 1)
    skewed(a, None)
    a.eng.monotonic = lambda: a.clock.t.timestamp()  # (skewed sets its own, the same)
    a.eng.now = host
    a.ticks(a.open2, SEND - 1, SEND + 2)
    assert a.md_orders() == [] and a.eng.clock_skew["state"] == "unreadable"
    assert a.eng.clock_offset["seconds"] == pytest.approx(-150.0) and a.eng.now() == a.clock.t


def test_now_is_this_machines_clock_less_the_offset_and_setting_it_sets_this_machines_clock(tmp_path, monkeypatch):
    a = DailyAccount(tmp_path, monkeypatch)
    captured = a.eng.now  # what the daily path and the order manager hold (engine/live_daily.for_engine)
    t = a.clock.t
    a.eng.now = lambda: t
    assert captured() == t and a.eng._host_now() == t
    a.eng.clock_offset = {"seconds": -150.0}
    assert captured() == t + timedelta(seconds=150) == a.eng.now()
    assert a.eng._host_now() == t
