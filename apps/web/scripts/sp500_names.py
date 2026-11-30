#!/usr/bin/env python3
"""Third audit, W-17 (#887): give every current S&P 500 member a company name in src/data/symbols.json.

symbols.json held 71 names, so the other members (three of the six holdings of 27 Nov 2026 among them) were shown by
their ticker. This adds each current member that is missing, with the issuer name printed in the iShares Core S&P 500
ETF's holdings filed with the SEC (src/kaibot/ingest/sp500/ivv_names.csv, committed research data), and a "not
sampled" tile in src/data/logo_colors.json. Offline, no API key, nothing in the live path.

A ticker whose filings spell two different companies (a rename: APA / Apache, KLAC / KLA-Tencor) is left out, and so is
one with no filing name (a member added after the last filing): the app keeps showing its ticker, as before, rather
than a name that may be the old one. Their list is printed. Existing entries are never changed.

Logos: `logo` and `domain` stay null for the new entries. The app asks /api/logo-domain for the domain at runtime, then
FMP, then shows initials (lib/logos.ts), as it did for these tickers before. From a machine with network access,
`node scripts/logo_domains.mjs` fills the domains and `npm run logo-colors` samples the tiles.

    cd apps/web && PYTHONPATH=../../src python3 scripts/sp500_names.py [--date 2026-11-27] [--dry-run]
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from collections import defaultdict
from datetime import date
from pathlib import Path

WEB = Path(__file__).resolve().parents[1]
ROOT = WEB.parents[1]
IVV = ROOT / "src" / "kaibot" / "ingest" / "sp500" / "ivv_names.csv"
SYMBOLS = WEB / "src" / "data" / "symbols.json"
TILES = WEB / "src" / "data" / "logo_colors.json"


def clean(n: str) -> str:
    n = n.replace("’", "'")
    n = re.sub(r"\s+Class\s+[A-Z]\b.*$", "", n)
    n = re.sub(r"\s*/\s*[A-Z]{2}\b", "", n)  # Corp/DE, Inc./MD
    n = re.sub(r"\s*/\s*The\b", "", n)
    n = re.sub(r"\s*\(The\)", "", n)
    n = re.sub(r"\s+W/I$", "", n)
    n = re.sub(r"\s+COMMON STOCK.*$", "", n)
    return n.strip()


def stem(n: str) -> str:
    """The company a spelling names, without its punctuation and legal form: two stems are two companies."""
    n = clean(n).lower().replace("&", " and ")
    n = re.sub(r"([a-z])of([a-z])", r"\1 of \2", n)
    n = re.sub(r"[.,'-]", " ", n)
    n = re.sub(r"\b(inc|corp|corporation|co|cos|company|companies|plc|ltd|the|nv|n v|sa|lp|incorporated)\b", " ", n)
    return "".join(n.split())


# Renamed companies whose filings carry the old and the new name: the current one, picked by hand from the filing
# spellings (each must be one of them, after `clean`; the script refuses otherwise). Checked 30 Nov 2026.
CURRENT = {
    "APA": "APA Corp.", "APTV": "Aptiv PLC", "BXP": "BXP, Inc.", "CCI": "Crown Castle, Inc.", "CI": "Cigna Group",
    "D": "Dominion Energy, Inc.", "DD": "DuPont de Nemours, Inc.", "DOW": "Dow, Inc.", "EXPE": "Expedia Group, Inc.",
    "FFIV": "F5, Inc.", "FOX": "Fox Corp.", "FOXA": "Fox Corp.", "HCA": "HCA Healthcare, Inc.",
    "HIG": "Hartford Insurance Group, Inc.", "J": "Jacobs Solutions, Inc.", "KDP": "Keurig Dr Pepper, Inc.",
    "KLAC": "KLA Corp.", "LH": "Labcorp Holdings, Inc.", "NEM": "Newmont Corp.",
    "PNC": "PNC Financial Services Group, Inc.", "SLB": "SLB Ltd.", "SRE": "Sempra",
    "STX": "Seagate Technology Holdings PLC", "TPR": "Tapestry, Inc.", "UAL": "United Airlines Holdings, Inc.",
    "ULTA": "Ulta Beauty, Inc.", "WAB": "Westinghouse Air Brake Technologies Corp.",
}


def names(tickers: list[str], rows: list[tuple[str, str]]) -> tuple[dict[str, str], list[tuple[str, str]]]:
    by: dict[str, list[str]] = defaultdict(list)
    for t, n in rows:
        by[t].append(n)
    out, skipped = {}, []
    for t in tickers:
        v = by.get(t)
        if not v:
            skipped.append((t, "no filing name"))
            continue
        if t in CURRENT:
            if CURRENT[t] not in {clean(x) for x in v}:
                raise SystemExit(f"{t}: {CURRENT[t]!r} is not one of its filing spellings {v}")
            out[t] = CURRENT[t]
            continue
        if len({stem(x) for x in v}) > 1:
            skipped.append((t, "; ".join(v)))
            continue
        cands = [clean(x) for x in v if not clean(x).isupper() or len(clean(x)) <= 5]
        if not cands:
            skipped.append((t, "capitals only"))
            continue
        out[t] = max(cands, key=lambda x: (x.count(",") + x.count("."), len(x)))  # the fullest spelling
    return out, skipped


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=date.today().isoformat())
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    from kaibot.ingest.sp500_pit import Membership  # research data only

    sym = json.loads(SYMBOLS.read_text())
    tiles = json.loads(TILES.read_text())
    members = sorted(Membership.load().members_on(date.fromisoformat(a.date)))
    rows = [(r[0], r[1]) for r in csv.reader(IVV.read_text().splitlines()) if r and not r[0].startswith("#")][1:]
    found, skipped = names([t for t in members if t not in sym], rows)
    for t, n in sorted(found.items()):
        sym[t] = {"name": n, "logo": None, "industry": None, "domain": None}
        tiles.setdefault(t, {"bg": None, "pad": 12, "sampled": False})
    print(f"{len(members)} members; {len(found)} names added; {len(skipped)} left as their ticker:")
    for t, why in skipped:
        print(f"  {t}: {why}")
    if not a.dry_run:
        SYMBOLS.write_text(json.dumps(dict(sorted(sym.items())), indent=1, ensure_ascii=False) + "\n")
        TILES.write_text(json.dumps(dict(sorted(tiles.items())), indent=1, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
