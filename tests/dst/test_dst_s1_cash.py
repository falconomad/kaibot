"""Audit 4, S-1 (P1): an up-day with a full buy list must not spend more than the pot.

The big book at the aggressive level (the rule's exposure cap 100%, so the run's $50,000 binds) on its opening
decision day, with every name the rule buys 4.7% above its sizing close from the open on (SPY rose 4.7% on
23 Nov 2026). The venue's cash book holds $100,000 (as the paper account lends): it would refuse nothing. Before the
pre-send gate's cash budget (engine/execution.CashBudget) the send spent the sizing plan in full at the higher prices
and the run's cash went to -$349 ("the ledger's cash is negative", checked after every pass). Now the first buy
that does not fit is cut to what does, the buys after it wait (`md_withheld`), and the cash stays at or above zero.
A planted bug (the budget lets every buy through) breaks the invariant again."""

from __future__ import annotations

from dataclasses import replace

from test_dst_big_book import D1, TOP, real_book
from world import SUMMER, World

from kaibot.engine import execution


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
    monkeypatch.setattr(execution.CashBudget, "check", lambda self, *a, **k: None)
    res = World(up_day()).run()
    assert any("the ledger's cash is negative" in v for v in res.violations), res.report()
