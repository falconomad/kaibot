"""#546 (weekly mutation testing), target `watchdog` (engine/watchdog.py): the watchdog's pieces one at a time, on
a fake broker and store: the heartbeat read and its unreadable spell, the local evidence, the cancel and close
records, the stop check (`protect`), the flatten, the fail-safe client ids and their generations (`_keyed`,
`_current`), the session's close, and the process checks. Written for the survivors of the weekly run (#546,
7 Dec 2026)."""

from __future__ import annotations

import json
import logging
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from kaibot.engine import failsafe
from kaibot.engine import watchdog as wd
from kaibot.engine.watchdog import LocalEngine, Watchdog, failsafe_coid

# Audit 6 (E36-2 #1539, E36-7 #1544): this module tests the fail-safes' stop and intraday-sale machinery, which runs for
# a rule pre-registered with a stop and with the intraday path on (tests/conftest.py)
pytestmark = pytest.mark.usefixtures("md_rule_has_stop", "intraday_on")


NOW = datetime(2026, 8, 4, 19, 30, tzinfo=UTC)  # 15:30 ET, Tue 4 Aug 2026
CLOSE = datetime(2026, 8, 4, 20, 0, tzinfo=UTC)


class Clock:
    def __init__(self, t=NOW):
        self.t = t

    def __call__(self):
        return self.t


class Store:
    def __init__(self, rows=None, fail=False):
        self.rows, self.fail = rows if rows is not None else [], fail
        self.beats, self.events, self.inserts = [], [], []

    def select(self, table, params):
        assert table == "heartbeat" and params == {"process": "eq.engine", "limit": "1"}
        if self.fail:
            raise RuntimeError("supabase down")
        return self.rows

    def heartbeat(self, process, detail):
        self.beats.append((process, detail))

    def event(self, kind, detail):
        self.events.append((kind, detail))

    def insert(self, table, row, returning=True):
        self.inserts.append((table, row, returning))


class Broker:
    def __init__(self, positions=None, orders=None, by_coid=None):
        self.pos = dict(positions or {})
        self.orders = list(orders or [])
        self.by_coid = dict(by_coid or {})
        self.submitted, self.cancelled, self.closed, self.cancels = [], [], [], []
        self.order_reads = []

    def positions(self):
        return {s: {"qty": str(q)} for s, q in self.pos.items()}

    def open_orders(self):
        return list(self.orders)

    def order_by_client_id(self, coid):
        return self.by_coid.get(coid)

    def order(self, oid):
        self.order_reads.append(oid)
        return self.by_coid[oid]

    def submit(self, req):
        self.submitted.append(req)
        return {"id": f"o{len(self.submitted)}", "qty": str(req.qty)}

    def cancel(self, oid):
        self.cancels.append(oid)

    def cancel_order(self, oid):
        self.cancelled.append(oid)

    def close_position(self, sym):
        self.closed.append(sym)
        return {"id": f"c-{sym}", "qty": str(self.pos.get(sym))}


def dog(broker=None, store=None, clock=None, **kw):
    kw.setdefault("book", lambda: failsafe.BookView([], "journal", 7))  # E36-7: a readable book (empty); None sells nothing
    return Watchdog(broker or Broker(), store or Store(), now=clock or Clock(), **kw)


# ------------------------------------------------------------------ heartbeat_age, _alive_locally, _recovering
def test_heartbeat_age_reads_the_engines_row():
    w = dog(store=Store([{"ts": (NOW - timedelta(seconds=42)).isoformat()}]))
    assert w.heartbeat_age() == 42.0 and w._row and not w.unreadable
    w = dog(store=Store([{"ts": (NOW - timedelta(seconds=3)).isoformat().replace("+00:00", "Z")}]))
    assert w.heartbeat_age() == 3.0
    w = dog(store=Store([{"ts": NOW - timedelta(seconds=7)}]))
    assert w.heartbeat_age() == 7.0
    w = dog(store=Store([{"ts": (NOW + timedelta(seconds=5)).isoformat()}]))
    assert w.heartbeat_age() == 0.0  # a beat from a clock ahead is fresh, never negative


def test_heartbeat_age_without_a_row_is_infinite_and_read():
    for rows in ([], [{"ts": None}], [{}]):
        w = dog(store=Store(rows))
        assert w.heartbeat_age() == float("inf") and not w._row and not w.unreadable


def test_an_unreadable_heartbeat_starts_a_spell_that_the_next_read_ends():
    s = Store(fail=True)
    clock = Clock()
    w = dog(store=s, clock=clock)
    assert w.heartbeat_age() == float("inf") and w.unreadable and w._was_unreadable and w._readable_at is None
    s.fail, s.rows = False, [{"ts": (NOW - timedelta(seconds=100)).isoformat()}]
    clock.t = NOW + timedelta(seconds=15)
    w.heartbeat_age()
    assert not w.unreadable and w._readable_at == clock.t and w._recovering()
    clock.t = NOW + timedelta(seconds=30)
    w.heartbeat_age()
    assert w._readable_at == NOW + timedelta(seconds=15)  # the spell's end is kept, not moved
    clock.t = NOW + timedelta(seconds=15 + 90)
    assert w._recovering()  # up to stale_s after the spell, inclusive
    clock.t = NOW + timedelta(seconds=15 + 91)
    assert not w._recovering()
    clock.t = NOW  # before the spell ended (a clock set back): not recovering
    assert not w._recovering()


def test_alive_locally_asks_the_local_evidence_only_when_the_heartbeat_is_unreadable():
    local = SimpleNamespace(verdict=lambda: (True, "the journal was written 3 s ago"))
    w = dog(store=Store(fail=True), local=local)
    assert w._alive_locally() is None  # nothing read yet
    w.heartbeat_age()
    assert w._alive_locally() == "the journal was written 3 s ago"
    w.local = SimpleNamespace(verdict=lambda: (False, "the journal's last write is 400 s old"))
    assert w._alive_locally() is None
    w.local = SimpleNamespace(verdict=lambda: (_ for _ in ()).throw(RuntimeError("disk")))
    assert w._alive_locally() is None
    w = dog(store=Store(fail=True))
    w.heartbeat_age()
    assert w._alive_locally() is None  # no local evidence wired


def test_step_with_an_unreadable_heartbeat_and_a_live_engine_does_nothing():
    b = Broker(orders=[{"id": "e1", "symbol": "A", "side": "buy", "client_order_id": "kb-7-x-1", "status": "new"}])
    b.clock = lambda: {"is_open": True, "next_close": CLOSE.isoformat()}
    w = dog(broker=b, store=Store(fail=True), local=SimpleNamespace(verdict=lambda: (True, "alive")))
    assert w.step() == {"state": "heartbeat_unreadable_engine_alive", "why": "alive"}
    assert w._alive_said and b.cancelled == []
    assert w.step()["state"] == "heartbeat_unreadable_engine_alive"


def test_step_fresh_heartbeat_after_a_trip_says_recovered():
    s = Store([{"ts": (NOW - timedelta(seconds=10)).isoformat()}])
    b = Broker()
    b.clock = lambda: {"is_open": True, "next_close": CLOSE.isoformat()}
    w = dog(broker=b, store=s)
    w.tripped, w._alive_said, w._was_unreadable, w._readable_at = True, True, True, NOW
    assert w.step() == {"state": "ok", "age_s": 10.0}
    assert s.events == [("watchdog_recovered", {"heartbeat_age_s": 10.0})]
    assert (w.tripped, w._alive_said, w._was_unreadable, w._readable_at) == (False, False, False, None)
    assert s.beats == [("watchdog", {"state": "watching", "engine_heartbeat_age_s": 10.0})]
    w.step()
    assert len(s.events) == 1  # said once


def test_step_at_the_edge_of_the_stale_time_is_still_ok():
    s = Store([{"ts": (NOW - timedelta(seconds=90)).isoformat()}])
    b = Broker()
    b.clock = lambda: {"is_open": True, "next_close": CLOSE.isoformat()}
    assert dog(broker=b, store=s).step()["state"] == "ok"


def test_step_market_closed_beats_waiting_and_clears_the_trip():
    s = Store()
    b = Broker()
    b.clock = lambda: {"is_open": False, "next_open": "2026-08-05T13:30:00Z"}
    w = dog(broker=b, store=s)
    w.tripped = True
    assert w.step() == {"state": "market_closed"} and not w.tripped
    assert s.beats == [("watchdog", {"state": "waiting", "next_open": "2026-08-05T13:30:00Z"})]


def test_step_stale_cancels_entries_records_them_halts_once_and_checks_stops(tmp_path):
    entry = {"id": "e1", "symbol": "A", "side": "buy", "client_order_id": "kb-7-sig-1", "status": "new"}
    other = {"id": "s1", "symbol": "B", "side": "sell", "type": "limit", "client_order_id": "manual", "status": "new"}
    b = Broker(orders=[entry, other])
    b.clock = lambda: {"is_open": True, "next_close": CLOSE.isoformat()}
    s = Store([{"ts": (NOW - timedelta(seconds=200)).isoformat()}])
    w = dog(broker=b, store=s, cancel_log=tmp_path / "cancels.jsonl")
    out = w.step()
    assert out["state"] == "engine_stale" and out["age_s"] == 200.0 and out["canceled"] == ["A"] and out["closed"] == []
    assert b.cancelled == ["e1"] and w.tripped
    rec = [json.loads(x) for x in (tmp_path / "cancels.jsonl").read_text().splitlines()]
    assert rec == [{"ts": NOW.isoformat(), "by": "watchdog", "order_id": "e1", "client_order_id": "kb-7-sig-1",
                    "symbol": "A", "heartbeat_age_s": 200.0}]
    halts = [r for t, r, _ in s.inserts if t == "halt"]
    assert halts == [{"run_id": None, "kind": "watchdog", "reason": "engine heartbeat 200 s old; entry orders "
                      "canceled, protective stops checked; multi-day positions are kept"}]
    assert ("halt", {"kind": "watchdog", "reason": halts[0]["reason"]}) in s.events
    w.step()
    assert len([1 for t, *_ in s.inserts if t == "halt"]) == 1  # once per trip


def test_step_stale_with_an_unreadable_heartbeat_records_no_age(tmp_path):
    entry = {"id": "e1", "symbol": "A", "side": "buy", "client_order_id": "kb-7-sig-1", "status": "new"}
    b = Broker(orders=[entry])
    b.clock = lambda: {"is_open": True, "next_close": CLOSE.isoformat()}
    w = dog(broker=b, store=Store(fail=True), cancel_log=tmp_path / "c.jsonl")
    out = w.step()
    assert out["age_s"] == float("inf")
    assert json.loads((tmp_path / "c.jsonl").read_text())["heartbeat_age_s"] is None


def test_step_open_orders_unreadable_still_runs_and_says_so():
    b = Broker()
    b.clock = lambda: {"is_open": True, "next_close": CLOSE.isoformat()}
    b.open_orders = lambda: (_ for _ in ()).throw(RuntimeError("venue"))
    out = dog(broker=b, store=Store([])).step()
    assert out["entry_read_failed"] == "RuntimeError: venue" and out["canceled"] == []
    assert "stops" not in out  # no stop check without the orders read


def test_step_a_cancel_that_fails_is_not_listed(caplog):
    entry = {"id": "e1", "symbol": "A", "side": "buy", "client_order_id": "kb-7-sig-1", "status": "new"}
    b = Broker(orders=[entry, {**entry, "id": "e2", "symbol": "C"}])
    b.clock = lambda: {"is_open": True, "next_close": CLOSE.isoformat()}
    b.cancel_order = lambda oid: (_ for _ in ()).throw(RuntimeError("x")) if oid == "e1" else b.cancelled.append(oid)
    with caplog.at_level(logging.ERROR):
        out = dog(broker=b, store=Store([])).step()
    assert out["canceled"] == ["C"] and "cancel failed for A" in caplog.text


# ------------------------------------------------------------------ the flatten window inside step
def stale_dog(clock, broker=None, store=None):
    b = broker or Broker(positions={"A": 10})
    b.clock = lambda: {"is_open": True, "next_close": CLOSE.isoformat()}
    b.calendar = lambda day: {"close": "16:00"}
    w = dog(broker=b, store=store or Store([{"ts": (NOW - timedelta(seconds=100)).isoformat()}]), clock=clock)
    return w, b


def test_step_flattens_from_the_close_minus_five_minutes_once_a_day():
    clock = Clock(CLOSE - timedelta(minutes=5, seconds=1))
    w, b = stale_dog(clock)
    w.step()
    assert b.closed == []
    clock.t = CLOSE - timedelta(minutes=5)
    out = w.step()
    assert b.closed == ["A"] and out["closed"] == ["A"] and w.flattened_on == clock.t.date()
    w.step()
    assert b.closed == ["A"]  # done for the day


def test_step_after_the_dead_man_time_tries_once_only():
    clock = Clock(CLOSE - timedelta(minutes=4))
    w, b = stale_dog(clock)
    b.close_position = lambda s: (_ for _ in ()).throw(RuntimeError("refused"))
    w.step()
    assert w._flatten_tries == (clock.t.date(), 1)
    w.step()
    assert w._flatten_tries == (clock.t.date(), 1)  # no second try after the dead-man time
    clock.t = CLOSE - timedelta(minutes=5)  # (before the dead-man time a failed flatten is tried again)
    w2, b2 = stale_dog(clock)
    b2.close_position = lambda s: (_ for _ in ()).throw(RuntimeError("refused"))
    w2.step()
    w2.step()
    assert w2._flatten_tries == (clock.t.date(), 2)


# ------------------------------------------------------------------ session_close
def test_session_close_is_the_earlier_of_the_clock_and_the_calendar():
    b = Broker()
    b.calendar = lambda day: {"close": "13:00:00"} if day == "2026-08-04" else None
    w = dog(broker=b)
    assert w.session_close({"next_close": CLOSE.isoformat()}, NOW) == datetime(2026, 8, 4, 17, 0, tzinfo=UTC)
    b.calendar = lambda day: (_ for _ in ()).throw(AssertionError("read once a day"))
    assert w.session_close({"next_close": CLOSE.isoformat()}, NOW) == datetime(2026, 8, 4, 17, 0, tzinfo=UTC)
    w = dog(broker=SimpleNamespace(calendar=lambda day: {"close": "16:00"}))
    assert w.session_close({"next_close": "2026-08-04T19:00:00Z"}, NOW - timedelta(hours=1)) == datetime(
        2026, 8, 4, 19, 0, tzinfo=UTC)


def test_session_close_without_a_calendar_close_uses_the_clock():
    for row in (None, {}, {"close": ""}):
        w = dog(broker=SimpleNamespace(calendar=lambda day, row=row: row))
        assert w.session_close({"next_close": CLOSE.isoformat()}, NOW) == CLOSE
        assert w._calendar_close == (NOW.astimezone(wd.NY).date(), None)


def test_session_close_never_reads_the_calendar_inside_the_flatten_window(caplog):
    w = dog(broker=SimpleNamespace(calendar=lambda day: (_ for _ in ()).throw(AssertionError("no read"))))
    t = CLOSE - timedelta(minutes=5)
    with caplog.at_level(logging.WARNING):
        assert w.session_close({"next_close": CLOSE.isoformat()}, t) == CLOSE
        assert w.session_close({"next_close": CLOSE.isoformat()}, t) == CLOSE
    assert caplog.text.count("calendar not read inside the flatten window") == 1
    assert w._calendar_failed == (t.astimezone(wd.NY).date(), True)


def test_session_close_a_failed_calendar_read_is_retried_before_the_window():
    calls = []

    def cal(day):
        calls.append(day)
        if len(calls) == 1:
            raise RuntimeError("calendar down")
        return {"close": "16:00"}

    w = dog(broker=SimpleNamespace(calendar=cal))
    assert w.session_close({"next_close": CLOSE.isoformat()}, NOW) == CLOSE
    assert w._calendar_failed[1] is True
    assert w.session_close({"next_close": CLOSE.isoformat()}, NOW) == CLOSE and len(calls) == 2


# ------------------------------------------------------------------ the records
def test_note_cancel_without_a_log_writes_nothing_and_a_failure_never_raises(tmp_path, caplog):
    dog()._note_cancel({"id": "x"}, 5.0)
    w = dog(cancel_log=tmp_path / "missing" / "c.jsonl")
    with caplog.at_level(logging.ERROR):
        w._note_cancel({"id": "x", "symbol": "A"}, 5.0)
    assert "cancel record not written for A" in caplog.text
    w = dog(cancel_log=tmp_path / "c.jsonl")
    w._note_cancel({"id": "x", "symbol": "A"}, 12.345)
    w._note_cancel({"id": "y", "symbol": "B"}, 1.0)
    lines = (tmp_path / "c.jsonl").read_text().splitlines()
    assert [json.loads(x)["heartbeat_age_s"] for x in lines] == [12.3, 1.0]


def test_note_close_writes_the_order_id_next_to_the_cancel_record(tmp_path, caplog):
    w = dog(cancel_log=tmp_path / "c.jsonl")
    w._note_close("A", {"id": 17, "qty": "10"})
    w._note_close("B", {"id": "o2", "qty": "3"}, "kbdm-intraday-B-20260804-x.g0")
    w._note_close("C", None)
    w._note_close("D", {"qty": "1"})
    w._note_close("E", "not an order")
    rows = [json.loads(x) for x in (tmp_path / wd.CLOSES_FILE).read_text().splitlines()]
    assert rows == [{"ts": NOW.isoformat(), "by": "watchdog", "order_id": "17", "symbol": "A", "qty": "10"},
                    {"ts": NOW.isoformat(), "by": "watchdog", "order_id": "o2", "symbol": "B", "qty": "3",
                     "client_order_id": "kbdm-intraday-B-20260804-x.g0"}]
    dog()._note_close("A", {"id": "x"})  # no log: nothing, no error
    w = dog(cancel_log=tmp_path / "missing" / "c.jsonl")
    with caplog.at_level(logging.ERROR):
        w._note_close("F", {"id": "x"})
    assert "close record not written for F" in caplog.text


def test_beat_event_and_halt_never_raise(caplog):
    bad = SimpleNamespace(heartbeat=lambda *a: 1 / 0, event=lambda *a: 1 / 0, insert=lambda *a, **k: 1 / 0)
    w = dog(store=bad)
    with caplog.at_level(logging.ERROR):
        w._beat({"x": 1})
        w._event("k", {})
        w._halt("watchdog", "why")
    for msg in ("watchdog heartbeat failed", "event write failed", "halt write failed"):
        assert msg in caplog.text
    s = Store()
    dog(store=s)._beat({"state": "waiting"})
    assert s.beats == [("watchdog", {"state": "waiting"})]  # the detail's state wins


def test_halt_writes_the_row_without_returning_it():
    s = Store()
    dog(store=s)._halt("watchdog", "why")
    assert s.inserts == [("halt", {"run_id": None, "kind": "watchdog", "reason": "why"}, False)]
    assert s.events == [("halt", {"kind": "watchdog", "reason": "why"})]


# ------------------------------------------------------------------ fail-safe client ids
def test_failsafe_coid():
    assert failsafe_coid("trend_momentum", "BRK.B", NOW) == "kbdm-trend_momentum-BRK.B-20260804-dmstop.g0"
    assert failsafe_coid("trend momentum!", "A", NOW, "x", 3) == "kbdm-trendmomentum-A-20260804-x.g3"
    late = datetime(2026, 8, 5, 2, 0, tzinfo=UTC)  # 22:00 ET on the 4th
    assert failsafe_coid("t", "A", late).endswith("-20260804-dmstop.g0")
    assert failsafe_coid("t" * 50, "S" * 20, NOW) == f"kbdm-{'t' * 40}-{'S' * 12}-20260804-dmstop.g0"


def coid(g, purpose="dmstop", strategy="t", symbol="A"):
    return failsafe_coid(strategy, symbol, NOW, purpose, g)


def test_keyed_a_new_id_when_none_is_at_the_venue_and_the_generation_is_kept():
    w = dog()
    assert w._keyed("t", "A", "dmstop", None) == (coid(0), None)
    assert w._gen[("dmstop", "t", "A", NOW.astimezone(wd.NY).date())] == 0
    w = dog(broker=SimpleNamespace())  # a venue without lookups: the first id
    assert w._keyed("t", "A", "dmstop", None) == (coid(0), None)


def test_keyed_a_sale_moves_on_only_after_a_final_status():
    b = Broker(by_coid={coid(0, "x"): {"status": "canceled"}, coid(1, "x"): {"status": "new", "id": "o1"}})
    w = dog(broker=b)
    c, there = w._keyed("t", "A", "x", wd.FINAL_SALE)
    assert c == coid(1, "x") and there == {"status": "new", "id": "o1"}
    b.by_coid[coid(1, "x")] = {"status": "filled"}  # a filled sale never moves on: it is returned as there
    assert w._keyed("t", "A", "x", wd.FINAL_SALE) == (coid(1, "x"), {"status": "filled"})
    b.by_coid[coid(1, "x")] = {"status": "expired"}
    assert w._keyed("t", "A", "x", wd.FINAL_SALE) == (coid(2, "x"), None)
    assert w._gen[("x", "t", "A", NOW.astimezone(wd.NY).date())] == 2


def test_keyed_a_stop_follows_its_replacements_and_moves_on_unless_live():
    live = {"status": "new", "id": "o2", "client_order_id": coid(0) + ".r1"}
    b = Broker(by_coid={coid(0): {"status": "replaced", "replaced_by": "o2"}, "o2": live})
    w = dog(broker=b)
    assert w._keyed("t", "A", "dmstop", None) == (coid(0), live)
    b.by_coid["o2"] = {"status": "canceled"}
    assert w._keyed("t", "A", "dmstop", None) == (coid(1), None)


def test_keyed_a_generation_the_plan_counted_moves_on():
    b = Broker(by_coid={coid(0): {"status": "new", "client_order_id": coid(0)},
                        coid(1): {"status": "new", "client_order_id": coid(1)}})
    w = dog(broker=b)
    assert w._keyed("t", "A", "dmstop", None, {coid(0)}) == (coid(1), b.by_coid[coid(1)])
    assert w._keyed("t", "A", "dmstop", None, {coid(0) + ".r2"}) == (coid(1), b.by_coid[coid(1)])
    assert w._keyed("t", "A", "dmstop", None, {coid(0), coid(1)}) == (coid(2), None)


def test_keyed_a_live_stop_listed_under_its_replacement_id_moves_on():
    cur = {"status": "new", "client_order_id": "listed-id"}
    b = Broker(by_coid={coid(0): {"status": "replaced", "replaced_by": "o9"}, "o9": cur})
    assert dog(broker=b)._keyed("t", "A", "dmstop", None, {"listed-id"}) == (coid(1), None)


def test_keyed_gives_up_after_the_generations(monkeypatch):
    monkeypatch.setattr(wd, "MAX_GENERATIONS", 3)
    b = Broker(by_coid={coid(g, "x"): {"status": "canceled"} for g in range(5)})
    with pytest.raises(RuntimeError, match="^3 generations of x for A today: none sent$"):
        dog(broker=b)._keyed("t", "A", "x", wd.FINAL_SALE)


def test_current_follows_replacements_up_to_the_hop_limit(monkeypatch):
    b = Broker(by_coid={"o1": {"status": "replaced", "replaced_by": "o2"}, "o2": {"status": "new", "id": "o2"}})
    w = dog(broker=b)
    assert w._current({"status": "replaced", "replaced_by": "o1"}) == {"status": "new", "id": "o2"}
    assert w._current({"status": "new", "replaced_by": "o1"}) == {"status": "new", "replaced_by": "o1"}
    assert w._current({"status": "replaced"}) == {"status": "replaced"}
    monkeypatch.setattr(wd, "MAX_HOPS", 1)
    b.order_reads.clear()
    assert w._current({"status": "replaced", "replaced_by": "o1"}) == {"status": "replaced", "replaced_by": "o2"}
    assert b.order_reads == ["o1"]


# ------------------------------------------------------------------ _plan, protect
def book(*sleeves):
    return lambda: failsafe.BookView([failsafe.SleeveView(*s) for s in sleeves], "journal", 7)


MD = ("trend_momentum", "A", 10.0, 90.0)


def test_plan_reads_the_book_and_counts_what_it_listed(monkeypatch):
    monkeypatch.setattr(failsafe, "multi_day_names", lambda: ("trend_momentum",))
    orders = [{"id": "s1", "symbol": "B", "side": "sell", "type": "limit", "client_order_id": "x1", "status": "new"}]
    b = Broker(positions={"A": 10}, orders=orders)
    w = dog(broker=b, book=book(MD))
    p = w._plan(False)
    assert w._listed == {"x1"} and p.multi_day == {"A": 10.0} and [s.symbol for s in p.stops] == ["A"]
    b.open_orders = lambda: (_ for _ in ()).throw(RuntimeError("venue"))
    p = w._plan(False)
    assert w._listed == set() and [s.symbol for s in p.stops] == ["A"]  # the book alone


def test_plan_does_not_send_again_a_stop_sent_a_moment_ago(monkeypatch):
    monkeypatch.setattr(failsafe, "multi_day_names", lambda: ("trend_momentum",))
    clock = Clock()
    w = dog(broker=Broker(positions={"A": 10}), book=book(MD), clock=clock)
    w._sent[("trend_momentum", "A")] = (NOW, 10)
    assert w._plan(False, []).stops == []
    w._sent[("trend_momentum", "A")] = (NOW, 9)  # fewer shares than now needed: sent again
    assert len(w._plan(False, []).stops) == 1
    w._sent[("trend_momentum", "A")] = (NOW - timedelta(seconds=wd.SENT_COVERS_S), 10)
    assert len(w._plan(False, []).stops) == 1


def test_read_book_failing_is_none(caplog):
    assert dog(book=None)._read_book() is None
    w = dog(book=lambda: 1 / 0)
    with caplog.at_level(logging.ERROR):
        assert w._read_book() is None
    assert "book unreadable" in caplog.text


def test_protect_sends_a_stop_once_a_minute_and_reports_it(monkeypatch):
    monkeypatch.setattr(failsafe, "multi_day_names", lambda: ("trend_momentum",))
    clock = Clock()
    s = Store()
    b = Broker(positions={"A": 10})
    w = dog(broker=b, store=s, book=book(MD), clock=clock)
    out = {}
    w.protect(out, [])
    (req,) = b.submitted
    assert (req.symbol, req.side, req.qty, req.type, req.time_in_force, req.client_order_id, req.stop_price) == (
        "A", "sell", 10.0, "stop", "gtc", coid(0, strategy="trend_momentum"), 90.0)
    assert out["stops"] == [{"strategy": "trend_momentum", "symbol": "A", "qty": 10.0, "stop": 90.0,
                             "why": out["stops"][0]["why"], "client_order_id": coid(0, strategy="trend_momentum")}]
    assert out["multi_day"] == {"A": 10.0} and "stops_present" not in out
    assert s.events[0][0] == "watchdog_protect" and s.events[0][1]["stops"] == out["stops"]
    clock.t = NOW + timedelta(seconds=59)
    w.protect(out2 := {}, [])
    assert out2 == {}  # within the minute: not checked
    clock.t = NOW + timedelta(seconds=60)
    w.protect(out3 := {}, [])
    assert out3["stops"] == [] and len(b.submitted) == 1  # sent a moment ago: not twice


def test_protect_finds_its_own_stop_already_working(monkeypatch):
    monkeypatch.setattr(failsafe, "multi_day_names", lambda: ("trend_momentum",))
    c = coid(0, strategy="trend_momentum")
    b = Broker(positions={"A": 10}, by_coid={c: {"status": "new", "client_order_id": c}})
    s = Store()
    w = dog(broker=b, store=s, book=book(MD))
    out = {}
    w.protect(out, [])
    assert b.submitted == [] and out["stops"] == []
    assert out["stops_present"] == [{"strategy": "trend_momentum", "symbol": "A", "client_order_id": c,
                                     "status": "new"}]
    assert w._sent[("trend_momentum", "A")] == (NOW, 10.0)
    assert s.events == []  # nothing made, nothing failed, no new alarm: no event


def test_protect_no_stop_when_the_position_shrank(monkeypatch):
    monkeypatch.setattr(failsafe, "multi_day_names", lambda: ("trend_momentum",))
    b = Broker(positions={"A": 10})
    w = dog(broker=b, book=book(MD))
    b.positions = iter([{"A": {"qty": "10"}}, {"A": {"qty": "4"}}]).__next__
    out = {}
    w.protect(out, [])
    assert b.submitted == [] and out["stops"] == []
    assert w.store.events[0][1]["failed"] == {"A": "position now 4 shares: no new stop"}
    assert "A: stop not accepted (position now 4 shares: no new stop)" in w.store.events[0][1]["alarms"]


def test_protect_a_failed_read_or_send_is_reported(monkeypatch):
    monkeypatch.setattr(failsafe, "multi_day_names", lambda: ("trend_momentum",))
    b = Broker()
    b.positions = lambda: (_ for _ in ()).throw(RuntimeError("venue"))
    out = {}
    dog(broker=b, book=book(MD)).protect(out, [])
    assert out == {"protect_failed": "RuntimeError: venue"}
    b = Broker(positions={"A": 10})
    b.submit = lambda req: (_ for _ in ()).throw(RuntimeError("refused"))
    out = {}
    w = dog(broker=b, book=book(MD))
    w.protect(out, [])
    assert w.store.events[0][1]["failed"] == {"A": "RuntimeError: refused"} and ("trend_momentum", "A") not in w._sent


# ------------------------------------------------------------------ _flatten
def test_flatten_with_nothing_held_overnight_closes_every_position(tmp_path):
    b = Broker(positions={"A": 10, "B": 5})
    s = Store()
    w = dog(broker=b, store=s, cancel_log=tmp_path / "c.jsonl")
    out = {"closed": []}
    w._flatten(NOW.date(), 1, out)
    assert b.closed == ["A", "B"] and out["closed"] == ["A", "B"] and out["flatten_failed"] == {}
    assert out["kept"] == {} and w.flattened_on == NOW.date()
    assert s.events == [("watchdog_flatten", {"closed": ["A", "B"], "failed": {}, "complete": True, "attempt": 1,
                                              "kept": {}})]
    assert [json.loads(x)["order_id"] for x in (tmp_path / wd.CLOSES_FILE).read_text().splitlines()] == ["c-A", "c-B"]


def test_flatten_sells_only_the_intraday_shares_beside_a_sleeve(monkeypatch):
    monkeypatch.setattr(failsafe, "multi_day_names", lambda: ("trend_momentum",))
    leg = {"id": "l1", "symbol": "A", "side": "sell", "type": "stop", "client_order_id": "kb-7-sig-1-stop",
           "status": "new", "qty": "4"}
    b = Broker(positions={"A": 14}, orders=[leg])
    w = dog(broker=b, book=book(MD))
    out = {"closed": []}
    w._flatten(NOW.date(), 1, out)
    assert [(r.symbol, r.side, r.qty, r.type, r.client_order_id) for r in b.submitted] == [
        ("A", "sell", 4, "market", "intraday".join(["kbdm-", "-A-20260804-x.g0"]))]
    assert out["closed"] == ["A"] and out["kept"] == {"A": 10.0} and b.closed == []


def test_flatten_failure_is_retried_and_a_close_too_near_the_dead_man_is_not_started():
    b = Broker(positions={"A": 10, "B": 1})
    b.close_position = lambda s: (_ for _ in ()).throw(RuntimeError("refused")) if s == "A" else {"id": "c"}
    w = dog(broker=b)
    out = {"closed": []}
    w._flatten(NOW.date(), 2, out)
    assert out["flatten_failed"] == {"A": "RuntimeError: refused"} and out["closed"] == ["B"]
    assert w.flattened_on is None and w.store.events[-1][1]["complete"] is False
    out = {"closed": []}
    w._flatten(NOW.date(), 3, out, deadman=NOW + timedelta(seconds=wd.CLOSE_BUDGET_S - 1))
    assert out["flatten_failed"] == {"A": "not started: the dead-man time is too close",
                                     "B": "not started: the dead-man time is too close"}
    out = {"closed": []}
    w._flatten(NOW.date(), 3, out, deadman=NOW + timedelta(seconds=wd.CLOSE_BUDGET_S))
    assert out["closed"] == ["B"]


def test_flatten_positions_unreadable_is_a_failure():
    b = Broker()
    b.positions = lambda: (_ for _ in ()).throw(RuntimeError("venue"))
    w = dog(broker=b)
    out = {"closed": []}
    w._flatten(NOW.date(), 1, out)
    assert out["flatten_failed"] == {"positions": "RuntimeError: venue"} and w.flattened_on is None


# ------------------------------------------------------------------ the processes and the local evidence
def test_pid_alive(monkeypatch):
    assert wd._pid_alive(os.getpid())

    def kill(pid, sig, exc=None):
        raise {1: ProcessLookupError(), 2: PermissionError()}[pid]

    monkeypatch.setattr(os, "kill", kill)
    assert wd._pid_alive(1) is False and wd._pid_alive(2) is True


def test_command_of_and_is_watchdog(monkeypatch):
    assert "python" in (wd._command_of(os.getpid()) or "python")
    if Path("/proc/self").exists():
        assert wd._command_of(2 ** 22 + 7) == ""
    monkeypatch.setattr(wd, "_pid_alive", lambda pid: True)
    monkeypatch.setattr(wd, "_command_of", lambda pid: {5: "python -m kaibot.engine.watchdog", 6: "vim", 7: None,
                                                         8: ""}[pid])
    assert wd._is_watchdog(5) and not wd._is_watchdog(6) and not wd._is_watchdog(7) and not wd._is_watchdog(8)
    assert not wd._is_watchdog(0) and not wd._is_watchdog(-1)
    monkeypatch.setattr(wd, "_pid_alive", lambda pid: False)
    assert not wd._is_watchdog(5)


def local(tmp_path, *, pid=None, host="h", last=None, alive=True, clock=None):
    if pid is not None:
        (tmp_path / wd.PID_FILE).write_text(json.dumps({"pid": pid, "host": host}))
    e = LocalEngine(tmp_path, now=clock or Clock(), host="h", pid_alive=lambda p: alive)
    e.journal = SimpleNamespace(last_ts=lambda: last)
    return e


def test_local_engine_verdicts(tmp_path):
    assert local(tmp_path, last=NOW - timedelta(seconds=3)).verdict() == (True, "the journal was written 3 s ago")
    assert local(tmp_path, last=NOW - timedelta(seconds=150)).verdict() == (True, "the journal was written 150 s ago")
    assert local(tmp_path, last=NOW - timedelta(seconds=151)).verdict() == (
        False, "the journal's last write is 151 s old")
    assert local(tmp_path, last=NOW + timedelta(seconds=10)).verdict() == (True, "the journal was written 0 s ago")
    assert local(tmp_path, last=NOW + timedelta(seconds=150)).verdict()[0] is True
    assert local(tmp_path, last=NOW + timedelta(seconds=151)).verdict() == (
        False, "the journal's last write is 151 s in the future")
    assert local(tmp_path, last=None).verdict() == (False, "no journal write to be read")


def test_local_engine_a_gone_process_of_this_host_is_dead(tmp_path):
    fresh = NOW - timedelta(seconds=3)
    assert local(tmp_path, pid=123, alive=False, last=fresh).verdict() == (False, "the engine process 123 is gone")
    assert local(tmp_path, pid=123, alive=True, last=fresh).process_gone() is None
    assert local(tmp_path, pid=123, host="other", alive=False, last=fresh).process_gone() is None
    assert local(tmp_path, pid=0, alive=False, last=fresh).process_gone() is None
    (tmp_path / wd.PID_FILE).write_text("{torn")
    assert local(tmp_path, alive=False, last=fresh).process_gone() is None


def test_book_reader_falls_back_to_the_store(monkeypatch):
    monkeypatch.setattr(failsafe, "ReadOnlyJournal", lambda p: "ro")
    monkeypatch.setattr(failsafe, "book_from_journal", lambda ro, today: ("journal", ro, today))
    monkeypatch.setattr(failsafe, "book_from_store", lambda store: ("store", store))
    read = wd.book_reader("j", "st", now=lambda: datetime(2026, 8, 5, 2, 0, tzinfo=UTC))
    assert read() == ("journal", "ro", datetime(2026, 8, 4).date())
    monkeypatch.setattr(failsafe, "book_from_journal", lambda ro, today: 1 / 0)
    assert read() == ("store", "st")
