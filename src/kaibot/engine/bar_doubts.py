"""Doubts about one stock's daily bars that hold back its BUYS (engine audit A3, D3 and D4). Before, each of these
three was a warning or a ping only, and the engine sized and bought on the number in doubt.

    bars_frozen            `daily_integrity`'s `stale` finding (STALE_RUN = 5 or more flat, unchanged bars in a row)
                           inside the ATR(20) window: a frozen feed shrinks the ATR, and the size is k / ATR (15 frozen
                           bars bought 3.4 times the shares). Clears when the run has left the window, or the bars are
                           corrected.
    last_close_unconfirmed the last close moved beyond `entry_checks`' price-jump line (8 standard deviations of the
                           stock's move against SPY, and at least 10%) with no corporate action, and the second source
                           did not confirm it. A real news move looks the same as a bad print (why `price_jump` is not
                           in the default set), so the nightly second source decides: a close it compared and found
                           within its tolerance is real. Only the last bar is judged, so an unconfirmed move holds the
                           stock for one session.
    second_source_disagrees the nightly comparison (`price_crosscheck`, check/second_source.json) found this stock's
                           close more than CLOSE_TOL (0.5%) away from the second source's. Clears when the stored close
                           is corrected, the next night's report no longer lists the stock, or the session has left the
                           ATR window. No report, or one without that session: nothing is held (as before).

No threshold is new. Buys of that one stock only: sales, exits and stops never ask, and no price is averaged or
replaced. The words of the block name the reason, as every data check's do (`LiveDaily.data_block`); these codes are
the engine's own and are not switchable one by one: they hold whenever the daily-data checks run
(KAIBOT_DAILY_CHECKS_BLOCK not off). A report that cannot be read holds buys (the caller fails closed:
`checks_failed`); one row of it that cannot be read holds that stock only, or, when it names none, is reported
(`report_rows_unreadable` in the heartbeat's block).
"""

from __future__ import annotations

import json
import logging
import math
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from kaibot.ingest import daily_integrity, price_crosscheck
from kaibot.ingest.daily_bars import actions_path, bars_path
from kaibot.ingest.entry_checks import PREFIX, DailyEntryChecks, _fingerprint, sigma_jumps

log = logging.getLogger(__name__)

ATR_SESSIONS = 20  # the window of the ATR(20) the size is made from
WORDS = {
    "bars_frozen": "the stock's daily prices stood still for days: its size cannot be trusted",
    "last_close_unconfirmed": "the last close is far out of the stock's usual range and no second source confirms it",
    "second_source_disagrees": "a second source has a different last close for the stock",
}


@dataclass(frozen=True)
class Doubt:
    """One doubt, with the shape of `entry_checks.Block` (the journal, the event and the reason read the same)."""

    code: str
    detail: str
    symbol: str | None = None

    def text(self) -> str:
        return f"{PREFIX}{self.code}{' ' + self.symbol if self.symbol else ''}: {self.detail}"[:240]

    def as_dict(self) -> dict:
        return {"code": self.code, "symbol": self.symbol, "detail": self.detail, "words": WORDS[self.code]}


def frozen(symbol: str, bars: pd.DataFrame) -> Doubt | None:
    """A run of flat, unchanged bars that reaches into the newest ATR_SESSIONS bars."""
    # the bars before the window that a run ending on the window's first bar can begin on
    tail = bars.sort_values("date").tail(ATR_SESSIONS + daily_integrity.STALE_RUN - 1)
    cal = np.asarray(tail["date"]).astype("datetime64[D]")
    runs = [f for f in daily_integrity.check_bars(symbol, tail, calendar=cal) if f["kind"] == "stale"]
    if not runs:
        return None
    return Doubt("bars_frozen", f"{runs[-1]['detail']} (from {runs[-1]['date']}): the ATR the size is made from is "
                                "too small", symbol)


def _number(x) -> float | None:
    """`x` as a price (finite, above zero), else None."""
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) and v > 0 else None


def _rows(report: Mapping | None) -> list[Mapping]:
    """The report's `closes` rows that name a stock. One that names none holds nobody: it is counted (`nameless`)."""
    return [r for r in (report or {}).get("closes") or [] if isinstance(r, Mapping) and isinstance(r.get("key"), str)]


def nameless(report: Mapping | None) -> int:
    """How many `closes` rows name no stock. While there is one, no close counts as confirmed (`doubts`)."""
    return len((report or {}).get("closes") or []) - len(_rows(report))


def _compared(report: Mapping | None, day: date) -> bool:
    return bool(report) and report.get("verdict") != "UNAVAILABLE" and report.get("session") == day.isoformat() \
        and bool(report.get("compared"))


def disagreement(symbol: str, bars: pd.DataFrame, report: Mapping | None) -> Doubt | None:
    """The report's close for `symbol` against the close stored now, while that session is in the ATR window."""
    for row in _rows(report):
        if row["key"] != symbol:
            continue
        theirs = _number(row.get("theirs"))
        if theirs is None or not report.get("session"):
            return Doubt("second_source_disagrees", "the second source's row for the stock cannot be read", symbol)
        b = bars.sort_values("date").tail(ATR_SESSIONS)
        ours = [float(c) for d, c in zip(b["date"], b["c"], strict=True) if str(d)[:10] == report["session"]]
        if ours and not abs(ours[0] - theirs) <= price_crosscheck.CLOSE_TOL * theirs:
            return Doubt("second_source_disagrees",
                         f"close of {report['session']} is {ours[0]:g} here and {theirs:g} at "
                         f"{report.get('source') or 'the second source'}", symbol)
    return None


def last_close(symbol: str, bars: pd.DataFrame, spy: pd.DataFrame | None, actions: pd.DataFrame | None,
               confirmed: bool) -> Doubt | None:
    """The newest bar is a jump (`entry_checks.sigma_jumps`) nobody confirms. `confirmed`: the second source
    compared this very bar and agrees."""
    if spy is None or not len(spy) or confirmed:
        return None
    newest = str(max(bars["date"]))[:10]
    for d, x, sd in sigma_jumps(bars, spy, actions, window=1):
        if d == newest:
            return Doubt("last_close_unconfirmed", f"{np.expm1(x):+.1%} beyond SPY on {d} ({abs(x) / sd:.0f} sigma, no "
                                                   "corporate action, not confirmed by the second source)", symbol)
    return None


def doubts(symbol: str, bars: pd.DataFrame | None, spy: pd.DataFrame | None, actions: pd.DataFrame | None,
           report: Mapping | None, unchanged: bool = True) -> list[Doubt]:
    """Every doubt about one store key. `unchanged`: its bars are the ones the report compared (not written since)."""
    if bars is None or not len(bars):
        return []  # `daily_bar_stale` has it
    day = pd.Timestamp(max(bars["date"])).date()
    off = [r["key"] for r in _rows(report)] + list((report or {}).get("absent") or [])
    ok = unchanged and _compared(report, day) and symbol not in off and not nameless(report)
    got = (disagreement(symbol, bars, report), last_close(symbol, bars, spy, actions, ok), frozen(symbol, bars))
    return [d for d in got if d is not None]


class BuyChecks(DailyEntryChecks):
    """The daily-data checks of the live path (`ingest/entry_checks`) plus the doubts above, per stock."""

    def _report(self) -> tuple[dict | None, float]:
        p = Path(self.root) / price_crosscheck.REPORT
        try:
            raw, at = p.read_text(), p.stat().st_mtime
        except FileNotFoundError:
            return None, 0.0
        rep = json.loads(raw)
        if not isinstance(rep, dict):
            raise ValueError(f"{p.name} is not a report")
        n = nameless(rep)
        if n and n != self.__dict__.get("_nameless"):
            log.warning("%s: %d row(s) name no stock: left out, and no close counts as confirmed by it", p.name, n)
        self.__dict__["_nameless"] = n
        return rep, at

    def stock_doubts(self, symbol: str) -> list[Doubt]:
        """The doubts about one key, kept until one of the files they are read from changes."""
        p, seen = bars_path(self.root, symbol), self.__dict__.setdefault("_doubted", {})
        key = tuple(_fingerprint(x) for x in (p, bars_path(self.root, self.market), actions_path(self.root),
                                              Path(self.root) / price_crosscheck.REPORT))
        if symbol not in seen or seen[symbol][0] != key:
            report, at = self._report()
            unchanged = p.exists() and p.stat().st_mtime <= at
            seen[symbol] = (key, doubts(symbol, self._bars(symbol), self._bars(self.market), self._actions(symbol),
                                        report, unchanged))
        return seen[symbol][1]

    def stock_blocks(self, symbol: str) -> list:
        return [*super().stock_blocks(symbol), *self.stock_doubts(symbol)]

    def status(self) -> dict:
        out = super().status()
        seen = [d for _, ds in sorted(self.__dict__.get("_doubted", {}).items()) for d in ds[1]]
        if seen:  # absent otherwise: the heartbeat is unchanged
            out["doubts"] = [d.as_dict() for d in seen[:10]]
            out["blocked"] += len(seen)
        if self.__dict__.get("_nameless"):
            out["report_rows_unreadable"] = self.__dict__["_nameless"]
        return out
