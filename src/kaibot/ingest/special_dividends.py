"""D4-8 (#1269): the read-only count before the special-dividend amendment is decided.

Product (15 Dec 2026): "Research runs the read-only count first. If no decision changed in ten years, close D4-8 as
won't-do. Otherwise accept the draft amendment with its 2% floor." The draft is
`docs/prereg/drafts/trend_momentum_amendment_special_dividends_draft.md`, section 3.

What this counts, on the daily store (data/daily) and the point-in-time S&P 500 view the research command reads
(`engine.daily_report.load_store`, mode "pit"):

1. every special cash dividend row of the store's corporate-actions table (`special = true`, repeats skipped), its
   size `cash / P` (P: the payer's last raw close before the ex-date), and how many are at or above the floor;
2. for each row at or above the floor, the decision sessions of each frozen rule (`multiday_core.VERSIONS`) on which
   one of the payer's decision inputs reads differently once the row is value kept, as the draft's item 1 says:
   inside / outside the entry band (`enter_top`), inside / outside the keep band (`exit_top`), and for
   trend_momentum the 100-day average test and the 15% one-day move lock-out. Only sessions on which the payer is
   in the ranked universe (`Signals.ok`) are counted.

It reads signals only. No rule is run, no order, P&L or Gate B number is computed or looked at, so nothing here is a
rule result (the draft: "No result of a rule run is looked at before the text is frozen"). The adjusted inputs are
built by the one core (`Market.from_panel`), given a panel whose split adjustment also carries the special factor;
nothing in the replay or the engine changes.

    python -m kaibot.ingest.special_dividends --end 2026-12-15 [--start 2016-01-01] [--floor 0.02] [--out PATH]

Exit 0 always (a report); the JSON goes to --out (default data/daily/check/special_dividends_d4_8.json) and stdout.
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import math
import sys
from collections.abc import Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
FLOOR = 0.02  # the draft's item 2: fixed there, not a tuning parameter
PRICE_FIELDS = ("o", "h", "l", "c", "c1555")


def special_rows(actions: pd.DataFrame | None, panel, floor: float = FLOOR) -> list[dict]:
    """The store's special cash dividends that fall inside the panel, one dict each, in ex-date order:
    {key, ex_date, cash, p, pct, row, applied, reason}. `row`: the payer's first bar on or after the ex-date;
    `p`: its raw close on the bar before. `applied` is True when the row is at or above `floor` and usable; a row
    without a bar before or on/after the ex-date is outside the view and left out; a dividend at least as large as
    P is kept with reason "bad: cash >= P" (the store's own rule for bad dividends)."""
    if actions is None or not len(actions):
        return []
    df = actions
    if "dup" in df:
        df = df[~df["dup"].fillna(False).astype(bool)]
    df = df[(df["type"] == "cash_dividend") & df["special"].fillna(False).astype(bool)]
    out: list[dict] = []
    for r in df.sort_values(["ex_date", "key"]).to_dict("records"):
        key = str(r["key"])
        if key not in panel._col or r.get("ex_date") is None:
            continue
        j = panel.col(key)
        ex = np.datetime64(str(r["ex_date"])[:10], "D")
        rows = np.flatnonzero(np.isfinite(panel.c[:, j]))
        pos = int(np.searchsorted(panel.dates[rows], ex))
        if pos <= 0 or pos >= len(rows):
            continue
        k, prev = int(rows[pos]), int(rows[pos - 1])
        cash, p = float(r.get("cash") or math.nan), float(panel.c[prev, j])
        rec = {"key": key, "ex_date": str(ex), "cash": cash, "p": round(p, 4), "row": k,
               "pct": round(cash / p, 6) if p > 0 and math.isfinite(cash) else None}
        if rec["pct"] is None:
            rec.update(applied=False, reason="no price or amount")
        elif rec["pct"] >= 1.0:
            rec.update(applied=False, reason="bad: cash >= P")
        elif rec["pct"] < floor:
            rec.update(applied=False, reason=f"below the {floor:.0%} floor")
        else:
            rec.update(applied=True, reason="")
        out.append(rec)
    return out


def special_factor(shape: tuple[int, int], rows: Sequence[Mapping], col: Mapping[str, int]) -> np.ndarray:
    """(sessions x symbols) price factor of the draft's item 1: every price of the payer before its ex-date row is
    multiplied by 1 - cash / P, for each applied row (several rows of one key multiply)."""
    f = np.ones(shape)
    for r in rows:
        if r.get("applied"):
            f[:int(r["row"]), col[r["key"]]] *= 1.0 - float(r["pct"])
    return f


def with_specials(panel, factor: np.ndarray):
    """A copy of the raw panel whose split adjustment (the signals' input in `Market.from_panel`) also carries
    `factor`. Everything else (raw prices, dividends credited, total adjustment) is the panel's own."""
    from kaibot.ingest.daily_store import DailyPanel

    class _Special(DailyPanel):
        def adjusted(self, mode: str = "total", as_of=None, source: str = "table"):
            adj = DailyPanel.adjusted(self, mode, as_of, source)
            if mode != "split":
                return adj
            return dataclasses.replace(adj, **{k: getattr(adj, k) * factor for k in PRICE_FIELDS},
                                       pf_split=adj.pf_split * factor)

    init = {f.name: getattr(panel, f.name) for f in dataclasses.fields(panel) if f.init}
    return _Special(**init)


def decision_changes(base, alt, rows: Sequence[Mapping], specs, dates=None) -> list[dict]:
    """For each applied row and frozen spec: the decision sessions (score row k = decision session - 1, as
    `CoreRule.plan` reads) from the ex-date on where one of the payer's inputs differs between `base` and `alt`
    (two `Signals` of the same panel). Returns one dict per row: {key, ex_date, pct, <rule>: {sessions, first,
    last, by_input}}."""
    out = []
    n_s = base.c.shape[0]
    for r in rows:
        if not r.get("applied"):
            continue
        j, k0 = int(r["col"]), int(r["row"])
        rec = {"key": r["key"], "ex_date": r["ex_date"], "pct": r["pct"]}
        for spec in specs:
            days = np.flatnonzero(base.decision_days(spec))
            ks = [d - 1 for d in days if d - 1 >= k0 and d - 1 < n_s]
            sb, sa = base.score(spec), alt.score(spec)
            hits: dict[str, int] = {}
            changed: list[int] = []
            for k in ks:
                if not (base.ok[k, j] or alt.ok[k, j]):
                    continue
                why = []
                for name, top in (("enter_band", spec.enter_top), ("keep_band", spec.exit_top)):
                    if _in_top(sb[k], base.ok[k], j, top) != _in_top(sa[k], alt.ok[k], j, top):
                        why.append(name)
                if spec.rule == "trend_momentum":
                    if bool(base.below_avg[k, j]) != bool(alt.below_avg[k, j]):
                        why.append("below_average")
                    if bool(base.big_move[k, j]) != bool(alt.big_move[k, j]):
                        why.append("move_lockout")
                if why:
                    changed.append(k)
                    for w in why:
                        hits[w] = hits.get(w, 0) + 1
            rec[spec.name] = {"sessions": len(changed), "by_input": hits,
                              "first": _when(dates, changed[0]) if changed else None,
                              "last": _when(dates, changed[-1]) if changed else None}
        out.append(rec)
    return out


def _when(dates, k: int):
    return str(dates[k]) if dates is not None else k


def _in_top(score: np.ndarray, ok: np.ndarray, j: int, top: float) -> bool:
    js = np.flatnonzero(np.isfinite(score) & ok)
    if j not in set(js.tolist()):
        return False
    order = js[np.argsort(-score[js], kind="stable")]
    return j in set(order[:math.ceil(top * len(order))].tolist())


def count(panel, actions: pd.DataFrame | None, build, floor: float = FLOOR, specs=None) -> dict:
    """The whole count on one raw panel. `build(panel) -> Market` builds the view exactly as research does (it is
    called twice: as today, and with the applied rows value kept)."""
    rows = special_rows(actions, panel, floor)
    factor = special_factor(panel.c.shape, rows, panel._col)
    return report(panel, rows, build(panel), build(with_specials(panel, factor)), floor, specs)


def report(panel, rows: Sequence[Mapping], base, alt, floor: float = FLOOR, specs=None) -> dict:
    """The count from the two views of one panel: `base` (as today) and `alt` (the applied rows value kept)."""
    from kaibot.replay import multiday_core as mc

    specs = list(specs if specs is not None else (mc.VERSIONS["trend_momentum"], mc.VERSIONS["mom_12_1_band"]))
    applied = [{**r, "col": base.raw.col(r["key"])} for r in rows if r["applied"] and r["key"] in base.raw._col]
    changes = decision_changes(base.signals, alt.signals, applied, specs, base.raw.dates)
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


@contextmanager
def _patched_panel(transform):
    """`load_store` builds its panel inside; this hands it through `transform` once (the special view)."""
    from kaibot.ingest.daily_store import DailyStore

    orig = DailyStore.panel

    def panel(self, *a, **kw):
        return transform(orig(self, *a, **kw))

    DailyStore.panel = panel
    try:
        yield
    finally:
        DailyStore.panel = orig


def run_store(data: Path, universe_file: Path, start: str, end: str, floor: float = FLOOR) -> dict:
    """The count on the store, with the research command's own point-in-time view (`load_store(mode="pit")`)."""
    from kaibot.engine.daily_report import load_store
    from kaibot.ingest.daily_store import DailyStore

    actions = DailyStore(Path(data) / "daily").actions()
    seen: dict = {}

    def keep(p):
        seen["panel"] = p
        return p

    with _patched_panel(keep):
        base, _ = load_store(Path(data), Path(universe_file), "pit", start, end)
    panel = seen["panel"]
    rows = special_rows(actions, panel, floor)
    factor = special_factor(panel.c.shape, rows, panel._col)
    with _patched_panel(lambda p: with_specials(p, factor)):
        alt, _ = load_store(Path(data), Path(universe_file), "pit", start, end)
    return report(panel, rows, base, alt, floor)


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--data", default=str(ROOT / "data"))
    ap.add_argument("--universe-file", default=str(ROOT / "config" / "universe_history.yaml"))
    ap.add_argument("--start", default="2016-01-01")
    ap.add_argument("--end", required=True, help="last session (inclusive)")
    ap.add_argument("--floor", type=float, default=FLOOR)
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    rep = run_store(Path(a.data), Path(a.universe_file), a.start, a.end, a.floor)
    text = json.dumps(rep, indent=1, default=str)
    out = Path(a.out) if a.out else Path(a.data) / "daily" / "check" / "special_dividends_d4_8.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text + "\n")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
