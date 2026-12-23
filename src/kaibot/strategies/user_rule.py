"""A user's rule card (decision 25, the rule builder; issue #1392) compiled into the existing `Strategy` interface.

A rule card is five fields, frozen with its pre-registration in `kaibot.user_rule` (migration 0073): the universe
(the S&P 500 as it was, or a hand-picked list frozen by value), one or two signals from the whitelist
(`kaibot.rule_signals()`), the holds (buy from the top N, keep while ranked M or better), the cadence (weekly on a
day, or monthly) and the market filter (none, or SPY above its 200-day average). `compile_rule(row)` turns the frozen
row, and nothing else, into a `UserRule`: no clock, no file, no network, no LLM. The row has no column for size,
caps, a stop, exits or prices and the compiler invents none: the portfolio builder (`engine/daily.momentum_builder`,
k = 0.1% as trend_momentum), the level and `risk/gate.py` set them, as for every rule.

The compiler refuses a row whose `prereg_sha256` is not the sha256 of its `prereg_text`, whose text does not carry
the rule's own name and the exact `- **Fields:**` line 0073's `kaibot.rule_plan` wrote from these columns (so the
columns and the frozen text agree), any field outside the grammar, and any key about size, stop, exit or price.

Signals, each from the function that already computes it (no new feature code), on the daily view up to the
decision close (point-in-time: `DailyView` shows rows <= k only):
- `trend_90`      momentum.regression_score over 90 sessions (higher is better);
- `mom_12_1`      momentum.momentum_score, 252 sessions, skipping 21;
- `mom_6_1`       momentum.momentum_score, 126 sessions, skipping 21;
- `near_high`     momentum_gbm.features_at `high252_gap` (higher is better);
- `above_avg_100` momentum_gbm.features_at `sma100_gap` (higher is better);
- `calm`          momentum_gbm.features_at `vol63` (lower is better).
Each signal is a cross-sectional percentile rank among the stocks the universe filter allows (`DailyView.ok`); two
signals are the mean of the two ranks, and a stock needs both. Ties keep the universe order (`momentum.ranking`).

On its decision day the rule keeps a holding while it ranks `keep_rank` or better, and buys from the top `hold_top`
until it holds `hold_top` (while the market filter, when chosen, is on: SPY above its 200-day average; when off it
buys nothing new and each holding keeps its own sell signal, its rank). Held names are resized on decision days
(the band rule's choice; the builder's 10% buffer applies). Research only: not in `registry`, never on the live loop;
`evaluation/rule_tests.py` runs it through `engine/daily.run_daily` with SimBroker (decision 15).
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

import numpy as np
import pandas as pd

from kaibot.strategies.base import Event, Holding, Mode, TargetList, When
from kaibot.strategies.momentum import (
    SMA_MARKET,
    DailyContext,
    is_monthly_decision,
    is_weekly_decision,
    market_on,
    momentum_score,
    ranking,
    regression_score,
)
from kaibot.strategies.momentum_gbm import FEATURES, LOOKBACK, features_at

SIGNALS = ("trend_90", "mom_12_1", "mom_6_1", "near_high", "above_avg_100", "calm")  # kaibot.rule_signals()
DAYS = ("mon", "tue", "wed", "thu", "fri")
HOLD_TOP = (5, 30)
KEEP_RANK_MAX = 100
ATR_RISK = 0.001  # the portfolio builder's k, as trend_momentum's pre-registration (kaibo sets it, not the card)
NAME_RE = re.compile(r"user_rule_[1-9][0-9]{0,17}")
# the same words 0073's kb_rule_save refuses: a card has no field for them, anywhere
FORBIDDEN_KEY = re.compile(r"size|stop|exit|price|qty|quantity|shares|weight|amount|dollar|notional|leverage|"
                           r"limit_px|take_profit|trail|target", re.I)
_GBM = {"near_high": FEATURES.index("high252_gap"), "above_avg_100": FEATURES.index("sma100_gap"),
        "calm": FEATURES.index("vol63")}
NEEDS = {"trend_90": 90, "mom_12_1": 252 + 1, "mom_6_1": 126 + 1, "near_high": LOOKBACK, "above_avg_100": LOOKBACK,
         "calm": LOOKBACK}


class RuleCardError(ValueError):
    """The frozen row cannot be compiled; the message says why in words."""


def fields_line(kind: str, symbols, signals, hold_top: int, keep_rank: int, cadence: str, day: str | None,
                market_filter: str) -> str:
    """The `- **Fields:**` line exactly as migration 0073's `kaibot.rule_plan` writes it into the frozen text."""
    uni = kind + (f" [{' '.join(symbols)}]" if kind == "list" else "")
    return (f"- **Fields:** universe={uni}; signals={','.join(signals)}; holds=top {hold_top}, keep until rank "
            f"{keep_rank}; cadence={cadence}{' ' + day if day else ''}; filter={market_filter}")


def _int(row: Mapping[str, Any], key: str) -> int:
    v = row.get(key)
    if isinstance(v, bool) or not isinstance(v, int):
        raise RuleCardError(f"{key}: a whole number, got {v!r}")
    return v


def compile_rule(row: Mapping[str, Any]) -> UserRule:
    """The frozen row (`kb_helper_rule_test_next`'s `rule`) as a `UserRule`, or `RuleCardError`. Pure."""
    bad = sorted(k for k in row if FORBIDDEN_KEY.search(str(k)))
    if bad:
        raise RuleCardError(f"{bad[0]}: kaibo sets size, stops, exits and prices; a rule card has no field for them")
    if row.get("state") not in ("frozen", "testing", "tested"):
        raise RuleCardError(f"the rule is {row.get('state')!r}: only a frozen rule is tested")
    text, sha = row.get("prereg_text"), row.get("prereg_sha256")
    if not isinstance(text, str) or not text.strip():
        raise RuleCardError("no frozen pre-registration text")
    if not isinstance(sha, str) or hashlib.sha256(text.encode("utf-8")).hexdigest() != sha:
        raise RuleCardError("the pre-registration's sha256 does not match its text")
    rid = row.get("id")
    name = f"user_rule_{rid}"
    if isinstance(rid, bool) or not isinstance(rid, int) or not NAME_RE.fullmatch(name):
        raise RuleCardError(f"id: not a rule id ({rid!r})")
    if f"- **Rule:** `{name}`" not in text:
        raise RuleCardError(f"the frozen text is not the pre-registration of rule {name}")

    sigs = row.get("signals")
    if not isinstance(sigs, list | tuple) or not 1 <= len(sigs) <= 2 or len(set(sigs)) != len(sigs) \
            or any(s not in SIGNALS for s in sigs):
        raise RuleCardError(f"signals: one or two different keys of {', '.join(SIGNALS)}, got {sigs!r}")
    top, keep = _int(row, "hold_top"), _int(row, "keep_rank")
    if not HOLD_TOP[0] <= top <= HOLD_TOP[1]:
        raise RuleCardError(f"hold_top: between {HOLD_TOP[0]} and {HOLD_TOP[1]}, got {top}")
    if not top <= keep <= KEEP_RANK_MAX:
        raise RuleCardError(f"keep_rank: at least hold_top and at most {KEEP_RANK_MAX}, got {keep}")
    cad, day = row.get("cadence"), row.get("cadence_day")
    if not ((cad == "weekly" and day in DAYS) or (cad == "monthly" and day is None)):
        raise RuleCardError(f"cadence: weekly on one of {', '.join(DAYS)}, or monthly; got {cad!r} {day!r}")
    flt = row.get("market_filter")
    if flt not in ("none", "index_trend"):
        raise RuleCardError(f"market_filter: none or index_trend, got {flt!r}")
    kind, syms = row.get("universe_kind"), row.get("universe_symbols")
    if kind == "sp500":
        symbols: tuple[str, ...] = ()
    elif kind == "list" and isinstance(syms, list | tuple) and syms and all(isinstance(s, str) and s for s in syms):
        symbols = tuple(syms)
    else:
        raise RuleCardError(f"universe: the S&P 500, or a list frozen by value; got {kind!r} {syms!r}")
    line = fields_line(kind, symbols, sigs, top, keep, cad, day, flt)
    if line not in text.splitlines():
        raise RuleCardError("the frozen text's Fields line is not this row's fields: the rule changed after its "
                            "freeze")
    return UserRule(name=name, signal_keys=tuple(sigs), hold_top=top, keep_rank=keep, cadence=cad,
                    weekday=DAYS.index(day) if day else None, market_filter=flt == "index_trend",
                    universe_kind=kind, symbols=symbols, prereg_sha256=sha)


def _pct_rank(x: np.ndarray, among: np.ndarray) -> np.ndarray:
    """Cross-sectional percentile rank in (0, 1] among the columns `among` with a value; NaN elsewhere."""
    have = among & np.isfinite(x)
    out = np.full(x.shape, np.nan)
    if have.any():
        out[have] = pd.Series(x[have]).rank(pct=True).to_numpy()
    return out


def raw_signal(key: str, v, ok: np.ndarray) -> np.ndarray:
    """One signal on row k, higher = better (NaN where it cannot be computed)."""
    if key == "trend_90":
        return regression_score(v.close(90))
    if key in ("mom_12_1", "mom_6_1"):
        n = 252 if key == "mom_12_1" else 126
        return momentum_score(v.close(n + 1), ok, (n,))
    cols = np.flatnonzero(ok)
    out = np.full(len(v.symbols), np.nan)
    if cols.size:
        adv = np.full((LOOKBACK, len(v.symbols)), np.nan)
        adv[-1] = v.d.adv[v.k]  # row k only (features_at reads adv at its decision row)
        f = features_at(v.close(LOOKBACK), adv, LOOKBACK - 1, cols)[:, _GBM[key]]
        out[cols] = -f if key == "calm" else f  # calm: the smallest swings rank best
    return out


def signal_score(keys: Sequence[str], v, ok: np.ndarray) -> np.ndarray:
    """The rank of one signal, or the mean of two signals' ranks (NaN unless both are known). The one definition for a
    rule card (`UserRule`) and for Custom's own rule (`own_rule.OwnRule`)."""
    ranks = [_pct_rank(raw_signal(s, v, ok), ok) for s in keys]
    return ranks[0] if len(ranks) == 1 else (ranks[0] + ranks[1]) / 2.0


@dataclass(frozen=True)
class UserRule:
    """One compiled rule card. Stateless: the same object may run any number of times."""

    name: str
    signal_keys: tuple[str, ...]
    hold_top: int
    keep_rank: int
    cadence: str  # weekly | monthly
    weekday: int | None  # Monday = 0, weekly only
    market_filter: bool
    universe_kind: str  # sp500 | list
    symbols: tuple[str, ...]  # the list, frozen by value ("list" only)
    prereg_sha256: str
    atr_risk: float = ATR_RISK
    mode: Mode = Mode.SHADOW
    holding: Holding = Holding.MULTI_DAY
    schedule: tuple[When, ...] = (When(Event.AFTER_CLOSE),)
    owner_filters: bool = False
    room: bool = False

    @property
    def rule(self) -> str:  # the pre-registration (and trial family member) this run belongs to
        return self.name

    @property
    def max_names(self) -> int:
        return self.hold_top

    @property
    def warmup(self) -> int:
        need = max(NEEDS[s] for s in self.signal_keys)
        return max(need, SMA_MARKET) if self.market_filter else need

    def decision_day(self, prev: date, fill: date) -> bool:
        if self.cadence == "monthly":
            return is_monthly_decision(prev, fill)
        return is_weekly_decision(prev, fill, int(self.weekday))  # type: ignore[arg-type]

    def _raw(self, key: str, v, ok: np.ndarray) -> np.ndarray:  # evaluation/rule_preview.py reads one signal
        return raw_signal(key, v, ok)

    def signals(self, v):
        """(score, the universe filter, sell_if) on row k, the shape `engine/daily.carry_targets` reads."""
        ok = np.asarray(v.ok(), dtype=bool)
        return signal_score(self.signal_keys, v, ok), ok, lambda j: None

    def on_event(self, ctx: DailyContext) -> TargetList | None:
        if ctx.event is not Event.AFTER_CLOSE or not self.decision_day(ctx.session, ctx.fill_session):
            return None
        v = ctx.view
        score, ok, _ = self.signals(v)
        order = ranking(score, ok)
        rank = {int(j): k + 1 for k, j in enumerate(order.tolist())}
        col = v.d._col
        sell: dict[str, str] = {}
        for s in ctx.held:
            r = rank.get(col.get(s, -1))
            if r is None:
                sell[s] = "universe"
            elif r > self.keep_rank:
                sell[s] = "rank"
        keep = [s for s in ctx.held if s not in sell]
        buy: list[str] = []
        buying = not self.market_filter or market_on(v.close(SMA_MARKET)[:, v.spy])
        if buying:
            for j in order[:self.hold_top].tolist():
                if len(keep) + len(buy) >= self.hold_top:
                    break
                if v.symbols[j] not in ctx.held:
                    buy.append(v.symbols[j])
        return TargetList(self.name, ctx.fill_session, {s: 1.0 for s in [*keep, *buy]}, sizing="atr_risk",
                          resize=True, reasons=tuple(f"sell {s}: {r}" for s, r in sell.items()),
                          features={"keep": keep, "buy": buy, "sell": sell, "ranked": len(order),
                                    "max_names": self.max_names, "atr_risk": self.atr_risk,
                                    "market_on": buying, "keep_rank": self.keep_rank})

    # exits are part of the target list (a held name missing from it is sold); no stop of its own
    def on_fill(self, fill: float, risk_ps: float) -> tuple[float, float | None]:
        return fill - risk_ps, None

    def manage(self, ctx, pos):
        return None

    def close_out(self, ctx, pos):
        return None

