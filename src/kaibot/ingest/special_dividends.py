"""D4-8 (#1269): the pieces of the read-only special-dividend count (the command is
scripts/check_special_dividends.py).

- `special_rows`: the store's special cash dividends (`special = true`, repeats skipped), each with its size
  cash / P (P: the payer's last raw close before the ex-date) and whether it is at or above the draft's 2% floor;
- `special_factor`: the draft's item 1 as a price factor (every price of the payer before its ex-date row times
  1 - cash / P, applied rows only);
- `with_specials`: a copy of a raw panel whose split adjustment (the signals' input) also carries that factor;
- `decision_changes`: per applied row and frozen rule, the decision sessions on which one of the payer's inputs
  (entry band, keep band, and for trend_momentum the 100-day average test and the 15% lock-out) reads differently
  between two `Signals` of the same panel.

Signals only: nothing here runs a rule or reads an order, P&L or Gate B number
(`docs/prereg/drafts/trend_momentum_amendment_special_dividends_draft.md`, section 3).
"""
from __future__ import annotations

import dataclasses
import math
from collections.abc import Mapping, Sequence
from contextlib import contextmanager

import numpy as np
import pandas as pd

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


@contextmanager
def patched_panel(transform):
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
