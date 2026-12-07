"""Soak of 5 Dec 2026 (run 47560236263, seed 797499980): an order of an earlier session that ended with that session
(a DAY order) is no working order of today's target loop, even while the order manager's record still says open
(its lookup by id has not answered since). Before, its unfilled shares counted as working: the due top-up of a
partly filled buy came out as nothing to send, and the send closed (invariant 12d)."""

from __future__ import annotations

from test_order_manager import DAY, NEXT, et, manager, mkt, venue

from kaibot.engine.execution import ExecutionPolicy
from kaibot.engine.orders import St
from kaibot.engine.targets import Target, ended_with_session, reconcile_targets

POL, Q = ExecutionPolicy("marketable_limit"), {"A": (99.9, 100.0)}


def _open_day_order(tif: str = "day"):
    """A buy of 100 A for session DAY, taken by the venue, never filled, its record still open."""
    b, clock = venue()
    om, _, _ = manager(b, clock)
    r = om.submit(mkt("A", qty=100, tif=tif), strategy="rule", purpose="buy", session=DAY)
    assert r.state is St.ACCEPTED and r.open and r.left == 100
    return b, clock, om, r


def _loop(om, clock, day):
    return reconcile_targets(om, POL, [Target("rule", "A", 100, "carry")], {}, now=clock(), session=day, quotes=Q)


def test_on_its_own_session_the_open_order_still_counts():
    b, clock, om, r = _open_day_order()
    n = len(b.orders)
    res = _loop(om, clock, DAY)
    assert not res.sent and not res.skipped and len(b.orders) == n
    assert not ended_with_session(r, DAY)


def test_at_the_next_session_an_earlier_day_order_adds_nothing_and_the_target_goes_out():
    b, clock, om, r = _open_day_order()
    clock.set(et(NEXT, "15:50", 7))
    assert r.open and ended_with_session(r, NEXT)  # the record is still open: no lookup answered since
    res = _loop(om, clock, NEXT)
    assert [(x.symbol, x.side, x.qty, x.session) for x in res.sent] == [("A", "buy", 100, NEXT)], res
    assert r.coid not in res.canceled  # it is not cancelled either: the venue ended it at its close


def test_an_unconfirmed_order_of_an_earlier_session_still_counts():
    """Unchanged: an order nobody has confirmed is not judged by its session; its shares count, nothing is added."""
    b, clock, om, r = _open_day_order()
    r.state = St.UNKNOWN  # its submit had no answer: nobody knows what the venue has
    clock.set(et(NEXT, "15:50", 7))
    assert not ended_with_session(r, NEXT)
    res = _loop(om, clock, NEXT)
    assert not res.sent and len(b.orders) == 1, res


def test_a_gtc_order_is_not_ended_by_its_session():
    _, _, _, r = _open_day_order(tif="gtc")
    assert not ended_with_session(r, NEXT)
