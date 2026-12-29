"""Nightly soak of 29 Dec 2026 (seed 956698356, summer, book_loop, liveness): "Flatten and stop" sold 8 of 11 shares,
the engine was killed until the next morning and the venue expired the rest at the close. The next session only the
single-order read (`GET /v2/orders/{id}`) was down: the old sale stayed `partially_filled`, so the last 3 shares were
not sold all day and the run did not end. A flatten's sale is read by its client id then (`_flatten_by_client_id`):
the venue's own view of the same order. Nothing is concluded from fills or positions, which can both be late."""

from __future__ import annotations

import pytest
from test_order_manager import DAY, manager, venue

from kaibot.broker.protocol import BrokerError, OrderRequest
from kaibot.engine.orders import St


def down(*_a, **_k):
    raise BrokerError(503, "service unavailable")


def part_sold(monkeypatch, purpose="flatten", **view):
    """A sale of 11 with 8 filled and booked; the read by order id is down, the one by client id answers `view`."""
    b, clock = venue()
    om, _journal, _booked = manager(b, clock)
    b.pos["A"] = {"qty": 11, "avg_entry_price": 100.0}
    om.submit(OrderRequest("A", "sell", 11, "limit", "day", "x", limit_price=500.0), strategy="trend_momentum",
              purpose=purpose, session=DAY)
    (r,) = om.orders.values()
    assert r.state is St.ACCEPTED and r.order_id
    r.state, r.cum, r.booked = St.PARTIAL, 8.0, 8.0
    b.pos["A"] = {"qty": 3, "avg_entry_price": 100.0}
    row = {**b.order(r.order_id), "status": "expired", "filled_qty": "8", "filled_avg_price": "100", **view}
    asked: list[str] = []

    def by_client_id(coid):
        asked.append(coid)
        return row

    monkeypatch.setattr(b, "order", down)
    monkeypatch.setattr(b, "order_by_client_id", by_client_id)
    return b, om, r, asked


def test_the_sale_ends_as_the_venue_says_by_its_client_id(monkeypatch):
    _, om, r, asked = part_sold(monkeypatch)
    om._poll(r)
    assert r.state is St.EXPIRED and r.cum == 8 and not r.open and asked == [r.coid]
    assert [c for c, why in om.errors if why.startswith("poll: 503")] == [r.coid]  # the failing read is still said


def test_a_fill_nobody_has_booked_yet_is_waited_for(monkeypatch):
    """The venue says all 11 are sold while the activities and the position are late: filled with 3 still to book, so
    no second sale (`settling`)."""
    _, om, r, _ = part_sold(monkeypatch, status="filled", filled_qty="11")
    om._poll(r)
    assert r.state is St.FILLED and r.cum == 11 and r.booked == 8 and r.coid in om.settling


def test_a_sale_still_working_stays_open(monkeypatch):
    _, om, r, _ = part_sold(monkeypatch, status="partially_filled")
    om._poll(r)
    assert r.state is St.PARTIAL and r.open


@pytest.mark.parametrize("answer", [None, {"id": "another", "status": "expired", "filled_qty": "8"}, {}, down],
                         ids=["nothing", "another_order", "empty", "down"])
def test_no_answer_about_this_order_changes_nothing(monkeypatch, answer):
    b, om, r, _ = part_sold(monkeypatch)
    monkeypatch.setattr(b, "order_by_client_id", answer if callable(answer) else lambda coid: answer)
    om._poll(r)
    assert r.state is St.PARTIAL and r.open


@pytest.mark.parametrize("purpose", ["buy", "sell", "stop"])
def test_other_orders_keep_their_own_rules(monkeypatch, purpose):
    _, om, r, asked = part_sold(monkeypatch, purpose=purpose)
    om._poll(r)
    assert r.state is St.PARTIAL and r.open and asked == []
