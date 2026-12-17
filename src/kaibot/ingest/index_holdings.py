"""#1238 (audit 4, D4-4): the hand-kept S&P 500 membership checked against an outside list between quarters.

`sp500/changes.csv` and `supplement.csv` are typed in by hand from public lists and press releases; the universe
guard counts the store against that same list, so a change nobody typed in is invisible. Here, once a night,
report only, the members of the committed membership on the holdings file's date are compared with the equity
lines of an index fund's daily holdings file (iShares Core S&P 500, IVV: a public CSV on the fund's page, one
request a night under the `ishares_holdings` budget of config/sources.yaml). Nothing is changed or blocked.

A difference is kept in a small state file with the session it was first seen. One seen on fewer than
STALE_SESSIONS sessions is normal around an index change (the fund trades at the close before the effective date);
one seen for STALE_SESSIONS sessions or more makes the verdict WARN: somebody should check the press releases and
type the change into `sp500/supplement.csv`. The report goes to <data>/universe/holdings_check.json (verdict on
its last line in the log), for the engine or the night job to raise as a warning.

Tickers are compared without punctuation (BRK.B and BRKB are the same); the membership's ticker of each company on
that day is `Membership.ticker_on` (renames included)."""

from __future__ import annotations

import csv
import io
import json
import re
from collections.abc import Iterable, Mapping
from datetime import UTC, date, datetime
from pathlib import Path

from kaibot.ingest import nyse_sessions as ns
from kaibot.ingest.sp500_pit import SECONDARY_CLASSES

SOURCE = "ishares_holdings"
# #1494: on 15 Dec 2026 the .ajax download answered with the fund's web page (0 equity lines, no date); the page names
# its holdings file latest-holdings.csv (checked 14 Dec 2026: the layout parse_holdings reads). Asked in this order.
URLS = ("https://www.ishares.com/us/products/239726/ishares-core-s-p-500-etf/latest-holdings.csv",
        "https://www.ishares.com/us/products/239726/ishares-core-sp-500-etf/1467271812596.ajax"
        "?fileType=csv&fileName=IVV_holdings&dataType=fund")
URL = URLS[0]
STALE_SESSIONS = 2  # a difference seen on this many sessions or more is a WARN
MIN_LINES = 450  # fewer equity lines than this is not a full holdings file: no comparison (verdict UNREADABLE)
REPORT = Path("universe") / "holdings_check.json"
STATE = Path("universe") / "holdings_state.json"
_MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct",
                                         "nov", "dec"), 1)}


def norm_ticker(t: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", (t or "").upper())


def _asof(text: str) -> date | None:
    """`Fund Holdings as of,"Dec 11, 2026"` (or an ISO date) in the file's first lines."""
    for line in text.splitlines()[:15]:
        if "as of" not in line.lower():
            continue
        m = re.search(r"([A-Za-z]{3})[a-z]*\.? (\d{1,2}), (\d{4})", line)
        if m and m.group(1).lower() in _MONTHS:
            return date(int(m.group(3)), _MONTHS[m.group(1).lower()], int(m.group(2)))
        m = re.search(r"(\d{4})-(\d{2})-(\d{2})", line)
        if m:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    return None


def is_web_page(text: str) -> bool:
    """#1494: an HTML page where the holdings CSV was asked (a moved download, a consent or block page)."""
    head = text.lstrip("\ufeff \t\r\n")[:200].lower()
    return head.startswith(("<!doctype html", "<html", "<?xml", "<head", "<body"))


def parse_holdings(text: str) -> tuple[date | None, list[str]]:
    """(as-of date, equity tickers) of an iShares holdings CSV: a few lines about the fund, a header line starting
    with `Ticker,`, one line per holding (cash, futures and money-market lines have another asset class and are
    left out), then a blank line and the disclaimer."""
    text = text.lstrip("﻿")
    lines = text.splitlines()
    try:
        start = next(i for i, ln in enumerate(lines) if ln.lstrip('"').startswith("Ticker"))
    except StopIteration:
        return _asof(text), []
    body = []
    for ln in lines[start:]:
        if not ln.strip() or ln.strip() == "\xa0":
            break
        body.append(ln)
    out = []
    for r in csv.DictReader(io.StringIO("\n".join(body))):
        cls = (r.get("Asset Class") or "").strip().lower()
        t = (r.get("Ticker") or "").strip()
        if cls == "equity" and t and t != "-":
            out.append(t)
    return _asof(text), out


def our_tickers(m, d: date) -> dict[str, str]:
    """normalised ticker -> the membership's ticker, for each company in the index on `d`, plus each second share
    class the index holds that day (#1527, audit 6 D6-6: GOOG, FOX, NWS are index lines and fund lines too; without
    them the comparison warned every night)."""
    out = {}
    for c in m.companies_on(d):
        t = m.ticker_on(c, d) or c.partition("#")[0]
        out[norm_ticker(t)] = t
    for t in m.members_on(d):
        if t in SECONDARY_CLASSES:
            out[norm_ticker(t)] = t
    return out


def compare(ours: Mapping[str, str], theirs: Iterable[str]) -> dict[str, list[str]]:
    """{"not_held": our members the fund does not hold, "not_member": the fund's lines not in our list}."""
    th = {norm_ticker(t): t for t in theirs}
    return {"not_held": sorted(ours[k] for k in set(ours) - set(th)),
            "not_member": sorted(th[k] for k in set(th) - set(ours))}


_WHAT = {"not_held": "not held by the fund", "not_member": "held, not in our list"}


def _sessions_seen(first: date, asof: date) -> int:
    return len(ns.sessions(first, asof))


def check(m, text: str, state: Mapping | None, now: datetime) -> tuple[dict, dict]:
    """(report, new state). The state keeps, for each difference, the session it was first seen; a difference gone
    from today's comparison is dropped from it."""
    asof, theirs = parse_holdings(text)
    at = now.astimezone(UTC).isoformat(timespec="seconds")
    if asof is None or len(theirs) < MIN_LINES:
        why = f"{len(theirs)} equity lines (a full file has over {MIN_LINES})"
        if is_web_page(text):
            why = "the source answered a web page, not the holdings CSV (the download may have moved): " + why
        rep = {"at": at, "source": SOURCE, "asof": asof.isoformat() if asof else None, "lines": len(theirs),
               "verdict": "UNREADABLE", "why": why}
        return rep, dict(state or {})
    day = asof if ns.is_session(asof) else ns.sessions(date(asof.year - 1, 1, 1), asof)[-1]
    diff = compare(our_tickers(m, day), theirs)
    before = (state or {}).get("first_seen", {})
    first_seen = {}
    items = []
    for kind, tickers in diff.items():
        for t in tickers:
            k = f"{kind}:{t}"
            first = date.fromisoformat(before.get(k, day.isoformat()))
            first_seen[k] = first.isoformat()
            items.append({"kind": kind, "ticker": t, "first_seen": first.isoformat(),
                          "sessions": _sessions_seen(first, day)})
    stale = [i for i in items if i["sessions"] >= STALE_SESSIONS]
    verdict = "WARN" if stale else "OK"
    rep = {"at": at, "source": SOURCE, "asof": asof.isoformat(), "compared_on": day.isoformat(),
           "lines": len(theirs), "members": len(our_tickers(m, day)), "differences": items,
           "stale_after_sessions": STALE_SESSIONS, "verdict": verdict,
           "why": ("; ".join(f"{i['ticker']} {_WHAT[i['kind']]} since {i['first_seen']}" for i in stale) if stale
                   else f"{len(items)} difference(s), none older than {STALE_SESSIONS} sessions")}
    return rep, {"first_seen": first_seen, "asof": asof.isoformat()}


def run(m, text: str, data: Path, now: datetime) -> dict:
    """check() with the state and report files under `data` (the folder holding daily/ and universe/)."""
    data = Path(data)
    sp = data / STATE
    try:
        state = json.loads(sp.read_text()) if sp.exists() else {}
    except (OSError, ValueError):
        state = {}
    rep, new_state = check(m, text, state, now)
    for p, doc in ((data / REPORT, rep), (sp, new_state)):
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(p.suffix + ".tmp")
        tmp.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
        tmp.replace(p)
    return rep
