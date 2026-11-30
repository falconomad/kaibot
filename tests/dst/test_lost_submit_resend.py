"""#944: a due order whose submit gets no answer is sent again in its window, and never doubled.

The order manager calls an unconfirmed order "lost" when no lookup by client id, the open orders, the fills or the
position show it. That is its best reading, not a proof: a lookup can lag behind an order the venue took (seed 69
of the 30 Nov soak: a submit timeout the venue had accepted, four reads by client id that found nothing, the open
orders lagging too, no fill yet). Since #944 the next order of the decision is that same client id sent again
(`OrderManager.lost_attempt`), so the venue's own rule, one order per client id, decides: it refuses a duplicate
(the order was there; the paper adapter reads it back, or the record stays `unknown` until a lookup finds it) or it
takes the order (it never arrived). And the send stays open while an order of it is unconfirmed, so the pass after
the verdict sends it (seed 93: the sale went out a session late).
"""

from __future__ import annotations

from scenarios import quiet
from world import D1, D2, run_scenario

from kaibot.broker.faulty import Forced
from kaibot.engine import orders

BUY = f"-B-{D1.replace('-', '')}-buy-1"
SALE = f"-B-{D2.replace('-', '')}-sell-1"
# planted: the venue TAKES D1's buy of B, the answer is lost, lookups by client id and the open orders lag for 10
# reads, and the order does not trade for 6 bars: nothing at the venue gives it away while it is called lost
TAKEN_BUT_LOST = quiet({D1: ("B",)}, book_loop=True, forced=(
    Forced("submit_timeout_accepted", BUY), Forced("lookup_lag", BUY, 10), Forced("listing_lag", BUY),
    Forced("hold", BUY, 6)))
# D2's sale of B never reaches the venue (no answer); its retry under the same client id does
LOST_SALE = quiet({D1: ("B",), D2: ("C",)}, book_loop=True, forced=(Forced("submit_timeout_lost", SALE + "|"),))


def _venue_orders(res, tag: str) -> list[str]:
    return [t for t in res.trace if " om_intent " in t and tag[:-2] in t]


def test_an_order_the_venue_took_and_the_manager_called_lost_is_never_doubled():
    res = run_scenario(TAKEN_BUT_LOST)
    assert res.ok, res.report()
    assert any(BUY in t and "state=rejected reason=lost" in t for t in res.trace), res.report()  # called lost
    assert any(BUY in t and "resent: called lost" in t for t in res.trace), res.report()
    assert any("duplicate_refused" in t for t in res.trace), res.report()  # the venue said: I have it
    assert len(_venue_orders(res, BUY)) == 1, res.report()  # one client id, one order: never a -2
    assert any(BUY in t and " fill " in t for t in res.trace), res.report()


def test_with_a_new_client_id_after_lost_the_order_is_doubled(monkeypatch):
    """The teeth: the rule before #944 (a new attempt under a new client id once an order is called lost)."""
    monkeypatch.setattr(orders.OrderManager, "lost_attempt", lambda self, base: None)
    res = run_scenario(TAKEN_BUT_LOST)
    assert any("2 working venue orders for one decision" in v or "a buy beyond the target" in v
               for v in res.violations), res.report()


def test_a_sale_whose_submit_got_no_answer_is_sent_again_in_its_window():
    res = run_scenario(LOST_SALE)
    assert res.ok, res.report()
    took = [t for t in res.trace if SALE in t and "state=accepted" in t]
    assert took and took[0].startswith(f"{D2[5:]} 15:5"), res.report()  # the same window (15:50-15:57)


def test_closing_the_send_on_an_unconfirmed_order_sells_a_session_late(monkeypatch):
    """The teeth: without the send kept open (the engine before #944) the sale goes out at the next session."""
    from kaibot.engine import live_daily as ld

    monkeypatch.setattr(ld.LiveDaily, "_unconfirmed", lambda self, rule, session: [])
    res = run_scenario(LOST_SALE)
    assert not any(SALE in t and "state=accepted" in t for t in res.trace), res.report()
