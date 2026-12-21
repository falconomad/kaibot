"""#546 (weekly mutation testing), target `watchdog` (engine/watchdog.py), second pass: the survivors left in
`_flatten`, `_keyed`, `protect` and `step` after #1073. The fakes are those of test_watchdog_survivors.py."""

from __future__ import annotations

import json
import time
from datetime import timedelta

import pytest
from test_watchdog_survivors import MD, NOW, Broker, Clock, Store, book, coid, dog

from kaibot.engine import failsafe
from kaibot.engine import watchdog as wd

# Audit 6 (E36-2 #1539, E36-7 #1544): this module tests the fail-safes' stop and intraday-sale machinery, which runs for
# a rule pre-registered with a stop and with the intraday path on (tests/conftest.py)
pytestmark = pytest.mark.usefixtures("md_rule_has_stop", "intraday_on")



# ------------------------------------------------------------------ _keyed
def test_keyed_a_sale_the_plan_counted_moves_on_also_under_a_replacement_id():
    live = {"status": "new", "id": "o0"}
    b = Broker(by_coid={coid(0, "x"): live})
    assert dog(broker=b)._keyed("t", "A", "x", wd.FINAL_SALE) == (coid(0, "x"), live)  # not counted: working
    assert dog(broker=b)._keyed("t", "A", "x", wd.FINAL_SALE, {coid(0, "x")}) == (coid(1, "x"), None)
    assert dog(broker=b)._keyed("t", "A", "x", wd.FINAL_SALE, {coid(0, "x") + ".r1"}) == (coid(1, "x"), None)
    # an id that only starts like it is another order
    assert dog(broker=b)._keyed("t", "A", "x", wd.FINAL_SALE, {coid(0, "x") + ".R1", coid(0, "x") + "1"}) == (
        coid(0, "x"), live)


def test_keyed_keeps_the_generation_in_use_for_the_rest_of_the_session():
    """The first call moves past a generation the plan counted; the next call of the same session starts at the
    generation in use, not at 0, even when the read no longer lists the older one."""
    g0 = {"status": "new", "client_order_id": coid(0)}
    b = Broker(by_coid={coid(0): g0})
    w = dog(broker=b)
    assert w._keyed("t", "A", "dmstop", None, {coid(0)}) == (coid(1), None)
    g1 = {"status": "new", "client_order_id": coid(1)}
    b.by_coid[coid(1)] = g1  # sent under generation 1
    assert w._keyed("t", "A", "dmstop", None) == (coid(1), g1)


def test_keyed_counts_generations_per_new_york_session(monkeypatch):
    """The generation is kept per New York session date, whatever the machine's time zone: 20:30 ET is still the
    session of the same day although it is the next day in UTC."""
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    try:
        clock = Clock(NOW.replace(hour=23, minute=30))  # 19:30 ET, 23:30 UTC
        late = NOW.replace(hour=23, minute=30) + timedelta(hours=1)  # 20:30 ET, 00:30 UTC the next day
        c0, c1 = (wd.failsafe_coid("t", "A", clock.t, "dmstop", g) for g in (0, 1))
        assert c0 == wd.failsafe_coid("t", "A", late, "dmstop", 0)  # one session's id
        b = Broker(by_coid={c0: {"status": "new", "client_order_id": c0}})
        w = dog(broker=b, clock=clock)
        assert w._keyed("t", "A", "dmstop", None, {c0}) == (c1, None)
        b.by_coid[c1] = {"status": "new", "client_order_id": c1}
        clock.t = late
        assert w._keyed("t", "A", "dmstop", None) == (c1, b.by_coid[c1])
    finally:
        monkeypatch.undo()
        time.tzset()


# ------------------------------------------------------------------ protect
def test_protect_goes_on_with_the_next_stop_after_one_already_working_or_one_whose_shares_left(monkeypatch):
    monkeypatch.setattr(failsafe, "multi_day_names", lambda: ("trend_momentum",))
    present = coid(0, strategy="trend_momentum", symbol="A")
    b = Broker(positions={"A": 10, "B": 10, "C": 10}, by_coid={present: {"status": "new", "client_order_id": present}})
    sleeves = (MD, ("trend_momentum", "B", 10.0, 45.0), ("trend_momentum", "C", 10.0, 20.0))
    w = dog(broker=b, book=book(*sleeves))
    reads = iter([{"A": {"qty": "10"}, "B": {"qty": "10"}, "C": {"qty": "10"}},
                  {"A": {"qty": "10"}, "B": {"qty": "3"}, "C": {"qty": "10"}},
                  {"A": {"qty": "10"}, "B": {"qty": "3"}, "C": {"qty": "10"}}])
    b.positions = lambda: next(reads)
    out = {}
    w.protect(out, [])
    assert [(r.symbol, r.qty, r.stop_price) for r in b.submitted] == [("C", 10.0, 20.0)]
    assert [s["symbol"] for s in out["stops"]] == ["C"] and [s["symbol"] for s in out["stops_present"]] == ["A"]
    assert w.store.events[0][1]["failed"] == {"B": "position now 3 shares: no new stop"}


def test_protect_reports_its_event_in_full_and_cuts_a_long_failure_to_200_characters(monkeypatch):
    monkeypatch.setattr(failsafe, "multi_day_names", lambda: ("trend_momentum",))
    b = Broker(positions={"A": 10})
    long = "x" * 300
    b.submit = lambda req: (_ for _ in ()).throw(RuntimeError(long))
    s = Store()
    w = dog(broker=b, store=s, book=book(MD))
    out = {}
    w.protect(out, [])
    why = f"RuntimeError: {long}"[:200]
    assert len(why) == 200
    ((kind, ev),) = s.events
    assert kind == "watchdog_protect"
    assert ev == {"stops": [], "failed": {"A": why}, "multi_day": {"A": 10.0}, "unprotected": ev["unprotected"],
                  "alarms": [f"A: stop not accepted ({why})"]}
    assert out["multi_day"] == {"A": 10.0} and out["stops"] == []


# ------------------------------------------------------------------ _flatten
def test_a_partial_sale_beside_a_sleeve_is_recorded_with_its_fail_safe_client_id(monkeypatch, tmp_path):
    monkeypatch.setattr(failsafe, "multi_day_names", lambda: ("trend_momentum",))
    leg = {"id": "l1", "symbol": "A", "side": "sell", "type": "stop", "client_order_id": "kb-7-sig-1-stop",
           "status": "new", "qty": "4"}
    b = Broker(positions={"A": 14}, orders=[leg])
    w = dog(broker=b, book=book(MD), cancel_log=tmp_path / "c.jsonl")
    out = {"closed": []}
    w._flatten(NOW.date(), 1, out)
    sale = wd.failsafe_coid("intraday", "A", NOW, "x", 0)
    (line,) = (tmp_path / wd.CLOSES_FILE).read_text().splitlines()
    rec = json.loads(line)
    assert (rec["order_id"], rec["symbol"], rec["qty"], rec["client_order_id"]) == ("o1", "A", "4", sale)


# ------------------------------------------------------------------ step
def test_a_stale_step_checks_the_stops_without_the_entries_it_cancelled(monkeypatch):
    entry = {"id": "e1", "symbol": "B", "side": "buy", "type": "limit", "client_order_id": "kb-7-sig-1",
             "status": "new", "qty": "5"}
    stop = {"id": "s1", "symbol": "A", "side": "sell", "type": "stop", "client_order_id": "kbdm-x", "status": "new",
            "qty": "10"}
    b = Broker(orders=[entry, stop])
    b.clock = lambda: {"is_open": True, "next_close": (NOW + timedelta(hours=1)).isoformat()}
    b.calendar = lambda day: None
    seen = []
    w = dog(broker=b, store=Store([{"ts": (NOW - timedelta(seconds=600)).isoformat()}]))
    monkeypatch.setattr(w, "protect", lambda out, orders: seen.append(orders))
    out = w.step()
    assert out["canceled"] == ["B"] and b.cancelled == ["e1"]
    assert seen == [[stop]]


@pytest.mark.parametrize("closes", [0, 1])
def test_flatten_retry_after_the_dead_man_time_is_not_started(closes):
    """Past the dead-man time a retry is never started: the `now < deadman` gate comes first, so whether the
    cutoff would be computed for `now == deadman` does not matter."""
    b = Broker(positions={"A": 1})
    close = NOW + wd.DEADMAN_BEFORE_CLOSE
    b.clock = lambda: {"is_open": True, "next_close": close.isoformat()}
    b.calendar = lambda day: None
    w = dog(broker=b, store=Store([{"ts": (NOW - timedelta(seconds=600)).isoformat()}]))
    w._flatten_tries = (NOW.date(), 1 + closes)
    w.step()
    assert b.closed == []


# ------------------------------------------------------------------ second batch: what the local run left
CLOSE = NOW + timedelta(minutes=30)
LONG = "y" * 300


def test_flatten_with_positions_unreadable_keeps_nothing_and_cuts_the_reason_to_200_characters():
    b = Broker()
    b.positions = lambda: (_ for _ in ()).throw(RuntimeError(LONG))
    s = Store()
    w = dog(broker=b, store=s)
    out = {"closed": []}
    w._flatten(NOW.date(), 1, out)
    why = f"RuntimeError: {LONG}"[:200]
    assert out["kept"] == {} and out["flatten_failed"] == {"positions": why}
    assert s.events == [("watchdog_flatten", {"closed": [], "failed": {"positions": why}, "complete": False,
                                              "attempt": 1, "kept": {}})]


def test_flatten_a_close_that_fails_with_a_long_reason_is_cut_to_200_characters():
    b = Broker(positions={"A": 1})
    b.close_position = lambda s: (_ for _ in ()).throw(RuntimeError(LONG))
    out = {"closed": []}
    dog(broker=b)._flatten(NOW.date(), 1, out)
    assert out["flatten_failed"] == {"A": f"RuntimeError: {LONG}"[:200]}


def test_flatten_records_each_close_under_its_symbol(tmp_path):
    b = Broker(positions={"A": 10})
    w = dog(broker=b, cancel_log=tmp_path / "c.jsonl")
    w._flatten(NOW.date(), 1, {"closed": []})
    rec = json.loads((tmp_path / wd.CLOSES_FILE).read_text())
    assert (rec["order_id"], rec["symbol"], rec["qty"]) == ("c-A", "A", "10") and "client_order_id" not in rec


def _sleeve_sale(monkeypatch, by_coid=None):
    monkeypatch.setattr(failsafe, "multi_day_names", lambda: ("trend_momentum",))
    leg = {"id": "l1", "symbol": "A", "side": "sell", "type": "stop", "client_order_id": "kb-7-sig-1-stop",
           "status": "new", "qty": "4"}
    b = Broker(positions={"A": 14}, orders=[leg], by_coid=by_coid)
    return b, dog(broker=b, book=book(MD))


def test_flatten_frees_the_intraday_legs_and_sells_the_rest_as_a_day_market_order(monkeypatch):
    b, w = _sleeve_sale(monkeypatch)
    w._flatten(NOW.date(), 1, {"closed": []})
    assert b.cancels == ["l1"]
    ((req),) = b.submitted
    assert (req.symbol, req.side, req.qty, req.type, req.time_in_force) == ("A", "sell", 4, "market", "day")


def test_flatten_a_sale_of_this_generation_that_filled_is_not_sent_again(monkeypatch):
    sale = wd.failsafe_coid("intraday", "A", NOW, "x", 0)
    b, w = _sleeve_sale(monkeypatch, by_coid={sale: {"status": "filled", "client_order_id": sale}})
    out = {"closed": []}
    w._flatten(NOW.date(), 1, out)
    assert b.submitted == [] and b.cancels == [] and out["closed"] == ["A"]


def test_protect_a_failed_read_with_a_long_reason_is_cut_to_200_characters():
    b = Broker()
    b.positions = lambda: (_ for _ in ()).throw(RuntimeError(LONG))
    out = {}
    dog(broker=b, book=book(MD)).protect(out, [])
    assert out == {"protect_failed": f"RuntimeError: {LONG}"[:200]}


def test_protect_checks_against_the_orders_it_is_given(monkeypatch):
    """The poll's own read, less the entries it cancelled, is what the stop check counts: a stop the venue still
    lists but the poll did not pass is not taken as resting."""
    monkeypatch.setattr(failsafe, "multi_day_names", lambda: ("trend_momentum",))
    resting = {"id": "s9", "symbol": "A", "side": "sell", "type": "stop", "stop_price": "90",
               "client_order_id": "kb7-trend_momentum-A-20260803-stop-1", "status": "new", "qty": "10"}
    b = Broker(positions={"A": 10}, orders=[resting])
    w = dog(broker=b, book=book(MD))
    w.protect(out := {}, [])
    assert [s["symbol"] for s in out["stops"]] == ["A"] and len(b.submitted) == 1
    w2 = dog(broker=Broker(positions={"A": 10}, orders=[resting]), book=book(MD))
    w2.protect(out2 := {}, [resting])
    assert out2["stops"] == []


def test_protect_a_generation_counted_by_the_read_moves_on(monkeypatch):
    """Half the shares are covered by our own generation-0 stop, listed in the read: the rest goes out under
    generation 1, never as generation 0 again."""
    monkeypatch.setattr(failsafe, "multi_day_names", lambda: ("trend_momentum",))
    g0 = coid(0, strategy="trend_momentum")
    stop0 = {"id": "s0", "symbol": "A", "side": "sell", "type": "stop", "stop_price": "90", "client_order_id": g0,
             "status": "new", "qty": "5"}
    b = Broker(positions={"A": 10}, orders=[stop0], by_coid={g0: stop0})
    w = dog(broker=b, book=book(MD))
    w.protect(out := {}, [stop0])
    assert [(r.client_order_id, r.qty) for r in b.submitted] == [(coid(1, strategy="trend_momentum"), 5.0)]
    assert "stops_present" not in out


def test_protect_no_stop_for_a_one_share_sleeve_whose_position_is_gone(monkeypatch):
    monkeypatch.setattr(failsafe, "multi_day_names", lambda: ("trend_momentum",))
    b = Broker(positions={"A": 1})
    w = dog(broker=b, book=book(("trend_momentum", "A", 1.0, 90.0)))
    reads = iter([{"A": {"qty": "1"}}, {}])
    b.positions = lambda: next(reads)
    out = {}
    w.protect(out, [])
    assert b.submitted == [] and out["stops"] == []
    assert w.store.events[0][1]["failed"] == {"A": "position now 0 shares: no new stop"}


def test_protect_writes_an_event_when_only_the_alarms_change_and_not_again_while_they_stay(monkeypatch):
    monkeypatch.setattr(failsafe, "multi_day_names", lambda: ("trend_momentum",))
    clock = Clock()
    b = Broker(positions={"A": 10})
    s = Store()
    w = dog(broker=b, store=s, clock=clock, book=None)  # no book: an alarm, and the shares from the resting stops only
    w.protect(out := {}, [])
    assert out["stops"] == [] and len(s.events) == 1 and s.events[0][1]["alarms"]
    clock.t = NOW + timedelta(seconds=wd.PROTECT_EVERY_S)
    w.protect({}, [])
    assert len(s.events) == 1  # the same alarms: no second event
    # a failure each time is an event each time, also with the same alarms
    b2 = Broker(positions={"A": 10})
    b2.submit = lambda req: (_ for _ in ()).throw(RuntimeError("refused"))
    s2 = Store()
    clock2 = Clock()
    w2 = dog(broker=b2, store=s2, clock=clock2, book=book(MD))
    w2.protect({}, [])
    clock2.t = NOW + timedelta(seconds=wd.PROTECT_EVERY_S)
    w2.protect({}, [])
    assert len(s2.events) == 2


def _open(b, close=CLOSE):
    b.clock = lambda: {"is_open": True, "next_close": close.isoformat()}
    b.calendar = lambda day: None
    return b


def test_step_beats_the_engines_age_to_a_tenth_of_a_second_and_none_when_unreadable():
    b = _open(Broker())
    s = Store([{"ts": (NOW - timedelta(seconds=42.123)).isoformat()}])
    dog(broker=b, store=s).step()
    assert s.beats[-1] == ("watchdog", {"state": "watching", "engine_heartbeat_age_s": 42.1})
    s = Store(fail=True)
    dog(broker=_open(Broker()), store=s).step()
    assert s.beats[-1] == ("watchdog", {"state": "watching", "engine_heartbeat_age_s": None})


def test_step_recovered_says_the_age_to_a_tenth_of_a_second():
    s = Store([{"ts": (NOW - timedelta(seconds=600)).isoformat()}])
    w = dog(broker=_open(Broker()), store=s)
    w.step()
    s.rows = [{"ts": (NOW - timedelta(seconds=3.456)).isoformat()}]
    w.step()
    assert ("watchdog_recovered", {"heartbeat_age_s": 3.5}) in s.events


def test_step_an_open_orders_read_that_fails_with_a_long_reason_is_cut():
    b = _open(Broker())
    b.open_orders = lambda: (_ for _ in ()).throw(RuntimeError(LONG))
    out = dog(broker=b, store=Store([])).step()
    assert out["entry_read_failed"] == f"RuntimeError: {LONG}"[:200]


def _flatten_args(monkeypatch, *, now, age, tries, day=None):
    b = _open(Broker(), close=NOW + timedelta(minutes=5))
    store = Store([{"ts": (now - timedelta(seconds=age)).isoformat()}] if age != float("inf") else [])
    w = dog(broker=b, store=store, clock=Clock(now))
    w._flatten_tries = (day or now.date(), tries)
    seen = []
    monkeypatch.setattr(w, "_flatten", lambda today, attempt, out, deadman=None: seen.append((attempt, deadman)))
    w.step()
    return seen


def test_step_a_retry_stops_short_of_the_dead_man_only_if_the_dead_man_will_act(monkeypatch):
    close = NOW + timedelta(minutes=5)
    deadman = close - wd.DEADMAN_BEFORE_CLOSE  # 15:31 ET
    now = deadman - timedelta(seconds=40)
    # the first pass tries everything
    assert _flatten_args(monkeypatch, now=now, age=500, tries=0) == [(1, None)]
    # a retry, with the dead-man sure to act (the heartbeat will be older than DEADMAN_STALE_S by then)
    assert _flatten_args(monkeypatch, now=now, age=141, tries=1) == [(2, deadman)]
    # a retry when the heartbeat at the dead-man time is exactly DEADMAN_STALE_S: it may not act, no cutoff
    assert _flatten_args(monkeypatch, now=now, age=140, tries=1) == [(2, None)]
    # an unreadable heartbeat: the dead-man may not act either
    assert _flatten_args(monkeypatch, now=now, age=float("inf"), tries=1) == [(2, None)]


def test_step_the_flatten_tries_of_another_day_do_not_count(monkeypatch):
    close = NOW + timedelta(minutes=5)
    now = close - wd.DEADMAN_BEFORE_CLOSE - timedelta(seconds=40)
    assert _flatten_args(monkeypatch, now=now, age=500, tries=3, day=(now - timedelta(days=1)).date()) == [(1, None)]
