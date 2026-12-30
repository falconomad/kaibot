"""Raw daily bars and corporate actions from Alpaca into a Parquet store (story S84, issue #124, audit E4).

Live data too (audit 3, D-18): the live engine reads the store every evening (engine/live_daily.StoreLoader, the
daily-data checks of ingest/entry_checks) and imports this module (engine/corp_guard).

Why: the minute history is split-adjusted as of the day it was downloaded and carries no dividends. Here the bars
are stored RAW (as traded) next to a table of corporate actions, and `kaibot.ingest.daily_store` adjusts at read
time as of a decision date: signals read adjusted prices, orders and costs read raw prices.

Layout under <data>/daily:
  bars/symbol=<KEY>.parquet      raw daily bars of one company from 2016, one row per session (schema: BARS_SCHEMA)
  bars/symbol=<KEY>.empty        asked, nothing usable came back (JSON says why) -> also listed in holes.csv
  ref_all/symbol=<KEY>.parquet   Alpaca's own `adjustment=all` close and volume as of the same fetch: used only to
                                 check the table (and as a fallback factor), never stored as prices
  corporate_actions.parquet      splits, stock dividends and cash dividends with ex-dates (schema: ACTIONS_SCHEMA);
                                 spin-offs and name changes are kept as information
  holes.csv                      every key Alpaca gave no usable bars for
  keys.csv                       the manifest (#846): every key the store names, one row each, in the order it was
                                 first written (MANIFEST_COLUMNS). The fetch rewrites it from the store's own files
                                 after every run; `sp500_pit.Membership` reads it. A key is never renamed in it
KEY is the ticker (today's company with that ticker) or TICKER@YYYY-MM-DD for a ticker requested as of a date
inside its life (`--symbols-file` with the header `symbol,asof_date`; the contract with story S83, #123).

Alpaca parameters (checked against docs.alpaca.markets on 12 Nov 2026; see docs/ops/daily_bars.md for what could
not be verified there):
  GET /v2/stocks/{symbol}/bars   timeframe=1Day, adjustment=raw (or all), feed=sip, limit=10000, start, end,
                                 asof=YYYY-MM-DD (only for --symbols-file lines), page_token
  GET /v1/corporate-actions      symbols, types, start, end, limit=1000, page_token
SIP history is free only when `end` is at least 15 minutes old. A daily bar keeps growing after 16:00 ET
(extended-hours trades add to its volume), so a session is stored only once it is complete (20:15 ET).
Every request runs under the shared `alpaca` budget of config/sources.yaml.
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import os
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from kaibot.common.http import HttpError
from kaibot.common.refused_actions import load_refused
from kaibot.common.stock_dividends import stock_dividend_ratio
from kaibot.ingest.alpaca_history import ET, SIP_DELAY, parse_symbols
from kaibot.ingest.nyse_sessions import not_a_session_bar, sessions

STORE = "daily"
START = date(2016, 1, 1)  # Alpaca's history begins in 2016
SCHEMA_VERSION = 1
META_KEY = b"kaibot.daily"
COMPLETE_AT = time(20, 15)  # ET: extended hours end at 20:00 and still add to the day's volume
SKIP_STATUSES = (400, 404, 422)  # Alpaca's answers for a symbol it does not know: log a hole, keep going
MAX_PAGES = 500  # ten years of one symbol are one page, all corporate actions a few dozen: more is a broken token
ASOF_WINDOW_DAYS = 10  # an as-of request must return a bar this close to its date, or it is the wrong company
DEAD_AFTER_DAYS = 10  # a series whose last bar is older than this has ended (delisted, acquired)
MAX_ASKS = 3  # #1235: asks for one session before a live key still lacking its bar is recorded (halted or late)
# D8-4 (audit 8): the night job asks twice, 4.5 hours apart (21:15 and 01:45 ET). A key still without its bar then is
# recorded at the second ask, before the 03:30 ET deadline; asks close together still need MAX_ASKS
SPREAD_ASKS, ASK_SPREAD = 2, timedelta(hours=3)
LAG_RECORD_SHARE = 0.01  # #1235: at most this share of the live keys (and at least LAG_RECORD_MIN) may be recorded
LAG_RECORD_MIN = 5  # more lagging keys than that is a vendor late for the market, not halts: never recorded
REVISION_FIELDS = ("o", "h", "l", "c", "v", "vw")  # #1236: the values of a stored bar a vendor may revise
REVISION_ALARM = 20  # #1236: more changed values in one run than this is a WARNING (the report's verdict ALARM)
# #2024: the vendor settles the volume and vwap of recent sessions every night (15 to 22 Dec 2026: about 500 values a
# night, volume by up to 12.4 %, vwap by up to 0.022 %, bars 1 to 6 sessions old). Such a change is recorded, but does
# not count for the alarm (`routine_revision`)
SETTLING_SESSIONS = 10  # only the newest stored sessions may still be settling
SETTLING_TOL = {"v": 0.20, "vw": 0.001}  # and only by this share of the stored value; a price never settles
# 31 Dec 2026 (owner: "kaibo is a bot, it should automatically work"): a bar the live path no longer reads cannot change
# a decision, so its change is recorded and holds nothing (30 Dec 2026: 2,730 values of three days of 2019, 2021 and
# 2022 stopped the weekly decision for a person's check). The live path reads 600 days before the session it decides on
# (engine/daily_view.StoreLoader.LOOKBACK_DAYS; a test pins the margin), counted here from the day of the fetch.
# Two values of such a bar still reach today's numbers: its close (the highest close of a stock held that long, the
# split check) and its volume (the split check reads the whole file). See `unread_revision`
UNREAD_AFTER_DAYS = 630
UNREAD_VOLUME_TOL = 0.001  # an old volume is left out when raw / adjusted volume of its day stays the same within this
REVISION_COLUMNS = ["key", "date", "field", "old", "new", "seen_at"]
FILE_HEADER = ["symbol", "asof_date"]  # the --symbols-file contract with story S83 (#123): do not change

BARS_SCHEMA = pa.schema([
    ("date", pa.date32()),  # session date in New York
    ("o", pa.float64()), ("h", pa.float64()), ("l", pa.float64()), ("c", pa.float64()),  # raw prices, as traded
    # raw shares of the 20:00-20:00 ET trade day: extended hours and odd lots, and from 7 Dec 2026 the overnight
    # session (#1069; Alpaca's daily-bar rule)
    ("v", pa.float64()),
    ("n", pa.int64()),  # trades
    ("vw", pa.float64()),  # volume-weighted average price, raw
    ("available_ts", pa.timestamp("s", tz="UTC")),  # when the complete bar could first be known: 20:15 ET that day
])
REF_SCHEMA = pa.schema([("date", pa.date32()), ("c", pa.float64()), ("v", pa.float64())])

CA_PATH = "/v1/corporate-actions"
CA_ARRAYS = {"forward_splits": "forward_split", "reverse_splits": "reverse_split",
             "stock_dividends": "stock_dividend", "cash_dividends": "cash_dividend",
             "spin_offs": "spin_off", "name_changes": "name_change",
             # #1240 (audit 4, D4-6): the end of a listed life; information, never a price adjustment
             "cash_mergers": "cash_merger", "stock_mergers": "stock_merger",
             "stock_and_cash_mergers": "stock_and_cash_merger", "redemptions": "redemption",
             "worthless_removals": "worthless_removal"}
CA_TYPES = tuple(CA_ARRAYS.values())
SHARE_TYPES = ("forward_split", "reverse_split", "stock_dividend")  # change the share count: `ratio`
ADJUSTING_TYPES = (*SHARE_TYPES, "cash_dividend")  # what the reader applies to prices
END_TYPES = ("cash_merger", "stock_merger", "stock_and_cash_merger", "redemption", "worthless_removal")  # #1240
END_SLACK_DAYS = 30  # #1240: an end action dated up to this long after an ended series' last bar is that series' end
CA_CHUNK = 50  # symbols per request (the documented limit is on rows, 1000 a page; the URL stays short)
CA_PAGE = 1000
CA_FUTURE_DAYS = 120  # announced actions that are not processed yet (a dividend is processed on its pay date)
ACTIONS_SCHEMA = pa.schema([
    ("key", pa.string()),  # store key the action belongs to
    ("symbol", pa.string()),  # symbol in Alpaca's row
    ("type", pa.string()),  # forward_split | reverse_split | stock_dividend | cash_dividend | spin_off | name_change
    ("ex_date", pa.date32()),  # first session on the new basis (name_change: the process date)
    ("ratio", pa.float64()),  # new shares per old share: 4.0 (4-for-1), 0.1 (1-for-10), 1.05 (5% stock dividend)
    ("cash", pa.float64()),  # cash per share (cash_dividend)
    ("special", pa.bool_()), ("foreign", pa.bool_()),
    ("process_date", pa.date32()), ("record_date", pa.date32()), ("payable_date", pa.date32()),
    ("cusip", pa.string()), ("id", pa.string()),
    # R17-QA-1: also a reviewed false record (corporate_action_refused.csv)
    ("dup", pa.bool_()),  # same key, type, ex-date, amount and special flag as an earlier row: the reader skips it
    ("raw", pa.string()),  # the row as Alpaca returned it (JSON), so nothing is lost
])


# ---------------------------------------------------------------- what to ask for


@dataclass(frozen=True)
class Request:
    """One company to download: a ticker, or a ticker as of a date inside its life (a retired or reused ticker)."""

    symbol: str
    asof: date | None = None

    @property
    def key(self) -> str:
        return self.symbol if self.asof is None else f"{self.symbol}@{self.asof.isoformat()}"


def parse_key(key: str) -> Request:
    sym, _, asof = key.partition("@")
    return Request(parse_symbols(sym)[0], date.fromisoformat(asof) if asof else None)


def read_symbols_file(path: str | Path, start: date = START, today: date | None = None) -> list[Request]:
    """`symbol,asof_date` lines (header required) -> requests, order kept, exact duplicates dropped.

    Every line is checked before anything is sent: the symbol must be a plain ticker (it becomes a URL segment and
    a file name) and the date must be a real date between `start` and today. Raises ValueError naming the lines."""
    p = Path(path)
    with p.open(newline="") as fh:
        rows = [r for r in csv.reader(fh) if any(c.strip() for c in r) and not r[0].lstrip().startswith("#")]
    if not rows or [c.strip().lower() for c in rows[0]] != FILE_HEADER:
        raise ValueError(f"{p}: the first line must be the header '{','.join(FILE_HEADER)}'")
    out: dict[str, Request] = {}
    bad: list[str] = []
    for n, r in enumerate(rows[1:], 2):
        try:
            if len(r) != 2:
                raise ValueError("expected two columns")
            sym = parse_symbols(r[0])
            if len(sym) != 1:
                raise ValueError("one symbol per line")
            asof = date.fromisoformat(r[1].strip())
            if asof < start or (today is not None and asof > today):
                raise ValueError(f"asof_date must be between {start} and today")
        except ValueError as e:
            bad.append(f"line {n} ({','.join(r)!r}): {e}")
            continue
        req = Request(sym[0], asof)
        out.setdefault(req.key, req)
    if bad:
        raise ValueError(f"{p}: " + "; ".join(bad[:10]) + (f"; and {len(bad) - 10} more" if len(bad) > 10 else ""))
    return list(out.values())


def complete_through(now: datetime) -> date:
    """Last calendar day whose session (if it had one) is complete at `now`."""
    et = now.astimezone(ET)
    return et.date() if et.time() >= COMPLETE_AT else et.date() - timedelta(days=1)


def last_session(d: date) -> date:
    """#1235: the last regular NYSE session on or before `d`."""
    return sessions(d - timedelta(days=14), d)[-1]


def _weekday_between(after: date, upto: date) -> bool:
    """Is there a Monday-Friday date d with after < d <= upto (a session that may be missing)?"""
    d = after + timedelta(days=1)
    while d <= upto:
        if d.weekday() < 5:
            return True
        d += timedelta(days=1)
    return False


# ---------------------------------------------------------------- files


def bars_path(root: Path, key: str) -> Path:
    return Path(root) / "bars" / f"symbol={key}.parquet"


def ref_path(root: Path, key: str) -> Path:
    return Path(root) / "ref_all" / f"symbol={key}.parquet"


def actions_path(root: Path) -> Path:
    return Path(root) / "corporate_actions.parquet"


def complete_path(root: Path) -> Path:
    """#848: the "fetch complete" marker of the store (written by a full run of scripts/fetch_daily.py)."""
    return Path(root) / "fetch_complete.json"


def write_complete(root: Path, through: date, now: datetime, keys: int, coverage: Mapping | None = None,
                   fingerprint: str | None = None) -> None:
    """#848 (audit 3 D-7): a full download of every key, its holes, manifest and corporate actions finished through
    session `through`. The live loader does not decide on session k before this says k (StoreLoader.available).
    #1235: `coverage` (from `session_coverage`) adds `session`, `live`, `holding`, `ended` and `missing` (each key
    recorded without the session's bar, with its last bar, asks and reason).
    #1236: `fingerprint` (store_fingerprint's sha256) names the data the store holds at that moment, for each
    decision taken on it to carry."""
    doc = {"through": through.isoformat(), "keys": keys}
    if coverage is not None:
        doc |= {k: coverage[k] for k in ("session", "live", "holding", "ended", "missing")}
        if coverage.get("kept"):  # D9-2: holds the session, but the vendor withdrew an older stored bar
            doc["kept"] = coverage["kept"]
    if fingerprint is not None:
        doc["fingerprint"] = fingerprint
    _write_json(complete_path(root), doc | {"finished_at": now.astimezone(UTC).isoformat(timespec="seconds")})


def lagging_path(root: Path) -> Path:
    """#1235: how often each live key lacking the session's bar has been asked for it (one session at a time)."""
    return Path(root) / "lagging.json"


def session_coverage(root: Path, keys: Iterable[str], through: date, asked: Iterable[str], now: datetime,
                     members: Iterable[str] = (), refused: Mapping[str, str] | None = None) -> dict:
    """#1235 (audit 4, D4-1): which requested keys hold session k = last_session(through).

    A key with bars is `ended` when its last bar is more than DEAD_AFTER_DAYS before `through` and it is not the
    key of a current index member (`members`, D6-9 #1589: a long-suspended member lags, it has not ended), else
    live; a live key whose last bar is before k lacks it. Each run that asked such a key (`asked`) counts one ask
    in lagging.json (reset when k changes). A lagging key is `recorded` (halted or late, with a reason) once asked
    MAX_ASKS times for k, or SPREAD_ASKS times at least ASK_SPREAD apart, or once when the last marker recorded it with
    the same last bar (D8-4: the same halt or the same ended company), and only while the lagging keys are few (at most
    max(LAG_RECORD_MIN, LAG_RECORD_SHARE of the live keys)): more is a vendor late for the market and is never
    recorded. `complete` is True when no
    lagging key is unrecorded. Keys without bars (holes) are not counted: holes.csv names them with their reason.
    D9-2 (audit 8): `refused`, key -> why its answer was refused (status `shorter`: a stored bar the vendor withdrew).
    Such a key keeps its stored bars, so it lacks k and is recorded like any lagging key, with that reason. One whose
    file holds k already (a holiday night asks again) is only named (`kept`); both kinds count for `few`.
    D10-1: so does a known one that got its new bars; it is not asked again for k, so its reason comes from the run
    before."""
    root, k = Path(root), last_session(through)
    asked, members, refused = set(asked), set(members), dict(refused or {})
    prev = {}
    p = lagging_path(root)
    if p.exists():
        try:
            prev = json.loads(p.read_text())
        except (OSError, ValueError):
            prev = {}
    same = isinstance(prev, dict) and prev.get("session") == k.isoformat()
    counts, since = (prev.get("asks") or {}, prev.get("first") or {}) if same else ({}, {})
    if same and isinstance(prev.get("refused"), dict):
        refused = {key: why for key, why in prev["refused"].items() if key not in asked} | refused
    before = {m.get("key"): m.get("last") for m in (read_complete(root) or {}).get("missing") or []}
    live = ended = 0
    lag: list[tuple[str, str]] = []
    kept: list[dict] = []
    for key in dict.fromkeys(keys):
        bp = bars_path(root, key)
        if not bp.exists():
            continue
        try:
            last = date.fromisoformat(read_meta(bp)["last"])
        except (KeyError, TypeError, ValueError):
            continue
        if _dead(last, through) and key not in members:
            ended += 1
            continue
        live += 1
        if last < k:
            lag.append((key, last.isoformat()))
        elif key in refused:
            kept.append({"key": key, "last": last.isoformat(), "reason": refused[key]})
    asks = {key: int(counts.get(key, 0)) + (key in asked) for key, _ in lag}
    stamp = now.astimezone(UTC).isoformat(timespec="seconds")
    first = {key: since.get(key, stamp) for key, n in asks.items() if n}
    few = len(lag) + len(kept) <= max(LAG_RECORD_MIN, int(live * LAG_RECORD_SHARE))
    named = {key: refused[key] for key in [*(x for x, _ in lag), *(m["key"] for m in kept)] if key in refused}

    def why(key: str, last: str) -> str | None:
        """The reason a lagging key is recorded with, or None: it is asked again first."""
        n = asks[key]
        apart = n >= SPREAD_ASKS and now - datetime.fromisoformat(first[key]) >= ASK_SPREAD
        again = bool(n) and before.get(key) == last
        if key in refused:
            return (f"{refused[key]}; the stored bars are kept, so it has no bar of {k} ({n} asks)"
                    if again or apart or n >= MAX_ASKS else None)
        if again:
            return f"no bar of {k}, none since {last} (halted or late, recorded for the session before too)"
        return f"no bar of {k} after {n} asks (halted or late)" if n >= MAX_ASKS or apart else None

    missing = [{"key": key, "last": last, "asks": asks[key], "reason": reason,
                **({"withdrawn": True} if key in refused else {})}
               for key, last in lag if few and (reason := why(key, last))]
    pending = [key for key, _ in lag if key not in {m["key"] for m in missing}]
    # the withdrawn bars that keep the store from being complete: those not recorded yet, or, when there are too many
    # keys, all of them, unless most keys only lack the new bar (a vendor that is late)
    withdrawn = [key for key in named if key in pending] if few else (
        list(named) if 2 * len(named) > len(lag) + len(kept) else [])
    _write_json(p, {"session": k.isoformat(), "asks": asks, "first": first, "updated_at": stamp, "refused": named,
                    "withdrawn": withdrawn, "few": few})
    return {"session": k.isoformat(), "live": live, "holding": live - len(lag), "ended": ended, "missing": missing,
            "lagging": [key for key, _ in lag], "pending": pending, "asks": asks, "few": few, "kept": kept,
            "refused": named, "withdrawn": withdrawn, "complete": few and not pending}


def known_withdrawn(root: Path) -> set[str]:
    """D10-1 (audit 8, round 3): the keys the last marker names for a stored bar that Alpaca withdrew. Such a stock had
    no new bar until its weekly full download, so a held one was judged on its old close for days. Known, it gets its
    new bars each night beside the stored ones. The first two asks stay: an answer cut short heals by itself."""
    done = read_complete(root) or {}
    rows = [*(m for m in done.get("missing") or [] if m.get("withdrawn") is True), *(done.get("kept") or [])]
    return {str(m["key"]) for m in rows if m.get("key")}


def names(keys: Iterable[str], n: int = 3) -> str:
    keys = list(keys)
    return ", ".join(keys[:n]) + (f" +{len(keys) - n}" if len(keys) > n else "")


def accept_command(keys: Iterable[str]) -> str:
    """D9-2: the deliberate repair of refused keys: their files become the vendor's answer of now, without the withdrawn
    bars. A SYMBOL@ASOF key goes by --key, a plain ticker by --symbols (one command each)."""
    keys = list(keys)
    plain, dated = [k for k in keys if "@" not in k], [k for k in keys if "@" in k]
    how = ([f"--symbols {','.join(plain)}"] if plain else []) + (
        [" ".join(f"--key {k}" for k in dated)] if dated else [])
    return " && ".join(f".venv/bin/python scripts/fetch_daily.py --refresh --allow-shorter {h}" for h in how)


def refused_reason(root: Path, k: date) -> str | None:
    """D9-2: why session k is not complete when the last full run refused answers that lack a stored bar, and the
    cure, in at most 200 characters (events and the heartbeat). None when that is not the reason. Never about SPY or
    a sector fund: their stored bars stay and no answer of theirs is refused for it (`keep_stored`)."""
    try:
        doc = json.loads(lagging_path(root).read_text())
        withdrawn = doc["withdrawn"] if doc["session"] == k.isoformat() else []
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not withdrawn:
        return None
    if doc.get("few"):
        return (f"the daily fetch for {k} waits: Alpaca withdrew a stored bar of {names(withdrawn, 2)} (kept). "
                "./scripts/fetch_daily.sh, 3 hours after the first try, goes on without them")
    return (f"the daily fetch for {k} stopped: Alpaca's answers lack stored bars of {len(withdrawn)} stocks, too many "
            "to pass over. Run ./scripts/fetch_daily.sh later; if it stays, tell the Data team")


def read_complete(root: Path) -> dict | None:
    """The marker, or None when there is none (a store filled before #848) or it cannot be read ({} then)."""
    p = complete_path(root)
    if not p.exists():
        return None
    try:
        doc = json.loads(p.read_text())
        return doc if isinstance(doc, dict) else {}
    except (OSError, ValueError):
        return {}


def holes_path(root: Path) -> Path:
    return Path(root) / "holes.csv"


def _tmp(path: Path) -> Path:
    """Audit 3 D-14 (#848): a temporary name of this process's own, so two writers never share one file."""
    return path.with_name(f"{path.name}.{os.getpid()}.tmp")


def write_table(table: pa.Table, path: Path, meta: dict) -> None:
    """Atomic: a reader or an interrupted run never sees half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = _tmp(path)
    pq.write_table(table.replace_schema_metadata({META_KEY: json.dumps(meta, sort_keys=True).encode()}), tmp,
                   compression="zstd")
    os.replace(tmp, path)


def read_meta(path: Path) -> dict:
    """The small JSON written into the Parquet footer ({} when the file is missing or unreadable)."""
    try:
        raw = (pq.read_schema(path).metadata or {}).get(META_KEY)
        return json.loads(raw) if raw else {}
    except (OSError, ValueError, pa.ArrowException):
        return {}


def _write_json(path: Path, doc: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = _tmp(path)
    tmp.write_text(json.dumps(doc, sort_keys=True))
    os.replace(tmp, path)


def read_hole(path: Path) -> dict:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def store_keys(root: Path) -> list[str]:
    return sorted(p.name[len("symbol="):-len(".parquet")] for p in (Path(root) / "bars").glob("symbol=*.parquet"))


# ---------------------------------------------------------------- the manifest: the store names its own keys (#846)

MANIFEST = "keys.csv"
MANIFEST_COLUMNS = ["key", "symbol", "asof", "status", "first", "last", "rows", "written"]


def manifest_path(root: Path) -> Path:
    return Path(root) / MANIFEST


def hole_keys(root: Path) -> list[str]:
    return sorted(p.name[len("symbol="):-len(".empty")] for p in (Path(root) / "bars").glob("symbol=*.empty"))


def read_manifest(root: Path) -> list[dict]:
    """The manifest's rows in file order ([] when the store has none yet, or it cannot be read)."""
    try:
        with manifest_path(root).open(newline="") as fh:
            rows = list(csv.DictReader(fh))
    except (OSError, csv.Error, UnicodeDecodeError):
        return []
    return [r for r in rows if r.get("key")]


def write_manifest(root: Path, now: datetime) -> dict:
    """Write `<store>/keys.csv` from the store's own files: one row per key that has a bar file (`bars`) or a hole
    marker (`hole`), with what its footer says (symbol, as-of date, first and last bar, rows).

    A key already in the manifest keeps its place and its `written` time: the manifest only grows at its end, in
    the order keys were first written, and a key is never renamed in it (audit 3, D-5: a member's key never changes
    once written). A key whose files are gone leaves the manifest. Read-only towards the bars: only the footers of
    the bar files and the hole markers are read, and only keys.csv is written (atomically).
    Returns {"rows", "bars", "holes", "added", "removed"}."""
    root = Path(root)
    bars, holes = set(store_keys(root)), set(hole_keys(root))
    old = {r["key"]: r for r in read_manifest(root)}
    stamp = now.astimezone(UTC).isoformat(timespec="seconds")
    rows: list[dict] = []
    for key in [*[k for k in old if k in bars or k in holes], *sorted((bars | holes) - set(old))]:
        if key in bars:
            m = read_meta(bars_path(root, key))
            status = "bars"
        else:
            m = read_hole(bars_path(root, key).with_suffix(".empty"))
            status = "hole"
        sym, _, asof = key.partition("@")
        rows.append({"key": key, "symbol": m.get("symbol") or sym, "asof": m.get("asof") or asof, "status": status,
                     "first": m.get("first") or "", "last": m.get("last") or "", "rows": m.get("rows") or "",
                     "written": (old.get(key) or {}).get("written") or stamp})
    path = manifest_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = _tmp(path)
    with tmp.open("w", newline="") as fh:
        w = csv.DictWriter(fh, MANIFEST_COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, path)
    return {"rows": len(rows), "bars": sum(r["status"] == "bars" for r in rows),
            "holes": sum(r["status"] == "hole" for r in rows),
            "added": sorted(set(r["key"] for r in rows) - set(old)), "removed": sorted(set(old) - (bars | holes))}


def named_keys(root: Path) -> list[str]:
    """Every key the store names, the manifest's first and in its order, then any key the store holds (a bar file
    or a hole marker) that the manifest does not list yet, sorted. A store without a manifest (written before
    #846, or by an older checkout) names its keys by its files alone, so it is read exactly as before: nothing has
    to be downloaded again, and `write_manifest` (scripts/fetch_daily.py --write-manifest) records them once."""
    root = Path(root)
    listed = [r["key"] for r in read_manifest(root)]
    seen = set(listed)
    return [*listed, *sorted(({*store_keys(root), *hole_keys(root)}) - seen)]


# ---------------------------------------------------------------- bars


def session_date(t: str) -> date:
    """Alpaca stamps a daily bar with midnight in New York (04:00 or 05:00 UTC)."""
    return datetime.fromisoformat(t.replace("Z", "+00:00")).astimezone(ET).date()


def fetch_daily(api, symbol: str, start: date, end: datetime, adjustment: str = "raw",
                asof: date | None = None) -> list[dict]:
    """All pages of daily bars for one symbol, oldest first, exactly as Alpaca returns them."""
    params = {"timeframe": "1Day", "start": datetime(start.year, start.month, start.day, tzinfo=UTC).isoformat(),
              "end": end.isoformat(), "limit": 10000, "feed": "sip", "adjustment": adjustment}
    if asof is not None:
        params["asof"] = asof.isoformat()
    rows: list[dict] = []
    token = None
    for _ in range(MAX_PAGES):
        d = api.get(f"/v2/stocks/{symbol}/bars", {**params, "page_token": token} if token else params)
        rows += d.get("bars") or []
        token = d.get("next_page_token")
        if not token:
            return rows
    raise ValueError(f"{symbol}: the daily bars did not end after {MAX_PAGES} pages")


def _clean(rows: Iterable[dict], through: date) -> list[tuple[date, dict]]:
    """One bar per complete session, sorted. A session still running (or its evening) is left for the next run.
    23/5: a bar dated on a day without a session (from 6 Dec 2026: a Sunday evening's overnight prints) is not a
    session's bar and is left out (`nyse_sessions.not_a_session_bar`)."""
    by_day: dict[date, dict] = {}
    for b in rows:
        d = session_date(b["t"])
        if d <= through and not not_a_session_bar(d):
            by_day[d] = b
    return sorted(by_day.items())


def bars_table(rows: Iterable[dict], through: date) -> pa.Table:
    days = _clean(rows, through)
    ts = [datetime.combine(d, COMPLETE_AT, ET).astimezone(UTC) for d, _ in days]
    return pa.table({
        "date": pa.array([d for d, _ in days], pa.date32()),
        "o": pa.array([float(b["o"]) for _, b in days], pa.float64()),
        "h": pa.array([float(b["h"]) for _, b in days], pa.float64()),
        "l": pa.array([float(b["l"]) for _, b in days], pa.float64()),
        "c": pa.array([float(b["c"]) for _, b in days], pa.float64()),
        "v": pa.array([float(b["v"]) for _, b in days], pa.float64()),
        "n": pa.array([int(b.get("n", 0)) for _, b in days], pa.int64()),
        "vw": pa.array([float(b.get("vw", b["c"])) for _, b in days], pa.float64()),
        "available_ts": pa.array(ts, pa.timestamp("s", tz="UTC")),
    }, schema=BARS_SCHEMA)


def ref_table(rows: Iterable[dict], through: date) -> pa.Table:
    days = _clean(rows, through)
    return pa.table({"date": pa.array([d for d, _ in days], pa.date32()),
                     "c": pa.array([float(b["c"]) for _, b in days], pa.float64()),
                     "v": pa.array([float(b["v"]) for _, b in days], pa.float64())}, schema=REF_SCHEMA)


def _dead(last: date, through: date) -> bool:
    return last < through - timedelta(days=DEAD_AFTER_DAYS)


def is_dead(last: date, through: date) -> bool:
    """Has a series whose file was fetched through `through` ended (its last bar `last` more than DEAD_AFTER_DAYS
    before)? An ended as-of series is fresh for good (`is_fresh`)."""
    return _dead(last, through)


def is_fresh(meta: dict, req: Request, start: date, through: date, member: bool = False) -> bool:
    """Does a stored file already hold everything a request made now would return? Raw bars never change after
    the fact, so a file is fresh until a new session may exist; an ended series (delisted) stays fresh for good.
    #1235: a live series whose last bar is before the last session on or before its `through` is not fresh.
    D6-9 (#1589): `member`, the key of a current index member, never ends that way: a member suspended for more than
    DEAD_AFTER_DAYS is asked again each night (once), so its bars resume with its trading."""
    if not meta or meta.get("schema") != SCHEMA_VERSION or meta.get("start") != start.isoformat():
        return False
    if meta.get("asof") != (req.asof.isoformat() if req.asof else None):
        return False
    try:
        got, last = date.fromisoformat(meta["through"]), date.fromisoformat(meta["last"])
    except (KeyError, TypeError, ValueError):
        return False
    if req.asof is not None and _dead(last, got) and not member:
        return True
    if _weekday_between(got, through):
        return False
    # #1235 (audit 4, D4-1): a live series must hold the last session on or before its `through`; a key the vendor
    # had not published yet is asked again (an ended series is not asked to hold it)
    return _dead(last, got) or last >= last_session(got)


@dataclass
class Outcome:
    key: str
    status: str  # fetched | fresh | kept | hole | hole_known | shorter
    rows: int = 0
    first: str = ""
    last: str = ""
    requests: int = 0
    reference: bool = False
    reason: str = ""
    revised: int = 0  # #1236: stored values the new answer changed (each one is a row of revisions.csv)
    routine: int = 0  # #2024: of these, the vendor's settling of recent volumes (not counted for the alarm)
    kept: list[date] = field(default_factory=list)  # D9-2: a reference's stored sessions the answer lacks


def keep_stored(old: pa.Table, new: pa.Table, since: date) -> tuple[pa.Table, list[date]]:
    """D9-2: `new` (the vendor's answer from `since` on) with the bars of `old` it lacks, each as it was stored, with
    its own available_ts; and the sessions of those bars. For the references only: without SPY's bar of a day every
    other bar of that day is "not a session" and the live view is refused."""
    got = set(new.column("date").to_pylist())
    keep = [d >= since and d not in got for d in old.column("date").to_pylist()]
    if not any(keep):
        return new, []
    mine = old.select(BARS_SCHEMA.names).cast(BARS_SCHEMA).filter(pa.array(keep))
    table = pa.concat_tables([mine, new.cast(BARS_SCHEMA)]).combine_chunks().sort_by("date")
    return table, sorted(mine.column("date").to_pylist())


def kept_note(kept: Sequence[date]) -> str:
    return (f"Alpaca no longer serves the stored session(s) {names(map(str, kept))}: kept as stored, the new bars are "
            "added; nothing to do") if kept else ""


def _hole(root: Path, req: Request, reason: str, start: date, through: date, now: datetime, http: int = 0,
          first: str = "", last: str = "") -> None:
    p = bars_path(root, req.key)
    _write_json(p.with_suffix(".empty"), {
        "key": req.key, "symbol": req.symbol, "asof": req.asof.isoformat() if req.asof else None, "reason": reason,
        "http": http, "first_returned": first, "last_returned": last, "start": start.isoformat(),
        "through": through.isoformat(), "checked_at": now.astimezone(UTC).isoformat(timespec="seconds")})


def fetch_key(api, req: Request, root: Path, start: date, now: datetime, *, reference: bool = True,
              refresh: bool = False, retry_holes: bool = False, allow_shorter: bool = False,
              incremental: bool = False, member: bool = False, pending: bool = True,
              reference_key: bool = False, known: bool = False) -> Outcome:
    """Download one key (raw bars, then Alpaca's adjusted series for the check) unless the store already has it.
    `member`: the key of a current index member (`is_fresh`, D6-9). `pending` False: a key the live path never reads (a
    custom list's), whose revisions are recorded but not counted for the hold of the live store (D9-1).
    `reference_key`: SPY or a sector fund, whose sessions the checks count by: a stored bar the answer lacks stays and
    the new ones are added, whatever else is asked for (`keep_stored`, D9-2). `known`: a stock whose withdrawn bar the
    last marker already names (`known_withdrawn`, D10-1): the same, but on an incremental night only, and only while
    the answer still has one of the recent stored sessions. Its weekly full download and a repair by hand still follow
    Alpaca's history.

    A ticker Alpaca does not know, a ticker without bars, and an as-of request whose bars do not cover its date
    (Alpaca fell back to another company with the same ticker) leave a `.empty` marker instead of a bar file.
    If the store already has bars for the key they are kept as they are (status `kept`).
    Any other HTTP failure is raised: the caller stops and the next run resumes here."""
    root = Path(root)
    through = complete_through(now)
    end = now - SIP_DELAY
    p, marker = bars_path(root, req.key), bars_path(root, req.key).with_suffix(".empty")
    if not refresh:
        if marker.exists() and not retry_holes:
            return Outcome(req.key, "hole_known", reason=read_hole(marker).get("reason", ""))
        meta = read_meta(p) if p.exists() else {}
        if is_fresh(meta, req, start, through, member) and (not reference or ref_path(root, req.key).exists()
                                                    or meta.get("reference") == "none"):
            return Outcome(req.key, "fresh", meta.get("rows", 0), meta.get("first", ""), meta.get("last", ""),
                           reference=ref_path(root, req.key).exists())
    if incremental and not refresh and p.exists():  # #1269 D4-10: the last sessions only, a full download weekly
        inc = _fetch_recent(api, req, root, start, now, through, end, allow_shorter, pending, reference_key, known)
        if inc is not None:
            return inc
    def unusable(reason: str, http: int = 0, first: str = "", last: str = "") -> Outcome:
        if p.exists():  # bars stored earlier are never replaced by a hole: Alpaca's answer today may be a hiccup
            old = read_meta(p)
            return Outcome(req.key, "kept", old.get("rows", 0), old.get("first", ""), old.get("last", ""), 1,
                           ref_path(root, req.key).exists(), reason)
        _hole(root, req, reason, start, through, now, http=http, first=first, last=last)
        return Outcome(req.key, "hole", requests=1, first=first, last=last, reason=reason)

    try:
        rows = fetch_daily(api, req.symbol, start, end, "raw", req.asof)
    except HttpError as e:
        if e.status not in SKIP_STATUSES:
            raise
        return unusable(f"http_{e.status}", http=e.status)
    table = bars_table(rows, through)
    days = table.column("date").to_pylist()
    if not days:
        return unusable("no_bars")
    kept: list[date] = []
    if reference_key and p.exists():
        table, kept = keep_stored(pq.read_table(p), table, start)
        days = table.column("date").to_pylist()
    first, last = days[0].isoformat(), days[-1].isoformat()
    if req.asof is not None and not any(abs((d - req.asof).days) <= ASOF_WINDOW_DAYS for d in days):
        return unusable("asof_not_covered", first=first, last=last)
    n_req, ref_state = 1, "off"
    ref_rows = None
    if reference:
        n_req += 1
        try:
            ref_rows = ref_table(fetch_daily(api, req.symbol, start, end, "all", req.asof), through)
            ref_state = "ok" if ref_rows.num_rows else "none"
        except HttpError as e:
            if e.status not in SKIP_STATUSES:
                raise
            ref_state = "none"
    # audit 3 D-14 (#848): an answer with fewer sessions than the file it would replace is never written. Bars do not
    # disappear from a company's history; a shorter answer is a truncated or wrong reply (status `shorter`: the file
    # is kept and the run ends non-zero). A deliberate repair passes allow_shorter (fetch_daily.py --allow-shorter)
    if p.exists() and not allow_shorter:
        old = read_meta(p)
        answered = table.num_rows
        if old.get("joined"):  # #851: a joined file is measured by its own rows, the answer by its days after the join
            lim = date.fromisoformat(old["joined"]["until"])
            answered = sum(d > lim for d in days)
        # D10-1: the bars Alpaca is known to have withdrawn do not count: with new bars added beside them, three of
        # them made the file longer than any full answer, and the weekly download was refused
        withdrawn = set(old.get("withdrawn") or ()) - {d.isoformat() for d in days}
        if own_rows(old) - len(withdrawn) > answered:
            return Outcome(req.key, "shorter", int(old.get("rows") or 0), old.get("first", ""), old.get("last", ""),
                           n_req, ref_path(root, req.key).exists(),
                           f"Alpaca answered {table.num_rows} sessions {first}..{last}, the stored file has "
                           f"{old.get('rows')} ({old.get('first')}..{old.get('last')})")
    revised = routine = 0
    gone: list[date] = []  # D9-2: stored sessions this full answer no longer has (as long as the file: accepted)
    if p.exists():  # #1236 (audit 4, D4-2): a vendor revision of a stored bar is recorded before the file is replaced
        old = read_meta(p)
        lim = date.fromisoformat(old["joined"]["until"]) if old.get("joined") else None
        stored = pq.read_table(p)
        changes = bar_revisions(stored, table, req.key, now, after=lim)
        have = set(days)
        gone = [d for d in stored.column("date").to_pylist() if d not in have and (lim is None or d > lim)]
        rp = ref_path(root, req.key)
        agrees = (volume_moved_together(stored, table, pq.read_table(rp) if rp.exists() else None, ref_rows)
                  if changes else ())
        revised, routine = append_revisions(root, changes), routine_count(stored, changes, agrees)
        if pending:
            add_pending(root, req.key, revised, routine)
    meta = {"schema": SCHEMA_VERSION, "key": req.key, "symbol": req.symbol,
            "asof": req.asof.isoformat() if req.asof else None, "start": start.isoformat(),
            "through": through.isoformat(), "first": first, "last": last, "rows": table.num_rows,
            "fetched_at": now.astimezone(UTC).isoformat(timespec="seconds"), "feed": "sip", "reference": ref_state,
            "full_at": now.astimezone(UTC).isoformat(timespec="seconds")}  # D4-10: the last full download
    if ref_state == "ok":
        write_table(ref_rows, ref_path(root, req.key), {**meta, "adjustment": "all", "rows": ref_rows.num_rows})
    else:
        ref_path(root, req.key).unlink(missing_ok=True)
    write_table(table, p, {**meta, "adjustment": "raw"})  # last: a bar file means the key is complete
    marker.unlink(missing_ok=True)
    return Outcome(req.key, "fetched", table.num_rows, first, last, n_req, ref_state == "ok", revised=revised,
                   routine=routine, reason=f"Alpaca withdrew the stored session(s) {names(map(str, gone))}; the file "
                   "now follows its full answer" if gone else kept_note(kept), kept=kept)


STALE_REF_TYPES = (*SHARE_TYPES, "spin_off")  # #1522 (D6-1): actions a stale reference must not miss


def stale_references(root: Path) -> dict[str, str]:
    """#1522 (audit 6, D6-1): keys whose adjusted reference (ref_all/) ends before a share action or spin-off of
    the corporate-actions table that their raw bars already show (ex-date after the reference's last bar, on or
    before the raw file's last bar): {key: first such ex-date}. An incremental night (#1269) extends only the raw
    bars, so after a split the reference still holds the old basis until the key's next full download; such a
    key is downloaded again in full the same night (`scripts/fetch_daily.py`). Cash dividends are left out: the
    check compares the reference only over its own sessions (`daily_check.check_adjustment`), and a dividend
    moves a price by its own small size, not by a split ratio."""
    root = Path(root)
    p = actions_path(root)
    if not p.exists():
        return {}
    a = pq.read_table(p, columns=["key", "type", "ex_date", "dup"]).to_pydict()
    by_key: dict[str, list[date]] = {}
    for key, kind, ex, dup in zip(a["key"], a["type"], a["ex_date"], a["dup"], strict=True):
        if kind in STALE_REF_TYPES and not dup and ex is not None:
            by_key.setdefault(key, []).append(ex)
    out: dict[str, str] = {}
    for key, exs in sorted(by_key.items()):
        rp, bp = ref_path(root, key), bars_path(root, key)
        if not rp.exists() or not bp.exists():
            continue
        try:
            ref_days = pq.read_table(rp, columns=["date"]).column("date").to_pylist()
            raw_last = date.fromisoformat(str(read_meta(bp).get("last")))
        except (OSError, ValueError, pa.ArrowException):
            continue
        if not ref_days:
            continue
        ref_last = max(ref_days)
        late = sorted(ex for ex in exs if ref_last < ex <= raw_last)
        if late:
            out[key] = late[0].isoformat()
    return out


RECENT_SESSIONS = 10  # #1269 D4-10: an incremental fetch asks again for this many stored sessions (the overlap)
FULL_EVERY = timedelta(days=7)  # #1269 D4-10: a key not fully downloaded for this long is downloaded in full


def _fetch_recent(api, req: Request, root: Path, start: date, now: datetime, through: date, end: datetime,
                  allow_shorter: bool, pending: bool = True, reference_key: bool = False,
                  known: bool = False) -> Outcome | None:
    """#1269 (audit 4, D4-10): ask only from the RECENT_SESSIONS-th last stored session on, compare that overlap
    with the stored bars (#1236: a changed value goes to revisions.csv) and append what is new; the adjusted
    reference series is left as it is (its check compares steps, which a later fetch date does not move). None (the
    caller downloads in full) for a file of another start, as-of date or schema, a joined file (#851), one with fewer
    sessions than the overlap, or one not fully downloaded in FULL_EVERY. An answer that lacks a stored session of
    the overlap is `shorter` (the file is kept), as for a full download."""
    p = bars_path(root, req.key)
    meta = read_meta(p)
    if (meta.get("schema") != SCHEMA_VERSION or meta.get("start") != start.isoformat() or meta.get("joined")
            or meta.get("asof") != (req.asof.isoformat() if req.asof else None)):
        return None
    try:
        full_at = datetime.fromisoformat(str(meta.get("full_at")))
    except ValueError:
        return None
    if now - full_at >= FULL_EVERY:
        return None
    old = pq.read_table(p)
    old_days = old.column("date").to_pylist()
    if len(old_days) <= RECENT_SESSIONS:
        return None
    since = old_days[-RECENT_SESSIONS]
    try:
        rows = fetch_daily(api, req.symbol, since, end, "raw", req.asof)
    except HttpError as e:
        if e.status not in SKIP_STATUSES:
            raise
        return Outcome(req.key, "kept", int(meta.get("rows") or 0), meta.get("first", ""), meta.get("last", ""), 1,
                       ref_path(root, req.key).exists(), f"http_{e.status}")
    new = bars_table(rows, through)
    got = set(new.column("date").to_pylist())
    lost = [d for d in old_days[-RECENT_SESSIONS:] if d not in got]
    kept: list[date] = []
    # D10-1, QA on #2107: an answer without one stored session of the overlap is no continuation of a stock's file (a
    # new listing under an old ticker): never joined to it. No entry check would stop it: the 15% one-day move filter is
    # the trend rules' own (`momentum.big_move`), a user rule has none, and a smaller jump passes it.
    if (reference_key or (known and len(lost) < RECENT_SESSIONS)) and new.num_rows:
        new, kept = keep_stored(old, new, since)
        lost = []
    if not new.num_rows or (lost and not allow_shorter):
        why = "no_bars" if not new.num_rows else (f"Alpaca's answer from {since} lacks {len(lost)} stored "
                                                   f"session(s) ({lost[0]}..{lost[-1]})")
        status = "kept" if not new.num_rows else "shorter"
        return Outcome(req.key, status, int(meta.get("rows") or 0), meta.get("first", ""), meta.get("last", ""), 1,
                       ref_path(root, req.key).exists(), why)
    changes = bar_revisions(old, new, req.key, now)
    revised, routine = append_revisions(root, changes), routine_count(old, changes)
    if pending:
        add_pending(root, req.key, revised, routine)
    import pyarrow.compute as pc

    keep = old.select(BARS_SCHEMA.names).cast(BARS_SCHEMA).filter(
        pc.less(old.column("date"), pa.scalar(since, pa.date32())))
    table = pa.concat_tables([keep, new]).combine_chunks()
    days = table.column("date").to_pylist()
    first, last = days[0].isoformat(), days[-1].isoformat()
    write_table(table, p, {**meta, "adjustment": "raw", "through": through.isoformat(), "first": first,
                           "last": last, "rows": table.num_rows,
                           "fetched_at": now.astimezone(UTC).isoformat(timespec="seconds"), "incremental_from":
                           since.isoformat(),
                           "withdrawn": [d for d in meta.get("withdrawn") or () if d < since.isoformat()]
                           + [d.isoformat() for d in kept]})  # D10-1: for the next full download's count
    p.with_suffix(".empty").unlink(missing_ok=True)
    return Outcome(req.key, "fetched", table.num_rows, first, last, 1, ref_path(root, req.key).exists(),
                   revised=revised, routine=routine, reason=kept_note(kept), kept=kept)


# ---------------------------------------------------------------- #1236 (D4-2): revisions and lineage


def revisions_path(root: Path) -> Path:
    """#1236: every stored bar value a later answer changed: key, date, field, old, new, seen_at (append only)."""
    return Path(root) / "revisions.csv"


def revisions_report_path(root: Path) -> Path:
    """#1236: the last download's revision count and verdict (OK / ALARM), for the engine to read as an event."""
    return Path(root) / "check" / "revisions.json"


def _differs(a, b) -> bool:
    if a is None or b is None:
        return (a is None) != (b is None)
    fa, fb = float(a), float(b)
    if math.isnan(fa) or math.isnan(fb):
        return math.isnan(fa) != math.isnan(fb)
    return abs(fa - fb) > 1e-9 * max(1.0, abs(fa))


def bar_revisions(old: pa.Table, new: pa.Table, key: str, now: datetime, after: date | None = None) -> list[dict]:
    """Values of `old` (the stored bars) that `new` (the vendor's answer) changes, for the sessions both hold (and
    after `after`, the join limit of a joined file). A session only in one of them is not a revision: a new session
    is appended, a session the answer lacks is the `shorter` rule's business."""
    seen = now.astimezone(UTC).isoformat(timespec="seconds")
    have = {d: i for i, d in enumerate(old.column("date").to_pylist())}
    cols_old = {f: old.column(f).to_pylist() for f in REVISION_FIELDS if f in old.column_names}
    cols_new = {f: new.column(f).to_pylist() for f in cols_old}
    out = []
    for j, d in enumerate(new.column("date").to_pylist()):
        i = have.get(d)
        if i is None or (after is not None and d <= after):
            continue
        for f in cols_old:
            if _differs(cols_old[f][i], cols_new[f][j]):
                out.append({"key": key, "date": d.isoformat(), "field": f, "old": cols_old[f][i],
                            "new": cols_new[f][j], "seen_at": seen})
    return out


def routine_revision(change: Mapping, since: str | None) -> bool:
    """#2024: is this changed value (a row of `bar_revisions`) the vendor's settling of a recent session, and not a
    revision that may hold the store? Only volume or vwap, only by up to SETTLING_TOL, only on a session from `since`
    on (the SETTLING_SESSIONS-th newest stored one: counted from what was stored, so a fetch after an outage is judged
    like any other). Every price change, every older bar and every value that cannot be compared is not."""
    tol = SETTLING_TOL.get(change["field"])
    old, new = change["old"], change["new"]
    if tol is None or since is None or change["date"] < since or old is None or new is None:
        return False
    a, b = float(old), float(new)
    return math.isfinite(a) and math.isfinite(b) and a > 0 and b > 0 and abs(b / a - 1) <= tol + 1e-9


def unread_revision(change: Mapping, volume_agrees: Iterable[str] = ()) -> bool:
    """Can this changed value of a bar older than UNREAD_AFTER_DAYS (from the day it was seen) reach no decision?
    A close always can. A volume can through the split check (`daily_check.check_adjustment`), unless Alpaca's adjusted
    series moved with it on that day (`volume_agrees`, ISO dates, from `volume_moved_together`)."""
    seen = datetime.fromisoformat(change["seen_at"]).astimezone(ET).date()
    if date.fromisoformat(change["date"]) >= seen - timedelta(days=UNREAD_AFTER_DAYS) or change["field"] == "c":
        return False
    return change["field"] != "v" or change["date"] in set(volume_agrees)


def volume_moved_together(raw_old: pa.Table, raw_new: pa.Table, ref_old: pa.Table | None,
                          ref_new: pa.Table | None) -> set[str]:
    """The days (ISO) whose raw / adjusted volume is the same before and after this download, within UNREAD_VOLUME_TOL:
    for the split check nothing changed there. A missing series, day or volume, or another split basis: not in it."""
    if ref_old is None or ref_new is None:
        return set()
    a, b, x, y = (dict(zip(t.column("date").to_pylist(), t.column("v").to_pylist(), strict=True))
                  for t in (raw_old, raw_new, ref_old, ref_new))
    out = set()
    for d in a.keys() & b.keys() & x.keys() & y.keys():
        v = [float(m[d]) if m[d] is not None else math.nan for m in (a, b, x, y)]
        if all(math.isfinite(k) and k > 0 for k in v) and abs((v[1] / v[3]) / (v[0] / v[2]) - 1) <= UNREAD_VOLUME_TOL:
            out.add(d.isoformat())
    return out


def routine_count(stored: pa.Table, changes: Sequence[Mapping], volume_agrees: Iterable[str] = ()) -> int:
    """#2024: how many of `changes` to the `stored` bars are routine, or too old to reach a decision
    (`unread_revision`)."""
    if not changes:
        return 0
    newest = sorted(stored.column("date").to_pylist())[-SETTLING_SESSIONS:]
    since = newest[0].isoformat() if newest else None
    agrees = set(volume_agrees)
    return sum(routine_revision(c, since) or unread_revision(c, agrees) for c in changes)


def append_revisions(root: Path, rows: Sequence[Mapping]) -> int:
    if not rows:
        return 0
    p = revisions_path(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    new = not p.exists()
    with p.open("a", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=REVISION_COLUMNS)
        if new:
            w.writeheader()
        w.writerows(rows)
    return len(rows)


def read_revisions(root: Path) -> list[dict]:
    p = revisions_path(root)
    if not p.exists():
        return []
    with p.open(newline="") as fh:
        return list(csv.DictReader(fh))


def pending_path(root: Path) -> Path:
    """#2029: the revisions no finished run has judged yet: {key: [values, of these routine]}."""
    return Path(root) / "check" / "revisions_pending.json"


def read_pending(root: Path) -> tuple[dict[str, int], dict[str, int]]:
    """#2029: (values, routine values) by key since the last run that judged them. A file that cannot be read counts as
    a mass revision: fail closed, a person looks at revisions.csv."""
    p = pending_path(root)
    if not p.exists():
        return {}, {}
    try:
        doc = {str(k): (int(v), int(r)) for k, (v, r) in json.loads(p.read_text()).items()}
    except (OSError, ValueError, TypeError, AttributeError):
        return {f"unreadable {p.name}": REVISION_ALARM + 1}, {}
    return {k: v for k, (v, _) in doc.items()}, {k: r for k, (_, r) in doc.items()}


def add_pending(root: Path, key: str, revised: int, routine: int) -> None:
    """#2029 (audit 8, D8-7): count a key's revisions on disk before its file is replaced. The next run compares with
    the new values and sees nothing, so a run that stops (an HTTP error, a kill) must leave its count behind."""
    if not revised:
        return
    values, settled = read_pending(root)
    values[key], settled[key] = values.get(key, 0) + revised, settled.get(key, 0) + routine
    _write_json(pending_path(root), {k: [v, settled.get(k, 0)] for k, v in values.items()})


def clear_pending(root: Path) -> None:
    pending_path(root).unlink(missing_ok=True)


def write_revisions_report(root: Path, now: datetime, by_key: Mapping[str, int],
                           routine: Mapping[str, int] | None = None, unread: Iterable[str] = ()) -> dict:
    """#1236: the run's revisions in one small file; verdict ALARM above REVISION_ALARM changed values that count.
    `values` and `keys` are all of them; `routine` (#2024, key -> how many of its values) are the vendor's settling of
    recent volumes or on bars too old for the live path (`unread_revision`), and do not count. Without it every value
    counts. D9-1: `unread`, keys the live path never reads (custom lists), are left out of all of it and named under
    `hand_picked`."""
    unread = set(unread)
    hand = {k: v for k, v in by_key.items() if k in unread and v}
    by_key = {k: v for k, v in by_key.items() if k not in unread}
    n = sum(by_key.values())
    counts = {k: v - (routine or {}).get(k, 0) for k, v in by_key.items()}
    counted = sum(counts.values())
    doc = {"at": now.astimezone(UTC).isoformat(timespec="seconds"), "values": n,
           "keys": sorted(k for k, v in by_key.items() if v), "alarm_above": REVISION_ALARM,
           "counted": counted, "counted_keys": sorted(k for k, v in counts.items() if v), "routine": n - counted,
           "hand_picked": hand, "verdict": "ALARM" if counted > REVISION_ALARM else "OK"}
    revisions_report_path(root).parent.mkdir(parents=True, exist_ok=True)
    _write_json(revisions_report_path(root), doc)
    return doc


def content_sha(table: pa.Table, schema: pa.Schema | None = None) -> str:
    """sha256 of a table's values (no file or schema metadata, no fetch times): the same rows give the same value."""
    import pyarrow.ipc as ipc

    t = table.replace_schema_metadata(None)
    if schema is not None:
        t = t.select(schema.names).cast(schema)
    t = t.combine_chunks()
    sink = pa.BufferOutputStream()
    with ipc.new_stream(sink, t.schema) as w:
        w.write_table(t)
    return hashlib.sha256(sink.getvalue().to_pybytes()).hexdigest()


def _file_sha(t: pa.Table, schema: pa.Schema) -> str:
    return content_sha(t, schema)


def store_fingerprint(root: Path, membership: Iterable[Path] | None = None) -> dict:
    """#1236 (audit 4, D4-2): one sha256 over what a decision reads from the store: each key's bar values (by key
    name), the action table's values and the membership files (sp500/*.csv and config/universe_history.yaml).
    Fetch times do not enter it: two stores with the same data have the same fingerprint, a revised bar changes it.
    {"sha256", "parts": {"bars", "actions", "membership"}}."""
    root = Path(root)
    h = hashlib.sha256()
    for key in store_keys(root):
        h.update(key.encode() + b"\0" + _file_sha(pq.read_table(bars_path(root, key)), BARS_SCHEMA).encode() + b"\n")
    bars = h.hexdigest()
    ap = actions_path(root)
    actions = _file_sha(pq.read_table(ap), ACTIONS_SCHEMA) if ap.exists() else ""
    if membership is None:
        pkg = Path(__file__).with_name("sp500")
        membership = [*sorted(pkg.glob("*.csv")), Path(__file__).resolve().parents[3] / "config" /
                      "universe_history.yaml"]
    m = hashlib.sha256()
    for f in membership:
        f = Path(f)
        m.update(f.name.encode() + b"\0" + (f.read_bytes() if f.exists() else b"") + b"\n")
    parts = {"bars": bars, "actions": actions, "membership": m.hexdigest()}
    total = hashlib.sha256("|".join(f"{k}={v}" for k, v in sorted(parts.items())).encode()).hexdigest()
    return {"sha256": total, "parts": parts}


def actions_history_dir(root: Path) -> Path:
    """#1236: earlier action tables, one file each, kept when a nightly table differs from the one before."""
    return Path(root) / "actions_history"


# ---------------------------------------------------------------- #851 (D-8): a rename the vendor does not carry


def _join(new: pa.Table, old: pa.Table, until: date) -> tuple[pa.Table, int]:
    """Rows of `old` dated <= until, then rows of `new` dated after it (sorted, one per session)."""
    import pyarrow.compute as pc

    lim = pa.scalar(until, pa.date32())
    pre = old.select(new.schema.names).cast(new.schema).filter(pc.less_equal(old.column("date"), lim))
    own = new.filter(pc.greater(new.column("date"), lim))
    return pa.concat_tables([pre, own]), pre.num_rows


def join_predecessor(root: Path, key: str, old_key: str, until: date) -> dict | None:
    """#851 (audit 3, D-8): make the stored series of `key` the company's whole history across a rename the vendor
    does not carry: for sessions <= `until` (the old ticker's last day) the bars of `old_key` (a key asked as of a
    date in the old ticker's life), after it the key's own bars. The key's own bars dated <= until (WBD's
    when-issued days beside DISCA's last week) are left out; each bar keeps its own `available_ts`. The adjusted
    reference (`ref_all`) is joined the same way when both keys have one. Idempotent: an already joined file is not
    written again. The footer records the join (`joined`: old key, until, rows) so a later download of `key` is
    measured by its own rows (`fetch_key`'s shorter check) and joined again by the same run.
    Returns None when either key has no bar file or the old key has no bar dated <= until; else
    {"key", "old_key", "until", "rows", "joined_rows", "first", "last", "written"}."""
    root = Path(root)
    p, q = bars_path(root, key), bars_path(root, old_key)
    if not (p.exists() and q.exists()):
        return None
    meta = read_meta(p)
    table, n_pre = _join(pq.read_table(p, schema=BARS_SCHEMA), pq.read_table(q, schema=BARS_SCHEMA), until)
    if not n_pre:
        return None
    days = table.column("date").to_pylist()
    info = {"key": old_key, "until": until.isoformat(), "rows": n_pre}
    out = {"key": key, "old_key": old_key, "until": until.isoformat(), "rows": table.num_rows,
           "joined_rows": n_pre, "first": days[0].isoformat(), "last": days[-1].isoformat(), "written": False}
    if meta.get("joined") == info and meta.get("rows") == table.num_rows and meta.get("first") == out["first"]:
        return out
    rp, rq = ref_path(root, key), ref_path(root, old_key)
    if rp.exists() and rq.exists():
        rmeta = read_meta(rp)
        ref, n_ref = _join(pq.read_table(rp, schema=REF_SCHEMA), pq.read_table(rq, schema=REF_SCHEMA), until)
        write_table(ref, rp, {**rmeta, "rows": ref.num_rows, "joined": {**info, "rows": n_ref}})
    write_table(table, p, {**meta, "first": out["first"], "last": out["last"], "rows": table.num_rows,
                           "joined": info})
    out["written"] = True
    return out


def own_rows(meta: dict) -> int:
    """#851: the rows of a stored file that came with its own key's answer (a joined file's old-key rows left out)."""
    joined = meta.get("joined") or {}
    return int(meta.get("rows") or 0) - int(joined.get("rows") or 0)


def write_holes(root: Path) -> int:
    """Rebuild holes.csv from the `.empty` markers. Returns the number of holes."""
    root = Path(root)
    rows = [read_hole(p) for p in sorted((root / "bars").glob("symbol=*.empty"))]
    cols = ["key", "symbol", "asof", "reason", "http", "first_returned", "last_returned", "checked_at"]
    path = holes_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = _tmp(path)
    with tmp.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(cols)
        for r in rows:
            w.writerow(["" if r.get(c) is None else r.get(c) for c in cols])
    os.replace(tmp, path)
    return len(rows)


# ---------------------------------------------------------------- corporate actions


def _day(v) -> date | None:
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def _num(v) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return math.nan
    return x if math.isfinite(x) else math.nan


def _flag(v) -> bool:
    return v is True or str(v).strip().lower() == "true"  # some Alpaca APIs send these as "true" / "false"


def normalise_action(kind: str, r: dict) -> list[dict]:
    """One Alpaca row -> store rows (one per symbol it concerns), [] when it has no usable symbol, date or rate.
    Every field is read with `.get`: Alpaca omits fields it does not have (a split may lack `payable_date`)."""
    ratio = cash = math.nan
    symbols = [r.get("symbol")]
    when = _day(r.get("ex_date")) or _day(r.get("process_date"))
    if kind in ("forward_split", "reverse_split"):
        new, old = _num(r.get("new_rate")), _num(r.get("old_rate"))
        ratio = new / old if new > 0 and old > 0 else math.nan
    elif kind == "stock_dividend":
        ratio = stock_dividend_ratio(r) or math.nan  # R17-QA-1: the live record's reader too
    elif kind == "cash_dividend":
        cash = _num(r.get("rate"))
        cash = cash if cash > 0 else math.nan
    elif kind == "spin_off":
        symbols = [r.get("source_symbol") or r.get("symbol")]
    elif kind == "name_change":
        symbols = [r.get("old_symbol"), r.get("new_symbol")]
        when = _day(r.get("process_date")) or when
    elif kind in ("cash_merger", "stock_merger", "stock_and_cash_merger"):  # #1240: the acquired company's row
        symbols = [r.get("acquiree_symbol")]
        when = _day(r.get("effective_date")) or _day(r.get("process_date"))
        if kind != "stock_merger":
            cash = _num(r.get("rate"))
            cash = cash if cash > 0 else math.nan
        if kind != "cash_merger":
            new, old = _num(r.get("acquirer_rate")), _num(r.get("acquiree_rate"))
            ratio = new / old if new > 0 and old > 0 else math.nan
    elif kind == "redemption":
        cash = _num(r.get("rate"))
        cash = cash if cash > 0 else math.nan
    if when is None or (kind in SHARE_TYPES and not ratio > 0) or (kind == "cash_dividend" and not cash > 0):
        return []
    base = {"type": kind, "ex_date": when, "ratio": ratio, "cash": cash, "special": _flag(r.get("special")),
            "foreign": _flag(r.get("foreign")), "process_date": _day(r.get("process_date")),
            "record_date": _day(r.get("record_date")), "payable_date": _day(r.get("payable_date")),
            "cusip": str(r.get("cusip") or r.get("new_cusip") or r.get("source_cusip") or r.get("acquiree_cusip")
                         or ""),
            "id": str(r.get("id") or ""), "raw": json.dumps(r, sort_keys=True)}
    return [{**base, "symbol": str(s).upper()} for s in dict.fromkeys(symbols) if s]


def _ca_request(api, symbols: Sequence[str], start: date, end: date) -> tuple[list[dict], int, int]:
    rows: list[dict] = []
    pages = unusable = 0
    token = None
    while pages < MAX_PAGES:
        p = {"symbols": ",".join(symbols), "types": ",".join(CA_TYPES), "start": start.isoformat(),
             "end": end.isoformat(), "limit": CA_PAGE}
        if token:
            p["page_token"] = token
        d = api.get(CA_PATH, p)
        pages += 1
        block = d.get("corporate_actions") or {}
        if not isinstance(block, dict):
            raise ValueError("unexpected corporate-actions response: 'corporate_actions' is not an object of "
                             f"lists per type (got {type(block).__name__})")
        for name, items in block.items():
            kind = CA_ARRAYS.get(name)
            for r in items if kind and isinstance(items, list) else []:
                got = normalise_action(kind, r) if isinstance(r, dict) else []
                unusable += not got
                rows += got
        token = d.get("next_page_token")
        if not token:
            return rows, pages, unusable
    raise ValueError(f"the corporate actions did not end after {MAX_PAGES} pages")


def _years(start: date, end: date) -> list[tuple[date, date]]:
    return [(max(start, date(y, 1, 1)), min(end, date(y, 12, 31))) for y in range(start.year, end.year + 1)]


def fetch_actions(api, symbols: Sequence[str], start: date, today: date, chunk: int = CA_CHUNK,
                  log: Callable[[str], None] | None = None) -> tuple[list[dict], dict]:
    """Splits, stock dividends, cash dividends, spin-offs and name changes of `symbols`, from `start` to the
    actions already announced for the next months. Returns (rows not yet tied to a store key, request info).

    The documentation gives no maximum range and does not say whether a future `end` is allowed. So the first
    attempt is one range per chunk of symbols; if Alpaca answers 400 or 422 to that, the same symbols are asked
    again one calendar year at a time up to today, then once for the coming months (a refusal of that last
    request is noted, not fatal), and that mode is kept for the remaining chunks."""
    syms = sorted(dict.fromkeys(symbols))
    future = today + timedelta(days=CA_FUTURE_DAYS)
    rows: list[dict] = []
    info = {"requests": 0, "mode": "one_range", "future": "included", "unusable_rows": 0, "symbols": len(syms),
            "start": start.isoformat(), "end": future.isoformat()}

    def ask(part: Sequence[str], windows: Sequence[tuple[date, date]]) -> list[dict]:
        got: list[dict] = []
        for a, b in windows:
            info["requests"] += 1  # counted before the call, so a refused request is counted too
            r, pages, bad = _ca_request(api, part, a, b)
            got += r
            info["requests"] += pages - 1
            info["unusable_rows"] += bad
        return got

    for i in range(0, len(syms), chunk):
        part = syms[i:i + chunk]
        got = None
        if info["mode"] == "one_range":
            try:
                got = ask(part, [(start, future)])
            except HttpError as e:
                if e.status not in (400, 422):
                    raise
                info["mode"] = "yearly_windows"
                if log:
                    log(f"corporate actions: HTTP {e.status} for the single range {start} -> {future}; "
                        "asking one calendar year at a time instead")
        if got is None:
            got = ask(part, _years(start, today))
            if info["future"] != "refused":
                try:
                    got += ask(part, [(today + timedelta(days=1), future)])
                except HttpError as e:
                    if e.status not in (400, 422):
                        raise
                    info.update(future="refused", end=today.isoformat())
        rows += got
        if log:
            log(f"corporate actions: {min(i + chunk, len(syms))}/{len(syms)} symbols, {len(rows)} rows")
    return rows, info


@dataclass
class Span:
    """What the store holds for one key: the plain ticker and the first and last session of its bars."""

    key: str
    symbol: str
    first: date
    last: date
    ended: bool  # the series stopped (delisted or acquired): later actions under this ticker are another company's


def store_spans(root: Path) -> list[Span]:
    out = []
    for key in store_keys(root):
        m = read_meta(bars_path(root, key))
        try:
            first, last, through = (date.fromisoformat(m[k]) for k in ("first", "last", "through"))
        except (KeyError, TypeError, ValueError):
            continue
        out.append(Span(key, m.get("symbol") or key.partition("@")[0], first, last, _dead(last, through)))
    return out


# #851 (audit 3, D-9): the informational rows (a name change is dated on its process day, a spin-off on its own) may
# carry the old or the new ticker a few days either side of a rename; prices are adjusted by the exact ticker only
INFO_SLACK_DAYS = 10


def owns(periods: Sequence, symbol: str, day: date, kind: str) -> bool:
    """#851: is an action of `symbol` dated `day` one of the company whose ticker periods are `periods`
    (`sp500_pit.TickerPeriod`: symbol, first, last)? Adjusting rows need the exact ticker of that day."""
    slack = 0 if kind in ADJUSTING_TYPES else INFO_SLACK_DAYS
    return any(p.symbol == symbol and p.covers(day, slack) for p in periods)


def attribute_actions(rows: Iterable[dict], spans: Iterable[Span],
                      periods: Mapping[str, Sequence] | None = None) -> list[dict]:
    """Tie each action to the store keys whose bars it can affect, and flag repeats.

    #851 (audit 3, D-9): `periods` (key -> the ticker periods of the company the key denotes,
    `sp500_pit.Membership.ticker_periods`) joins by company instead of by ticker string: an action goes to such a
    key when its symbol was the company's ticker on the action's date, so ELV gets ANTM's dividends of 2016-2022
    and META no longer gets the actions of the ETF that used the ticker META before Meta Platforms. A key without
    periods (SPY, the sector ETFs, a name of no index member) is joined by its ticker as below.

    A ticker can belong to different companies over time (DOW before 2017 and DOW since 2019), and Alpaca's rows
    carry only the ticker. So an action goes to a key when the ticker matches and its ex-date lies inside that
    key's bars: after the first bar (there is nothing earlier to adjust) and, for a series that has ended, not
    after its last bar. Spin-offs and name changes are information and are kept from the first bar on.

    Alpaca sometimes lists one payment twice (two ids, often two CUSIPs). Rows with the same key, type, ex-date,
    amount and special flag as an earlier row get `dup=True`; nothing is deleted."""
    periods = periods or {}
    by_symbol: dict[str, list[Span]] = {}
    for s in spans:
        for sym in dict.fromkeys(p.symbol for p in periods[s.key]) if periods.get(s.key) else (s.symbol,):
            by_symbol.setdefault(sym, []).append(s)
    out: list[dict] = []
    for r in rows:
        for s in by_symbol.get(r["symbol"], []):
            e = r["ex_date"]
            if periods.get(s.key) and not owns(periods[s.key], r["symbol"], e, r["type"]):
                continue
            lo_ok = e > s.first if r["type"] in ADJUSTING_TYPES else e >= s.first
            # #1240: an end action (merger, removal) comes on or just after the last bar of the series it ends
            upto = s.last + timedelta(days=END_SLACK_DAYS) if r["type"] in END_TYPES else s.last
            if lo_ok and (not s.ended or e <= upto):
                out.append({**r, "key": s.key})
    out.sort(key=lambda r: (r["key"], r["ex_date"], r["type"], r["id"], r["cusip"], r["raw"]))
    seen: set[tuple] = set()
    exact: set[tuple] = set()
    kept: list[dict] = []
    for r in out:
        if (r["key"], r["raw"]) in exact:  # the very same row twice (overlapping pages or windows)
            continue
        exact.add((r["key"], r["raw"]))
        amount = r["cash"] if r["type"] == "cash_dividend" else r["ratio"]
        ident = (r["key"], r["type"], r["ex_date"], None if math.isnan(amount) else round(amount, 9), r["special"])
        r["dup"] = r["type"] in ADJUSTING_TYPES and ident in seen
        seen.add(ident)
        kept.append(r)
    return kept


def _close_on_or_before(root: Path, key: str, day: date) -> float | None:
    p = bars_path(root, key)
    if not p.exists():
        return None
    t = pq.read_table(p, columns=["date", "c"])
    best = None
    for d, c in zip(t.column("date").to_pylist(), t.column("c").to_pylist(), strict=True):
        if d <= day:
            best = c
    return best


def end_outcomes(root: Path, now: datetime | None = None) -> list[dict]:
    """#1240 (audit 4, D4-6): the outcome of each ended series (`Span.ended`) that has an end action in the stored
    table: {"key", "type", "date", "last_bar", "last_close", "terminal_return", "outcome"}. The terminal return is
    booked at the last bar (the hole policy): cash paid / last close - 1 for a cash merger or a redemption; the
    acquirer's shares at its close on or before the action's date, plus any cash, / last close - 1 for a stock or
    stock-and-cash merger (0.0, valued at the last price, when the acquirer is not in the store); -1 for a
    worthless removal. The latest end action of a key counts. A live series is never given an outcome."""
    root = Path(root)
    ap = actions_path(root)
    if not ap.exists():
        return []
    acts = [r for r in pq.read_table(ap).to_pylist() if r["type"] in END_TYPES]
    ended = {s.key: s for s in store_spans(root) if s.ended}
    latest: dict[str, dict] = {}
    for r in sorted(acts, key=lambda r: (r["ex_date"], r["id"] or "")):
        if r["key"] in ended:
            latest[r["key"]] = r
    out = []
    for key, r in sorted(latest.items()):
        s = ended[key]
        last_close = _close_on_or_before(root, key, s.last)
        if not last_close or last_close <= 0:
            continue
        kind, cash, ratio = r["type"], r["cash"], r["ratio"]
        cash = 0.0 if cash is None or math.isnan(cash) else float(cash)
        if kind == "worthless_removal":
            tr, why = -1.0, "worthless removal"
        elif kind in ("cash_merger", "redemption"):
            if cash <= 0:
                continue
            tr, why = cash / last_close - 1.0, f"{kind.replace('_', ' ')}: {cash:g} a share in cash"
        else:
            try:
                acquirer = str(json.loads(r["raw"] or "{}").get("acquirer_symbol") or "")
            except ValueError:
                acquirer = ""
            px = _close_on_or_before(root, acquirer, r["ex_date"]) if acquirer else None
            if ratio is None or math.isnan(ratio) or px is None:
                tr = 0.0
                why = (f"{kind.replace('_', ' ')} into {acquirer or 'an unnamed acquirer'}: valued at the last "
                       "price (acquirer not in the store)")
            else:
                tr = (ratio * px + cash) / last_close - 1.0
                why = (f"{kind.replace('_', ' ')}: {ratio:g} {acquirer} a share"
                       + (f" plus {cash:g} in cash" if cash else ""))
        out.append({"key": key, "type": kind, "date": r["ex_date"].isoformat(), "last_bar": s.last.isoformat(),
                    "last_close": last_close, "terminal_return": max(-1.0, tr), "outcome": why})
    return out


def actions_table(rows: Sequence[dict]) -> pa.Table:
    return pa.table({f.name: pa.array([r[f.name] for r in rows], f.type) for f in ACTIONS_SCHEMA},
                    schema=ACTIONS_SCHEMA)


FIXES = Path(__file__).with_name("corporate_action_fixes.csv")


def load_fixes(path: str | Path | None = None) -> list[dict]:
    """The verified actions Alpaca's table lacks for a key (corporate_action_fixes.csv, '#' lines are comments), as
    table rows: id `kaibot-fix:<n>`, the source URL kept in `raw`."""
    p = Path(path) if path is not None else FIXES
    with p.open(newline="") as fh:
        lines = [ln for ln in fh if ln.strip() and not ln.lstrip().startswith("#")]
    out = []
    for n, r in enumerate(csv.DictReader(lines), 1):
        kind, ratio = r["type"].strip(), float(r["ratio"])
        if kind not in SHARE_TYPES or not ratio > 0 or not r["source"].startswith("https://"):
            raise ValueError(f"{p}: fix {n} is not a share action with a ratio and an https source: {r}")
        ex = date.fromisoformat(r["ex_date"].strip())
        out.append({"key": r["key"].strip(), "symbol": r["key"].strip().partition("@")[0], "type": kind,
                    "ex_date": ex, "ratio": ratio, "cash": math.nan, "special": False, "foreign": False,
                    "process_date": ex, "record_date": None, "payable_date": None, "cusip": "",
                    "id": f"kaibot-fix:{n}", "dup": False, "source": r["source"].strip(),
                    "raw": json.dumps({"source": r["source"].strip(), "note": r.get("note", "")}, sort_keys=True)})
    return out


FIX_NEAR_DAYS = 7  # QA-Ops (#264): Alpaca may date the same action a session or two apart from the filing


def _same_action(r: Mapping, f: Mapping) -> bool:
    """Alpaca's row `r` is the fix `f` itself: the same key and a share action of the same ratio (within 1%) dated
    within FIX_NEAR_DAYS. Then the fix stays out, so a split is never applied twice once Alpaca lists it."""
    if r["key"] != f["key"]:
        return False
    try:
        near = abs((r["ex_date"] - f["ex_date"]).days) <= FIX_NEAR_DAYS
        ratio = float(r["ratio"])
    except (TypeError, ValueError):
        return False
    return near and ratio > 0 and abs(ratio / float(f["ratio"]) - 1.0) <= 0.01


def with_fixes(kept: Sequence[dict], spans: Iterable[Span], fixes: Sequence[dict]) -> list[dict]:
    """`kept` plus each fix whose key is in the store, whose ex-date lies inside that key's bars (as for Alpaca's
    rows: after the first bar, not after the last of an ended series), and that Alpaca does not list itself (same
    key, a share action of the same ratio within FIX_NEAR_DAYS, not a repeat)."""
    span = {s.key: s for s in spans}
    have = [r for r in kept if not r.get("dup") and r["type"] in SHARE_TYPES]
    out = list(kept)
    for f in fixes:
        s = span.get(f["key"])
        if s is None or not f["ex_date"] > s.first or (s.ended and f["ex_date"] > s.last):
            continue
        if any(_same_action(r, f) for r in have):
            continue
        out.append(dict(f))
    out.sort(key=lambda r: (r["key"], r["ex_date"], r["type"], r["id"], r["cusip"], r["raw"]))
    return out


def without_refused(kept: Sequence[dict], refused: Mapping[tuple[str, str, date, str], tuple[float, str]],
                    log: Callable[[str], None] | None = None) -> tuple[list[dict], int]:
    """(`kept` with each reviewed false record marked `dup`, so every reader skips it, how many). The row stays in the
    table as Alpaca sent it, and each is said. A record whose ratio is no longer the refused one was corrected: it is
    applied. R18-ENGINE-3: a cash dividend goes by its cash, and only while the dividend's other record is there."""
    out, n = [], 0
    for r in kept:
        amount, source = refused.get((r["key"], r["type"], r["ex_date"], r["id"]), (math.nan, ""))
        if r["type"] == "cash_dividend":
            if abs(r["cash"] - amount) <= 1e-9 and any(
                    (o["key"], o["type"], o["ex_date"]) == (r["key"], r["type"], r["ex_date"]) and o["id"] != r["id"]
                    and abs(o["cash"] - amount) <= 1e-9 and not o["dup"] for o in kept):
                r, n = {**r, "dup": True}, n + 1
                if log is not None:
                    log(f"corporate actions: {r['key']} cash dividend of {r['ex_date']} (${r['cash']:g}, {r['id']}) is "
                        "Alpaca's second record of one dividend (corporate_action_refused.csv): not applied. Source: "
                        f"{source}")
        elif abs(r["ratio"] - amount) <= 1e-9:
            r, n = {**r, "dup": True}, n + 1
            if log is not None:
                log(f"corporate actions: {r['key']} {r['type']} of {r['ex_date']} (ratio {r['ratio']:g}) is not an "
                    f"action of this share (corporate_action_refused.csv): not applied. Source: {source}")
        out.append(r)
    return out, n


def sync_actions(api, root: Path, start: date, now: datetime, chunk: int = CA_CHUNK,
                 log: Callable[[str], None] | None = None,
                 periods: Callable[[Sequence[Span]], Mapping[str, Sequence]] | None = None) -> dict:
    """Fetch the corporate actions of every key in the store and replace the table (small: always all of it).

    #851: `periods` (spans -> key -> ticker periods, `sp500_pit.action_periods`) asks the actions of every ticker
    a key's company was listed under and joins them by company (`attribute_actions`)."""
    root = Path(root)
    spans = store_spans(root)
    today = now.astimezone(ET).date()
    per = dict(periods(spans)) if periods is not None else {}
    symbols = [s.symbol for s in spans] + [p.symbol for ps in per.values() for p in ps]
    rows, info = fetch_actions(api, symbols, start, today, chunk, log)
    kept = attribute_actions(rows, spans, per)
    info["by_company"] = len(per)
    kept, info["refused"] = without_refused(kept, load_refused(), log)
    n_alpaca = len(kept)
    kept = with_fixes(kept, spans, load_fixes())
    by_type: dict[str, int] = {}
    for r in kept:
        by_type[r["type"]] = by_type.get(r["type"], 0) + 1
    ex = [r["ex_date"] for r in kept if r["type"] in ADJUSTING_TYPES]
    info.update(rows=len(kept), fixes=len(kept) - n_alpaca, by_type=by_type,
                duplicates=sum(r["dup"] for r in kept) - info["refused"],
                first_ex_date=min(ex).isoformat() if ex else None, last_ex_date=max(ex).isoformat() if ex else None,
                fetched_at=now.astimezone(UTC).isoformat(timespec="seconds"), schema=SCHEMA_VERSION)
    table = actions_table(kept)
    info["content_sha"] = content_sha(table, ACTIONS_SCHEMA)
    _keep_previous_actions(root, info["content_sha"])
    write_table(table, actions_path(root), info)
    return info


def _keep_previous_actions(root: Path, new_sha: str) -> Path | None:
    """#1236 (audit 4, D4-2): before the table is replaced, keep the stored one under actions_history/ when its
    values differ from the new one (named by when it was fetched), so a re-dated or re-stated action has a record."""
    p = actions_path(root)
    if not p.exists():
        return None
    meta = read_meta(p)
    try:
        old_sha = meta.get("content_sha") or content_sha(pq.read_table(p), ACTIONS_SCHEMA)
    except (OSError, pa.ArrowInvalid, KeyError):
        old_sha = ""
    if old_sha == new_sha:
        return None
    stamp = str(meta.get("fetched_at") or "unknown").replace(":", "-").replace("+00-00", "Z")
    dest = actions_history_dir(root) / f"corporate_actions.{stamp}.parquet"
    dest.parent.mkdir(parents=True, exist_ok=True)
    import shutil

    shutil.copy2(p, dest)
    return dest


# ---------------------------------------------------------------- status


@dataclass
class Status:
    keys: int = 0
    rows: int = 0
    first: str = ""
    last: str = ""
    references: int = 0
    holes: int = 0
    actions: dict = field(default_factory=dict)
    bytes: int = 0


def store_status(root: Path) -> Status:
    root = Path(root)
    st = Status()
    for key in store_keys(root):
        m = read_meta(bars_path(root, key))
        st.keys += 1
        st.rows += int(m.get("rows", 0))
        st.first = min(filter(None, (st.first, m.get("first", ""))), default="")
        st.last = max(st.last, m.get("last", ""))
    st.references = len(list((root / "ref_all").glob("symbol=*.parquet")))
    st.holes = len(list((root / "bars").glob("symbol=*.empty")))
    st.actions = read_meta(actions_path(root))
    st.bytes = sum(f.stat().st_size for f in root.rglob("*") if f.is_file()) if root.exists() else 0
    return st
