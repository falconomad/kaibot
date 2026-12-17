"""Audit 6, dividends on the live path. Written before the fixes.

E36-1 (#1538): `ExDateDividends` asked Alpaca's corporate actions for `start = end = the ex-date`, but Alpaca filters
that interval on `process_date` (a cash dividend's pay date, weeks later): no row came back and nothing was accrued.

E46-3 (#1547): a payment with no accrual was booked only while a sleeve still held the stock, and the activities were
not read at all while the book was flat: a dividend paid after the sale was dropped, a permanent cash difference.

E46-7 (#1593): an accrual never paid stayed a receivable for ever, hiding the difference from the reconciliation.

D6-7 (#1528): stock dividends were missing from the buy guard and from the record a SPLIT row is booked by.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import pytest
from test_ledger_engine import D1, carried, rows

from kaibot.engine import corp_guard
from kaibot.engine.dividends import ExDateDividends, ExDividend, overdue_accruals, receivable

FIXTURE = Path(__file__).parent / "fixtures" / "alpaca_corporate_actions.json"


class ProcessDateFeed:
    """Alpaca's GET /v1/corporate-actions as documented: `start` / `end` filter on `process_date`, with pages."""

    def __init__(self, payload: dict, page: int = 1000) -> None:
        self.payload, self.page, self.asked = payload, page, []

    def get(self, path, params):
        self.asked.append(dict(params))
        hits = []
        for k, v in self.payload["corporate_actions"].items():
            if k.removesuffix("s") not in params["types"].split(","):
                continue
            hits += [(k, r) for r in v if params["start"] <= str(r.get("process_date") or "")[:10] <= params["end"]]
        start = int(params.get("page_token") or 0)
        part = hits[start:start + self.page]
        out: dict = {}
        for k, r in part:
            out.setdefault(k, []).append(r)
        nxt = start + self.page
        return {"corporate_actions": out, "next_page_token": str(nxt) if nxt < len(hits) else None}


# ---------------------------------------------------------------- E36-1
def test_E36_1_the_ex_date_read_finds_a_dividend_processed_on_its_pay_date():
    feed = ProcessDateFeed(json.loads(FIXTURE.read_text()))
    got = ExDateDividends(feed)(date(2026, 10, 22), ["ZZZ"])  # ex 2026-10-22, processed (paid) 2026-11-05
    assert got and {d.symbol for d in got} == {"ZZZ"} and all(d.ex_date == "2026-10-22" for d in got)
    p = feed.asked[0]
    assert p["start"] == "2026-10-22" and p["end"] >= "2026-11-05" and p["types"] == "cash_dividend"


def test_E36_1_other_ex_dates_in_the_window_are_not_returned_and_pages_are_followed():
    pay = "2026-11-20"
    rows_ = [{"symbol": "ZZZ", "rate": 0.1 * (i + 1), "ex_date": f"2026-10-{22 + (i % 3):02d}",
              "process_date": pay, "payable_date": pay, "id": f"d{i}"} for i in range(9)]
    feed = ProcessDateFeed({"corporate_actions": {"cash_dividends": rows_}}, page=2)
    got = ExDateDividends(feed)(date(2026, 10, 22), ["ZZZ"])
    assert len(feed.asked) == 5 and feed.asked[1]["page_token"] == "2"
    assert sorted(round(d.per_share, 2) for d in got) == [0.1, 0.4, 0.7]


# ---------------------------------------------------------------- E46-3
def _sold(tmp_path):
    """A held over D1's close, then sold (the ledger's fill), so the book is flat; no ex-date accrual."""
    eng, broker, clock, store = carried(tmp_path)
    eng.ex_dividends = lambda day, syms: []
    b = eng.ledger.book(eng._rid())
    (s,) = b.holders("A")
    eng._book("fill", {"run_id": b.run_id, "strategy": s.strategy, "symbol": "A", "side": "sell", "qty": s.qty,
                       "px": 10.0, "fees": 0.0, "coid": "sold-a", "ts": "2026-08-04T14:00:00+00:00",
                       "session": "2026-08-04"})
    assert not b.sleeves
    return eng, broker, clock, store, b, s.strategy


def test_E46_3_a_payment_after_the_sale_with_no_accrual_is_booked_while_the_book_is_flat(tmp_path):
    eng, broker, clock, store, b, strategy = _sold(tmp_path)
    cash0, div0 = b.cash, b.dividends_total
    now = clock()
    broker.non_trade.append({"activity_type": "DIV", "id": "pay::A1", "date": str(now.date()),
                             "created_at": now.isoformat(), "net_amount": "12.40", "symbol": "A", "qty": "10"})
    eng._corporate_actions(now.date())
    eng._corporate_actions(now.date())  # read again: booked once
    assert b.cash - cash0 == pytest.approx(12.40)
    assert b.dividends_total - div0 == pytest.approx(12.40)
    assert b.dividends_by.get(strategy) == pytest.approx(12.40)
    assert any(e["type"] == "dividend_booked" for e in rows(store, "event"))
    from kaibot.engine.ledger import Ledger

    led = Ledger()
    for _, _, kind, body in eng.journal.entries():
        led.apply(kind, body)
    assert led.book(eng._rid()).cash == pytest.approx(b.cash)


def test_E46_3_a_withholding_row_of_a_stock_no_longer_held_is_booked_too(tmp_path):
    eng, broker, clock, store, b, _ = _sold(tmp_path)
    cash0 = b.cash
    now = clock()
    broker.non_trade.append({"activity_type": "DIVNRA", "id": "nra::A1", "date": str(now.date()),
                             "created_at": now.isoformat(), "net_amount": "-1.86", "symbol": "A", "qty": "10"})
    eng._corporate_actions(now.date())
    assert b.cash - cash0 == pytest.approx(-1.86)


def test_E46_3_a_payment_posted_before_the_run_began_is_not_booked_for_a_stock_not_held(tmp_path):
    eng, broker, clock, store, b, _ = _sold(tmp_path)
    cash0 = b.cash
    before = eng._run_started() - timedelta(days=1)
    broker.non_trade.append({"activity_type": "DIV", "id": "pay::old", "date": str(before.date()),
                             "created_at": before.isoformat(), "net_amount": "30", "symbol": "Q", "qty": "10"})
    eng._corporate_actions(clock().date())
    assert b.cash == pytest.approx(cash0)


# ---------------------------------------------------------------- E46-7
def _acc(ref="r1", ex="2026-08-04", pay="2026-08-20", amount=5.0):
    return ("div_accrual", {"ref": ref, "symbol": "A", "ex_date": ex, "pay_date": pay, "amount": amount, "run_id": 1})


def test_E46_7_an_accrual_long_past_its_pay_date_is_overdue_and_leaves_the_receivable():
    entries = [_acc(), _acc("r2", pay=None, amount=2.0)]
    assert receivable(entries) == pytest.approx(7.0)  # no date given: as before
    assert receivable(entries, as_of=date(2026, 8, 25)) == pytest.approx(7.0)  # within the grace
    late = date(2026, 9, 1)
    assert [x["ref"] for x in overdue_accruals(entries, late)] == ["r1"]
    assert receivable(entries, as_of=late) == pytest.approx(2.0)
    later = date(2026, 9, 30)  # 45 days past the ex-date: the one without a pay date too
    assert {x["ref"] for x in overdue_accruals(entries, later)} == {"r1", "r2"}
    assert receivable(entries, as_of=later) == 0.0
    assert receivable([*entries, ("div_paid", {"ref": "r1"})], as_of=late) == pytest.approx(2.0)


def test_E46_7_the_engine_says_once_that_an_accrual_was_never_paid(tmp_path):
    eng, broker, clock, store = carried(tmp_path)
    b = eng.ledger.book(eng._rid())
    eng.ex_dividends = lambda day, syms: [ExDividend("A", str(day), 0.5, str(day + timedelta(days=2)))] \
        if "A" in syms else []
    d2 = date.fromisoformat(D1) + timedelta(days=1)
    eng._accrue_dividends(b, d2)
    (acc,) = [x for *_, x in eng.journal.entries(kinds=("div_accrual",))]
    eng.ex_dividends = lambda day, syms: []
    late = d2 + timedelta(days=30)
    eng._say_overdue_dividends(late)
    eng._say_overdue_dividends(late + timedelta(days=1))
    ev = [e for e in rows(store, "event") if e["type"] == "dividend_difference"]
    assert len(ev) == 1 and ev[0]["payload"]["ref"] == acc["ref"] and ev[0]["payload"]["paid"] == 0.0
    assert receivable(eng.journal.entries(kinds=("div_accrual", "div_paid")), as_of=late) == 0.0


# ---------------------------------------------------------------- D6-7
def test_D6_7_a_stock_dividend_is_guarded_and_is_on_the_record_a_split_row_is_booked_by():
    payload = json.loads(FIXTURE.read_text())
    assert "stock_dividend" in corp_guard.TYPES
    got = corp_guard.parse({"corporate_actions": {"stock_dividends": payload["corporate_actions"]["stock_dividends"]}})
    assert [(a.symbol, a.action, a.on) for a in got] == [("SDIV", "stock dividend", "2026-10-21")]
    assert "stock_dividend" in corp_guard.RecentActions.TYPES.split(",")
    links = corp_guard.parse_links({"corporate_actions": {"stock_dividends":
                                                          payload["corporate_actions"]["stock_dividends"]}})
    assert [(x.kind, x.symbol, x.on) for x in links] == [("split", "SDIV", "2026-10-21")]
    assert links[0].ratio == pytest.approx(1.05)
