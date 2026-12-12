"""Audit v1 (12 Dec 2026), findings 1 and 2.

1. A live split that leaves a fraction of a share is booked whole (`Ledger._split_whole`, chosen by
   `CorporateActions._whole_split`): every sleeve ends in whole shares that add up to the venue's; the account's
   fraction is sold at Alpaca's cash in lieu (else the first price after the split), or, when the venue kept it,
   stays in one sleeve and is sold at the venue as a fractional order (`_sell_split_fractions`).
2. A split is keyed by the split (`split:<symbol>:<announced ex date>:<ratio>`), not by the SPLIT row: two rows of
   one split book it once; a split booked under its row's id before this change is not booked again.
"""

from __future__ import annotations

import pytest

from kaibot.engine.corporate import CorporateActions
from kaibot.engine.ledger import Action, Ledger, actions_from_activities, split_key

ANNOUNCED = {"B": [("2026-12-14", 1.5)]}


def book_with(*sleeves, cash=1000.0):
    """A run with sleeves (strategy, symbol, qty, px), marked at px."""
    entries = [("run", {"run_id": 1, "amount": cash})]
    for strategy, sym, q, px in sleeves:
        entries.append(("fill", {"run_id": 1, "strategy": strategy, "symbol": sym, "side": "buy", "qty": q,
                                 "px": px, "fees": 0.0}))
    return entries


def fold(entries):
    led = Ledger()
    for kind, body in entries:
        led.apply(kind, body)
    return led, led.book(1)


def split(ratio=1.5, price=None, whole=False, kept=False, ref="split:B:2026-12-14:1.5", row_ref=""):
    return Action("B", "2026-12-14", "split", ratio=ratio, price=price, ref=ref, row_ref=row_ref, whole=whole,
                  kept=kept).entry(1)


# ---------------------------------------------------------------- 1. the ledger
def test_one_sleeve_cash_in_lieu_floors_and_sells_the_fraction_at_the_price():
    led, b = fold([*book_with(("s", "B", 15, 30.0)), split(price=20.0, whole=True)])
    s = b.sleeves[("s", "B")]
    assert s.qty == 22.0
    assert b.cash == pytest.approx(1000 - 450 + 0.5 * 20.0)
    assert s.cost == pytest.approx(450 * 22 / 22.5)
    assert b.realized_venue == pytest.approx(0.5 * 20.0 - 450 * 0.5 / 22.5)


def test_without_whole_a_live_split_keeps_its_fraction_as_before():
    led, b = fold([*book_with(("s", "B", 15, 30.0)), split()])
    assert b.sleeves[("s", "B")].qty == 22.5  # the old journals fold as they did


def test_two_sleeves_end_whole_and_add_up_to_the_venues_count():
    led, b = fold([*book_with(("a", "B", 15, 30.0), ("b", "B", 15, 30.0)), split(price=20.0, whole=True)])
    qa, qb = b.sleeves[("a", "B")].qty, b.sleeves[("b", "B")].qty
    assert {qa, qb} == {22.0, 23.0} and qa + qb == 45.0  # the venue holds 45: no cash in lieu at all
    assert b.cash == pytest.approx(1000 - 900)  # one sleeve's half share moved to the other at the price


def test_a_reverse_split_to_a_fraction():
    led, b = fold([*book_with(("s", "B", 15, 3.0)), split(ratio=0.1, price=30.0, whole=True,
                                                         ref="split:B:2026-12-14:0.1")])
    assert b.sleeves[("s", "B")].qty == 1.0
    assert b.cash == pytest.approx(1000 - 45 + 0.5 * 30.0)


def test_a_reverse_split_under_one_share_closes_the_sleeve_for_cash():
    led, b = fold([*book_with(("s", "B", 5, 3.0)), split(ratio=0.1, price=30.0, whole=True,
                                                        ref="split:B:2026-12-14:0.1")])
    assert ("s", "B") not in b.sleeves
    assert b.cash == pytest.approx(1000 - 15 + 15.0)


def test_kept_the_accounts_fraction_stays_in_one_sleeve_and_the_rest_is_whole():
    led, b = fold([*book_with(("a", "B", 15, 30.0), ("b", "B", 16, 30.0)), split(price=20.0, whole=True, kept=True)])
    assert b.sleeves[("a", "B")].qty == 22.5 and b.sleeves[("b", "B")].qty == 24.0  # 46.5, the venue's
    assert b.cash == pytest.approx(1000 - 930)


def test_the_whole_booking_is_a_pure_fold():
    entries = [*book_with(("a", "B", 15, 30.0), ("b", "B", 7, 30.0)), split(price=20.0, whole=True)]
    assert fold(entries)[0].snapshot(1) == fold(entries)[0].snapshot(1)


# ---------------------------------------------------------------- 2. the key
def rows(*ids):
    return [{"activity_type": "SPLIT", "id": i, "date": "2026-12-14", "symbol": "B", "qty": "0"} for i in ids]


def test_two_rows_of_one_split_book_it_once():
    acts = actions_from_activities(rows("r1", "r2"), {"B": 10.0}, {"B": 15.0}, announced=ANNOUNCED)
    assert [a.ref for a in acts] == [split_key("B", "2026-12-14", 1.5)] * 2
    assert [a.row_ref for a in acts] == ["alpaca:r1", "alpaca:r2"]
    led, b = fold([*book_with(("s", "B", 10, 30.0)), *(a.entry(1) for a in acts)])
    assert b.sleeves[("s", "B")].qty == 15.0  # not 22.5


def test_the_key_is_the_announced_ex_date_not_the_rows_date():
    (a,) = actions_from_activities(rows("r1"), {"B": 10.0}, {}, announced={"B": [("2026-12-12T00:00:00Z", 2.0)]})
    assert a.ref == "split:B:2026-12-12:2"


def test_a_split_booked_under_its_rows_id_before_the_change_is_not_booked_again():
    old = ("split", {"run_id": 1, "symbol": "B", "ex_date": "2026-12-14", "ref": "alpaca:r1", "ratio": 2.0})
    (a,) = actions_from_activities(rows("r1"), {"B": 20.0}, {"B": 20.0}, announced={"B": [("2026-12-14", 2.0)]})
    led, b = fold([*book_with(("s", "B", 10, 30.0)), old, a.entry(1)])
    assert b.sleeves[("s", "B")].qty == 20.0


def test_a_second_split_of_the_same_symbol_on_another_date_books():
    led, b = fold([*book_with(("s", "B", 10, 30.0)),
                   split(ratio=2.0, ref="split:B:2026-12-14:2"), split(ratio=2.0, ref="split:B:2027-03-01:2")])
    assert b.sleeves[("s", "B")].qty == 40.0


# ---------------------------------------------------------------- 1. the engine's choice
class Store:
    def __init__(self):
        self.events = []

    def event(self, kind, body, rid=None):
        self.events.append((kind, body))


class OM:
    def __init__(self):
        self.sent = []

    def next_coid(self, run, strategy, symbol, session, purpose, side=None):
        return f"kb{run}-{strategy}-{symbol}-{session}-{purpose}-1"

    def submit(self, req, **kw):
        self.sent.append((req, kw))

    def working(self, **kw):  # #1203: no open split_fraction sale
        return []


class Eng(CorporateActions):
    def __init__(self, md=None):
        self.store, self.om, self.md = Store(), OM(), md

    def _rid(self):
        return 1

    def _md_price(self, symbol):
        return self.md

    def _md_om(self, rid):
        return self.om

    def _fraction_session_open(self, today):  # #1203: inside the regular session (tested on its own)
        return True


def one_sleeve(q=15.0):
    return fold(book_with(("s", "B", q, 30.0)))[1]


A = Action("B", "2026-12-14", "split", ratio=1.5, ref="split:B:2026-12-14:1.5", row_ref="alpaca:r1")


def test_cash_in_lieu_is_priced_from_alpacas_row():
    b = one_sleeve()
    got = Eng()._whole_split(b, A, {"B": {"qty": "22", "current_price": "21"}},
                             [{"activity_type": "SPLIT", "symbol": "B", "net_amount": "10.00"}])
    assert got.whole and not got.kept and got.price == pytest.approx(20.0)


def test_without_a_cash_row_the_first_price_after_the_split():
    b = one_sleeve()
    got = Eng(md=19.0)._whole_split(b, A, {"B": {"qty": "22", "current_price": "21"}}, [])
    assert got.price == 21.0
    assert Eng(md=19.0)._whole_split(b, A, {"B": {"qty": "22"}}, []).price == 19.0


def test_the_venue_keeping_the_fraction_is_seen_from_its_count():
    got = Eng()._whole_split(one_sleeve(), A, {"B": {"qty": "22.5", "current_price": "21"}}, [])
    assert got.whole and got.kept


def test_a_split_that_leaves_no_fraction_is_unchanged():
    assert Eng()._whole_split(one_sleeve(10.0), A, {"B": {"qty": "15"}}, []) is A


def test_no_price_at_all_books_as_before():
    assert Eng()._whole_split(one_sleeve(), A, {"B": {"qty": "22"}}, []) is A


def test_the_kept_fraction_is_sold_at_the_venue_once_per_sleeve():
    b = fold([*book_with(("s", "B", 15, 30.0)), split(price=20.0, whole=True, kept=True)])[1]
    e = Eng()
    e._sell_split_fractions(b, __import__("datetime").date(2026, 12, 14), {"B": {"qty": "22.5"}})
    ((req, kw),) = e.om.sent
    assert (req.symbol, req.side, req.qty, req.type, req.time_in_force) == ("B", "sell", 0.5, "market", "day")
    assert kw["purpose"] == "split_fraction" and kw["override_block"] is True
    e.om.sent.clear()
    e._sell_split_fractions(b, __import__("datetime").date(2026, 12, 14), {"B": {"qty": "22"}})
    assert e.om.sent == []  # the venue's count is whole: nothing to sell
