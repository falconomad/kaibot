"""The paired tests of a size on top of a rule against the rule itself (docs/prereg/trend_momentum_volcap.md and
trend_momentum_riskshare.md, "Benchmark and primary metric" and "Pass marks"). Pure: daily returns and forecasts in,
numbers and the pre-registered marks out. No gate reads these; they can reject a rule and never pass one.

Every interval is a 90% two-sided one from the stationary bootstrap, both series resampled with the same rows."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence

import numpy as np

from kaibot.evaluation import mtm
from kaibot.evaluation.diagnostics import expected_shortfall

TAIL = 0.95  # the expected shortfall's level: the worst 5% of days
ES_CUT, ACTIVE_WORSE = -0.10, -0.01  # volcap marks 1 and 3
ERROR_BETTER, TURNOVER_MORE, CUTS_MIN = 0.10, 1.20, 0.05  # riskshare marks 1 and 2, and "no effect"
AHEAD = 20  # sessions of the realised volatility
DRAWS, SEED, DECISION_BLOCK = 2000, 16, 8.0
INTERVAL = (0.05, 0.95)


def shortfall_rows(paths: np.ndarray, level: float = TAIL) -> np.ndarray:
    """`diagnostics.expected_shortfall` of every row."""
    k = round((1.0 - level) * paths.shape[1], 9)
    whole = int(k)
    r = np.sort(paths, axis=1)
    part = (k - whole) * r[:, whole] if k > whole else 0.0
    return -(r[:, :whole].sum(axis=1) + part) / k


def _ends(x: np.ndarray) -> list[float]:
    return [float(q) for q in np.quantile(x, INTERVAL)]


def paired_tail(rule, parent, rows: np.ndarray) -> dict:
    """Change of the expected shortfall (relative) and of the maximum drawdown (absolute) of two daily return series on
    the same sessions. `rows`: the resamples (`gate_v3.bootstrap_paths`)."""
    a, b = np.asarray(rule, dtype=float), np.asarray(parent, dtype=float)
    if a.shape != b.shape or rows.shape[1] != a.size:
        raise ValueError("the two series and the resamples must cover the same sessions")
    ea, eb = expected_shortfall(a, level=TAIL), expected_shortfall(b, level=TAIL)
    if ea is None or eb is None or eb <= 0:
        return {"es_rule": ea, "es_parent": eb, "es_change": None, "es_interval": None, "dd_change": None,
                "dd_interval": None}
    ra, rb = a[rows], b[rows]
    with np.errstate(invalid="ignore", divide="ignore"):
        change = shortfall_rows(ra) / shortfall_rows(rb) - 1
    dd = mtm.path_max_drawdown(ra) - mtm.path_max_drawdown(rb)
    return {"es_rule": ea, "es_parent": eb, "es_change": ea / eb - 1, "es_interval": _ends(change),
            "dd_rule": mtm.max_drawdown(a), "dd_parent": mtm.max_drawdown(b),
            "dd_change": mtm.max_drawdown(a) - mtm.max_drawdown(b), "dd_interval": _ends(dd)}


def paired_active(rule, parent, rows: np.ndarray, periods: int = mtm.PERIODS) -> dict:
    """Change of the yearly active return (each account above SPY at its own exposure)."""
    d = np.asarray(rule, dtype=float) - np.asarray(parent, dtype=float)
    return {"active_change": float(d.mean() * periods), "active_interval": _ends(d[rows].mean(axis=1) * periods)}


def volcap_marks(tail: Mapping, active: Mapping, flat: Mapping) -> dict:
    """The rejection marks of docs/prereg/trend_momentum_volcap.md: True = the mark rejects. `flat`: the comparison with
    the parent simply held at the same average exposure (Amendment 1)."""
    change, ends = tail["es_change"], tail["es_interval"]
    marks = {"shortfall_not_a_tenth_lower": change is None or not change <= ES_CUT,
             "interval_not_below_zero": ends is None or not ends[1] < 0,
             "active_return_over_a_point_worse": not active["active_change"] >= ACTIVE_WORSE,
             "no_better_than_holding_less": bool(flat["no_better"])}
    return {"marks": marks, "outcome": "rejected" if any(marks.values()) else "not rejected"}


# ---------------------------------------------------------------- forecasts of the book's volatility


def realised(net: Sequence[float], at: int, ahead: int = AHEAD, periods: int = mtm.PERIODS) -> float | None:
    """A year's volatility of the `ahead` sessions after row `at` (the fill session); None when they are not there."""
    x = np.asarray(net, dtype=float)[at + 1:at + 1 + ahead]
    return float(np.std(x, ddof=1) * math.sqrt(periods)) if x.size == ahead else None


def forecast_test(actual: Sequence[float], forecasts: Mapping[str, Sequence[float]], rule: str = "shrunk",
                  against: str = "atr_sum") -> dict:
    """Mean absolute and mean signed error of every forecast over the same decisions, and the improvement of `rule` over
    `against` (1 - error / error) with its interval."""
    r = np.asarray(actual, dtype=float)
    err = {k: np.asarray(f, dtype=float) - r for k, f in forecasts.items()}
    n = r.size
    if n < 2 or not all(np.isfinite(e).all() and e.size == n for e in err.values()):
        return {"decisions": int(n), "improvement": None, "interval": None, "error": {}, "bias": {}}
    a, b = np.abs(err[rule]), np.abs(err[against])
    rows = mtm.stationary_indices(n, n, DRAWS, DECISION_BLOCK, np.random.default_rng(SEED))
    return {"decisions": int(n), "improvement": float(1 - a.mean() / b.mean()),
            "interval": _ends(1 - a[rows].mean(axis=1) / b[rows].mean(axis=1)),
            "error": {k: float(np.abs(e).mean()) for k, e in err.items()},
            "bias": {k: float(e.mean()) for k, e in err.items()}}


def riskshare_marks(forecast: Mapping, turnover_ratio: float, cut_share: float) -> dict:
    """The marks of docs/prereg/trend_momentum_riskshare.md: True = the mark rejects."""
    better = forecast["improvement"]
    e = forecast["error"]
    marks = {"forecast_not_a_tenth_better": better is None or not better >= ERROR_BETTER,
             "no_better_than_the_past_60_days": not e or not e["shrunk"] < e["past_60_days"],
             "turnover_over_a_fifth_more": not turnover_ratio <= TURNOVER_MORE}
    outcome = "rejected" if any(marks.values()) else "no effect" if cut_share < CUTS_MIN else "not rejected"
    return {"marks": marks, "cut_share": cut_share, "outcome": outcome}
