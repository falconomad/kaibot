"""T-3 (fourth audit, seed 2797083388): a fill booked after a split the ledger has already booked, whose trade time
is before that split's ex-date, is folded in post-split terms exactly once: quantity x ratio, price / ratio, the same
cash. A whole split paid with cash in lieu has its fraction re-trued to the venue's (the venue split the account's
whole holding, the late execution included). Journal order decides: a fill folded before the split is multiplied by
the split itself; a fill that traded on or after the ex-date is never adjusted."""

from __future__ import annotations

import pytest

from kaibot.engine.ledger import Ledger, in_split_terms

RUN = 7
D1, EX = "2026-10-30", "2026-11-02"
TS_D1 = "2026-10-30T19:50:00Z"  # 15:50 New York on D1, before the ex-date
TS_EX = "2026-11-02T14:31:00Z"  # 09:31 New York on the ex-date


def run(amount=10_000.0):
    return ("run", {"run_id": RUN, "amount": amount})


def fill(side, qty, px, ts=TS_D1, sym="B", strategy="trend", fees=0.0, **kw):
    return ("fill", {"run_id": RUN, "strategy": strategy, "symbol": sym, "side": side, "qty": qty, "px": px,
                     "fees": fees, "ts": ts, "session": D1, **kw})


def split(ratio, on=EX, sym="B", **kw):
    return ("split", {"run_id": RUN, "symbol": sym, "ex_date": on, "ratio": ratio,
                      "ref": f"split:{sym}:{on}:{ratio:g}", **kw})


def book(*entries):
    return Ledger.fold([run(), *entries]).book(RUN)


def test_the_seed_late_execution_after_a_3_for_1_split_is_booked_post_split():
    """2797083388: 11 of 22 in three executions (4, 4, 3); ::2 and ::3 booked, the split, then ::1 at 4 shares."""
    b = book(fill("buy", 4, 100.0, activity="a::2"), fill("buy", 3, 100.0, activity="a::3"), split(3.0),
             fill("buy", 4, 100.0, activity="a::1"))
    s = b.sleeves[("trend", "B")]
    assert s.qty == pytest.approx(33.0)  # the venue's 11 x 3, not 7 x 3 + 4 = 25
    assert s.cost == pytest.approx(1100.0)  # the cost of the 11 shares bought
    assert b.cash == pytest.approx(10_000.0 - 1100.0)  # cash unchanged by the adjustment
    assert s.avg_cost == pytest.approx(100.0 / 3)


def test_the_fill_folded_before_the_split_is_multiplied_by_the_split_only_once():
    b = book(fill("buy", 7, 100.0), fill("buy", 4, 100.0), split(3.0))
    assert b.sleeves[("trend", "B")].qty == pytest.approx(33.0)


def test_a_fill_that_traded_on_the_ex_date_is_not_adjusted():
    b = book(fill("buy", 7, 100.0), split(3.0), fill("buy", 4, 34.0, ts=TS_EX))
    assert b.sleeves[("trend", "B")].qty == pytest.approx(25.0)
    assert b.cash == pytest.approx(10_000.0 - 700.0 - 136.0)


def test_without_a_ts_the_order_session_is_the_trade_day():
    e = fill("buy", 4, 100.0)
    del e[1]["ts"]
    b = book(fill("buy", 7, 100.0), split(3.0), e)
    assert b.sleeves[("trend", "B")].qty == pytest.approx(33.0)


def test_a_split_of_another_symbol_does_not_touch_the_fill():
    b = book(fill("buy", 7, 100.0), fill("buy", 1, 50.0, sym="C"), split(3.0, sym="C"), fill("buy", 4, 100.0))
    assert b.sleeves[("trend", "B")].qty == pytest.approx(11.0)


def test_a_reverse_split_whole_ratio():
    """1-for-2 of an even holding (the simulator's reverse split): 6 booked -> 3, the late 4 -> 2; venue 10 -> 5."""
    b = book(fill("buy", 6, 10.0), split(0.5), fill("buy", 4, 10.0))
    s = b.sleeves[("trend", "B")]
    assert s.qty == pytest.approx(5.0)
    assert b.cash == pytest.approx(10_000.0 - 100.0)
    assert s.avg_cost == pytest.approx(20.0)


def test_two_splits_before_the_late_fill_multiply():
    b = book(fill("buy", 7, 120.0), split(2.0, on="2026-11-02"), split(3.0, on="2026-11-03"),
             fill("buy", 4, 120.0))
    s = b.sleeves[("trend", "B")]
    assert s.qty == pytest.approx(66.0)
    assert s.avg_cost == pytest.approx(20.0)


def test_only_the_splits_after_the_trade_day_apply():
    # the 7 are held over both ex-dates (traded 28 Oct; #1446: a fill folded before a split that traded on or
    # after its ex-date is already in post-split terms and is not split again)
    b = book(fill("buy", 7, 120.0, ts="2026-10-28T19:50:00Z"), split(2.0, on="2026-10-29"),
             split(3.0, on="2026-11-02"),
             fill("buy", 4, 120.0))  # traded 30 Oct: after the first split's ex-date, before the second's
    assert b.sleeves[("trend", "B")].qty == pytest.approx(7 * 6 + 12)


def test_a_late_sale_before_the_ex_date_is_booked_post_split():
    b = book(fill("buy", 12, 90.0), split(3.0), fill("sell", 2, 99.0))
    s = b.sleeves[("trend", "B")]
    assert s.qty == pytest.approx(30.0)  # the venue: (12 - 2) x 3
    assert b.cash == pytest.approx(10_000.0 - 1080.0 + 198.0)
    assert b.realized_venue == pytest.approx(198.0 - 2 * 90.0)  # basis of the 6 post-split shares = 2 old ones


@pytest.mark.parametrize("late, venue, cil", [(3, 15.0, 0.0), (4, 16.0, 0.5)])
def test_a_3_for_2_whole_split_paid_in_cash_is_re_trued_to_the_venue(late, venue, cil):
    """7 booked: 10.5 -> 10 whole and 0.5 paid at 40. The venue split 7 + late: 10 -> 15 (no fraction), 11 -> 16.5
    (16 and 0.5 in cash). The ledger ends at the venue's whole count and the venue's cash in lieu."""
    b = book(fill("buy", 7, 60.0), split(1.5, whole=True, kept=False, price=40.0), fill("buy", late, 60.0))
    s = b.sleeves[("trend", "B")]
    assert s.qty == pytest.approx(venue)
    assert b.cash == pytest.approx(10_000.0 - (7 + late) * 60.0 + cil * 40.0)


def test_a_3_for_2_whole_split_kept_by_the_venue_needs_no_re_trueing():
    b = book(fill("buy", 7, 60.0), split(1.5, whole=True, kept=True, price=40.0), fill("buy", 3, 60.0))
    assert b.sleeves[("trend", "B")].qty == pytest.approx(15.0)
    assert b.cash == pytest.approx(10_000.0 - 600.0)


def test_a_reverse_split_with_a_fraction_paid_in_cash_is_re_trued():
    """1-for-2: 7 booked -> 3 whole + 0.5 at 20; the venue held 7 + 3 = 10 -> 5 whole, no cash."""
    b = book(fill("buy", 7, 10.0), split(0.5, whole=True, kept=False, price=20.0), fill("buy", 3, 10.0))
    assert b.sleeves[("trend", "B")].qty == pytest.approx(5.0)
    assert b.cash == pytest.approx(10_000.0 - 100.0)


def test_in_split_terms_is_what_the_fold_books():
    b = book(fill("buy", 7, 100.0), split(3.0))
    assert in_split_terms(b, fill("buy", 4, 100.0)[1]) == pytest.approx((12.0, 100.0 / 3))
    assert in_split_terms(b, fill("buy", 4, 34.0, ts=TS_EX)[1]) == pytest.approx((4.0, 34.0))


def test_the_journal_body_is_not_changed_and_a_replay_folds_the_same():
    entries = [run(), fill("buy", 7, 100.0), split(3.0), fill("buy", 4, 100.0)]
    a, b = Ledger.fold(entries).book(RUN), Ledger.fold(entries).book(RUN)
    assert entries[3][1]["qty"] == 4  # the venue's executed quantity stays in the journal
    assert a.sleeves[("trend", "B")].qty == b.sleeves[("trend", "B")].qty == pytest.approx(33.0)
