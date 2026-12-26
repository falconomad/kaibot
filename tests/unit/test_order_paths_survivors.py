"""#546 (weekly mutation testing), target `orders` (engine/orders.py), fourth pass: the paths an order takes through
the manager that #1065, #1074 and #1089 did not reach: `adopt_order`, `resend`, `_send_lost_again`, `submit`,
`_adopt`, `_poll`, `_claim`, `_gone_from_open`, `_miss`, `_lost_evidence`, `read_fills` and the rest of `_fold`.
Called on a manager over the fake journal and venue of test_order_lost_evidence_survivors.py, with a venue that also
takes orders."""

from __future__ import annotations

import dataclasses
from datetime import timedelta

import pytest
from test_order_helpers_survivors import Desk
from test_order_lost_evidence_survivors import C1, NOW, Journal, rec

from kaibot.broker.protocol import BrokerError, OrderRequest
from kaibot.engine.orders import (
    FILL_LOOKBACK,
    LOST,
    LOST_UNANSWERED,
    LOST_WATCH,
    OrderBlocked,
    OrderManager,
    St,
)
from kaibot.engine.state import Trading, TradingState

HALTED = lambda: Trading(TradingState.HALTED, "halt")  # noqa: E731


class Venue(Desk):
    """The fake venue, which also takes orders: `answer` (an order view, or an exception to raise) per client id."""

    def __init__(self, *a, answer=None, **kw):
        super().__init__(*a, **kw)
        self.answer, self.sent = answer, []

    def submit(self, req):
        self.sent.append(req)
        a = self.answer(req) if callable(self.answer) else self.answer
        if isinstance(a, Exception):
            raise a
        return a


def mgr(venue=None, gate=None, journal=None, position=None, now=NOW):
    return OrderManager(venue or Venue(), journal or Journal(), lambda: now, run_id=7, gate=gate, position=position)


def put(m, r):
    m.orders[r.coid] = r
    if r.open:
        m.live[r.coid] = r
    if r.order_id:
        m.by_id[r.order_id] = r.coid
    return r


def view(oid="v1", status="new", qty="10", filled="0", cid=C1, **kw):
    return {"id": oid, "client_order_id": cid, "status": status, "qty": qty, "filled_qty": filled, **kw}


def states(m):
    """The journalled `om_state` bodies, in order."""
    return [b for _, _, k, b in m.journal.rows if k == "om_state"]


def err(status, body="nope"):
    return BrokerError(status, body, f"broker {status}")


# ------------------------------------------------------------------ adopt_order
ADOPTED = view(oid="s1", cid="kbdm-md-B-20260803-dmstop.g0", status="new", symbol="B", side="sell", type="stop_limit",
               time_in_force="day", limit_price="9.5", stop_price="9.8", created_at="2026-08-03T14:00:00Z")


def test_an_adopted_order_is_journalled_with_the_venues_terms():
    m = mgr()
    r = m.adopt_order(ADOPTED, strategy="md", purpose="stop", session="2026-08-03", meta={"k": 1})
    intent = [b for _, _, k, b in m.journal.rows if k == "om_intent"]
    assert intent == [{"coid": ADOPTED["client_order_id"], "strategy": "md", "symbol": "B", "side": "sell",
                       "qty": 10.0, "type": "stop_limit", "tif": "day", "limit": 9.5, "stop": 9.8, "purpose": "stop",
                       "session": "2026-08-03", "meta": {"k": 1, "adopted": True},
                       "created": "2026-08-03T14:00:00Z"}]
    assert (r.type, r.tif, r.limit, r.stop, r.session, r.meta, r.created) == (
        "stop_limit", "day", 9.5, 9.8, "2026-08-03", {"k": 1, "adopted": True}, "2026-08-03T14:00:00Z")
    assert r.state is St.ACCEPTED and r.order_id == "s1" and m.by_id["s1"] == r.coid
    again = mgr(journal=m.journal).get(r.coid)  # a restart folds the same record
    assert dataclasses.asdict(again) == dataclasses.asdict(r)


def test_an_adopted_order_without_its_terms_is_a_gtc_stop_of_now():
    bare = {k: v for k, v in ADOPTED.items() if k not in ("type", "time_in_force", "created_at")}
    m = mgr()
    r = m.adopt_order(bare, strategy="md", purpose="stop", session="2026-08-03")
    assert (r.type, r.tif, r.created, r.meta) == ("stop", "gtc", NOW.isoformat(), {"adopted": True})


def test_the_same_client_id_adopted_twice_is_the_same_order():
    m = mgr()
    r = m.adopt_order(ADOPTED, strategy="md", purpose="stop", session="2026-08-03")
    n = len(m.journal.rows)
    assert m.adopt_order({**ADOPTED, "qty": "99"}, strategy="x", purpose="y", session="z") is r
    assert len(m.journal.rows) == n and r.qty == 10.0


# ------------------------------------------------------------------ resend (#775)
def orphan(**kw):
    return rec(**{"state": St.INTENT, "last_miss": "2026-08-03T19:51:00+00:00", "purpose": "target",
                  "session": "2026-08-03", **kw})


def test_resend_sends_the_journalled_order_under_its_own_client_id():
    v = Venue(answer=view())
    m = mgr(v)
    r = put(m, orphan(type="limit", limit=10.5))
    assert m.resend(C1) is r
    assert v.sent == [r.request()] and v.sent[0].client_order_id == C1
    assert [(b["state"], b.get("reason")) for b in states(m)] == [
        ("intent", "resent: the intent of a process that died, never answered"), ("accepted", None)]
    assert r.state is St.ACCEPTED and r.order_id == "v1"


def test_resend_of_a_record_that_is_not_resendable_sends_nothing():
    v = Venue(answer=view())
    m = mgr(v)
    r = put(m, orphan(last_miss=None))
    assert m.resend(C1) is r and v.sent == [] and m.journal.rows == []


def test_resend_goes_through_the_trading_gate():
    v = Venue(answer=view())
    m = mgr(v, gate=HALTED)
    r = put(m, orphan())
    m.resend(C1)
    assert v.sent == [] and r.state is St.REJECTED and r.reason.startswith("lost: 403: trading halted")


@pytest.mark.parametrize("body, state, reason", [
    ("bad qty", St.REJECTED, "422: bad qty"),
    (None, St.REJECTED, "422: broker 422"),
    ("client_order_id must be unique", St.UNKNOWN, "422: client_order_id must be unique"),
])
def test_resend_refused(body, state, reason):
    m = mgr(Venue(answer=BrokerError(422, body, "broker 422")))
    r = put(m, orphan())
    m.resend(C1)
    assert (r.state, r.reason) == (state, reason)


@pytest.mark.parametrize("e, reason", [(err(503, "down"), "503: down"), (err(429, "slow"), "429: slow"),
                                       (TimeoutError("cut"), "TimeoutError: cut")])
def test_resend_without_an_answer_is_unknown_with_why(e, reason):
    m = mgr(Venue(answer=e))
    r = put(m, orphan())
    m.resend(C1)
    assert (r.state, r.reason) == (St.UNKNOWN, reason)


# ------------------------------------------------------------------ _send_lost_again (#944), through submit
def lost(m, side="sell", **kw):
    return put(m, rec(**{"side": side, "state": St.REJECTED, "reason": LOST, "misses": 2, "type": "limit",
                         "limit": 10.0, "session": "2026-08-03", "last_miss": "2026-08-03T19:51:00+00:00", **kw}))


def again(qty=10, limit=10.0, stop=None, side="sell", symbol="B"):
    return OrderRequest(symbol, side, qty, "limit", "day", C1, limit, stop)


def send(m, req=None, **kw):
    return m.submit(req or again(), strategy="mom", purpose="target", session="2026-08-03", **kw)


RESENT = "resent: called lost; sent again under its own client id (the venue refuses a duplicate)"


def test_a_lost_order_is_sent_again_under_its_own_id_journalled_first():
    v = Venue(answer=view())
    m = mgr(v)
    r = lost(m)
    assert send(m) is r and len(v.sent) == 1 and v.sent[0].client_order_id == C1
    assert states(m)[0] == {"coid": C1, "state": "intent", "reason": RESENT, "misses": 0, "last_miss": None}
    assert [k for _, _, k, _ in m.journal.rows] == ["om_state", "om_state"]  # the same terms: no om_terms
    assert r.state is St.ACCEPTED


def test_a_lost_order_sent_again_without_an_answer_counts_its_lookups_from_zero():
    m = mgr(Venue(answer=err(503, "down")))
    r = lost(m)
    send(m)
    assert (r.state, r.reason, r.misses) == (St.UNKNOWN, "503: down", 0)


def test_a_lost_order_sent_again_clears_its_last_miss_in_the_record_and_the_journal_1119():
    """#1119: `last_miss=None` reaches the journal, so a restart's fold agrees with the running process, and a
    kill right after the intent leaves an orphan that waits for a new lookup by client id before `resend`."""
    m = mgr(Venue(answer=err(503, "down")))
    r = lost(m)
    send(m)
    assert r.last_miss is None and r.misses == 0
    for upto in (len(m.journal.rows), 1):  # a restart's fold; and a kill right after the intent was journalled
        folded = mgr()
        lost(folded)
        for _, _, k, b in m.journal.rows[:upto]:
            folded._fold(k, b)
        assert folded.orders[C1].last_miss is None
    assert folded.orders[C1].state is St.INTENT and not OrderManager.resendable(folded.orders[C1])


def test_other_none_values_are_still_left_out_of_the_journal_1119():
    m = mgr()
    r = lost(m)
    m._state(r, St.UNKNOWN, reason=None, venue=None, last_miss=None)
    assert states(m)[-1] == {"coid": C1, "state": "unknown", "last_miss": None}
    assert r.reason == LOST


@pytest.mark.parametrize("req, terms", [
    (again(qty=12), {"qty": 12}),
    (again(limit=10.4), {"limit": 10.4}),
    (again(stop=9.0), {"stop": 9.0}),
    (again(qty=12, limit=1.0, stop=1.0), {"qty": 12, "limit": 1.0, "stop": 1.0}),
])
def test_a_lost_order_sent_again_takes_the_callers_new_terms(req, terms):
    v = Venue(answer=view(qty=str(req.qty)))
    m = mgr(v)
    r = lost(m, limit=None if terms.get("limit") == 1.0 else 10.0)
    send(m, req)
    assert [b for _, _, k, b in m.journal.rows if k == "om_terms"] == [{"coid": C1, **terms}]
    sent = v.sent[0]
    assert (sent.qty, sent.limit_price, sent.stop_price) == (req.qty, req.limit_price, req.stop_price)
    assert (r.qty, r.limit, r.stop) == (req.qty, req.limit_price, req.stop_price)


def test_a_lost_order_waits_for_another_unconfirmed_order_in_its_symbol_unless_told_not_to():
    v = Venue(answer=view())
    m = mgr(v)
    lost(m)
    put(m, rec(coid="kb7-other-B-20260803-target-1", state=St.UNKNOWN))
    with pytest.raises(OrderBlocked, match="kb7-other-B-20260803-target-1"):
        send(m)
    assert v.sent == []
    send(m, override_block=True)
    assert len(v.sent) == 1


def test_a_lost_order_sent_again_goes_through_the_trading_gate():
    v = Venue(answer=view())
    m = mgr(v, gate=HALTED)
    r = lost(m, side="buy", reason=LOST)
    send(m, again(side="buy"))
    assert v.sent == [] and r.state is St.REJECTED and r.reason.startswith("lost: 403: trading halted")


@pytest.mark.parametrize("e, state, reason", [
    (err(422, "bad qty"), St.REJECTED, "422: bad qty"),
    (err(422, "client_order_id must be unique"), St.UNKNOWN, "422: client_order_id must be unique"),
    (err(429, "slow"), St.REJECTED, "lost: 429: not taken (rate limit) on the resend"),
    (err(500, "oops"), St.UNKNOWN, "500: oops"),
])
def test_a_lost_order_sent_again_and_refused(e, state, reason):
    m = mgr(Venue(answer=e))
    r = lost(m)
    send(m)
    assert (r.state, r.reason) == (state, reason)


# ------------------------------------------------------------------ _poll
def working(**kw):
    return rec(**{"state": St.ACCEPTED, "order_id": "v1", "ids": ["v1"], **kw})


def test_an_order_without_a_venue_id_is_polled_by_its_client_id():
    v = Venue(by_coid={C1: view(oid="v9", status="filled", filled="10")})
    m = mgr(v)
    r = put(m, working(order_id=None, ids=[]))
    m._poll(r)
    assert v.lookups == [C1] and v.reads == []
    assert (r.state, r.order_id, r.cum) == (St.FILLED, "v9", 10.0)


def test_a_poll_answered_404_is_a_miss_not_an_error():
    m = mgr(Venue(orders={"v1": err(404, "gone")}))
    r = put(m, working(state=St.SUBMITTED))
    m._poll(r)
    assert m.errors == [] and r.misses == 1 and r.last_miss == NOW.isoformat()


def test_a_failed_poll_of_a_working_order_is_an_error_and_nothing_else():
    """Only a cancel asked for is confirmed from the other reads (#926): a working order stays as it is."""
    m = mgr(Venue(orders={"v1": err(503, "down")}))
    r = put(m, working())
    m._poll(r)
    assert m.errors == [(C1, "poll: 503: down")] and r.state is St.ACCEPTED and states(m) == []


def test_a_failed_poll_of_a_cancel_is_confirmed_from_the_open_orders_and_the_activities():
    m = mgr(Venue(orders={"v1": err(503, "down")}))
    r = put(m, working(state=St.PENDING_CANCEL))
    m._poll(r)
    assert m.errors == [] and r.state is St.CANCELED


def test_a_cancel_answered_by_a_replacement_follows_it():
    v = Venue(orders={"v1": view(status="replaced", replaced_by="v2"), "v2": view(oid="v2", status="canceled")})
    m = mgr(v)
    r = put(m, working(state=St.PENDING_CANCEL))
    m._poll(r)
    assert v.cancels == [] and r.state is St.CANCELED and r.order_id == "v2"


@pytest.mark.parametrize("status, state", [("canceled", St.CANCELED), ("filled", St.FILLED),
                                           ("expired", St.EXPIRED), ("rejected", St.REJECTED)])
def test_a_cancel_ends_with_the_venues_final_word(status, state):
    v = Venue(orders={"v1": view(status=status, filled="10" if status == "filled" else "0")})
    m = mgr(v)
    r = put(m, working(state=St.PENDING_CANCEL))
    m.cancel_asked[C1] = (NOW - timedelta(minutes=5), 1)
    m._poll(r)
    assert v.cancels == [] and r.state is state and C1 not in m.cancel_asked


def test_a_cancel_the_venue_never_got_is_sent_again_and_said_so():
    """No request of this process (a kill between the journal entry and the call): sent at once, as request 1."""
    v = Venue(orders={"v1": view(status="new")})
    m = mgr(v)
    r = put(m, working(state=St.PENDING_CANCEL))
    m._poll(r)
    assert v.cancels == ["v1"] and m.cancel_asked[C1] == (NOW, 1)
    assert m.errors == [(C1, "cancel sent again (request 1): the venue still shows the order new")]
    assert r.state is St.PENDING_CANCEL


# ------------------------------------------------------------------ _claim (#535)
def called_lost(m, **kw):
    r = put(m, rec(**{"state": St.REJECTED, "reason": LOST_UNANSWERED, **kw}))
    m.lost.add(r.coid)
    return r


def act(oid="v1", symbol="B", side="buy"):
    return {"id": "a1", "order_id": oid, "symbol": symbol, "side": side, "qty": "10", "price": "10"}


def test_a_fill_on_an_order_called_lost_is_adopted_with_why():
    v = Venue(orders={"v1": view(status="filled", filled="10")})
    m = mgr(v)
    r = called_lost(m)
    assert m._claim(act()) is r
    assert (r.state, r.reason, r.order_id) == (St.FILLED, "adopted: the venue filled order v1, called lost before",
                                               "v1")


def test_the_adoption_reason_is_cut_to_200_characters():
    oid = "v" * 300
    m = mgr(Venue(orders={oid: view(oid=oid, status="filled", filled="10")}))
    r = called_lost(m)
    assert m._claim(act(oid)) is r and len(r.reason) == 200


def test_a_fill_without_an_order_id_is_never_looked_up():
    v = Venue()
    m = mgr(v)
    called_lost(m)
    assert m._claim(act(oid=None)) is None and m._claim(act(oid="")) is None and v.reads == []


def test_a_venue_order_found_to_be_anothers_is_not_read_again():
    v = Venue(orders={"v1": view(cid="kb9-x-B-20260803-target-1")})
    m = mgr(v)
    r = called_lost(m)
    assert m._claim(act()) is None and "v1" in m.named and r.state is St.REJECTED
    assert m._claim(act()) is None and v.reads == ["v1"]


@pytest.mark.parametrize("a", [act(symbol="C"), act(side="sell")])
def test_only_a_fill_of_the_lost_orders_symbol_and_side_is_looked_up(a):
    v = Venue(orders={"v1": view()})
    m = mgr(v)
    called_lost(m)
    assert m._claim(a) is None and v.reads == []


def test_a_lost_order_is_watched_for_exactly_lost_watch():
    for age, read in ((LOST_WATCH, ["v1"]), (LOST_WATCH + timedelta(seconds=1), [])):
        v = Venue(orders={"v1": view(status="filled", filled="10")})
        m = mgr(v)
        called_lost(m, created=(NOW - age).isoformat())
        m._claim(act())
        assert v.reads == read


# ------------------------------------------------------------------ _lost_evidence: the position against the ledger
def other(coid, symbol="B", side="buy", cum=1.0, booked=0.0):
    return rec(coid=coid, symbol=symbol, side=side, state=St.FILLED, cum=cum, booked=booked)


def evidence(side, have, want, *others):
    m = mgr(Venue(positions={"B": have} if have else {}), position=lambda s: want)
    for x in others:
        put(m, x)
    return m._lost_evidence(rec(side=side))


def test_another_stocks_unbooked_fills_explain_nothing():
    assert evidence("buy", 15, 15.0, other("e", symbol="C", side="sell", cum=4.0)) == (None, None)
    assert evidence("sell", 15, 15.0, other("e", symbol="C", cum=4.0)) == (None, None)


def test_one_unbooked_share_of_a_known_order_explains_one_share():
    assert evidence("buy", 16, 15.0, other("o", cum=1.0)) == (None, None)


def test_one_share_the_ledger_cannot_explain_holds_the_order():
    assert evidence("buy", 16, 15.0)[1] == "the venue's position in B is 16, the ledger and the known fills give 15"
    assert evidence("sell", 14, 15.0)[1] == "the venue's position in B is 14, the ledger and the known fills give 15"


def test_a_position_the_ledger_explains_holds_no_sale():
    assert evidence("sell", 15, 15.0) == (None, None)


# ------------------------------------------------------------------ _miss
def unconfirmed(**kw):
    return rec(**{"state": St.UNKNOWN, "misses": 1, "last_miss": (NOW - timedelta(minutes=1)).isoformat(), **kw})


def test_a_miss_with_evidence_counts_the_lookup_and_keeps_the_order_unknown():
    m = mgr(Venue(positions={"B": 25}), position=lambda s: 15.0)
    r = put(m, unconfirmed())
    m._miss(r)
    why = "not lost: the venue's position in B is 25, the ledger and the known fills give 15"
    assert (r.state, r.reason, r.misses, r.last_miss) == (St.UNKNOWN, why, 2, NOW.isoformat())
    assert m.errors == [(C1, why)]


def test_a_long_reason_not_to_call_an_order_lost_is_cut_to_200_characters():
    m = mgr(Venue(fail={"open": err(503, "x" * 300)}))
    r = put(m, unconfirmed())
    m._miss(r)
    assert r.reason.startswith("not lost: the venue could not be read (503: xxx") and len(r.reason) == 200
    assert m.errors == [(C1, r.reason)]


# ------------------------------------------------------------------ read_fills
def fa(aid, oid="v1", qty="10", price="10", symbol="B", side="buy", ts="2026-08-03T19:52:00Z"):
    return {"id": aid, "order_id": oid, "symbol": symbol, "side": side, "qty": qty, "price": price,
            "transaction_time": ts}


def booked(m):
    return [b["activity"] for _, _, k, b in m.journal.rows if k == "fill"]


def test_fills_are_read_from_a_little_before_the_last_one_booked():
    v = Venue()
    m = mgr(v)
    m.read_fills()
    # #1564 (audit 6, R6-6): a journal that booked no fill and has no order reads from now, less the lookback (not
    # the account's first fill)
    assert v.after == (NOW - FILL_LOOKBACK, ("FILL",))
    m.last_fill = NOW
    m.read_fills()
    assert v.after == (NOW - FILL_LOOKBACK, ("FILL",))


def test_a_fill_not_yet_attributed_is_read_again_from_its_own_time():
    v = Venue()
    m = mgr(v)
    m.last_fill = NOW
    early = NOW - timedelta(hours=2)
    m.foreign = {"x": {"transaction_time": early.isoformat()}, "y": {"transaction_time": "not a time"},
                 "z": {"symbol": "B"}}
    m.read_fills()
    assert v.after[0] == early - FILL_LOOKBACK
    m.foreign = {"x": {"transaction_time": (NOW + timedelta(hours=1)).isoformat()}}  # later than the last fill
    m.read_fills()
    assert v.after[0] == NOW - FILL_LOOKBACK


def test_a_finished_orders_unbooked_fill_is_read_from_its_orders_start():
    v = Venue()
    m = mgr(v)
    m.last_fill = NOW
    r = put(m, rec(state=St.FILLED, cum=10.0, created=(NOW - timedelta(hours=3)).isoformat()))
    m._settle(r)
    m.read_fills()
    assert v.after[0] == NOW - timedelta(hours=3) - FILL_LOOKBACK


def test_activities_that_cannot_be_read_are_an_error():
    m = mgr(Venue(fail={"acts": err(503, "down")}))
    assert m.read_fills() == [] and m.errors == [("", "activities: 503: down")]


def test_every_skipped_activity_leaves_the_next_one_booked():
    m = mgr(Venue(activities=[
        "junk",  # not an object
        fa("dup"),  # booked before
        fa("bad", qty="-1"),  # refused
        fa("u1", oid="unknown"),  # on an order nobody knows
        fa("w1", symbol="C"),  # our order's id on another stock
        fa("good"),
    ]))
    put(m, working(state=St.PARTIAL, cum=10.0))
    m.seen.add("dup")
    assert [f.activity for f in m.read_fills()] == ["good"] and booked(m) == ["good"]
    assert set(m.foreign) == {"bad", "u1", "w1"}


def test_a_fill_attributed_later_leaves_the_unknown_ones():
    v = Venue(activities=[fa("a1", oid="v2")])
    m = mgr(v)
    r = put(m, working(cum=10.0))
    m.read_fills()
    assert set(m.foreign) == {"a1"} and booked(m) == []
    r.ids.append("v2")
    m.by_id["v2"] = r.coid
    m.read_fills()
    assert m.foreign == {} and booked(m) == ["a1"]


def test_an_activity_after_the_owners_booking_is_covered_not_booked_again():
    """#529: the owner booked the order's 10 shares from its view; the activity of those shares comes after all."""
    m = mgr(Venue(activities=[fa("late", qty="4"), fa("next")]))
    r = put(m, working(state=St.FILLED, cum=10.0, booked=10.0))
    m.owner_booked.add(r.coid)
    assert m.read_fills() == [] and booked(m) == []
    assert [b["activity"] for _, _, k, b in m.journal.rows if k == "om_covered"] == ["late", "next"]
    assert r.booked == 10.0


def test_an_activity_the_owners_booking_does_not_cover_is_booked():
    m = mgr(Venue(activities=[fa("rest", qty="4")]))
    r = put(m, working(state=St.FILLED, cum=10.0, booked=6.0))
    m.owner_booked.add(r.coid)
    assert [f.activity for f in m.read_fills()] == ["rest"] and r.booked == 10.0


def test_one_share_past_the_owners_booking_is_covered():
    m = mgr(Venue(activities=[fa("one", qty="1")]))
    r = put(m, working(state=St.FILLED, cum=10.0, booked=10.0))
    m.owner_booked.add(r.coid)
    assert m.read_fills() == [] and r.booked == 10.0


def test_a_booked_fill_carries_its_activity_time_and_session():
    m = mgr(Venue(activities=[{**fa("a1", qty="4", price="10.5"), "fees": "0.02"}]))
    put(m, working(state=St.PARTIAL, purpose="entry", session="2026-08-03"))
    fills = m.read_fills()
    assert [(f.coid, f.activity, f.symbol, f.side, f.qty, f.px, f.fees, f.ts, f.purpose) for f in fills] == [
        (C1, "a1", "B", "buy", 4.0, 10.5, 0.02, "2026-08-03T19:52:00Z", "entry")]
    assert [b for _, _, k, b in m.journal.rows if k == "fill"] == [{
        "run_id": 7, "coid": C1, "activity": "a1", "strategy": "mom", "symbol": "B", "side": "buy", "qty": 4.0,
        "px": 10.5, "fees": 0.02, "ts": "2026-08-03T19:52:00Z", "purpose": "entry", "session": "2026-08-03"}]
    assert m.last_fill.isoformat() == "2026-08-03T19:52:00+00:00"


# ------------------------------------------------------------------ submit
def test_submit_journals_the_whole_request_before_the_call():
    v = Venue(answer=view())
    m = mgr(v)
    req = OrderRequest("B", "buy", 10, "limit", "day", C1, 10.5, None, "oto", None, 9.0)
    r = m.submit(req, strategy="mom", purpose="entry", session="2026-08-03", meta={"k": 1})
    assert [b for _, _, k, b in m.journal.rows if k == "om_intent"] == [{
        "coid": C1, "strategy": "mom", "symbol": "B", "side": "buy", "qty": 10, "type": "limit", "tif": "day",
        "limit": 10.5, "order_class": "oto", "stop_loss": 9.0, "purpose": "entry", "session": "2026-08-03",
        "meta": {"k": 1}, "created": NOW.isoformat(), "run_id": 7}]
    assert v.sent == [req] and r.state is St.ACCEPTED


def test_submit_waits_for_an_unconfirmed_order_in_its_symbol_unless_told_not_to():
    v = Venue(answer=view())
    m = mgr(v)
    put(m, rec(coid="kb7-other-B-20260803-target-1", state=St.UNKNOWN))
    req = OrderRequest("B", "buy", 10, "market", "day", C1)
    with pytest.raises(OrderBlocked, match=r"^B: order kb7-other-B-20260803-target-1 is unknown"):
        m.submit(req, strategy="mom", purpose="entry", session="2026-08-03")
    assert v.sent == [] and m.journal.rows == []
    m.submit(req, strategy="mom", purpose="entry", session="2026-08-03", override_block=True)
    assert v.sent == [req]


def test_submit_goes_through_the_trading_gate():
    v = Venue(answer=view())
    m = mgr(v, gate=HALTED)
    r = m.submit(OrderRequest("B", "buy", 10, "market", "day", C1), strategy="mom", purpose="entry",
                 session="2026-08-03")
    assert v.sent == [] and r.state is St.REJECTED and r.reason.startswith("403: trading halted")


def test_submit_journals_a_brackets_take_profit():
    m = mgr(Venue(answer=view()))
    req = OrderRequest("B", "buy", 10, "market", "day", C1, None, None, "bracket", 12.0, 9.0)
    m.submit(req, strategy="mom", purpose="entry", session="2026-08-03")
    (intent,) = [b for _, _, k, b in m.journal.rows if k == "om_intent"]
    assert (intent["order_class"], intent["take_profit"], intent["stop_loss"]) == ("bracket", 12.0, 9.0)
    req = OrderRequest("C", "sell", 10, "stop_limit", "gtc", "kb7-mom-C-20260803-stop-1", 9.5, 9.8)
    m.submit(req, strategy="mom", purpose="stop", session="2026-08-03")
    r = m.get("kb7-mom-C-20260803-stop-1")
    intent = [b for _, _, k, b in m.journal.rows if k == "om_intent"][1]
    assert (intent["limit"], intent["stop"], intent["session"], intent["meta"]) == (9.5, 9.8, "2026-08-03", {})
    assert (r.type, r.tif, r.limit, r.stop) == ("stop_limit", "gtc", 9.5, 9.8)


@pytest.mark.parametrize("e, state, reason", [
    (err(422, "bad qty"), St.REJECTED, "422: bad qty"),
    (BrokerError(403, None, "broker 403"), St.REJECTED, "403: broker 403"),
    (err(422, "client_order_id must be unique"), St.UNKNOWN, "422: client_order_id must be unique"),
    (err(429, "slow"), St.REJECTED, "429: not taken (rate limit): slow"),
    (err(0, "timeout"), St.UNKNOWN, "0: timeout"),
    (ConnectionError("cut"), St.UNKNOWN, "ConnectionError: cut"),
])
def test_submit_refused_or_unanswered(e, state, reason):
    m = mgr(Venue(answer=e))
    r = m.submit(OrderRequest("B", "buy", 10, "market", "day", C1), strategy="mom", purpose="entry",
                 session="2026-08-03")
    assert (r.state, r.reason) == (state, reason)


# ------------------------------------------------------------------ _adopt
def test_a_view_without_its_own_quantity_is_read_against_the_records():
    m = mgr()
    r = put(m, rec(state=St.SUBMITTED))
    m._adopt(r, {"id": "v1", "client_order_id": C1, "status": "partially_filled", "filled_qty": "12"})
    assert r.state is St.UNKNOWN and f"order:{C1}" in m.invalid
    m._adopt(r, view(status="partially_filled", filled="4"))  # a readable view clears the refusal
    assert f"order:{C1}" not in m.invalid and (r.state, r.cum) == (St.PARTIAL, 4.0)


def test_a_brackets_legs_ids_are_the_orders_own():
    m = mgr(Venue(activities=[fa("a1", oid="leg2", side="sell", qty="10", price="12")]))
    r = put(m, rec(state=St.SUBMITTED))
    m._adopt(r, view(legs=[{"id": "leg1"}, {"id": "leg2"}]))
    assert set(r.ids) == {"v1", "leg1", "leg2"} and m.by_id["leg2"] == C1
    assert [f.activity for f in m.read_fills()] == ["a1"]


def test_a_status_word_the_manager_does_not_know_is_accepted():
    m = mgr()
    r = put(m, rec(state=St.SUBMITTED))
    m._adopt(r, view(status="something_new"))
    assert r.state is St.ACCEPTED and r.venue == "something_new"


def test_an_accepted_order_with_fills_is_partially_filled():
    m = mgr()
    r = put(m, rec(state=St.SUBMITTED))
    m._adopt(r, view(status="accepted", filled="1"))
    assert (r.state, r.cum) == (St.PARTIAL, 1.0)


def test_a_replacement_that_cannot_be_read_leaves_the_replaced_view():
    m = mgr(Venue(orders={"v2": err(503, "down")}))
    r = put(m, working())
    m._adopt(r, view(status="replaced", replaced_by="v2"))
    assert r.venue == "replaced" and r.order_id == "v1"


def test_an_adopted_view_gives_the_record_the_venues_word_terms_and_expiry():
    m = mgr()
    r = put(m, rec(state=St.UNKNOWN, misses=1, qty=10.0))
    m._adopt(r, view(status="new", qty="12", limit_price="10.5", stop_price="9.5",
                     expires_at="2026-08-03T20:00:00Z"))
    assert (r.state, r.venue, r.qty, r.limit, r.stop, r.expires_at, r.misses) == (
        St.ACCEPTED, "new", 12.0, 10.5, 9.5, "2026-08-03T20:00:00Z", 0)


# ------------------------------------------------------------------ _gone_from_open (#926)
def test_a_cancel_whose_reads_all_fail_is_not_confirmed():
    m = mgr(Venue(orders={"v1": err(503, "down")}, fail={"open": err(503, "down too")}))
    r = put(m, working(state=St.PENDING_CANCEL))
    m._poll(r)
    assert r.state is St.PENDING_CANCEL and m.errors == [(C1, "poll: 503: down")]


# ------------------------------------------------------------------ _fold
def test_a_client_id_a_replace_gave_counts_as_an_attempt_of_its_own_decision():
    m = mgr()
    r = put(m, working(coid="kbdm-md-B-20260803-dmstop.g0"))
    m._state(r, St.ACCEPTED, client_id="kb7-mom-B-20260803-stop-5")
    assert m.attempts("kb7-mom-B-20260803-stop") == 1
    assert m.owner("kb7-mom-B-20260803-stop-5") is r


def test_a_confirmed_cancel_counts_each_fill_of_the_order_once():
    """#926 and #1088: not among the open orders, so canceled or filled; the order's fills since the intent decide,
    an activity delivered twice counted once (activities without an id each count)."""
    acts = [fa("a1", qty="4"), fa("a2", qty="3"), fa("a1", qty="4"), {"order_id": "v1", "qty": "1"},
            {"order_id": "v1", "qty": "1"}, {"id": "a9", "order_id": "v1"}, fa("o1", oid="other", qty="5")]
    v = Venue(orders={"v1": err(503, "down")}, open_orders=[view(oid="x", cid="kb7-x-C-20260803-target-1")],
              activities=acts)
    m = mgr(v)
    r = put(m, working(state=St.PENDING_CANCEL))
    m.cancel_asked[C1] = (NOW, 1)
    m._poll(r)
    assert v.after == (NOW.replace(minute=50) - FILL_LOOKBACK, ("FILL",))  # from a little before the intent
    assert (r.state, r.venue, r.cum) == (St.CANCELED, "canceled", 9.0) and C1 not in m.cancel_asked
    assert r.reason == "canceled: not among the open orders, 9 of 10 filled by the activities (the order read " \
                       "failed: 503)"
    assert m.errors == []


def test_a_cancel_whose_fills_cover_the_order_is_filled():
    m = mgr(Venue(orders={"v1": err(503, "down")}, activities=[fa("a1", qty="6"), fa("a2", qty="4")]))
    r = put(m, working(state=St.PENDING_CANCEL))
    m._poll(r)
    assert (r.state, r.venue, r.cum) == (St.FILLED, "filled", 10.0)


def test_a_sales_cancel_waits_while_the_venue_holds_fewer_shares_than_the_ledger():
    """A fill whose activity is late: the venue already sold shares the ledger still has."""
    for have, state in ((6, St.PENDING_CANCEL), (10, St.CANCELED)):
        m = mgr(Venue(orders={"v1": err(503, "down")}, positions={"B": have}), position=lambda s: {"B": 10.0}[s])
        r = put(m, working(side="sell", state=St.PENDING_CANCEL))
        m._poll(r)
        assert r.state is state


def test_a_buys_cancel_does_not_wait_for_the_position():
    m = mgr(Venue(orders={"v1": err(503, "down")}, positions={"B": 6}), position=lambda s: 10.0)
    r = put(m, working(state=St.PENDING_CANCEL))
    m._poll(r)
    assert r.state is St.CANCELED


# ------------------------------------------------------------------ read_fills: what is refused is kept with why
def test_refused_activities_are_kept_with_why():
    from kaibot.broker.payloads import INVALID

    long = "z" * 300
    m = mgr(Venue(activities=["x" * 300, fa("bad", qty="-1"), fa(long, qty="-1"), fa("w1", symbol="C"),
                              fa(long + "w", symbol="C")]))
    put(m, working(state=St.PARTIAL))
    m.read_fills()
    assert m.invalid["activity:0"] == f"an activity is not an object: {'x' * 300!r}"[:200]
    assert m.invalid["bad"] == "activity bad: qty is not above zero: '-1'"
    assert m.foreign["bad"][INVALID] == "qty is not above zero: '-1'"
    assert len(m.invalid[long]) == 200 and m.foreign[long][INVALID] == "qty is not above zero: '-1'"
    why = f"activity w1: a buy of C on order {C1} (buy B)"
    assert m.invalid["w1"] == why and m.foreign["w1"][INVALID] == why
    assert len(m.invalid[long + "w"]) == 200 and m.foreign[long + "w"][INVALID] == m.invalid[long + "w"]
    assert m.invalid_count == 5 and None not in m.invalid


def test_a_covered_activity_is_journalled_with_its_order_shares_and_price():
    m = mgr(Venue(activities=[fa("late", qty="4", price="10.5")]))
    r = put(m, working(state=St.FILLED, cum=10.0, booked=10.0))
    m.owner_booked.add(r.coid)
    m.read_fills()
    assert [b for _, _, k, b in m.journal.rows if k == "om_covered"] == [
        {"coid": C1, "activity": "late", "qty": 4.0, "px": 10.5}]


def test_an_exception_without_an_answer_is_cut_to_160_characters():
    m = mgr(Venue(answer=TimeoutError("t" * 300)))
    r = put(m, orphan())
    m.resend(C1)
    assert r.reason == "TimeoutError: " + "t" * 160


def test_a_view_that_cannot_be_read_is_kept_with_why():
    m = mgr()
    r = put(m, rec(state=St.SUBMITTED))
    m._adopt(r, {"id": "v1", "client_order_id": C1, "status": "filled", "filled_qty": "12"})
    e = "filled_qty '12' is above the order's quantity 10"
    assert m.invalid[f"order:{C1}"] == f"order {C1}: {e}"
    assert (r.state, r.reason) == (St.UNKNOWN, f"the venue's answer cannot be read: {e}")
    r2 = put(m, rec(coid="kb7-mom-B-20260803-target-2", state=St.SUBMITTED))
    m._adopt(r2, {"id": "v2", "status": "filled", "filled_qty": "1" * 250})
    assert len(m.invalid[f"order:{r2.coid}"]) == 200 and len(r2.reason) == 200


def test_submit_cuts_an_unexpected_failure_to_160_characters():
    m = mgr(Venue(answer=TimeoutError("t" * 300)))
    r = m.submit(OrderRequest("B", "buy", 10, "market", "day", C1), strategy="mom", purpose="entry",
                 session="2026-08-03")
    assert (r.state, r.reason) == (St.UNKNOWN, "TimeoutError: " + "t" * 160)


def test_a_cancel_of_an_intent_without_a_time_reads_every_activity():
    v = Venue(orders={"v1": err(503, "down")}, activities=[fa("a1", qty="2")])
    m = mgr(v)
    r = put(m, working(state=St.PENDING_CANCEL, created=""))
    m._poll(r)
    assert v.after == (None, ("FILL",)) and (r.state, r.cum) == (St.CANCELED, 2.0)


@pytest.mark.parametrize("listed", [
    view(oid="v1", cid="another"),  # under its venue id
    view(oid="p1", cid="another", legs=[{"id": "v1", "client_order_id": "leg"}]),  # a leg of a listed order
    view(oid="v7", cid=C1),  # under its client id
])
def test_a_cancel_still_listed_among_the_open_orders_waits(listed):
    v = Venue(orders={"v1": err(503, "down")}, open_orders=[listed])
    m = mgr(v)
    r = put(m, working(state=St.PENDING_CANCEL))
    m.cancel_asked[C1] = (NOW, 1)  # asked a moment ago (#1462: not due for a resend yet)
    m._poll(r)
    assert r.state is St.PENDING_CANCEL and m.errors == [(C1, "poll: 503: down")] and v.cancels == []


@pytest.mark.parametrize("listed", [
    view(oid="v1", cid="another"),  # under its venue id
    view(oid="p1", cid="another", status="pending_cancel", legs=[{"id": "v1", "client_order_id": "leg"}]),
    view(oid="v7", cid=C1),  # under its client id
])
def test_a_cancel_listed_without_the_venues_pending_cancel_is_asked_again_1462(listed):
    """#1462: listed, and not `pending_cancel` at the venue, by a process that asked nothing (a restart): the venue
    never got the request, so it is asked again; the cancel still waits for a read to confirm it."""
    v = Venue(orders={"v1": err(503, "down")}, open_orders=[listed])
    m = mgr(v)
    r = put(m, working(state=St.PENDING_CANCEL))
    m._poll(r)
    assert r.state is St.PENDING_CANCEL and v.cancels == ["v1"] and m.cancel_asked[C1][1] == 1
    assert m.errors[0][1].startswith("cancel sent again (request 1): the open orders still list the order ")
    assert m.errors[1:] == [(C1, "poll: 503: down")]


def test_a_cancel_the_venue_lists_as_pending_cancel_is_not_asked_again_1462():
    v = Venue(orders={"v1": err(503, "down")}, open_orders=[view(status="pending_cancel")])
    m = mgr(v)
    r = put(m, working(state=St.PENDING_CANCEL))
    m._poll(r)
    assert r.state is St.PENDING_CANCEL and v.cancels == [] and m.errors == [(C1, "poll: 503: down")]


def cancel_of_a_sale(have, *others, fills=(), booked=0.0):
    """A sale whose cancel cannot be read: the ledger has 10 shares, the venue `have`."""
    v = Venue(orders={"v1": err(503, "down")}, positions={"B": have} if have is not None else {},
              activities=list(fills))
    m = mgr(v, position=lambda s: {"B": 10.0}[s])
    for x in others:
        put(m, x)
    r = put(m, working(side="sell", state=St.PENDING_CANCEL, booked=booked))
    m._poll(r)
    return r, m


def test_a_sales_cancel_with_no_position_at_the_venue_waits():
    r, m = cancel_of_a_sale(None)
    assert r.state is St.PENDING_CANCEL and m.errors == [(C1, "poll: 503: down")]


OTHERS = (rec(coid="ob", side="buy", state=St.FILLED, cum=6.0, booked=2.0),  # 4 bought, not booked yet
          rec(coid="os", side="sell", state=St.FILLED, cum=1.0, booked=0.0),  # 1 sold, not booked yet
          rec(coid="oc", symbol="C", side="buy", state=St.FILLED, cum=5.0, booked=0.0),  # another stock
          rec(coid="od", side="buy", state=St.FILLED, cum=3.0, booked=3.0))  # booked


def test_a_sales_cancel_counts_the_other_orders_unbooked_fills():
    """10 in the ledger, 4 bought and 1 sold not booked yet: the venue should hold 13."""
    r, _ = cancel_of_a_sale(13, *OTHERS)
    assert r.state is St.CANCELED
    r, m = cancel_of_a_sale(12, *OTHERS)
    assert r.state is St.PENDING_CANCEL and m.errors == [(C1, "poll: 503: down")]


def test_a_sales_cancel_counts_its_own_unbooked_fills():
    """10 in the ledger, 4 and 1 not booked as above, and 3 of this sale's own shares sold, 1 of them booked: 11."""
    own = [fa("s1", side="sell", qty="3")]
    r, _ = cancel_of_a_sale(11, *OTHERS, fills=own, booked=1.0)
    assert (r.state, r.cum) == (St.CANCELED, 3.0)
    r, _ = cancel_of_a_sale(10, *OTHERS, fills=own, booked=1.0)
    assert r.state is St.PENDING_CANCEL


def test_a_sales_cancel_waits_for_less_than_a_share_missing():
    assert cancel_of_a_sale(9.5)[0].state is St.PENDING_CANCEL
    assert cancel_of_a_sale(10)[0].state is St.CANCELED


def test_a_sales_cancel_with_the_last_share_gone_from_the_venue_waits():
    m = mgr(Venue(orders={"v1": err(503, "down")}), position=lambda s: 1.0)
    r = put(m, working(side="sell", qty=1.0, state=St.PENDING_CANCEL))
    m._poll(r)
    assert r.state is St.PENDING_CANCEL
