"""Integrity of the daily bars themselves (issue #169; the store is story S84, #124). Offline and read-only.

`kaibot.ingest.daily_check` compares the store with other sources (the minute history, Alpaca's adjusted bars).
This module checks each stored series on its own, so a bad bar is found before it reaches the multi-day harness:

errors (the bar cannot be used as it is)
    bad_price        open, high, low or close missing, not finite, or not above zero
    ohlc_order       high below the open, close or low, or low above the open, close or high
    bad_volume       volume missing, not finite or negative
    duplicate_date   the same session twice in one file
    unsorted         dates not in increasing order
    not_a_session    a bar on a day that is not an NYSE regular session (`kaibot.ingest.nyse_sessions`)
    early_available  `available_ts` missing, or earlier than 15 minutes after that session's close: a reader
                     keyed on `available_ts <= decision_ts` could see the bar before it was complete (point in time)
warnings (worth a look, often real)
    missing_sessions NYSE sessions inside the key's first..last span with no bar (one row per run; a halt, or a
                     hole in the download)
    stale            STALE_RUN or more consecutive flat bars (open = high = low = close, unchanged from the bar
                     before): a halt or a stale feed (one row per run)
    jump             close-to-close move beyond JUMP (up or down) with no split, stock dividend or spin-off of
                     that key landing on the bar (a missing corporate action, or a bad print)
    zero_volume      a bar with no shares traded
    volume_bound     #851 (D-21): volume above daily_store.VOLUME_BOUND (50) times the median of the bars before
                     it, on one share basis: the readers keep the bar and its prices and read its volume as unknown
                     (`DailyStore.bars`, `panel`; D6-3 #1524: before, they dropped the bar, a real crash's included)
    off_stamp        `available_ts` is not the store's own stamp for that session (see below), but not early
                     enough to be an error: a bar written by another tool, or a stamp rule that has drifted

The point-in-time reference is the stamp the store itself writes: `daily_bars.bars_table` sets `available_ts` to
`COMPLETE_AT` (20:15 ET) of the session date, because extended hours add to a day's volume until 20:00 ET; the live
daily path (`engine/live_daily.py`) and the multi-day harness treat a bar as complete from that time. The hard floor
is the session's close plus 15 minutes (16:15 ET, 13:15 ET on early-close days; SIP is free only when 15 minutes
old): a stamp before it is an error, a stamp at or after it that differs from 20:15 ET is `off_stamp`. A store
written by `bars_table` therefore never trips either check.

Outputs under <data>/daily/check: integrity.csv (every finding), integrity_summary.csv (one verdict per key:
clean, warn or error), integrity.txt (plain words).

The live daily path (engine/live_daily.StoreLoader, only with KAIBOT_MULTIDAY=on) asks `StoreGate` before each
evening's decision, on the keys that view loads only, over its look-back: see `live_verdict` for what drops one
stock and what stops every decision, and docs/ops/daily_bars.md for what to do. Warnings never block.

Exit codes of `scripts/fetch_daily.py --check` (and so of the nightly refresh, scripts/fetch_daily.sh): 0 when no
error lies inside the live window, 3 when one does, 1 when there is no store. The live window is the live daily
path's look-back (`LIVE_WINDOW_DAYS`, engine/live_daily.StoreLoader.LOOKBACK_DAYS) before the store's last session:
an error older than that is never read by the engine, so it is listed as an old finding (with a count) and does not
make the nightly job report FAILED.
"""

from __future__ import annotations

import csv
import logging
import os
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from functools import cache
from pathlib import Path

import numpy as np
import pandas as pd

from kaibot.ingest import nyse_sessions
from kaibot.ingest.alpaca_history import ET
from kaibot.ingest.daily_bars import COMPLETE_AT, SHARE_TYPES, bars_path
from kaibot.ingest.daily_store import DailyStore, volume_outliers

log = logging.getLogger(__name__)

LIVE_WINDOW_DAYS = 600  # = engine/live_daily.StoreLoader.LOOKBACK_DAYS (a test pins it)
JUMP = 0.5  # |close / previous close - 1| above this is a jump
STALE_RUN = 5  # this many flat, unchanged bars in a row
AVAILABLE_AFTER = timedelta(minutes=15)  # SIP history is free and complete only once it is 15 minutes old
REL_TOL = 1e-9  # float noise allowed in the high / low ordering
EXPLAINS_JUMP = (*SHARE_TYPES, "spin_off")
ERRORS = ("bad_price", "ohlc_order", "bad_volume", "duplicate_date", "unsorted", "not_a_session", "early_available")
WARNINGS = ("missing_sessions", "stale", "jump", "zero_volume", "off_stamp", "volume_bound")
FINDING_COLUMNS = ["key", "date", "severity", "kind", "detail"]
SUMMARY_COLUMNS = ["key", "verdict", "bars", "first", "last", "errors", "warnings", *ERRORS, *WARNINGS]


@cache
def _due(d: date) -> np.datetime64:
    """Earliest allowed `available_ts` of session `d` (naive UTC, seconds): its close plus AVAILABLE_AFTER. Cached,
    since every key of the store asks for the same few thousand sessions."""
    return np.datetime64((nyse_sessions.close_utc(d) + AVAILABLE_AFTER).replace(tzinfo=None), "s")


@cache
def _stamp(d: date) -> np.datetime64:
    """The `available_ts` the store itself writes for session `d` (naive UTC, seconds): COMPLETE_AT ET that day."""
    return np.datetime64(datetime.combine(d, COMPLETE_AT, ET).astimezone(UTC).replace(tzinfo=None), "s")


def _finding(key: str, day, kind: str, detail: str = "") -> dict:
    return {"key": key, "date": str(np.datetime64(day, "D")), "severity": "error" if kind in ERRORS else "warn",
            "kind": kind, "detail": detail}


def _runs(mask: np.ndarray) -> list[tuple[int, int]]:
    """(start, end) index pairs, end inclusive, of each run of True in `mask`."""
    m = np.concatenate([[False], np.asarray(mask, dtype=bool), [False]])
    d = np.diff(m.astype(np.int8))
    return list(zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1) - 1, strict=True))


def _num(df: pd.DataFrame, col: str) -> np.ndarray:
    return pd.to_numeric(df[col], errors="coerce").to_numpy(dtype=float) if col in df else np.full(len(df), np.nan)


def check_bars(key: str, bars: pd.DataFrame, actions: pd.DataFrame | None = None, *,
               calendar: np.ndarray | None = None, due: Callable[[date], np.datetime64] | None = None) -> list[dict]:
    """Every finding for one key's raw bars (columns of `DailyStore.bars`). `actions` are that key's corporate
    actions (columns type, ex_date); without them every large move is reported as a jump. `calendar` (sorted
    datetime64[D] sessions) replaces the NYSE rule calendar and `due(d)` the earliest allowed `available_ts` of
    session d (default: its close plus 15 minutes); the live gate passes SPY's sessions and the store's own stamp."""
    out: list[dict] = []
    if not len(bars):
        return out
    dates = np.asarray(bars["date"]).astype("datetime64[D]")
    o, h, lo, c, v = (_num(bars, k) for k in ("o", "h", "l", "c", "v"))

    # --- order and uniqueness of dates (reported on the raw order, then checked on the sorted series)
    back = np.flatnonzero(np.diff(dates) < np.timedelta64(0, "D"))
    for i in back:
        out.append(_finding(key, dates[i + 1], "unsorted", f"after {dates[i]}"))
    order = np.argsort(dates, kind="stable")
    dates, o, h, lo, c, v = dates[order], o[order], h[order], lo[order], c[order], v[order]
    dup = np.flatnonzero(np.diff(dates) == np.timedelta64(0, "D"))
    for i in dup:
        out.append(_finding(key, dates[i + 1], "duplicate_date"))

    # --- prices and volume
    px = np.vstack([o, h, lo, c])
    bad_px = ~(np.isfinite(px) & (px > 0)).all(axis=0)
    for i in np.flatnonzero(bad_px):
        out.append(_finding(key, dates[i], "bad_price", f"o={o[i]} h={h[i]} l={lo[i]} c={c[i]}"))
    ok = ~bad_px
    top, bottom = np.fmax(np.fmax(o, c), lo), np.fmin(np.fmin(o, c), h)
    wrong = ok & ((h < top * (1 - REL_TOL)) | (lo > bottom * (1 + REL_TOL)))
    for i in np.flatnonzero(wrong):
        out.append(_finding(key, dates[i], "ohlc_order", f"o={o[i]} h={h[i]} l={lo[i]} c={c[i]}"))
    for i in np.flatnonzero(~(np.isfinite(v) & (v >= 0))):
        out.append(_finding(key, dates[i], "bad_volume", f"v={v[i]}"))
    for i in np.flatnonzero(v == 0):
        out.append(_finding(key, dates[i], "zero_volume"))
    share = [] if actions is None or not len(actions) or "ratio" not in actions else [
        (ex, r, np.nan) for ex, r, t in zip(np.asarray(actions["ex_date"]).astype("datetime64[D]"),
                                            pd.to_numeric(actions["ratio"], errors="coerce"), actions["type"],
                                            strict=True) if t in SHARE_TYPES]
    over, mult = volume_outliers(dates, v, share)
    for i in np.flatnonzero(over):
        out.append(_finding(key, dates[i], "volume_bound",
                            f"v={v[i]:.0f}, {mult[i]:.0f}x the median of the bars before it: the readers keep the bar, "
                            "its volume read as unknown"))

    # --- the NYSE calendar
    first, last = dates[0].astype(object), dates[-1].astype(object)
    if calendar is None:
        cal = np.array(nyse_sessions.sessions(first, last), dtype="datetime64[D]")
    else:
        cal = np.asarray(calendar, dtype="datetime64[D]")
        cal = cal[(cal >= dates[0]) & (cal <= dates[-1])]
    for i in np.flatnonzero(~np.isin(dates, cal)):
        out.append(_finding(key, dates[i], "not_a_session", f"weekday {dates[i].astype(object):%a}"))
    missing = ~np.isin(cal, dates)
    for a, b in _runs(missing):
        n = b - a + 1
        out.append(_finding(key, cal[a], "missing_sessions",
                            f"{n} session{'s' if n > 1 else ''} through {cal[b]}" if n > 1 else "1 session"))

    # --- point in time: a bar must not be stamped as known before its session was over
    if "available_ts" in bars and len(cal):
        ts = (pd.to_datetime(bars["available_ts"], utc=True).dt.tz_convert(None).to_numpy()
              .astype("datetime64[s]")[order])  # UTC, NaT where missing
        on_cal = np.isin(dates, cal)  # off-calendar bars are already errors above: no close to compare with
        cal_o = cal.astype(object)
        floor = np.array([(due or _due)(d) for d in cal_o], dtype="datetime64[s]")
        stamp = np.array([_stamp(d) for d in cal_o], dtype="datetime64[s]")
        j = np.clip(np.searchsorted(cal, dates), 0, len(cal) - 1)
        early = on_cal & (np.isnat(ts) | (ts < floor[j]))
        off = on_cal & ~early & (ts != stamp[j])
        for i in np.flatnonzero(early | off):
            if early[i]:
                out.append(_finding(key, dates[i], "early_available",
                                    f"available_ts {ts[i]} is before {floor[j[i]]} UTC"))
            else:
                out.append(_finding(key, dates[i], "off_stamp",
                                    f"available_ts {ts[i]} UTC, the store writes {stamp[j[i]]} UTC"))

    # --- flat, unchanged runs
    flat = ok & (o == h) & (h == lo) & (lo == c)
    same = np.zeros(len(c), dtype=bool)
    same[1:] = flat[1:] & (c[1:] == c[:-1])
    if len(same):
        same[0] = False
    for a, b in _runs(same):
        a = a - 1 if a > 0 and flat[a - 1] else a  # the run starts at the first flat bar of the price
        if b - a + 1 >= STALE_RUN:
            out.append(_finding(key, dates[a], "stale", f"{b - a + 1} flat bars at {c[a]} through {dates[b]}"))

    # --- large moves no corporate action explains
    explained = set()
    if actions is not None and len(actions):
        acts = actions[actions["type"].isin(EXPLAINS_JUMP)]
        for ex in np.asarray(acts["ex_date"]).astype("datetime64[D]"):
            k = int(np.searchsorted(dates, ex))
            if k < len(dates):
                explained.add(k)
    good = np.flatnonzero(ok)
    for p, i in zip(good[:-1], good[1:], strict=True):
        r = c[i] / c[p] - 1.0
        if abs(r) > JUMP and not any(k in explained for k in range(p + 1, i + 1)):
            out.append(_finding(key, dates[i], "jump", f"close {c[p]} -> {c[i]} ({r * 100:+.1f}%)"))
    return out


def summarise(key: str, bars: pd.DataFrame, findings: Iterable[dict]) -> dict:
    fs = list(findings)
    row = {"key": key, "bars": len(bars), "first": "", "last": ""}
    if len(bars):
        d = np.asarray(bars["date"]).astype("datetime64[D]")
        row["first"], row["last"] = str(d.min()), str(d.max())
    for kind in (*ERRORS, *WARNINGS):
        row[kind] = sum(f["kind"] == kind for f in fs)
    row["errors"] = sum(f["severity"] == "error" for f in fs)
    row["warnings"] = sum(f["severity"] == "warn" for f in fs)
    row["verdict"] = "error" if row["errors"] else "warn" if row["warnings"] else "clean"
    return row


def check_store(store: DailyStore, keys: Sequence[str] | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(every finding, one verdict per key) for `keys` (default: every key in the store)."""
    keys = list(keys) if keys is not None else store.keys()
    try:
        acts = store.actions()
    except FileNotFoundError:
        acts = None
    findings, rows = [], []
    for key in keys:
        bars = store.bars(key, bound=False)  # #851: the stored bars, so a bar the readers drop is listed
        mine = acts[acts["key"] == key] if acts is not None else None
        fs = check_bars(key, bars, mine)
        findings += fs
        rows.append(summarise(key, bars, fs))
    return (pd.DataFrame(findings, columns=FINDING_COLUMNS), pd.DataFrame(rows, columns=SUMMARY_COLUMNS))


def _save(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    df.to_csv(tmp, index=False)
    os.replace(tmp, path)


# ---------------------------------------------------------------- the live daily path's gate (#230)

STRUCTURAL = ("duplicate_date", "unsorted", "early_available")  # the series itself cannot be trusted: no decision
MAX_DROPPED_SHARE = 0.01  # more than this share of the view's stocks failing (at least one is allowed): no decision


@dataclass(frozen=True)
class LiveVerdict:
    """The gate's answer for one evening's view. `block`: why no rule may decide (None: they may). `dropped`: stocks
    with a bad bar that leave this evening's view (key -> plain reason); a rule holding one of them keeps it as it is
    and decides the rest (`engine/live_daily`, #1523), never through the "not in the view" path, which would sell it."""

    block: str | None = None
    dropped: Mapping[str, str] = field(default_factory=dict)


def failure_reason(errors: pd.DataFrame, show: int = 3) -> str | None:
    """None when there is no error; else one short line, e.g. "2 bad bars in 1 key: AAA 2026-11-13 ohlc_order,
    AAA 2026-11-12 bad_price" (at most `show` named, newest first, then ", ...")."""
    if errors is None or not len(errors):
        return None
    e = errors.sort_values(["date", "key"], ascending=[False, True])
    n, k = len(e), e["key"].nunique()
    named = [f"{r.key} {r.date} {r.kind}" for r in e.head(show).itertuples()]
    return (f"{n} bad bar{'s' if n > 1 else ''} in {k} key{'s' if k > 1 else ''}: " + ", ".join(named)
            + (", ..." if n > show else ""))[:200]


def window_errors(store: DailyStore, start, end, keys: Sequence[str], market: str = "SPY") -> pd.DataFrame:
    """The hard errors on bars dated start..end of `keys`, the live way: the session calendar is `market`'s own
    bars (SPY, the calendar the engine's daily view uses; SPY itself is not checked against a calendar) and a bar
    must be stamped no earlier than the store's own `available_ts` (COMPLETE_AT ET of its date), which is the time
    the live path relies on. No rule-based calendar (nyse_sessions is research-only). Raises when a file is
    unreadable."""
    spy = store.bars(market, start=start, end=end, bound=False)
    cal = np.unique(np.asarray(spy["date"]).astype("datetime64[D]"))
    found = []
    for key in keys:
        # D6-3 (#1524): the stored volume (the readers read a flagged bar's volume as unknown, not as bad_volume)
        bars = store.bars(key, start=start, end=end, bound=False)
        fs = check_bars(key, bars, calendar=(np.asarray(bars["date"]).astype("datetime64[D]") if key == market
                                             else cal), due=_stamp)
        found += [f for f in fs if f["severity"] == "error"]
    return pd.DataFrame(found, columns=FINDING_COLUMNS)


def live_verdict(errors: pd.DataFrame, stocks: Sequence[str]) -> LiveVerdict:
    """Sort the window's errors (`window_errors`) into the gate's answer. No decision for anyone when an error is
    structural (STRUCTURAL), sits in a key that is not one of the view's `stocks` (SPY, the sector ETFs), or hits
    more than MAX_DROPPED_SHARE of the stocks (at least one stock may fail). Otherwise each failing stock is
    dropped from this evening's view."""
    if not len(errors):
        return LiveVerdict()
    stock = set(stocks)
    hard = errors[errors["kind"].isin(STRUCTURAL) | ~errors["key"].isin(stock)]
    if len(hard):
        return LiveVerdict(block=failure_reason(hard))
    bad = sorted(errors["key"].unique())
    allowed = max(1, int(MAX_DROPPED_SHARE * len(stock)))
    if len(bad) > allowed:
        return LiveVerdict(block=f"{len(bad)} of {len(stock)} stocks fail the check (more than {allowed}): "
                                 + (failure_reason(errors) or "")[:150])
    return LiveVerdict(dropped={k: failure_reason(errors[errors["key"] == k]) or k for k in bad})


REAL_MOVES = Path(__file__).with_name("real_moves.csv")  # #1523: the owner's "a real move, not a split"
HEAVY_DOLLAR_VOLUME = 3.0  # #1523: a step day traded at this multiple of its usual dollar volume is a real move
DOLLAR_LOOKBACK = 20  # sessions before the step that set the usual dollar volume
REF_SAME = 0.01  # #1523: Alpaca's adjusted series moves with the raw close across the step: no split applied
REF_TOL = 0.04  # ... or by the step's own ratio: Alpaca's adjusted series has the split


def real_moves(path: str | Path | None = None) -> frozenset[tuple[str, str]]:
    """#1523 (audit 6, D6-2): (key, ISO date) of the split-sized steps the owner confirmed as real price moves
    (ingest/real_moves.csv: key,date,note; '#' lines are comments). Never a split row: the corporate-actions table
    stays as Alpaca and the verified fixes have it. Missing or unreadable file: none."""
    p = Path(path) if path is not None else REAL_MOVES
    try:
        lines = [ln for ln in p.read_text().splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
    except OSError:
        return frozenset()
    out = set()
    for row in csv.DictReader(lines):
        key, day = (row.get("key") or "").strip(), (row.get("date") or "").strip()
        if key and day:
            out.add((key, day))
    return frozenset(out)


def split_witness(bars: pd.DataFrame, ref: pd.DataFrame | None, day: str, q: float) -> tuple[str, str]:
    """#1523 (audit 6, D6-2): a second witness on a split-sized step (`day`, close ratio `q`) the table does not
    explain. ("split" | "real" | "unknown", why).
    split    Alpaca's own adjusted series (ref_all/, refreshed in full at the night's fetch) covers the step and
             is adjusted by the step's ratio there: a split the table lacks
    real     Alpaca's adjusted series covers the step and applies no adjustment there, and the step day traded at
             HEAVY_DOLLAR_VOLUME or more times its usual dollar volume (a split leaves dollar volume as it was;
             a crash or a takeover jump does not); or, without a usable reference, that dollar volume alone
    unknown  neither: the name stays held as a suspected split"""
    b = bars.sort_values("date").reset_index(drop=True)
    d = np.asarray(b["date"]).astype("datetime64[D]")
    at = np.flatnonzero(d == np.datetime64(day, "D"))
    if not len(at) or at[0] < 1:
        return "unknown", "no bar before the step"
    i = int(at[0])
    c = pd.to_numeric(b["c"], errors="coerce").to_numpy(float)
    v = pd.to_numeric(b["v"], errors="coerce").to_numpy(float)
    ref_says = None
    if ref is not None and len(ref):
        rd = np.asarray(ref["date"]).astype("datetime64[D]")
        rc = dict(zip(rd.tolist(), pd.to_numeric(ref["c"], errors="coerce").to_numpy(float), strict=True))
        a, z = rc.get(d[i - 1].astype(object)), rc.get(d[i].astype(object))
        if a and z and a > 0 and z > 0 and c[i - 1] > 0 and c[i] > 0:
            g = (a / c[i - 1]) / (z / c[i])  # Alpaca's factor before the step over its factor after it
            if abs(g / q - 1) <= REF_TOL:
                return "split", f"Alpaca's adjusted series applies a {1 / q:.3g}-for-1 step on {day}"
            ref_says = "none" if abs(g - 1) <= REF_SAME else None
    lo = max(0, i - DOLLAR_LOOKBACK)
    usual = np.nanmedian((c * v)[lo:i]) if i > lo else np.nan
    heavy = float(c[i] * v[i] / usual) if np.isfinite(usual) and usual > 0 else np.nan
    if np.isfinite(heavy) and heavy >= HEAVY_DOLLAR_VOLUME:
        return "real", (f"traded {heavy:.1f}x its usual dollar volume"
                        + ("; Alpaca's adjusted series has no split there" if ref_says == "none" else ""))
    return "unknown", (f"dollar volume {heavy:.1f}x usual" if np.isfinite(heavy) else "no usual volume")


def split_holds(store: DailyStore, start, end, stocks: Sequence[str],
                hold: int | None = None, confirmed: frozenset | None = None) -> dict[str, str]:
    """Audit 3 D-11 (#850): the stocks whose newest `hold` bars (dated start..end; default
    `entry_checks.SPLIT_HOLD_SESSIONS`) hold a close step of a split ratio with no split or stock dividend in the
    corporate-actions table on that bar. key -> the reason. The live gate drops them from the evening's view; a rule
    that HOLDS one keeps that holding as it is and decides the rest (#1523, `engine/live_daily`), instead of reading
    a wrong adjusted series and selling the name on its "gap". A rule that does not hold it just does not buy it. A
    step older than `hold` sessions is the data checks' business again (buys blocked for SPLIT_WINDOW sessions).
    #1523 (audit 6, D6-2): a step is NOT held when a second witness says it is a real move (`split_witness`: heavy
    dollar volume, with Alpaca's adjusted series not showing a split) or the owner confirmed it
    (ingest/real_moves.csv, `real_moves`): then the rule judges the fall itself. Adding the split to
    ingest/corporate_action_fixes.csv (or Alpaca listing it) clears a real split at the next fetch."""
    from kaibot.ingest import entry_checks as ec

    n = ec.SPLIT_HOLD_SESSIONS if hold is None else hold
    ok_moves = real_moves() if confirmed is None else confirmed
    try:
        actions = store.actions()
    except FileNotFoundError:
        actions = None
    out: dict[str, str] = {}
    for key in stocks:
        bars = store.bars(key, start=start, end=end, bound=False)  # D6-3: every stored bar, with its volume
        if len(bars) < 2:
            continue
        acts = actions[actions["key"] == key] if actions is not None and len(actions) else None
        steps = ec.split_steps(bars, acts, window=n)
        held_steps = []
        for d, q in steps:
            if (key, d) in ok_moves:
                continue
            kind, why = split_witness(bars, store.reference(key), d, q)
            if kind == "real":
                log.warning("%s %s: close ratio %.3f is split-sized, but %s: read as a real move (#1523)",
                            key, d, q, why)
                continue
            held_steps.append((d, q, why))
        if held_steps:
            d, q, why = held_steps[-1]
            out[key] = (f"{key} {d} split_not_applied: close ratio {q:.3f}, no split in the table ({why}); kept as "
                        f"is up to {n} sessions. Real move: {key},{d} in ingest/real_moves.csv")
    return out


class StoreGate:
    """The live daily path's gate on the store under `root` (<data>/daily): `gate(start, end, keys, stocks)` is the
    `LiveVerdict` for the bars of the keys the view loads, dated start..end. Cached until one of those files
    changes (name, size, mtime), so an engine waiting on a bad store does not re-read it every tick. A bars file
    that cannot be read blocks too ("bars unreadable: ..."), never an exception (QA-Ops review of #234)."""

    def __init__(self, root: str | Path, market: str = "SPY") -> None:
        self.root, self.market = Path(root), market
        self._last: tuple | None = None
        self._verdict = LiveVerdict()

    def _fingerprint(self, keys: Sequence[str]) -> tuple:
        out = []
        try:  # #850: the corporate-actions table decides the split holds
            st = (self.root / "corporate_actions.parquet").stat()
            out.append(("corporate_actions", st.st_size, st.st_mtime_ns))
        except OSError:
            out.append(("corporate_actions", None, None))
        try:  # #1523: the owner's confirmed real moves decide the split holds too
            st = REAL_MOVES.stat()
            out.append(("real_moves", st.st_size, st.st_mtime_ns))
        except OSError:
            out.append(("real_moves", None, None))
        for k in keys:
            try:
                st = bars_path(self.root, k).stat()
                out.append((k, st.st_size, st.st_mtime_ns))
            except OSError:
                out.append((k, None, None))
        return tuple(out)

    def __call__(self, start, end, keys: Sequence[str], stocks: Sequence[str]) -> LiveVerdict:
        keys = sorted(set(keys) | {self.market})
        fp = (str(start), str(end), tuple(sorted(stocks)), self._fingerprint(keys))
        if fp != self._last:
            try:
                store = DailyStore(self.root)
                errs = window_errors(store, start, end, keys, self.market)
                verdict = live_verdict(errs, stocks)
                if verdict.block is None:  # #850: a step of a split ratio the table does not explain
                    holds = split_holds(store, start, end, stocks)
                    if holds:
                        # a stock with a bad bar too: both reasons, the split's first (a side run waits for it)
                        bad = verdict.dropped
                        verdict = LiveVerdict(dropped={**bad, **{k: f"{why}; also {bad[k]}" if k in bad else why
                                                                 for k, why in holds.items()}})
                self._verdict = verdict
            except Exception as e:  # unreadable or missing file of a key the view needs: fail closed
                what = str(e).replace(str(self.root / "bars") + os.sep, "")
                self._verdict = LiveVerdict(block=f"bars unreadable: {type(e).__name__}: {what}"[:200])
            self._last = fp
        return self._verdict


def run_integrity(data_dir: str | Path, keys: Sequence[str] | None = None,
                  log: Callable[[str], None] = print, report_only: Iterable[str] = ()) -> dict:
    """Check the store under <data>/daily, write the files under <data>/daily/check and a summary in plain words.

    `report_only` (#1015): keys the live daily path never reads (the hand-picked keys of custom lists,
    `history_requests.report_only_keys`): their errors are listed on a line of their own and never counted in
    `errors`, so a custom ticker's bad bar cannot fail the night's refresh."""
    store = DailyStore(Path(data_dir) / "daily")
    out = store.root / "check"
    findings, summary = check_store(store, keys)
    _save(findings, out / "integrity.csv")
    _save(summary, out / "integrity_summary.csv")
    verdicts = summary["verdict"].value_counts().to_dict() if len(summary) else {}
    lines = [f"Bar integrity: {len(summary)} keys: "
             + ", ".join(f"{verdicts.get(v, 0)} {v}" for v in ("clean", "warn", "error")) + "."]
    by_kind = findings["kind"].value_counts().to_dict() if len(findings) else {}
    for kind in (*ERRORS, *WARNINGS):
        if by_kind.get(kind):
            keys_hit = sorted(findings.loc[findings["kind"] == kind, "key"].unique())
            sev = "error" if kind in ERRORS else "warning"
            lines.append(f"  {kind} ({sev}): {by_kind[kind]} in {len(keys_hit)} keys ("
                         + ", ".join(keys_hit[:10]) + (", ..." if len(keys_hit) > 10 else "") + ")")
    errs = findings[findings["severity"] == "error"] if len(findings) else findings
    hand = set(report_only)
    if hand and len(errs):
        mine = errs["key"].astype(str).isin(hand)
        if mine.any():
            k = sorted(errs.loc[mine, "key"].astype(str).unique())
            lines.append(f"  Hand-picked keys (custom lists, #1015; never read by the live path, not a failure): "
                         f"{int(mine.sum())} errors in {len(k)} keys ({', '.join(k[:10])}"
                         + (", ..." if len(k) > 10 else "") + ")")
        errs = errs[~mine]
    last = pd.to_datetime(summary["last"], errors="coerce").max() if len(summary) else pd.NaT
    cutoff = (last.date() - timedelta(days=LIVE_WINDOW_DAYS)) if pd.notna(last) else None
    is_old = (pd.to_datetime(errs["date"]).dt.date < cutoff) if cutoff is not None and len(errs) else None
    old = errs[is_old] if is_old is not None else errs.iloc[:0]
    recent = errs[~is_old] if is_old is not None else errs
    if len(old):
        n, k = len(old), old["key"].nunique()
        lines.append(f"  Old findings: {n} error{'s' if n > 1 else ''} in {k} key{'s' if k > 1 else ''} before "
                     f"{cutoff}, outside the live daily path's {LIVE_WINDOW_DAYS}-day window (never read by the "
                     "engine; not a failure). Details in integrity.csv.")
    if len(recent):
        lines.append(f"  {len(recent)} error{'s' if len(recent) > 1 else ''} inside the live window (from {cutoff}). "
                     "Keys with errors should not be traded in a simulation until the bars are fetched again "
                     "(scripts/fetch_daily.py --refresh --symbols ...); details in integrity.csv.")
    for s in lines:
        log(s)
    out.mkdir(parents=True, exist_ok=True)
    (out / "integrity.txt").write_text("\n".join(lines) + "\n")
    return {"keys": len(summary), "verdicts": verdicts, "findings": by_kind, "errors": len(recent),
            "old_errors": len(old), "window_from": str(cutoff) if cutoff else None}
