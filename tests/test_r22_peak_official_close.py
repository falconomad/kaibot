"""R22-ENGINE-1 (audit loop, Dec 2026): one wrong or split-sized OFFICIAL close moved the multi-day book's peak for
good (`md_book_peak` never comes down), and the next morning the engine sold the whole book and ended the run.

A reverse split whose record comes only the next morning: the official close is the old share count at the new price.
A wrong daily bar: the same, without a split. Here the live process's engine (tests/test_w1_official_close.World) lives
four short sessions at prices the test sets: DAY1 the book buys, DAY2 is the day in question, DAY3 the morning after."""

from __future__ import annotations

import pandas as pd
import pytest
from test_failsafe_drills import DAY1, DAY2, MD
from test_w1_official_close import D0, World
from w1_fixture import et

from kaibot.engine.corporate import Action
from kaibot.engine.ledger import Ledger

DAY3, DAY4 = "2026-08-05", "2026-08-06"
DAYS = (DAY1, DAY2, DAY3, DAY4)
N_MIN = 40
HOURS = ("09:30", "10:10")  # short sessions: the times of the close and of its daily bar follow them
POT = 10_000.0
STOCKS = {"A": 9, "B": 5, "C": 60}  # at 100 dollars each: 9%, 5% and 60% of the pot


class Drill:
    """`paid`: (symbol, day) -> the price of that session's minutes (default 100); `closed`: its official close (default
    the same price); `listed`: {day: [Action]}, what the record lists from that session's start on."""

    def __init__(self, tmp_path, monkeypatch, *, held=("A", "B"), paid=None, closed=None, listed=None, days=DAYS):
        self.paid, self.closed, self.listed = dict(paid or {}), dict(closed or {}), dict(listed or {})
        frames = {s: pd.concat([self._minutes(s, d) for d in days], ignore_index=True) for s in (*STOCKS, "SPY", "XLK")}
        daily = {s: {d: self.closed.get((s, d), self.at(s, d)) for d in days} for s in (*STOCKS, "SPY")}
        daily["SPY"][D0] = 100.0
        self.w = World(tmp_path, monkeypatch, frames, daily, {d: HOURS for d in days}, start=et(DAY1, "09:00"),
                       amount=POT, universe=(*STOCKS, "XLK"))
        self._wire()
        self.w.session(DAY1, 0, 5)
        for s in held:
            self.w.broker.pos[s] = {"qty": STOCKS[s], "avg_entry_price": 100.0}
            self.eng._book("fill", {"run_id": self.w.rid, "strategy": MD, "symbol": s, "side": "buy", "qty": STOCKS[s],
                                    "px": 100.0, "fees": 0.0, "session": DAY1,
                                    "coid": f"kb{self.w.rid}-{MD}-{s}-20260803-buy-1"})
        self.w.session(DAY1, 5)
        self.evening(DAY1)

    def at(self, s, day):
        return float(self.paid.get((s, day), 100.0))

    def _minutes(self, s, day):
        ts = pd.date_range(et(day, HOURS[0]), periods=N_MIN, freq="1min")
        px = self.at(s, day)
        return pd.DataFrame({"ts": ts, "o": px, "h": px, "l": px, "c": px, "v": 1e5, "vw": px})

    def _wire(self):
        self.eng.corporate_actions = lambda today: [a for d, acts in self.listed.items() if d <= str(today)
                                                    for a in acts]

    @property
    def eng(self):
        return self.w.eng

    @property
    def book(self):
        return self.eng.ledger.book(self.w.rid)

    def day(self, day, k0=0, k1=None):
        self.w.session(day, k0, k1)

    def evening(self, day, *times):
        for hhmm in times or ("10:11", "10:45", "20:20"):  # the close, its official close, the second read
            self.w.at(day, hhmm)

    def count(self, s, qty):
        """The venue's share count, as it would show it from now on."""
        self.w.broker.pos[s] = {**self.w.broker.pos[s], "qty": qty}

    def restart(self):
        self.w.restart()
        self._wire()

    # ---- what came of it
    def peak(self):
        return self.eng._book_peak(self.w.rid)

    def ended(self):
        return bool(self.eng.journal.entries(kinds=("md_book_end",)))

    def halts(self):
        return [h["kind"] for h in self.w.store.tables.get("halt", [])]

    def equity(self):
        return self.eng.book_line["equity"]


def split(symbol, ratio, on=DAY2):
    return Action(symbol=symbol, kind="split", ex_date=on, ratio=ratio, ref=f"split:{symbol}:{on}:{ratio:g}")


def after(price, s="C"):
    return {(s, d): price for d in (DAY2, DAY3, DAY4)}


# ---------------------------------------------------------------- a split booked the morning after its first day


@pytest.mark.parametrize("restart", [False, True])
def test_a_2_for_1_booked_the_morning_after_costs_the_book_nothing(tmp_path, monkeypatch, restart):
    """DAY2's close was at the new price already; booking the split divided it again: C at a quarter of its price, the
    book 30% down, all sold at 09:32. The daily stop was measured from 7,000 instead of 10,000 too."""
    d = Drill(tmp_path, monkeypatch, held=("A", "C"), paid=after(50), listed={DAY3: [split("C", 2.0)]})
    d.count("C", 120)
    d.day(DAY2)
    d.evening(DAY2)
    assert d.book.closes[-1].close_equity == pytest.approx(7_000)  # as booked: it is not rewritten
    if restart:
        d.restart()
    d.day(DAY3, 0, 6)
    if restart:
        d.restart()  # in the session, with the split in the books
    d.day(DAY3, 6, 10)
    assert d.equity() == pytest.approx(10_000) and not d.ended() and "daily_stop" not in d.halts()
    assert d.peak() == pytest.approx(10_000)
    assert d.book.closes[-1].close_equity + d.book.late_split_value() == pytest.approx(10_000)
    d.day(DAY3, 10)
    d.evening(DAY3)
    d.day(DAY4, 0, 4)
    assert d.equity() == pytest.approx(10_000) and not d.ended() and d.eng.day.start_equity == pytest.approx(10_000)
    assert d.book.late_split_value() == 0.0


def test_the_daily_stop_of_that_morning_is_measured_from_the_true_close(tmp_path, monkeypatch):
    """C falls 10% more on DAY3 (6% of the book): from the close as booked it read as a day's gain."""
    d = Drill(tmp_path, monkeypatch, held=("A", "C"), paid={**after(45), ("C", DAY2): 50.0},
              listed={DAY3: [split("C", 2.0)]})
    d.count("C", 120)
    d.day(DAY2)
    d.evening(DAY2)
    d.day(DAY3, 0, 3)
    assert "daily_stop" in d.halts() and d.eng.day.halted


def test_a_real_crash_on_the_day_of_a_late_split_still_ends_the_book(tmp_path, monkeypatch):
    """2-for-1 and half of the rest lost on DAY2: 25 a share at the close. The book is 30% down and is sold."""
    d = Drill(tmp_path, monkeypatch, held=("A", "C"), paid=after(25), listed={DAY3: [split("C", 2.0)]})
    d.count("C", 120)
    d.day(DAY2)
    d.evening(DAY2)
    d.day(DAY3, 0, 4)
    assert d.ended() and d.equity() == pytest.approx(7_000)


def test_a_split_on_its_own_day_changes_nothing(tmp_path, monkeypatch):
    d = Drill(tmp_path, monkeypatch, held=("A", "C"), paid=after(1000), listed={DAY2: [split("C", 0.1)]})
    d.count("C", 6)
    for day in (DAY2, DAY3, DAY4):
        d.day(day)
        assert d.equity() == d.peak() == pytest.approx(10_000) and not d.halts()
        d.evening(day)
        assert d.equity() == d.peak() == pytest.approx(10_000) and d.book.late_split_value() == 0.0


def test_which_mark_a_split_booked_late_leaves(tmp_path):
    """The close was at the new price only when its session is the split's first day or later and its price says so."""
    def fold(on, first, last):
        lg = Ledger.fold([("run", {"run_id": 1, "amount": 10_000.0}),
                          ("fill", {"run_id": 1, "strategy": MD, "symbol": "C", "side": "buy", "qty": 10, "px": first,
                                    "session": DAY1}),
                          *(("mark", {"run_id": 1, "session": d, "prices": {f"{MD}|C": px}})
                            for d, px in ((DAY1, first), (DAY2, last))),
                          ("split", {"run_id": 1, "symbol": "C", "ratio": 2.0, "ex_date": on,
                                     "ref": f"split:C:{on}:2"})])
        b = lg.book(1)
        return b.close_mark(b.sleeves[(MD, "C")]), b.late_split_value()

    assert fold(DAY2, 100.0, 51.0) == (51.0, 510.0)  # late
    assert fold(DAY3, 100.0, 100.0) == (50.0, 0.0)  # on its own day
    assert fold(DAY2, 100.0, 99.0) == (49.5, 0.0)  # listed as of DAY2, but that close was the old shares' price


# ---------------------------------------------------------------- the official close and the peak


def late(tmp_path, monkeypatch, n, *, new_count=True, held=("A", "C"), sym="C"):
    """A 1-for-n reverse split on DAY2 that is listed on the morning of DAY3."""
    d = Drill(tmp_path, monkeypatch, held=held, paid=after(100.0 * n, sym), listed={DAY3: [split(sym, 1 / n)]})
    if new_count:
        d.count(sym, STOCKS[sym] / n)
    return d


@pytest.mark.parametrize("restart", [False, True])
@pytest.mark.parametrize("n", [10, 4, 2])
def test_a_reverse_split_listed_the_next_morning_never_moves_the_peak(tmp_path, monkeypatch, n, restart):
    d = late(tmp_path, monkeypatch, n)
    d.day(DAY2)
    d.evening(DAY2)
    assert d.peak() == pytest.approx(10_000) and d.book.closes[-1].official
    if restart:
        d.restart()
        d.w.at(DAY2, "21:00")
        d.restart()
    d.day(DAY3, 0, 6)
    assert d.peak() == pytest.approx(10_000) == d.equity() and not d.ended()
    if restart:
        d.restart()
    d.day(DAY3, 6)
    d.evening(DAY3)
    d.day(DAY4, 0, 4)
    assert d.peak() == pytest.approx(10_000) == d.equity() and not d.ended()


def test_a_reverse_split_booked_the_same_evening_never_moves_the_peak(tmp_path, monkeypatch):
    """Between the close and its official close, and with the second read after it."""
    d = late(tmp_path, monkeypatch, 10)
    d.day(DAY2)
    d.evening(DAY2, "10:11")
    d.eng._book_action(d.book, split("C", 0.1))
    d.evening(DAY2, "10:45", "20:20")
    assert d.peak() == pytest.approx(10_000) == d.equity()
    d.day(DAY3, 0, 4)
    assert d.peak() == pytest.approx(10_000) == d.equity() and not d.ended()


WRONG = {"one x10": {("B", DAY2): 1000.0}, "all x4": {(s, DAY2): 400.0 for s in STOCKS},
         "all x1.5": {(s, DAY2): 150.0 for s in STOCKS}, "all x1.3": {(s, DAY2): 130.0 for s in STOCKS}}


@pytest.mark.parametrize("broker_down", [False, True])
@pytest.mark.parametrize("what", WRONG)
def test_a_wrong_official_close_never_moves_the_peak(tmp_path, monkeypatch, what, broker_down):
    """`broker_down`: no price from the broker the next morning. The bars alone are not believed there (more than
    10% from the last close), so the holdings stand at the wrong close: that is no new peak either."""
    d = Drill(tmp_path, monkeypatch, held=("A", "B", "C"), closed=WRONG[what])
    d.day(DAY2)
    d.evening(DAY2)
    d.restart()
    if broker_down:
        have = d.w.broker.positions
        d.w.broker.positions = lambda: {s: {**p, "current_price": None} for s, p in have().items()}
    d.day(DAY3, 0, 6)
    assert d.peak() == pytest.approx(10_000) and not d.ended()
    d.day(DAY3, 6)
    d.evening(DAY3)
    assert d.peak() == pytest.approx(10_000) == d.equity() and not d.ended()


def test_a_close_ten_times_too_low_sells_nothing_and_hides_no_later_rise(tmp_path, monkeypatch):
    """x0.1 of the largest holding on DAY2; on DAY3 the others rise 30%: the peak takes it at the second reading."""
    d = Drill(tmp_path, monkeypatch, held=("A", "C"), closed={("C", DAY2): 10.0}, paid={("A", DAY3): 130.0})
    d.day(DAY2)
    d.evening(DAY2)
    assert d.equity() == pytest.approx(4_600) and d.peak() == pytest.approx(10_000) and not d.ended()
    d.day(DAY3, 0, 3)
    assert d.equity() == d.peak() == pytest.approx(10_270) and not d.ended()


# ---------------------------------------------------------------- true prices: the peak rises, a loss counts at once


@pytest.mark.parametrize("held,rise", [(("A", "B"), {"B": 1.3}), (("A", "B", "C"), {s: 1.12 for s in STOCKS})])
def test_a_true_rise_moves_the_peak_at_the_second_reading_and_the_official_close(tmp_path, monkeypatch, held, rise):
    """One stock up 30%, or the whole book up 12%, from DAY2's open on, and 5% more in the closing auction."""
    value = sum(STOCKS[s] * 100 * (x - 1) for s, x in rise.items())
    more = sum(STOCKS[s] * 100 * x * 0.05 for s, x in rise.items())
    d = Drill(tmp_path, monkeypatch, held=held, paid={(s, DAY2): 100 * x for s, x in rise.items()},
              closed={(s, DAY2): 100 * x * 1.05 for s, x in rise.items()})
    d.day(DAY2, 0, 1)
    assert d.peak() == pytest.approx(10_000)  # seen once
    d.day(DAY2, 1, 2)
    assert d.peak() == pytest.approx(10_000 + value)
    d.day(DAY2, 2)
    d.evening(DAY2, "10:11")
    assert d.peak() == pytest.approx(10_000 + value)
    d.evening(DAY2, "10:45")
    assert d.peak() == pytest.approx(10_000 + value + more) == d.equity()


def test_a_true_jump_in_the_closing_auction_counts_the_next_morning(tmp_path, monkeypatch):
    """25% up at the close, never seen in the session: one reading. The rest of the book's rise counts at once, the
    jump at the second reading of the next session."""
    d = Drill(tmp_path, monkeypatch, held=("A", "C"), closed={("C", DAY2): 125.0, ("A", DAY2): 109.0},
              paid={("C", DAY3): 125.0, ("A", DAY3): 109.0})
    d.day(DAY2)
    d.evening(DAY2)
    assert d.equity() == pytest.approx(11_581) and d.peak() == pytest.approx(10_081)
    d.day(DAY3, 0, 1)
    assert d.peak() == pytest.approx(10_081)
    d.day(DAY3, 1, 2)
    assert d.peak() == pytest.approx(11_581)


def test_a_true_crash_of_half_with_no_split_ends_the_book_at_the_second_reading(tmp_path, monkeypatch):
    d = Drill(tmp_path, monkeypatch, held=("A", "C"), paid=after(50))
    d.day(DAY2, 0, 1)
    assert not d.ended()
    d.day(DAY2, 1, 2)
    assert d.ended() and d.equity() == pytest.approx(7_000)


def test_a_true_crash_after_a_wrong_close_ends_the_book(tmp_path, monkeypatch):
    d = Drill(tmp_path, monkeypatch, held=("A", "C"), closed={("C", DAY2): 1000.0}, paid={("C", DAY3): 55.0})
    d.day(DAY2)
    d.evening(DAY2)
    d.day(DAY3, 0, 3)
    assert d.ended() and d.equity() == pytest.approx(7_300)


def test_without_an_official_close_the_peak_waits_for_the_next_session(tmp_path, monkeypatch):
    d = Drill(tmp_path, monkeypatch, paid={("A", DAY3): 120.0})
    d.eng.official_closes = None
    d.day(DAY2)
    d.evening(DAY2)
    assert d.peak() == pytest.approx(10_000)
    d.day(DAY3, 0, 2)
    assert d.peak() == pytest.approx(10_180) == d.equity()


# ---------------------------------------------------------------- the venue keeps the old share count


@pytest.mark.parametrize("n", [10, 4, 2])
def test_a_reverse_split_the_venue_shows_a_day_later_never_moves_the_peak(tmp_path, monkeypatch, n):
    """Alpaca's paper account leaves the share count as it is: shares agree and every price source says the same."""
    d = late(tmp_path, monkeypatch, n, new_count=False)
    d.day(DAY2)
    assert d.peak() == pytest.approx(10_000)
    d.evening(DAY2)
    assert d.peak() == pytest.approx(10_000)
    d.day(DAY3, 0, 3)
    d.count("C", STOCKS["C"] / n)
    d.day(DAY3, 3)
    d.evening(DAY3)
    d.day(DAY4, 0, 4)
    assert d.peak() == pytest.approx(10_000) == d.equity() and not d.ended()


def test_a_holding_that_truly_doubles_at_once_counts_from_the_next_session_on(tmp_path, monkeypatch):
    """The one true rise that waits: no price can tell it from a reverse split before the next morning's record. What
    the session saw on the way up counts as always."""
    d = Drill(tmp_path, monkeypatch, paid=after(200, "B"))
    d.day(DAY2)
    d.evening(DAY2)
    assert d.equity() == pytest.approx(10_500) and d.peak() == pytest.approx(10_000)
    d.day(DAY3, 0, 1)
    assert d.peak() == pytest.approx(10_000)
    d.day(DAY3, 1, 2)
    assert d.peak() == pytest.approx(10_500)
