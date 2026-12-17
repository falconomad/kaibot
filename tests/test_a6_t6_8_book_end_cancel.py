"""Audit 6, T6-8 (#1688): the book end's "cancel every working order" had no test.

When the multi-day book reaches its run end, `Engine._book_end` step 3 cancels the daily path's working orders
(`LiveDaily.close_book`) before it sells the book. No test had a working order at that moment, so mutation BE2
(`close_book()` -> `pass`) survived every file that runs `_book_end`. Here a buy of the daily path is still working
(a closing-auction buy, a slow or halted name) when the book ends: it must be cancelled at the venue, before the
book's sale, and the book must still be sold."""

from __future__ import annotations

from test_failsafe_drills import MD
from test_m9_book_end import _held, _kinds

from kaibot.broker.protocol import OrderRequest
from kaibot.engine.live_daily import LiveDaily


def test_t6_8_a_working_buy_is_cancelled_at_the_venue_when_the_book_ends(tmp_path, monkeypatch):
    a, f = _held(tmp_path, monkeypatch)
    ld = a.eng.daily
    om = ld._manager()
    session = str(a.eng.day.day)
    coid = om.next_coid(a.rid, MD, "B", session, "target", side="buy")
    px = float(a.eng.market.last_close("B"))
    rec = om.submit(OrderRequest("B", "buy", 5, "limit", "day", coid, limit_price=round(px * 0.5, 2)),
                    strategy=MD, purpose="target", session=session)
    assert rec.open and rec.order_id is not None
    assert a.broker.orders[rec.order_id]["status"] not in ("canceled", "filled")

    order: list[str] = []
    real_close_book, real_submit = LiveDaily.close_book, a.broker.submit

    def close_book(self):
        out = real_close_book(self)
        order.append("cancel")
        return out

    def submit(req, *x, **kw):
        if req.side == "sell":
            order.append("sell")
        return real_submit(req, *x, **kw)

    monkeypatch.setattr(LiveDaily, "close_book", close_book)
    monkeypatch.setattr(a.broker, "submit", submit)
    f.bar = f.broker = 0.5  # a real fall: the bars and the broker agree
    a.ticks(a.open1, 40, 42)
    assert _kinds(a.eng, "md_book_end")
    assert a.broker.orders[rec.order_id]["status"] == "canceled"  # before: it could still fill after the sale
    assert order and order[0] == "cancel" and "sell" in order[1:]
    a.ticks(a.open1, 42, 45)
    assert "B" not in a.broker.pos  # the book is still sold


def test_t6_8_close_book_cancels_only_the_daily_paths_working_orders_not_its_stops():
    from types import SimpleNamespace

    cancelled = []
    working = [SimpleNamespace(purpose="target", order_id="1", coid="a"),
               SimpleNamespace(purpose="stop", order_id="2", coid="b"),
               SimpleNamespace(purpose="target", order_id=None, coid="c")]  # never reached the venue
    om = SimpleNamespace(working=lambda: working, cancel=cancelled.append)
    ld = LiveDaily.__new__(LiveDaily)
    ld.om = om
    assert ld.close_book() == ["a"] and cancelled == ["a"]
