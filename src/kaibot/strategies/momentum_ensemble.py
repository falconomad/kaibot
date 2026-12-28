"""`trend_momentum_ensemble`: docs/prereg/trend_momentum_ensemble.md, frozen (engine audit of December 2026).

`trend_momentum` with one change: a stock's place is the mean of its percentile ranks by the regression score over 60,
90 and 125 sessions, instead of the 90-session score alone. A stock needs all three scores to be ranked. Everything
else (decision day, buys, exits, resizes, sizing) is `TrendMomentum`'s own code.

Research only: not in `momentum.VERSIONS`, `registry.MULTI_DAY` or `registry.STRATEGIES`, so nothing live can switch it
on.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from kaibot.strategies.momentum import TrendMomentum, regression_score

WINDOWS = (60, 90, 125)
NEIGHBOURS: dict[str, dict] = {  # the pre-registration's five, one for one with `trend_momentum`'s
    "short": {"windows": (40, 60, 83)},  # every window x 60/90, as reg60
    "long": {"windows": (83, 125, 174)},  # every window x 125/90, as reg125
    "exit30": {"exit_top": 0.30},
    "nofilter": {"market_filter": False},
    "risk15": {"atr_risk": 0.0015},
}


def mean_rank(scores: list[np.ndarray], ok: np.ndarray) -> np.ndarray:
    """The mean over `scores` of each stock's percentile rank (the highest score 1, ties averaged) among the stocks
    that are `ok` and have every score; NaN for the others."""
    have = ok & np.all([np.isfinite(s) for s in scores], axis=0)
    return np.mean([pd.Series(np.where(have, s, np.nan)).rank(pct=True).to_numpy() for s in scores], axis=0)


@dataclass(frozen=True)
class TrendMomentumEnsemble(TrendMomentum):
    name: str = "trend_momentum_ensemble"
    windows: tuple[int, ...] = WINDOWS
    rule = "trend_momentum_ensemble"

    @property
    def warmup(self) -> int:
        return max(super().warmup, *self.windows)

    def signals(self, v):
        _, ok, sell_if = super().signals(v)
        c = v.close(max(self.windows))
        return mean_rank([regression_score(c[-n:]) for n in self.windows], ok), ok, sell_if

    def neighbours(self) -> list[TrendMomentumEnsemble]:
        return [self.with_params(name=f"{self.rule}~{n}", **kw) for n, kw in NEIGHBOURS.items()]
