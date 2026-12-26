"""#926 (found by the DST liveness mode): a cancel whose single-order read (`GET /v2/orders/{id}`) fails is confirmed
by the other reads instead: an order not among the open orders is canceled, or filled when its activities cover its
shares; still listed, any of those reads failing, or a sale's shares missing at the venue (a fill whose activity is
late), and it stays `pending_cancel`. Before, every due sale behind a fail-safe stop the venue had already cancelled
waited the whole send window for that one endpoint."""

from __future__ import annotations

import math

import pytest
from test_adopt_failsafe_stops import DAY, MD, failsafe_stop, setup

from kaibot.broker.protocol import BrokerError
from kaibot.engine.orders import St


def down(*_a, **_k):
    raise BrokerError(503, "service unavailable")


def adopted_stop(monkeypatch, qty=30, ledger=30.0):
    b, clock, om, _, _ = setup(qty=qty)
    om.position = lambda symbol: ledger  # the ledger's shares of the symbol
    r = om.adopt_order(failsafe_stop(b, clock, qty=qty), strategy=MD, purpose="stop", session=DAY)
    assert r.state is St.ACCEPTED
    monkeypatch.setattr(b, "order", down)  # the single-order read is down from here on
    return b, om, r


def test_a_cancel_the_venue_did_is_confirmed_from_the_open_orders_when_the_order_read_is_down(monkeypatch):
    b, om, r = adopted_stop(monkeypatch)
    om.cancel(r.coid)
    assert r.state is St.CANCELED and "not among the open orders" in r.reason
    assert not r.open and b.open_orders() == []


def test_a_stop_still_listed_among_the_open_orders_stays_pending_cancel(monkeypatch):
    b, om, r = adopted_stop(monkeypatch)
    monkeypatch.setattr(b, "cancel", lambda order_id: None)  # the venue has not acted on the request yet
    om.cancel(r.coid)
    assert r.state is St.PENDING_CANCEL
    om.sync()
    assert r.state is St.PENDING_CANCEL and r.open


@pytest.mark.parametrize("read", ["open_orders", "activities", "positions"])
def test_any_other_read_failing_keeps_the_cancel_unconfirmed(monkeypatch, read):
    b, om, r = adopted_stop(monkeypatch)
    monkeypatch.setattr(b, read, down)
    om.cancel(r.coid)
    assert r.state is St.PENDING_CANCEL
    monkeypatch.setattr(b, read, getattr(type(b), read).__get__(b))  # the read is back: confirmed at the next sync
    om.sync()
    assert r.state is St.CANCELED


def test_a_sales_shares_missing_at_the_venue_keep_the_cancel_unconfirmed(monkeypatch):
    """The venue holds fewer shares than the ledger: the stop may have filled with its activity late. Not canceled
    on a guess (a sale of shares that are gone)."""
    b, om, r = adopted_stop(monkeypatch)
    om.cancel(r.coid)
    assert r.state is St.CANCELED  # (the venue's position equals the ledger's)
    _, om2, r2 = adopted_stop(monkeypatch, ledger=40.0)
    om2.cancel(r2.coid)
    assert r2.state is St.PENDING_CANCEL


def test_a_buys_extra_shares_at_the_venue_keep_the_cancel_unconfirmed(monkeypatch):
    """Soak 24 Dec (seed 74969467): the buy had filled, its activity came 45 minutes late and the order read was down.
    It was called canceled with nothing filled: its shares stayed held and unbooked after "Flatten and stop"."""
    b, om, r = adopted_stop(monkeypatch)
    om.position = lambda symbol: r.booked  # the ledger has what was booked
    r.side = "buy"
    monkeypatch.setattr(b, "open_orders", lambda: [])
    fills: list[dict] = []
    monkeypatch.setattr(b, "activities", lambda after=None, types=("FILL",): fills)
    om.cancel(r.coid)  # the venue holds 30, the ledger nothing
    assert r.state is St.PENDING_CANCEL
    fills.append({"id": "a1", "order_id": r.order_id, "symbol": "A", "side": "buy", "qty": "30", "price": "90",
                  "transaction_time": "2026-09-15T15:00:00Z", "activity_type": "FILL"})
    om.sync()  # its fill is there and explains them
    assert r.state is St.FILLED and r.cum == 30


@pytest.mark.parametrize("side", ["buy", "sell"])
def test_a_part_filled_known_from_the_orders_own_view_explains_the_venues_shares(monkeypatch, side):
    """The order's last view said 10 filled (`cum`); their activity is late, so the ledger has not booked them. The
    venue's 10 shares of difference are those, and the cancel is confirmed with 10 filled (before: it waited)."""
    b, om, r = adopted_stop(monkeypatch)  # the venue holds 30
    r.side, r.cum = side, 10.0
    ledger = {"buy": 20.0, "sell": 40.0}[side]
    om.position = lambda symbol: ledger
    monkeypatch.setattr(b, "open_orders", lambda: [])
    monkeypatch.setattr(b, "activities", lambda after=None, types=("FILL",): [])
    om.cancel(r.coid)
    assert r.state is St.CANCELED and r.cum == 10
    _, om2, r2 = adopted_stop(monkeypatch, ledger={"buy": 15.0, "sell": 45.0}[side])  # 5 more nobody explains
    r2.side, r2.cum = side, 10.0
    om2.cancel(r2.coid)
    assert r2.state is St.PENDING_CANCEL


def test_a_buys_cancel_is_confirmed_when_the_venue_holds_what_the_ledger_does(monkeypatch):
    b, om, r = adopted_stop(monkeypatch)
    r.side = "buy"
    om.cancel(r.coid)
    assert r.state is St.CANCELED and r.cum == 0


def test_a_stop_whose_activities_cover_its_shares_is_filled(monkeypatch):
    b, om, r = adopted_stop(monkeypatch, ledger=0.0)
    oid = r.order_id
    monkeypatch.setattr(b, "open_orders", lambda: [])
    monkeypatch.setattr(b, "activities", lambda after=None, types=("FILL",): [
        {"id": "a1", "order_id": oid, "symbol": "A", "side": "sell", "qty": "30", "price": "90",
         "transaction_time": "2026-09-15T15:00:00Z", "activity_type": "FILL"}])
    b.pos["A"] = {"qty": 0, "avg_entry_price": 100.0}
    om.cancel(r.coid)
    assert r.state is St.FILLED and r.cum == 30


def test_an_activity_delivered_twice_is_one_fill(monkeypatch):
    """Soak 7 Dec (seed 797652350, christmas_no_calendar, the wide book): the venue's activities listed one fill twice
    (same id) while the order read was down. Summed twice, a 30-share order read "60 of 30 filled": `cum` 60 against
    30 booked, an "unbooked" difference no booking could clear, and Flatten and stop waited for it for ever. One id
    is one fill, as `read_fills` books it."""
    b, om, r = adopted_stop(monkeypatch, ledger=0.0)
    oid = r.order_id
    fill = {"id": "a1", "order_id": oid, "symbol": "A", "side": "sell", "qty": "30", "price": "90",
            "transaction_time": "2026-09-15T15:00:00Z", "activity_type": "FILL"}
    monkeypatch.setattr(b, "open_orders", lambda: [])
    monkeypatch.setattr(b, "activities", lambda after=None, types=("FILL",): [fill, dict(fill)])
    b.pos["A"] = {"qty": 0, "avg_entry_price": 100.0}
    om.cancel(r.coid)
    assert r.state is St.FILLED and r.cum == 30 and "30 of 30 filled" in r.reason


def test_two_fills_of_one_order_under_different_ids_still_add_up(monkeypatch):
    b, om, r = adopted_stop(monkeypatch, ledger=0.0)
    oid = r.order_id
    rows = [{"id": f"a{i}", "order_id": oid, "symbol": "A", "side": "sell", "qty": "15", "price": "90",
             "transaction_time": "2026-09-15T15:00:00Z", "activity_type": "FILL"} for i in (1, 2)]
    monkeypatch.setattr(b, "open_orders", lambda: [])
    monkeypatch.setattr(b, "activities", lambda after=None, types=("FILL",): rows)
    b.pos["A"] = {"qty": 0, "avg_entry_price": 100.0}
    om.cancel(r.coid)
    assert r.state is St.FILLED and r.cum == 30


@pytest.mark.parametrize("qty", ["inf", "-30", "NaN", "x"], ids=["inf", "negative", "NaN", "text"])
def test_a_fill_activity_without_a_usable_quantity_confirms_nothing_980(monkeypatch, qty):
    """#980 (nightly fuzz, broker_payloads): an activity whose quantity is "inf" journalled om_state filled with
    cum=inf ("inf of 10 filled"). Read through broker/payloads.number as read_fills does, a bad row is an answer
    that cannot be used: the cancel stays pending, nothing is confirmed on it."""
    b, om, r = adopted_stop(monkeypatch, ledger=0.0)
    row = {"id": "a1", "order_id": r.order_id, "symbol": "A", "side": "sell", "qty": qty, "price": "90",
           "transaction_time": "2026-09-15T15:00:00Z", "activity_type": "FILL"}
    monkeypatch.setattr(b, "open_orders", lambda: [])
    monkeypatch.setattr(b, "activities", lambda after=None, types=("FILL",): [row])
    b.pos["A"] = {"qty": 0, "avg_entry_price": 100.0}
    om.cancel(r.coid)
    assert r.state not in (St.FILLED, St.CANCELED) and math.isfinite(r.cum)


def test_a_fill_activity_with_no_quantity_is_left_out_and_does_not_block_the_cancel_980(monkeypatch):
    """#980: a row with no quantity at all is not counted (read_fills would not book it either); the open orders
    and the remaining fills still confirm the cancel."""
    b, om, r = adopted_stop(monkeypatch, ledger=0.0)
    rows = [{"id": "a1", "order_id": r.order_id, "symbol": "A", "side": "sell", "qty": None, "price": "90",
             "transaction_time": "2026-09-15T15:00:00Z", "activity_type": "FILL"},
            {"id": "a2", "order_id": r.order_id, "symbol": "A", "side": "sell", "price": "90",
             "transaction_time": "2026-09-15T15:00:01Z", "activity_type": "FILL"}]
    monkeypatch.setattr(b, "open_orders", lambda: [])
    monkeypatch.setattr(b, "activities", lambda after=None, types=("FILL",): rows)
    b.pos["A"] = {"qty": 0, "avg_entry_price": 100.0}
    om.cancel(r.coid)
    assert r.state is St.CANCELED and r.cum == 0.0 and isinstance(r.cum, float)


def test_nothing_filled_journals_a_float_cum_980(monkeypatch):
    """#980: with no fill the confirmed cancel journalled cum as the int 0 (max(0, 0.0) keeps the int)."""
    b, om, r = adopted_stop(monkeypatch, ledger=30.0)
    monkeypatch.setattr(b, "open_orders", lambda: [])
    monkeypatch.setattr(b, "activities", lambda after=None, types=("FILL",): [])
    om.cancel(r.coid)
    assert r.state is St.CANCELED and isinstance(r.cum, float)


# ---------------------------------------------------------------- #1462: a cancel the venue never got


def test_a_cancel_that_never_reached_the_venue_is_sent_again_while_the_order_read_is_down_1462(monkeypatch):
    """DST 2797259896 (liveness, christmas_no_calendar): the engine journalled C's fail-safe stop `pending_cancel` and
    was killed before the request reached the venue. After the restart the single-order read was down (kept fault),
    and the open orders listed the stop as plain `new`: the venue had no cancel request. The #491 resend lived only
    behind the single-order read, so nobody asked again; the due sale waited past the half-day close. Now a stop the
    open orders still list WITHOUT the venue's `pending_cancel` is asked again on the same schedule, and the next
    read confirms it."""
    b, om, r = adopted_stop(monkeypatch)
    real_cancel = b.cancel
    monkeypatch.setattr(b, "cancel", lambda order_id: None)  # the request never reaches the venue (a kill, a drop)
    om.cancel(r.coid)
    assert r.state is St.PENDING_CANCEL
    om.cancel_asked.clear()  # a new process: the journal says pending_cancel, this process asked nothing
    monkeypatch.setattr(b, "cancel", real_cancel)  # the venue answers again; only the order read stays down
    assert [o["status"] for o in b.open_orders() if o["id"] == r.order_id] != ["pending_cancel"]
    om.sync()  # asked again: the venue cancels it
    om.sync()  # the open orders no longer list it: confirmed
    assert r.state is St.CANCELED and not r.open
    assert any("cancel sent again" in why for c, why in om.errors if c == r.coid)


def test_the_resend_keeps_its_schedule_while_the_order_read_is_down_1462(monkeypatch):
    """The resend is not a request per pass: before CANCEL_RESEND_S nothing is asked again."""
    b, om, r = adopted_stop(monkeypatch)
    asked = []
    monkeypatch.setattr(b, "cancel", lambda order_id: asked.append(order_id))  # the venue never acts on it
    om.cancel(r.coid)
    assert len(asked) == 1
    om.sync()
    om.sync()
    assert len(asked) == 1 and r.state is St.PENDING_CANCEL  # not due yet
    om.now.advance(seconds=16)  # the manager's clock (a SimClock here)
    om.sync()
    assert len(asked) == 2 and r.state is St.PENDING_CANCEL


def test_a_stop_the_venue_lists_as_pending_cancel_is_not_asked_again_1462(monkeypatch):
    b, om, r = adopted_stop(monkeypatch)
    asked = []
    monkeypatch.setattr(b, "cancel", lambda order_id: asked.append(order_id))
    om.cancel(r.coid)
    shown = b.open_orders
    monkeypatch.setattr(b, "open_orders", lambda: [{**o, "status": "pending_cancel"} for o in shown()])
    om.cancel_asked.clear()
    om.sync()
    assert len(asked) == 1 and r.state is St.PENDING_CANCEL
