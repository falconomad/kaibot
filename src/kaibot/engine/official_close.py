"""The official close of a session (third audit, findings W-1 and W-5).

What the books call a session's close must be the price the exchange closed at. Until this module the engine booked
the last minute bar it held when the market closed: the IEX bar of 15:58 on a regular day (12:58 on a 13:00 close),
and, with the retired intraday market, a reference from the evening before that was an after-hours print. The day's
`daily_result.spy_ret` and the marks of `ledger_day` / `ledger_position` were built on those, so "SPY, same start"
on the dashboard drifted from the index by the last minutes and the closing auction of every session (2.3 points in
nine sessions), and every position's profit differed from the broker's.

The source is the session's daily bar, the same one the daily store keeps (`ingest/daily_bars.py`): Alpaca
`GET /v2/stocks/bars`, `timeframe=1Day`, `feed=sip`, `adjustment=raw`. Its close is the closing print of the regular
session; extended-hours trades add to its volume and never to its close (docs/ops/daily_bars.md, "Alpaca
parameters"). A 13:00 close has the same bar: its close is the 13:00 print. The market fund's return of a session is
its close over the close before it, with the fund's dividend counted on its ex-date (`spy_part`): the pot counts the
dividends it receives, so its benchmark does too.

When it can be read. The free plan serves SIP data that is at least 15 minutes old, so the bar of a session is asked
for `DELAY` after that session's close and never before: a daily bar read while the session runs is a bar in the
making, whose "close" is the last trade so far. `DELAY` is longer than the 16 minutes the plan needs, so that a
closing auction that prints late is inside the window the request ends at.

What the engine does with it (`engine/bookkeeping.Bookkeeping._official_closes`, each tick with the market closed):
the session is closed at once on the marks it has, which are provisional; once the daily bars are in, one
`official_close` journal entry marks the session again (engine/ledger.py), the rows of `daily_result`, `ledger_day`
and `ledger_position` follow, and one `official_close` event keeps the old and the new figures. A close booked on
the session's own evening is read a second time once the bar is complete (`FINAL_AT`, the daily store's 20:15): the
second read confirms it, or corrects it with another entry and event. Nothing here is ever a minute bar: the source
returns daily bars only, and a session without its bar stays provisional.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pandas as pd

from kaibot.engine.dividends import CA_PATH, parse_cash_dividends
from kaibot.ingest.nyse_sessions import not_a_session_bar

ET = ZoneInfo("America/New_York")
SOURCE = "alpaca 1Day bars, feed sip, adjustment raw"
SIP_DELAY = timedelta(minutes=16)  # the free plan: SIP data at least 15 minutes old (engine/alpaca.sip_safe_end)
DELAY = timedelta(minutes=30)  # after a session's close, before its daily bar is read as final
LOOKBACK_DAYS = 10  # calendar days read before the first session asked for: the session before it is in there
RETRY = timedelta(minutes=5)  # after a read that failed or did not have the bar yet
DIVIDEND_AHEAD_DAYS = 120  # an ex-date's dividend is filed under its pay date (ingest/daily_bars.CA_FUTURE_DAYS)
# New York time of the session's evening from which its daily bar is complete: ingest/daily_bars.COMPLETE_AT, the
# time the daily store stamps a bar as known (a test holds the two equal; the engine imports nothing of the store)
FINAL_AT = time(20, 15)

# (symbols, first session, last session, now) -> {symbol: {session: official close}}, with the sessions of the
# LOOKBACK_DAYS before `first` (the close a return is measured from). Raises when the read fails.
Closes = Callable[[Sequence[str], date, date, datetime], Mapping[str, Mapping[date, float]]]


def session_of(ts) -> date:
    """The session of a daily bar. Alpaca stamps it with midnight in New York (04:00 or 05:00 UTC); a bar built
    from stored minute bars (replay/history.HistoricalData) carries its first minute. Both are that day in New York."""
    t = ts if isinstance(ts, datetime) else ts.to_pydatetime()
    return t.astimezone(ET).date()


def last_close_before(daily: pd.DataFrame | None, open_utc: datetime) -> float | None:
    """The close of the last daily bar of a session before the one that opens at `open_utc` (None: there is none).
    What a session's provisional return is measured from (engine/book_market.py, engine/market.py). A bar of the
    session itself, still in the making when the engine starts after the open, is never the previous close."""
    if daily is None or not len(daily):
        return None
    day = open_utc.astimezone(ET).date()
    closes = [float(c) for ts, c in zip(daily["ts"], daily["c"], strict=True)
              if session_of(ts) < day and not not_a_session_bar(session_of(ts))]  # 23/5: never a Sunday's bar
    return closes[-1] if closes else None


def due(close_utc: datetime, now: datetime) -> bool:
    """May the daily bar of the session that closed at `close_utc` be read for its close now?"""
    return now >= close_utc + DELAY


def final(session: date, now: datetime) -> bool:
    """Is `session`'s daily bar complete now (FINAL_AT that evening, the daily store's own rule)? A close booked
    from an earlier read is read once more after it."""
    return now >= datetime.combine(session, FINAL_AT, ET)


class DailyCloses:
    """`Closes` over a market-data client with `bars(symbols, start, end, feed=, timeframe=, adjustment=)`
    (engine/alpaca.AlpacaData; in a simulation replay/history.HistoricalData). One request for all symbols and
    sessions. The request ends at the last session's midnight or 16 minutes ago, whichever is earlier, so the free
    plan answers it; whether a session's bar is final by then is the caller's question (`due`)."""

    def __init__(self, data) -> None:
        self.data = data

    def __call__(self, symbols: Sequence[str], first: date, last: date, now: datetime) -> dict[str, dict[date, float]]:
        start = datetime.combine(first - timedelta(days=LOOKBACK_DAYS), time(0), ET)
        end = min(now - SIP_DELAY, datetime.combine(last + timedelta(days=1), time(0), ET) - timedelta(seconds=1))
        got = self.data.bars(sorted(set(symbols)), start, end, feed="sip", timeframe="1Day", adjustment="raw")
        out: dict[str, dict[date, float]] = {}
        for s, df in (got or {}).items():
            if df is None or not len(df):
                continue
            days: dict[date, float] = {}
            for ts, c in zip(df["ts"], df["c"], strict=True):
                d, px = session_of(ts), float(c)
                if d <= last and math.isfinite(px) and px > 0 and not not_a_session_bar(d):  # 23/5: sessions only
                    days[d] = px
            if days:
                out[str(s)] = days
        return out

    def dividends(self, symbol: str, first: date, last: date) -> dict[date, float]:
        """The cash dividends per share of `symbol` with an ex-date in [first, last], by ex-date (regular and special
        together), from Alpaca's corporate actions (`GET /v1/corporate-actions`, the daily store's source). Alpaca
        files a dividend under the day it processes it, which is its pay date, weeks after the ex-date, and filters
        `start` / `end` on that day: so the request runs DIVIDEND_AHEAD_DAYS past `last`, and the ex-date is read
        from each row. An announced dividend is listed before it is paid. A client without that endpoint (a
        simulation's stored bars) has no dividends. Raises when the read fails."""
        get = getattr(self.data, "get", None) or getattr(self.data, "_d", None)
        if get is None:
            return {}
        payload = get(CA_PATH, {"symbols": symbol, "types": "cash_dividend", "start": str(first),
                                "end": str(last + timedelta(days=DIVIDEND_AHEAD_DAYS)), "limit": 1000})
        out: dict[date, float] = {}
        for d in parse_cash_dividends(payload):
            ex = date.fromisoformat(d.ex_date)
            if d.symbol == symbol.upper() and first <= ex <= last:
                out[ex] = out.get(ex, 0.0) + d.per_share
        return out


def previous(days: Mapping[date, float], session: date) -> date | None:
    """The last session before `session` that has a bar (its close is what the session's return is measured from)."""
    return max((d for d in days if d < session), default=None)


def base_of(days: Mapping[date, float], session: date, since: date | None = None) -> date | None:
    """The session whose close `session`'s return is measured from: `since`, the run's previous booked session,
    when it is given; else the last session before it that has a bar (the run's first session). None when that
    close is not among `days` (the read did not reach back to it: asked again later, never measured from another)."""
    if since is not None:
        return since if since < session and since in days else None
    return previous(days, session)


def booked_before(sessions) -> dict[str, str | None]:
    """{session: the run's booked session before it, or None for its first}, over the run's booked sessions
    (`daily_result` rows and ledger closes, as "YYYY-MM-DD")."""
    order = sorted({str(s) for s in sessions})
    return {s: (order[i - 1] if i else None) for i, s in enumerate(order)}


def dividends_between(paid: Mapping[date, float], base: date, session: date) -> float:
    """The fund's dividends with an ex-date after `base` and up to `session`: one session's own on a regular day,
    and every ex-date of the sessions the run did not book (the engine was down) when the return spans them."""
    return sum(float(v) for d, v in paid.items() if base < d <= session)


def spy_part(symbol: str, days: Mapping[date, float], session: date, dividend: float = 0.0,
             since: date | None = None) -> dict | None:
    """The market fund's official return of `session`: {symbol, close, prev_session, prev_close, ret}, and
    `dividend` on its ex-date. None without the session's bar or the one it is measured from (the daily bars are
    not in: asked again later).

    The return is close over previous close on raw closes, and on an ex-date the dividend counts with the close:
    (close + dividend) / previous close - 1, the daily store's total return of a session (docs/ops/daily_bars.md).
    The pot it is compared with counts the dividends it receives; a price-only return would show the fund's
    ex-date as a fall (0.25 points for SPY's quarterly dividend).

    `since` (#879): the run's previous booked session. A session the run did not book (the engine was down all
    day, as on 2 Dec 2026) has no `daily_result` row, so the dashboard, which compounds the rows, would leave its
    move out; the pot's own close-to-close does not. So the return of the next booked session is measured from
    the previous BOOKED close, and the rows compound to last close over first. `dividend` is then every dividend
    with an ex-date in between (`dividends_between`)."""
    prev = base_of(days, session, since)
    if session not in days or prev is None:
        return None
    close, base, div = float(days[session]), float(days[prev]), float(dividend or 0.0)
    out = {"symbol": symbol, "close": close, "prev_session": str(prev), "prev_close": base,
           "ret": (close + div) / base - 1}
    if div:
        out["dividend"] = div
    return out


def provisional(day_sessions, close_sessions, entries) -> list[str]:
    """The sessions whose booked close is still provisional: a `daily_result` row or a ledger close without an
    `official_close` entry, oldest first."""
    return sorted(({str(s) for s in day_sessions} | {str(s) for s in close_sessions}) - {str(s) for s in entries})


def entry(run_id, session: str, spy: dict, positions: Sequence[Mapping], got: Mapping[str, Mapping[date, float]],
          booked_ret: float | None, now: datetime, before: Mapping | None = None) -> tuple[dict, bool]:
    """The `official_close` journal entry of one session, and whether it changes a figure.

    `spy`: `spy_part` of the session. `positions`: the positions of the session's ledger close (strategy, symbol,
    qty, mark). `got`: the official closes read. `booked_ret`: the day's `daily_result.spy_ret` as booked.
    `before`: the session's entry so far, when this is the second read (the complete bar): then only a mark that
    differs is booked, and a read that confirms every figure says `confirmed`.

    The entry keeps what it replaces (`was`: each mark, the day's SPY return) and by how much the close's equity
    moves (`moved`, dollars), so the correction can be read back from the journal alone. A position without a
    daily bar (the stock did not trade) keeps its mark and is named (`unpriced`). `final`: read from the complete
    bar (`FINAL_AT`); an entry that is not is read once more."""
    day = date.fromisoformat(session)
    prices: dict[str, float] = {}
    was: dict[str, float] = {}
    unpriced, moved = [], 0.0
    for p in positions:
        px = (got.get(p["symbol"]) or {}).get(day)
        if px is None:
            unpriced.append(str(p["symbol"]))
            continue
        px, mark = float(px), float(p["mark"])
        if before is not None and abs(px - mark) <= 1e-9:
            continue
        k = f"{p['strategy']}|{p['symbol']}"  # engine/ledger.price_key
        prices[k], was[k] = px, mark
        moved += float(p["qty"]) * (px - mark)
    old = (before.get("spy") or {}).get("ret") if before is not None else booked_ret
    same = before is not None and not prices and old is not None and abs(float(old) - spy["ret"]) <= 1e-12
    body = {"run_id": run_id, "session": session, "prices": prices, "was": was, "moved": round(moved, 2),
            "spy": {**spy, "was": None if old is None else float(old)},
            "source": SOURCE, "ts": now, "final": final(day, now)}
    if unpriced:
        body["unpriced"] = sorted(set(unpriced))
    if same:
        body["confirmed"] = True
    return body, not same


def same_start(amount: float, rets: Sequence[float | None]) -> float:
    """What `amount` in the market fund is worth after these sessions, compounded one session at a time: the
    dashboard's "SPY, same start" (apps/web/src/lib/book.ts mtmCurve; a session without a return counts as 0)."""
    v = float(amount)
    for r in rets:
        v *= 1 + (float(r) if r is not None else 0.0)
    return v
