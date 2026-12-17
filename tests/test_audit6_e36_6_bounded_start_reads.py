"""#1543 (audit 6, E36-6): the two market-data reads of the session start (the ex-date dividends, the market fund's
previous close) go through the bounded client (6 s an attempt, 20 s in all), like every other read inside the loop.
Before, both used the plain client (30 s an attempt, five attempts, no deadline): a slow data API at 09:30 could keep
the engine silent for minutes, past the watchdog's 90 s. Written before the fix."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from kaibot.broker.alpaca import ORDER_DEADLINE_S, ORDER_TIMEOUT_S
from kaibot.engine import __main__ as entry
from kaibot.engine.alpaca import AlpacaData
from kaibot.engine.book_market import BookMarket
from kaibot.engine.dividends import ExDateDividends

ROOT = Path(__file__).resolve().parents[1]
OPEN = datetime(2026, 12, 17, 14, 30, tzinfo=UTC)


class Bars:
    def __init__(self, close=None, fail=False):
        self.calls, self.close, self.fail = [], close, fail

    def bars(self, symbols, start, end, feed, timeframe="1Min", **kw):
        self.calls.append((tuple(symbols), feed, timeframe))
        if self.fail:
            raise AssertionError("the plain (unbounded) client was asked")
        ts = pd.Timestamp("2026-12-16 05:00", tz="UTC")
        return {symbols[0]: pd.DataFrame({"ts": [ts], "o": [1.0], "h": [1.0], "l": [1.0], "c": [self.close],
                                          "v": [1.0], "vw": [1.0]})}


def test_e36_6_the_previous_close_is_read_through_the_bounded_client():
    plain, quick = Bars(fail=True), Bars(close=601.5)
    m = BookMarket(plain, ["A"], "SPY", minute_data=quick)
    m.prepare_day(OPEN.date(), OPEN)
    assert plain.calls == [] and quick.calls == [(("SPY",), "sip", "1Day")]
    assert m._spy_prev == 601.5


def test_e36_6_the_ex_dividends_reader_of_the_live_process_is_bounded():
    data = AlpacaData("k", "s")
    reader = entry.ex_dividends_reader(data)
    assert isinstance(reader, ExDateDividends)
    http = reader.get.__self__.http
    assert (http.timeout_s, http.deadline_s) == (ORDER_TIMEOUT_S, ORDER_DEADLINE_S)
    assert http.budget is data.http.budget and data.http.deadline_s is None  # a copy, same rate budget
    src = (ROOT / "src" / "kaibot" / "engine" / "__main__.py").read_text()
    assert "ex_dividends=ex_dividends_reader(data)" in src
    assert "ExDateDividends(data)" not in src
    assert "BookMarket(data, {*etf_of, *etf_of.values()}, cfg[\"market\"], minute_data=bounded_data(data))" in src
