"""Round 19 of the audit loop, R19-ENGINE-4: the engine was off for the whole session of a stock's ex-date (or could not
read Alpaca's record all day). The dividend was never booked: only `ex_date == today` was asked for, and Alpaca's paper
account never pays one, so nothing booked it later either. Now the sessions this run never read are read at the next
session start, each for the shares held at its own open."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from test_corporate_actions_engine import Held
from test_failsafe_drills import DAY1, DAY2, MD, QTY, _open
from test_r17_stock_dividend_paid_later import BOUGHT, fill
from test_r18_real_corporate_actions import OTHER, Alpaca, said

from kaibot.engine.dividends import CA_PATH, ExDateDividends
from kaibot.engine.ledger import Ledger

DAY3, DAY4 = "2026-08-05", "2026-08-06"


class Record:
    """GET /v1/corporate-actions with these cash dividends of B: (ex-date, rate[, special]). `asked`: the ex-dates."""

    def __init__(self, *rows):
        self.rows, self.asked, self.down = list(rows), [], False

    def get(self, path, p):
        assert path == CA_PATH
        self.asked.append(p["start"])
        if self.down:
            raise OSError("no route to host")
        return {"corporate_actions": {"cash_dividends": [
            {"symbol": "B", "ex_date": r[0], "rate": r[1], "special": len(r) > 2, "id": str(i),
             "payable_date": "2026-08-20", "process_date": "2026-08-20"} for i, r in enumerate(self.rows)]},
            "next_page_token": None}


def account(tmp_path, monkeypatch, *rows, feed=None) -> Held:
    """B (40) held since before DAY1, and DAY1 run and closed: its ex-dates are read. DAY2 is the ex-date nobody saw."""
    a = Held(tmp_path, monkeypatch, feed)
    a.record = Record(*(rows or [(DAY2, 0.5)]))
    monkeypatch.setattr(a.broker, "_days", lambda: [DAY1, DAY2, DAY3, DAY4])
    a.broker.pays_dividends = False  # as Alpaca's paper account says of itself
    a.eng.ex_dividends = ExDateDividends(a.record)
    a.ticks(a.open1, 0, 30)
    fill(a, "buy", QTY, BOUGHT)
    a.ticks(a.open1, 30, 390)
    a.after_close(a.open1)
    return a


def back(a, day, k=3):
    """The engine starts again in the session of `day`."""
    a.clock.t = _open(day) + timedelta(seconds=5)
    a.restart_with_record()
    a.ticks(_open(day), 0, k)


@pytest.fixture(autouse=True)
def _record_survives(monkeypatch):
    def restart_with_record(self):
        self.eng.journal.close()
        self.eng = self.engine()
        self.quiet(self.eng)
        self.eng.ex_dividends = ExDateDividends(self.record)
        self.eng.startup()
    monkeypatch.setattr(Held, "restart_with_record", restart_with_record, raising=False)


def book(a):
    return a.eng.ledger.book(a.rid)


def accruals(a):
    return [(x["ex_date"], x["amount"], x["by"]) for *_, x in a.eng.journal.entries(kinds=("div_accrual",))]


def equity(a):
    return a.eng.equity_now()[0]


def test_the_dividend_is_booked_at_the_next_session_start_once(tmp_path, monkeypatch):
    a = account(tmp_path, monkeypatch)
    cash = book(a).cash
    back(a, DAY3)
    assert accruals(a) == [(DAY2, 0.5 * QTY, {MD: 1.0})] and book(a).cash == cash + 20
    (e,) = said(a, "dividend_booked")
    assert e["ex_date"] == DAY2 and "did not run on its ex-date" in e["note"]
    # nobody closed DAY2, so the start equity is DAY1's: it is before the price fell by the dividend, and today's
    # result has both
    assert a.eng.day.adjust == 20 and a.eng.day.start_equity == book(a).closes[-1].close_equity
    back(a, DAY3, 60)
    assert len(accruals(a)) == 1 and book(a).cash == cash + 20 and a.eng.day.adjust == 20
    assert a.eng.account_clean and a.eng.kill is None and a.eng.entry_block() is None
    assert a.record.asked.count(DAY2) == 1, "read once: a rate corrected later is not booked beside it"


def test_several_missed_sessions_are_each_read_for_their_own_day(tmp_path, monkeypatch):
    a = account(tmp_path, monkeypatch, (DAY2, 0.5), (DAY3, 0.25, "special"), (DAY3, 0.25), (DAY4, 0.1))
    back(a, DAY4)
    assert sorted(accruals(a)) == [(DAY2, 20.0, {MD: 1.0}), (DAY3, 10.0, {MD: 1.0}), (DAY3, 10.0, {MD: 1.0}),
                                   (DAY4, 4.0, {MD: 1.0})]
    assert ["two dividends of $0.25" in str(e["note"]) for e in said(a, "dividend_booked")].count(True) == 1
    assert a.record.asked == [DAY1, DAY2, DAY3, DAY4]


def test_only_sessions_since_the_first_one_read_and_no_holiday_are_asked_for(tmp_path, monkeypatch):
    a = account(tmp_path, monkeypatch)
    b, asked = book(a), []
    a.eng.ex_dividends = lambda day, syms: asked.append(str(day)) or []
    a.eng._missed_dividends(b, date.fromisoformat("2026-09-09"))  # over Labor Day, 7 September
    assert asked[:3] == [DAY2, DAY3, DAY4] and asked[-2:] == ["2026-09-04", "2026-09-08"] and len(asked) == 25
    a.eng._missed_dividends(b, date.fromisoformat("2026-09-09"))
    assert len(asked) == 25
    a.eng._missed_dividends(b, date.fromisoformat("2027-01-08"))  # never further back than MISSED_DAYS
    assert asked[25] == "2026-11-25" and "2026-11-26" not in asked
    a.eng.ex_dividends = lambda day, syms: pytest.fail(f"asked for {day}")
    a.eng._missed_dividends(Ledger.fold([("run", {"run_id": 99, "amount": 1.0})]).book(99), date(2026, 9, 9))


@pytest.mark.parametrize("day,want", [(DAY1, []), (DAY2, [(DAY2, 20.0, {MD: 1.0})])])
def test_a_fail_safes_sale_while_the_engine_was_off_goes_by_the_day_it_sold(tmp_path, monkeypatch, day, want):
    """Sold before the ex-date: no dividend. Sold on it: held over the close before, so entitled, though B is gone."""
    a = account(tmp_path, monkeypatch)
    a.broker.orders["w1"] = {"id": "w1", "client_order_id": "kbdm-intraday-B-20260804-x.g1", "symbol": "B",
                             "side": "sell", "qty": str(QTY), "filled_qty": str(QTY), "filled_avg_price": "101.0",
                             "status": "filled", "type": "market", "time_in_force": "day",
                             "created_at": f"{day}T19:55:00Z", "legs": []}
    a.broker.pos.pop("B")
    a.broker.fills.append({"id": f"{day}::w1", "activity_type": "FILL", "order_id": "w1", "symbol": "B", "side": "sell",
                           "qty": str(QTY), "price": "101.0", "transaction_time": f"{day}T19:55:00Z"})
    back(a, DAY3)
    assert "B" not in book(a).qty_by_symbol() and accruals(a) == want


def test_the_rules_are_paid_for_what_each_held_then(tmp_path, monkeypatch):
    a = account(tmp_path, monkeypatch)
    a.eng._book("position", {"run_id": a.rid, "strategy": OTHER, "symbol": "B", "qty": 10.0, "px": 100.0,
                             "session": DAY1})
    a.broker.pos["B"]["qty"] = QTY + 10
    back(a, DAY3)
    assert accruals(a) == [(DAY2, 25.0, {MD: 0.8, OTHER: 0.2})]
    assert book(a).dividends_by == {MD: 20.0, OTHER: 5.0}


# ------------------------------------------------ the day it belongs to, and the loss limits

def test_an_engine_started_in_the_evening_books_it_in_that_days_close(tmp_path, monkeypatch):
    a = account(tmp_path, monkeypatch)
    a.clock.t = _open(DAY2) + timedelta(hours=8)
    a.restart_with_record()
    a.eng.tick()
    c = book(a).closes[-1]
    assert (c.session, c.dividends) == (DAY2, 20.0) and len(accruals(a)) == 1
    (row,) = [r for r in a.store.tables["ledger_day"] if r["session"] == DAY2]
    assert row["dividends"] == 20.0 and row["close_equity"] == round(c.close_equity, 2)
    back(a, DAY3)
    assert len(accruals(a)) == 1 and a.eng.day.adjust == 0 and a.eng.day.start_equity == c.close_equity


def test_a_dividend_of_a_day_closed_without_it_is_no_gain_of_today(tmp_path, monkeypatch):
    """Alpaca's record unreadable for all of the ex-date, the engine running: DAY2 is closed after the price fell and
    without the dividend. Counted as today's result, it would let today lose that much more before the daily stop."""
    a = account(tmp_path, monkeypatch)
    a.record.down = True
    a.ticks(a.open2, 0, 390)
    a.after_close(a.open2)
    closed = book(a).closes[-1]
    assert closed.session == DAY2 and accruals(a) == []
    a.record.down = False
    for _ in range(2):  # and after a restart in the session
        back(a, DAY3)
        d = a.eng.day
        assert accruals(a) == [(DAY2, 20.0, {MD: 1.0})]
        assert d.adjust == 0 and d.start_equity == pytest.approx(closed.close_equity + 20)
        assert equity(a) == pytest.approx(book(a).equity({(MD, "B"): a.eng._md_live("B", 0.0, a.clock())[0]}))
        assert a.eng._book_pnl_at_start() == pytest.approx(
            20 + sum(p["qty"] * (p["mark"] - p["avg_cost"]) for p in closed.positions))
    cap = a.eng.daily_loss_cap()
    monkeypatch.setattr(a.eng, "flatten_all", lambda why: None)
    at = (closed.close_equity + 20) * (1 - cap / 100)
    a.eng._risk_halts(5, at + 0.01)
    assert not a.eng.day.halted
    a.eng._risk_halts(5, at)
    assert a.eng.day.halted
    a.ticks(_open(DAY3), 3, 390)
    a.after_close(_open(DAY3))
    b = book(a)
    assert b.closes[-1].session == DAY3 and b.closes[-1].dividends == 20 and b.late_dividends == 0
    assert a.eng.ledger.start_equity(a.rid) == b.closes[-1].close_equity == pytest.approx(b.equity({}))


# ------------------------------------------------ what is not known is not guessed

def test_a_failed_read_is_said_holds_nothing_and_is_tried_again(tmp_path, monkeypatch):
    a = account(tmp_path, monkeypatch, (DAY2, 0.5), (DAY4, 0.1))
    get = a.record.get
    monkeypatch.setattr(a.record, "get", lambda path, p: get(path, p) if p["start"] != DAY2 else 1 / 0)
    back(a, DAY3)
    assert accruals(a) == [] and a.eng.ca_buy_block("B") is None and a.eng.entry_block() is None
    (e,) = said(a, "corporate_actions_error")
    assert f"the missed sessions {DAY2} to {DAY2} are read again at the next session start" in e["action"]
    monkeypatch.setattr(a.record, "get", get)
    back(a, DAY4)
    assert sorted(accruals(a)) == [(DAY2, 20.0, {MD: 1.0}), (DAY4, 4.0, {MD: 1.0})]


def test_while_the_brokers_count_is_another_it_waits(tmp_path, monkeypatch):
    """B gone from the broker and no sale listed yet: what was held on the ex-date is not known."""
    a = account(tmp_path, monkeypatch)
    pos = a.broker.pos.pop("B")
    back(a, DAY3)
    assert accruals(a) == []
    a.broker.pos["B"] = pos
    back(a, DAY4)
    assert accruals(a) == [(DAY2, 20.0, {MD: 1.0})]


def test_a_dividend_already_booked_at_its_payment_is_not_booked_again(tmp_path, monkeypatch):
    a = account(tmp_path, monkeypatch)
    a.eng._book("dividend", {"run_id": a.rid, "symbol": "B", "ex_date": DAY2, "amount": 20.0, "ref": "alpaca:d1"})
    a.broker.pays_dividends = True
    back(a, DAY3)
    assert accruals(a) == [] and book(a).dividends_total == 20


# ------------------------------------------------ splits between the ex-date and today

def split(on):
    return {"forward_splits": [{"symbol": "B", "new_rate": 2, "old_rate": 1, "ex_date": on, "id": "f",
                                "process_date": on, "payable_date": on, "record_date": on}]}


def applied(a, on):
    a.broker.pos["B"]["qty"] = QTY * 2
    a.broker.non_trade.append({"activity_type": "SPLIT", "id": "row1", "date": on, "symbol": "B", "qty": str(QTY)})


SPLITS = [(DAY3, DAY2, 0.5 * QTY),      # the split after the ex-date: the shares and the rate of the ex-date
          (DAY2, DAY3, 0.5 * QTY * 2)]  # before it, and missed too: the rate is for the new shares


@pytest.mark.parametrize("on,ex,amount", SPLITS)
def test_a_split_the_broker_did_not_apply_counts_by_its_date_too(tmp_path, monkeypatch, on, ex, amount):
    """Alpaca's paper account leaves the count as it was (#1179): the split is on its record only."""
    a = account(tmp_path, monkeypatch, (ex, 0.5), feed=Alpaca(**split(on)))
    back(a, DAY4)
    assert book(a).qty_by_symbol()["B"] == QTY and accruals(a) == [(ex, amount, {MD: 1.0})]


@pytest.mark.parametrize("on,ex,amount", SPLITS)
def test_a_split_missed_as_well_counts_by_its_date(tmp_path, monkeypatch, on, ex, amount):
    a = account(tmp_path, monkeypatch, (ex, 0.5), feed=Alpaca(**split(on)))
    applied(a, on)
    back(a, DAY4)
    assert book(a).qty_by_symbol()["B"] == QTY * 2
    assert accruals(a) == [], "the broker's count had the split and the books had not: not known yet"
    for _ in range(2):  # read again once it is booked
        a.eng._missed_dividends(book(a), date.fromisoformat(DAY4))
    assert accruals(a) == [(ex, amount, {MD: 1.0})]
