"""#546 (weekly mutation testing), target `orders` (engine/orders.py), third pass: the manager's smaller pieces that
#1065 and #1074 did not reach: `client_order_id`, `OrderRecord.request`, `working`, `owner`, `lost_attempt`,
`next_coid`, `replacement_coid`, `cancel`, `replace`, `replace_leg`, `resolve`, `recover`, `sync`, `snapshot`,
`_settle`, the attempt count of the journal fold, `invalid_count`, and `_attempt`. Called on a manager over a
fake journal and venue (those of test_order_lost_evidence_survivors.py)."""

from __future__ import annotations

import dataclasses

import pytest
from test_order_lost_evidence_survivors import C1, NOW, Journal, Venue, rec

from kaibot.broker.protocol import BrokerError, OrderRequest
from kaibot.engine.orders import COID_MAX, OrderBlocked, OrderManager, OrderRecord, St, _attempt, client_order_id
from kaibot.engine.state import Trading, TradingState


class Desk(Venue):
    """The fake venue, with the calls a replace, a cancel and a lookup by client id make."""

    def __init__(self, *a, by_coid=None, replace_answer=None, **kw):
        super().__init__(*a, **kw)
        self.by_coid, self.lookups = dict(by_coid or {}), []
        self.replaced, self.cancels = [], []
        self.replace_answer = replace_answer

    def order_by_client_id(self, coid):
        self.lookups.append(coid)
        x = self.by_coid.get(coid)
        if isinstance(x, Exception):
            raise x
        return x

    def replace(self, order_id, **kw):
        self.replaced.append((order_id, kw))
        if isinstance(self.replace_answer, Exception):
            raise self.replace_answer
        return self.replace_answer

    def cancel(self, order_id):
        self.cancels.append(order_id)


def mgr(venue=None, gate=None):
    return OrderManager(venue or Desk(), Journal(), lambda: NOW, run_id=7, gate=gate)


def put(m, r):
    m.orders[r.coid] = r
    if r.open:
        m.live[r.coid] = r
    return r


# ------------------------------------------------------------------ client_order_id, _attempt
def test_client_order_id_keeps_only_letters_digits_underscores_and_dots():
    assert client_order_id("7", "mo-m!x", "BRK.B", "2026-08-03", "re size", 2) == "kb7-momx-BRK.B-20260803-resize-2"


def test_client_order_id_cuts_each_part_to_its_length():
    c = client_order_id("1" * 20, "s" * 50, "Y" * 20, "2026-08-03-extra", "p" * 20, 3)
    assert c == f"kb{'1' * 12}-{'s' * 40}-{'Y' * 12}-20260803-{'p' * 16}-3"


def test_client_order_id_of_exactly_the_venues_limit_is_allowed():
    attempt = 10 ** 32  # 33 digits: the longest parts make the id 128 characters
    c = client_order_id("1" * 12, "s" * 40, "Y" * 12, "20260803", "p" * 16, attempt)
    assert len(c) == COID_MAX
    with pytest.raises(AssertionError):
        client_order_id("1" * 12, "s" * 40, "Y" * 12, "20260803", "p" * 16, attempt * 10)


def test_attempt_reads_a_bare_number_too():
    assert _attempt("12") == 12 and _attempt("x") == 0 and _attempt("kb7-a-B-20260803-p-9") == 9


# ------------------------------------------------------------------ OrderRecord.request
def test_a_records_request_carries_every_term():
    r = OrderRecord(coid=C1, strategy="mom", symbol="B", side="buy", qty=10.0, type="limit", tif="gtc", limit=10.5,
                    stop=9.0, order_class="bracket", take_profit=12.0, stop_loss=8.5)
    assert r.request() == OrderRequest("B", "buy", 10.0, "limit", "gtc", C1, 10.5, 9.0, "bracket", 12.0, 8.5)


# ------------------------------------------------------------------ working, owner
def test_working_filters_by_symbol_strategy_and_purpose_and_only_open_orders():
    m = mgr()
    a = put(m, rec(coid="kb7-mom-B-20260803-target-1", state=St.ACCEPTED))
    b = put(m, rec(coid="kb7-mom-B-20260803-stop-1", purpose="stop", state=St.ACCEPTED))
    c = put(m, rec(coid="kb7-oth-B-20260803-target-1", strategy="oth", state=St.ACCEPTED))
    d = put(m, rec(coid="kb7-mom-C-20260803-target-1", symbol="C", state=St.ACCEPTED))
    m.live["kb7-mom-B-20260803-done-1"] = rec(coid="kb7-mom-B-20260803-done-1", state=St.FILLED)  # not open
    assert m.working() == [a, b, c, d]
    assert m.working(symbol="B") == [a, b, c]
    assert m.working(strategy="mom") == [a, b, d]
    assert m.working(symbol="B", strategy="mom") == [a, b]
    assert m.working(purposes=["stop"]) == [b]
    assert m.working(symbol="B", purposes=("target",)) == [a, c]
    assert m.working(purposes=[]) == []


def test_owner_by_its_own_id_or_an_alias():
    m = mgr()
    r = put(m, rec(state=St.ACCEPTED))
    m.aliases["kb7-mom-B-20260803-target-2"] = C1
    assert m.owner(C1) is r and m.owner("kb7-mom-B-20260803-target-2") is r and m.owner("nobody") is None


# ------------------------------------------------------------------ lost_attempt, next_coid
BASE = "kb7-mom-B-20260803-target"


def lost(coid, side="buy"):
    return rec(coid=coid, side=side, state=St.REJECTED, reason="lost: no lookup found it")


def test_lost_attempt_is_the_latest_attempt_of_the_decision_only():
    m = mgr()
    put(m, lost(f"{BASE}-2"))
    put(m, rec(coid=f"{BASE}-1", state=St.FILLED))
    put(m, lost("kb7-mom-C-20260803-target-5", side="buy"))
    assert m.lost_attempt(BASE).coid == f"{BASE}-2"
    put(m, rec(coid=f"{BASE}-3", state=St.CANCELED))  # the latest attempt is not lost: none
    assert m.lost_attempt(BASE) is None


def test_next_coid_reuses_a_lost_attempt_on_its_own_side_only():
    m = mgr()
    put(m, lost(f"{BASE}-1", side="buy"))
    m.bases[BASE] = 1
    assert m.next_coid(7, "mom", "B", "2026-08-03", "target", side="buy") == f"{BASE}-1"
    assert m.next_coid(7, "mom", "B", "2026-08-03", "target") == f"{BASE}-1"
    assert m.next_coid(7, "mom", "B", "2026-08-03", "target", side="sell") == f"{BASE}-2"


def test_the_fold_counts_the_attempts_of_a_decision_from_one():
    m = mgr()
    m._fold("om_intent", {"coid": f"{BASE}-1", "strategy": "mom", "symbol": "B", "side": "buy", "qty": 10.0,
                          "purpose": "target", "session": "2026-08-03"})
    assert m.attempts(BASE) == 1
    assert m.next_coid(7, "mom", "B", "2026-08-03", "target", side="buy") == f"{BASE}-1"  # open: reused
    m.orders[f"{BASE}-1"].state = St.CANCELED
    m.live.pop(f"{BASE}-1", None)
    assert m.next_coid(7, "mom", "B", "2026-08-03", "target", side="buy") == f"{BASE}-2"


# ------------------------------------------------------------------ replacement_coid
def test_a_replacement_of_an_adopted_id_at_the_limit_stays_within_it():
    long = "kbdm-" + "x" * (COID_MAX - 5)
    r = OrderRecord(coid=long, strategy="t", symbol="A", side="sell", qty=1.0)
    c = mgr().replacement_coid(r)
    assert len(c) == COID_MAX and c.endswith(".r2") and c.startswith("kbdm-xxx")


# ------------------------------------------------------------------ cancel, replace, replace_leg
def test_cancelling_a_finished_order_asks_the_venue_nothing():
    d = Desk()
    m = mgr(d)
    r = put(m, rec(state=St.FILLED, order_id="o1"))
    assert m.cancel(C1) is r and r.state is St.FILLED and d.cancels == []


def test_replace_refuses_an_order_that_cannot_be_replaced_now():
    d = Desk(replace_answer={"id": "o2"})
    m = mgr(d)
    for state, oid in ((St.PENDING_CANCEL, "o1"), (St.PENDING_REPLACE, "o1"), (St.FILLED, "o1"), (St.ACCEPTED, None)):
        m.orders.clear()
        m.live.clear()
        put(m, rec(state=state, order_id=oid))
        with pytest.raises(OrderBlocked, match="it cannot be replaced now"):
            m.replace(C1, stop=9.0)
    assert d.replaced == []


def test_replace_asks_the_trading_state_first():
    d = Desk(replace_answer={"id": "o2", "status": "new", "qty": "10"})
    m = mgr(d, gate=lambda: Trading(TradingState.HALTED, "halt"))
    put(m, rec(state=St.ACCEPTED, order_id="o1"))
    m.replace(C1, stop=9.0)  # refused by the gate (a BrokerError): never sent, the order stays as it was
    assert d.replaced == [] and len(m.errors) == 1 and m.errors[0][1].startswith("replace: ")


def test_replace_journals_the_new_terms_and_a_refusal_is_an_error():
    d = Desk(replace_answer={"id": "o2", "status": "new", "qty": "10", "stop_price": "9"})
    m = mgr(d)
    put(m, rec(state=St.ACCEPTED, order_id="o1"))
    m.replace(C1, stop=9.0, limit=9.5, qty=10.0)
    terms = [b for *_, k, b in m.journal.rows if k == "om_terms"]
    assert terms == [{"coid": C1, "stop": 9.0, "limit": 9.5, "qty": 10.0}]
    d2 = Desk(replace_answer=BrokerError(422, "no"), orders={"o1": {"id": "o1", "status": "new", "qty": "10"}})
    m2 = mgr(d2)
    put(m2, rec(state=St.ACCEPTED, order_id="o1"))
    m2.replace(C1, stop=9.0)
    assert m2.errors == [(C1, "replace: 422: no")]


def test_replace_leg_sends_the_terms_through_the_gate_and_reads_the_new_id():
    d = Desk(replace_answer={"id": "leg2"})
    m = mgr(d)
    r = put(m, rec(state=St.ACCEPTED, order_id="o1"))
    assert m.replace_leg(C1, "leg1", stop=9.0, limit=9.5) == "leg2"
    assert d.replaced == [("leg1", {"stop_price": 9.0, "limit_price": 9.5})] and {"leg1", "leg2"} <= set(r.ids)
    d.replace_answer = None  # an answer that is no order: no new id
    assert m.replace_leg(C1, "leg1", stop=9.1) is None
    m3 = mgr(Desk(replace_answer={"id": "leg2"}), gate=lambda: Trading(TradingState.HALTED, "halt"))
    put(m3, rec(state=St.ACCEPTED, order_id="o1"))
    assert m3.replace_leg(C1, "leg1", stop=9.0) is None
    assert m3.broker.replaced == [] and m3.errors[0][1].startswith("replace leg leg1: ")


# ------------------------------------------------------------------ resolve, recover, sync, snapshot, _settle
def test_resolve_looks_up_every_unconfirmed_order_and_a_failed_lookup_does_not_stop_the_rest():
    c2 = "kb7-mom-C-20260803-target-1"
    d = Desk(by_coid={C1: BrokerError(500, "down"), c2: {"id": "o2", "status": "new", "qty": "10",
                                                          "client_order_id": c2}})
    m = mgr(d)
    put(m, rec(state=St.UNKNOWN))
    r2 = put(m, rec(coid=c2, symbol="C", state=St.SUBMITTED))
    out = m.resolve()
    assert out == [r2] and r2.state is St.ACCEPTED and m.errors == [(C1, "lookup: 500: down")]
    assert d.lookups == [C1, c2]
    assert mgr(Desk(by_coid=dict(d.by_coid))).recover() == []


def test_recover_returns_the_orders_it_looked_up():
    c2 = "kb7-mom-C-20260803-target-1"
    d = Desk(by_coid={c2: {"id": "o2", "status": "new", "qty": "10", "client_order_id": c2}})
    m = mgr(d)
    r2 = put(m, rec(coid=c2, symbol="C", state=St.SUBMITTED))
    assert m.recover() == [r2]


def test_sync_polls_only_open_orders_the_venue_knows():
    d = Desk(orders={"o1": {"id": "o1", "status": "new", "qty": "10"}})
    m = mgr(d)
    put(m, rec(state=St.ACCEPTED, order_id="o1"))
    m.live["done"] = rec(coid="done", state=St.FILLED, order_id="o9")  # finished, still listed
    m.sync()
    assert d.reads == ["o1"]
    d2 = Desk()
    m2 = mgr(d2)
    put(m2, rec(state=St.UNKNOWN))  # unconfirmed, no venue id: looked up once by resolve, not polled
    m2.sync()
    assert d2.lookups == [C1] and d2.reads == []


def test_snapshot_names_the_state_as_its_word():
    m = mgr()
    put(m, rec(state=St.ACCEPTED))
    snap = m.snapshot()
    assert snap[C1]["state"] == "accepted" and type(snap[C1]["state"]) is str and snap[C1]["coid"] == C1
    assert set(snap[C1]) == {f.name for f in dataclasses.fields(OrderRecord)}  # its fields, nothing else


def test_a_finished_order_with_half_a_share_unbooked_is_settling():
    m = mgr()
    r = rec(state=St.FILLED, cum=10.0, booked=9.5)
    m._settle(r)
    assert m.settling == {C1: r}
    r.booked = 10.0
    m._settle(r)
    assert m.settling == {}


def test_the_refused_payloads_are_counted_from_zero():
    m = mgr()
    assert m.invalid_count == 0
    m._refused("order:x", "why", "order view")
    assert m.invalid_count == 1
