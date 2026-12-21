"""Audit 4, S-1 (P1): an up-day with a full buy list must not spend more than the pot.

The big book at the aggressive level (the rule's exposure cap 100%, so the run's $50,000 binds) on its opening
decision day, with every name the rule buys 4.7% above its sizing close from the open on (SPY rose 4.7% on
23 Nov 2026). The venue's cash book holds $100,000 (as the paper account lends): it would refuse nothing. Before the
pre-send gate's cash budget (engine/execution.CashBudget) the send spent the sizing plan in full at the higher prices
and the run's cash went to -$349 ("the ledger's cash is negative", checked after every pass). Now each buy that
does not fit is cut to what does or withheld (`md_withheld`), and the cash stays at or above zero.
A planted bug (the budget lets every buy through) breaks the invariant again."""

from __future__ import annotations

from dataclasses import replace

from test_dst_big_book import D1, TOP, real_book
from world import SUMMER, World

from kaibot.engine import execution
from kaibot.engine import live_daily as ld


def up_day(level: str = "aggressive"):
    return replace(real_book(SUMMER, moves=tuple((s, D1, 1.047) for s in TOP)), level=level)


def test_an_up_day_send_keeps_the_cash_at_or_above_zero():
    w = World(up_day())
    res = w.run()
    assert res.ok, res.report()
    book = w.eng.ledger.book(w.check.rid)
    assert book.cash >= 0, book.cash
    assert any(s == D1 for s, _ in w.check.withheld), "the budget cut or withheld no buy: the case did not bind"


def test_a_planted_budget_bug_breaks_the_cash_invariant(monkeypatch):
    """Both send-time money checks planted away (the cash budget lets every buy through, and so does the book's gross
    ceiling at send, #1559): the invariant sees the overspend."""
    monkeypatch.setattr(execution.CashBudget, "check", lambda self, *a, **k: None)
    monkeypatch.setattr(ld.LiveDaily, "_book_room", lambda self, *a, **k: (None, "name"))
    res = World(up_day()).run()
    assert any("the ledger's cash is negative" in v for v in res.violations), res.report()


def test_with_the_budget_planted_away_the_books_gross_ceiling_at_send_still_keeps_the_cash(monkeypatch):
    """#1559 (R6-1): the send-time book check (gate.book_room: gross with the cash floor, at send-time prices) is a
    second, independent stop: with the cash budget broken the up-day send still does not spend more than the pot."""
    monkeypatch.setattr(execution.CashBudget, "check", lambda self, *a, **k: None)
    w = World(up_day())
    res = w.run()
    assert not any("the ledger's cash is negative" in v for v in res.violations), res.report()
    assert w.eng.ledger.book(w.check.rid).cash >= 0
