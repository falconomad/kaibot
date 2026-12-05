"""#1015: 10-year daily history for the tickers of custom lists (migration 0062, `kaibot.history_request`).

The dashboard asks "Download 10 years of history for backtesting?" when a list with new tickers is saved; Yes queues
the tickers (`kb_request_history`). The Mac's night job drains the queue right after the daily bar refresh
(scripts/service_run.sh daily -> scripts/fetch_custom_history.py), under the same fetch lock and with the same fetch
the index names get: `daily_bars.fetch_key` from 2016 (raw bars, Alpaca's adjusted reference, the availability time
of every bar), then the corporate actions, the manifest (keys.csv) and the point-in-time store check. This module is
the queue's logic, pure apart from the `store` (PostgREST, `engine.store.Store`) and `fetch` callables it is given:

    plan(symbol, ...)             -> where the ticker's bars are (the index's key) or that it must be fetched
    drain(store, fetch, ...)      -> every open request answered: ready, failed (reason in plain words) or queued
                                     again (Alpaca unreachable; failed after MAX_ATTEMPTS nights)

A ticker the night's index download already holds (the universe file, or a current S&P 500 member's SYMBOL@ASOF key)
is `ready` at once under that key and never fetched a second time. Every other ticker is stored under its plain
ticker: a plain key that is not a universe-file ticker denotes no company of the point-in-time membership
(`sp500_pit.Membership.company_of_key`), so it never enters the live view; it is listed in <store>/hand_picked.csv,
whose keys the nightly integrity check reports without failing the night (`daily_integrity.run_integrity`).

Research on such a list (`python -m kaibot.engine.research --universe list --tickers ...`) carries BIAS_LABEL: the
list was picked today, knowing which companies did well and which still exist.
"""

from __future__ import annotations

import csv
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

TABLE = "history_request"
BIAS_LABEL = "hand-picked list: hindsight and survivorship bias"
MAX_ATTEMPTS = 3  # nights Alpaca could not be reached before a request is failed
MIN_SESSIONS = 60  # below this a ticker is ready, with a note: most rules cannot decide on it yet
STALE_DAYS = 10  # a series that ends this long before the last complete session looks delisted
HAND_PICKED = "hand_picked.csv"
HAND_PICKED_COLUMNS = ["symbol", "key", "first", "last", "sessions", "updated_at"]


@dataclass(frozen=True)
class Plan:
    symbol: str
    key: str
    action: str  # "covered": the index download holds it under `key` | "fetch": fetch `key` (the plain ticker)


def plan(symbol: str, store_keys: Iterable[str], universe: Iterable[str],
         meta: Callable[[str], Mapping], through: date) -> Plan:
    """Where `symbol`'s history comes from. A universe-file ticker, or a current index member the store holds under
    SYMBOL@ASOF (its series reaches within STALE_DAYS of `through`), is covered by the night's index download;
    anything else is fetched under the plain ticker (a plain key fetched before is refreshed, skipped when fresh)."""
    if symbol in set(universe):
        return Plan(symbol, symbol, "covered")
    dated = []
    for k in store_keys:
        sym, at, asof = k.partition("@")
        if at and sym == symbol:
            last = _day(meta(k).get("last"))
            if last is not None and (through - last).days <= STALE_DAYS:
                dated.append((last, asof, k))
    if dated:
        return Plan(symbol, max(dated)[2], "covered")
    return Plan(symbol, symbol, "fetch")


def _day(v) -> date | None:
    try:
        return date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


def ready_note(symbol: str, first: date | None, last: date | None, sessions: int, start: date,
               through: date) -> str | None:
    """A plain-words note on a ready ticker, or None."""
    notes = []
    if last is not None and (through - last).days > STALE_DAYS:
        notes.append(f"No trades since {last}: {symbol} looks delisted. Its history up to then is stored.")
    if sessions < MIN_SESSIONS:
        notes.append(f"Only {sessions} trading days of history: too short for most backtests.")
    elif first is not None and (first - start).days > 31:
        notes.append(f"History starts on {first} (its first trading day at Alpaca), not 10 years back.")
    return " ".join(notes) or None


def refusal(symbol: str, reason: str) -> str:
    """The plain-words reason for a ticker Alpaca gave no usable bars for (`daily_bars.Outcome.reason`)."""
    if reason.startswith("http_"):
        return (f"Alpaca does not know {symbol}: it is not listed there, or it was delisted. Check the spelling; "
                "a delisted stock's history cannot be downloaded under its old ticker.")
    if reason == "no_bars":
        return (f"Alpaca has no daily prices for {symbol}: it is not listed there, or it was delisted before 2016. "
                "Check the spelling.")
    return f"Alpaca gave no usable daily prices for {symbol} ({reason})."


class Unreachable(Exception):
    """Alpaca could not be reached (network, 429, 5xx): the run stops; the open requests wait for the next night."""

    def __init__(self, status: int):
        super().__init__(f"HTTP {status}")
        self.status = status


def drain(store, fetch: Callable[[Plan], object], *, store_keys: Callable[[], Iterable[str]],
          universe: Iterable[str], meta: Callable[[str], Mapping], start: date, through: date,
          now: Callable[[], datetime] = lambda: datetime.now(UTC), log: Callable[[str], None] = print) -> dict:
    """Answer every open request (queued, or downloading after a run that stopped) and refresh the ready ones.

    `fetch(plan)` downloads one key and returns a `daily_bars.Outcome` (status fetched | fresh | kept | hole |
    hole_known | shorter); it raises `Unreachable` when Alpaca cannot be reached. Returns the counts and the keys
    fetched (`fetched_keys`: the caller then fetches the corporate actions and writes the manifest)."""
    rows = store.select(TABLE, {"status": "in.(queued,downloading,ready)", "order": "requested_at.asc",
                                "limit": "2000"})
    counts = {"ready": 0, "failed": 0, "queued": 0, "refreshed": 0}
    fetched: list[str] = []
    hand: dict[str, dict] = {}
    uni = set(universe)
    stopped: Unreachable | None = None
    for r in rows:
        sym, was = r["symbol"], r["status"]
        if stopped is not None:  # Alpaca is down: what is left waits, as it was
            continue
        t = now()
        if was != "ready":
            store.update(TABLE, {"symbol": sym}, {"status": "downloading", "started_at": t.isoformat(),
                                                   "updated_at": t.isoformat()})
        p = plan(sym, store_keys(), uni, meta, through)
        if p.action == "fetch":
            try:
                out = fetch(p)
            except Unreachable as e:
                stopped = e
                n = int(r.get("attempts") or 0) + (0 if was == "ready" else 1)
                vals: dict = {"updated_at": now().isoformat()}
                if was != "ready":
                    if n >= MAX_ATTEMPTS:
                        vals.update(status="failed", attempts=n, finished_at=now().isoformat(),
                                    reason=f"Alpaca could not be reached on {n} nights (HTTP {e.status}). Ask again "
                                           "to retry.")
                        counts["failed"] += 1
                    else:
                        vals.update(status="queued", attempts=n)
                        counts["queued"] += 1
                store.update(TABLE, {"symbol": sym}, vals)
                log(f"{sym}: Alpaca could not be reached ({e}); the open requests wait for the next night")
                continue
            status, reason = getattr(out, "status", "?"), getattr(out, "reason", "") or ""
            if status == "fetched":
                fetched.append(p.key)
            if status in ("hole", "hole_known"):
                vals = {"status": "failed" if was != "ready" else "ready", "store_key": None,
                        "reason": refusal(sym, reason), "finished_at": now().isoformat(),
                        "updated_at": now().isoformat()}
                if was == "ready":  # bars stored earlier are never replaced by a hole (fetch_key keeps them)
                    vals.pop("store_key")
                    vals.pop("reason")
                store.update(TABLE, {"symbol": sym}, vals)
                counts["failed" if was != "ready" else "refreshed"] += 1
                log(f"{sym}: {'failed' if was != 'ready' else 'kept'}: {reason}")
                continue
        m = meta(p.key)
        first, last, n = _day(m.get("first")), _day(m.get("last")), int(m.get("rows") or 0)
        if not m:
            vals = {"status": "failed", "reason": f"The download of {sym} left no bars in the store. Tell the Data "
                    "team.", "finished_at": now().isoformat(), "updated_at": now().isoformat()}
            store.update(TABLE, {"symbol": sym}, vals)
            counts["failed"] += 1
            log(f"{sym}: no bars under {p.key} after the fetch")
            continue
        note = ready_note(sym, first, last, n, start, through)
        if p.action == "fetch" and getattr(out, "status", "") == "shorter":
            note = " ".join(x for x in (note, "Alpaca's latest answer was shorter than the stored history; the "
                                              "stored history is kept and the Data team checks it.") if x)
        store.update(TABLE, {"symbol": sym}, {
            "status": "ready", "reason": note, "store_key": p.key, "first_bar": str(first) if first else None,
            "last_bar": str(last) if last else None, "sessions": n, "attempts": 0,
            "finished_at": now().isoformat(), "updated_at": now().isoformat()})
        counts["refreshed" if was == "ready" else "ready"] += 1
        if p.action == "fetch":
            hand[p.key] = {"symbol": sym, "key": p.key, "first": first or "", "last": last or "", "sessions": n,
                           "updated_at": now().isoformat(timespec="seconds")}
        log(f"{sym}: ready under {p.key} ({n} sessions {first}..{last}"
            + (", held by the index download" if p.action == "covered" else "") + ")" + (f"; {note}" if note else ""))
    return {**counts, "rows": len(rows), "fetched_keys": fetched, "hand_picked": list(hand.values()),
            "stopped": None if stopped is None else stopped.status}


def read_hand_picked(root: Path) -> dict[str, dict]:
    """<store>/hand_picked.csv: key -> row. Empty when there is none."""
    p = Path(root) / HAND_PICKED
    if not p.is_file():
        return {}
    with p.open(newline="") as fh:
        return {r["key"]: r for r in csv.DictReader(fh) if r.get("key")}


def write_hand_picked(root: Path, rows: Iterable[Mapping], universe: Iterable[str]) -> int:
    """Merge `rows` into <store>/hand_picked.csv (one row per key; a universe-file ticker or a dated index key is
    never listed: the index download owns it). Atomic. Returns the number of keys listed."""
    uni = set(universe)
    have = read_hand_picked(root)
    for r in rows:
        if r["key"] not in uni and "@" not in r["key"]:
            have[r["key"]] = {k: r.get(k, "") for k in HAND_PICKED_COLUMNS}
    p = Path(root) / HAND_PICKED
    tmp = p.with_suffix(".csv.tmp")
    p.parent.mkdir(parents=True, exist_ok=True)
    with tmp.open("w", newline="") as fh:
        w = csv.DictWriter(fh, HAND_PICKED_COLUMNS)
        w.writeheader()
        for k in sorted(have):
            w.writerow(have[k])
    tmp.replace(p)
    return len(have)


def report_only_keys(root: Path, universe: Iterable[str]) -> set[str]:
    """The hand-picked keys whose bar findings the nightly integrity check lists without failing the night: plain
    keys of <store>/hand_picked.csv that are not universe-file tickers (the live view never reads them)."""
    uni = set(universe)
    return {k for k in read_hand_picked(root) if k not in uni and "@" not in k}


def resolve(tickers: Iterable[str], store_keys: Iterable[str], meta: Callable[[str], Mapping],
            through: date | None = None) -> tuple[dict[str, str], list[str]]:
    """Research on a hand-picked list: ticker -> the store key to read (the plain key when the store holds one, else
    the ticker's SYMBOL@ASOF key whose series reaches furthest), and the tickers the store holds nothing of."""
    keys = list(store_keys)
    have = set(keys)
    out, missing = {}, []
    for t in tickers:
        if t in have:
            out[t] = t
            continue
        dated = [(_day(meta(k).get("last")) or date.min, k) for k in keys if k.partition("@")[0] == t and "@" in k]
        if dated:
            out[t] = max(dated)[1]
        else:
            missing.append(t)
    return out, missing


def last_session(now: datetime) -> date:
    """The last complete session's calendar day at `now` (as `daily_bars.complete_through`), without the import."""
    from kaibot.ingest.daily_bars import complete_through

    return complete_through(now)


__all__ = ["BIAS_LABEL", "MAX_ATTEMPTS", "Plan", "Unreachable", "drain", "plan", "ready_note", "refusal",
           "read_hand_picked", "write_hand_picked", "report_only_keys", "resolve", "last_session"]
