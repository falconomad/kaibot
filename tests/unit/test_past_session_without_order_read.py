"""Nightly soak of 29 Dec 2026 (seed 956698356, summer, book_loop, liveness): "Flatten and stop" sold 8 of 11 shares,
the engine was killed until the next morning and the venue expired the rest at the close. The next session only the
single-order read (`GET /v2/orders/{id}`) was down: the old sale stayed `partially_filled`, so the last 3 shares were
not sold all day and the run did not end. An order of a session that is over cannot trade any more: the open orders, the
activities and the position confirm its end instead, as they do for a cancel (#926)."""

from __future__ import annotations

import pytest
from test_order_manager import DAY, NEXT, et, manager, venue

from kaibot.broker.protocol import BrokerError, OrderRequest
from kaibot.engine.orders import St


def down(*_a, **_k):
    raise BrokerError(503, "service unavailable")


def fill(r, qty, aid="a1"):
    return {"id": aid, "order_id": r.order_id, "symbol": "A", "side": r.side, "qty": str(qty), "price": "100",
            "transaction_time": "2026-09-15T15:00:00Z", "activity_type": "FILL"}


def old_sale(monkeypatch, *, qty=11, cum=8.0, venue_has=3, ledger=3.0, side="sell", tif="day", purpose="flatten",
             session=DAY, listed=False, fills=None):
    """An order of DAY, `cum` of it filled, read on the morning of NEXT with the single-order read down."""
    b, clock = venue()
    om, _journal, _booked = manager(b, clock)
    b.pos["A"] = {"qty": qty, "avg_entry_price": 100.0}
    om.submit(OrderRequest("A", side, qty, "limit", tif, "x", limit_price=500.0 if side == "sell" else 1.0),
              strategy="trend_momentum", purpose=purpose, session=session)
    (r,) = om.orders.values()
    assert r.state is St.ACCEPTED and r.order_id
    r.cum, r.booked = cum, cum
    if cum:
        r.state = St.PARTIAL
    row = next(o for o in b.open_orders() if o["id"] == r.order_id)
    b.pos["A"] = {"qty": venue_has, "avg_entry_price": 100.0}
    om.position = lambda symbol: ledger
    monkeypatch.setattr(b, "order", down)
    monkeypatch.setattr(b, "open_orders", lambda: [row] if listed else [])
    monkeypatch.setattr(b, "activities", lambda after=None, types=("FILL",): [fill(r, cum)] if fills is None else fills)
    monkeypatch.setattr(b, "cancel", lambda oid: pytest.fail("no cancel was asked for this order"))
    clock.set(et(NEXT, 10, 12)) if hasattr(clock, "set") else clock.advance(
        seconds=(et(NEXT, 10, 12) - clock()).total_seconds())
    return b, om, r


def poll(om, r):
    om._poll(r)
    return r.state


def test_a_part_filled_sale_of_yesterday_ends_as_expired_when_only_the_order_read_is_down(monkeypatch):
    _, om, r = old_sale(monkeypatch)
    assert poll(om, r) is St.EXPIRED
    assert r.cum == 8 and not r.open and "not among the open orders" in r.reason


def test_a_sale_of_yesterday_that_never_filled_ends_as_expired(monkeypatch):
    _, om, r = old_sale(monkeypatch, cum=0.0, venue_has=11, ledger=11.0, fills=[])
    assert poll(om, r) is St.EXPIRED and r.cum == 0


def test_a_sale_of_yesterday_that_filled_completely_is_filled(monkeypatch):
    _, om, r = old_sale(monkeypatch, venue_has=0, ledger=0.0, fills=[])
    rows = [fill(r, 8), fill(r, 3, "a2")]
    monkeypatch.setattr(om.broker, "activities", lambda after=None, types=("FILL",): rows)
    assert poll(om, r) is St.FILLED and r.cum == 11


def test_one_still_listed_keeps_waiting_and_no_cancel_is_asked(monkeypatch):
    _, om, r = old_sale(monkeypatch, listed=True)
    assert poll(om, r) is St.PARTIAL and r.open


def test_shares_missing_at_the_venue_keep_it_waiting(monkeypatch):
    """The last 3 shares are gone at the venue and no activity says so yet: a second sale would sell them twice."""
    _, om, r = old_sale(monkeypatch, venue_has=0)
    assert poll(om, r) is St.PARTIAL and r.open


@pytest.mark.parametrize("read", ["open_orders", "activities", "positions"])
def test_any_other_read_failing_keeps_it_waiting(monkeypatch, read):
    b, om, r = old_sale(monkeypatch)
    monkeypatch.setattr(b, read, down)
    assert poll(om, r) is St.PARTIAL and r.open


@pytest.mark.parametrize("kw", [{"tif": "gtc"}, {"purpose": "stop"}, {"session": NEXT}, {"session": ""}],
                         ids=["gtc", "stop", "for_today", "no_session"])
def test_an_order_that_may_still_trade_waits_for_its_own_read(monkeypatch, kw):
    """A gtc order, a resting stop, an order sent the evening before for today's session, one without a session."""
    _, om, r = old_sale(monkeypatch, **kw)
    assert poll(om, r) is St.PARTIAL and r.open


def test_an_order_of_today_waits_for_its_own_read(monkeypatch):
    b, om, r = old_sale(monkeypatch)
    now = et(DAY, 15, 59)
    monkeypatch.setattr(om, "now", lambda: now)
    assert poll(om, r) is St.PARTIAL and r.open
