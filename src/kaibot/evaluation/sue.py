"""SUE from SEC data for `earnings_surprise_drift` (docs/prereg/earnings_surprise_drift.md and its Amendment 1, section
3). Research only, pure: tables in, `Surprise`s out.

    SUE = (EPS_q - EPS_{q-4}) / sd(EPS_j - EPS_{j-4}, the 8 quarters j before q, at least 4 present)

A report is a `report` row of announcements.parquet (exact acceptance time). Its quarter q is the latest one with a
period end before that time and at most 100 days before it. The report is tradable from the open of session E, the
first one that opens after the acceptance and is on or after the day EPS_q is in the XBRL store. Every EPS used is the
version known on E (`available_date <= E`).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np
import pandas as pd

from kaibot.strategies.surprise_drift import Surprise

CONCEPTS = ("EarningsPerShareDiluted", "EarningsPerShareBasic")  # in order of preference
QUARTER, YEAR = (80, 100), (350, 380)  # days, as kaibot.data.fundamentals.PERIODS
MATCH_DAYS = 100  # the report comes at most this long after the end of its quarter
LATE_DAYS = 60  # EPS_q must be in the store within this long of the report
NEAR = 20  # quarter q - i ends within this many days of its place
QUARTER_DAYS = 91.3125
SD_FLOOR = 0.01


class NoEPS(RuntimeError):
    """The XBRL store holds no earnings per share: the SUE variant cannot be tested."""


def eps_rows(facts: pd.DataFrame) -> pd.DataFrame:
    """The store's EPS rows; NoEPS when it has none."""
    f = facts[facts["concept"].isin(CONCEPTS) & (facts["unit"] == "USD/shares")]
    if not len(f):
        raise NoEPS("the XBRL store holds no EarningsPerShareDiluted or EarningsPerShareBasic in USD/shares: SUE-SEC "
                    "is not testable (docs/prereg/earnings_surprise_drift.md, Amendment 1). Nothing was run or logged")
    return f


@dataclass(frozen=True)
class Version:
    start: date
    end: date
    concept: str
    value: float
    filed: date
    available: date
    accn: str = ""


def versions(rows: pd.DataFrame) -> list[Version]:
    return [Version(r.period_start, r.period_end, r.concept, float(r.value), r.filed, r.available_date, str(r.accn))
            for r in rows.itertuples() if math.isfinite(float(r.value))]


def known(vs: Sequence[Version], on: date, split: Callable[[date, date], float]) -> dict[date, float]:
    """Quarter end -> EPS as known on `on`, in the shares of `on`. Per period: diluted before basic, then the version
    filed last. `split(a, b)`: new shares per old over the days after a, up to b. A year with exactly three quarters
    inside it gives its fourth."""
    best: dict[tuple[date, date], Version] = {}
    for x in vs:
        if x.available > on:
            continue
        key = (x.start, x.end)
        rank = (-CONCEPTS.index(x.concept), x.filed, x.accn)
        have = best.get(key)
        if have is None or rank > (-CONCEPTS.index(have.concept), have.filed, have.accn):
            best[key] = x
    value = {k: x.value / split(x.filed, on) for k, x in best.items()}

    def days(k: tuple[date, date]) -> int:
        return (k[1] - k[0]).days + 1

    quarters = {k: x for k, x in value.items() if QUARTER[0] <= days(k) <= QUARTER[1]}
    out = {k[1]: x for k, x in quarters.items()}
    for (a, b), x in value.items():
        if not YEAR[0] <= days((a, b)) <= YEAR[1] or b in out:
            continue
        inside = [q for (s, e), q in quarters.items() if s >= a - timedelta(days=3) and e < b]
        if len(inside) == 3:
            out[b] = x - sum(inside)
    return out


def back(eps: dict[date, float], q: date, i: int) -> float:
    """EPS of the quarter i before q: the one that ends nearest to its place, within NEAR days; NaN: none."""
    place = q - timedelta(days=round(i * QUARTER_DAYS))
    near = min(eps, key=lambda e: abs((e - place).days), default=None)
    return eps[near] if near is not None and abs((near - place).days) <= NEAR else math.nan


def sue(eps: dict[date, float], q: date, n: int = 8, least: int = 4) -> float | None:
    """The formula of the module docstring; None: no signal."""
    move = [back(eps, q, i) - back(eps, q, i + 4) for i in range(n + 1)]
    past = [x for x in move[1:] if math.isfinite(x)]
    if not math.isfinite(move[0]) or len(past) < least:
        return None
    sd = float(np.std(past, ddof=1))
    return move[0] / sd if sd >= SD_FLOOR else None


def surprises(reports: pd.DataFrame, facts: pd.DataFrame, column: dict[str, str], sessions: Sequence[date],
              split: Callable[[str, date, date], float], n: int = 8, least: int = 4) -> tuple[list[Surprise], dict]:
    """Every report's SUE. `reports`: company, cik, accepted_ts, session (the first that opens after it); `column`:
    company -> the price store's key; `sessions`: the store's days, a `Surprise.session` is a place in it;
    `split(key, a, b)`: see `known`. Also the coverage the pre-registration asks for."""
    by_cik = {c: versions(g) for c, g in eps_rows(facts).groupby("cik")}
    days = np.asarray(list(sessions), dtype="datetime64[D]")
    out: list[Surprise] = []
    count = {"reports": 0, "with_quarter": 0, "eps_in_time": 0, "eps_at_first_open": 0, "signals": 0}
    lags: list[int] = []
    for r in reports[reports["report"].astype(bool)].itertuples():
        key = column.get(r.company)
        if key is None or np.datetime64(r.session, "D") < days[0]:
            continue
        count["reports"] += 1
        vs = by_cik.get(r.cik, [])
        told = pd.Timestamp(r.accepted_ts).tz_convert("America/New_York").date()
        ends = [x.end for x in vs if x.end < told <= x.end + timedelta(days=MATCH_DAYS)]
        if not ends:
            continue
        count["with_quarter"] += 1
        q = max(ends)

        def split_of(a: date, b: date, key: str = key) -> float:
            return split(key, a, b)

        first = next((d for d in sorted({x.available for x in vs if x.end <= q})
                      if d <= told + timedelta(days=LATE_DAYS) and q in known(vs, d, lambda a, b: 1.0)), None)
        if first is None:
            continue
        count["eps_in_time"] += 1
        i0 = int(np.searchsorted(days, np.datetime64(r.session, "D")))
        i = max(i0, int(np.searchsorted(days, np.datetime64(first, "D"))))
        if i >= len(days):
            continue
        count["eps_at_first_open"] += int(i == i0)
        lags.append(i - i0)
        x = sue(known(vs, days[i].astype(object), split_of), q, n, least)
        if x is not None:
            count["signals"] += 1
            out.append(Surprise(key, i, x))
    return out, {**count, "median_lag_sessions": float(np.median(lags)) if lags else None}


def split_between(data) -> Callable[[str, date, date], float]:
    """`split(key, a, b)` from the store's split rows of a `DailyData`: the product of the ratios of the sessions after
    day a, up to day b."""
    days = np.asarray(data.dates, dtype="datetime64[D]")

    def f(key: str, a: date, b: date) -> float:
        j = data._col.get(key)
        if j is None or data.split is None:
            return 1.0
        lo = int(np.searchsorted(days, np.datetime64(a, "D"), side="right"))
        hi = int(np.searchsorted(days, np.datetime64(b, "D"), side="right"))
        r = np.array([data.split_at(i, j) for i in range(lo, hi)], dtype=float)
        return float(r.prod()) if r.size else 1.0

    return f
