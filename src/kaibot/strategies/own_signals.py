"""The single rule builder's further signals and its checks (docs/prereg/addenda/own_rule.md, Amendment 1; 23 Dec 2026).

Pure functions of the daily view up to the decision close (`DailyView`: rows <= k only). `user_rule` keeps the six rule
card signals and their ranks; this file adds four more, the raw values the "how far ahead" score needs, and the
yes/no checks a stock must pass before it is bought. A value that cannot be computed is NaN: such a stock is not ranked
by that signal and does not pass that check. Nothing here sets a price, a size or a stop."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import numpy as np

from kaibot.strategies.user_rule import NEEDS, SIGNALS, _pct_rank, raw_signal

SIX_MONTHS, YEAR = 126, 252
MORE = ("beats_market", "dip_in_trend", "low_beta", "busy")
ALL_SIGNALS = (*SIGNALS, *MORE)
ALL_NEEDS = {**NEEDS, "beats_market": SIX_MONTHS + 1, "dip_in_trend": 200, "low_beta": YEAR + 1, "busy": 68}
SCORES = ("place", "distance")
Z_MAX = 3.0  # "distance": one stock's lead on one signal counts for at most three standard deviations
AVERAGES = ("none", "50", "100", "200")
NEEDED = ("all", "all_but_one", "any_3")
RSI_N, RSI_WINDOW = 14, 100
CHECK_NEEDS = {"price": 1, "traded": 1, "jump": 91, "average": 200, "near_high": YEAR, "rsi": RSI_WINDOW + 1,
               "rise_6m": SIX_MONTHS + 1}


def _returns(c: np.ndarray) -> np.ndarray:
    return c[1:] / c[:-1] - 1


def _beta(c: np.ndarray, spy: int) -> np.ndarray:
    """Slope of each stock's daily returns on SPY's over the window; NaN when a close is missing."""
    r = _returns(c)
    m = r[:, spy] - r[:, spy].mean()
    var = float(m @ m)
    return (m @ (r - r.mean(axis=0))) / var if np.isfinite(var) and var > 0 else np.full(c.shape[1], np.nan)


def _rel_volume(v) -> np.ndarray:
    """The last 5 sessions' mean dollar volume over that of the 63 before them (dollars, so a split does not count as
    trading)."""
    lo = v.k - 67
    if lo < 0:
        return np.full(len(v.symbols), np.nan)
    d = v.d.raw_c[lo:v.k + 1] * v.d.raw_v[lo:v.k + 1]
    base = d[:63].mean(axis=0)
    return np.where(base > 0, d[63:].mean(axis=0) / np.where(base > 0, base, 1.0), np.nan)


def value(key: str, v, ok: np.ndarray) -> np.ndarray:
    """One signal's own value on row k, higher = better, NaN where unknown (not a rank, except inside 12-1 and 6-1)."""
    with np.errstate(invalid="ignore", divide="ignore"):
        if key == "beats_market":  # the 6-month return, less what the stock's tie to SPY explains
            c = v.close(SIX_MONTHS + 1)
            ret = c[-1] / c[0] - 1
            return ret - _beta(c, v.spy) * ret[v.spy]
        if key == "dip_in_trend":  # the biggest 5-session fall among stocks above their 200-day average
            c = v.close(200)
            return np.where(c[-1] > c.mean(axis=0), -(c[-1] / c[-6] - 1), np.nan)
        if key == "low_beta":
            return -np.abs(_beta(v.close(YEAR + 1), v.spy))
        if key == "busy":
            return _rel_volume(v)
        if key in ("mom_12_1", "mom_6_1"):
            c = v.close((YEAR if key == "mom_12_1" else SIX_MONTHS) + 1)
            return c[-22] / c[0] - 1
        if key == "near_high":
            c = v.close(YEAR + 1)
            return c[-1] / c.max(axis=0) - 1
        if key == "above_avg_100":
            c = v.close(100)
            return c[-1] / c.mean(axis=0) - 1
        if key == "calm":
            return -np.std(_returns(v.close(64)), axis=0, ddof=1)
    return raw_signal(key, v, ok)  # trend_90


def _z(x: np.ndarray, ok: np.ndarray) -> np.ndarray:
    have = ok & np.isfinite(x)
    out = np.full(x.shape, np.nan)
    if have.sum() > 1 and (sd := float(np.std(x[have]))) > 0:
        out[have] = np.clip((x[have] - x[have].mean()) / sd, -Z_MAX, Z_MAX)
    elif have.any():
        out[have] = 0.0
    return out


def score(keys: Sequence[str], weights: Sequence[float], how: str, v, ok: np.ndarray) -> np.ndarray:
    """The weighted mean of the signals: of their places in the ranking ("place"), or of how far each stock is from the
    average stock ("distance"). NaN unless every signal is known."""
    total = float(sum(weights))
    out = np.zeros(len(ok))
    for k, w in zip(keys, weights, strict=True):
        if how == "distance":
            x = _z(value(k, v, ok), ok)
        else:  # the rule cards' own values for their six, so the same ties and the same ranks
            x = _pct_rank(raw_signal(k, v, ok) if k in SIGNALS else value(k, v, ok), ok)
        out = out + x * (float(w) / total)
    return out


def rsi(c: np.ndarray) -> np.ndarray:
    """Wilder's 14-day RSI of the last close, started 100 sessions back; 100 when nothing fell."""
    d = np.diff(c, axis=0)
    up, down = np.clip(d, 0, None), np.clip(-d, 0, None)
    a, b = up[:RSI_N].mean(axis=0), down[:RSI_N].mean(axis=0)
    for i in range(RSI_N, len(d)):
        a, b = (a * (RSI_N - 1) + up[i]) / RSI_N, (b * (RSI_N - 1) + down[i]) / RSI_N
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(np.isfinite(a + b), np.where(b > 0, 100 - 100 / (1 + a / b), 100.0), np.nan)


def check(name: str, level: float, v) -> np.ndarray:
    """One check on row k: True where the stock passes. NaN never passes."""
    with np.errstate(invalid="ignore", divide="ignore"):
        if name == "price":
            return v.d.raw_c[v.k] >= level
        if name == "traded":  # $m a day, the 20-day mean
            return v.d.adv[v.k] >= level * 1e6
        if name == "jump":  # no one-day move above the level in the last 90 sessions
            r = np.abs(_returns(v.close(91)))
            return np.isfinite(r).all(axis=0) & (r.max(axis=0) <= level)
        if name == "average":
            c = v.close(int(level))
            return c[-1] > c.mean(axis=0)
        if name == "near_high":
            c = v.close(YEAR)
            return c[-1] >= c.max(axis=0) * (1 - level)
        if name == "rsi":
            return rsi(v.close(RSI_WINDOW + 1)) <= level
        if name == "rise_6m":
            c = v.close(SIX_MONTHS + 1)
            return c[-1] > c[0]
    raise ValueError(f"unknown check {name!r}")


def passes(checks: Mapping[str, float] | Sequence[tuple[str, float]], needed: str, v) -> np.ndarray | None:
    """True where enough of the switched-on checks hold; None when none is on. "all_but_one" of one check is that
    check, and "any_3" of fewer than three is all of them: switching a check on is never without effect."""
    on = list(dict(checks).items())
    if not on:
        return None
    n = len(on)
    want = {"all": n, "all_but_one": max(1, n - 1), "any_3": min(3, n)}[needed]
    return np.sum([check(k, x, v) for k, x in on], axis=0) >= want
