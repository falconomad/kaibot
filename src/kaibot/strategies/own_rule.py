"""`own_rule`: the owner's own rule inside a Custom profile (decision 31's Amendment "one builder", 23 Dec 2026).

One or two of the rule builder's six signals (`user_rule.SIGNALS`), computed by the rule cards' own code
(`user_rule.signal_score`: the percentile rank of each signal, and the mean of the two ranks), inside the shape of
Custom's other rules (`momentum._Momentum`): buy from the top x%, keep while in the top y%, at most N stocks, weekly
or monthly, the market filter, the trend exit, resizing in even weeks. All of them come from the profile
(`engine/profile_rules.py`); this file adds the choice of signals and nothing else.

`trend_exit` on: as trend_momentum, a stock below its 100-day average or with a day above 15% in the last 90 is neither
bought nor kept. Off: that check is not made at all, so "calm" or "12-month rise" alone decides.

The registered object has no signals: it decides nothing, buys nothing and sells nothing. It is what an engine holds
when a run's profile was refused or cannot be read, so a book bought by an owner's signals is never re-ranked by a
guess (the run end, the halts and the owner's stop still act). docs/prereg/own_rule.md."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

import numpy as np

from kaibot.strategies.momentum import TrendMomentum
from kaibot.strategies.user_rule import NEEDS, SIGNALS, signal_score

NAME = "own_rule"


def signal_keys(first: object, second: object = None) -> tuple[str, ...]:
    """The profile's two signal settings as the rule's keys. `none` or nothing as the second: one signal. Refused
    (ValueError), never guessed: an unknown key, no first signal, the same signal twice."""
    keys = [first] if second in (None, "none") else [first, second]
    for k in keys:
        if not isinstance(k, str) or k not in SIGNALS:
            raise ValueError(f"signal {k!r} is not one of {', '.join(SIGNALS)}")
    if len(set(keys)) != len(keys):
        raise ValueError(f"the second signal must differ from the first ({first})")
    return tuple(keys)  # type: ignore[arg-type]


@dataclass(frozen=True)
class OwnRule(TrendMomentum):
    name: str = NAME
    signal_keys: Sequence[str] = ()
    rule = NAME

    @property
    def warmup(self) -> int:
        return max(super().warmup, *(NEEDS[k] for k in self.signal_keys), 0)

    def decision_day(self, prev: date, fill: date) -> bool:
        return bool(self.signal_keys) and super().decision_day(prev, fill)

    def signals(self, v):
        _, ok, broken = super().signals(v)
        ok = np.asarray(ok, dtype=bool)
        score = signal_score(self.signal_keys, v, ok) if self.signal_keys else np.full(len(ok), np.nan)
        return score, ok, broken if self.trend_exit else lambda j: None
