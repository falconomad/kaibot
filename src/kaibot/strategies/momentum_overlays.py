"""Reduce-only sizes on top of `trend_momentum` (engine audit A1 section 8, candidates 2 and 3), frozen in
docs/prereg/trend_momentum_volcap.md and docs/prereg/trend_momentum_riskshare.md.

Research only: in no registry and imported by no live module. `engine.daily.run_daily` takes a portfolio builder, so
the sizes live here and nothing in engine/ or risk/ changes. `OverlayBuilder` is the parent's own `PortfolioBuilder`:

1. it asks the parent's code for the parent's book U on this account's equity (whole shares, every cap of the parent);
2. a `shape` turns U into the shares to hold. The two rules' shapes only cut; the builder checks it for them (`reduce`);
3. it remembers U, so that at the next decision the parent's code sees the book the parent would hold, not the cut one.

While nothing is cut, the plan is the parent's own, unchanged. The builder reads closes up to the decision's close only
(`data.view(k)`). It holds one run's state: every run needs a fresh one (`overlay`).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, fields
from typing import Any

import numpy as np

from kaibot.risk.portfolio import Instrument, Plan, PortfolioBuilder, exposures
from kaibot.strategies.base import TargetList

YEAR = 252
VOL_CAP, VOL_WINDOWS = 0.15, (20, 60)  # trend_momentum_volcap, rows 6 and 7
COV_WINDOW, SHARE_MULTIPLE = 120, 2.0  # trend_momentum_riskshare, rows 3 and 6
SHARE_TOL, SHARE_PASSES = 1e-3, 200
REF_WINDOW = 60  # the reference table's inverse volatility

VOLCAP_NEIGHBOURS: dict[str, dict] = {"cap12": {"cap": 0.12}, "cap18": {"cap": 0.18}, "long60": {"windows": (60,)}}
RISKSHARE_NEIGHBOURS: dict[str, dict] = {"share150": {"multiple": 1.5}, "share300": {"multiple": 3.0},
                                         "window250": {"window": 250}}


# ---------------------------------------------------------------- the arithmetic (pure)


def book_returns(close: np.ndarray) -> tuple[np.ndarray, float]:
    """(n x N returns, share of filled cells) of n + 1 closes. A missing return is the mean of the other stocks'
    that session, 0 when no stock has one."""
    with np.errstate(invalid="ignore", divide="ignore"):
        r = close[1:] / close[:-1] - 1
    miss = ~np.isfinite(r)
    if miss.any():
        have = (~miss).sum(axis=1)
        mean = np.where(miss, 0.0, r).sum(axis=1) / np.maximum(have, 1)
        r = np.where(miss, mean[:, None], r)
    return r, float(miss.mean()) if miss.size else 0.0


def book_vol(r: np.ndarray, w: np.ndarray, n: int) -> float:
    """A year's volatility of today's weights over the last n sessions."""
    return float(np.std((r @ w)[-n:], ddof=1) * math.sqrt(YEAR))


def ledoit_wolf(r: np.ndarray) -> tuple[np.ndarray, float]:
    """(covariance, shrinkage) of T x N returns: Ledoit and Wolf (2004), towards constant correlation, divisor T."""
    t, n = r.shape
    x = r - r.mean(axis=0)
    c = x.T @ x / t
    var = np.diag(c).copy()
    if n < 2 or not (var > 0).all():
        return c, 0.0
    sd = np.sqrt(var)
    rbar = ((c / np.outer(sd, sd)).sum() - n) / (n * (n - 1))
    target = rbar * np.outer(sd, sd)
    np.fill_diagonal(target, var)
    x2 = x * x
    pi = x2.T @ x2 / t - c * c
    theta = (x2 * x).T @ x / t - var[:, None] * c  # the covariance of c[i, i] with c[i, j]
    np.fill_diagonal(theta, 0.0)
    rho = np.trace(pi) + rbar * float((np.outer(1 / sd, sd) * theta).sum())
    gamma = float(((c - target) ** 2).sum())
    if gamma <= 0:
        return c, 0.0
    d = min(1.0, max(0.0, (float(pi.sum()) - rho) / gamma / t))
    return d * target + (1 - d) * c, d


def risk_shares(w: np.ndarray, cov: np.ndarray) -> np.ndarray:
    """Each holding's share of the book's variance; they add up to 1."""
    m = cov @ w
    total = float(w @ m)
    return w * m / total if total > 0 else np.zeros_like(w)


def cut_to_share(w: np.ndarray, cov: np.ndarray, multiple: float = SHARE_MULTIPLE) -> np.ndarray:
    """The weights with every risk share at or below `multiple` / N (one part in a thousand of slack), cut only."""
    n, out = len(w), w.astype(float).copy()
    limit = multiple / n if n else 1.0
    if limit >= 1:
        return out
    for _ in range(SHARE_PASSES):
        share = risk_shares(out, cov)
        over = share > limit * (1 + SHARE_TOL)
        if not over.any():
            break
        out[over] *= np.sqrt(limit / share[over])
    return out


# ---------------------------------------------------------------- shapes: the parent's book -> the shares to hold


@dataclass(frozen=True)
class Book:
    """The parent's book at one decision: `shares`, prices, account weights, and the closes up to the decision."""

    symbols: tuple[str, ...]
    shares: np.ndarray
    px: np.ndarray
    equity: float
    closes: Callable[[int], np.ndarray]  # n -> the last n closes of the book's stocks, oldest first
    sectors: tuple[str, ...]
    past: int  # sessions before the decision's close

    @property
    def weights(self) -> np.ndarray:
        return self.shares * self.px / self.equity


def _shares(book: Book, factor) -> np.ndarray:
    """Row 8 / row 7: whole shares, at least one of what the parent holds. The hair above the product keeps a factor
    of exactly 1 from losing a share to rounding."""
    return np.minimum(book.shares, np.maximum(1.0, np.floor(factor * book.shares + 1e-9)))


@dataclass(frozen=True)
class VolCap:
    """docs/prereg/trend_momentum_volcap.md: the whole book x min(1, cap / forecast)."""

    cap: float = VOL_CAP
    windows: tuple[int, ...] = VOL_WINDOWS
    reduce = True

    def __call__(self, book: Book) -> tuple[np.ndarray, dict]:
        n = max(self.windows)
        if book.past < n:
            return book.shares.copy(), {"scale": 1.0, "forecast": None}
        r, filled = book_returns(book.closes(n + 1))
        f = max(book_vol(r, book.weights, m) for m in self.windows)
        scale = min(1.0, self.cap / f) if f > 0 else 1.0
        return _shares(book, scale), {"scale": scale, "forecast": f, "filled": filled}


@dataclass(frozen=True)
class RiskShare:
    """docs/prereg/trend_momentum_riskshare.md: no holding with more than `multiple` / N of the book's variance."""

    multiple: float = SHARE_MULTIPLE
    window: int = COV_WINDOW
    reduce = True

    def __call__(self, book: Book) -> tuple[np.ndarray, dict]:
        if book.past < self.window:
            return book.shares.copy(), {"cut": 0, "shrinkage": None}
        r, filled = book_returns(book.closes(self.window + 1))
        cov, d = ledoit_wolf(r)
        w = book.weights
        new = cut_to_share(w, cov, self.multiple)
        return _shares(book, new / w), {"cut": int((new < w).sum()), "shrinkage": d, "filled": filled,
                                        "top_share": float(risk_shares(w, cov).max()) * len(w)}


@dataclass(frozen=True)
class SameDollars:
    """The reference table (never a candidate): the parent's stocks and total dollars, split `equal`ly or by
    `inverse_volatility`, then cut to the name cap and, in proportion, to the sector cap."""

    how: str = "equal"
    name_cap: float = 0.15
    sector_cap: float = 0.40
    reduce = False

    def __call__(self, book: Book) -> tuple[np.ndarray, dict]:
        n = len(book.symbols)
        part = np.ones(n)
        if self.how == "inverse_volatility":
            sd = np.std(book_returns(book.closes(REF_WINDOW + 1))[0], axis=0, ddof=1)
            part = 1 / np.where(sd > 0, sd, np.inf) if (sd > 0).any() else part
        w = np.minimum(part / part.sum() * book.weights.sum(), self.name_cap)
        for s in set(book.sectors):
            mine = np.array([x == s for x in book.sectors])
            if (total := w[mine].sum()) > self.sector_cap:
                w[mine] *= self.sector_cap / total
        return np.maximum(1.0, np.floor(w * book.equity / book.px + 1e-9)), {}


# ---------------------------------------------------------------- the builder


@dataclass
class _Memory:
    """What the last decision left: symbol -> (the parent's shares, the target, the price), and its session."""

    session: int | None = None
    names: dict[str, tuple[int, int, float]] = field(default_factory=dict)
    log: list[dict] = field(default_factory=list)  # one row a decision, for the report and the tests


@dataclass(frozen=True)
class OverlayBuilder(PortfolioBuilder):
    data: Any = None  # engine.daily.DailyData
    shape: Callable[[Book], tuple[np.ndarray, dict]] | None = None
    memory: _Memory = field(default_factory=_Memory)

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.fill != "ranked" or self.index_symbol is not None or self.data is None or self.shape is None:
            raise ValueError("an overlay needs the ranked fill, the daily data and a shape, and no index mode")

    @property
    def log(self) -> list[dict]:
        return self.memory.log

    def _parents(self, i: int, held: Mapping[str, int], px: Mapping[str, float], equity: float) -> dict[str, int]:
        """The shares the parent would hold now, for every stock held (volcap row 3)."""
        m, out, gain = self.memory, {}, 0.0
        for s, h in held.items():
            if s not in m.names:
                out[s] = float(h)
                continue
            u, t, p0 = m.names[s]
            split = 1.0
            for x in range(m.session + 1, i + 1):
                split *= self.data.split_at(x, self.data.col(s))
            out[s] = float(h) if u == t else u * split * min(1.0, h / (t * split))
            gain += (out[s] - h) * (px[s] - p0 / split)
        ratio = equity / (equity + gain) if equity + gain > 0 else 1.0
        return {s: max(1, math.floor(q * ratio + 1e-9)) for s, q in out.items()}

    def build(self, targets: Iterable[TargetList], current: Mapping, market: Mapping[str, Instrument], *,
              equity: float, budgets=None, index_up=None, other_exposure: float = 0.0,
              cash: float | None = None) -> Plan:
        (tl,) = targets
        name, i = tl.strategy, self.data.index_of(tl.session)
        if any(k[0] != name for k in current) or cash is None:
            raise ValueError("an overlay sizes one rule's own account, with its cash")
        held = {s: int(math.floor(float(q) + 1e-9)) for (_, s), q in current.items() if float(q) >= 1}
        px = {s: float(market[s].px) for s in held}
        would = self._parents(i, held, px, float(equity))
        base = super().build([tl], {(name, s): q for s, q in would.items()}, market, equity=equity, budgets=budgets,
                             index_up=index_up, other_exposure=other_exposure,
                             cash=cash - sum((would[s] - h) * px[s] for s, h in held.items()))
        parent = {s: int(q) for (_, s), q in base.targets.items() if q > 0}
        syms = tuple(parent)
        target, note = dict(parent), {}
        if syms:
            cols = [self.data.col(s) for s in syms]
            book = Book(syms, np.array([parent[s] for s in syms], dtype=float),
                        np.array([float(market[s].px) for s in syms]), float(equity),
                        lambda n: self.data.view(i - 1).close(n)[:, cols],
                        tuple(market[s].sector or f"own:{s}" for s in syms), i - 1)
            got, note = self.shape(book)
            if self.shape.reduce and not (got <= book.shares).all():
                raise AssertionError("a reduce-only shape asked for more than the parent holds")
            target = {s: int(q) for s, q in zip(syms, got, strict=True)}
        self.memory.session = i
        self.memory.names = {s: (parent[s], target[s], float(market[s].px)) for s in syms}
        self.memory.log.append({"i": i, "equity": float(equity), "parent": parent, "target": dict(target),
                                "px": {s: float(market[s].px) for s in syms},
                                "atr": {s: float(market[s].atr20) for s in syms}, **note})
        if target == parent and would == held:
            return base  # nothing cut now or before: the parent's own plan
        return self._plan(base, name, held, target, market, other_exposure)

    def _plan(self, base: Plan, name: str, held: Mapping[str, int], target: Mapping[str, int], market,
              other_exposure: float) -> Plan:
        """`target` as a plan: sales, then reductions (largest first), then increases, then purchases best first."""
        sells = [s for (_, s) in base.sequence if s in held and s not in target]
        sells += [s for s in held if s not in target and s not in sells]
        moved = sorted((s for s in held if s in target and target[s] != held[s]), key=lambda s: target[s] - held[s])
        buys = [s for (_, s) in base.sequence if s not in held and s in target]
        book = {(name, s): q for s, q in target.items()}
        full = {**book, **{(name, s): 0 for s in sells}}
        seq = [(name, s) for s in [*sells, *moved, *buys]]
        binding = {**base.binding, **{(name, s): "overlay" for s in target if target[s] != base.targets[(name, s)]}}
        return Plan(targets=dict(sorted(full.items())), orders={k: full[k] - held.get(k[1], 0) for k in seq},
                    binding=binding, skipped=base.skipped, exposure=exposures(book, market, other_exposure),
                    sequence=seq, guarded=base.guarded)


def overlay(parent: PortfolioBuilder, data, shape) -> OverlayBuilder:
    """A fresh overlay on the parent's builder, for one run."""
    return OverlayBuilder(**{f.name: getattr(parent, f.name) for f in fields(PortfolioBuilder)}, data=data,
                          shape=shape)
