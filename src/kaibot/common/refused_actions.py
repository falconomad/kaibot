"""The reviewed list of Alpaca's false records (ingest/corporate_action_refused.csv), read in one place for the daily
store (`ingest/daily_bars`) and the live engine (`engine/dividends`), which may not import each other."""

from __future__ import annotations

import csv
import logging
import math
from collections.abc import Callable, Mapping, Sequence
from datetime import date
from functools import lru_cache
from pathlib import Path

log = logging.getLogger(__name__)

REFUSED = Path(__file__).resolve().parents[1] / "ingest" / "corporate_action_refused.csv"
SHARE_TYPES = ("forward_split", "reverse_split", "stock_dividend")
CASH_TYPE = "cash_dividend"


def _amount(v: str | None) -> float | None:
    """None: empty. Else the number, `nan` when it is no finite number above zero."""
    if not (v or "").strip():
        return None
    x = float(v)
    return x if math.isfinite(x) and x > 0 else math.nan


def load_refused(path: str | Path | None = None) -> dict[tuple[str, str, date, str], tuple[float, str]]:
    """R17-QA-1: (key, type, ex-date, Alpaca's id) -> (the ratio it was refused with, the source), of the reviewed
    records that are not an action of that share ('#' lines are comments). R18-ENGINE-3: a cash dividend's line has the
    cash per share in the place of the ratio (its own column)."""
    p = Path(path) if path is not None else REFUSED
    with p.open(newline="") as fh:
        lines = [ln for ln in fh if ln.strip() and not ln.lstrip().startswith("#")]
    out = {}
    for n, r in enumerate(csv.DictReader(lines), 1):
        key, kind, rid = r["key"].strip(), r["type"].strip(), r["id"].strip()
        source, note = r["source"].strip(), (r.get("note") or "").strip()
        ratio, cash = _amount(r.get("ratio")), _amount(r.get("cash"))
        amount, other = (ratio, cash) if kind in SHARE_TYPES else (cash, ratio)
        if kind not in (*SHARE_TYPES, CASH_TYPE) or not key or not rid or not note \
                or not source.startswith("https://") or other is not None or amount is None or math.isnan(amount):
            raise ValueError(f"{p}: line {n} is not a share action (with a ratio) or a cash dividend (with its cash) "
                             f"with an id, a note and an https source: {r}")
        out[(key, kind, date.fromisoformat(r["ex_date"].strip()), rid)] = amount, source
    return out


@lru_cache(maxsize=1)
def _refused_cash() -> dict[str, tuple[str, str, float]]:
    """Alpaca's id -> (symbol, ex-date, cash per share) of the refused cash dividends."""
    return {rid: (key.partition("@")[0], str(on), cash) for (key, kind, on, rid), (cash, _) in load_refused().items()
            if kind == CASH_TYPE}


def without_second_records(rows: Sequence, refused: Callable[[], Mapping[str, tuple[str, str, float]]] | None = None,
                           ) -> list:
    """R18-ENGINE-3: Alpaca's `cash_dividends` rows without the refused ones: one dividend listed under two ids (TDG,
    $90, 2 Sep 2025), by id, stock, ex-date and amount. Only while the other record of it (same stock, ex-date and
    amount) is in the answer too, so the dividend itself is never lost."""
    known = (refused or _refused_cash)()

    def what(r) -> tuple[str, str, float] | None:
        try:
            return str(r["symbol"]).upper(), str(r["ex_date"])[:10], float(r["rate"])
        except (KeyError, TypeError, ValueError):
            return None

    def is_refused(r) -> bool:
        hit = known.get(str(r.get("id"))) if isinstance(r, Mapping) else None
        got = what(r) if hit is not None else None
        return got is not None and got[:2] == hit[:2] and abs(got[2] - hit[2]) <= 1e-9

    out = []
    for r in rows:
        if is_refused(r) and any(what(o) == what(r) and not is_refused(o) for o in rows):
            log.info("dividend of %s, ex-date %s: Alpaca's second record of it (%s) is left out "
                     "(corporate_action_refused.csv)", r["symbol"], r["ex_date"], r["id"])
            continue
        out.append(r)
    return out
