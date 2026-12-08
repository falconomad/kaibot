"""#546 (weekly mutation testing), target `orders` (engine/orders.py): `OrderManager._fold`, the replay of the
journal that rebuilds every order at start-up, entry kind by entry kind; and `_settle`, `unbooked`,
`unbooked_sold`. Written for the survivors of run 47654169044 (6 Dec 2026), most of them in `_fold`: a restart
that folds a field wrong rebuilds an order wrong, so each field the fold reads is pinned here."""

from __future__ import annotations

from datetime import UTC, datetime

from kaibot.engine.orders import OrderManager, St

C1 = "kb7-trend_momentum-B-20260803-target-1"
NOW = datetime(2026, 8, 3, 19, 53, tzinfo=UTC)


class Journal:
    def __init__(self, entries=()):
        self.rows = [(i, "t", k, dict(b)) for i, (k, b) in enumerate(entries)]

    def entries(self, kinds=()):
        return [r for r in self.rows if r[2] in kinds]

    def append(self, kind, body):
        self.rows.append((len(self.rows), "t", kind, dict(body)))
        return len(self.rows)


def om(*entries):
    return OrderManager(broker=None, journal=Journal(entries), now=lambda: NOW, run_id=7)


def intent(coid=C1, **kw):
    b = {"coid": coid, "strategy": "trend_momentum", "symbol": "B", "side": "buy", "qty": 23.0, "type": "limit",
         "tif": "cls", "limit": 101.0, "purpose": "target", "session": "2026-08-03", "meta": {"why": "x"},
         "created": "2026-08-03T19:50:00+00:00", "state": "filled"}
    return ("om_intent", {**b, **kw})


# ------------------------------------------------------------------ om_intent
def test_an_intent_makes_a_live_record_with_its_fields_but_never_its_state():
    m = om(intent())
    r = m.orders[C1]
    assert (r.strategy, r.symbol, r.side, r.qty, r.type, r.tif, r.limit, r.purpose, r.session, r.meta, r.created) == (
        "trend_momentum", "B", "buy", 23.0, "limit", "cls", 101.0, "target", "2026-08-03", {"why": "x"},
        "2026-08-03T19:50:00+00:00")
    assert r.state is St.INTENT  # the intent's own "state" is ignored: only om_state moves it
    assert m.live == {C1: r}
    assert m.bases == {"kb7-trend_momentum-B-20260803-target": 1}


def test_two_attempts_of_one_base_count_two():
    m = om(intent(), intent("kb7-trend_momentum-B-20260803-target-2"))
    assert m.bases == {"kb7-trend_momentum-B-20260803-target": 2} and set(m.live) == {
        C1, "kb7-trend_momentum-B-20260803-target-2"}


# ------------------------------------------------------------------ om_terms
def test_terms_change_stop_limit_and_qty_as_numbers():
    m = om(intent(), ("om_terms", {"coid": C1, "stop": "95.5", "limit": 102, "qty": "20"}))
    r = m.orders[C1]
    assert (r.stop, r.limit, r.qty) == (95.5, 102.0, 20.0) and isinstance(r.limit, float)


def test_terms_without_a_value_keep_the_old_and_an_unknown_order_is_ignored():
    m = om(intent(), ("om_terms", {"coid": C1, "stop": None, "limit": 99.0}), ("om_terms", {"coid": "x", "qty": 1}))
    r = m.orders[C1]
    assert (r.stop, r.limit, r.qty) == (None, 99.0, 23.0) and set(m.orders) == {C1}


# ------------------------------------------------------------------ om_state
def test_state_of_an_unknown_order_is_ignored():
    m = om(("om_state", {"coid": "x", "state": "filled", "order_id": "o1"}))
    assert m.orders == {} and m.by_id == {}


def test_a_terminal_state_leaves_live_and_a_working_one_comes_back():
    m = om(intent(), ("om_state", {"coid": C1, "state": "canceled"}))
    assert m.live == {} and m.orders[C1].state is St.CANCELED
    m = om(intent(), ("om_state", {"coid": C1, "state": "rejected", "reason": "lost: never reached the venue"}),
           ("om_state", {"coid": C1, "state": "accepted", "reason": "adopted"}))
    assert set(m.live) == {C1} and m.lost == set()


def test_state_copies_venue_reason_expiry_last_miss_and_misses():
    m = om(intent(), ("om_state", {"coid": C1, "state": "accepted", "venue": "new", "reason": "sent",
                                   "expires_at": "2026-08-03T20:00:00Z", "last_miss": "2026-08-03T19:51:00Z",
                                   "misses": "2"}))
    r = m.orders[C1]
    assert (r.venue, r.reason, r.expires_at, r.last_miss, r.misses) == (
        "new", "sent", "2026-08-03T20:00:00Z", "2026-08-03T19:51:00Z", 2)
    m = om(intent(), ("om_state", {"coid": C1, "state": "accepted", "venue": "new"}),
           ("om_state", {"coid": C1, "state": "accepted"}))
    assert m.orders[C1].venue == "new" and m.orders[C1].misses == 0  # absent keys keep their value


def test_a_rejected_lost_order_is_watched_and_any_other_state_is_not():
    m = om(intent(), ("om_state", {"coid": C1, "state": "rejected", "reason": "lost after 3 lookups"}))
    assert m.lost == {C1}
    m = om(intent(), ("om_state", {"coid": C1, "state": "rejected", "reason": "insufficient buying power"}))
    assert m.lost == set()
    m = om(intent(), ("om_state", {"coid": C1, "state": "canceled", "reason": "lost cause"}))
    assert m.lost == set()
    m = om(intent(), ("om_state", {"coid": C1, "state": "rejected"}))  # no reason at all
    assert m.lost == set()


def test_state_cum_waived_and_the_venues_terms():
    m = om(intent(), ("om_state", {"coid": C1, "state": "partially_filled", "cum": "10", "waived": "2",
                                   "qty": "25", "limit": "100.5", "stop": "90"}))
    r = m.orders[C1]
    assert (r.cum, r.waived, r.qty, r.limit, r.stop) == (10.0, 2.0, 25.0, 100.5, 90.0)
    m = om(intent(), ("om_state", {"coid": C1, "state": "accepted", "cum": None, "waived": None, "qty": None}))
    r = m.orders[C1]
    assert (r.cum, r.waived, r.qty) == (0.0, 0.0, 23.0)


def test_state_collects_every_venue_id_once_and_indexes_them():
    m = om(intent(), ("om_state", {"coid": C1, "state": "accepted", "order_id": "o1"}),
           ("om_state", {"coid": C1, "state": "accepted", "ids": ["o1", "leg2", None, ""], "order_id": "o2"}),
           ("om_state", {"coid": C1, "state": "accepted"}))
    r = m.orders[C1]
    assert r.ids == ["o1", "leg2", "o2"] and r.order_id == "o2"
    assert m.by_id == {"o1": C1, "leg2": C1, "o2": C1}


def test_state_records_a_replaces_client_id_once_as_an_alias_and_an_attempt():
    c2 = "kb7-trend_momentum-B-20260803-target-r1"
    m = om(intent(), ("om_state", {"coid": C1, "state": "accepted", "client_id": c2}),
           ("om_state", {"coid": C1, "state": "accepted", "client_id": c2}),
           ("om_state", {"coid": C1, "state": "accepted", "client_id": C1}))
    r = m.orders[C1]
    assert r.client_ids == [c2] and m.aliases == {c2: C1}
    assert m.bases == {"kb7-trend_momentum-B-20260803-target": 2}


# ------------------------------------------------------------------ fills
def fill(kind="fill", **kw):
    b = {"activity": "a1", "coid": C1, "qty": "10", "px": "100", "ts": "2026-08-03T19:55:00Z"}
    return (kind, {**b, **kw})


def test_a_fill_is_booked_on_its_order_and_marks_the_activity_seen():
    m = om(intent(), fill(), fill("om_fill", activity="a2", qty=3, px=110.0, ts="2026-08-03T19:54:00Z"))
    r = m.orders[C1]
    assert (r.booked, r.value) == (13.0, 1330.0) and r.avg == 1330.0 / 13.0
    assert m.seen == {"a1", "a2"}
    assert m.last_fill == datetime(2026, 8, 3, 19, 55, tzinfo=UTC)  # the latest, not the last folded


def test_a_fill_without_an_activity_or_of_an_unknown_order():
    m = om(intent(), fill(activity=None), fill(activity="a3", coid="other", ts=None),
           fill(activity="a4", coid=None, ts=None))
    assert m.orders[C1].booked == 0.0 and m.seen == {"a3", "a4"} and m.last_fill is None


def test_covered_marks_the_activity_seen():
    assert om(("om_covered", {"activity": "a9"})).seen == {"a9"}


def test_an_owner_booked_fill_is_remembered():
    m = om(intent(), fill(activity="owner:o1"), fill(activity="a2", coid="x"))
    assert m.owner_booked == {C1}
    assert om(intent(), fill()).owner_booked == set()


def test_a_failsafe_sales_sleeves_are_folded():
    sleeves = [["trend_momentum", "3"], ["mom_12_1_band", 2]]
    m = om(fill(activity="fs1", coid=None, strategy="trend_momentum", sleeves=sleeves),
           fill(activity="fs1", coid=None, strategy="mom_12_1_band", sleeves=sleeves),
           fill("om_fill", activity="fs2", coid=None, strategy="x", sleeves=sleeves))
    first, plan, done = m.failsafe_sales["fs1"]
    assert first["strategy"] == "trend_momentum" and plan == [("trend_momentum", 3.0), ("mom_12_1_band", 2.0)]
    assert done == {"trend_momentum", "mom_12_1_band"} and set(m.failsafe_sales) == {"fs1"}


# ------------------------------------------------------------------ _settle, unbooked, unbooked_sold
def test_a_finished_order_with_unbooked_fills_settles_until_booked_or_waived():
    m = om(intent(), ("om_state", {"coid": C1, "state": "filled", "cum": 23}))
    assert set(m.settling) == {C1} and m.unbooked("B") == 23.0
    m = om(intent(), ("om_state", {"coid": C1, "state": "filled", "cum": 23}), fill(qty=23))
    assert m.settling == {} and m.unbooked("B") == 0.0
    m = om(intent(), ("om_state", {"coid": C1, "state": "filled", "cum": 23, "waived": 23}))
    assert m.settling == {}
    m = om(intent(), ("om_state", {"coid": C1, "state": "partially_filled", "cum": 10}))
    assert m.settling == {}  # still working: not settling


def test_unbooked_by_strategy_and_session():
    m = om(intent(), ("om_state", {"coid": C1, "state": "filled", "cum": 23}), fill(qty=3))
    assert m.unbooked("B") == 20.0 and m.unbooked("B", "trend_momentum", "2026-08-03") == 20.0
    assert m.unbooked("C") == 0.0 and m.unbooked("B", "other") == 0.0 and m.unbooked("B", session="2026-08-04") == 0


def test_unbooked_sold_waits_for_todays_order_and_counts_old_sales_only():
    sale = "kb7-trend_momentum-B-20260731-target-1"
    m = om(intent(sale, side="sell", created="2026-07-31T19:50:00+00:00"),
           ("om_state", {"coid": sale, "state": "filled", "cum": 23}), fill(coid=sale, qty=3))
    assert m.unbooked_sold("B", "trend_momentum", NOW) == 20.0
    assert m.unbooked_sold("B", "other", NOW) is None
    m = om(intent(created="2026-07-31T19:50:00+00:00"), ("om_state", {"coid": C1, "state": "filled", "cum": 23}))
    assert m.unbooked_sold("B", "trend_momentum", NOW) == 0.0  # an old unbooked BUY: nothing sold
    m = om(intent(side="sell"), ("om_state", {"coid": C1, "state": "filled", "cum": 23}))
    assert m.unbooked_sold("B", "trend_momentum", NOW) is None  # today's: its activity is on its way
