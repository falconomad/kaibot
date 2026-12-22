"""M38 B4 part 2 (#1908, decision 31 G5): the backup guard reads the main run's own switch. Written before the code.

Off only for a Custom run whose version in force at today's open has `net_watchdog` off, on the paper broker, and
whose profile the engine did not refuse. Anything else, an unread or unreadable profile included: the guard acts as
today. Off: it touches nothing at the broker, and still says once that the engine is silent."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from kaibot.engine import run_profile as rp
from kaibot.engine.config import PAPER_TRADING_URL
from kaibot.engine.watchdog import Watchdog

NOW = datetime(2026, 8, 4, 15, 0, tzinfo=UTC)
OPEN = datetime(2026, 8, 4, 13, 30, tzinfo=UTC)


class Broker:
    base = PAPER_TRADING_URL

    def __init__(self):
        self.calls = []

    def clock(self):
        return {"is_open": True, "next_close": "2026-08-04T20:00:00+00:00"}

    def calendar(self, day):
        return {"open": "09:30", "close": "16:00"}

    def open_orders(self):
        self.calls.append("open_orders")
        return [{"id": "1", "symbol": "A", "side": "buy", "status": "new", "client_order_id": "kb1-x-A",
                 "type": "market"}]

    def positions(self):
        self.calls.append("positions")
        return {}

    def cancel_order(self, oid):
        self.calls.append(f"cancel {oid}")


class Store:
    def __init__(self, nets=("net_watchdog",), kind="custom", start=None, fail=False, run=True, beat=NOW):
        self.events, self.halts, self.asked = [], [], []
        self.nets, self.kind, self.start, self.fail, self.run, self.beat = nets, kind, start, fail, run, beat

    def active_run(self):
        if self.fail:
            raise ConnectionError("down")
        return {"id": 3, "profile_id": 7} if self.run else {"id": 3, "profile_id": None}

    def rpc_public(self, fn, args):
        self.asked.append(args)
        return {"run_id": 3, "profile_id": 7, "kind": self.kind, "version": 2, "settings": {}, "effective": {},
                "nets_off": list(self.nets), "market_filter_off": False}

    def select(self, table, params):
        if table == "heartbeat":
            return [{"ts": self.beat.isoformat()}]
        if table == "event":
            return [{"id": 9, "payload": self.start}] if self.start else []
        return []

    def insert(self, table, row, returning=True):
        self.halts.append(row)

    def event(self, kind, detail, run_id=None):
        self.events.append((kind, detail))

    def upsert(self, *a, **k):
        pass

    def heartbeat(self, *a, **k):
        pass


def off(store, broker=None):
    return rp.main_run_net_off(store, "net_watchdog", broker or Broker(), NOW)


def test_off_only_for_the_custom_main_run_as_of_todays_open():
    s = Store()
    assert off(s) is True
    assert s.asked == [{"p_run": 3, "p_as_of": OPEN.isoformat()}]


@pytest.mark.parametrize("store", [Store(nets=()), Store(nets=("net_deadman",)), Store(kind="flexible"),
                                   Store(run=False), Store(fail=True), Store(kind="bold"),
                                   Store(start={"profile": {"version": 2}, "profile_refused": True})])
def test_anything_else_keeps_the_guard_on(store):
    assert off(store) is False


def test_a_refusal_of_an_older_version_does_not_count():
    assert off(Store(start={"profile": {"version": 1}, "profile_refused": True})) is True


def test_not_on_a_broker_that_is_not_proven_paper():
    b = Broker()
    b.base = "https://broker.example.invalid"
    assert off(Store(), b) is False


def _dog(store):
    b = Broker()
    return b, Watchdog(b, store, now=lambda: NOW, net_off=lambda: rp.main_run_net_off(store, "net_watchdog", b, NOW),
                       intraday=False)


def test_switched_off_it_touches_nothing_and_says_once_that_the_engine_is_silent():
    s = Store(beat=NOW - timedelta(minutes=5))
    b, w = _dog(s)
    assert w.step()["state"] == "engine_stale_net_off" and w.step()["state"] == "engine_stale_net_off"
    assert b.calls == [] and s.halts == []
    (e,) = s.events
    assert e[0] == "halt_skipped" and e[1]["net_off"] == "net_watchdog" and "300 s" in e[1]["reason"]
    s.beat = NOW
    assert w.step()["state"] == "ok" and s.events[-1][0] == "watchdog_recovered"


def test_switched_on_it_acts_as_before():
    s = Store(nets=(), beat=NOW - timedelta(minutes=5))
    b, w = _dog(s)
    assert w.step()["canceled"] == ["A"] and "cancel 1" in b.calls and len(s.halts) == 1


def test_a_switch_that_can_no_longer_be_read_puts_the_guard_back_on_with_its_halt():
    s = Store(beat=NOW - timedelta(minutes=5))
    b, w = _dog(s)
    w.step()
    s.fail = True
    assert w.step()["canceled"] == ["A"] and len(s.halts) == 1


def test_the_switch_is_not_asked_while_the_engine_beats():
    s = Store()
    _, w = _dog(s)
    assert w.step()["state"] == "ok" and s.asked == []


def test_both_main_run_nets_are_engine_read_and_named_at_the_session_start():
    assert {"net_watchdog", "net_deadman"} <= rp.ENGINE_READS
    p = rp.parse({"run_id": 3, "profile_id": 7, "kind": "custom", "version": 1, "settings": {}, "effective": {},
                  "nets_off": ["net_deadman", "net_failsafe_stops"]}, 3)
    assert p.nets_in_force() == ("net_deadman",) and p.not_read() == ("net_failsafe_stops",)


BAD = [None, {}, "custom", ["custom"], {"nets_off": ["net_watchdog"]}, {"kind": None, "nets_off": ["net_watchdog"]},
       {"kind": "custom"}, {"kind": "custom", "nets_off": None},
       {"kind": "custom", "nets_off": {"net_watchdog": False}},
       {"kind": "custom", "nets_off": "net_watchdog"}, {"kind": "custom", "nets_off": 1},
       {"kind": "custom", "nets_off": True}, {"kind": "custom", "nets_off": [["net_watchdog"], None]}]


@pytest.mark.parametrize("answer", BAD)
@pytest.mark.parametrize("whole", [True, False])
def test_an_answer_that_is_not_a_clear_off_keeps_the_guard_on(answer, whole):
    s = Store()
    if isinstance(answer, dict) and whole:  # everything else as it should be: only this part is wrong
        answer = {"run_id": 3, "profile_id": 7, "version": 2, "settings": {}, "effective": {}, **answer}
    s.rpc_public = lambda fn, args: answer
    assert off(s) is False


@pytest.mark.parametrize("start", [{"profile_refused": True}, {"profile": None, "profile_refused": True},
                                   {"profile": {"version": None}, "profile_refused": True}, ["odd"], "odd", 1,
                                   {"profile": {"version": "2"}, "profile_refused": True},
                                   {"profile": {"version": 2}, "profile_refused": None},
                                   {"profile": {"version": 2}, "profile_refused": 0},
                                   {"profile": [2], "profile_refused": True}])
def test_a_refusal_that_names_no_version_or_an_odd_record_keeps_the_guard_on(start):
    assert off(Store(start=start)) is False


def test_a_call_that_raises_keeps_the_guard_on():
    s = Store()

    def down(fn, args):
        raise ConnectionError("down")

    s.rpc_public = down
    assert off(s) is False


@pytest.mark.parametrize("version", ["gone", None, "2", True, 2.5])
def test_an_answer_without_a_readable_version_keeps_the_guard_on(version):
    a = {"run_id": 3, "profile_id": 7, "kind": "custom", "settings": {}, "effective": {},
         "nets_off": ["net_watchdog"], **({} if version == "gone" else {"version": version})}
    s = Store(start={"profile": {"version": 2}, "profile_refused": True})
    s.rpc_public = lambda fn, args: a
    assert off(s) is False
    s.start = None
    assert off(s) is False
