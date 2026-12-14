"""Fuzz run 49018996752 on main (target `submit_answers`, crash-3e874f29...): a submit answered 429 with the body
'{"code":40010001,"message":"client_order_id must be unique"}' was booked rejected, "not taken (rate limit)".

E-4's `refusal` classified by status first. But a duplicate client order id is the venue's word that it already HAS an
order under that id: booking it rejected (and the next pass sending a new attempt under a new id) risks a doubled
order, or a ledger that disagrees with the venue. Before E-4, and again now, that answer is "no answer" (`unknown`):
the order is read back by its client order id, never rejected, never sent again under a new id.

The answer is recognised from the BODY, under ANY status (body first), before E-4's status classes. Alpaca's only body
that proves an order exists is the duplicate client order id ("client_order_id must be unique", code 40010001; the
code alone is not proof: 40010001 is Alpaca's code for any invalid request). The Idempotency-Key answers (409/422 of
docs "Idempotency") are not ours: the engine sends no Idempotency-Key header. The test also pins E-4's other classes.
"""

from __future__ import annotations

import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from kaibot.broker.protocol import BrokerError, OrderRequest, names_client_order_id
from kaibot.engine.orders import OrderBlocked, OrderManager, St, client_order_id, refusal

DUP = '{"code":40010001,"message":"client_order_id must be unique"}'
T0 = datetime(2026, 12, 16, 20, 50, 10, tzinfo=UTC)
ANY_STATUS = (0, 400, 401, 403, 404, 405, 409, 422, 429, 500, 503)


class J:
    def __init__(self):
        self.rows = []

    def append(self, kind, body):
        self.rows.append((len(self.rows), None, kind, dict(body)))

    def entries(self, kinds=None):
        return [r for r in self.rows if kinds is None or r[2] in kinds]


class Venue:
    """Takes the order, then answers the submit with `answer` (the duplicate refusal); the lookup by client id finds
    the order once `found` is set."""

    def __init__(self, answers):
        self.answers, self.calls, self.orders, self.found = list(answers), [], {}, False

    def submit(self, o):
        self.calls.append(("submit", o.client_order_id))
        if o.client_order_id not in self.orders:
            self.orders[o.client_order_id] = {"id": f"o{len(self.orders) + 1}", "client_order_id": o.client_order_id,
                                              "status": "new", "qty": str(o.qty), "filled_qty": "0",
                                              "symbol": o.symbol, "side": o.side, "type": o.type}
        a = self.answers.pop(0) if self.answers else None
        if isinstance(a, BrokerError):
            raise a
        return self.orders[o.client_order_id]

    def order_by_client_id(self, c):
        self.calls.append(("by_cid", c))
        return self.orders.get(c) if self.found else None

    def open_orders(self):
        return list(self.orders.values()) if self.found else []

    def activities(self, after=None, types=("FILL",)):
        return []

    def positions(self):
        return {}

    def order(self, i):
        return next((o for o in self.orders.values() if o["id"] == i), None)


def _om(*answers):
    t = [T0]
    v = Venue(answers)
    return OrderManager(v, J(), lambda: t[0], run_id=None), v, t


def _submit(om, side="buy", attempt=1):
    coid = client_order_id(1, "trend_momentum", "AAPL", "2026-12-16", side, attempt)
    return om.submit(OrderRequest("AAPL", side, 10, "market", "day", coid), strategy="trend_momentum", purpose=side,
                     session="2026-12-16")


# ---------------------------------------------------------------- the classification: body first
@pytest.mark.parametrize("status", ANY_STATUS)
@pytest.mark.parametrize("body", [DUP, "client_order_id must be unique", '{"message":"Client Order ID must be unique"}',
                                  "<html>client_order_id must be unique</html>"])
def test_a_duplicate_client_order_id_is_unknown_under_any_status(status, body):
    assert names_client_order_id(body)
    assert refusal(BrokerError(status, body)) == "unknown"


@pytest.mark.parametrize(("status", "body", "kind"), [  # E-4's other classes, unchanged
    (401, "<html>401 Authorization Required</html>", "not_taken"), (401, '{"code":40110000}', "not_taken"),
    (403, "<html><title>403 Forbidden</title></html>", "not_taken"), (429, '{"code":42910000}', "not_taken"),
    (429, '{"code":42910000,"message":"rate limit exceeded"}', "not_taken"),
    (403, '{"code":40310000,"message":"insufficient buying power"}', "refused"), (403, "fenced: x", "refused"),
    (403, "", "refused"), (400, '{"code":40010001,"message":"qty must be > 0"}', "final"),
    (404, '{"message":"asset not found"}', "final"), (405, "method not allowed", "final"),
    (422, '{"code":42210000,"message":"asset AAPL is not active"}', "final"),
    (0, "giving up on POST", "unknown"), (500, "oops", "unknown"), (409, "conflict", "unknown"),
])
def test_e4_other_classes_are_kept(status, body, kind):
    assert refusal(BrokerError(status, body)) == kind


def test_the_code_alone_is_not_proof():
    """40010001 is Alpaca's code for any invalid request: only the client order id in the text proves the order."""
    assert not names_client_order_id('{"code":40010001,"message":"qty must be > 0"}')
    assert not names_client_order_id(None) and not names_client_order_id("")


# ---------------------------------------------------------------- the order manager: read back, never a new id
@pytest.mark.parametrize("status", (422, 429, 403, 401, 400, 404))
def test_a_submit_answered_duplicate_is_read_back_and_adopted(status):
    om, v, t = _om(BrokerError(status, DUP))
    r = _submit(om)
    assert r.state is St.UNKNOWN, (status, r.state, r.reason)
    assert om.blocked("AAPL"), "the venue has an order under this id: the symbol is not free"
    assert not om.refusals, "not the order's own fault: no alarm"
    nxt = om.next_coid(1, "trend_momentum", "AAPL", "2026-12-16", "buy")
    assert nxt == r.coid, "the next pass reuses the id, never a new one"
    assert om.submit(OrderRequest("AAPL", "buy", 10, "market", "day", nxt), strategy="trend_momentum",
                     purpose="buy", session="2026-12-16") is r
    with pytest.raises(OrderBlocked):  # and a new id is refused while the order is unknown
        _submit(om, attempt=2)
    v.found = True
    t[0] = T0 + timedelta(seconds=31)
    om.recover()
    assert r.state is St.ACCEPTED and r.order_id == v.orders[r.coid]["id"]
    assert [c for c in v.calls if c[0] == "submit"] == [("submit", r.coid)], "sent once, never under a new id"
    assert len(v.orders) == 1


@pytest.mark.parametrize("status", (429, 401, 403))
def test_a_lost_resend_answered_duplicate_is_not_booked_not_taken(status):
    """#944's resend under its own id, answered duplicate: the order WAS there. Unknown (read back), never
    "lost: 429: not taken"."""
    om, v, t = _om(BrokerError(0, "giving up on POST"), BrokerError(status, DUP))
    r = _submit(om, side="sell")
    v.orders.clear()  # the first call never reached the venue: called lost after the lookups
    for dt in (130, 170, 200):
        t[0] = T0 + timedelta(seconds=dt)
        om.recover()
    assert str(r.reason).startswith("lost"), r.reason
    nxt = om.next_coid(1, "trend_momentum", "AAPL", "2026-12-16", "sell")
    assert nxt == r.coid
    r2 = om.submit(OrderRequest("AAPL", "sell", 10, "market", "day", nxt), strategy="trend_momentum",
                   purpose="sell", session="2026-12-16")
    assert r2 is r and r.state is St.UNKNOWN, r.reason
    assert "not taken" not in str(r.reason)
    v.found = True
    t[0] += timedelta(seconds=31)
    om.recover()
    assert r.state is St.ACCEPTED and len(v.orders) == 1


@pytest.mark.parametrize("status", (429, 401, 403))
def test_a_dead_process_intent_resent_and_answered_duplicate_is_unknown(status):
    om, v, t = _om(BrokerError(status, DUP))
    coid = client_order_id(1, "trend_momentum", "AAPL", "2026-12-16", "buy", 1)
    om._append("om_intent", {"coid": coid, "strategy": "trend_momentum", "symbol": "AAPL", "side": "buy", "qty": 10,
                             "type": "market", "tif": "day", "limit": None, "stop": None, "order_class": "simple",
                             "take_profit": None, "stop_loss": None, "purpose": "buy", "session": "2026-12-16",
                             "meta": {}, "created": T0.isoformat()})
    r = om.orders[coid]
    om._state(r, St.INTENT, last_miss=T0.isoformat())
    om.resend(coid)
    assert r.state is St.UNKNOWN


# ---------------------------------------------------------------- the paper adapter: read back under any status
class _Http:
    def __init__(self, status):
        self.status, self.posts, self.order = status, 0, {"id": "o1", "client_order_id": "c1", "status": "new",
                                                          "symbol": "AAPL", "side": "buy", "qty": "10",
                                                          "filled_qty": "0", "type": "market"}

    def call(self, method, url, params=None, body=None):
        from kaibot.broker.alpaca import AlpacaError

        if method == "POST":
            self.posts += 1
            raise AlpacaError(self.status, DUP)
        if "by_client_order_id" in url:
            return self.order
        raise AssertionError(url)


@pytest.mark.parametrize("status", (422, 429, 403, 401, 400))
def test_the_paper_adapter_adopts_on_a_duplicate_under_any_status(status):
    from kaibot.broker.alpaca import AlpacaPaper

    b = AlpacaPaper.__new__(AlpacaPaper)
    b.http, b.base = _Http(status), "https://paper"
    o = b.submit(OrderRequest("AAPL", "buy", 10, "market", "day", "c1"))
    assert o["id"] == "o1" and b.http.posts == 1


def test_the_http_layer_does_not_retry_a_429_that_names_the_client_order_id(monkeypatch):
    """A 429 whose body names the client order id is the venue's definite answer that the order exists: raised at
    once with its body (never retried until it turns into "giving up ... 429", which reads as "not taken")."""
    import io
    import urllib.error

    from kaibot.broker import alpaca

    h = alpaca._Http("k", "s", source="alpaca_trading", timeout_s=5, deadline_s=None)
    n = {"k": 0}

    def opener(req, timeout=None):
        n["k"] += 1
        raise urllib.error.HTTPError(req.full_url, 429, "x", {}, io.BytesIO(DUP.encode()))

    h._open, h._sleep = opener, (lambda s: None)
    h.budget.backoff = lambda s: None
    with pytest.raises(alpaca.AlpacaError) as e:
        h.call("POST", "https://paper/v2/orders", body={"client_order_id": "c1"})
    assert e.value.status == 429 and "client_order_id" in e.value.body and n["k"] == 1


# ---------------------------------------------------------------- the DST world: a hand-written scenario
@pytest.mark.parametrize("status", (422, 429, 403))
def test_dst_a_submit_answered_duplicate_is_adopted_once(monkeypatch, status):
    """The DST world, the live process's book loop: the venue TAKES the buy of C at 15:50 ET on D2 and answers the
    submit `status` with the duplicate-id body (the adapter's read-back found nothing yet). The engine reads the order
    back by its client id and adopts it: one order, its first attempt, nothing rejected, lost or alarmed."""
    sys.path.insert(0, str(Path(__file__).resolve().parent / "dst"))
    import world
    from scenarios import quiet
    from world import D1, D2, World

    from kaibot.broker.faulty import Forced
    from kaibot.engine.core import Engine
    from kaibot.risk.profiles import load_profiles

    none = {level: [] for level in load_profiles()}
    monkeypatch.setattr(world, "Engine", lambda *a, **k: Engine(*a, intraday=False, strategies=none, **k))
    day = D2.replace("-", "")
    w = World(quiet({D1: ("B",), D2: ("C",)}, forced=(Forced("duplicate_answer", "|C|buy", status),)))
    res = w.run()
    assert res.ok, res.report()
    assert [f for f in w.broker.log if f[1] == "duplicate_answer"], "the answer was injected"
    buys = [o for o in w.sim.orders.values() if f"-{day}-" in str(o.get("client_order_id")) and o["symbol"] == "C"]
    assert len(buys) == 1 and buys[0]["client_order_id"].endswith("-1"), [o["client_order_id"] for o in buys]
    om = w.eng.daily.om
    (r,) = [r for r in om.orders.values() if r.symbol == "C" and r.side == "buy"]
    assert r.state is not St.REJECTED and r.order_id == buys[0]["id"], (r.state, r.reason)
    assert not om.lost and not om.refusals
