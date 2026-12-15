"""#1307: a dividend paid at a different net amount than accrued (a withholding, a correction) left the ledger's cash
at the accrued amount for good: `div_paid` and a `dividend_difference` event, nothing booked. Now the difference
(`net - accrued`) is booked once when the payment is matched, under the payment's own ref, to the strategies the
accrual went to (in the accrual's split), also when the book no longer holds the stock. Written before the fix."""

from __future__ import annotations

import pytest
from test_ledger_engine import D2, carried, offer, rows, session

from kaibot.engine.dividends import ExDividend


def _accrue(tmp_path, per_share=0.5):
    eng, broker, clock, store = carried(tmp_path)
    qty = float(rows(store, "trade")[0]["qty"])
    eng.ex_dividends = lambda day, syms: [ExDividend("A", str(day), per_share, "2026-08-20")] if "A" in syms else []
    offer(eng, D2, at=())
    session(eng, broker, clock, D2)
    (acc,) = [b for _, _, k, b in eng.journal.entries(kinds=("div_accrual",))]
    return eng, broker, clock, store, qty, acc


def _pay(eng, broker, clock, net, n=2):
    broker.non_trade.append({"activity_type": "DIV", "id": "20260820::1", "date": "2026-08-20",
                             "net_amount": str(net), "symbol": "A", "qty": "1"})
    for _ in range(n):
        eng._corporate_actions(clock().date())


def test_a_payment_below_the_accrual_trues_the_cash_up_once(tmp_path):
    eng, broker, clock, store, qty, acc = _accrue(tmp_path)
    b = eng.ledger.book(eng._rid())
    cash0, div0, by0 = b.cash, b.dividends_total, dict(b.dividends_by)
    assert not b.holders("A")  # the book is flat at the pay date
    net = round(acc["amount"] * 0.9, 2)
    _pay(eng, broker, clock, net)
    diff = net - acc["amount"]
    assert b.cash == pytest.approx(cash0 + diff)
    assert b.dividends_total == pytest.approx(div0 + diff)
    (strat,) = acc["by"]
    assert b.dividends_by[strat] == pytest.approx(by0[strat] + diff)
    fixes = [x for _, _, k, x in eng.journal.entries(kinds=("dividend",)) if x.get("ref", "").startswith("divpaid:")]
    assert len(fixes) == 1 and fixes[0]["amount"] == pytest.approx(diff) and fixes[0]["by"] == {strat: 1.0}
    (ev,) = [e["payload"] for e in rows(store, "event") if e["type"] == "dividend_difference"]
    assert ev["booked"] == pytest.approx(round(diff, 2))
    assert len([x for *_, x in eng.journal.entries(kinds=("div_paid",))]) == 1


def test_an_equal_payment_books_nothing(tmp_path):
    eng, broker, clock, store, qty, acc = _accrue(tmp_path)
    b = eng.ledger.book(eng._rid())
    cash0 = b.cash
    _pay(eng, broker, clock, acc["amount"])
    assert b.cash == pytest.approx(cash0)
    assert not [x for *_, x in eng.journal.entries(kinds=("dividend",)) if str(x.get("ref")).startswith("divpaid:")]


def test_an_accrual_journalled_before_the_fix_is_trued_up_to_the_run(tmp_path):
    """An accrual without its split (`by`), the book flat: the difference still reaches the cash."""
    eng, broker, clock, store, qty, acc = _accrue(tmp_path)
    j = eng.journal
    old = [(s, k, x) for s, _, k, x in j.entries(kinds=("div_accrual",))]
    assert old
    # an accrual as journalled before #1307: no `by`
    acc2 = {k: v for k, v in acc.items() if k != "by"}
    acc2["ref"], acc2["ex_date"], acc2["pay_date"] = "exdiv:A:2026-08-05:0.5:0", "2026-08-05", "2026-08-21"
    j.append("div_accrual", acc2)
    b = eng.ledger.book(eng._rid())
    cash0 = b.cash
    broker.non_trade.append({"activity_type": "DIV", "id": "20260821::1", "date": "2026-08-21",
                             "net_amount": str(acc2["amount"] + 1.0), "symbol": "A", "qty": "1"})
    eng._corporate_actions(clock().date())
    assert b.cash == pytest.approx(cash0 + 1.0)


def test_the_ledger_books_a_split_dividend_without_holders():
    from kaibot.engine.ledger import Ledger

    led = Ledger()
    led.apply("run", {"run_id": 1, "amount": 1000.0})
    led.apply("dividend", {"run_id": 1, "symbol": "A", "ex_date": "2026-08-05", "amount": -0.85,
                           "ref": "divpaid:x", "by": {"m": 0.75, "n": 0.25}})
    led.apply("dividend", {"run_id": 1, "symbol": "A", "ex_date": "2026-08-05", "amount": -0.85,
                           "ref": "divpaid:x", "by": {"m": 0.75, "n": 0.25}})  # once per ref
    b = led.book(1)
    assert b.cash == pytest.approx(1000.0 - 0.85)
    assert b.dividends_by == pytest.approx({"m": -0.6375, "n": -0.2125})
    assert b.dividends_total == pytest.approx(-0.85)
