"""#1237 (audit 4, D4-3): the daily store's closes and volumes checked against a second free source, report only.

Every price the engine reads comes from Alpaca, and the existing checks compare Alpaca with Alpaca (raw against
`adjustment=all`, daily bars against minute bars). Here, once a night, one request to Massive's (formerly Polygon)
grouped daily bars (`/v2/aggs/grouped/locale/us/market/stocks/{date}?adjusted=false`: every US stock's unadjusted
bar of one session, the `massive` budget of config/sources.yaml, free plan) is compared with the store's bar of the
same session for every key whose last bar is that session.

A close that differs by more than CLOSE_TOL (0.5%) is listed; so is a volume that differs by more than VOLUME_TOL
(0.5%). Both vendors count the extended-hours trades into the day's volume, but their cut-offs and late prints
differ, so many small volume differences are expected: the verdict is WARN when any close differs, or when more
than VOLUME_SHARE of the compared keys differ in volume by more than VOLUME_WARN_TOL (2%), or when
the median volume difference is over VOLUME_TOL (every volume a little off is not settling); else OK. (#2051: that count
was taken at 0.5%, and a night in which volumes settle as in the worst measured one, #2024, passed the 10%.)
UNAVAILABLE when the second source has no bars of
that session (its end-of-day data may not be out yet) or is refused. Nothing is changed or blocked: the report is
<data>/daily/check/second_source.json, for the night job's log and, later, a data check.

Licence: Massive's free plan is for personal use; its numbers are only compared here, never stored as prices,
shown to anyone or used by a decision (config/sources.yaml)."""

from __future__ import annotations

import json
import math
import statistics
from collections.abc import Mapping
from datetime import UTC, date, datetime
from pathlib import Path

import pyarrow.parquet as pq

from kaibot.ingest import daily_bars as db

SOURCE = "massive"
URL = "https://api.massive.com/v2/aggs/grouped/locale/us/market/stocks/{day}"
CLOSE_TOL = 0.005
VOLUME_TOL = 0.005
VOLUME_WARN_TOL = 0.02  # #2051: a volume further off than this counts for the verdict (listed from VOLUME_TOL on)
VOLUME_SHARE = 0.10  # more than this share of the compared keys with such a volume makes a WARN
MIN_RESULTS = 1000  # a grouped answer with fewer stocks than this is not a full session
REPORT = Path("check") / "second_source.json"


def parse_grouped(doc: object) -> dict[str, dict]:
    """ticker -> {"c", "v"} of a grouped-daily answer (untrusted JSON). Malformed rows are left out."""
    rows = doc.get("results") if isinstance(doc, dict) else None
    out: dict[str, dict] = {}
    for r in rows if isinstance(rows, list) else []:
        if not isinstance(r, dict) or not isinstance(r.get("T"), str):
            continue
        c, v = r.get("c"), r.get("v")
        if isinstance(c, int | float) and isinstance(v, int | float) and c > 0 and v >= 0:
            out[r["T"].upper()] = {"c": float(c), "v": float(v)}
    return out


def store_session(root: Path, day: date) -> dict[str, dict]:
    """key -> {"symbol", "c", "v"} of every stored key whose last bar is `day` (the bar of that session)."""
    root = Path(root)
    out = {}
    for key in db.store_keys(root):
        p = db.bars_path(root, key)
        meta = db.read_meta(p)
        if meta.get("last") != day.isoformat():
            continue
        t = pq.read_table(p, columns=["date", "c", "v"])
        n = t.num_rows - 1
        if n < 0 or t.column("date")[n].as_py() != day:
            continue
        out[key] = {"symbol": key.partition("@")[0], "c": t.column("c")[n].as_py(), "v": t.column("v")[n].as_py()}
    return out


def _rel(a: float, b: float) -> float:
    return abs(a - b) / abs(b) if b else (0.0 if a == b else math.inf)


def compare(ours: Mapping[str, dict], theirs: Mapping[str, dict], day: date, now: datetime) -> dict:
    at = now.astimezone(UTC).isoformat(timespec="seconds")
    if len(theirs) < MIN_RESULTS:
        return {"at": at, "source": SOURCE, "session": day.isoformat(), "results": len(theirs),
                "verdict": "UNAVAILABLE", "why": f"the second source has {len(theirs)} stocks for {day} "
                                                  f"(a full session has over {MIN_RESULTS})"}
    closes, volumes, absent, rels = [], [], [], []
    compared = 0
    for key, o in sorted(ours.items()):
        t = theirs.get(o["symbol"].upper())
        if t is None:
            absent.append(key)
            continue
        compared += 1
        rc, rv = _rel(o["c"], t["c"]), _rel(o["v"], t["v"])
        rels.append(rv)
        if rc > CLOSE_TOL:
            closes.append({"key": key, "ours": o["c"], "theirs": t["c"], "rel": round(rc, 6)})
        if rv > VOLUME_TOL:
            volumes.append({"key": key, "ours": o["v"], "theirs": t["v"], "rel": round(rv, 6)})
    far = sum(v["rel"] > VOLUME_WARN_TOL for v in volumes)
    many_vol = compared and far > VOLUME_SHARE * compared
    median = statistics.median(rels) if rels else 0.0
    verdict = "WARN" if closes or many_vol or median > VOLUME_TOL else "OK"
    why = (f"{compared} keys compared for {day}: {len(closes)} close(s) differ by over {CLOSE_TOL:.1%}"
           + (f" ({', '.join(c['key'] for c in closes[:10])})" if closes else "")
           + f", {len(volumes)} volume(s) by over {VOLUME_TOL:.1%} ({far} by over "
           f"{VOLUME_WARN_TOL:.0%}, median {median:.2%}), {len(absent)} not in the second source")
    return {"at": at, "source": SOURCE, "session": day.isoformat(), "results": len(theirs), "compared": compared,
            "close_tolerance": CLOSE_TOL, "volume_tolerance": VOLUME_TOL, "closes": closes, "volumes": volumes,
            "volume_warn_tolerance": VOLUME_WARN_TOL, "volumes_far": far, "volume_median": round(median, 6),
            "absent": absent, "verdict": verdict, "why": why}


def write_report(root: Path, rep: dict) -> Path:
    p = Path(root) / REPORT
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(rep, indent=1, sort_keys=True) + "\n")
    tmp.replace(p)
    return p
