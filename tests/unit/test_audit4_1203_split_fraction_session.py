"""#1203 (audit 4, E-8, suspected): the split-fraction sale (`CorporateActions._sell_split_fractions`) was sent
whenever a sleeve and the venue held a fraction, also from the corporate-action read after the close, and its client
id carried the day. Confirmed by these tests before the fix: after the close a DAY market sale went out (Alpaca
queues it for the next open) and the next morning's check, under a new day's client id, sent a second one while the
first was still open. Now: sent only inside the regular session, and an open `split_fraction` order of the sleeve is
reused (nothing new is sent) whatever its day."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from kaibot.broker.protocol import OrderRequest
from kaibot.engine.core_common import Day
from kaibot.engine.corporate import CorporateActions
from kaibot.engine.journal import Journal
from kaibot.engine.ledger import Action, Ledger
from kaibot.engine.orders import OrderManager

D1, D2 = date(2026, 12, 14), date(2026, 12, 15)
OPEN1 = datetime(2026, 12, 14, 14, 30, tzinfo=UTC)
OPEN2 = OPEN1 + timedelta(days=1)


class Venue:
    def __init__(self):
        self.sent: list[OrderRequest] = []

    def submit(self, req):
        self.sent.append(req)
        return {"id": f"o{len(self.sent)}", "client_order_id": req.client_order_id, "status": "new",
                "qty": str(req.qty), "filled_qty": "0"}

    def order(self, oid):
        return {"id": oid, "status": "new"}

    def order_by_client_id(self, coid):
        return {"id": "o1", "client_order_id": coid, "status": "new"}

    def open_orders(self):
        return []

    def activities(self, after=None, types=("FILL",)):
        return []


class Store:
    def __init__(self):
        self.events = []

    def event(self, kind, body, rid=None):
        self.events.append((kind, body))


class Eng(CorporateActions):
    def __init__(self):
        self.t = OPEN1 + timedelta(hours=2)
        self.venue = Venue()
        self.journal = Journal(":memory:", now=lambda: self.t)
        self.om = OrderManager(self.venue, self.journal, lambda: self.t, run_id=1)
        self.store = Store()
        self.day = Day(1, D1, OPEN1, 390, 1000.0)

    def now(self):
        return self.t

    def _rid(self):
        return 1

    def _md_om(self, rid):
        return self.om


def kept_book():
    led = Ledger()
    led.apply("run", {"run_id": 1, "amount": 1000.0})
    led.apply("fill", {"run_id": 1, "strategy": "s", "symbol": "B", "side": "buy", "qty": 15, "px": 30.0,
                       "fees": 0.0})
    led.apply("split", Action("B", str(D1), "split", ratio=1.5, price=20.0, ref="split:B:2026-12-14:1.5",
                              whole=True, kept=True).entry(1)[1])
    return led.book(1)


VENUE_POS = {"B": {"qty": "22.5"}}


def test_a_fraction_found_after_the_close_is_not_sent_until_the_session():
    e, b = Eng(), kept_book()
    e.t = OPEN1 + timedelta(minutes=390, hours=1)  # 17:00 ET: the evening read of the late corporate actions
    e._sell_split_fractions(b, D1, VENUE_POS)
    assert e.venue.sent == []
    e.t = OPEN2 - timedelta(minutes=20)  # before the next open, the day not started
    e._sell_split_fractions(b, D2, VENUE_POS)
    assert e.venue.sent == []
    e.t, e.day = OPEN2 + timedelta(minutes=1), Day(1, D2, OPEN2, 390, 1000.0)
    e._sell_split_fractions(b, D2, VENUE_POS)
    (req,) = e.venue.sent
    assert (req.symbol, req.side, req.qty, req.type, req.time_in_force) == ("B", "sell", 0.5, "market", "day")


def test_an_open_fraction_sale_of_an_earlier_day_is_reused_not_doubled():
    e, b = Eng(), kept_book()
    e._sell_split_fractions(b, D1, VENUE_POS)  # inside D1's session: sent
    assert len(e.venue.sent) == 1
    (open1,) = e.om.working(symbol="B")
    assert open1.purpose == "split_fraction" and open1.session == str(D1)
    e.t, e.day = OPEN2 + timedelta(minutes=1), Day(1, D2, OPEN2, 390, 1000.0)
    e._sell_split_fractions(b, D2, VENUE_POS)  # still open at the venue the next morning
    assert len(e.venue.sent) == 1 and len(e.om.working(symbol="B")) == 1


def test_inside_the_session_a_fraction_is_sold_once_per_sleeve():
    e, b = Eng(), kept_book()
    e._sell_split_fractions(b, D1, VENUE_POS)
    e._sell_split_fractions(b, D1, VENUE_POS)
    assert len(e.venue.sent) == 1
