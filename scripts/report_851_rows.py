#!/usr/bin/env python
"""#851 (audit 3, 10C.9; D-8, D-9): print the production rows the ticket closes on. Read-only.

    .venv/bin/python scripts/report_851_rows.py            # the data folder at $KAIBOT_DAILY_DATA (default data/)

Two of #851's done-when checks read files that only the engine's Mac holds, written by the full fetch
(`fetch_daily.sh` on a release with #981):
  1. `<data>/universe/holes.csv` (the hole log of the nightly check): every row for WBD and CTRA. Done when none of
     them is `starts_late` (HWM, BBWI, APTV and BKR may stay; they are not printed). When `<data>/daily` holds bars,
     the two companies' rows are also recomputed from the store now with the nightly check's own function
     (`sp500_pit.hole_log`), and those decide: a key the runner fetched since the last nightly check counts at once.
  2. `<data>/daily/corporate_actions.parquet`: the `cash_dividend` rows of company ELV (key ELV or ELV@...) whose
     Alpaca symbol is ANTM: count, first and last ex-date and the count per year. Done when 2016 to 2022 each have one.
  3. (information only, no verdict) `<data>/daily/keys.csv`, the store's manifest (#846): every store key that
     denotes WBD or CTRA (a SYMBOL@ASOF key by its date, a plain key by the company that had the ticker on its last
     bar), with its status, first and last bar and, for a hole marker, the reason. It says which key holds what:
     whether `WBD@2026-09-28` holds Discovery's DISCA years from 2016, begins in 2022-04 too, or is a hole.
The research runner runs it with no arguments (`ops/runner/allowed.yaml`) on the engine's data (the runner's data/
links) and posts the output on #851. It opens these files for reading only (and, for the recomputed rows, the date
column of WBD's and CTRA's bar files): no network, no keys, no writes.
Prints names, dates and counts only (no price, no amount, no rule result). Exit 0 when both checks pass, else 1.
"""

from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from kaibot.common import switches  # noqa: E402

HOLE_COMPANIES = ("WBD", "CTRA")
COMPANY, OLD_SYMBOL = "ELV", "ANTM"
YEARS = range(2016, 2023)  # ANTM's dividends of 2016 to 2022 (Anthem became Elevance Health in June 2022)


def _of(key: str, company: str) -> bool:
    return key == company or key.startswith(company + "@")


def _hole_lines(rows: list[dict]) -> tuple[bool, list[str]]:
    out = [f"  {r.get('company')} {r.get('key')} {r.get('kind')}: spell {r.get('spell_start')}..{r.get('spell_end')},"
           f" bars {r.get('first_bar') or '-'}..{r.get('last_bar') or '-'}, days lost {r.get('member_days_lost')}"
           for r in rows]
    late = sorted({r.get("company", "") for r in rows if r.get("kind") == "starts_late"})
    ok = not late
    out.append(f"  {'pass' if ok else 'NOT MET'}: " + (f"no starts_late row for {' or '.join(HOLE_COMPANIES)}" if ok
                                                       else f"starts_late rows for {', '.join(late)}"))
    return ok, out


def holes(path: Path, store: Path | None = None) -> tuple[bool, list[str]]:
    """The hole log's rows for WBD and CTRA, and whether none of them starts late.

    With a daily store `store` that holds bars, the two companies' rows are also recomputed from it now, by the
    function the nightly check writes holes.csv with (`sp500_pit.hole_log`, the store's own keys attached), and
    those rows decide: a key fetched since the last nightly check (the runner's --key job) counts at once, and the
    file is shown beside them as written. Without a store the file decides, as before. Reads only."""
    out: list[str] = []
    rows = None
    if path.is_file():
        with path.open(newline="") as fh:
            rows = [r for r in csv.DictReader(fh)
                    if any(r.get("company") == c or _of(r.get("key", ""), c) for c in HOLE_COMPANIES)]
        out.append(f"Hole log: {path}: {len(rows)} rows for {' and '.join(HOLE_COMPANIES)}")
    else:
        out.append(f"Hole log: {path} not found (no full fetch with #981 has written it yet)")
    from kaibot.ingest import daily_bars as db

    if store is None or not db.store_keys(store):
        if rows is None:
            return False, out
        ok, lines = _hole_lines(rows)
        return ok, out + lines
    if rows is not None:
        out += _hole_lines(rows)[1][:-1]
    from kaibot.ingest import sp500_pit as pit

    now = pit.hole_log(pit.Membership.load(store=store), store, companies=HOLE_COMPANIES)
    out.append(f"Hole log recomputed from the store now ({store}; what the next nightly check writes): {len(now)} rows "
               f"for {' and '.join(HOLE_COMPANIES)}")
    ok, lines = _hole_lines(now)
    return ok, out + lines


def dividends(path: Path) -> tuple[bool, list[str]]:
    """ELV's cash dividends recorded under Alpaca's old symbol ANTM: count, range and the count per year."""
    if not path.is_file():
        return False, [f"Corporate actions: {path} not found"]
    import pyarrow.parquet as pq

    t = pq.read_table(path, columns=["key", "symbol", "type", "ex_date"]).to_pylist()
    mine = [r for r in t if _of(r["key"] or "", COMPANY)]
    rows = sorted((r for r in mine if r["type"] == "cash_dividend" and r["symbol"] == OLD_SYMBOL),
                  key=lambda r: r["ex_date"])
    by_symbol = Counter((r["symbol"], r["type"]) for r in mine)
    out = [f"Corporate actions: {path}: {len(mine)} rows for company {COMPANY} ("
           + (", ".join(f"{s} {ty} {n}" for (s, ty), n in sorted(by_symbol.items())) or "none") + ")"]
    keys = sorted({r["key"] for r in rows})
    if rows:
        out.append(f"  cash_dividend with symbol {OLD_SYMBOL}: {len(rows)} rows under {', '.join(keys)}, ex-dates "
                   f"{rows[0]['ex_date']}..{rows[-1]['ex_date']}")
    else:
        out.append(f"  cash_dividend with symbol {OLD_SYMBOL}: 0 rows")
    per = Counter(r["ex_date"].year for r in rows)
    out.append("  per year: " + ", ".join(f"{y} {per.get(y, 0)}" for y in YEARS))
    missing = [y for y in YEARS if not per.get(y)]
    ok = not missing
    out.append(f"  {'pass' if ok else 'NOT MET'}: " + (f"{OLD_SYMBOL}'s dividends of {YEARS[0]} to {YEARS[-1]} are held"
                                                       f" under {COMPANY}" if ok else
                                                       f"no {OLD_SYMBOL} dividend for {', '.join(map(str, missing))}"))
    return ok, out


def key_rows(store: Path) -> list[str]:
    """#851 (D-8): the manifest's rows for every key of WBD and CTRA, so a `starts_late` row says why. Information
    only: it never changes the verdict (the hole log decides). Reads keys.csv and the hole markers it names."""
    from kaibot.ingest import daily_bars as db
    from kaibot.ingest.sp500_pit import Membership

    rows = db.read_manifest(store)
    if not rows:
        return [f"Store keys: {db.manifest_path(store)} not found or empty"]
    m = Membership.load()

    def company(r: dict) -> str | None:
        try:
            last = date.fromisoformat(r.get("last") or "")
        except ValueError:
            last = None
        try:
            return m.company_of_store_key(r["key"], last)
        except (KeyError, ValueError):
            return None

    mine = [r for r in rows if company(r) in HOLE_COMPANIES]
    out = [f"Store keys: {db.manifest_path(store)}: {len(mine)} keys of {' and '.join(HOLE_COMPANIES)}"]
    for c in HOLE_COMPANIES:
        for r in (r for r in mine if company(r) == c):
            why = ""
            if r.get("status") == "hole":
                why = f" ({db.read_hole(db.bars_path(store, r['key']).with_suffix('.empty')).get('reason') or '?'})"
            out.append(f"  {c} {r['key']}: {r.get('status')}{why}, bars {r.get('first') or '-'}..{r.get('last') or '-'}"
                       f", {r.get('rows') or 0} sessions")
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--data", default="", help="the data folder (default: KAIBOT_DAILY_DATA, else data)")
    a = ap.parse_args(argv)
    data = Path(a.data) if a.data else Path(switches.get("KAIBOT_DAILY_DATA") or ROOT / "data")
    if not data.is_absolute():
        data = ROOT / data
    ok_h, lines_h = holes(data / "universe" / "holes.csv", data / "daily")
    ok_d, lines_d = dividends(data / "daily" / "corporate_actions.parquet")
    print("\n".join(lines_h + key_rows(data / "daily") + lines_d))
    ok = ok_h and ok_d
    print(f"#851: {'OK' if ok else 'NOT MET'}: hole log {'pass' if ok_h else 'not met'}, "
          f"{OLD_SYMBOL} dividends {'pass' if ok_d else 'not met'}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
