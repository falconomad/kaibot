"""Triage 4 (10,000-seed run 49313952007 on main dd0a2d88), #1446.

1. A split applies only to the shares held over its ex-date. A split the ledger books late, after a sale or a
   buy that traded on or after the ex-date (venue terms, already post-split), splits the shares held over the
   ex-date and leaves those trades as they were (seed 2797261547; #1446's 2797242397: (38 - 19) x 0.5 = 9.5 vs
   the venue's 0).
2. A whole split booked while the venue no longer holds the stock, with no cash in lieu from Alpaca, keeps the
   account's fraction in the ledger: the venue's flat count says nothing about the fraction, and the fail-safe's
   sale of the venue's 34.5 is then booked against 34.5, not refused against 34 (seed 2797267813).
"""

from __future__ import annotations

import pytest

from kaibot.engine.corporate import CorporateActions
from kaibot.engine.ledger import Action, Ledger

RUN = 7
D1, EX = "2026-03-09", "2026-03-10"
TS_D1 = "2026-03-09T19:50:00Z"  # 15:50 New York, before the ex-date
TS_EX = "2026-03-10T19:59:00Z"  # 15:59 New York on the ex-date (the watchdog's close)


def run(amount=50_000.0):
    return ("run", {"run_id": RUN, "amount": amount})


def fill(side, qty, px, ts=TS_D1, sym="B", strategy="trend", **kw):
    return ("fill", {"run_id": RUN, "strategy": strategy, "symbol": sym, "side": side, "qty": qty, "px": px,
                     "fees": 0.0, "ts": ts, "session": ts[:10], **kw})


def split(ratio, on=EX, sym="B", **kw):
    return ("split", {"run_id": RUN, "symbol": sym, "ex_date": on, "ratio": ratio,
                      "ref": f"split:{sym}:{on}:{ratio:g}", **kw})


def book(*entries):
    return Ledger.fold([run(), *entries]).book(RUN)


# ---------------------------------------------------------------- 1. held over the ex-date
def test_seed_2797261547_a_late_reverse_split_after_the_watchdogs_post_ex_sale_leaves_the_book_flat():
    """Buy 22 (pre-split) booked late, the watchdog's sale of the venue's 11 (post-split), then the 1-for-2 split:
    22 x 0.5 - 11 = 0, as at the venue; no cash in lieu of a fraction that never existed."""
    b = book(fill("buy", 22, 103.19), fill("sell", 11, 207.79, ts=TS_EX), split(0.5, whole=True, price=207.79))
    assert b.qty_by_symbol().get("B", 0.0) == pytest.approx(0.0)
    assert ("trend", "B") not in b.sleeves
    assert b.cash == pytest.approx(50_000.0 - 22 * 103.19 + 11 * 207.79)
    assert b.realized_venue == pytest.approx(11 * 207.79 - 22 * 103.19)  # the whole cost realised, none left open


def test_issue_1446_the_plain_split_is_booked_on_the_shares_held_over_the_ex_date():
    b = book(fill("buy", 38, 50.0), fill("sell", 19, 100.0, ts=TS_EX), split(0.5))
    assert b.qty_by_symbol().get("B", 0.0) == pytest.approx(0.0)


def test_a_post_ex_buy_folded_before_the_split_is_not_split_again():
    """Held 10 over a 3-for-2 ex-date (-> 15), bought 4 more on the ex-date at the venue: 19, not 21."""
    b = book(fill("buy", 10, 30.0), fill("buy", 4, 20.0, ts=TS_EX), split(1.5))
    assert b.qty_by_symbol()["B"] == pytest.approx(19.0)


def test_a_partial_post_ex_sale_splits_only_what_was_held_over():
    b = book(fill("buy", 20, 30.0), fill("sell", 10, 20.0, ts=TS_EX), split(1.5))
    assert b.qty_by_symbol()["B"] == pytest.approx(20.0)  # 20 x 1.5 - 10


def test_without_post_ex_trades_the_split_is_as_before():
    b = book(fill("buy", 20, 30.0), split(1.5))
    assert b.qty_by_symbol()["B"] == pytest.approx(30.0)
    b = book(fill("buy", 20, 30.0), split(1.5), fill("sell", 10, 20.0, ts=TS_EX))
    assert b.qty_by_symbol()["B"] == pytest.approx(20.0)


def test_a_sleeve_closed_and_bought_again_after_the_ex_date_counts_only_its_new_shares():
    """Held 10 over a 1-for-2 ex-date (-> 5 at the venue), sold 5 after it, bought 6 more: 6."""
    b = book(fill("buy", 10, 30.0), fill("sell", 5, 60.0, ts=TS_EX), fill("buy", 6, 60.0, ts=TS_EX), split(0.5))
    assert b.qty_by_symbol()["B"] == pytest.approx(6.0)


# ---------------------------------------------------------------- 2. the venue flat at the booking
class _Store:
    def event(self, *a, **k):
        pass


class _Eng(CorporateActions):
    def __init__(self):
        self.store = _Store()

    def _rid(self):
        return RUN

    def _md_price(self, symbol):
        return 66.7


A = Action("B", "2026-12-31", "split", ratio=1.5, ref="split:B:2026-12-31:1.5", row_ref="alpaca:r1")


def _held(q=23.0):
    return book(("fill", {"run_id": RUN, "strategy": "trend", "symbol": "B", "side": "buy", "qty": q, "px": 100.0,
                          "fees": 0.0, "ts": "2026-12-30T20:50:00Z", "session": "2026-12-30"}))


def test_seed_2797267813_a_flat_venue_without_cash_in_lieu_keeps_the_fraction():
    got = _Eng()._whole_split(_held(), A, {}, [])
    assert got.whole and got.kept


def test_a_flat_venue_with_alpacas_cash_in_lieu_still_sells_the_fraction_for_cash():
    got = _Eng()._whole_split(_held(), A, {}, [{"activity_type": "SPLIT", "symbol": "B", "net_amount": "33.35"}])
    assert got.whole and not got.kept and got.price == pytest.approx(66.7)


def test_seed_2797267813_the_fail_safe_sale_of_the_venues_34_5_then_books_flat():
    b = Ledger.fold([run(), ("fill", {"run_id": RUN, "strategy": "trend", "symbol": "B", "side": "buy", "qty": 23.0,
                                      "px": 100.11, "fees": 0.0, "ts": "2026-12-30T20:50:00Z",
                                      "session": "2026-12-30"}),
                     _Eng()._whole_split(_held(), A, {}, []).entry(RUN)]).book(RUN)
    assert b.qty_by_symbol()["B"] == pytest.approx(34.5)
