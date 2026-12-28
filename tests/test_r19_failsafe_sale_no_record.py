"""Round 19 of the audit loop, R19-ENGINE-1: a fail-safe sells a holding while the engine runs and no corporate action
of the stock is on record. With no order of the run open nothing read the broker's fills: the sale stayed out of the
books all session, and "Flatten and stop" ended the run with the shares in them and the money missing. Now a holding the
broker holds fewer shares of makes the engine read the fills first (`_adopt_actions`)."""

from __future__ import annotations

from datetime import datetime

import pytest
from test_failsafe_drills import DAY1, DAY2, MD, QTY
from test_r17_stock_dividend_paid_later import fill
from test_r18_real_corporate_actions import (
    EX,
    FAILSAFE_ID,
    OTHER,
    RECENT,
    Alpaca,
    b_sales,
    flatten_and_stop,
    held,
    said,
    shares,
    spin,
    undone,
)

from kaibot.broker.protocol import BrokerError, OrderRequest

WHY = "B is in the ledger and gone from the broker, and Alpaca's record of the last 10 days names no action of it"


def sell(a, coid=FAILSAFE_ID, qty=QTY, oid="w1", activity=True, sym="B"):
    """`qty` of `sym` sold at the venue at $101 by somebody else than the engine."""
    a.broker.orders[oid] = {"id": oid, "client_order_id": coid, "symbol": sym, "side": "sell", "qty": str(qty),
                            "filled_qty": str(qty), "filled_avg_price": "101.0", "status": "filled", "type": "market",
                            "time_in_force": "day", "created_at": f"{DAY2}T13:40:00Z", "legs": []}
    left = float(a.broker.pos[sym]["qty"]) - qty
    if left > 0:
        a.broker.pos[sym]["qty"] = left
    else:
        a.broker.pos.pop(sym)
    if activity:
        shows(a, qty, oid, sym)


def shows(a, qty=QTY, oid="w1", sym="B", at=f"{DAY2}T13:40:00Z"):
    a.broker.fills.append({"id": f"{DAY2}::{oid}", "activity_type": "FILL", "order_id": oid, "symbol": sym,
                           "side": "sell", "qty": str(qty), "price": "101.0", "transaction_time": at})


def running(tmp_path, monkeypatch, feed=None):
    a = held(tmp_path, monkeypatch, feed or Alpaca())
    a.ticks(a.open2, 0, 20)
    assert said(a) == [] and shares(a) == {"A": 10.0, "B": float(QTY)}
    return a


def fills_asked(a, monkeypatch):
    real, asked = a.broker.activities, []

    def activities(after=None, types=("FILL",)):
        if "FILL" in types:
            asked.append(after)
        return real(after, types)
    monkeypatch.setattr(a.broker, "activities", activities)
    return asked


@pytest.mark.parametrize("feed", [None, spin(ex=EX, paid="2026-08-20")])
def test_the_sale_is_booked_in_the_session_at_its_own_price_once_also_over_a_restart(tmp_path, monkeypatch, feed):
    """Also with an action of another kind on record: the shares are gone because they were sold."""
    a = running(tmp_path, monkeypatch, feed and Alpaca(spin_offs=[feed]))
    cash = a.eng.ledger.book(a.rid).cash
    sell(a)
    a.ticks(a.open2, 20, 23)
    assert b_sales(a) == [(QTY, 101.0, "fail-safe sale")] and shares(a) == {"A": 10.0} and said(a) == []
    assert a.eng.ledger.book(a.rid).cash == pytest.approx(cash + 101 * QTY)
    a.restart()
    a.ticks(a.open2, 23, 60)
    assert b_sales(a) == [(QTY, 101.0, "fail-safe sale")] and a.eng.account_clean and a.eng.kill is None
    assert a.eng.entry_block() is None


def test_flatten_and_stop_books_the_sale_before_the_run_ends(tmp_path, monkeypatch):
    a = running(tmp_path, monkeypatch)
    fill(a, "sell", 10, DAY2, "A")  # B is all the run has
    rid, cash = a.rid, a.eng.ledger.book(a.rid).cash
    sell(a)
    flatten_and_stop(a, 20, 22)
    b = a.eng.ledger.book(rid)
    assert a.eng.run is None and b_sales(a) == [(QTY, 101.0, "fail-safe sale")]
    assert b.qty_by_symbol().get("B", 0) == 0 and b.cash == pytest.approx(cash + 101 * QTY)
    assert said(a, "run_ended_unchecked") == [] and said(a) == []


def test_a_partial_sale_is_booked_too_and_the_rest_stays(tmp_path, monkeypatch):
    a = running(tmp_path, monkeypatch)
    sell(a, qty=15)
    a.ticks(a.open2, 20, 23)
    assert b_sales(a) == [(15, 101.0, "fail-safe sale")] and shares(a)["B"] == QTY - 15 and a.eng.kill is None
    assert said(a) == [] and a.eng.account_clean


def test_a_sale_of_shares_two_rules_hold_is_booked_to_both(tmp_path, monkeypatch):
    a = running(tmp_path, monkeypatch)
    a.eng._book("position", {"run_id": a.rid, "strategy": OTHER, "symbol": "B", "qty": 10.0, "px": 100.0,
                             "session": DAY1})
    a.broker.pos["B"]["qty"] = QTY + 10
    sell(a, qty=QTY + 10)
    a.ticks(a.open2, 20, 30)
    assert sorted(q for q, *_ in b_sales(a)) == [10, QTY] and "B" not in shares(a)
    sold = [x for *_, x in a.eng.journal.entries(kinds=("fill",)) if x.get("order_id") == "w1"]
    assert {x["strategy"] for x in sold} == {MD, OTHER}


def test_a_sale_by_hand_is_said_and_never_booked(tmp_path, monkeypatch):
    a = running(tmp_path, monkeypatch)
    sell(a, "by-hand")
    a.ticks(a.open2, 20, 40)
    assert b_sales(a) == [] and shares(a)["B"] == QTY and a.eng.entry_block()
    assert [e["why"] for e in said(a)] == [
        f"{WHY}. The books do not have a sale of 40 B at $101.0 (order w1), and it is not the engine's or a "
        "fail-safe's: check who sold"]


def test_shares_gone_with_no_sale_are_said_as_before(tmp_path, monkeypatch):
    a = running(tmp_path, monkeypatch)
    a.broker.pos.pop("B")
    a.ticks(a.open2, 20, 40)
    assert b_sales(a) == [] and [e["why"] for e in said(a)] == [WHY]


def test_while_the_fills_cannot_be_read_the_runs_end_waits_and_then_the_sale_is_booked(tmp_path, monkeypatch):
    a = running(tmp_path, monkeypatch)
    fill(a, "sell", 10, DAY2, "A")
    sell(a)
    real = a.broker.activities

    def down(after=None, types=("FILL",)):
        if "FILL" in types:
            raise BrokerError(503, "down")
        return real(after, types)
    with monkeypatch.context() as m:
        m.setattr(a.broker, "activities", down)
        flatten_and_stop(a, 20, 32)
        assert a.eng.run is not None and b_sales(a) == []
        assert any(e.get("state") == "record_unread" for e in said(a, "command_waiting"))
    for k in range(32, 40):
        a.eng.apply_commands()
        a.ticks(a.open2, k, k + 1)
    assert a.eng.run is None and b_sales(a) == [(QTY, 101.0, "fail-safe sale")]


def test_a_sale_whose_order_cannot_be_read_is_not_called_one_by_hand(tmp_path, monkeypatch):
    a = running(tmp_path, monkeypatch)
    fill(a, "sell", 10, DAY2, "A")
    sell(a)
    real = a.broker.order

    def down(oid, *args):
        if oid == "w1":
            raise BrokerError(503, "down")
        return real(oid, *args)
    with monkeypatch.context() as m:
        m.setattr(a.broker, "order", down)
        flatten_and_stop(a, 20, 32)
        assert a.eng.run is not None and b_sales(a) == []
        assert "(order w1, which could not be read): the engine books it" in said(a)[-1]["why"]
    for k in range(32, 40):
        a.eng.apply_commands()
        a.ticks(a.open2, k, k + 1)
    assert a.eng.run is None and b_sales(a) == [(QTY, 101.0, "fail-safe sale")]


def test_a_sale_that_is_never_booked_holds_the_runs_end_one_session_at_most(tmp_path, monkeypatch):
    a = running(tmp_path, monkeypatch)
    fill(a, "sell", 10, DAY2, "A")
    sell(a)
    monkeypatch.setattr(a.eng.daily._manager(), "book_failsafe_sale", lambda *args, **kw: [])
    flatten_and_stop(a, 20, 32)
    assert a.eng.run is not None and [e["why"] for e in said(a)] == [
        f"{WHY}. The books do not have a sale of 40 B at $101.0 (order w1): the engine books it by itself and could "
        "not yet: tried again"]
    monkeypatch.setattr(a.eng, "_record_wait_over", lambda cid: True)
    for k in range(32, 40):
        a.eng.apply_commands()
        a.ticks(a.open2, k, k + 1)
    (e,) = said(a, "run_ended_unchecked")
    assert a.eng.run is None and e["ledger_shares"] == {"B": QTY}


def test_the_fills_are_not_read_every_minute_for_a_difference_that_stays(tmp_path, monkeypatch):
    a = running(tmp_path, monkeypatch)
    asked = fills_asked(a, monkeypatch)
    a.ticks(a.open2, 20, 40)
    quiet = len(asked)
    a.broker.pos.pop("B")
    a.ticks(a.open2, 40, 60)
    # every 5 minutes: the engine's read and the look for a sale; the reconciliation's own reads besides
    assert quiet == 0 and len(asked) <= 2 * 4 + 4


def test_a_sale_by_hand_beside_a_cash_merger_does_not_hide_that_another_stocks_sale_is_still_to_come(tmp_path,
                                                                                                     monkeypatch):
    """R19-ENGINE-2: B was sold by hand (the run's end does not wait for that), A by a fail-safe whose order cannot be
    read for some minutes: the run ended at once, with A in the books and its money missing."""
    a = undone(tmp_path, monkeypatch, RECENT, reported=False)
    a.ticks(a.open2, 0, 20)
    rid, cash, real = a.rid, a.eng.ledger.book(a.rid).cash, a.broker.order
    sell(a, "by-hand")
    sell(a, "kbdm-intraday-A-20260804-x.g1", 10, "wa", sym="A")

    def down(oid, *args):
        if oid == "wa":
            raise BrokerError(503, "down")
        return real(oid, *args)
    with monkeypatch.context() as m:
        m.setattr(a.broker, "order", down)
        flatten_and_stop(a, 20, 32)
        assert a.eng.run is not None and shares(a) == {"A": 10.0, "B": QTY}
        assert [e["state"] for e in said(a, "command_waiting") if e.get("state")] == ["cash_due"]
    for k in range(32, 40):
        a.eng.apply_commands()
        a.ticks(a.open2, k, k + 1)
    b = a.eng.ledger.book(rid)
    assert a.eng.run is None and b_sales(a) == [] and b.qty_by_symbol() == {"B": QTY}
    assert b.cash == pytest.approx(cash + 101 * 10)


# ------------------------------------------------ R19-ENGINE-3: Alpaca lists the sale later than a newer fill

def own_sale_booked(a, at):
    """The run's own sale of 1 A, filled at `at` and booked: the usual read asks for nothing older than 10 minutes
    before it from now on."""
    a.broker.pos["A"]["qty"] -= 1
    a.eng._book("fill", {"run_id": a.rid, "strategy": MD, "symbol": "A", "side": "sell", "qty": 1.0, "px": 50.0,
                         "fees": 0.0, "coid": f"kb{a.rid}-{MD}-A-20260804-sell-1", "session": DAY2, "ts": at,
                         "activity": "own1"})
    a.eng.daily._manager().last_fill = datetime.fromisoformat(at)


@pytest.mark.parametrize("restart", [False, True])
def test_a_sale_listed_after_a_newer_fill_was_booked_is_booked_once(tmp_path, monkeypatch, restart):
    """Sold at 13:50, listed at 14:06, after the run's own sale of 14:05 was booked: it was never read again."""
    a = running(tmp_path, monkeypatch)
    cash = a.eng.ledger.book(a.rid).cash
    a.ticks(a.open2, 20, 35)
    sell(a, activity=False)
    a.ticks(a.open2, 35, 36)
    own_sale_booked(a, f"{DAY2}T14:05:00+00:00")
    a.ticks(a.open2, 36, 37)
    assert b_sales(a) == [] and shares(a)["B"] == QTY
    shows(a, at=f"{DAY2}T13:50:00Z")
    if restart:
        a.restart()
    a.ticks(a.open2, 37, 45)
    assert b_sales(a) == [(QTY, 101.0, "fail-safe sale")] and shares(a) == {"A": 9.0}
    a.restart()
    a.ticks(a.open2, 45, 60)
    assert b_sales(a) == [(QTY, 101.0, "fail-safe sale")] and a.eng.account_clean and a.eng.kill is None
    assert a.eng.ledger.book(a.rid).cash == pytest.approx(cash + 50 + 101 * QTY)


def missed(a, monkeypatch, *rows, last=f"{DAY2}T14:05:00+00:00"):
    """The order manager's read with B looked for since DAY2 09:30, `rows` at the venue: the ids kept as not its own."""
    om = a.eng.daily._manager()
    om.last_fill = datetime.fromisoformat(last)
    a.broker.fills += [{"activity_type": "FILL", "order_id": f"o-{i}", "symbol": "B", "side": "sell", "qty": "1",
                        "price": "101.0", "id": i, **r} for i, r in rows]
    om.look = {"B": datetime.fromisoformat(f"{DAY2}T13:30:00+00:00")}
    om.read_fills()
    return om


def test_only_a_sale_of_the_missing_stock_since_the_run_holds_it_comes_back(tmp_path, monkeypatch):
    a = running(tmp_path, monkeypatch)
    om = a.eng.daily._manager()
    om.by_id["own"] = "x"
    om = missed(a, monkeypatch, ("yes", {"transaction_time": f"{DAY2}T13:45:00Z"}),
                ("before", {"transaction_time": f"{DAY2}T13:29:59Z"}),
                ("bought", {"transaction_time": f"{DAY2}T13:45:00Z", "side": "buy"}),
                ("other", {"transaction_time": f"{DAY2}T13:45:00Z", "symbol": "A"}),
                ("known", {"transaction_time": f"{DAY2}T13:45:00Z", "order_id": "own"}),
                ("new", {"transaction_time": f"{DAY2}T14:00:00Z", "symbol": "A"}))
    assert set(om.foreign) == {"yes", "new"}
    om.foreign.clear()
    om.read_fills()
    assert set(om.foreign) == {"new"}, "one read only, not every read"


def test_a_long_read_that_fails_leaves_the_usual_one(tmp_path, monkeypatch):
    a = running(tmp_path, monkeypatch)
    real = a.broker.activities

    def truncated(after=None, types=("FILL",)):
        if after < datetime.fromisoformat(f"{DAY2}T13:50:00+00:00"):
            raise BrokerError(0, "activities truncated")
        return real(after, types)
    monkeypatch.setattr(a.broker, "activities", truncated)
    om = missed(a, monkeypatch, ("new", {"transaction_time": f"{DAY2}T14:00:00Z"}))
    assert set(om.foreign) == {"new"} and "truncated" in om.errors[-1][1]


# ------------------------------------------------ whose sale it is

def test_the_runs_own_sale_whose_fill_is_still_due_is_left_to_its_own_rules(tmp_path, monkeypatch):
    """Its order is finished and its fill not listed yet: `daily.sync` and the owner (#529) have rules for that, so
    nothing more is read for it here and the run's end does not wait for it."""
    a = running(tmp_path, monkeypatch)
    om = a.eng.daily._manager()
    coid = om.next_coid(a.rid, MD, "B", DAY2, "target", side="sell")
    om.submit(OrderRequest("B", "sell", QTY, "market", "day", coid), strategy=MD, purpose="target", session=DAY2,
              override_block=True)
    r = om.orders[coid]
    a.broker.orders[r.order_id].update(status="filled", filled_qty=str(QTY), filled_avg_price="101.0")
    a.broker.pos.pop("B")
    monkeypatch.setattr(a.broker, "advance", lambda t: None)
    monkeypatch.setattr(a.broker, "fills", [])
    om._poll(r)
    assert list(om.settling) == [coid]
    monkeypatch.setattr(a.eng.daily, "sync", lambda **kw: pytest.fail("read again for the run's own sale"))
    assert a.eng._adopt_actions(a.eng.ledger.book(a.rid), a.eng.day.day) is None
    assert [e["why"] for e in said(a)] == [WHY] and om.look == {}


def test_a_fail_safe_stop_that_filled_and_is_not_adopted_yet_is_not_called_a_sale_by_hand(tmp_path, monkeypatch):
    a = running(tmp_path, monkeypatch)
    sell(a, f"kbdm-{MD}-B-20260804-dmstop.g1")
    a.broker.orders["w1"].update(type="stop", stop_price="101.0")
    monkeypatch.setattr(a.eng.daily.stops, "adopt", lambda *args, **kw: [])
    wait = a.eng._adopt_actions(a.eng.ledger.book(a.rid), a.eng.day.day)
    assert a.eng.daily._failsafe_stops == {"w1": True} and wait[0] == "cash_due"
    assert [e["why"] for e in said(a)] == [
        f"{WHY}. The books do not have a sale of 40 B at $101.0 (order w1): the engine books it by itself and could "
        "not yet: tried again"]
