"""R24-ENGINE-1: a sale that the venue refuses for its own fault (422) is tried again under a new order id at every pass
of a flatten, and each id was said: 360 critical notifications in one day. Said once per stock and session now, with
words that are true of a sale. Written before the fix."""

from __future__ import annotations

import pytest
from scenarios import quiet
from world import D1, D2, World, et

from kaibot.broker.protocol import BrokerError


def _said(w):
    return [e["payload"] for e in w.replica.tables.get("event", [])
            if e["type"] == "multi_day_error" and e["payload"].get("step") == "order_refused"]


@pytest.mark.parametrize("flatten", [True, False], ids=["sell_everything", "the_rules_own_sale"])
def test_a_refused_sale_is_said_once_a_day_and_goes_out_when_it_is_taken(flatten):
    """B is refused until noon (or for the first minutes of the send), C never."""
    until = "12:00" if flatten else "15:54"
    w = World(quiet({D1: ("B", "C"), **({} if flatten else {D2: ("C",)})}, book_loop=True,
                    **({"flatten": et(D2, "10:00")} if flatten else {})))
    submit, tries = w.sim.submit, []

    def refusing(q):
        if q.side == "sell" and q.symbol == "B" and w.clock() < et(D2, until):
            tries.append(q.client_order_id)
            raise BrokerError(422, '{"code":42210000,"message":"asset B is not active"}')
        return submit(q)

    w.sim.submit = refusing
    res = w.run()
    # 14b (a flatten ends within 10 minutes, in few sales) cannot hold: the venue takes nothing for two hours
    assert not [v for v in res.violations if not (flatten and "14b" in v)], res.report()
    assert len(set(tries)) > 1, "the venue was asked again under a new id"
    (said,) = _said(w)
    assert said["symbol"] == "B" and said["side"] == "sell" and "422" in said["error"]
    assert "tried again" in said["action"] and "not sent again" not in said["action"]
    held = w.sim.positions()
    assert "B" not in {p["symbol"] if isinstance(p, dict) else getattr(p, "symbol", p) for p in held}, held
