"""PR #2148's second-person check: what "Flatten and stop" does while a corporate action of its run cannot be looked
at or booked. Written before the fix. The owner's stop was lost when a booking raised (the command closed with an error,
the run went on), waited for ever while Alpaca's record stayed unreadable, and left a spin-off's shares at the venue
when the ledger was flat. Now it waits one full session at the most, says why once, and then ends
with a critical alarm."""

from __future__ import annotations

from zoneinfo import ZoneInfo

import pytest
from scenarios import quiet
from world import D1, D2, D3, Outage, World, et

from kaibot.broker.faulty import Forced
from kaibot.engine import core

FOR_EVER = "2099-01-01"


def _world(fault, param, at="09:27", plan=None, **kw):
    return World(quiet(plan or {D1: ("B",)}, flatten=et(D2, at), book_loop=True,
                       forced=(Forced(fault, f"B|{D2}", param),), **kw))


def _record_down(monkeypatch, until, since="00:00", day=D2):
    real = World.recent_actions

    def recent_actions(self, today, symbols):
        if et(day, since) <= self.clock() < until:
            raise RuntimeError("data api down")
        return real(self, today, symbols)

    monkeypatch.setattr(World, "recent_actions", recent_actions)


def _events(w, kind):
    return [e["payload"] for e in w.replica.tables.get("event", []) if e["type"] == kind]


@pytest.fixture
def ended_at(monkeypatch):
    """The New York times at which a run ended without the check."""
    at, real = [], getattr(core.Engine, "_say_ended_unchecked", None)

    def say(self, *a):
        at.append(self.now().astimezone(ZoneInfo("America/New_York")).strftime("%Y-%m-%d %H:%M"))
        return real(self, *a)

    monkeypatch.setattr(core.Engine, "_say_ended_unchecked", say, raising=False)
    return at


def _record_waits(w):
    return [p["state"] for p in _events(w, "command_waiting") if p.get("state")]


def _ended(w):
    (run,) = w.replica.tables["run"]
    (cmd,) = [c for c in w.replica.tables["command"] if c["kind"] == "flatten_and_stop"]
    assert run["status"] == "stopped" and cmd["applied_at"] is not None and "error" not in (cmd["payload"] or {})
    return str(run["ended_on"])


def test_1_a_booking_that_raises_keeps_the_owners_stop_and_is_tried_again(monkeypatch):
    real, calls = core.Engine._book_cash_merger, []

    def once(self, *a, **k):
        calls.append(self.now())
        if len(calls) == 1:
            raise OSError("one bad read")
        return real(self, *a, **k)

    monkeypatch.setattr(core.Engine, "_book_cash_merger", once)
    w = _world("ca_merger", 1.05)
    res = w.run()
    assert len(calls) == 2, res.report()
    assert res.ok and _ended(w) == D2, res.report()
    assert _record_waits(w) == ["booking_failed"] and not _events(w, "command_rejected")
    assert len(_events(w, "cash_merger_booked")) == 1 and not _events(w, "run_ended_unchecked")


def test_2_a_record_unreadable_for_good_ends_the_run_after_one_full_session_with_an_alarm(monkeypatch, ended_at):
    _record_down(monkeypatch, et(FOR_EVER, "00:00"))
    w = _world("ca_merger", 1.05)
    w.run()
    assert _ended(w) == D3 and f"{D3} 09:30" < ended_at[0] < f"{D3} 09:45"  # it waited from 09:31 on D2
    assert _record_waits(w) == ["record_unread"]
    (alarm,) = _events(w, "run_ended_unchecked")
    assert alarm["ledger_shares"].keys() == {"B"} and "differ from the broker" in alarm["action"]
    assert len(_events(w, "corporate_actions_error")) <= 2  # once a day and step, not every five minutes


def test_2_the_real_reason_after_another_wait_and_the_limit_goes_on_over_a_restart(monkeypatch, ended_at):
    """The command already waits for a sale (C) when the record becomes what it waits for: the event says so. The
    process dies in between: the limit does not start again, and nothing is said twice."""
    _record_down(monkeypatch, et(FOR_EVER, "00:00"))
    w = _world("ca_merger", 1.05, at="10:00", plan={D1: ("B", "C")}, outages=(Outage(et(D2, "13:00"), 5, kill=True),))
    w.run()
    assert _ended(w) == D3 and f"{D3} 10:00" < ended_at[0] < f"{D3} 11:00"
    assert [p.get("state") for p in _events(w, "command_waiting")] == [None, "record_unread"]
    assert len(_events(w, "run_ended_unchecked")) == 1


def test_3_a_spin_off_unread_until_the_parent_is_sold_is_adopted_and_sold_before_the_end(monkeypatch):
    _record_down(monkeypatch, et(D2, "15:00"))
    w = _world("ca_spinoff", 0.5, at="10:00")
    res = w.run()
    assert _events(w, "spin_off_adopted") and _record_waits(w) == ["record_unread"], res.report()
    # the new shares are sold as soon as the record is back, hours after the parent: nothing else may be wrong
    assert all(v.startswith("invariant 14b") for v in res.violations), res.report()
    assert _ended(w) == D2 and not w.broker.sim.pos, res.report()


def test_4_a_mergers_shares_not_credited_yet_are_waited_for_and_sold(monkeypatch):
    real = core.Engine._adopt_actions

    class Late:
        def __init__(self, broker):
            self._b = broker

        def __getattr__(self, k):
            return getattr(self._b, k)

        def positions(self):
            return {s: p for s, p in self._b.positions().items() if s != "BQ"}

    def adopt(self, b, today):
        if self.now() >= et(D2, "11:00"):
            return real(self, b, today)
        broker, self.broker = self.broker, Late(self.broker)
        try:
            return real(self, b, today)
        finally:
            self.broker = broker

    monkeypatch.setattr(core.Engine, "_adopt_actions", adopt)
    w = _world("ca_stock_merger", "BQ:0.35")
    res = w.run()
    assert _record_waits(w) == ["shares_due"], res.report()
    assert res.ok and _ended(w) == D2 and not w.broker.sim.pos, res.report()


def test_a_run_that_never_held_anything_ends_at_once(monkeypatch):
    _record_down(monkeypatch, et(FOR_EVER, "00:00"), day=D1)
    w = _world("ca_merger", 1.05, plan={D1: ()})
    res = w.run()
    assert res.ok and _ended(w) == D2 and not _events(w, "command_waiting"), res.report()
