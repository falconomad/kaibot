"""Triage 4 (10,000-seed run 49313952007, seed 2797266896): a cash merger is priced per share the venue removed.

A buy filled in two executions (9 + 8); the second's activity came late. Alpaca's cash merger removed 17 shares
(an MA row with quantity -17) and paid 17 x 119.87 = 2037.79 (an MA row with quantity 0). The engine booked the
merger on the ledger's 9 at 2037.79 / 9, and again on the late 8 at 2037.79 / 8: the merger's cash twice (the
ledger's cash 2037.79 above the venue's). The price is Alpaca's cash over the shares its removal row names, so
each part books its own share of the cash."""

from __future__ import annotations

from datetime import UTC, date, datetime
from types import SimpleNamespace

import pytest

from kaibot.engine.corporate import CorporateActions
from kaibot.engine.ledger import Ledger

RUN = 3
PX = 119.87
ROWS = [{"activity_type": "MA", "id": "2026-11-27::ma1", "symbol": "B", "qty": "-17", "net_amount": "0"},
        {"activity_type": "MA", "id": "2026-11-27::ma2", "symbol": "B", "qty": "0", "net_amount": str(17 * PX)}]


class _Broker:
    def __init__(self, rows):
        self.rows = rows

    def activities(self, after, types=None):
        return list(self.rows)


class _Store:
    def event(self, *a, **k):
        pass


class _Eng(CorporateActions):
    def __init__(self, ledger, rows):
        self.ledger, self.broker, self.store, self.daily, self.booked = ledger, _Broker(rows), _Store(), None, []

    def now(self):
        return datetime(2026, 11, 27, 14, 31, tzinfo=UTC)

    def _rid(self):
        return RUN

    def _book(self, kind, body):
        self.booked.append(body)
        self.ledger.apply(kind, body)


def _ledger(qty):
    lg = Ledger()
    lg.apply("run", {"run_id": RUN, "amount": 10_000.0})
    lg.apply("fill", {"run_id": RUN, "strategy": "trend", "symbol": "B", "side": "buy", "qty": qty, "px": 99.9,
                      "fees": 0.0, "ts": "2026-11-25T20:50:00Z", "session": "2026-11-25"})
    return lg


X = SimpleNamespace(kind="cash_merger", symbol="B", ratio=PX, on="2026-11-27", ref="cash_merger:B:2026-11-27")


def test_seed_2797266896_the_part_the_ledger_holds_is_priced_per_share_the_venue_removed():
    lg = _ledger(9.0)
    e = _Eng(lg, ROWS)
    e._book_cash_merger(lg.book(RUN), X, date(2026, 11, 27))
    assert e.booked[0]["px"] == pytest.approx(PX)
    assert e.booked[0]["qty"] == pytest.approx(9.0)


def test_seed_2797266896_the_late_part_books_only_its_own_cash():
    lg = _ledger(9.0)
    e = _Eng(lg, ROWS)
    e._book_cash_merger(lg.book(RUN), X, date(2026, 11, 27))
    lg.apply("fill", {"run_id": RUN, "strategy": "trend", "symbol": "B", "side": "buy", "qty": 8.0, "px": 99.9,
                      "fees": 0.0, "ts": "2026-11-25T20:51:00Z", "session": "2026-11-25"})
    e._book_cash_merger(lg.book(RUN), X, date(2026, 11, 27))
    b = lg.book(RUN)
    assert b.cash == pytest.approx(10_000.0 - 17 * 99.9 + 17 * PX)  # the venue's cash, paid once
    assert not b.holders("B")


def test_without_a_removal_row_the_cash_is_spread_over_the_ledgers_shares_as_before():
    lg = _ledger(9.0)
    e = _Eng(lg, [ROWS[1]])
    e._book_cash_merger(lg.book(RUN), X, date(2026, 11, 27))
    assert e.booked[0]["px"] == pytest.approx(17 * PX / 9)
