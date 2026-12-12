"""#1345 (nightly fuzz, broker_payloads, run 48985263226 on 48eaf18): #980 checked each fill quantity of the cancel
check (`OrderManager._gone_from_open`) through broker/payloads.number, but not their sum. Two finite quantities of
about 1e308 add up to `inf`, and the order read failing (422) was journalled `filled` with cum = inf.

The rule (as #980's for one row): a sum of venue numbers that is not finite, or that is above the order's own
quantity, is an answer that cannot be used. It confirms nothing (the order stays as it was), and the anomaly is
recorded once (`OrderManager.invalid`), never "filled". The same holds for the other places that add or multiply
venue numbers: the venue's position read by the cancel check and the lost check, the fills `read_fills` books to one
order, and the ledger's sleeve after a fill."""

from __future__ import annotations

import math

import pytest
from test_cancel_without_order_read import adopted_stop

from kaibot.engine.ledger import Ledger
from kaibot.engine.orders import St

BIG = "1e308"


def fill_row(oid, i, qty, side="sell", price="1"):
    return {"id": f"a{i}", "order_id": oid, "symbol": "A", "side": side, "qty": qty, "price": price,
            "transaction_time": f"2026-09-15T15:00:0{i}Z", "activity_type": "FILL"}


def cancel_with(monkeypatch, rows, ledger=0.0, have=0):
    b, om, r = adopted_stop(monkeypatch, ledger=ledger)
    monkeypatch.setattr(b, "open_orders", lambda: [])
    monkeypatch.setattr(b, "activities", lambda after=None, types=("FILL",): rows(r.order_id))
    b.pos["A"] = {"qty": have, "avg_entry_price": 100.0}
    om.cancel(r.coid)
    return b, om, r


def om_states(om, coid):
    return [body for _, _, k, body in om.journal.entries(kinds=("om_state",)) if body.get("coid") == coid]


def test_fill_quantities_whose_sum_overflows_confirm_nothing_1345(monkeypatch):
    """The fuzz input's path: two fills of 1e308 each (each one finite) on a 30-share order."""
    _, om, r = cancel_with(monkeypatch, lambda oid: [fill_row(oid, 1, BIG), fill_row(oid, 2, BIG)])
    assert r.state is St.PENDING_CANCEL and math.isfinite(r.cum)
    assert all(b.get("cum") is None or math.isfinite(b["cum"]) for b in om_states(om, r.coid))
    assert "not finite" in om.invalid[f"order:{r.coid}"]


def test_fills_adding_up_to_more_than_the_order_confirm_nothing_1345(monkeypatch):
    """20 + 20 on a 30-share order: no venue fills an order beyond its quantity, so neither "filled" nor a
    `cum` of 40 is journalled (that `cum` stayed "unbooked" for ever, as the double activity of 7 Dec did)."""
    _, om, r = cancel_with(monkeypatch, lambda oid: [fill_row(oid, 1, "20"), fill_row(oid, 2, "20")])
    assert r.state is St.PENDING_CANCEL and r.cum <= r.qty
    assert "above the order's quantity" in om.invalid[f"order:{r.coid}"]


def test_the_anomaly_is_recorded_once_and_a_good_read_later_confirms_1345(monkeypatch, caplog):
    rows = [fill_row("x", 1, BIG), fill_row("x", 2, BIG)]
    b, om, r = cancel_with(monkeypatch, lambda oid: [{**x, "order_id": oid} for x in rows])
    om.sync()
    om.sync()
    assert r.state is St.PENDING_CANCEL and f"order:{r.coid}" in om.invalid
    assert sum("add up to inf" in m for m in caplog.messages) == 1  # logged once, however often it is read
    rows[:] = [fill_row("x", 1, "30")]
    om.sync()
    assert r.state is St.FILLED and r.cum == 30.0 and f"order:{r.coid}" not in om.invalid


def test_a_fill_of_the_other_side_under_the_order_is_not_its_own_quantity_1345(monkeypatch):
    """A bracket's legs sell under the buy's record (read_fills): the cancel check counts the record's own side."""
    _, _, r = cancel_with(monkeypatch, lambda oid: [fill_row(oid, 1, "30"), fill_row(oid, 2, "30", side="buy")])
    assert r.state is St.FILLED and r.cum == 30.0


@pytest.mark.parametrize("have", ["inf", "nan", "x"])
def test_a_position_that_cannot_be_read_confirms_no_cancel_1345(monkeypatch, have):
    """The sale's check of the venue's position against the ledger: a NaN compared False and confirmed the cancel."""
    _, _, r = cancel_with(monkeypatch, lambda oid: [], ledger=30.0, have=have)
    assert r.state is St.PENDING_CANCEL


def test_fills_booked_to_one_order_never_go_beyond_its_quantity_1345(monkeypatch):
    """read_fills: each fill passes payloads.fill, but two 1e308 fills on one order made its `booked` inf (and the
    ledger's sleeve with it). A fill that takes the order beyond its own quantity is not booked: it is kept as a
    fill nobody can attribute (`foreign`, marked INVALID, so the reconciliation blocks the symbol), recorded once."""
    b, om, r = adopted_stop(monkeypatch, ledger=30.0)
    rows = [fill_row(r.order_id, 1, "20", price="90"), fill_row(r.order_id, 2, "20", price="90"),
            fill_row(r.order_id, 3, BIG, price="1")]
    monkeypatch.setattr(b, "activities", lambda after=None, types=("FILL",): rows)
    got = om.read_fills()
    assert [f.activity for f in got] == ["a1"] and r.booked == 20.0
    assert set(om.foreign) == {"a2", "a3"} and all(om.foreign[a].get("_invalid") for a in ("a2", "a3"))
    assert "beyond the order's quantity" in om.invalid["a2"]
    assert om.read_fills() == [] and r.booked == 20.0  # read again: still not booked
    assert all(math.isfinite(x) for x in (r.booked, r.value))


def test_the_ledger_refuses_a_fill_that_takes_a_sleeve_beyond_a_number_1345():
    """The ledger's own guard (#656 checked the value and the cash only): the sleeve's shares must stay finite."""
    led = Ledger()
    led.apply("run", {"run_id": 1, "amount": 100000.0})
    body = {"run_id": 1, "strategy": "s", "symbol": "A", "side": "buy", "px": 1e-300, "fees": 0.0}
    led.apply("fill", {**body, "qty": 1e308, "activity": "a1"})
    led.apply("fill", {**body, "qty": 1e308, "activity": "a2"})
    book = led.book(1)
    assert all(math.isfinite(s.qty) and math.isfinite(s.cost) for s in book.sleeves.values())
    assert math.isfinite(book.cash)


def test_the_same_activity_read_again_is_booked_once_and_never_refused_1345(monkeypatch):
    """Product on #1368: a good fill read again (a later page, a restart's look-back) is deduplicated by its id
    BEFORE the quantity bound, so the bound never holds a legitimate fill as unattributed."""
    b, om, r = adopted_stop(monkeypatch, ledger=30.0)
    rows = [fill_row(r.order_id, 1, "30", price="90")]
    monkeypatch.setattr(b, "activities", lambda after=None, types=("FILL",): rows)
    assert [f.activity for f in om.read_fills()] == ["a1"]
    assert om.read_fills() == [] and om.read_fills() == []  # the same id twice more
    assert r.booked == 30.0 and om.invalid == {} and om.foreign == {}


def test_the_same_activity_after_a_restart_is_booked_once_and_never_refused_1345(monkeypatch):
    from kaibot.engine.orders import OrderManager

    b, om, r = adopted_stop(monkeypatch, ledger=30.0)
    rows = [fill_row(r.order_id, 1, "30", price="90")]
    monkeypatch.setattr(b, "activities", lambda after=None, types=("FILL",): rows)
    om.read_fills()
    om2 = OrderManager(b, om.journal, om.now, run_id=om.run_id, position=om.position)  # folded from the journal
    assert om2.read_fills() == [] and om2.orders[r.coid].booked == 30.0
    assert om2.invalid == {} and om2.foreign == {}


def test_a_second_activity_that_overfills_is_held_as_invalid_1345(monkeypatch):
    b, om, r = adopted_stop(monkeypatch, ledger=30.0)
    rows = [fill_row(r.order_id, 1, "30", price="90"), fill_row(r.order_id, 2, "1", price="90")]
    monkeypatch.setattr(b, "activities", lambda after=None, types=("FILL",): rows)
    assert [f.activity for f in om.read_fills()] == ["a1"]
    assert r.booked == 30.0 and list(om.foreign) == ["a2"] and om.foreign["a2"].get("_invalid")
    assert "beyond the order's quantity 30" in om.invalid["a2"]
