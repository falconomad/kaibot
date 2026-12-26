"""R1-ENGINE-2 (audit loop, Dec 2026): a stock split whose row is late read as a loss (the old share count at the new
price) and fired the daily loss stop: no buys for the rest of the day, and one of the three stops that pause the run.

Now a minute bar a split's factor away from the last close, with no split booked, is not counted: the holding stands
at its last close and new buys wait, whatever its size, until the split is booked or the price says something else. A
fall no split explains fires the stop as before, and a real fall of exactly a split's size holds buys too."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace as NS

import pytest
from test_brief_daily_stop_stale_bars import _halts, _loss_pct
from test_live_daily_engine import _book_b
from test_m9_book_end import DailyAccount, Feed, _events

from kaibot.engine.core import Engine
from kaibot.engine.corporate import Action

NOW = datetime(2026, 12, 16, 20, 50, tzinfo=UTC)
N = 10  # shares of B: 9% of the pot, under the 10% from which a holding without a price holds buys


def _held_overnight(tmp_path, monkeypatch, until=40):
    a = DailyAccount(tmp_path, monkeypatch)
    _book_b(a, qty=N)
    a.ticks(a.open1, 30, 390)
    a.after_close(a.open1)
    a.ticks(a.open2, 0, until)
    f = Feed(a)
    assert a.eng.day.start_equity * 0.08 < N * f._close("B") < a.eng.day.start_equity * 0.10
    assert a.eng.entry_reason() is None and abs(_loss_pct(a)) < 1
    return a, f


@pytest.mark.parametrize("counts", ["new", "old"])
def test_a_split_that_is_not_booked_yet_holds_buys_and_is_no_daily_stop(tmp_path, monkeypatch, counts):
    a, f = _held_overnight(tmp_path, monkeypatch)
    f.bar = f.broker = 0.5
    if counts == "new":  # the broker shows the new shares already
        a.broker.pos["B"]["qty"] = 2 * N
    a.ticks(a.open2, 40, 44)
    assert not _halts(a) and not a.eng.day.halted and abs(_loss_pct(a)) < 1
    assert "no split is booked" in a.eng._md_blind and a.eng.entry_reason() is not None
    said = _events(a, "multi_day_book_unchecked")  # one alarm: the book's run end's own when the shares differ already
    assert len(said) == 1 and said[0]["symbols"] == ["B"]
    assert ("shares differ" if counts == "new" else "no split is booked") in said[0]["why"]
    assert "new buys wait" in said[0]["action"]  # whichever alarm it is: it says so
    row = a.store.tables["ledger"][-1]["multi_day"]["positions"][0]
    assert row["mark_from"] == "last_close"  # the minute row says which price it is
    a.broker.pos["B"]["qty"] = 2 * N
    a.eng._book_action(a.eng.ledger.book(a.rid), Action(symbol="B", kind="split", ex_date=str(a.eng.day.day),
                                                        ratio=2.0, ref="split:B:x"))
    a.ticks(a.open2, 44, 60)
    assert not _halts(a) and abs(_loss_pct(a)) < 1 and a.eng._md_blind is None
    if counts == "old":  # (with the new count the drift halt of the wait stays for the session)
        assert a.eng.entry_reason() is None


def test_the_alarm_of_a_doubt_says_that_buys_wait_only_when_they_do(tmp_path, monkeypatch):
    """The shares differ first (new buys go on), then the price moves by a split's factor (they wait)."""
    a, f = _held_overnight(tmp_path, monkeypatch)
    monkeypatch.setattr(a.eng, "_halt_entries", lambda *x, **k: None)  # the drift check has its own halt and alarm
    a.broker.pos["B"]["qty"] = 2 * N
    a.ticks(a.open2, 40, 42)
    (first,) = _events(a, "multi_day_book_unchecked")
    assert a.eng.entry_reason() is None and "buys wait" not in first["action"]
    f.bar = f.broker = 0.5
    a.ticks(a.open2, 42, 46)
    first, second = _events(a, "multi_day_book_unchecked")
    assert a.eng.entry_reason() is not None and "new buys wait" in second["action"]


def test_a_real_fall_of_half_without_a_split_holds_buys_and_fires_the_stop_once_no_split_explains_it(
        tmp_path, monkeypatch):
    a, f = _held_overnight(tmp_path, monkeypatch)
    f.bar = f.broker = 0.5
    a.ticks(a.open2, 40, 44)
    assert not _halts(a) and a.eng.entry_reason()[0] == "positions_unread"
    f.bar = f.broker = 0.45
    a.ticks(a.open2, 44, 46)
    assert len(_halts(a)) == 1 and a.eng.entry_reason() == ("daily_stop", "daily stop") and _loss_pct(a) > 4


@pytest.mark.parametrize("left", [0.72, 0.60, 0.56, 0.40])
def test_a_fall_no_split_explains_fires_the_stop_at_once(tmp_path, monkeypatch, left):
    a, f = _held_overnight(tmp_path, monkeypatch)
    f.bar = f.broker = left
    a.ticks(a.open2, 40, 42)
    assert len(_halts(a)) == 1 and a.eng.day.halted


def test_the_loss_of_the_other_holdings_still_fires_beside_a_split(tmp_path, monkeypatch):
    a, f = _held_overnight(tmp_path, monkeypatch)
    f.bar = f.broker = 0.5
    a.eng.day.adjust -= 0.03 * a.eng.day.start_equity  # the rest of the book is 3% down
    a.ticks(a.open2, 40, 42)
    assert len(_halts(a)) == 1


def _live(bar, broker, *, age=1, have=None, mine=10, splits=(), base=100.0, read_s=0):
    e = NS(now=lambda: NOW, _bpos={"A": {"current_price": broker, "qty": have}},
           _bpos_ts=NOW - timedelta(seconds=read_s), _rid=lambda: 1,
           market=NS(last_close=lambda s: bar, last_bar_end=lambda s: NOW - timedelta(minutes=age)),
           _splits_booked=("", set()),
           ledger=NS(book=lambda rid: NS(splits={"A": [{"on": "2026-12-16", "ratio": r} for r in splits]},
                                         qty_by_symbol=lambda: {"A": mine})))
    px, src, _, fresh = Engine._md_live(e, "A", base)
    return px, src, fresh


def test_the_price_of_a_holding_with_a_split_in_doubt():
    aside = (100.0, "base", False)
    assert _live(50.0, 50.0) == aside == _live(50.0, None) == _live(1000.0, 1000.0) == _live(33.5, 100.0)
    assert _live(50.0, 50.0, age=60) == aside  # the bars stop after it: still the same doubt
    assert _live(50.0, 90.0) == (90.0, "broker", False)  # the broker says less: its loss counts, buys wait
    assert _live(50.0, 90.0, age=60) == (90.0, "broker", True)  # a dead bar is no price: the broker's is
    assert _live(50.0, 45.0, age=60) == (45.0, "broker", True)  # a fall no split explains
    assert _live(25.0, 25.0, splits=[2.0], base=50.0) == (25.0, "minute_bar", True)  # booked: a real fall counts
    # no bar yet: the broker's price alone is a loss (as before); with its shares at the same split it is not
    assert _live(None, 50.0, have=10) == (50.0, "broker", False)
    assert _live(None, 50.0, have=20) == aside == _live(None, 1000.0, have=1)
    assert _live(None, 50.0, have=30) == (50.0, "broker", False)
