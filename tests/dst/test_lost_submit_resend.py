"""#944: a due order whose submit gets no answer is sent again in its window, and never doubled.

The order manager calls an unconfirmed order "lost" when no lookup by client id, the open orders, the fills or the
position show it. That is its best reading, not a proof: a lookup can lag behind an order the venue took (seed 69
of the 30 Nov soak: a submit timeout the venue had accepted, four reads by client id that found nothing, the open
orders lagging too, no fill yet; soak seed 797035261, lookups lagging 60 s and more). The rule since #944, shared
with the double-buy fix of 797035261:
- an order is called lost only after lookups by client id answered "not found" for the lag window (120 s);
- a BUY called lost after a submit without an answer is never sent again in its session (it may be at the venue;
  #535 adopts it from its fill);
- a SALE called lost goes again only under its own client id (`OrderManager.lost_attempt`): the venue refuses a
  duplicate (the order was there; the paper adapter reads it back, or the record stays `unknown` until a lookup
  finds it), or it takes the order (it never arrived);
- a definite "not taken" (429, the fence) is a new attempt, as before;
- the send stays open while an order of it is unconfirmed, so the pass after the verdict sends the sale (seed 93:
  it went out a session late).
"""

from __future__ import annotations

from scenarios import quiet
from world import D1, D2, run_scenario

from kaibot.broker.faulty import Forced
from kaibot.engine import orders

BUY = f"-B-{D1.replace('-', '')}-buy-1"
SALE = f"-B-{D2.replace('-', '')}-sell-1"


def _taken_but_lost(tag: str) -> tuple[Forced, ...]:
    """Planted: the venue TAKES the order, the answer is lost, lookups by client id and the open orders lag for 10
    reads (past the lag window), and it does not trade for 6 bars: nothing at the venue gives it away while the
    manager calls it lost."""
    return (Forced("submit_timeout_accepted", tag), Forced("lookup_lag", tag, 10), Forced("listing_lag", tag),
            Forced("hold", tag, 6))


TAKEN_BUT_LOST = quiet({D1: ("B",)}, book_loop=True, forced=_taken_but_lost(BUY))
TAKEN_BUT_LOST_SALE = quiet({D1: ("B",), D2: ()}, book_loop=True, forced=_taken_but_lost(SALE + "|"))
# D2's sale of B never reaches the venue (no answer); its retry under the same client id does
LOST_SALE = quiet({D1: ("B",), D2: ("C",)}, book_loop=True, forced=(Forced("submit_timeout_lost", SALE + "|"),))


def _orders_of(res, tag: str) -> set[str]:
    """The client ids journalled for the decision of `tag` (any attempt number)."""
    base = tag.rsplit("-", 1)[0] + "-"
    return {t.split("coid=")[1].split()[0] for t in res.trace if " om_intent " in t and base in t}


def _old_rule(monkeypatch) -> None:
    """The rule before #944: once an order is called lost, a new attempt under a new client id, buys included."""
    monkeypatch.setattr(orders.OrderManager, "lost_attempt", lambda self, base: None)
    monkeypatch.setattr(orders.OrderManager, "lost_today", lambda self, symbol, strategy, side, now: None)


def test_a_buy_the_venue_took_and_the_manager_called_lost_is_not_sent_again():
    res = run_scenario(TAKEN_BUT_LOST)
    assert res.ok, res.report()
    assert any(BUY in t and "state=rejected reason=lost" in t for t in res.trace), res.report()  # called lost
    assert not any(BUY in t and "resent" in t for t in res.trace), res.report()  # never sent again
    assert len(_orders_of(res, BUY)) == 1, res.report()  # never a -2
    assert any(BUY in t and " fill " in t for t in res.trace), res.report()  # the venue's order, adopted (#535)


def test_with_the_old_rule_the_lost_buy_is_doubled(monkeypatch):
    _old_rule(monkeypatch)
    res = run_scenario(TAKEN_BUT_LOST)
    assert any("2 working venue orders for one decision" in v or "a buy beyond the target" in v
               for v in res.violations), res.report()


def test_a_sale_the_venue_took_and_the_manager_called_lost_goes_again_under_its_own_id_and_is_one_order():
    res = run_scenario(TAKEN_BUT_LOST_SALE)
    assert res.ok, res.report()
    assert any(SALE in t and "resent: called lost" in t for t in res.trace), res.report()
    assert any("duplicate_refused" in t for t in res.trace), res.report()  # the venue: I have that id
    assert _orders_of(res, SALE) == {next(iter(_orders_of(res, SALE)))} and len(_orders_of(res, SALE)) == 1


def test_with_the_old_rule_the_lost_sale_is_sent_twice(monkeypatch):
    _old_rule(monkeypatch)
    res = run_scenario(TAKEN_BUT_LOST_SALE)
    assert len(_orders_of(res, SALE)) >= 2, res.report()  # a second client id went out for the same sale


def test_a_sale_whose_submit_got_no_answer_is_sent_again_in_its_window():
    res = run_scenario(LOST_SALE)
    assert res.ok, res.report()
    took = [t for t in res.trace if SALE in t and "state=accepted" in t]
    assert took and took[0].startswith(f"{D2[5:]} 15:5"), res.report()  # the same window (15:50-15:57)
    lost = [t for t in res.trace if SALE in t and "reason=lost" in t]
    intent = [t for t in res.trace if SALE in t and " om_intent " in t]

    def secs(t: str) -> int:
        h, m, sec = (int(x) for x in t[6:14].split(":"))
        return h * 3600 + m * 60 + sec

    assert lost and intent and secs(lost[0]) - secs(intent[0]) >= orders.LOST_AFTER_S, res.report()  # lag window


def test_closing_the_send_on_an_unconfirmed_order_sells_a_session_late(monkeypatch):
    """The teeth: without the send kept open (the engine before #944) the sale goes out at the next session."""
    from kaibot.engine import live_daily as ld

    monkeypatch.setattr(ld.LiveDaily, "_unconfirmed", lambda self, rule, session: [])
    res = run_scenario(LOST_SALE)
    assert not any(SALE in t and "state=accepted" in t and t.startswith(D2[5:]) for t in res.trace), res.report()
