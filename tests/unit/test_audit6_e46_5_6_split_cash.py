"""#1593 E46-5 and E46-6 (audit 6). E46-6 written before its fix.

E46-5: the cash paid for a split's fraction reached `realized_venue` but not the day's result, so `close_equity`
fell by the fraction's value while the venue's did not. #1696 (E46-1) takes the day's result from the ledger for
the multi-day rules a `mark` names (`md`): the auditor's example (scratch_E4/t3.py) now agrees.

E46-6: on the paper venue, which keeps the pre-split share count (#1179), `_whole_split` still booked cash in lieu
of the fraction at a guessed price (the venue's `current_price`): cash the paper account never received, a cash
difference above tolerance and every buy blocked. While the venue's count is the old one, the split is booked with
the fraction kept (no cash); the fraction is not sold either (the venue's count is whole), and the share check shows
the split the venue has not applied."""

from __future__ import annotations

import pytest
from test_split_fraction_and_key import A, Eng, book_with, fold, one_sleeve

from kaibot.engine.ledger import Ledger


def test_e46_5_split_cash_in_lieu_reaches_the_reported_equity():
    lg = Ledger()
    lg.apply("run", {"run_id": 1, "amount": 10000.0})
    lg.apply("fill", {"run_id": 1, "strategy": "tm", "symbol": "X", "side": "buy", "qty": 105, "px": 2.0, "fees": 0,
                      "session": "2026-12-01"})
    lg.apply("mark", {"run_id": 1, "session": "2026-12-01", "prices": {"tm|X": 5.0}, "pnl_venue": 0,
                      "pnl_shadow": 0, "md": ["tm"]})
    lg.apply("split", {"run_id": 1, "symbol": "X", "ex_date": "2026-12-02", "ratio": 0.1, "price": 50.0,
                       "whole": True, "kept": False, "ref": "split:X:2026-12-02:0.1"})
    lg.apply("mark", {"run_id": 1, "session": "2026-12-02", "prices": {"tm|X": 50.0}, "pnl_venue": 0,
                      "pnl_shadow": 0, "md": ["tm"]})
    c = lg.book(1).closes[-1]
    assert c.close_equity == pytest.approx(c.close_equity_venue) == pytest.approx(10315.0)


def test_e46_6_the_venue_still_at_the_old_count_books_no_cash_in_lieu():
    got = Eng()._whole_split(one_sleeve(), A, {"B": {"qty": "15", "current_price": "21"}}, [])
    assert got.whole and got.kept, got


def test_e46_6_the_fraction_is_then_kept_in_the_ledger_with_no_cash():
    b = one_sleeve()
    got = Eng()._whole_split(b, A, {"B": {"qty": "15", "current_price": "21"}}, [])
    led, b2 = fold([*book_with(("s", "B", 15, 30.0)), got.entry(1)])
    assert b2.sleeves[("s", "B")].qty == pytest.approx(22.5)
    assert b2.cash == pytest.approx(1000 - 450)


def test_e46_6_the_venue_at_the_new_count_still_books_cash_in_lieu():
    got = Eng()._whole_split(one_sleeve(), A, {"B": {"qty": "22", "current_price": "21"}}, [])
    assert got.whole and not got.kept and got.price == 21.0
