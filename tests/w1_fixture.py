"""Recorded figures of the third audit's findings W-1 and W-5, and the market-data fake the tests of the fix share.

`SPY_CLOSES`: Alpaca's SIP daily bars of SPY (GET /v2/stocks/bars, 1Day, raw), 13 to 27 Nov 2026, read on 29 Nov
2026. `ENGINE_ROWS`: the `daily_result.spy_ret` values of the live paper run as the audit read them from production
(percent, four decimals; research notes "dashboard_product.md", W-1). `NOV_27_MINUTES`: the SIP minute bars of SPY
around the 13:00 close of Fri 27 Nov 2026 (start, UTC -> close): the last minutes of the session, then after-hours
prints. None of them closed at the day's official close.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pandas as pd

from kaibot.replay.history import HistoricalData

NY = ZoneInfo("America/New_York")
START_CASH = 95_000.0  # the run's pot, started on 16 Nov 2026
POT_27_NOV = 95_208.75  # the pot the dashboard showed after the 27 Nov close

SPY_CLOSES = {"2026-11-13": 754.37, "2026-11-16": 739.95, "2026-11-17": 732.44, "2026-11-18": 730.20,
              "2026-11-19": 715.87, "2026-11-20": 689.81, "2026-11-23": 722.29, "2026-11-24": 718.78,
              "2026-11-25": 716.70, "2026-11-27": 728.32}
SESSIONS = sorted(SPY_CLOSES)[1:]  # the nine sessions of the run (26 Nov: Thanksgiving)
ENGINE_ROWS = {"2026-11-16": -1.3967, "2026-11-17": -1.2294, "2026-11-18": -0.9749, "2026-11-19": -2.6762,
               "2026-11-20": -3.7854, "2026-11-23": 3.5943, "2026-11-24": -0.5552, "2026-11-25": -0.1052,
               "2026-11-27": 1.4427}
OFFICIAL_PCT = {"2026-11-16": -1.9115, "2026-11-17": -1.0149, "2026-11-18": -0.3058, "2026-11-19": -1.9625,
                "2026-11-20": -3.6403, "2026-11-23": 4.7085, "2026-11-24": -0.4860, "2026-11-25": -0.2894,
                "2026-11-27": 1.6213}
EARLY_CLOSES = {"2026-11-27": "13:00"}
# #879: SPY's official closes of the next week (Alpaca 1Day, sip, raw, read 5 Dec 2026). The engine was down all of
# Wed 2 Dec (engine_stop 1 Dec 21:36 UTC, back on 3 Dec), so the run has no row for it; the rows production held
# on 5 Dec (each measured from the market's previous close, 3 Dec from 2 Dec's 738.86) left 2 Dec's -0.0257% out.
SPY_DEC = {"2026-11-30": 732.92, "2026-12-01": 739.05, "2026-12-02": 738.86, "2026-12-03": 739.18,
           "2026-12-04": 728.08}
DEC_ROWS = {"2026-11-30": 0.006316, "2026-12-01": 0.008364, "2026-12-03": 0.000433, "2026-12-04": -0.015017}
NOV_27_MINUTES = {"17:55": 726.5453, "17:56": 726.91, "17:57": 727.31, "17:58": 726.98, "17:59": 728.72,
                  "18:00": 727.31, "18:01": 727.87, "18:02": 727.99, "18:03": 727.87, "18:04": 728.22,
                  "18:05": 728.47, "18:10": 727.72, "18:15": 728.21, "18:20": 728.15}
# SPY's cash dividends as Alpaca lists them (GET /v1/corporate-actions, read on 29 Nov 2026): filed under the day
# they are paid (`process_date`), six weeks after the ex-date. None has its ex-date between 13 and 27 Nov 2026.
SPY_DIVIDENDS = {"corporate_actions": {"cash_dividends": [
    {"cusip": "78462F103", "ex_date": "2026-06-18", "foreign": False, "payable_date": "2026-07-31",
     "process_date": "2026-07-31", "rate": 1.903516, "record_date": "2026-06-18", "special": False, "symbol": "SPY"},
    {"cusip": "78462F103", "ex_date": "2026-09-18", "foreign": False, "payable_date": "2026-10-30",
     "process_date": "2026-10-30", "rate": 1.888834, "record_date": "2026-09-18", "special": False, "symbol": "SPY"}]}}
# SPY's raw daily closes around the ex-date of 18 Sep 2026, and Alpaca's dividend-adjusted close of the day before
SPY_SEPT = {"2026-09-16": 754.05, "2026-09-17": 762.60, "2026-09-18": 761.69, "2026-09-21": 773.50}
SPY_17_SEPT_ADJUSTED = 760.71
AFTER_HOURS_20_NOV = 697.49  # SPY's last after-hours bar on Fri 20 Nov (19:45-20:00 New York); the close was 689.81
LAST_MINUTE_23_NOV = 722.56  # the last minute bar the engine held at Mon 23 Nov's close


def et(day: str, hhmm: str, seconds: int = 0) -> datetime:
    return datetime.combine(date.fromisoformat(day), time.fromisoformat(hhmm), NY).astimezone(UTC) + timedelta(
        seconds=seconds)


def minute_frame(day: str, closes: dict[str, float] | list[float], first: str = "09:30") -> pd.DataFrame:
    """Minute bars of one day: `closes` as a list (one bar a minute from `first`, New York time) or as
    {"HH:MM" UTC: close}."""
    if isinstance(closes, dict):
        ts = [pd.Timestamp(f"{day} {k}", tz=UTC) for k in closes]
        c = list(closes.values())
    else:
        t0 = pd.Timestamp(et(day, first))
        ts, c = [t0 + pd.Timedelta(minutes=k) for k in range(len(closes))], list(closes)
    return pd.DataFrame({"ts": pd.DatetimeIndex(ts), "o": c, "h": c, "l": c, "c": c, "v": 1e5, "vw": c})


class Feed(HistoricalData):
    """Minute bars from stored frames (what the engine reads each minute) and daily bars from a table of official
    closes, served the way Alpaca serves its daily bars: stamped with the session's midnight in New York, a bar
    for every session whose stamp lies in [start, end], and for a session that has not closed yet a bar in the
    making, whose close is the last trade so far. `asked` records every daily-bar request; `get` answers the
    corporate-actions endpoint with `actions`."""

    def __init__(self, frames, clock, daily: dict[str, dict[str, float]], closes: dict[str, str] | None = None):
        super().__init__(frames, clock)
        self.daily = daily  # symbol -> {session: official close}
        self.closes = dict(closes or {})  # session -> "HH:MM" New York (default 16:00)
        self.asked: list[dict] = []
        self.fail: Exception | None = None  # the next daily-bar read raises it
        self.actions: dict = {"corporate_actions": {}}  # what GET /v1/corporate-actions answers
        self.actions_asked: list[tuple[str, dict]] = []
        self.actions_fail: Exception | None = None

    def get(self, path: str, params: dict) -> dict:
        """Alpaca's market-data GET (the corporate actions: the fund's dividends)."""
        self.actions_asked.append((path, dict(params)))
        if self.actions_fail is not None:
            raise self.actions_fail
        return self.actions

    def bars(self, symbols, start, end, feed, timeframe="1Min", adjustment="split"):
        if timeframe != "1Day":
            return super().bars(symbols, start, end, feed, timeframe=timeframe, adjustment=adjustment)
        now = self.clock()
        self.asked.append({"symbols": list(symbols), "start": start, "end": end, "feed": feed,
                           "adjustment": adjustment, "at": now})
        if self.fail is not None:
            raise self.fail
        out = {}
        for s in symbols:
            rows = []
            for day, close in sorted(self.daily.get(s, {}).items()):
                stamp = et(day, "00:00")
                if not (start <= stamp <= end):
                    continue
                if now < et(day, self.closes.get(day, "16:00")):  # the session still runs: the bar so far
                    close = self.history.last_close(s, min(now, end), since=stamp) if s in self.frames else None
                    if close is None:
                        continue
                rows.append({"ts": pd.Timestamp(stamp), "o": close, "h": close, "l": close, "c": close, "v": 1e6,
                             "vw": close})
            out[s] = pd.DataFrame(rows, columns=["ts", "o", "h", "l", "c", "v", "vw"])
        return out
