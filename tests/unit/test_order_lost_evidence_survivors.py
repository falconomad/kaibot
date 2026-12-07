"""#546 (weekly mutation testing), target `orders` (engine/orders.py), second pass: `_lost_evidence` (the last reads
before an unconfirmed order is called lost), `_miss`, `lost_today`, `watching`, and the small helpers `_ts`,
`_ts_or_none`, `_num`, `_pos`, `_base`, `_attempt`, `_reason`, `_day_over`. Called directly on a manager over a
fake journal and venue. Written for the survivors of the branch trial 47801169221 (#1065), where `_lost_evidence`
held 16 of the 25 names its summary shows and `_ts` 6."""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from kaibot.broker.protocol import BrokerError
from kaibot.engine import orders as om_mod
from kaibot.engine.orders import (
    FILL_LOOKBACK,
    LOST,
    LOST_UNANSWERED,
    OrderManager,
    OrderRecord,
    St,
    _attempt,
    _base,
    _day_over,
    _num,
    _pos,
    _reason,
    _ts,
    _ts_or_none,
)

NOW = datetime(2026, 8, 3, 19, 53, tzinfo=UTC)  # 15:53 ET
CREATED = "2026-08-03T19:50:00+00:00"
C1 = "kb7-mom-B-20260803-target-1"


class Journal:
    def __init__(self):
        self.rows = []

    def entries(self, kinds=()):
        return [r for r in self.rows if r[2] in kinds]

    def append(self, kind, body):
        self.rows.append((len(self.rows), "t", kind, dict(body)))
        return len(self.rows)


class Venue:
    def __init__(self, open_orders=(), activities=(), orders=None, positions=None, fail=None):
        self._open, self._acts, self._orders = list(open_orders), list(activities), dict(orders or {})
        self._pos, self.fail = dict(positions or {}), fail or {}
        self.reads, self.after = [], None

    def _maybe(self, what):
        if what in self.fail:
            raise self.fail[what]

    def open_orders(self):
        self._maybe("open")
        return list(self._open)

    def activities(self, after, types=()):
        self._maybe("acts")
        self.after = (after, types)
        return list(self._acts)

    def order(self, oid):
        self.reads.append(oid)
        x = self._orders.get(oid)
        if isinstance(x, Exception):
            raise x
        return x

    def positions(self):
        self._maybe("pos")
        return {s: {"qty": str(q)} for s, q in self._pos.items()}


def manager(venue, position=None):
    return OrderManager(venue, Journal(), lambda: NOW, run_id=7, position=position)


def rec(side="buy", **kw):
    base = dict(coid=C1, strategy="mom", symbol="B", side=side, qty=10.0, state=St.UNKNOWN, created=CREATED)
    return OrderRecord(**{**base, **kw})


def fill(oid, side="buy", symbol="B", qty=10):
    return {"order_id": oid, "side": side, "symbol": symbol, "qty": str(qty)}


# ------------------------------------------------------------------ _lost_evidence
def test_listed_among_the_open_orders_under_its_id_or_an_alias():
    o = {"id": "o1", "client_order_id": C1}
    m = manager(Venue(open_orders=[{"client_order_id": "other"}, o]))
    assert m._lost_evidence(rec()) == (o, None)
    a = {"id": "o2", "client_order_id": "alias"}
    assert manager(Venue(open_orders=[a]))._lost_evidence(rec(client_ids=["alias"])) == (a, None)


def test_activities_are_read_from_a_little_before_the_intent():
    v = Venue()
    manager(v)._lost_evidence(rec())
    assert v.after == (_ts(CREATED) - FILL_LOOKBACK, ("FILL",))
    v = Venue()
    manager(v)._lost_evidence(rec(created=""))
    assert v.after == (None, ("FILL",))


def test_a_fill_on_an_order_carrying_its_client_id_is_the_order():
    o = {"id": "o1", "client_order_id": C1}
    v = Venue(activities=[fill("o1")], orders={"o1": o})
    assert manager(v)._lost_evidence(rec()) == (o, None)


def test_a_fill_nobody_can_name_holds_the_order_on_its_day_only():
    for o in (None, {"id": "o1"}, {"id": "o1", "client_order_id": ""}):
        v = Venue(activities=[fill("o1")], orders={"o1": o})
        assert manager(v)._lost_evidence(rec()) == (
            None, "a buy fill in B since the intent on order o1, which cannot be read")
        v = Venue(activities=[fill("o1")], orders={"o1": o})
        assert manager(v)._lost_evidence(rec(), over=True) == (None, None)
    v = Venue(activities=[fill("o1")], orders={"o1": BrokerError(404, "not found")})
    assert manager(v)._lost_evidence(rec())[1].startswith("a buy fill in B")


def test_fills_that_are_not_this_orders_are_passed_over_once_each():
    named = {"id": "o3", "client_order_id": "kb7-other-B-20260803-target-1"}
    v = Venue(activities=[{"order_id": "", "side": "buy", "symbol": "B"}, fill("o2", symbol="C"),
                          fill("o4", side="sell"), fill("o3"), fill("o3"), fill("o9")],
              orders={"o3": named, "o9": named})
    m = manager(v)
    m.by_id["o9"] = "known"  # a venue id the manager already knows
    assert m._lost_evidence(rec()) == (None, None)
    assert v.reads == ["o3"]


def test_a_failing_order_read_other_than_404_is_the_venue_unread():
    v = Venue(activities=[fill("o1")], orders={"o1": BrokerError(500, "boom")})
    assert manager(v)._lost_evidence(rec()) == (None, "the venue could not be read (500: boom)")


def test_the_venue_unreadable_is_never_lost():
    v = Venue(fail={"open": BrokerError(503, "down")})
    assert manager(v)._lost_evidence(rec()) == (None, "the venue could not be read (503: down)")
    v = Venue(fail={"acts": ValueError("x" * 200)})
    assert manager(v)._lost_evidence(rec()) == (None, f"the venue could not be read (ValueError: {'x' * 120})")
    v = Venue(fail={"pos": RuntimeError("pos")})
    assert manager(v, position=lambda s: 0.0)._lost_evidence(rec()) == (
        None, "the venue could not be read (RuntimeError: pos)")
    v = Venue(fail={"open": BrokerError(503, "down")})
    assert manager(v)._lost_evidence(rec(), over=True)[1].startswith("the venue could not be read")


def test_a_buy_the_position_cannot_explain_holds_the_order():
    v = Venue(positions={"B": 25})
    m = manager(v, position=lambda s: 15.0)
    assert m._lost_evidence(rec()) == (None, "the venue's position in B is 25, the ledger and the known fills give 15")
    assert m._lost_evidence(rec(), over=True) == (None, None)  # after its day: no longer evidence
    assert manager(Venue(positions={"B": 15}), position=lambda s: 15.0)._lost_evidence(rec()) == (None, None)
    assert manager(Venue(positions={"B": 5}), position=lambda s: 15.0)._lost_evidence(rec()) == (None, None)
    assert manager(Venue(), position=lambda s: None)._lost_evidence(rec()) == (None, None)  # not known now
    assert manager(Venue(positions={"B": 25}))._lost_evidence(rec()) == (None, None)  # no position reader


def test_a_sale_the_position_cannot_explain_holds_the_order():
    m = manager(Venue(positions={"B": 5}), position=lambda s: 15.0)
    assert m._lost_evidence(rec("sell")) == (
        None, "the venue's position in B is 5, the ledger and the known fills give 15")
    assert manager(Venue(), position=lambda s: 15.0)._lost_evidence(rec("sell"))[1].startswith(
        "the venue's position in B is 0,")
    assert manager(Venue(positions={"B": 25}), position=lambda s: 15.0)._lost_evidence(rec("sell")) == (None, None)


def test_the_known_orders_unbooked_fills_explain_the_position():
    m = manager(Venue(positions={"B": 25}), position=lambda s: 15.0)
    other = OrderRecord(coid="kb7-mom-B-20260803-target-2", strategy="mom", symbol="B", side="buy", qty=10.0,
                        state=St.FILLED, cum=10.0, booked=0.0)
    m.orders[other.coid] = other
    assert m._lost_evidence(rec()) == (None, None)  # 15 + 10 not yet booked = 25
    sale = OrderRecord(coid="s", strategy="mom", symbol="B", side="sell", qty=4.0, state=St.FILLED, cum=4.0,
                       booked=1.0)
    m.orders[sale.coid] = sale
    assert m._lost_evidence(rec()) == (
        None, "the venue's position in B is 25, the ledger and the known fills give 22")
    elsewhere = OrderRecord(coid="e", strategy="mom", symbol="C", side="buy", qty=4.0, cum=4.0, booked=0.0)
    m.orders.pop("s")
    m.orders["e"] = elsewhere
    assert m._lost_evidence(rec()) == (None, None)
    r = rec(cum=5.0)  # the order itself is not counted
    m.orders[r.coid] = r
    assert m._lost_evidence(r) == (None, None)


# ------------------------------------------------------------------ _miss, lost_today, watching
def test_miss_calls_an_unanswered_order_lost_after_two_lookups_and_the_lag_window():
    m = manager(Venue())
    r = rec(created=(NOW - timedelta(seconds=120)).isoformat(), misses=1)
    m.orders[r.coid] = r
    m._miss(r)
    assert r.state is St.REJECTED and r.reason == LOST_UNANSWERED and r.misses == 2
    assert r.last_miss == NOW.isoformat() and m.lost == {r.coid}
    r2 = rec(coid="kb7-mom-B-20260803-target-2", state=St.INTENT, created=(NOW - timedelta(seconds=300)).isoformat(),
             misses=1)
    m.orders[r2.coid] = r2
    m._miss(r2)
    assert r2.reason == LOST  # an intent without a submit of this process


def test_miss_counts_only_with_time_between_and_waits_for_the_window():
    m = manager(Venue())
    r = rec(created=(NOW - timedelta(seconds=119)).isoformat(), misses=1)
    m.orders[r.coid] = r
    m._miss(r)
    assert r.state is St.UNKNOWN and r.misses == 2  # too young: counted, not lost
    r = rec(created=(NOW - timedelta(seconds=500)).isoformat(), misses=0)
    m.orders[r.coid] = r
    m._miss(r)
    assert r.state is St.UNKNOWN and r.misses == 1
    r = rec(created=(NOW - timedelta(seconds=500)).isoformat(), misses=1,
            last_miss=(NOW - timedelta(seconds=29)).isoformat())
    m.orders[r.coid] = r
    m._miss(r)
    assert r.misses == 1  # looked a moment ago: says nothing new
    r = rec(created="", misses=1, last_miss=(NOW - timedelta(seconds=30)).isoformat())
    m.orders[r.coid] = r
    m._miss(r)
    assert r.state is St.REJECTED  # no intent time: old


def test_miss_with_evidence_is_not_lost_and_found_is_adopted():
    m = manager(Venue(fail={"open": BrokerError(503, "down")}))
    r = rec(created=(NOW - timedelta(seconds=500)).isoformat(), misses=1)
    m.orders[r.coid] = r
    m._miss(r)
    assert r.state is St.UNKNOWN and r.reason == "not lost: the venue could not be read (503: down)"
    assert m.errors == [(r.coid, "not lost: the venue could not be read (503: down)")]
    o = {"id": "o1", "client_order_id": C1, "status": "new", "qty": "10"}
    m = manager(Venue(open_orders=[o]))
    r = rec(created=(NOW - timedelta(seconds=500)).isoformat(), misses=1)
    m.orders[r.coid] = r
    m._miss(r)
    assert r.order_id == "o1" and r.state is St.ACCEPTED


def test_miss_of_a_confirmed_order_only_counts():
    m = manager(Venue())
    r = rec(state=St.ACCEPTED, created=(NOW - timedelta(seconds=500)).isoformat(), misses=5)
    m.orders[r.coid] = r
    m._miss(r)
    assert r.state is St.ACCEPTED and r.misses == 6


def test_lost_today_only_an_unanswered_order_of_the_sleeve_and_side_on_its_day():
    m = manager(Venue())
    r = rec(state=St.REJECTED, reason=LOST_UNANSWERED)
    m.orders[r.coid], m.lost = r, {r.coid}
    assert m.lost_today("B", "mom", "buy", NOW) is r
    assert m.lost_today("B", "mom", "sell", NOW) is None and m.lost_today("C", "mom", "buy", NOW) is None
    assert m.lost_today("B", "other", "buy", NOW) is None
    assert m.lost_today("B", "mom", "buy", NOW + timedelta(days=1)) is None
    r.reason = LOST
    assert m.lost_today("B", "mom", "buy", NOW) is None
    r.reason, r.purpose = LOST_UNANSWERED, "stop"
    assert m.lost_today("B", "mom", "buy", NOW) is None


def test_watching_a_lost_order_for_three_days():
    m = manager(Venue())
    r = rec(created=(NOW - timedelta(days=3)).isoformat())
    m.orders[r.coid], m.lost = r, {r.coid}
    assert m.watching()
    r.created = (NOW - timedelta(days=3, seconds=1)).isoformat()
    assert not m.watching()
    r.created = ""
    assert not m.watching()
    m.lost = {"gone"}
    assert not m.watching()


# ------------------------------------------------------------------ helpers
def test_ts_reads_iso_text_with_z_and_naive_times_as_utc():
    assert _ts("2026-08-03T19:50:00Z") == datetime(2026, 8, 3, 19, 50, tzinfo=UTC)
    assert _ts("2026-08-03T19:50:00") == datetime(2026, 8, 3, 19, 50, tzinfo=UTC)
    naive = datetime(2026, 8, 3, 19, 50)
    assert _ts(naive) == datetime(2026, 8, 3, 19, 50, tzinfo=UTC)
    aware = datetime(2026, 8, 3, 15, 50, tzinfo=om_mod._NY)
    assert _ts(aware) is aware
    assert _ts("2026-08-03T15:50:00-04:00").utcoffset() == timedelta(hours=-4)
    with pytest.raises(ValueError):
        _ts("not a time")


def test_ts_or_none():
    assert _ts_or_none("2026-08-03T19:50:00Z") == datetime(2026, 8, 3, 19, 50, tzinfo=UTC)
    assert _ts_or_none("garbage") is None and _ts_or_none(None) is None and _ts_or_none(3) is None


def test_num_pos_base_attempt_reason():
    assert _num("2.5") == 2.5 and _num(3) == 3.0 and _num(None) is None and _num("x") is None and _num([]) is None
    assert _pos("2.5") == 2.5 and _pos(1) == 1.0
    for v in ("0", 0, -1, "nan", math.inf, True, None, "x", [1]):
        assert _pos(v) is None
    assert _base("kb7-mom-B-20260803-target-12") == "kb7-mom-B-20260803-target"
    assert _attempt("kb7-mom-B-20260803-target-12") == 12 and _attempt("kb7-x-r1") == 0
    assert _reason(BrokerError(422, "x" * 300)) == "x" * 160
    assert _reason(BrokerError(422, "")) == str(BrokerError(422, ""))[:160]


def test_day_over_is_new_york_days():
    r = SimpleNamespace(created="2026-08-04T03:00:00+00:00")  # 23:00 ET on 3 Aug
    assert not _day_over(r, datetime(2026, 8, 4, 3, 59, tzinfo=UTC))
    assert _day_over(r, datetime(2026, 8, 4, 4, 0, tzinfo=UTC))  # midnight ET
    assert _day_over(SimpleNamespace(created=""), NOW)
