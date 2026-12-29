"""Diagnostics of a research run, shown beside its result and never judged (the owner's brief of December 2026).

Pure functions of daily returns or of closed positions. No gate reads them: the marks are `gate_v3`'s alone, and
choosing a rule by one of these numbers would be a choice the trial registry does not see. A figure that cannot be
computed is None with no stand-in (a run without a loss has no profit factor, not an infinite one).

- `sortino`: mean daily return over the downside deviation (below 0, over ALL sessions), a year.
- `calmar`: compound annual growth over the maximum drawdown.
- `recovery`: how long the account stays below its own earlier high, in sessions.
- `expected_shortfall`: the mean loss of the worst (1 - level) share of days, as a positive share (0.03 = -3%).
- `positions`: win rate, profit factor and holding period of closed positions; a position's partial sales count with
  the position, not as trades of their own.
"""

from __future__ import annotations

import math
from collections.abc import Iterable

import numpy as np
import pandas as pd

from kaibot.evaluation.metrics import profit_factor
from kaibot.evaluation.mtm import PERIODS, _arr, cagr, dated, max_drawdown

SHORTFALL_LEVEL = 0.975
MIN_TAIL_DAYS = 5  # fewer days than this in the tail: no expected shortfall (200 sessions at 97.5%)


def sortino(returns, *, target: float = 0.0, periods: int = PERIODS) -> float | None:
    """(mean - target) / sqrt(mean(min(r - target, 0)^2)) * sqrt(periods). `target`: a daily return."""
    r = _arr(returns) - target
    if not r.size:
        return None
    down = math.sqrt(float(np.mean(np.minimum(r, 0.0) ** 2)))
    return float(r.mean() / down * math.sqrt(periods)) if down > 0 else None


def calmar(returns, *, periods: int = PERIODS) -> float | None:
    r = _arr(returns)
    fall = max_drawdown(r)
    return float(cagr(r, periods) / fall) if fall > 0 else None


def recovery(returns) -> dict:
    """`deepest_recovery`: sessions from the low of the largest drawdown to the first close at or above the high
    before it (None: not recovered yet, or no drawdown). `longest_under_water`: the longest run of closes below an
    earlier high, a run still open at the end included. `under_water_now`: that open run's sessions, 0 at a high.
    The account starts at 1 before the first session, as in `mtm.max_drawdown`."""
    eq = np.r_[1.0, np.cumprod(1.0 + _arr(returns))]
    peak = np.maximum.accumulate(eq)
    under = eq < peak * (1.0 - 1e-12)
    longest = now = 0
    for u in under:
        now = now + 1 if u else 0
        longest = max(longest, now)
    back = None
    if under.any():
        low = int(np.argmax(1.0 - eq / peak))
        up = np.flatnonzero(~under[low:])
        back = int(up[0]) if up.size else None
    return {"deepest_recovery": back, "longest_under_water": int(longest), "under_water_now": int(now)}


def expected_shortfall(returns, *, level: float = SHORTFALL_LEVEL) -> float | None:
    """One day, historical: the mean of the worst (1 - level) * n days, the last of them counted by its fraction.
    None with fewer than `MIN_TAIL_DAYS` days in the tail. A negative figure: even the worst days gained."""
    if not 0.0 < level < 1.0:
        raise ValueError(f"level={level!r} must be between 0 and 1")
    r = np.sort(_arr(returns))
    k = round((1.0 - level) * r.size, 9)
    if k < MIN_TAIL_DAYS:
        return None
    whole = int(k)
    part = k - whole
    return float(-(r[:whole].sum() + (part * r[whole] if part > 0 else 0.0)) / k)


def positions(trades: Iterable, *, last=None) -> dict:
    """Closed positions of a book's trade rows (`symbol`, `date` = entry, `exit_date`, `hold_days`, `pnl`, `dividends`,
    `reason`). A partial sale (`reason == "resize"`) adds to the position it was cut from, so a position still open
    at the end is not counted. Dividends count as profit. `last`: positions closed after this date are left out."""
    until = None if last is None else pd.Timestamp(str(last))
    pnl: dict[tuple, float] = {}
    hold: dict[tuple, int] = {}
    for t in trades:
        if until is not None and pd.Timestamp(str(t.exit_date)) > until:
            continue
        key = (t.symbol, str(t.date))
        pnl[key] = pnl.get(key, 0.0) + float(t.pnl) + float(getattr(t, "dividends", 0.0) or 0.0)
        if t.reason != "resize":
            hold[key] = int(t.hold_days)
    got = [pnl[k] for k in hold]
    if not got:
        return {"closed": 0, "win_rate": None, "profit_factor": None, "hold_sessions_mean": None,
                "hold_sessions_median": None}
    pf = profit_factor(got)
    days = list(hold.values())
    return {"closed": len(got), "win_rate": sum(p > 0 for p in got) / len(got),
            "profit_factor": pf if math.isfinite(pf) else None,
            "hold_sessions_mean": float(np.mean(days)), "hold_sessions_median": float(np.median(days))}


def diagnostics(net: pd.Series, trades: Iterable = (), *, last=None) -> dict:
    """All of them for one run, on the sessions up to `last` (the end of the research window: the hold-out is never
    read here). `judged` is always False."""
    net = dated(net)
    if last is not None:
        net = net[net.index <= pd.Timestamp(str(last))]
    return {"judged": False, "sessions": int(net.size),
            "last_session": str(net.index[-1].date()) if net.size else None,
            "sortino": sortino(net), "calmar": calmar(net) if net.size else None,
            "expected_shortfall_1d": expected_shortfall(net), "shortfall_level": SHORTFALL_LEVEL,
            **recovery(net), **positions(trades, last=last)}


HEADER = ("| Run | Sortino | Calmar | Worst 2.5% of days, mean loss | Sessions to recover from the deepest fall | "
          "Longest time below a high (sessions) | Closed positions | Won | Profit factor | Mean / median holding "
          "(sessions) |")


def table(rows: Iterable[tuple[str, dict]]) -> list[str]:
    """Markdown lines, with the words that no gate reads it."""
    def num(x, form: str = ".2f") -> str:
        return "n/a" if x is None else format(x, form)

    out = ["Diagnostics (information only: no mark reads them; research window only)", "", HEADER,
           "|" + "---|" * 10]
    for name, d in rows:
        back = num(d["deepest_recovery"], "d")
        if d["deepest_recovery"] is None and d["under_water_now"]:
            back = "not yet"
        out.append(f"| {name} | {num(d['sortino'])} | {num(d['calmar'])} | {num(d['expected_shortfall_1d'], '.2%')} | "
                   f"{back} | {d['longest_under_water']} | {d['closed']} | {num(d['win_rate'], '.0%')} | "
                   f"{num(d['profit_factor'])} | {num(d['hold_sessions_mean'], '.1f')} / "
                   f"{num(d['hold_sessions_median'], '.0f')} |")
    return out
