"""Audit 6, R6-5 (#1563): the book line could not fire on a NaN.

Every comparison with NaN is False: with a NaN price in the book, the book's equity was NaN, the fixed line read "not
ended", a journalled first breach was cleared (`md_book_breach_clear`) and the heartbeat showed a NaN drawdown.
`_md_price` and `_book_pnl_checked` tested prices with `if px:`, which a NaN passes; the run's intraday end took
the NaN into `max(peak, eq)` too. Now a non-finite price is no price (the holding stands at its last close mark and
is named), a non-finite book equity is measured at the close marks with an alarm, and a NaN never reaches a peak."""

from __future__ import annotations

import math

from test_m9_book_end import _events, _held, _kinds


def test_r6_5_a_nan_bar_and_a_nan_broker_price_are_no_price(tmp_path, monkeypatch):
    a, f = _held(tmp_path, monkeypatch)
    f.bar = f.broker = math.nan
    a.ticks(a.open1, 40, 43)
    line = a.eng.book_line
    assert math.isfinite(line["equity"]) and math.isfinite(line["drawdown_pct"])
    assert line["unconfirmed"] == ["B"]  # measured at its last close mark, and named
    assert a.eng._md_price("B") is None
    assert math.isfinite(a.eng._book_pnl())
    assert math.isfinite(a.eng.peak)


def test_r6_5_a_nan_reading_does_not_clear_a_journalled_breach(tmp_path, monkeypatch):
    a, f = _held(tmp_path, monkeypatch)
    f.bar = f.broker = 0.5  # a real fall: the first breach
    a.ticks(a.open1, 40, 41)
    assert len(_kinds(a.eng, "md_book_breach")) == 1
    nan = (math.nan, [])
    monkeypatch.setattr(a.eng, "_book_pnl_checked", lambda at_mark=(): nan)
    monkeypatch.setattr(a.eng, "_book_pnl", lambda live=True, now=None: math.nan)
    a.ticks(a.open1, 41, 42)
    assert not _kinds(a.eng, "md_book_breach_clear")  # before: cleared, the fall started over
    assert any("not a number" in e["why"] for e in _events(a, "multi_day_book_unchecked"))
    assert math.isfinite(a.eng.peak)
    monkeypatch.undo()
    f.bar = f.broker = 0.5
    a.ticks(a.open1, 42, 44)
    assert _kinds(a.eng, "md_book_end")  # the breach still confirms at the next readable check


def test_r6_5_a_nan_book_equity_at_live_prices_is_measured_at_the_close_marks(tmp_path, monkeypatch):
    a, f = _held(tmp_path, monkeypatch)
    monkeypatch.setattr(a.eng, "_book_pnl_checked", lambda at_mark=(): (math.nan, []))
    a.ticks(a.open1, 40, 42)
    line = a.eng.book_line
    assert math.isfinite(line["equity"]) and math.isfinite(line["drawdown_pct"])
    assert any("last close marks" in e["why"] for e in _events(a, "multi_day_book_unchecked"))


def test_t8_9_a_nan_peak_in_an_old_journal_is_replaced_by_the_highest_finite_one(tmp_path, monkeypatch):
    """Audit 8, T8-9: the third layer. A journal from before the fix can hold a NaN peak; every fall from it reads
    "not ended". The line stands on the highest finite peak journalled for the run instead, and still fires."""
    a, f = _held(tmp_path, monkeypatch)
    rid, ts = a.rid, a.clock().isoformat()
    top = max(float(b["peak"]) for b in _kinds(a.eng, "md_book_peak"))
    for peak in (top + 500.0, top + 200.0, math.nan):
        a.eng.journal.append("md_book_peak", {"run_id": rid, "peak": peak, "ts": ts})
    assert math.isnan(a.eng._book_peak(rid)) and a.eng._book_peak_finite(rid) == top + 500.0
    a.ticks(a.open1, 40, 41)
    assert a.eng.book_line["peak"] == round(top + 500.0, 2) and math.isfinite(a.eng.book_line["drawdown_pct"])
    f.bar = f.broker = 0.5
    a.ticks(a.open1, 41, 43)
    assert _kinds(a.eng, "md_book_end")
