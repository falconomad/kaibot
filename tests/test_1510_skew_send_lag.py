"""#1510 (nightly soak 18-21 Dec, seed 966754654, invariant 11): a minute lived while this machine's clock ran fast
(a skew: no new order) was marked done, and the first pass after the clock was set read the same minute again
(`done_m`): it did nothing, so the send went out one pass late. At the window's last pass the decision would not
have gone out that session at all. The minute's sync and send steps now run again once the clocks agree, once;
the minute's other work is not lived twice. Both loops: the live process's (engine/book_loop.py) and the retired
intraday one (engine/intraday_legacy.py)."""

from __future__ import annotations

import pytest
import test_failsafe_drills
from test_clock_offset import Host
from test_clock_skew import _decided, _events
from test_live_daily_engine import SEND

from kaibot.engine.core import Engine
from kaibot.risk.profiles import load_profiles


@pytest.fixture(params=["book_loop", "intraday_legacy"])
def loop(request, monkeypatch):
    if request.param == "book_loop":  # the live process's engine: Engine(..., intraday=False)
        none = {level: [] for level in load_profiles()}
        monkeypatch.setattr(test_failsafe_drills, "Engine",
                            lambda *a, **k: Engine(*a, intraday=False, strategies=none, **k))
    return request.param


def test_the_send_goes_out_at_the_first_pass_after_a_fast_clock_is_set(tmp_path, monkeypatch, loop):
    a = _decided(tmp_path, monkeypatch)
    assert a.eng.intraday is (loop == "intraday_legacy")
    host = Host(a)
    a.ticks(a.open2, SEND - 3, SEND - 1)  # agreeing reads
    host.fast = 60.0  # this machine's clock a minute fast: a skew (a fast clock is never corrected)
    a.ticks(a.open2, SEND - 1, SEND)  # 15:49:07 by the broker, 15:50:07 on this machine: inside the window
    assert a.eng.clock_skew is not None and a.md_orders() == [], "no order while the clocks disagree"
    done = a.eng.day.done_m
    host.fast = 0.0  # the clock is set: this pass reads the minute the skewed pass completed
    a.ticks(a.open2, SEND, SEND + 1)
    assert a.eng.day.done_m == done, "the same minute by the engine's clock"
    assert a.eng.clock_skew is None
    assert len(a.md_orders()) == 1, "the send goes out at the first pass the clocks agree, not a pass later"
    assert [e["state"] for e in _events(a)] == ["skewed", "ok"]
    a.ticks(a.open2, SEND + 1, 389)
    assert len(a.md_orders()) == 1, "sent once"


def test_a_minute_done_without_a_skew_is_still_never_run_twice(tmp_path, monkeypatch, loop):
    """The guard stays for every other pass: a minute completed with the clocks agreeing is not run again."""
    a = _decided(tmp_path, monkeypatch)
    calls = []
    real = a.eng._md_send_steps
    a.eng._md_send_steps = lambda d, sync=False: (calls.append(sync), real(d, sync=sync))[1]
    a.ticks(a.open2, SEND, SEND + 1)
    n = len(calls)
    assert n >= 1
    a.eng.tick()  # the same minute again (the clock did not move)
    assert len(calls) == n
    assert len(a.md_orders()) == 1
