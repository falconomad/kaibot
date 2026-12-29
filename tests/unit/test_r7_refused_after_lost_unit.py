"""R7-ORDER-1, the order manager's side: a refusal of an order that may be there from an earlier call (its first
answer was lost, or its process died) never ends it as refused under a client id nobody uses again, keeps the
broker's words, and blocks no other order once the order is called lost. Written before the fix."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from test_r6_lost_answer_orders import DAY, OrderRequest, _orphan, send, world

from kaibot.engine.fence import Fenced
from kaibot.engine.lease import NOT_PROVED
from kaibot.engine.orders import LOST, LOST_UNANSWERED, OrderManager, St
from kaibot.engine.targets import Target, reconcile_targets


class Policy:
    def request(self, sym, side, q, now, coid, bid=None, ask=None):
        return OrderRequest(sym, side, q, "market", "day", coid)


def folded(om) -> OrderManager:
    """The manager a restart builds from the same journal."""
    return OrderManager(om.broker, om.journal, om.now)


def test_a_second_rules_sale_goes_out_while_the_first_ones_is_refused():
    v, clock, om = world()
    n, answer = [], om.broker.http._open

    def opener(req, timeout):
        if req.get_method() == "POST" and "-ruleA-" in json.loads(req.data)["client_order_id"]:
            n.append(1)
            v.plan = ["timeout before" if len(n) == 1 else "403"]
        return answer(req, timeout)

    om.broker.http._open = opener
    targets = [Target("ruleA", "GE", 0, "sell"), Target("ruleB", "GE", 0, "sell")]
    held = {("ruleA", "GE"): 10, ("ruleB", "GE"): 5}
    for _ in range(7):
        om.resolve()
        reconcile_targets(om, Policy(), targets, held, now=om.now(), session=DAY, run=1, resend=True, clock=om.now)
        clock.sleep(60)
    assert [o["client_order_id"] for o in v.orders] == ["kb1-ruleB-GE-20260804-sell-1"]
    (a,) = [r for r in om.orders.values() if r.strategy == "ruleA"]
    assert a.state is St.REJECTED and a.reason.startswith("lost: 403: ") and "buying power" in a.refused


@pytest.mark.parametrize("side", ["buy", "sell"])
@pytest.mark.parametrize("how", ["403", "422"])
def test_the_record_of_a_lost_then_refused_order_keeps_the_brokers_words(side, how):
    v, clock, om = world(("timeout before", how))
    r = send(om, side)
    assert r.state is St.UNKNOWN
    for _ in range(3):
        clock.sleep(70)
        om.resolve()
    again = folded(om).orders[r.coid]
    last = [b for _, _, k, b in om.journal.entries(kinds=("om_state",))][-1]
    for x in (r, again):
        assert x.state is St.REJECTED and x.reason == LOST_UNANSWERED and x.refused.startswith(f"{how}: {{"), x
    assert last["refused"] == r.refused


@pytest.mark.parametrize("how", ["401", "403 page", "429"])
def test_a_repeat_turned_away_before_the_order_was_judged_is_no_refusal(how):
    v, clock, om = world(("timeout before", how, how, how, how))
    r = send(om, "sell")
    assert r.state is St.UNKNOWN and r.refused is None


@pytest.mark.parametrize("side, state", [("buy", "reducing_only"), ("sell", "halted")])
@pytest.mark.parametrize("how", ["resend", "called lost"])
def test_the_trading_gate_says_nothing_of_the_first_call(side, state, how):
    """The dead process's order is at the venue; its repeat is stopped by the engine's own gate. Before: "refused",
    and the next order went out under a new client id beside it."""
    v, clock, om = world()
    r = _orphan(om, side)
    v.orders.append({"id": "v0", "client_order_id": r.coid, "status": "accepted", "filled_qty": "0", "symbol": "GE",
                     "side": side, "qty": "10", "type": "market"})
    gate = SimpleNamespace(state=state, why="x")
    om.gate = lambda: gate
    if how == "resend":
        om.resend(r.coid)
    else:
        om._state(r, St.REJECTED, reason=LOST)
        assert send(om, side) is r
    assert r.state is St.REJECTED and r.reason.startswith(f"lost: 403: trading {state}") and r.refused is None
    assert om.blocked("GE") is None and om.watching()
    gate.state = "active"
    assert send(om, side) is r and r.state is St.ACCEPTED and r.order_id == "v0" and len(v.orders) == 1


def test_the_fence_is_no_refusal_of_the_broker(monkeypatch):
    _, _, om = world()
    r = _orphan(om, "sell")
    om._state(r, St.REJECTED, reason=LOST)

    def refuse(req):
        raise Fenced(NOT_PROVED)

    monkeypatch.setattr(om.broker, "submit", refuse)
    send(om, "sell")
    assert r.reason.startswith("lost: 403: fenced") and r.refused is None
