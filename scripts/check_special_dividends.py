#!/usr/bin/env python3
"""D4-8 (#1269): the read-only count before the special-dividend amendment is decided.

Product (15 Dec 2026): "Research runs the read-only count first. If no decision changed in ten years, close D4-8 as
won't-do. Otherwise accept the draft amendment with its 2% floor." The draft is
`docs/prereg/drafts/trend_momentum_amendment_special_dividends_draft.md`, section 3.

On the daily store (data/daily) and the point-in-time S&P 500 view the research command reads
(`engine.daily_report.load_store`, mode "pit"), it counts:

1. every special cash dividend row of the store's corporate-actions table, its size cash / P, and how many are at or
   above the floor;
2. for each row at or above the floor, the decision sessions of each frozen rule (`multiday_core.VERSIONS`) on which
   one of the payer's decision inputs reads differently once the row is value kept (`kaibot.ingest.special_dividends`).

Signals only: no rule is run, no order, P&L or Gate B number is computed or looked at. Both views are built by the
one core (`Market.from_panel`); the special view only differs in the panel's split adjustment. Reads the local store
only: no request, no budget.

    python scripts/check_special_dividends.py [--end 2024-12-31] [--start 2016-01-01] [--floor 0.02] [--out PATH]

The window stops before the hold-out (config/holdout.yaml; `holdout.enforce` refuses a later --end without an
opening), so the count covers the research years only.

Writes the JSON to --out (default data/daily/check/special_dividends_d4_8.json) and stdout; exit 0.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from kaibot.evaluation import holdout  # noqa: E402
from kaibot.ingest import special_dividends as sd  # noqa: E402

FLOOR = sd.FLOOR


def count(panel, actions: pd.DataFrame | None, build, floor: float = FLOOR, specs=None) -> dict:
    """The whole count on one raw panel. `build(panel) -> Market` builds the view exactly as research does (it is
    called twice: as today, and with the applied rows value kept)."""
    rows = sd.special_rows(actions, panel, floor)
    factor = sd.special_factor(panel.c.shape, rows, panel._col)
    return report(panel, rows, build(panel), build(sd.with_specials(panel, factor)), floor, specs)


def report(panel, rows: Sequence[Mapping], base, alt, floor: float = FLOOR, specs=None) -> dict:
    """The count from the two views of one panel: `base` (as today) and `alt` (the applied rows value kept)."""
    from kaibot.replay import multiday_core as mc

    specs = list(specs if specs is not None else (mc.VERSIONS["trend_momentum"], mc.VERSIONS["mom_12_1_band"]))
    applied = [{**r, "col": base.raw.col(r["key"])} for r in rows if r["applied"] and r["key"] in base.raw._col]
    changes = sd.decision_changes(base.signals, alt.signals, applied, specs, base.raw.dates)
    names = [s.name for s in specs]
    return {
        "floor": floor, "window": [str(panel.dates[0]), str(panel.dates[-1])],
        "special_rows": len(rows), "at_or_above_floor": sum(r["applied"] for r in rows),
        "below_floor": sum(r["reason"].startswith("below") for r in rows),
        "bad": sum(r["reason"].startswith("bad") for r in rows),
        "rows_that_changed_a_decision_input": {n: sum(c[n]["sessions"] > 0 for c in changes) for n in names},
        "decision_sessions_changed": {n: sum(c[n]["sessions"] for c in changes) for n in names},
        "rows": [{k: v for k, v in r.items() if k != "row"} for r in rows],
        "changes": changes,
        "read": "signals only: no rule run, no order, P&L or Gate B number (draft section 3)",
    }



def run_store(data: Path, universe_file: Path, start: str, end: str, floor: float = FLOOR) -> dict:
    """The count on the store, with the research command's own point-in-time view (`load_store(mode="pit")`)."""
    from kaibot.engine.daily_report import load_store
    from kaibot.ingest.daily_store import DailyStore

    actions = DailyStore(Path(data) / "daily").actions()
    seen: dict = {}

    def keep(p):
        seen["panel"] = p
        return p

    with sd.patched_panel(keep):
        base, _ = load_store(Path(data), Path(universe_file), "pit", start, end)
    panel = seen["panel"]
    rows = sd.special_rows(actions, panel, floor)
    factor = sd.special_factor(panel.c.shape, rows, panel._col)
    with sd.patched_panel(lambda p: sd.with_specials(p, factor)):
        alt, _ = load_store(Path(data), Path(universe_file), "pit", start, end)
    return report(panel, rows, base, alt, floor)


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--data", default=str(ROOT / "data"))
    ap.add_argument("--universe-file", default=str(ROOT / "config" / "universe_history.yaml"))
    ap.add_argument("--start", default="2016-01-01")
    ap.add_argument("--end", default=None, help="last session (inclusive; default: the last session before the "
                    "hold-out, config/holdout.yaml)")
    ap.add_argument("--floor", type=float, default=FLOOR)
    ap.add_argument("--out", default=None)
    holdout.add_argument(ap)
    a = ap.parse_args(argv)
    a.end = a.end or str(holdout.load().research_end)
    holdout.enforce(script=__file__, end=a.end, rule=None, opening=a.open_holdout, data=a.data)
    rep = run_store(Path(a.data), Path(a.universe_file), a.start, a.end, a.floor)
    text = json.dumps(rep, indent=1, default=str)
    out = Path(a.out) if a.out else Path(a.data) / "daily" / "check" / "special_dividends_d4_8.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text + "\n")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
