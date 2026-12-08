#!/usr/bin/env python
"""Does the daily store hold the point-in-time keys the live daily path reads (#812)? Read-only.

    ./scripts/check_pit_store.sh                 # the store at $KAIBOT_DAILY_DATA (default data/)
    .venv/bin/python scripts/check_pit_store.py --data data --json

Loads the view as engine/live_daily.StoreLoader does (mode "pit", the keys the store itself names: #846) for the
store's last session and prints companies/keys expected, matched, missing (up to 20) and a last line
"OK: live path would trade N stocks" or "FAIL: ...". No network, no writes, no broker.
Audit 3, E-1: N counts only stocks the live path names by a ticker. Current members the store holds under a
SYMBOL@ASOF key are reported apart ("M members not tradable yet: store key not mapped"), in the view's line and
after the OK.
The line before the verdict counts the keys: "Keys: K of E (complete)" or "(incomplete: missing ...)".
`--complete` (#844, audit 3 D-2: "exits 0 with 726 of 726 keys"): exit 0 only when the verdict is OK AND every key
the membership names is in the store (former members and the sector ETFs included); its last line then says why not.
#843 (audit 3, T-1): every run prints the universe guard's line, the numbers the engine's `universe_incomplete`
check takes before every buy; a refusal is a FAIL. The research runner may run this script (`ops/runner/allowed.yaml`:
`--json`, `--complete`, `--manifest` and `--universe` only) on the engine's store and post the report on an issue.
#847: every run prints the S&P 500 change log's age and the days the engine warns (45) and blocks buys (95); from
the block day the verdict is a FAIL.
`--manifest` (#846, audit 3 D-5/D-6): exit 0 only when the verdict is OK AND the store's manifest keys.csv lists
every key the store holds (the keys are named by the store, never recomputed); its last line says which.
#849: the live view is the universe config/profiles.yaml names (`multi_day.live_universe`); `--universe full_index`
checks the full index before a release switches to it (the keys traded under their tickers, members without a sector).
Every run prints the store's "fetch complete" marker (#848: data/daily/fetch_complete.json, its session and
key count, or that there is none); the full-index view refuses a store without it.
Exit 0: OK; 1: FAIL. Logic: src/kaibot/ingest/pit_store_check.py.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from kaibot.common import switches  # noqa: E402
from kaibot.ingest import pit_store_check as psc  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--data", default="", help="the daily store's root (default: KAIBOT_DAILY_DATA, else data)")
    ap.add_argument("--universe-file", default=str(ROOT / "config" / "universe_history.yaml"))
    ap.add_argument("--json", action="store_true", help="print the report as JSON before the verdict")
    ap.add_argument("--complete", action="store_true",
                    help="#844: also fail unless every key the membership names is in the store (K of K keys)")
    ap.add_argument("--manifest", action="store_true",
                    help="#846: also fail unless the store's manifest keys.csv lists every key the store holds")
    ap.add_argument("--universe", choices=("tickers", "full_index"), default=None,
                    help="#849: the live universe to check (default: config/profiles.yaml multi_day.live_universe)")
    a = ap.parse_args(argv)
    root = Path(a.data) if a.data else Path(switches.get("KAIBOT_DAILY_DATA") or ROOT / "data")
    if not root.is_absolute():
        root = ROOT / root
    rep = psc.check(root, Path(a.universe_file), wide=None if a.universe is None else a.universe == "full_index")
    if a.json:
        print(json.dumps(rep, indent=1, default=str))
    print(psc.render(rep))
    if not rep["ok"]:
        return 1
    if a.complete:
        whole, line = psc.complete(rep)
        if not whole:
            print(f"FAIL (--complete): {line}")
            return 1
    if a.manifest:
        named, line = psc.manifest_whole(rep)
        print(line if named else f"FAIL (--manifest): {line}")
        if not named:
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
