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
