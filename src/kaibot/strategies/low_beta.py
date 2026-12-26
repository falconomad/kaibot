"""`low_beta_sleeve` (docs/prereg/low_beta_sleeve.md, frozen): the fifth of the universe that moves least with SPY,
decided monthly, equal risk a name, at most 25% of equity a sector. Research only: in no registry, so nothing live can
switch it on.

`beta` is the slope of a stock's daily returns on SPY's over the last 252, from closes up to the decision close.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from datetime import date

import numpy as np

from kaibot.risk.portfolio import PortfolioBuilder
from kaibot.strategies.momentum import SMA_MARKET, _Momentum, is_monthly_decision

# the pre-registration's five, one setting each
NEIGHBOURS: dict[str, dict] = {
    "beta126": {"beta_window": 126},
    "lowest10": {"enter_top": 0.10, "exit_top": 0.10},
    "lowest30": {"enter_top": 0.30, "exit_top": 0.30},
    "sector40": {"max_sector_pct": 40.0},
    "spyfilter": {"market_filter": True},
}


def beta(c: np.ndarray, spy: int) -> np.ndarray:
    """`c`: n + 1 closes (rows, oldest first) -> each column's beta to column `spy` over the n returns between them;
    NaN where a close is missing, and everywhere when SPY's is missing or never moved."""
    with np.errstate(invalid="ignore", divide="ignore"):
        r = c[1:] / c[:-1] - 1
        m = r[:, spy] - r[:, spy].mean()
        var = float(m @ m)
        if not (math.isfinite(var) and var > 0):
            return np.full(c.shape[1], np.nan)
        return m @ (r - r.mean(axis=0)) / var


@dataclass(frozen=True)
class LowBetaSleeve(_Momentum):
    name: str = "low_beta_sleeve"
    max_names: int = 30
    enter_top: float = 0.20
    exit_top: float = 0.20
    market_filter: bool = False
    beta_window: int = 252
    max_sector_pct: float = 25.0
    rule = "low_beta_sleeve"

    @property
    def warmup(self) -> int:
        return max(self.beta_window + 1, SMA_MARKET)

    def own_day(self, prev: date, fill: date) -> bool:
        return is_monthly_decision(prev, fill)

    def resize_week(self, fill: date) -> bool:
        return True  # row 7: at every decision, and it decides once a month

    def signals(self, v):
        """The score is minus the beta (the ranking takes the highest first); a rank-only rule: no other exit."""
        return -beta(v.close(self.beta_window + 1), v.spy), v.ok(), lambda j: None

    def neighbours(self) -> list[LowBetaSleeve]:
        return [self.with_params(name=f"{self.rule}~{n}", **kw) for n, kw in NEIGHBOURS.items()]

    def builder(self, base: PortfolioBuilder) -> PortfolioBuilder:
        """The shared sizing (`engine.daily.momentum_builder`) with this rule's own sector cap, never a wider one."""
        cap = min(self.max_sector_pct, base.limits.max_sector_pct)
        return replace(base, limits=replace(base.limits, max_sector_pct=cap))
