"""R17-QA-2 (audit loop, round 17): Alpaca can round a ratio (real rows: 1.666666, 0.33333; 8 for 7 as 1.142857). 14
shares then gave 15.999998: the ledger ended at 15 with cash for a share nobody sold, the venue at 16, and every buy
was held. A count that only the rounding keeps off a whole number is that whole number, when the venue shows it or,
while the venue shows nothing of the split, when the ratio's own last decimal explains it. A real fraction stays what
it was. The ratio that gives the true count is what the journal keeps, under the announced split's key."""

from __future__ import annotations

import math
from fractions import Fraction

import pytest
from test_split_fraction_and_key import Eng, book_with, fold, rows

from kaibot.engine.corporate import rounded_split_count
from kaibot.engine.ledger import actions_from_activities, split_key
from kaibot.engine.reconcile import split_not_applied

R87 = 1.142857


def booked(ratio, venue, *sleeves, cil=None, extra=()):
    """The fold after `ratio` is booked with the venue at `venue`; sleeves are share counts."""
    held = [*book_with(*((f"s{i}", "B", q, 30.0) for i, q in enumerate(sleeves)), cash=1e6), *extra]
    _, b = fold(held)
    log = rows("r1")
    if cil is not None:
        log[0]["net_amount"] = str(cil)
    (a,) = actions_from_activities(log, b.qty_by_symbol(), {}, announced={"B": [("2026-12-14", ratio)]})
    pos = {} if venue is None else {"B": {"qty": str(venue), "current_price": "385"}}
    got = Eng()._whole_split(b, a, pos, log)
    assert got.ref == split_key("B", "2026-12-14", ratio) and got.row_ref == a.row_ref
    entries = [*held, got.entry(1)]
    led, b = fold(entries)
    assert fold([*entries, got.entry(1)])[1].qty_by_symbol() == b.qty_by_symbol()  # the row read again: once
    return b, got, 1e6 - 30.0 * sum(sleeves)


@pytest.mark.parametrize("ratio, held, true", [(R87, 14, 16), (1.666666, 3000, 5000), (0.33333, 300, 100),
                                               (1.3333, 75, 100), (1.166667, 6, 7), (R87, 7000, 8000)])
def test_the_venues_whole_count_is_the_ledgers_and_no_cash_appears(ratio, held, true):
    b, got, cash = booked(ratio, true, held)
    assert b.qty_by_symbol() == {"B": float(true)}
    assert b.cash == pytest.approx(cash, abs=0.01) and b.realized_venue == pytest.approx(0, abs=0.01)
    assert got.ratio == pytest.approx(ratio, abs=1e-4)


@pytest.mark.parametrize("venue", [14, None, 0])
@pytest.mark.parametrize("ratio, true", [(R87, 16), (1.142858, 16)])
def test_a_venue_that_shows_nothing_of_the_split_leaves_a_whole_count_too(venue, ratio, true):
    """The paper venue keeps the old count (#1179) until support corrects it; the books are then right and the
    difference has its own name."""
    b, got, cash = booked(ratio, venue, 14)
    assert b.qty_by_symbol() == {"B": float(true)} and b.cash == cash
    assert split_not_applied(float(true), 14, got.ratio)


def test_several_sleeves_add_up_to_the_venues_count():
    for venue in (16, 14):
        b, _, cash = booked(R87, venue, 3, 11)
        assert sorted(s.qty for s in b.sleeves.values()) == [3.0, 13.0] and b.cash == pytest.approx(cash)
    b, _, cash = booked(R87, 16, 7, 7)
    assert [s.qty for s in b.sleeves.values()] == [8.0, 8.0] and b.cash == cash


def test_shares_sold_after_the_ex_date_are_not_split():
    sold = ("fill", {"run_id": 1, "strategy": "s0", "symbol": "B", "side": "sell", "qty": 4, "px": 30.0, "fees": 0.0,
                     "session": "2026-12-14"})
    b, _, _ = booked(R87, 12, 14, extra=(sold,))
    assert b.qty_by_symbol() == {"B": 12.0}


@pytest.mark.parametrize("ratio, held, venue, cil, want", [
    (R87, 15, 17, None, 17.0),  # 17.14: a real fraction, paid in cash
    (R87, 13, 14, None, 14.0),  # 14.857
    (1.05, 19, 19, 40.0, 19.0),  # 19.95
    (1.3333, 75, 99, None, 99.0),  # the venue itself took the rounded ratio: 99.9975 less its fraction
    (1.5, 15, 22, None, 22.0), (1.5, 15, 15, None, 22.5), (1.5, 15, 22.5, None, 22.5),
    (1.3333, 75, 75, None, 99.9975),  # four decimals may be the true ratio: nothing is guessed
    (1.05, 9999, 10498, 380.0, 10498.0),  # .95
])
def test_a_real_fraction_is_booked_as_before(ratio, held, venue, cil, want):
    b, got, _ = booked(ratio, venue, held, cil=cil)
    assert got.ratio == ratio
    assert b.qty_by_symbol()["B"] == pytest.approx(want, abs=1e-9)


def test_a_venue_with_another_count_is_not_followed():
    b, got, _ = booked(R87, 18, 14)
    assert got.ratio == R87 and b.qty_by_symbol() == {"B": 15.0}  # the share check says the difference, as before


def test_every_small_ratio_cut_or_rounded_gives_the_count_of_the_true_one():
    """p for q up to 12, cut down, rounded or rounded up at 5 and 6 decimals, 1 to 2,000 shares: the venue's whole
    count is the ledger's, and a venue that shows nothing leaves a real fraction a fraction."""
    for q in range(2, 13):
        for p in (p for p in range(1, 3 * q) if math.gcd(p, q) == 1):
            for digits in (5, 6):
                x = Fraction(p, q) * 10 ** digits
                for cut in {math.floor(x), round(x), math.ceil(x)}:
                    r = cut / 10 ** digits
                    for held in (*range(1, 60), 999, 1000, 1001, 1987, 2000):
                        true, total = held * Fraction(p, q), held * r
                        got = rounded_split_count(total, held, r, float(math.floor(true)))
                        assert (got or math.floor(total + 1e-9)) == math.floor(true), (p, q, r, held)
                        blind = rounded_split_count(total, held, r, None)
                        assert blind in (None, true), (p, q, r, held)
                        if true.denominator == 1 and abs(total - true) > 1e-9 and len(str(r).partition(".")[2]) >= 5:
                            assert blind == true, (p, q, r, held)


# ---------------------------------------------------------------- the third review (26 Dec)
def after(sold, sleeve="s0"):
    """`sold` shares of a sleeve sold on the ex-date, at the count of before the split."""
    return (("fill", {"run_id": 1, "strategy": sleeve, "symbol": "B", "side": "sell", "qty": sold, "px": 30.0,
                      "fees": 0.0, "session": "2026-12-14"}),)


@pytest.mark.parametrize("ratio, held, sold, venue, whole", [
    (0.33333, (30, 60), 15, 20, 19.0),  # 15 of 10 left: the sleeve is at none, not at 5 below
    (0.333333, (14, 69), 13, 70, 22.999977),  # the venue has not split: the fraction stays, as #1593 E46-6 has it
])
def test_a_sleeve_that_sold_more_than_the_split_left_it_keeps_the_announced_ratio(ratio, held, sold, venue, whole):
    """The total leaves such a sleeve out, so a ratio worked out from it with the sold shares in it was a wrong one
    (0.3889 for 1 for 3): 23 shares with 20 at the venue, and $83 for nothing."""
    b, got, cash = booked(ratio, venue, *held, extra=after(sold))
    assert got.ratio == ratio
    assert b.qty_by_symbol()["B"] == pytest.approx(whole, abs=1e-9)
    assert b.cash == pytest.approx(cash + 30.0 * sold + 385 * (held[1] * ratio - whole), abs=0.01)


def test_cash_in_lieu_on_alpacas_row_is_a_real_fraction():
    """Alpaca paid for the fraction: the ratio is what it says, whatever the count is near to."""
    b, got, cash = booked(R87, 15, 14, cil=384.0)
    assert got.ratio == R87 and b.qty_by_symbol() == {"B": 15.0} and b.cash == pytest.approx(cash + 384.0, abs=0.01)
    b, got, _ = booked(R87, 16, 14, cil=384.0)
    assert got.ratio == R87


#: Ratios that are what they say: percent stock dividends (also of a quarter and an eighth of one) and plain splits.
EXACT = sorted({1 + n / 800 for n in range(1, 161)} | {1 + n / 100 for n in range(1, 101)}
               | {p / q for q in (1, 2, 4, 5, 8, 10, 16, 20, 25, 32, 40, 50, 64) for p in range(1, 2 * q + 1)} - {1.0})


def test_an_exact_ratio_is_never_taken_for_a_rounded_one():
    """Any count up to 2,000 shares, the venue at the whole count above, below or blind: no rounding is found."""
    for r in EXACT:
        for held in (*range(1, 200), *range(200, 2001, 7), 1999):
            total = held * r
            for venue in (None, float(math.floor(total)), float(math.ceil(total)), float(round(total))):
                assert rounded_split_count(total, held, r, venue) is None, (r, held, venue)


def test_an_exact_ratio_books_as_it_did_before_there_was_a_rounding(monkeypatch):
    """The journal's entry is the same to the last bit with the rounding switched off, in every branch."""
    import random

    import kaibot.engine.corporate as corporate
    rnd = random.Random(1717)
    cases = []
    for _ in range(1500):
        r, held = rnd.choice(EXACT), [rnd.randint(1, 1000) for _ in range(rnd.randint(1, 3))]
        true, sold = sum(held) * r, rnd.choice((0, 0, rnd.randint(0, held[0] - 1)))
        whole = math.floor(true) - sold
        venue = rnd.choice((None, 0, sum(held) - sold, true - sold, max(whole, 0), max(whole + 1, 0)))
        cases.append((r, venue, held, rnd.choice((None, None, 12.5)), after(sold) if sold else ()))

    def every():
        return [repr(booked(r, venue, *held, cil=cil, extra=extra)[1].entry(1)) for r, venue, held, cil, extra in cases]

    now = every()
    monkeypatch.setattr(corporate, "rounded_split_count", lambda *a: None)
    assert every() == now
