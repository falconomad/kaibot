"""A synthetic daily store for the COMMITTED point-in-time universe (audit 3, Stage 10C: #843-#847).

The Mac's store cannot be seen from a test, and the committed fixture store holds 30 invented stocks. The universe
tickets need the real membership (714 companies, 500 current members, the 288 of the universe file) read by the real
loaders, so this module writes one small bar file per store key, in the layout and schema of `ingest/daily_bars`
(what scripts/fetch_daily.py writes), with invented prices. Offline; nothing here is market data.

    keys = store_keys_as_fetched()                 # what the fetch of 12 Nov 2026 wrote, by the committed membership
    build_store(tmp_path, keys, last=LAST)         # tmp_path/daily/bars/symbol=<KEY>.parquet for every key
    build_store(tmp_path, {"BK": date(2026, 5, 20)}, last=LAST)   # a key whose series stopped earlier
"""

from __future__ import annotations

import zlib
from collections.abc import Iterable, Mapping
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np
import pyarrow as pa
import yaml

from kaibot.ingest import daily_bars as db
from kaibot.ingest import nyse_sessions
from kaibot.ingest import sp500_pit as pit

ROOT = Path(__file__).resolve().parents[2]
UNIVERSE = ROOT / "config" / "universe_history.yaml"
LAST = date(2026, 11, 27)  # the last complete session before the audit's Monday (a Friday)
NOW = datetime(2026, 11, 28, 3, 0, tzinfo=UTC)  # 22:00 ET that Friday: its bars are available
SESSIONS = 450  # a little more than the live loader's 600-day look-back holds (about 415 sessions)


def plain_keys(universe_file: Path = UNIVERSE) -> list[str]:
    """The keys a fetch asks under today's ticker: the universe file's stocks, its sector ETFs and the market."""
    cfg = yaml.safe_load(Path(universe_file).read_text())
    return [*(str(s) for syms in cfg["sectors"].values() for s in syms), *cfg["sectors"], cfg["market"]]


def store_keys_as_fetched(m: pit.Membership | None = None, universe_file: Path = UNIVERSE) -> list[str]:
    """Every key the Mac's store got from `./scripts/fetch_daily.sh` with the membership `m` (default: the committed
    one, as of STORE_DAY): the plain keys plus one SYMBOL@ASOF key per line of former_members.csv."""
    m = m or pit.Membership.load(universe=universe_file, today=pit.STORE_DAY)
    return sorted({*plain_keys(universe_file), *(f"{s}@{d.isoformat()}" for s, d in m.former_members())})


def _table(key: str, days: list[date]) -> pa.Table:
    seed = zlib.crc32(key.encode())
    rng = np.random.default_rng(seed)
    c = np.round((20.0 + seed % 180) * np.exp(np.cumsum(rng.normal(0.0003, 0.01, len(days)))), 2)
    o = np.round(np.concatenate([c[:1], c[:-1]]), 2)
    ts = [datetime.combine(d, db.COMPLETE_AT, db.ET).astimezone(UTC) for d in days]
    return pa.table({
        "date": pa.array(days, pa.date32()), "o": o, "h": np.round(np.maximum(o, c) * 1.01, 2),
        "l": np.round(np.minimum(o, c) * 0.99, 2), "c": c, "v": np.full(len(days), 5_000_000.0),
        "n": pa.array(np.full(len(days), 1000), pa.int64()), "vw": np.round((o + c) / 2, 2),
        "available_ts": pa.array(ts, pa.timestamp("s", tz="UTC"))}, schema=db.BARS_SCHEMA)


def build_store(root: Path, keys: Iterable[str] | Mapping[str, date | None], last: date = LAST,
                sessions: int = SESSIONS) -> Path:
    """Write `<root>/daily/bars/symbol=<KEY>.parquet` for every key: `sessions` NYSE sessions ending `last`, or
    ending on the key's own date when `keys` is a mapping with one (a series that stopped; None: `last`). Existing
    files of other keys are left alone, so a second call adds or replaces keys. Returns the store (`<root>/daily`)."""
    store = Path(root) / "daily"
    ends = dict(keys) if isinstance(keys, Mapping) else dict.fromkeys(keys)
    cal = nyse_sessions.sessions(last - timedelta(days=sessions * 2), last)
    for key, end in ends.items():
        days = [d for d in cal if d <= (end or last)][-sessions:]
        req = db.parse_key(key)
        meta = {"schema": db.SCHEMA_VERSION, "key": key, "symbol": req.symbol,
                "asof": req.asof.isoformat() if req.asof else None, "start": db.START.isoformat(),  # as the fetch asks
                "through": last.isoformat(), "first": days[0].isoformat(), "last": days[-1].isoformat(),
                "rows": len(days), "fetched_at": NOW.isoformat(timespec="seconds"), "feed": "sip",
                "reference": "none", "adjustment": "raw"}
        db.write_table(_table(key, days), db.bars_path(store, key), meta)
    if not db.actions_path(store).exists():  # no split, no dividend: an empty table (the reader needs the file)
        db.write_table(db.ACTIONS_SCHEMA.empty_table(), db.actions_path(store), {"rows": 0})
    return store
