"""R6-ORDER-1: one order for one decision when the first answer is lost. Written before the fix.

`_Http.call` repeats an order whose answer was lost (a reset, a timeout, a 5xx, a cut or unusable body). When the
repeat got a readable 401, 403 or 422 the call said that: "refused, no order", although the venue had taken the first
try. The order manager then sent a second order under a new id, or the ledger kept believing in 0 shares. The matrix
runs the real client and the real order manager against a venue that takes at most what it is sent, three sends a
minute apart. Beside it the same mistake across two calls: the lookup of a duplicate that is itself refused, and an
order of a dead process, or one called lost, sent again and refused."""

from __future__ import annotations

import http.client
import itertools
import json
import urllib.error
import urllib.parse
from datetime import UTC, datetime, timedelta

import pytest
from test_alpaca_http import UNLIMITED, FakeClock, _Resp

from kaibot.broker.alpaca import ORDER_DEADLINE_S, ORDER_TIMEOUT_S, AlpacaError, AlpacaPaper, _Http
from kaibot.broker.protocol import BrokerError, NotSent, OrderRequest
from kaibot.common.ratelimit import Budget
from kaibot.engine.fence import Fenced
from kaibot.engine.journal import Journal
from kaibot.engine.lease import NOT_PROVED
from kaibot.engine.orders import LOST_UNANSWERED, OrderBlocked, OrderManager, St

DAY = "2026-08-04"
T0 = datetime(2026, 8, 4, 19, 50, tzinfo=UTC)
DUP = b'{"code":40010001,"message":"client_order_id must be unique"}'
REFUSALS = {"401": (401, b'{"code":40110000,"message":"request is not authorized"}'),
            "403": (403, b'{"code":40310000,"message":"insufficient buying power"}'),
            "403 page": (403, b"<html>Forbidden</html>"),
            "422": (422, b'{"message":"asset not active"}'),
            "429": (429, b'{"message":"too many requests."}')}  # each says: this request made no order
TAKEN = ("ok", "reset after", "blank", "cut", "502", "error object")  # the venue has the order after it
NOT_THERE = ("timeout before", "503")
KINDS = (*TAKEN, *NOT_THERE, *REFUSALS)


class Cut:
    def read(self, *a):
        raise http.client.IncompleteRead(b"x", 9)

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Venue:
    """Alpaca's order endpoints: `plan` says how each POST or PATCH, in turn, is answered."""

    def __init__(self, plan=(), lookup=None):
        self.plan, self.lookup, self.orders, self.asked = list(plan), lookup, [], []

    def __call__(self, req, timeout):
        u, method = urllib.parse.urlsplit(req.full_url), req.get_method()
        self.asked.append(method)

        def err(code, body):
            raise urllib.error.HTTPError(req.full_url, code, "e", {}, _Resp(body))

        def show(o):
            return _Resp(json.dumps(o).encode())

        if method in ("POST", "PATCH"):
            how, body = self.plan.pop(0) if self.plan else "ok", json.loads(req.data)
            if how in REFUSALS:
                err(*REFUSALS[how])
            if how == "timeout before":
                raise TimeoutError
            if how == "503":
                err(503, b"x")
            if any(o["client_order_id"] == body["client_order_id"] for o in self.orders):
                err(422, DUP)
            o = {"id": f"v{len(self.orders)}", "status": "accepted", "filled_qty": "0"}
            if method == "PATCH":
                old = next(x for x in self.orders if x["id"] == u.path.rsplit("/", 1)[-1])
                if old["status"] == "replaced":
                    err(422, b'{"message":"order is not open"}')
                o = {**old, **o}
                old.update(status="replaced", replaced_by=o["id"])
            self.orders.append({**o, **body})
            if how == "reset after":
                raise ConnectionResetError(54, "reset")
            if how == "502":
                err(502, b"")
            return {"blank": _Resp(b""), "cut": Cut(), "error object": _Resp(b'{"message":"internal"}')}.get(
                how) or show(self.orders[-1])
        if "by_client_order_id" in u.path:
            if self.lookup is not None:
                err(*self.lookup)
            coid = dict(urllib.parse.parse_qsl(u.query))["client_order_id"]
            hit = [o for o in self.orders if o["client_order_id"] == coid]
            return show(hit[0]) if hit else err(404, b'{"message":"order not found"}')
        if "/orders/" in u.path:
            return show(next(o for o in self.orders if o["id"] == u.path.rsplit("/", 1)[-1]))
        return show([o for o in self.orders if o["status"] == "accepted"] if u.path.endswith("/orders") else [])


def world(plan=(), lookup=None):
    v, clock = Venue(plan, lookup), FakeClock()
    p, t0 = AlpacaPaper("k", "s"), clock.t
    p.http = _Http("k", "s", budget=Budget("alpaca_trading", UNLIMITED, clock), opener=v, sleep=clock.sleep,
                   timeout_s=ORDER_TIMEOUT_S, deadline_s=ORDER_DEADLINE_S, wall=clock.monotonic)

    def now():
        return T0 + timedelta(seconds=clock.t - t0)

    return v, clock, OrderManager(p, Journal(now=now), now)


def send(om, side="buy"):
    coid = om.next_coid("1", "rule", "GE", DAY, side, side)
    return om.submit(OrderRequest("GE", side, 10, "market", "day", coid), strategy="rule", purpose=side, session=DAY)


@pytest.mark.parametrize("first", KINDS)
def test_one_order_whatever_the_answers_to_the_tries_of_a_send(first):
    """All sequences of up to three answers. An order the venue has is known, or unknown and looked up: never
    refused; and no second order is sent beside it."""
    bad = []
    for rest in itertools.chain(((),), itertools.product(KINDS), itertools.product(KINDS, repeat=2)):
        v, clock, om = world((first, *rest))
        for _ in range(3):
            try:
                r = send(om)
            except OrderBlocked:  # a buy called lost: held for its day
                assert r.reason == LOST_UNANSWERED and not v.orders
            ours = [o for o in v.orders if o["client_order_id"] == r.coid]
            if ours and r.state not in (St.ACCEPTED, St.UNKNOWN):
                bad.append((first, *rest, f"the venue has {r.coid}, booked {r.state}: {r.reason}"))
            clock.sleep(70)
            om.resolve()
        if len(v.orders) > 1:
            bad.append((first, *rest, f"{len(v.orders)} orders"))
    assert not bad, (len(bad), bad[:5])


@pytest.mark.parametrize("how", ["401", "403", "403 page", "422"])
def test_a_refusal_with_no_lost_try_before_it_is_still_a_refusal(how):
    """Its own first answer, or after rate limits only (they took nothing): definite, a new attempt may go."""
    for plan in ((how,), ("429", how), ("429", "429", how)):
        v, _, om = world(plan)
        r = send(om)
        assert r.state is St.REJECTED and str(r.reason).startswith(how[:3]) and not v.orders


def test_a_lost_try_keeps_a_later_answer_of_a_read_and_of_a_cancel():
    """Only an order's POST is in doubt: a read's 404 and a cancel's 404 after a lost try say what is there now."""
    answers = [TimeoutError(), 404, TimeoutError(), 404]

    def opener(req, timeout):
        a = answers.pop(0)
        raise a if isinstance(a, Exception) else urllib.error.HTTPError(req.full_url, a, "e", {}, _Resp(b"{}"))

    _, clock, om = world()
    om.broker.http._open = opener
    assert om.broker.order_by_client_id("x") is None
    om.broker.cancel("v0")
    assert not answers


@pytest.mark.parametrize("lookup", [(401, b"no"), (403, b"<html>"), (403, b'{"message":"forbidden"}'), (503, b"")])
def test_a_duplicate_whose_lookup_fails_is_unknown_not_refused(lookup):
    """The repeat says "client_order_id must be unique": the order is there. The lookup's own 401 or 403 is the
    lookup's, never the order's."""
    v, clock, om = world(("reset after",), lookup)
    r = send(om)
    assert r.state is St.UNKNOWN and len(v.orders) == 1
    v.lookup = None
    clock.sleep(70)
    om.resolve()
    assert r.state is St.ACCEPTED and send(om) is r and len(v.orders) == 1


def test_a_duplicate_whose_lookup_finds_no_request_slot_is_unknown_not_unsent(monkeypatch):
    v, _, om = world(("reset after",))

    def no_slot(coid):
        raise NotSent(0, "not sent: no slot")

    monkeypatch.setattr(om.broker, "order_by_client_id", no_slot)
    assert send(om).state is St.UNKNOWN and len(v.orders) == 1


@pytest.mark.parametrize("how", ["reset after", "blank", "502"])
@pytest.mark.parametrize("then", ["401", "403", "ok"])
def test_a_replace_taken_whose_answer_is_lost_is_followed_by_the_poll(how, then):
    v, clock, om = world()
    r = send(om)
    v.plan = [how, then]
    om.replace(r.coid, qty=7)
    om.sync()
    assert (r.order_id, r.qty, r.state) == ("v1", 7.0, St.ACCEPTED) and len(v.orders) == 2


# ---------------------------------------------------------------- the same across two calls
HELD = BrokerError(403, '{"code":40310000,"message":"insufficient qty available for order"}')


def _orphan(om, side):
    """The intent of a process that died after the venue took the order; the lookup by client id lags once."""
    coid = om.next_coid("1", "rule", "GE", DAY, side, side)
    om._append("om_intent", {"coid": coid, "strategy": "rule", "symbol": "GE", "side": side, "qty": 10,
                             "type": "market", "tif": "day", "purpose": side, "session": DAY,
                             "created": om.now().isoformat()})
    r = om.orders[coid]
    om._state(r, St.INTENT, last_miss=om.now().isoformat(), misses=1)
    return r


@pytest.mark.parametrize("side", ["buy", "sell"])
@pytest.mark.parametrize("e", [HELD, Fenced(NOT_PROVED)], ids=["venue 403", "fence"])
def test_a_dead_process_order_sent_again_and_refused_is_looked_up(monkeypatch, side, e):
    """The first order holds the cash or the shares, so the venue refuses the repeat with a 403; or the fence stops
    it. Neither says anything of the dead process's own call."""
    v, clock, om = world()
    r = _orphan(om, side)
    v.orders.append({"id": "v0", "client_order_id": r.coid, "status": "accepted", "filled_qty": "0", "symbol": "GE",
                     "side": side, "qty": "10", "type": "market"})

    def refuse(req):
        raise e

    monkeypatch.setattr(om.broker, "submit", refuse)
    om.resend(r.coid)
    assert r.state is St.UNKNOWN and om.next_coid("1", "rule", "GE", DAY, side, side) == r.coid
    clock.sleep(70)
    om.resolve()
    assert r.state is St.ACCEPTED and r.order_id == "v0"


@pytest.mark.parametrize("e", [HELD, Fenced(NOT_PROVED)], ids=["venue 403", "fence"])
def test_a_sale_called_lost_sent_again_and_refused_never_gets_a_new_id(monkeypatch, e):
    _, clock, om = world()
    r = _orphan(om, "sell")
    om._state(r, St.REJECTED, reason=LOST_UNANSWERED)

    def refuse(req):
        raise e

    monkeypatch.setattr(om.broker, "submit", refuse)
    for _ in range(4):
        try:
            assert send(om, "sell") is r
        except OrderBlocked:  # while it is looked up
            assert r.state is St.UNKNOWN
        assert om.next_coid("1", "rule", "GE", DAY, "sell", "sell") == r.coid
        clock.sleep(70)
        om.resolve()


def test_the_error_says_both_answers():
    _, _, om = world(("reset after", "403"))
    with pytest.raises(AlpacaError) as e:
        om.broker.submit(OrderRequest("GE", "buy", 10, "market", "day", "c-1"))
    assert e.value.status == 0 and "403" in e.value.body and "buying power" in e.value.body
