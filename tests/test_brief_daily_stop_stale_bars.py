"""Engine audit A3, D2 (first half): the daily loss stop was blind while the minute bars were stale.

Before: `equity_now` took the last minute bar of the day whatever its age, and the broker's own price only when there
was no bar at all. With the market data down, a fall the broker showed did not stop new buys.

Now: a bar over 15 minutes old gives way to the broker's price of this tick; with neither, the holding counts at the
lowest price known, and holdings worth 10% of equity or more in that state hold new buys (sales go on), said once a
day.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace as NS

import pytest
from test_live_daily_engine import _book_b
from test_m9_book_end import DailyAccount, Feed, _events

from kaibot.engine.core import Engine
from kaibot.engine.core_common import MD_BAR_DEAD_MIN, MD_BLIND_HOLD_PCT

NOW = datetime(2026, 12, 16, 20, 50, tzinfo=UTC)


def _live(bar, age_min, broker, read_s=0.0, base=100.0):
    e = NS(now=lambda: NOW, _bpos={"A": {"current_price": broker}},
           _bpos_ts=None if read_s is None else NOW - timedelta(seconds=read_s),
           market=NS(last_close=lambda s: bar, last_bar_end=lambda s: NOW - timedelta(minutes=age_min)))
    px, src, _, fresh = Engine._md_live(e, "A", base)
    return px, src, fresh


def test_the_price_the_daily_stop_reads():
    assert (MD_BAR_DEAD_MIN, MD_BLIND_HOLD_PCT) == (15.0, 10.0)
    assert _live(90.0, 1, 100.0) == (90.0, "minute_bar", True)  # a fresh bar counts, as always
    assert _live(90.0, 15, 100.0) == (90.0, "minute_bar", True)
    assert _live(100.0, 16, 90.0) == (90.0, "broker", True)  # an old one gives way to the broker's
    assert _live(90.0, 300, 100.0) == (100.0, "broker", True)
    assert _live(None, 0, 90.0) == (90.0, "broker", True)
    assert _live(None, 0, "90.5") == (90.5, "broker", True)


@pytest.mark.parametrize(("bar", "broker", "read_s", "want"), [
    (90.0, None, 0, (90.0, "minute_bar", False)),  # the old fall still counts
    (110.0, None, 0, (100.0, "base", False)),  # an old gain hides nothing
    (110.0, 95.0, 121, (95.0, "broker", False)),  # the broker's price was read too long ago
    (110.0, 120.0, None, (100.0, "base", False)),
    (None, None, 0, (100.0, "base", False)),
    (math.nan, math.nan, 0, (100.0, "base", False)),
    (0.0, -1.0, 0, (100.0, "base", False)),
])
def test_a_doubtful_price_never_loosens_the_stop(bar, broker, read_s, want):
    assert _live(bar, 60, broker, read_s) == want


def _split(broker, base, ratio=None, bar=None, booked=True, on="2026-12-16"):
    """No fresh bar; the ledger's mark is `base`; a split of `ratio` was booked today (`booked`: in this process)."""
    e = NS(now=lambda: NOW, _bpos={"A": {"current_price": broker}}, _bpos_ts=NOW, _rid=lambda: 1,
           market=NS(last_close=lambda s: bar, last_bar_end=lambda s: NOW - timedelta(minutes=60)),
           _splits_booked=("2026-12-16", {"A"} if booked and ratio else set()),
           ledger=NS(book=lambda rid: NS(splits={"A": [{"on": on, "ratio": ratio}]} if ratio else {})))
    px, src, _, fresh = Engine._md_live(e, "A", base)
    return px, src, fresh


def test_a_broker_price_not_yet_adjusted_for_todays_booked_split_is_not_used():
    """A reverse split 1-for-10 is booked (mark 10 -> 100) and the broker still shows 10: read as a 90% loss, it fired
    the daily stop. The other way round (2-for-1, broker still at 100) it was a gain that hid losses."""
    assert _split(10.0, 100.0, 0.1) == (100.0, "base", False)
    assert _split(10.0, 100.0, 0.1, booked=False) == (100.0, "base", False)  # booked before a restart: the ledger's
    assert _split(100.0, 50.0, 2.0) == (50.0, "base", False)
    assert _split(10.0, 100.0, 0.1, bar=97.0) == (97.0, "minute_bar", False)  # an old bar still counts when lower
    assert _split(98.0, 100.0, 0.1) == (98.0, "broker", True)  # adjusted: the broker's price is used again
    assert _split(80.0, 100.0, 0.1) == (80.0, "broker", True)  # a real fall on that day is seen
    # a fall is never the unadjusted price of a forward split: the stop must see it
    falls = ((25.0, 50.0, 2.0), (34.0, 50.0, 2.0), (60.0, 100.0, 1.05))
    assert [_split(b, m, r)[0] for b, m, r in falls] == [25.0, 34.0, 60.0]
    assert _split(10.0, 100.0, 0.1, booked=False, on="2026-12-01")[0] == 10.0  # an old split explains nothing


@pytest.mark.parametrize(("broker", "want"), [(50.0, 50.0), (10.1, 10.1), (66.0, 66.0), (200.0, 100.0), (980.0, 100.0)])
def test_a_split_like_price_with_no_split_booked_is_not_fresh_and_still_shows_a_loss(broker, want):
    px, _, fresh = _split(broker, 100.0)
    assert (px, fresh) == (want, False)
    assert _split(75.0, 100.0) == (75.0, "broker", True)


def _big(tmp_path, monkeypatch):
    """200 shares of B: well over 10% of the equity."""
    a = DailyAccount(tmp_path, monkeypatch)
    _book_b(a, qty=200)
    a.ticks(a.open1, 30, 40)
    f = Feed(a)
    assert 200 * f._close("B") > 0.12 * a.eng.day.start_equity
    return a, f


def _loss_pct(a):
    return 100 * (1 - a.eng.equity_now()[0] / a.eng.day.start_equity)


def _halts(a):
    return [h for h in a.store.tables.get("halt", []) if h["kind"] == "daily_stop"]


def test_with_the_bars_down_a_fall_the_broker_shows_fires_the_daily_stop(tmp_path, monkeypatch):
    a, f = _big(tmp_path, monkeypatch)
    a.eng.daily_loss_cap = lambda: 1.0
    f.freeze()
    held = 200 * f._close("B") / a.eng.day.start_equity
    f.broker = 1 - 0.02 / held  # the book is 2% of equity down, the stop is 1%
    a.ticks(a.open1, 40, 50)
    assert not _halts(a) and a.eng.entry_reason() is None  # the bar is not dead yet
    a.ticks(a.open1, 50, 40 + int(MD_BAR_DEAD_MIN) + 2)
    assert len(_halts(a)) == 1 and 1.0 < _loss_pct(a) < 4.0
    assert a.eng.entry_reason() == ("daily_stop", "daily stop") and "B" in a.broker.pos  # nothing is sold
    assert not _events(a, "multi_day_book_unchecked")  # the broker prices it: not blind
    row = a.store.tables["ledger"][-1]["multi_day"]["positions"][0]
    assert row["mark_from"] == "broker"  # the minute row says which price it is


def test_no_fresh_price_for_a_real_part_of_the_book_holds_buys_until_one_is_read(tmp_path, monkeypatch):
    a, f = _big(tmp_path, monkeypatch)
    f.freeze()
    f.broker = None
    a.ticks(a.open1, 40, 50)
    assert a.eng.entry_reason() is None
    a.ticks(a.open1, 50, 60)
    code, why = a.eng.entry_reason()
    assert code == "positions_unread" and "no fresh price for B" in why  # buys only: a reducing_only hold
    assert a.eng.trading_state().state == "reducing_only"
    (e,) = _events(a, "multi_day_book_unchecked")  # one a day
    assert e["symbols"] == ["B"] and "sales go on" in e["action"]
    f.broker = 1.0
    a.ticks(a.open1, 60, 62)
    assert a.eng.entry_reason() is None and len(_events(a, "multi_day_book_unchecked")) == 1


@pytest.mark.parametrize(("share", "eq", "held"), [(0.099, 1e5, False), (0.10, 1e5, True), (0.01, math.nan, True)])
def test_the_part_of_the_book_that_holds(share, eq, held):
    sent = []
    sleeves = {("m", "A"): NS(qty=share * 1000, mark=100.0, avg_cost=90.0)}
    e = NS(_md_sleeves=lambda: sleeves, _md_live=lambda s, base, now: (base, "base", None, False), _md_blind=None,
           _md_blind_said=None, _rid=lambda: 1, now=lambda: NOW, store=NS(event=lambda *x: sent.append(x)))
    for _ in range(2):
        Engine._md_blind_check(e, eq)
        assert (e._md_blind is not None) is held
    assert len(sent) == int(held)


def test_one_time_for_every_price_of_a_tick(tmp_path, monkeypatch):
    """The clock runs while a tick computes. A bar 15 minutes old at its start was a price for the equity and none for
    the book's P&L beside it: the run's own equity (equity less the book) then moved by the difference."""
    a, f = _big(tmp_path, monkeypatch)
    f.freeze()
    f.broker = 0.9
    a.eng._reconciled()  # nothing pending
    a.eng._bpos = a.broker.positions()
    t0 = f.frozen + timedelta(minutes=MD_BAR_DEAD_MIN)
    a.eng._bpos_ts = t0
    clock = iter(t0 + timedelta(seconds=n) for n in range(10_000))
    monkeypatch.setattr(a.eng, "now", lambda: next(clock))
    seen, live = set(), a.eng._md_live

    def spy(sym, base, now=None):
        got = live(sym, base, now)
        seen.add((now, got[1]))
        return got

    monkeypatch.setattr(a.eng, "_md_live", spy)
    a.eng._book_end_check = lambda *x, **k: None
    now = a.eng.now()
    eq, _ = a.eng.equity_now(now)
    a.eng._risk_halts(50, eq, now)
    a.eng._ledger(eq, now)
    assert seen == {(t0, "minute_bar")}
