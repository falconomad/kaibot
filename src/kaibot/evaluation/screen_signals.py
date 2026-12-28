"""Screen candidates that need more than closes: sectors and SEC company facts (pre-registered in
docs/prereg/addenda/screen_2026_12_residual_quality.md; the definitions are there). Research only; no engine or rule
imports this. Used by scripts/screen_batch.py, beside the price-only signals of `evaluation.screen.SIGNALS`.

Every score of decision row k reads closes at rows <= k and filings available on that day or before.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np
import pandas as pd

FINANCIALS = "XLF"
MIN_PEERS = 5  # other stocks of the sector a day's average needs
STALE_DAYS = 550  # the newest fiscal year may have ended at most this long before the decision day


@dataclass
class Panel:
    """What a signal may read. `sector`: one label a column (None: unknown). `gross_profitability`: (decisions x
    stocks), gross profit / assets as known on each decision day, NaN where missing; None: not loaded."""

    c: np.ndarray
    ok: np.ndarray
    spy: int
    sector: Sequence[str | None]
    gross_profitability: np.ndarray | None = None


@dataclass
class Scored:
    score: np.ndarray  # (decisions x stocks), NaN = not ranked
    against: np.ndarray | None = None  # the comparison's score on exactly the same stocks
    counts: dict | None = None
    coverage: float | None = None


def _rank(x: np.ndarray) -> np.ndarray:
    return pd.Series(x).rank(pct=True).to_numpy()


def _ratio(c: np.ndarray, a: int, b: int) -> np.ndarray:
    if b < 0:
        return np.full(c.shape[1], np.nan)
    with np.errstate(invalid="ignore", divide="ignore"):
        return c[a] / c[b] - 1


# ---------------------------------------------------------------- residual momentum


def residual_score(y: np.ndarray, factors: Sequence[np.ndarray], skip: int) -> float:
    """Regress returns `y` on a constant and `factors`; the sum of (y - factors' part) over all but the last `skip`
    days, over the standard error of the regression. The constant stays in: the errors alone sum to zero over the
    window, so their sum without the last days would only be the last days' reversal. NaN when nothing is left over."""
    x = np.column_stack([np.ones(len(y)), *factors])
    beta, *_ = np.linalg.lstsq(x, y, rcond=None)
    e = y - x @ beta
    vol = math.sqrt(float(e @ e) / (len(y) - x.shape[1]))
    if not vol > 1e-10:
        return math.nan
    own = y - x[:, 1:] @ beta[1:]
    return float(own[:len(y) - skip].sum()) / vol


def residual_momentum(p: Panel, rows: np.ndarray, window: int = 252, skip: int = 21) -> Scored:
    n, m = p.c.shape
    r = np.full((n, m), np.nan)
    with np.errstate(invalid="ignore", divide="ignore"):
        r[1:] = p.c[1:] / p.c[:-1] - 1
    peer = np.zeros((n, m), dtype=bool)
    peer[1:] = p.ok[:-1] & np.isfinite(r[1:])  # a member at the close before, with a return that day
    peer[:, p.spy] = False
    held = np.where(peer, r, 0.0)
    label = np.array([s or "" for s in p.sector], dtype=object)
    total = {s: (held[:, label == s].sum(axis=1), peer[:, label == s].sum(axis=1)) for s in set(label) - {""}}
    out = np.full((len(rows), m), np.nan)
    no_sector = 0
    for i, k in enumerate(int(x) for x in rows):
        lo = k - window + 1
        if lo < 1:
            continue
        spy = r[lo:k + 1, p.spy]
        for j in np.flatnonzero(p.ok[k] & np.isfinite(r[lo:k + 1]).all(axis=0)):
            factors = [spy]
            if label[j]:
                tot, cnt = total[label[j]]
                others = cnt[lo:k + 1] - peer[lo:k + 1, j]  # the average leaves the stock itself out
                if others.min() >= MIN_PEERS:
                    factors.append((tot[lo:k + 1] - held[lo:k + 1, j]) / others)
            no_sector += len(factors) == 1
            out[i, j] = residual_score(r[lo:k + 1, j], factors, skip)
    ranked = int(np.isfinite(out).sum())
    return Scored(out, counts={"ranked": ranked, "spy_only": int(no_sector),
                               "ranked_a_day": ranked / max(len(rows), 1)})


# ---------------------------------------------------------------- quality with momentum


def quality_momentum(p: Panel, rows: np.ndarray, back: int = 252, skip: int = 21, weight: float = 0.5) -> Scored:
    if p.gross_profitability is None:
        raise ValueError("no company facts loaded: gross profit / assets is missing for every stock")
    m = p.c.shape[1]
    stock = np.array([s != FINANCIALS for s in p.sector])
    score, mom_only = np.full((len(rows), m), np.nan), np.full((len(rows), m), np.nan)
    could = ranked = financials = 0
    by_year: dict[int, list[int]] = {}
    for i, k in enumerate(int(x) for x in rows):
        mom = _ratio(p.c, k - skip, k - back)
        base = p.ok[k] & np.isfinite(mom)
        want = base & stock
        have = want & np.isfinite(p.gross_profitability[i])
        financials += int((base & ~stock).sum())
        could, ranked = could + int(want.sum()), ranked + int(have.sum())
        by_year.setdefault(i // 12, [0, 0])
        by_year[i // 12][0] += int(have.sum())
        by_year[i // 12][1] += int(want.sum())
        mom_only[i, have] = mom[have]
        score[i, have] = (1 - weight) * _rank(mom[have]) + weight * _rank(p.gross_profitability[i][have])
    return Scored(score, mom_only, coverage=ranked / could if could else 0.0,
                  counts={"ranked": ranked, "no_gross_profit": could - ranked, "financials_left_out": financials,
                          "coverage_each_12_decisions": [a / b if b else 0.0 for a, b in by_year.values()]})


SIGNALS = {"residual_momentum": residual_momentum, "quality_momentum": quality_momentum}
NEEDS_FACTS = {"quality_momentum"}


# ---------------------------------------------------------------- the inputs


def gross_profitability(facts, companies: Sequence[str | None], days: Sequence[date]) -> np.ndarray:
    """(days x companies): gross profit of the newest fiscal year known on each day / total assets at that year's end,
    both as known that day (`facts`: `data.fundamentals.Fundamentals`, `available_date <= day`)."""
    cik_rows: dict[str, list] = {}
    for x in facts.ciks.itertuples():
        cik_rows.setdefault(str(x.company), []).append(x)

    def cik(company: str | None, d: date) -> str | None:
        hit = [x for x in cik_rows.get(company or "", ()) if x.cik and x.valid_from <= d
               and (pd.isna(x.valid_to) or x.valid_to > d)]
        return str(hit[-1].cik) if hit else None

    out = np.full((len(days), len(companies)), np.nan)
    for i, d in enumerate(days):
        mine = [cik(c, d) for c in companies]
        want = {x for x in mine if x}
        gp = facts.latest(d, "gross_profit", "FY", want)
        gp = gp[[e >= d - timedelta(days=STALE_DAYS) for e in gp["period_end"]]] if len(gp) else gp
        if gp.empty:
            continue
        a = facts.as_of(d, set(gp["cik"]), ["total_assets"])
        assets = {(x.cik, x.period_end): x.value for x in a.itertuples()}
        ratio = {}
        for x in gp.itertuples():
            total = assets.get((x.cik, x.period_end))
            if total is not None and total > 0 and math.isfinite(x.value):
                ratio[x.cik] = x.value / total
        out[i] = [ratio.get(c, np.nan) if c else np.nan for c in mine]
    return out


def sector_labels(symbols: Sequence[str], stocks: Sequence[int], universe: Mapping[str, str],
                  company: Mapping[str, str], extra: Mapping[str, str]) -> list[str | None]:
    """Today's label of each stock column: the universe file's, else sectors.csv by company; None: unknown (a company
    that left the index). Columns that are no stock (SPY, the sector ETFs) get none."""
    mine = set(int(j) for j in stocks)
    return [(universe.get(s) or universe.get(company.get(s, "")) or extra.get(company.get(s, "")))
            if j in mine else None for j, s in enumerate(symbols)]
