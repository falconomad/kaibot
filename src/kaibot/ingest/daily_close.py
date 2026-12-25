"""#1375: the held stocks' daily closes and 100-day average for the stock sheet's price chart (#1354, charts design
#1331 section 4). DISPLAY ONLY: nothing here is read by the engine, the rule or any order.

The database held only the ledger's marks (a close for the sessions a run held the stock, at each day's raw price,
no average). This module turns the Mac's daily bar store into rows of `kaibot.daily_close` (migration 0076):

    symbol, session, close (split-adjusted as of `adjusted_as_of`), raw_close, sma100, adjusted_as_of

- `close` is the store's close adjusted for splits and stock dividends as of the last complete session, exactly as
  the rule sees prices (`DailyPanel.adjusted("split", source="auto")`, as the research replay does); no cash
  dividends (the signals ignore them, pre-registration item 1);
- `sma100` is the mean of the last 100 such closes ending at the session, the same window as
  `strategies.momentum.below_average` (null with fewer than 100 closes, or a missing one inside the window);
- every night the last ROWS sessions of each symbol are written again on the newest basis, so a split that goes ex
  moves `adjusted_as_of` of all of them at once (kb_price_history reads only the newest basis of a symbol).

The store names many index members TICKER@DATE (`daily_bars`), never the ledger or the chart: those know a stock by its
ticker. So a held ticker is looked up as the live view does (`sp500_pit.Membership`: the company it denotes on the last
session, then that company's key) and its rows are written under the ticker (R2-QUANT-5).

Point in time: only sessions up to the store's "fetch complete" marker (`fetch_complete.json`, written after the
night's full download and its checks); the store's daily bars are the session's own, fetched after 20:15 ET (SIP
long past its 15 minutes). No new source and no request: the store already holds these bars.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import numpy as np

from kaibot.ingest import daily_bars as db
from kaibot.ingest.daily_store import DailyStore
from kaibot.ingest.sp500_pit import Membership, store_last_bar
from kaibot.strategies.momentum import SMA_STOCK

TABLE = "daily_close"
TARGETS_FN = "daily_close_targets"  # migration 0076: the symbols any run holds or held, plus SPY (service_role)
MARKET = "SPY"
ROWS = 200  # sessions written per symbol each night: 90 shown, 100 for the first average, and a margin
LOOKBACK_DAYS = 480  # calendar days read from the store: ROWS + SMA_STOCK sessions with room for holidays


@dataclass(frozen=True)
class Result:
    through: date | None
    rows: list[dict]
    written: list[str]
    missing: list[str]  # symbols without a key in the store
    reason: str = ""


def complete_through(root: Path) -> date | None:
    """The last session the store's fetch-complete marker vouches for (None: no marker, or unreadable)."""
    doc = db.read_complete(root)
    try:
        return date.fromisoformat(doc["through"]) if doc else None
    except (KeyError, TypeError, ValueError):
        return None


def sma(c: np.ndarray, n: int = SMA_STOCK) -> np.ndarray:
    """Trailing n-session mean per row of a 1-d close series; NaN before n closes or with a NaN in the window
    (as `momentum.below_average`, which takes `c[-n:].mean()`)."""
    out = np.full(len(c), np.nan)
    for i in range(n - 1, len(c)):
        out[i] = c[i - n + 1:i + 1].mean()
    return out


def _r(x: float) -> float | None:
    return None if not np.isfinite(x) else round(float(x), 4)


def store_keys_of(root: Path, tickers: Iterable[str], through: date, ms: Membership | None = None) -> dict[str, str]:
    """ticker -> the store key its bars are under on `through`, for the tickers that have one. An index member's (also a
    former one's) is the key the live view reads; a file with just the ticker's name may be another company's (a
    ticker that was used before), so it is never taken in its place. Any other ticker (SPY) is its own key."""
    present = set(db.store_keys(root))
    ms = ms or Membership.load(store=root, today=through)
    last_bar, named = store_last_bar(root), ms.named_in(present)
    out: dict[str, str] = {}
    for t in tickers:
        c = ms.company_of(t, through)
        key = ms.choose_key(c, present, last_bar, through, named) if c in ms.spells else t if t in present else None
        if key is not None:
            out[t] = key
    return out


def build(root: Path, symbols: Iterable[str], rows: int = ROWS, through: date | None = None,
          ms: Membership | None = None) -> Result:
    """The rows to upsert for `symbols` (plain tickers; SPY always added), from the store under `root`. `ms`: the index
    membership (default: the committed one, as of `through`)."""
    root = Path(root)
    through = through or complete_through(root)
    if through is None:
        return Result(None, [], [], [], "the daily store has no fetch-complete marker yet (scripts/fetch_daily.sh)")
    want = sorted({s.strip().upper() for s in symbols if s and s.strip()} | {MARKET})
    keys = store_keys_of(root, want, through, ms)
    missing = [s for s in want if s not in keys]
    if not keys:
        return Result(through, [], [], missing, "none of the symbols has bars in the store")
    store = DailyStore(root)
    raw = store.panel(list(dict.fromkeys(keys.values())), start=through - timedelta(days=LOOKBACK_DAYS), end=through,
                      minute_share=None)
    adj = raw.adjusted("split", as_of=through, source="auto")
    as_of = str(adj.as_of)
    out: list[dict] = []
    written: list[str] = []
    for ticker, key in keys.items():
        j = raw.col(key)
        c, rc = adj.c[:, j], raw.c[:, j]
        avg = sma(c)
        have = np.flatnonzero(np.isfinite(c) & np.isfinite(rc))[-rows:]
        if not len(have):
            missing.append(ticker)
            continue
        written.append(ticker)
        out += [{"symbol": ticker, "session": str(adj.dates[i]), "close": _r(c[i]), "raw_close": _r(rc[i]),
                 "sma100": _r(avg[i]), "adjusted_as_of": as_of} for i in have]
    return Result(through, out, written, sorted(missing))


def write(store, rows: list[dict], chunk: int = 2000) -> int:
    """Upsert `rows` into kaibot.daily_close (service key) in chunks; returns the rows sent."""
    for k in range(0, len(rows), chunk):
        store.upsert(TABLE, rows[k:k + chunk], on_conflict="symbol,session")
    return len(rows)
