"""Nightly soak of 17 Dec 2026 (run 50013986532, seed 515286553 summer book_loop, invariant 14b): "Flatten and stop"
sold one sleeve in two sales. The day's carry buy (30 C) was cancelled by the flatten, but the venue had filled it
already: the order manager showed it `filled` with its activity not booked yet, and the flatten sized its sale from
the ledger's sleeve alone (9 C). The next pass, once the buy was booked, sold the other 30 in a second sale.

Now the multi-day flatten does not sell a symbol while the run's order manager holds a finished BUY of today in it
whose fill is not booked yet (its activity is on its way, as `OrderManager.unbooked_sold` waits for it): the next
pass sells the whole sleeve in one sale. An unbooked buy from an earlier New York day no longer holds the sale."""

from __future__ import annotations

from datetime import timedelta

from test_failsafe_drills import MD, QTY
from test_flatten_via_om import _coid, _flatten, _held, _sales

from kaibot.engine.orders import OrderRecord, St


def _unbooked_buy(a, *, created, cum=30.0):
    r = OrderRecord(coid=f"kb{a.rid}-{MD}-B-carry-1", strategy=MD, symbol="B", side="buy", qty=cum,
                    state=St.FILLED, cum=cum, booked=0.0, purpose="carry", created=created.isoformat())
    a.eng.daily.om.settling[r.coid] = r
    return r


def test_soak_515286553_flatten_waits_for_an_unbooked_buy_of_today(tmp_path, monkeypatch):
    a = _held(tmp_path, monkeypatch)
    r = _unbooked_buy(a, created=a.eng.now())
    failed: dict = {}
    a.eng._flatten_md("book_drawdown", failed, a.eng.monotonic())
    assert _sales(a) == []  # no sale sized without the buy's shares
    assert "B" in failed and "to be booked" in str(failed["B"])
    a.eng.daily.om.settling.pop(r.coid)  # the buy's activity is booked: the next pass sells the sleeve, once
    _flatten(a)
    (o,) = _sales(a)
    assert o["client_order_id"] == _coid(a) and float(o["qty"]) == QTY


def test_soak_515286553_an_unbooked_buy_of_an_earlier_day_does_not_hold_the_sale(tmp_path, monkeypatch):
    a = _held(tmp_path, monkeypatch)
    _unbooked_buy(a, created=a.eng.now() - timedelta(days=2))
    _flatten(a)
    assert len(_sales(a)) == 1


def test_soak_515286553_an_unbooked_sale_does_not_hold_the_flatten(tmp_path, monkeypatch):
    a = _held(tmp_path, monkeypatch)
    r = _unbooked_buy(a, created=a.eng.now(), cum=2.0)
    r.side = "sell"
    _flatten(a)
    assert len(_sales(a)) == 1
