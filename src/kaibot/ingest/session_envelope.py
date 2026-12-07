"""Do the daily store's bars still have the regular session's high and low? (23/5 overnight trading, 7 Dec 2026)

Since Sun 6 Dec 2026 21:00 ET the SIP publishes an overnight session (Nasdaq, NYSE Arca, Cboe EDGX, MEMX, 24X;
Sunday to Thursday 21:00-04:00 ET), and Alpaca's 1Min bars carry it. Alpaca's daily bar still takes its open, high,
low and close from the regular session (extended-hours prints are Form T and never set them; checked on 4 Dec 2026:
SPY's daily high 736.20 with a pre-market print of 737.44), which is what ten years of the store hold. Alpaca's 23/5
FAQ says it intends to release combined 24/5 historical bars. If the daily bar ever switches to them, its high and
low will come from prints outside the session: this check is the alarm.

For the store's last session, each key that is a ticker and has a bar that day is compared with Alpaca's SIP
minute bars of that session, raw, from 09:30 through the close's own minute (16:00, or 13:00 on an early close:
that minute holds the closing auction). A daily high above the minutes' highest high, or a daily low below their
lowest low, by more than `TOL_ABS` and `TOL_REL`, is a finding. A single key can have one for its own reasons (a
late-reported trade that set the day's high is stamped with its report time), so the verdict is FAIL when the
market fund (SPY) has a finding or at least `FAIL_SHARE` of the compared keys do: that is a change of basis, not a
print. Keys without minute bars that session are counted, never judged.

    check(api, root, session, close_hhmm) -> report dict (`verdict` OK | FAIL, `findings`, counts)

Read-only: GET /v2/stocks/bars (timeframe 1Min, feed sip, adjustment raw) under the shared `alpaca` budget, at
most 50 symbols a request, paged. Writes nothing; scripts/check_session_envelope.py prints and saves the report.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pyarrow.parquet as pq

from kaibot.broker.protocol import is_ticker
from kaibot.ingest import daily_bars as db

ET = ZoneInfo("America/New_York")
TOL_ABS, TOL_REL = 0.011, 1e-4  # a cent and a basis point: price grids and rounding
FAIL_SHARE = 0.05  # this share of the compared keys with a finding is a change of basis
MARKET = "SPY"
CHUNK = 50
MAX_PAGES = 200


@dataclass(frozen=True)
class Finding:
    key: str
    side: str  # high | low
    daily: float
    minutes: float

    def line(self) -> str:
        word = "above the session's highest" if self.side == "high" else "below the session's lowest"
        return f"{self.key}: daily {self.side} {self.daily:g} {word} minute {self.side} {self.minutes:g}"


def outside(daily_h: float, daily_l: float, min_h: float, min_l: float) -> list[str]:
    """Which of the daily bar's high and low lie outside the regular session's minute range (beyond tolerance)."""
    out = []
    if daily_h > min_h + max(TOL_ABS, TOL_REL * min_h):
        out.append("high")
    if daily_l < min_l - max(TOL_ABS, TOL_REL * min_l):
        out.append("low")
    return out


def session_window(session: date, close_hhmm: str) -> tuple[datetime, datetime]:
    """[09:30, the close's minute + 1) in UTC: the regular minutes and the closing auction's minute."""
    hh, mm = (int(x) for x in close_hhmm.split(":"))
    start = datetime.combine(session, time(9, 30), ET).astimezone(UTC)
    end = datetime.combine(session, time(hh, mm), ET).astimezone(UTC) + timedelta(minutes=1)
    return start, end


def minute_range(api, symbols: list[str], start: datetime, end: datetime) -> dict[str, tuple[float, float]]:
    """{symbol: (highest high, lowest low)} of the SIP minute bars in [start, end), raw."""
    out: dict[str, tuple[float, float]] = {}
    for i in range(0, len(symbols), CHUNK):
        chunk = symbols[i:i + CHUNK]
        params = {"symbols": ",".join(chunk), "timeframe": "1Min", "start": start.isoformat(),
                  "end": (end - timedelta(seconds=1)).isoformat(), "limit": 10000, "feed": "sip",
                  "adjustment": "raw"}
        token = None
        for _ in range(MAX_PAGES):
            d = api.get("/v2/stocks/bars", {**params, "page_token": token} if token else params) or {}
            for s, rows in (d.get("bars") or {}).items():
                for r in rows or ():
                    h, lo = float(r["h"]), float(r["l"])
                    if not (math.isfinite(h) and math.isfinite(lo)):
                        continue
                    a, b = out.get(s, (-math.inf, math.inf))
                    out[s] = (max(a, h), min(b, lo))
            token = d.get("next_page_token")
            if not token:
                break
        else:
            raise ValueError(f"the minute bars of {chunk[0]}... did not end after {MAX_PAGES} pages")
    return out


def stored_bars(root: Path, session: date, keys: Iterable[str]) -> dict[str, tuple[float, float]]:
    """{key: (high, low)} of the stored raw bar of `session`, for every given key that has one."""
    out = {}
    for k in keys:
        p = db.bars_path(root, k)
        if not p.exists():
            continue
        t = pq.read_table(p, columns=["date", "h", "l"]).to_pydict()
        for d, h, lo in zip(t["date"], t["h"], t["l"], strict=True):
            if d == session:
                out[k] = (float(h), float(lo))
    return out


def judge(daily: Mapping[str, tuple[float, float]], minutes: Mapping[str, tuple[float, float]],
          session: date) -> dict:
    findings: list[Finding] = []
    compared, no_minutes = 0, []
    for k in sorted(daily):
        sym = k.split("@", 1)[0]
        if sym not in minutes:
            no_minutes.append(k)
            continue
        compared += 1
        (h, lo), (mh, ml) = daily[k], minutes[sym]
        for side in outside(h, lo, mh, ml):
            findings.append(Finding(k, side, h if side == "high" else lo, mh if side == "high" else ml))
    keys_hit = sorted({f.key for f in findings})
    share = len(keys_hit) / compared if compared else 0.0
    market_hit = MARKET in keys_hit
    if not compared:
        verdict, why = "FAIL", "no key could be compared (no minute bars came back)"
    elif market_hit or share >= FAIL_SHARE:
        verdict = "FAIL"
        why = (f"{len(keys_hit)} of {compared} daily bars have a high or low outside the regular session"
               + (f" ({MARKET} among them)" if market_hit else "")
               + ": Alpaca's daily bar may now include extended-hours or overnight prints (24/5 bars)")
    else:
        verdict = "OK"
        why = (f"{compared} daily bars inside the regular session's minute range"
               + (f"; {len(keys_hit)} single key(s) outside, listed" if keys_hit else ""))
    return {"session": str(session), "verdict": verdict, "why": why, "compared": compared,
            "no_minutes": no_minutes, "keys_outside": keys_hit, "share": round(share, 4),
            "findings": [f.line() for f in findings]}


def check(api, root: Path, session: date, close_hhmm: str = "16:00", keys: Iterable[str] | None = None) -> dict:
    """The check for `session` over the store under `root` (<data>/daily): every key that is a ticker (a dated key
    SYMBOL@ASOF counts under its symbol only when that symbol is not also a key), or exactly `keys`."""
    names = list(keys) if keys is not None else db.store_keys(root)
    daily = stored_bars(root, session, names)
    by_symbol: dict[str, str] = {}
    for k in sorted(daily, key=lambda k: ("@" in k, k)):  # a plain ticker first, then a dated key of the same name
        sym = k.split("@", 1)[0]
        if is_ticker(sym) and sym not in by_symbol:
            by_symbol[sym] = k
    daily = {k: daily[k] for k in by_symbol.values()}
    start, end = session_window(session, close_hhmm)
    minutes = minute_range(api, sorted(by_symbol), start, end) if by_symbol else {}
    return judge(daily, minutes, session)
