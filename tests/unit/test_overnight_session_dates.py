"""23/5 overnight trading (hardening loop, 7 Dec 2026, item 1): from Sun 6 Dec 2026 21:00 ET the SIP publishes the
overnight session (Nasdaq, NYSE Arca, Cboe EDGX, MEMX, 24X; Sunday to Thursday 21:00-04:00 ET). A daily bar dated
on a day without a regular session (a Sunday evening's prints, a holiday's evening) is not a session's bar: the
daily store, the official closes and the previous close never take one. Bars before 6 Dec 2026 are kept as stored.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

import pandas as pd

from kaibot.engine.official_close import DailyCloses, last_close_before
from kaibot.ingest import daily_bars as db
from kaibot.ingest.nyse_sessions import OVERNIGHT_START, not_a_session_bar


def _bar(day: str, c: float) -> dict:
    t = pd.Timestamp(f"{day} 00:00", tz="America/New_York").tz_convert("UTC")
    return {"t": t.isoformat().replace("+00:00", "Z"), "o": c, "h": c, "l": c, "c": c, "v": 1000.0, "n": 10,
            "vw": c}


def test_which_dates_are_left_out():
    assert date(2026, 12, 6) == OVERNIGHT_START
    assert not_a_session_bar(date(2026, 12, 6))  # the first Sunday of the overnight session
    assert not_a_session_bar(date(2026, 12, 13))
    assert not_a_session_bar(date(2026, 12, 25))  # Christmas Day (a Friday)
    assert not_a_session_bar(date(2027, 1, 1))
    assert not not_a_session_bar(date(2026, 12, 7))
    assert not not_a_session_bar(date(2026, 12, 24))  # a 13:00 close is a session
    assert not not_a_session_bar(date(2026, 11, 29))  # a Sunday before 23/5: the stored history is not touched


def test_the_store_keeps_sessions_only():
    rows = [_bar("2026-12-04", 728.08), _bar("2026-12-06", 726.0), _bar("2026-12-07", 730.0)]
    t = db.bars_table(rows, through=date(2026, 12, 7))
    assert [str(d) for d in t.column("date").to_pylist()] == ["2026-12-04", "2026-12-07"]
    assert t.column("c").to_pylist() == [728.08, 730.0]


def _frame(rows: list[dict]) -> pd.DataFrame:
    return pd.DataFrame({"ts": pd.to_datetime([r["t"] for r in rows], utc=True), "o": [r["o"] for r in rows],
                         "h": [r["h"] for r in rows], "l": [r["l"] for r in rows], "c": [r["c"] for r in rows],
                         "v": [r["v"] for r in rows], "vw": [r["vw"] for r in rows]})


def test_the_previous_close_is_fridays_not_a_sunday_bar():
    daily = _frame([_bar("2026-12-03", 739.18), _bar("2026-12-04", 728.08), _bar("2026-12-06", 726.0)])
    monday_open = datetime(2026, 12, 7, 14, 30, tzinfo=UTC)
    assert last_close_before(daily, monday_open) == 728.08


class _Data:
    def __init__(self, frame):
        self.frame = frame

    def bars(self, symbols, start, end, feed, timeframe, adjustment):
        return {"SPY": self.frame}


def test_official_closes_have_no_sunday():
    daily = _frame([_bar("2026-12-04", 728.08), _bar("2026-12-06", 726.0), _bar("2026-12-07", 730.0)])
    got = DailyCloses(_Data(daily))(["SPY"], date(2026, 12, 4), date(2026, 12, 7),
                                    datetime(2026, 12, 8, 3, 0, tzinfo=UTC))["SPY"]
    assert got == {date(2026, 12, 4): 728.08, date(2026, 12, 7): 730.0}
