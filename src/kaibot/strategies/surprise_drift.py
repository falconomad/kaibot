"""`earnings_surprise_drift` (docs/prereg/earnings_surprise_drift.md with Amendment 1, frozen). Research only: in no
registry, so nothing live can switch it on.

`SurpriseDrift`: buys the top fifth of the stocks with a fresh surprise and sells each a fixed number of sessions after
its fill. The surprises are given as `Surprise`s (`evaluation/sue.py` computes them); this file reads no earnings data.
`BeforeReport`: a filter around another rule. It takes a stock off the buy list in the three sessions before its next
report is expected. It never adds, sells or sizes anything.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta

import numpy as np

from kaibot.strategies.base import Event, Holding, Mode, TargetList, When
from kaibot.strategies.momentum import SMA_MARKET, DailyContext, market_on

HOLDS = (20, 40, 60)
NEIGHBOURS: dict[str, dict] = {  # the pre-registration's five, one setting each; `sue_sd12` changes the events instead
    "sue_n3": {"fresh": 3},
    "sue_n10": {"fresh": 10},
    "sue_tercile": {"top": 1 / 3},
    "sue_sd12": {},
    "sue_no_winsor": {"winsor": None},
}


@dataclass(frozen=True)
class Surprise:
    """One report's surprise. `session`: the row (session index) from whose OPEN on it could be traded."""

    symbol: str
    session: int
    value: float


def winsorised(value: np.ndarray, seen: np.ndarray, winsor: float | None) -> np.ndarray:
    """`value` cut to the `winsor` and 1 - `winsor` quantiles of every value seen so far (linear); None: as it is."""
    if winsor is None:
        return value
    lo, hi = np.quantile(seen, [winsor, 1 - winsor])
    return np.clip(value, lo, hi)


@dataclass(frozen=True)
class SurpriseDrift:
    events: tuple[Surprise, ...]
    max_hold: int  # sold in the session this many after the first buy (engine/daily.price_exits)
    name: str = "earnings_surprise_drift"
    fresh: int = 5
    top: float = 0.20
    winsor: float | None = 0.01
    max_names: int = 30
    atr_risk: float = 0.001  # not read with size_by "same"; the builder asks for it
    size_by: str = "same"
    market_filter: bool = True
    mode: Mode = Mode.SHADOW
    holding: Holding = Holding.MULTI_DAY
    schedule: tuple[When, ...] = (When(Event.AFTER_CLOSE),)
    owner_filters: bool = False
    room: bool = False
    warmup: int = SMA_MARKET
    rule = "earnings_surprise_drift"

    def __post_init__(self) -> None:
        ev = sorted(self.events, key=lambda e: e.session)
        object.__setattr__(self, "events", tuple(ev))
        object.__setattr__(self, "_at", np.array([e.session for e in ev], dtype=int))
        object.__setattr__(self, "_value", np.array([e.value for e in ev], dtype=float))

    def with_params(self, **kw) -> SurpriseDrift:
        return replace(self, **kw)

    def signal(self, v) -> dict[int, float]:
        """column -> the winsorised surprise of its latest report, of the reports tradable in the last `fresh` sessions
        up to row k, among the stocks of the universe on row k."""
        n = int(np.searchsorted(self._at, v.k, side="right"))  # nothing after the decision close
        first = int(np.searchsorted(self._at, v.k - self.fresh + 1, side="left"))
        if first >= n:
            return {}
        cut = winsorised(self._value[first:n], self._value[:n], self.winsor)
        ok, out = v.ok(), {}
        for e, x in zip(self.events[first:n], cut.tolist(), strict=True):
            j = v.d._col.get(e.symbol)
            if j is not None and ok[j]:
                out[j] = x
        return out

    def pool(self, v) -> np.ndarray:
        """The candidate pool on row k: every column with a signal (what S3's random portfolios draw from)."""
        return np.array(sorted(self.signal(v)), dtype=int)

    def signals(self, v):
        """The engine's shape of the same signal (score, universe, a rule's own exit): a buy the venue cut short is sent
        again only while its report is still fresh (`engine.daily.carry_targets`)."""
        score = np.full(len(v.symbols), np.nan)
        for j, x in self.signal(v).items():
            score[j] = x
        return score, v.ok(), lambda j: None

    def on_event(self, ctx: DailyContext) -> TargetList | None:
        if ctx.event is not Event.AFTER_CLOSE:
            return None
        v = ctx.view
        got = self.signal(v)
        if not got or (self.market_filter and not market_on(v.close(SMA_MARKET)[:, v.spy])):
            return None  # nothing new to buy; the holdings end by `max_hold`
        order = sorted(got, key=lambda j: (-got[j], j))
        buy = [v.symbols[j] for j in order[:math.ceil(self.top * len(order))] if v.symbols[j] not in ctx.held]
        if not buy:
            return None
        weights = {**{s: 1.0 for s in ctx.held}, **{s: 1.0 for s in buy}}
        return TargetList(self.name, ctx.fill_session, weights, sizing=self.size_by, resize=False,
                          features={"keep": list(ctx.held), "buy": buy, "sell": {}, "ranked": len(order)})

    def on_fill(self, fill: float, risk_ps: float) -> tuple[float, float | None]:
        return fill - risk_ps, None

    def manage(self, ctx, pos):
        return None

    def close_out(self, ctx, pos):
        return None


LEAD = 3  # the filter: no new buy in the three sessions before the expected report


@dataclass
class BeforeReport:
    """`base` without new buys just before an expected report. `expected(symbol, k, day)`: the next report day as
    estimated at the close of row k for a decision on `day`, or None. `sessions(a, b)`: the exchange's sessions from a
    to b. Everything else (days, exits, sizes) is the base rule's."""

    base: object
    expected: Callable[[str, int, date], date | None]
    sessions: Callable[[date, date], Sequence[date]]
    name: str = "trend_momentum~no_buy_before_report"
    stopped: list[tuple[date, str]] = field(default_factory=list)  # (fill session, stock) taken off the list

    def __getattr__(self, attr):
        if attr.startswith("__") or attr == "base":  # copy and pickle ask before `base` exists
            raise AttributeError(attr)
        return getattr(self.base, attr)

    def blocked(self, symbol: str, k: int, day: date, fill: date) -> bool:
        x = self.expected(symbol, k, day)
        if x is None or x <= fill:
            return False
        # x > fill, so the report session R (the first on or after x) comes after the fill. The fill is one of the LEAD
        # sessions before R exactly when at most LEAD - 1 sessions lie strictly between the fill and x
        return len(self.sessions(fill + timedelta(days=1), x - timedelta(days=1))) <= LEAD - 1

    def on_event(self, ctx: DailyContext) -> TargetList | None:
        tl = self.base.on_event(ctx)
        if tl is None:
            return None
        off = [s for s in tl.weights if s not in ctx.held and self.blocked(s, ctx.view.k, ctx.session,
                                                                          ctx.fill_session)]
        self.stopped += [(ctx.fill_session, s) for s in off]
        weights: Mapping[str, float] = {s: w for s, w in tl.weights.items() if s not in off}
        return replace(tl, strategy=self.name, weights=weights, features={**tl.features, "before_report": off})
