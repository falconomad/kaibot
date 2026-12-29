"""R7-ORDER-1: a sale the broker refuses, whose first answer was lost, is a refused sale. Written before the fix.

After R6-ORDER-1 such a sale was `unknown` for two minutes, then "lost", then `unknown` again: no evening alarm said
that the broker refuses it, and in those minutes no other sale of the stock could go out. Now it ends rejected as
`lost: 403: ...` with the broker's words, keeps its own client id (so it can never be two orders), and counts for
`multi_day_sale_refused` like any other refused sale."""

from __future__ import annotations

import pytest
from scenarios import quiet
from world import D1, D2, D3, Outage, World, et

from kaibot.broker.protocol import BrokerError

DAY2, DAY3 = D2.replace("-", ""), D3.replace("-", "")
NO = BrokerError(403, '{"code":40310000,"message":"account is restricted"}')


def refused_after(first: str, side: str = "sell", at: str = "15:50", day: str = D2, until: str = "23:59",
                  plan: dict | None = None, no: BrokerError = NO, **kw):
    """The run in which `day`'s order of B from `at` on: its first answer is lost (`first`: "taken" or "not taken"
    by the venue), then the venue refuses every order of that side of B with a 403 until `until`."""
    w = World(quiet(plan or {D1: ("B",), D2: ()}, book_loop=True, **kw))
    submit, n = w.sim.submit, []

    def faulty(req):
        now = w.clock()
        if req.symbol == "B" and req.side == side and et(day, "00:01") <= now < et(day, until):
            n.append(req.client_order_id)
            if now < et(day, at):
                raise BrokerError(429, "too many requests")
            if first and "sent" not in n:
                n.append("sent")
                if first == "taken":
                    submit(req)
                e = BrokerError(0, "a try had no answer, its repeat was turned away")
                e.repeat = no
                raise e
            if w.sim.order_by_client_id(req.client_order_id) is None:
                raise no
        return submit(req)

    w.sim.submit = faulty
    return w, w.run()


def alarms(w) -> list[dict]:
    return [e["payload"] for e in w.replica.tables.get("event", []) if e.get("type") == "multi_day_sale_refused"]


def orders_of_b(w, side: str = "sell") -> list[str]:
    return [o["client_order_id"][-len(f"{DAY2}-sell-1"):] for o in w.sim.orders.values()
            if o["symbol"] == "B" and o["side"] == side]


def check(w, res):
    """One alarm that evening, with the broker's words; one id for the day's sale; the sale goes out next session."""
    assert res.ok, res.report()
    (alarm,) = alarms(w)
    ((_, symbol, coid, why),) = alarm["sales"]
    assert alarm["session"] == D2 and symbol == "B" and "403" in why and "restricted" in why
    assert orders_of_b(w) == [f"{DAY3}-sell-1"] and float((w.sim.pos.get("B") or {}).get("qty") or 0) == 0
    return coid


def test_a_sale_lost_then_refused_all_window_raises_the_alarm_once_and_goes_out_next_session():
    w, res = refused_after("not taken")
    assert check(w, res).endswith(f"{DAY2}-sell-1")
    ids = {t.split("coid=")[1].split()[0] for t in res.trace if " om_intent " in t and f"-B-{DAY2}-sell-" in t}
    assert len(ids) == 1, ids  # never a new client id beside the one that may be there


def test_one_still_looked_up_when_the_window_ends_raises_it_a_little_later():
    """First sent at 15:56 (rate limited before): the two minutes of looking up end after the window."""
    w, res = refused_after("not taken", at="15:56")
    check(w, res)


@pytest.mark.parametrize("no", [BrokerError(401, "request is not authorized"), BrokerError(429, "too many requests")],
                         ids=["401", "429"])
def test_a_sale_lost_then_turned_away_all_window_is_said_as_not_sent(no):
    """Not a refusal of the order, so not that alarm: the one for a due sale that never went out (E-11)."""
    w, res = refused_after("not taken", no=no)
    assert res.ok, res.report()
    said = [e["payload"] for e in w.replica.tables["event"] if e["type"] == "multi_day_error"]
    assert [(x["step"], x["session"], x["sales"][0][1]) for x in said] == [("sale_unsent", D2, "B")] and not alarms(w)
    assert orders_of_b(w) == [f"{DAY3}-sell-1"]


def test_a_restart_between_the_lost_answer_and_the_refusal_changes_nothing():
    kill = Outage(et(D2, "15:50"), 3, effects=8)
    w, res = refused_after("not taken", outages=(kill,))
    assert w.stats["kills"] == 1
    check(w, res)


def test_a_restart_while_it_is_looked_up_keeps_the_brokers_answer():
    w, res = refused_after("not taken", at="15:56", outages=(Outage(et(D2, "15:56"), 1, kill=True, effects=9),))
    assert w.stats["kills"] == 1
    check(w, res)


def test_a_sale_the_venue_took_is_one_sale_and_no_alarm():
    w, res = refused_after("taken")
    assert res.ok, res.report()
    assert not alarms(w) and orders_of_b(w) == [f"{DAY2}-sell-1"]


def test_a_buy_lost_then_refused_is_not_sent_again_that_day():
    w, res = refused_after("not taken", side="buy", day=D1)
    tries = [t for t in res.trace if " om_intent " in t and "-B-" in t and "-buy-" in t and D1[5:] in t[:5]]
    assert len(tries) == 1 and not alarms(w)
    (r,) = [x for x in w.eng.daily.om.orders.values() if x.side == "buy" and x.session == D1]
    assert str(r.state) == "rejected" and "403" in r.refused and "restricted" in r.refused, r


@pytest.mark.parametrize("plan", [{D1: ("B",), D2: ()}, {D1: ("B",)}], ids=["the rule's sale", "its own sale"])
@pytest.mark.parametrize("first", ["not taken", "taken"])
def test_flatten_and_stop_with_a_sale_lost_then_refused(first, plan):
    """The owner presses it at 15:51: the lost sale is the rule's of 15:50, or the button's own. The broker refuses
    sales of B until 15:54. Every share is sold once, that day."""
    w, res = refused_after(first, plan=plan, until="15:54", flatten=et(D2, "15:51"))
    sales = [o for o in w.sim.orders.values() if o["symbol"] == "B" and o["side"] == "sell"]
    bought = sum(float(o["filled_qty"]) for o in w.sim.orders.values() if o["symbol"] == "B" and o["side"] == "buy")
    assert sum(float(o["filled_qty"]) for o in sales) == bought > 0, res.report()
    assert len(sales) == 1 and f"-{DAY2}-" in sales[0]["client_order_id"], res.report()
    # 14b counts the refused tries too. 14 at 16:45: an order called lost holds the run until its day is over (#544)
    assert not [v for v in res.violations if "14b" not in v and "at 16:45 the run has not ended" not in v], res.report()
    assert w.eng.run is None
