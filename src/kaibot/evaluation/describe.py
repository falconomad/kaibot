"""Description of signals already on record: decay, likeness and market regimes. DESCRIPTION, NEVER SELECTION: no
gate reads it, no p-value is given, and picking a rule, a horizon or a regime filter from it would be a choice the
trial registry does not see. Pure: arrays in, numbers out. Used by scripts/momentum_description.py.

Every score and every regime label of row k reads closes at rows <= k; only the high-volatility line (the median of
the window) is drawn with hindsight, which a description may do and a rule may not.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence

import numpy as np
import pandas as pd

from kaibot.evaluation import screen as sc
from kaibot.evaluation.gate_v3 import mean_stats

HORIZONS = (5, 10, 21, 42, 63)
VOL_SESSIONS, TREND_SESSIONS, BREADTH_LINE = 63, 200, 0.5
TOP = 0.20
LABELS = {"volatility": ("high", "low"), "trend": ("above", "below"), "breadth": ("wide", "narrow")}


def _mean_se(x: np.ndarray, overlap: bool = False) -> dict:
    x = np.asarray(x, dtype=float)
    x = x[np.isfinite(x)]
    if x.size < 2:  # one observation has no error to show
        return {"n": int(x.size), "mean": float(x.mean()) if x.size else None, "se": None}
    se = mean_stats(x, 1)["se"] if overlap and x.size >= 12 else float(x.std(ddof=1)) / math.sqrt(x.size)
    return {"n": int(x.size), "mean": float(x.mean()), "se": float(se)}


def top_spread(score: np.ndarray, fwd: np.ndarray, top: float = TOP) -> np.ndarray:
    """Per decision: the mean forward return of the best `top` share by score minus that of every ranked stock."""
    out = np.full(len(score), np.nan)
    for i in range(len(score)):
        js = np.flatnonzero(np.isfinite(score[i]) & np.isfinite(fwd[i]))
        if js.size >= 5:
            best = js[np.argsort(-score[i, js], kind="stable")[:math.ceil(top * js.size)]]
            out[i] = fwd[i, best].mean() - fwd[i, js].mean()
    return out


def decay(score: np.ndarray, forward: Callable[[int], np.ndarray], horizons: Sequence[int] = HORIZONS,
          min_stocks: int = 30) -> dict[int, dict]:
    """Per horizon, on the same decisions: the mean rank correlation of the score with the return over the next h
    sessions (no charge), its standard error (Newey-West: long horizons overlap), the share of months above zero, and
    the top fifth's return over all ranked stocks."""
    out = {}
    for h in horizons:
        f = forward(h)
        ic = sc.rank_ics(score, f, charge=0.0, min_stocks=min_stocks)
        got = ic[np.isfinite(ic)]
        out[int(h)] = {**_mean_se(ic, overlap=True), "above_zero": float((got > 0).mean()) if got.size else None,
                       "top_fifth_over_all": _mean_se(top_spread(score, f), overlap=True)["mean"]}
    return out


def likeness(a: np.ndarray, b: np.ndarray, years: Sequence[str], min_stocks: int = 30) -> dict:
    """Two scores on the same stocks each decision: their rank correlation and the share of the top fifth they share."""
    corr, shared = np.full(len(a), np.nan), np.full(len(a), np.nan)
    for i in range(len(a)):
        js = np.flatnonzero(np.isfinite(a[i]) & np.isfinite(b[i]))
        if js.size < min_stocks:
            continue
        ra, rb = pd.Series(a[i, js]).rank(), pd.Series(b[i, js]).rank()
        corr[i] = float(ra.corr(rb))
        k = math.ceil(TOP * js.size)
        shared[i] = len(set(np.argsort(-ra.to_numpy(), kind="stable")[:k])
                        & set(np.argsort(-rb.to_numpy(), kind="stable")[:k])) / k
    s = pd.Series(corr, index=list(years)).dropna()
    return {"decisions": int(s.size), "mean": float(s.mean()) if s.size else None,
            "lowest": float(s.min()) if s.size else None, "highest": float(s.max()) if s.size else None,
            "top_fifth_shared": float(np.nanmean(shared)) if np.isfinite(shared).any() else None,
            "by_year": {str(y): float(v) for y, v in s.groupby(level=0).mean().items()}}


def regimes(c: np.ndarray, ok: np.ndarray, spy: int, i0: int, i1: int) -> dict:
    """Labels at the close of every session: SPY's volatility over 63 sessions against its median over the closes
    i0-1 .. i1-1; SPY above its 200-session average; at least half the stocks that pass the filter above theirs."""
    px = pd.DataFrame(c)
    vol = px[spy].pct_change(fill_method=None).rolling(VOL_SESSIONS).std().to_numpy() * math.sqrt(252)
    avg = px.rolling(TREND_SESSIONS).mean().to_numpy()
    line = float(np.nanmedian(vol[max(i0 - 1, 0):i1]))
    use = ok & np.isfinite(avg)
    use[:, spy] = False
    with np.errstate(invalid="ignore"):
        share = (use & (c > avg)).sum(axis=1) / np.where(use.sum(axis=1) > 0, use.sum(axis=1), np.nan)

    def named(x, line_, names, at_least=False):
        yes = x >= line_ if at_least else x > line_
        return np.where(np.isfinite(x) & np.isfinite(line_), np.where(yes, *names), None)

    with np.errstate(invalid="ignore"):
        return {"volatility": named(vol, line, LABELS["volatility"]),
                "trend": named(c[:, spy], avg[:, spy], LABELS["trend"]),
                "breadth": named(share, BREADTH_LINE, LABELS["breadth"], at_least=True), "volatility_line": line}


def by_regime(labels: Mapping[str, np.ndarray], values: Mapping[str, np.ndarray]) -> list[dict]:
    """One row per regime side: how many observations, and the mean and standard error of each value there."""
    out = []
    for kind, sides in LABELS.items():
        for side in sides:
            at = np.asarray(labels[kind]) == side
            out.append({"regime": kind, "side": side, "observations": int(at.sum()),
                        **{k: _mean_se(np.asarray(v, dtype=float)[at]) for k, v in values.items()}})
    return out
