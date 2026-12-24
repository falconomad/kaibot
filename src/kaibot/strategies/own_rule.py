"""`own_rule`: the owner's own rule inside a Custom profile (decision 31's Amendment "one builder", 23 Dec 2026).

One to three signals (`own_signals.ALL_SIGNALS`: the rule cards' six and four more), each with a weight, scored by place
or by distance; for one or two equal ones of the six by place that is
the rule cards' own score (`user_rule.signal_score`).
Then up to seven yes/no checks a stock must pass to be bought (`own_signals.passes`). All inside the shape of Custom's
other rules (`momentum._Momentum`): buy from the top x%, keep while in the top y%, at most N stocks, weekly
or monthly, the market filter, the trend exit, resizing in even weeks. All of them come from the profile
(`engine/profile_rules.py`); this file adds the choice of signals and checks and nothing else.

`trend_exit` on: as trend_momentum, a stock below its 100-day average or with a day above 15% in the last 90 is neither
bought nor kept. Off: that check is not made at all, so "calm" or "12-month rise" alone decides.

The registered object has no signals: it decides nothing, buys nothing and sells nothing. It is what an engine holds
when a run's profile was refused or cannot be read, so a book bought by an owner's signals is never re-ranked by a
guess (the run end, the halts and the owner's stop still act). docs/prereg/addenda/own_rule.md."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

import numpy as np

from kaibot.strategies import own_signals as sig
from kaibot.strategies.momentum import TrendMomentum

NAME = "own_rule"


def signal_keys(first: object, *more: object) -> tuple[str, ...]:
    """The profile's signal settings as the rule's keys. `none` or nothing after the first: not used. Refused
    (ValueError), never guessed: an unknown key, no first signal, the same signal twice."""
    keys = [first, *(k for k in more if k not in (None, "none"))]
    for k in keys:
        if not isinstance(k, str) or k not in sig.ALL_SIGNALS:
            raise ValueError(f"signal {k!r} is not one of {', '.join(sig.ALL_SIGNALS)}")
    if len(set(keys)) != len(keys):
        raise ValueError(f"every signal must be a different one, got {', '.join(map(str, keys))}")
    return tuple(keys)  # type: ignore[arg-type]


@dataclass(frozen=True)
class OwnRule(TrendMomentum):
    name: str = NAME
    signal_keys: Sequence[str] = ()
    weights: Sequence[float] = ()  # one per signal; none: equal
    score: str = "place"  # one of own_signals.SCORES
    checks: Sequence[tuple[str, float]] = ()  # the checks that are on, with their levels
    checks_needed: str = "all"  # one of own_signals.NEEDED
    rule = NAME

    @property
    def warmup(self) -> int:
        return max(super().warmup, *(sig.ALL_NEEDS[k] for k in self.signal_keys),
                   *(sig.CHECK_NEEDS[k] for k, _ in self.checks), 0)

    def decision_day(self, prev: date, fill: date) -> bool:
        return bool(self.signal_keys) and super().decision_day(prev, fill)

    def signals(self, v):
        _, ok, broken = super().signals(v)
        ok = np.asarray(ok, dtype=bool)
        score = np.full(len(ok), np.nan)
        if self.signal_keys:
            score = sig.score(self.signal_keys, self.weights or [1.0] * len(self.signal_keys), self.score, v, ok)
        return score, ok, broken if self.trend_exit else lambda j: None

    def buyable(self, v) -> np.ndarray | None:
        return sig.passes(self.checks, self.checks_needed, v)
