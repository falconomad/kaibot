"""Shared pieces of the research scripts that judge a daily rule at the 15:50 price (scripts/trend_momentum_band.py,
scripts/trend_momentum_ensemble.py). Research only: no live module imports it. The simulator is
`engine.daily.run_daily`; nothing here fills an order.

- `priced`: a rule's data with the 15:50 prices of docs/prereg/trend_momentum.md Amendment 31, or a clear refusal;
- `turnover`, `turnover_invested`: dollars traded a year over the mean equity, and over the mean dollars invested;
- `series`, `active`, `by_year`: a run's daily series, its return above SPY at its own exposure, and a yearly table;
- `spread`, `spread_interval`: the distance between the best and the worst CAGR of a group of accounts.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

import numpy as np
import pandas as pd

from kaibot.evaluation import mtm

FILLS = ("at_1550", "close")  # `final_requires.fill` of config/gate_v3.yaml, and the provisional one
EXECUTION = {"at_1550": "at_1550", "close": "near_close"}  # -> run_daily(execution=...)
YEAR = 252


def add_fill_argument(ap) -> None:
    ap.add_argument("--fill", choices=FILLS, default="at_1550",
                    help="at_1550: near-close orders at the 15:50 price (what a verdict needs). close: at the closing "
                    "print, provisional, for a store without minute history")


def priced(data, fill: str, *, store_root: Path | str, data_dir: Path | str, end: str, fixture: bool = False):
    """(`data` ready for `run_daily(execution=EXECUTION[fill])`, notes on the minute history). The fixture has no
    minutes: its made-up 15:50 price is halfway between the open and the close."""
    if fill == "close":
        return data, {"fill": "close", "note": "near-close orders filled at the closing print: provisional"}
    if fixture:
        mid = (data.raw_o + data.raw_c) / 2
        return data.with_1550(np.where(np.isfinite(mid), mid, data.raw_c), data.v_last), {"fill": fill,
                                                                                          "note": "made-up prices"}
    from kaibot.replay import minute_1550

    p, v, notes = minute_1550.arrays(store_root, data, data_dir, end=end)
    if not notes["symbols_with_minutes"]:
        raise SystemExit(f"no minute history under {data_dir} (bars_1m, bars_1550): the 15:50 price needs it "
                         "(scripts/fetch_history.py, scripts/fetch_minute_pit.py). `--fill close` gives a "
                         "provisional run at the closing print, which is no verdict")
    return data.with_1550(p, v), {"fill": fill, **notes}


# ---------------------------------------------------------------- one run's numbers


def _traded_a_year(rows: Sequence[Mapping]) -> float:
    return sum(float(r["traded"]) for r in rows) / (len(rows) / YEAR) if rows else math.nan


def turnover(rows: Sequence[Mapping]) -> float:
    """Dollars bought and sold a year over the mean equity at the close (`rows`: `run.book.daily`)."""
    base = float(np.mean([float(r["end"]) for r in rows])) if rows else 0.0
    return _traded_a_year(rows) / base if base > 0 else math.nan


def turnover_invested(rows: Sequence[Mapping]) -> float:
    """The same dollars over the mean dollars invested at the close: a half-empty book does not look calmer."""
    base = float(np.mean([float(r["end"]) * float(r["exposure"]) for r in rows])) if rows else 0.0
    return _traded_a_year(rows) / base if base > 0 else math.nan


def series(run) -> dict[str, pd.Series]:
    """Daily net return, exposure at the close and costs (share of the day's start), dated."""
    from kaibot.engine.daily import daily_returns

    rows = run.book.daily
    idx = pd.DatetimeIndex([pd.Timestamp(str(r["date"])) for r in rows])
    return {"net": pd.Series(daily_returns(run.book), index=idx),
            "exposure": pd.Series([float(r["exposure"]) for r in rows], index=idx),
            "costs": pd.Series([float(r["cost"]) / float(r["start"]) if r["start"] else 0.0 for r in rows], index=idx)}


def active(net: pd.Series, exposure: pd.Series, spy: pd.Series) -> pd.Series:
    """The return above SPY held at yesterday's closing exposure (0 on the first session); idle cash cancels out."""
    held = np.r_[0.0, exposure.to_numpy(dtype=float)[:-1]]
    return pd.Series(net.to_numpy(dtype=float) - held * spy.to_numpy(dtype=float), index=net.index)


def by_year(net: pd.Series, exposure: pd.Series, spy: pd.Series) -> list[dict]:
    """One row per calendar year: the account's and SPY's compounded return, the sum of the daily active returns, the
    deepest fall inside the year and the average exposure."""
    act = active(net, exposure, spy)
    out = []
    for y in sorted(set(net.index.year)):
        m = net.index.year == y
        out.append({"year": int(y), "sessions": int(m.sum()), "return": float(np.prod(1 + net[m]) - 1),
                    "spy": float(np.prod(1 + spy[m]) - 1), "active": float(act[m].sum()),
                    "max_drawdown": float(mtm.max_drawdown(net[m])), "exposure": float(exposure[m].mean())})
    return out


def year_table(name: str, rows: Iterable[Mapping]) -> list[str]:
    out = [f"{name}, by calendar year (information only)", "",
           "| Year | Sessions | Return | SPY | Above SPY at its exposure | Deepest fall | Invested |",
           "|---|---|---|---|---|---|---|"]
    for r in rows:
        out.append(f"| {r['year']} | {r['sessions']} | {r['return']:.2%} | {r['spy']:.2%} | {r['active']:.2%} | "
                   f"{r['max_drawdown']:.1%} | {r['exposure']:.0%} |")
    return out


# ---------------------------------------------------------------- the spread over neighbours


def spread(cagrs: Iterable[float]) -> float:
    """The best minus the worst; NaN with fewer than two or a missing one."""
    x = np.asarray(list(cagrs), dtype=float)
    return float(x.max() - x.min()) if x.size > 1 and np.isfinite(x).all() else math.nan


def spread_interval(mine: Sequence[pd.Series], parent: Sequence[pd.Series], paths: np.ndarray, *,
                    interval: float = 0.90, max_ratio: float = 2.0 / 3.0) -> dict:
    """The ratio of the two spreads of CAGR on paired resamples (`paths`: rows of session indices, the same sessions
    for every account): its interval and the share of resamples at or below `max_ratio`."""
    n = paths.shape[1]

    def cagrs(group):  # (accounts x resamples)
        return np.stack([np.exp(np.log1p(np.asarray(s, dtype=float))[paths].sum(axis=1) * YEAR / n) - 1
                         for s in group])

    a, b = cagrs(mine), cagrs(parent)
    sa, sb = a.max(axis=0) - a.min(axis=0), b.max(axis=0) - b.min(axis=0)
    ratio = sa[sb > 0] / sb[sb > 0]
    if not ratio.size:
        return {"interval": None, "share_at_or_below_mark": None, "resamples": 0}
    tail = (1 - interval) / 2
    return {"interval": [float(np.quantile(ratio, tail)), float(np.quantile(ratio, 1 - tail))],
            "share_at_or_below_mark": float(np.mean(ratio <= max_ratio)), "resamples": int(ratio.size)}
