"""The daily runner path (issue #161, story S94; decision 15 sections 3 and 5): multi-day `Strategy` plug-ins on
daily bars, their targets executed at the next session's closing auction through `SimBroker`.

The research runner (`run_daily`) and, with KAIBOT_MULTIDAY=on, the live engine's daily path (engine/live_daily.py,
issue #206) share the decision core here: `DailyData` / `DailyView` (point-in-time daily bars), `decide_after_close`
(the strategy's target list), `plan_session` (the portfolio builder's whole-share targets). The live engine imports
this module only with the flag on.

One session `i` (times ET; the one `SimClock` drives the strategy, the venue and this runner):

    16:30 of i - 1  AFTER_CLOSE: each strategy reads the daily bars up to the close of i - 1 (`DailyView`) and,
                    on its decision day, returns a `TargetList` (keep / buy candidates / sells with reasons)
    08:00 of i      the venue applies the session's corporate actions (split: shares x ratio; the ledger also
                    books the cash dividend of the previous close's shares)
    09:30           the venue trades the session's opening print
    15:50 of i      the portfolio builder (`risk/portfolio.py`, configured per rule by `momentum_builder`) turns
                    the target list into whole-share targets (equity marked at the close of i - 1), the runner
                    sends the difference to the venue as near-close DAY market orders (issue #333: the live path's
                    orders, `ExecutionPolicy("near_close")`, whole shares); a sale that found no bar earlier is
                    sent again every session until it fills. `execution="close"` sends `cls` day orders at 09:00
                    instead (the closing auction, before 15:50 ET, as before #333; the same fills)
    15:59           the closing print: the near-close orders (SimBroker `near_close`) and `cls` orders fill at the
                    official close at cost model v1 (half a spread plus impact, as the pre-registrations price it:
                    `broker.sim.AuctionImpactCosts`); the stress fill uses `opg` orders at the open
    16:30 of i      fills are booked to the ledger; a held company whose bars stop is closed at its terminal
                    return; every position is marked at the close; the strategies decide for session i + 1

Sizing and booking (#168, replacing the #161 stand-ins):
- Sizing is the portfolio builder's ranked fill (`PortfolioBuilder(fill="ranked")`), configured per rule with the
  pre-registered k, per-name cap, exposure cap, names, 40% sector cap (Amendment 4), 10% resize buffer and 3% cash
  reserve, at the rule's own limits. It reproduces the research harness's sizing (the momentum core of #127)
  exactly: the parity tests compare orders, fills and equity. The other book caps (gap scenario, cash floor,
  per-name across sleeves) are outer guards: every cut
  they make is in `DailyRun.guards`, and a run with any is not the pre-registered sizing.
- `RunLedger` writes the run's entries to the journal and `engine.ledger.Ledger` folds them: cash, shares, marks
  and venue equity come from the ledger; the runner keeps only the harness's trade rows and daily rows.
- `_venue_actions` applies splits and delistings to `SimBroker`'s positions. Alpaca does this itself; #160's
  `SimBroker.non_trade` activities and `ledger.actions_from_activities` replace it.

Never more than the cash (Amendment 3 of both pre-registrations, the same in the research harness): the builder
fits a decision's purchases in the cash plus its sales at the decision's prices, less a reserve of 3% of
equity, and the venue keeps a cash book checked at the print (`SimBroker(cash_at="fill")`): a buy that would still
exceed the cash at the auction price is cut to the whole shares that fit. Sales of the same print fill first, as
they are sent first, so a rotation funds its purchases. The venue's cash and the ledger's agree at every close
(`DailyRun.cash_gap`); `RunLedger.overdrafts` stays empty.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, time, timedelta

import numpy as np
import pandas as pd

from kaibot.broker.shadow_costs import half_spread
from kaibot.broker.sim import NY, AuctionCostsV2, AuctionImpactCosts, FillModel, SimBroker
from kaibot.engine.clock import SimClock
from kaibot.engine.execution import NEAR_CLOSE_MIN, REGULAR_CLOSE, ExecutionPolicy, minus
from kaibot.engine.fence import unproved
from kaibot.engine.journal import Journal, canon
from kaibot.engine.ledger import PART_SALES, Basis, Ledger, price_key
from kaibot.engine.ledger import Book as LedgerBook
from kaibot.engine.orders import OrderManager, St
from kaibot.engine.owner_limits import (
    Past,
    at_most,
    has_pause,
    parts_of,
    past_of,
    paused,
    split_exits,
    with_parts,
)
from kaibot.engine.protect import ProtectiveStops
from kaibot.engine.reconcile import Reconciler
from kaibot.engine.targets import Target, budget_presend, reconcile_targets
from kaibot.replay.history import BarHistory
from kaibot.risk.gate import BOOK_HARD_CEILINGS, BookLimits, RiskPolicy
from kaibot.risk.portfolio import Instrument, PortfolioBuilder
from kaibot.strategies.base import Event, TargetList
from kaibot.strategies.momentum import RESIZE_BUFFER, DailyContext, held_sessions, market_weak

log = logging.getLogger(__name__)

FILL_SESSIONS = 5  # a missing close carries the last one for at most 5 sessions (both pre-registrations)
MIN_PRICE, MIN_ADV = 5.0, 50e6  # the universe filter: price >= $5, 20-day average dollar volume >= $50M
ATR_SESSIONS, ATR_MIN = 20, 15
ATR14, ATR14_MIN, GAP_ATR = 14, 10, 3.0  # the harness's entry also needs a 14-session ATR (its risk column)
SIGMA_FALLBACK = 0.02 / math.sqrt(390)  # the cost model's 1-minute sigma without 20 returns
CASH_RESERVE = 0.03  # Amendment 3 of both pre-registrations: buys are sized against cash minus 3% of equity
AFTER_CLOSE, CORP_ACTIONS, SEND = time(16, 30), time(8, 0), time(9, 0)
NEAR_CLOSE = minus(REGULAR_CLOSE, NEAR_CLOSE_MIN)  # 15:50 ET: the near-close orders go out (issue #333)
OPEN_BAR, CLOSE_BAR = time(9, 30), time(15, 59)
FILLS = {"base": ("close", 1.0), "stress": ("open", 2.0)}  # where orders fill, spread / impact factor
COST_MODELS = ("v1", "v2")  # #559: v1 (AuctionImpactCosts, the default) or v2 (AuctionCostsV2, gate v3's verdicts)


def _ffill(a: np.ndarray) -> np.ndarray:
    return pd.DataFrame(a).ffill(limit=FILL_SESSIONS).to_numpy()


# ---------------------------------------------------------------- point-in-time daily data


@dataclass
class DailyData:
    """(sessions x symbols) daily arrays of one test: the signal side (split-adjusted, no dividends) and the
    market side (raw prices of each session), plus what the venue and the ledger need. Every derived array's row t
    uses sessions <= t only; strategies read them through `view(k)`, which shows rows <= k."""

    dates: np.ndarray  # datetime64[D]
    symbols: list[str]
    sig_c: np.ndarray  # adjusted closes, a missing one carried <= 5 sessions
    sig_h: np.ndarray
    sig_l: np.ndarray
    raw_o: np.ndarray  # raw prices (NaN: no bar that session)
    raw_c: np.ndarray
    raw_h: np.ndarray
    raw_l: np.ndarray
    v_first: np.ndarray  # shares in the first / last minute: the impact term's volume at the open / the close
    v_last: np.ndarray
    raw_v: np.ndarray
    stocks: np.ndarray  # columns that are stocks (the universe file or the point-in-time candidates)
    spy: int
    member: np.ndarray | None = None  # point-in-time index membership (and the split-dispute blocks)
    split: np.ndarray | None = None  # shares per share at the session's open
    div: np.ndarray | None = None  # cash per share of the previous close's shares, ex-date this session
    terminal: dict[int, tuple[int, float]] = field(default_factory=dict)  # column -> (last bar, return)
    dropped: dict[str, str] = field(default_factory=dict)  # live gate (#230): stocks left out tonight -> why
    exits: dict[int, list[int]] = field(default_factory=dict)  # column -> sessions it is sold at the close
    spy_tr: np.ndarray | None = None  # SPY total return per session (None: price only)
    universe: str = "today"
    notes: dict = field(default_factory=dict)
    sector: dict[str, str] = field(default_factory=dict)  # symbol -> sector (Amendment 4; none: its own sector)

    def __post_init__(self) -> None:
        self._col = {s: j for j, s in enumerate(self.symbols)}
        self._row = {d: n for n, d in enumerate(self.dates.astype(object))}
        raw_cf = _ffill(self.raw_c)
        with np.errstate(invalid="ignore", divide="ignore"):
            self.px = raw_cf  # what an order sized on the close pays per share (raw dollars of that session)
            self.adv = pd.DataFrame(raw_cf * self.raw_v).rolling(20, min_periods=15).mean().to_numpy()
            mask = np.zeros(len(self.symbols), dtype=bool)
            mask[np.asarray(self.stocks, dtype=int)] = True
            self.ok = (np.isfinite(self.raw_c) & (self.raw_c >= MIN_PRICE) & (self.adv >= MIN_ADV) & mask[None, :])
            if self.member is not None:
                self.ok &= self.member
            prev = pd.DataFrame(self.sig_c).shift(1).to_numpy()
            h, lo = self.sig_h, self.sig_l
            tr = np.fmax(np.fmax(h - lo, np.abs(h - prev)), np.abs(lo - prev))
            # adjusted level / factor = raw level of that session; a session without a bar keeps the last factor
            factor = pd.DataFrame(self.sig_unfilled_c / self.raw_c).ffill().to_numpy()
            self.atr20 = pd.DataFrame(tr).rolling(ATR_SESSIONS, min_periods=ATR_MIN).mean().to_numpy() / factor
            self.atr14 = pd.DataFrame(tr).rolling(ATR14, min_periods=ATR14_MIN).mean().to_numpy() / factor
            ret = pd.DataFrame(self.sig_c / prev - 1)
            self.sigma = ret.rolling(20, min_periods=20).std().to_numpy() / math.sqrt(390)

    sig_unfilled_c: np.ndarray = None  # set by the constructors (the adjusted close without the carry)
    # #454 (research only, docs/prereg/trend_momentum.md Amendment 31): the 15:50 ET price of each session (the
    # open of the first minute at or after 15:50, raw basis; NaN: none) and that minute's volume. None in every
    # run that does not ask for `run_daily(execution="at_1550")`; set with `with_1550` (replay/minute_1550.py).
    raw_1550: np.ndarray | None = None
    v_1550: np.ndarray | None = None

    # -- builders

    @classmethod
    def from_market(cls, m) -> DailyData:
        """From the research data bundle `Market` of the harness (today's list on minute or store bars, or
        the point-in-time S&P 500 on the daily store). Only its arrays are read; signals, sizing, orders and fills
        are this module's and the strategies' own."""
        sig, raw = m.sig, m.raw
        split, div = (m.actions if m.actions is not None else (None, None))
        return cls(dates=np.asarray(raw.dates, dtype="datetime64[D]"), symbols=list(raw.symbols),
                   sig_c=_ffill(sig.c), sig_h=sig.h, sig_l=sig.l, raw_o=raw.o, raw_c=raw.c, raw_h=raw.h,
                   raw_l=raw.l, v_first=raw.v_first, v_last=raw.v_last, raw_v=raw.v,
                   stocks=np.asarray(m.stocks, dtype=int), spy=int(m.spy), member=m.member, split=split, div=div,
                   terminal=dict(m.terminal), exits={int(j): list(v) for j, v in m.exits.items()}, spy_tr=m.spy_tr,
                   universe=m.universe, notes=dict(m.notes), sig_unfilled_c=sig.c,
                   sector={raw.symbols[j]: x for j, x in getattr(m, "sector", {}).items()})

    # -- reads

    def col(self, symbol: str) -> int:
        return self._col[symbol]

    def index_of(self, day: date) -> int:
        return self._row[day]

    def day(self, i: int) -> date:
        return self.dates[i].astype(object)

    def view(self, k: int) -> DailyView:
        return DailyView(self, k)

    def with_1550(self, price: np.ndarray, volume: np.ndarray) -> DailyData:
        """#454: a copy (sharing every other array) that carries the 15:50 prices and volumes, same shape as
        `raw_c`. Research only: for `run_daily(execution="at_1550")`."""
        import copy

        p, v = np.asarray(price, dtype=float), np.asarray(volume, dtype=float)
        if p.shape != self.raw_c.shape or v.shape != self.raw_c.shape:
            raise ValueError(f"15:50 arrays must be {self.raw_c.shape}, got {p.shape} and {v.shape}")
        out = copy.copy(self)
        out.raw_1550, out.v_1550 = p, v
        return out

    def split_at(self, i: int, j: int) -> float:
        if self.split is None:
            return 1.0
        s = float(self.split[i, j])
        return s if math.isfinite(s) and s > 0 else 1.0

    def sigma_at(self, i: int, j: int) -> float:
        """The cost model's 1-minute sigma for a fill on session i: 20 daily returns up to i - 1, / sqrt(390)."""
        s = self.sigma[i - 1, j] if i > 0 else math.nan
        return float(s) if math.isfinite(s) and s > 0 else SIGMA_FALLBACK

    def bar_history(self, at_1550: bool = False) -> BarHistory:
        """The venue's bars: two per session with a bar, the opening print (09:30) and the closing print (15:59,
        the last minute, where `SimBroker` fills `cls` orders), with the first / last minute's volume.

        `at_1550` (#454, research only): a third bar at 15:50 ET, priced at the session's 15:50 price (`raw_1550`;
        the closing print where there is none) with that minute's volume (`v_1550`; else the last minute's), so a
        DAY market order sent at 15:50 fills there (SimBroker without `near_close`)."""
        if at_1550 and self.raw_1550 is None:
            raise ValueError("no 15:50 prices: DailyData.with_1550 first")
        days = pd.DatetimeIndex(self.dates.astype("datetime64[ns]"))
        t_open = (days + pd.Timedelta(hours=9, minutes=30)).tz_localize(NY).tz_convert(UTC)
        t_1550 = (days + pd.Timedelta(hours=15, minutes=50)).tz_localize(NY).tz_convert(UTC)
        t_close = (days + pd.Timedelta(hours=15, minutes=59)).tz_localize(NY).tz_convert(UTC)
        frames = {}
        for j, sym in enumerate(self.symbols):
            has = np.flatnonzero(np.isfinite(self.raw_c[:, j]))
            if not len(has):
                continue
            o = np.where(np.isfinite(self.raw_o[has, j]), self.raw_o[has, j], self.raw_c[has, j])
            c = self.raw_c[has, j]
            h = np.where(np.isfinite(self.raw_h[has, j]), self.raw_h[has, j], np.fmax(o, c))
            lo = np.where(np.isfinite(self.raw_l[has, j]), self.raw_l[has, j], np.fmin(o, c))
            vf, vl = self.v_first[has, j], self.v_last[has, j]
            f = pd.DataFrame({"ts": np.r_[t_open[has], t_close[has]], "o": np.r_[o, o], "h": np.r_[o, h],
                              "l": np.r_[o, lo], "c": np.r_[o, c], "v": np.r_[vf, vl], "vw": np.r_[o, c]})
            if at_1550:
                p = self.raw_1550[has, j]
                p = np.where(np.isfinite(p) & (p > 0), p, c)
                v5 = self.v_1550[has, j]
                v5 = np.where(np.isfinite(v5) & (v5 > 0), v5, vl)
                f = pd.concat([f, pd.DataFrame({"ts": t_1550[has], "o": p, "h": p, "l": p, "c": p, "v": v5,
                                                "vw": p})], ignore_index=True)
            frames[sym] = f.sort_values("ts", kind="stable").reset_index(drop=True)
        return BarHistory(frames)

    def calendar(self) -> dict[str, tuple[str, str]]:
        return {str(d): ("09:30", "16:00") for d in self.dates}


class DailyView:
    """The daily bars as they stood after the close of session k: nothing after row k is reachable."""

    def __init__(self, data: DailyData, k: int) -> None:
        self.d, self.k = data, k
        self.symbols, self.spy, self.col = data.symbols, data.spy, data.col

    def close(self, n: int) -> np.ndarray:
        """The last n adjusted closes (rows k - n + 1 .. k), NaN rows before the first session."""
        lo = self.k - n + 1
        w = self.d.sig_c[max(lo, 0):self.k + 1]
        return np.vstack([np.full((-lo, w.shape[1]), np.nan), w]) if lo < 0 else w

    def ok(self) -> np.ndarray:
        """The universe filter on row k: price >= $5, 20-day dollar volume >= $50M (and a member, point-in-time)."""
        return self.d.ok[self.k]


# ---------------------------------------------------------------- sizing: the portfolio builder (#119, #168)


@dataclass
class Plan:
    sell: dict[str, str]
    resize: list[tuple[str, float]]
    buy: list[tuple[str, float]]
    skipped: int = 0  # buys left out because one share costs more than the position size
    guarded: dict[str, str] = field(default_factory=dict)  # purchases an outer guard cut (none in the prereg)
    basis_gaps: list[str] = field(default_factory=list)  # held names whose mark is not the sizing close
    # engine audit A6 D4, for the record only (nothing decides on them): symbol -> the builder's reason
    left_out: dict[str, str] = field(default_factory=dict)  # listed or held, and given no size
    cut: dict[str, str] = field(default_factory=dict)  # given less than its size (or not enlarged)
    px: dict[str, float] = field(default_factory=dict)  # the price each name was sized at


REASON_NAMES = 60  # names a plan's journalled reasons hold at most (the rest is counted in `more`)


def sizing_reasons(plan: Plan) -> dict:
    """D4: {"left_out": {reason: [symbols]}, "cut": {reason: [symbols]}} of a plan, in the builder's order, at most
    REASON_NAMES names each and then `more`; empty when every listed name got its full size."""
    out: dict = {}
    more = 0
    for kind in ("left_out", "cut"):
        whys = getattr(plan, kind)
        by: dict[str, list[str]] = {}
        for s, why in list(whys.items())[:REASON_NAMES]:
            by.setdefault(str(why)[:40], []).append(s)
        more += max(len(whys) - REASON_NAMES, 0)
        if by:
            out[kind] = by
    return {**out, "more": more} if more else out


def _plan_record(builder, p, market: Mapping, kept: Collection[str] = ()) -> tuple[dict, dict, dict]:
    """D4: (`left_out`, `cut`, `px`) of the builder's plan `p`. A record only, so an error in here is logged and
    leaves it empty: it never costs a plan. `kept`: what part sales left. It is given to the builder without an ATR
    so that it stays as it is; it is in the plan, and no data is missing (R1-ENGINE-4)."""
    try:
        as_is = set(kept)
        left_out = {x.symbol: x.reason for x in p.skipped if x.reason != "no_data" or x.symbol not in as_is}
        # got its size, or is kept or sold by the rule
        full = {"vol", builder.size_by, "hold", "band", "resize", "exit"}
        cut = {s: why for (_, s), why in p.binding.items() if why not in full and s not in left_out
               and (why != "no_data" or s not in as_is)}
        return left_out, cut, {s: float(m.px) for s, m in market.items()}
    except Exception:
        log.exception("the reasons of a plan could not be kept for the record")
        return {}, {}, {}


def momentum_limits(strategy, pol: RiskPolicy, exposure_pct: float) -> BookLimits:
    """The book limits a momentum rule trades under: its own limits within the hard ceilings, not a level's
    (Amendment 4 of both pre-registrations; the stakeholder confirms level limits separately, #132). The
    pre-registered settings: k = the rule's `atr_risk`, the per-name cap = the level's `max_position_pct` (Balanced:
    15%, in the frozen construction), the exposure cap as the gross and overnight cap, at most the rule's
    `max_names`, the sector cap at 40% (Amendment 4). The cash floor (1%, below the 3% reserve) and the gap-scenario
    cap (15%) are the hard ceilings: outer guards the pre-registered sizing never reaches (`DailyRun.guards`).
    No index fund (#458): `max_index_pct` is 0, not the ceiling's 27, so a momentum book never carries an index cap
    (only `risk/index_core.book_limits` sets one)."""
    return replace(BOOK_HARD_CEILINGS, atr_risk_pct=float(strategy.atr_risk) * 100,
                   max_name_pct=float(pol.max_position_pct), max_gross_pct=float(exposure_pct),
                   max_overnight_pct=float(exposure_pct), max_names=int(strategy.max_names), max_index_pct=0.0)


def sized(builder: PortfolioBuilder, strategy) -> PortfolioBuilder:
    """`builder` with the owner's sizes of `strategy` (addenda/position_sizes.md); itself when none is set. Called
    where a momentum builder is made, here and in engine/live_daily.live_builder, so research, side runs and the live
    path size alike. Hold half (addenda/market_weak.md) moves sizes by a sixth at least, so with it the buffer is
    never wider than RESIZE_BUFFER."""
    ch: dict = {}
    if (by := getattr(strategy, "size_by", "swings")) != "swings":
        ch["size_by"] = by
    if (off := getattr(strategy, "resize_off", None)) is not None:
        # the builder's buffer is below 1: 100% is a hair under it
        ch["band"] = min(off, RESIZE_BUFFER if getattr(strategy, "market_action", "") == "hold_half" else 1 - 1e-9)
    if (most := getattr(strategy, "max_traded", None)) is not None:
        ch["max_adv_pct"] = most
    return replace(builder, **ch) if ch else builder


def momentum_builder(strategy, pol: RiskPolicy, exposure_pct: float) -> PortfolioBuilder:
    """The portfolio builder configured to size one momentum rule exactly as its pre-registration does: ranked fill
    (sells, resizes with reductions first, buys best first until the room runs out), k = the rule's `atr_risk`, a
    resize only outside a 10% buffer on resize weeks (`TargetList.resize`), Amendment 3's 3% cash reserve."""
    b = PortfolioBuilder(momentum_limits(strategy, pol, exposure_pct), k=float(strategy.atr_risk),
                         band=RESIZE_BUFFER, fill="ranked", cash_reserve=CASH_RESERVE)
    assert min(b.k, b.limits.atr_risk_pct / 100) == b.k  # the rule's k is used as it is, never clamped
    return sized(b, strategy)


def builder_sizing(builder: PortfolioBuilder, tl: TargetList, held: Mapping[str, tuple[float, float]],
                   pending: Mapping[str, str], data: DailyData, i: int, eq: float, cash: float) -> Plan:
    """The builder's plan for one target list, in the runner's shape. `held`: symbol -> (shares, last mark) after
    the session's corporate actions; `pending`: sales still waiting for a bar (they stay sales); `eq`: equity marked
    at the close of i - 1; `cash`: the account's cash before the session's fills. A held name is priced at its mark
    (what the venue holds it at), a candidate at the close of i - 1 in the shares of session i, both with ATR(20)
    of that close. `basis_gaps`: held names whose mark is not that close (a hole longer than the 5-session carry, or
    on a split day): there the harness sizes the per-name cap on the carried close and the builder on the mark."""
    k, name = i - 1, tl.strategy
    still = set(tl.features.get("runs_on") or ())  # what a part sale left: no ATR, so the builder keeps it as it is
    as_is = still | set(tl.features.get("kept_as_is") or ())  # #1523: kept as held: never resized (side runs too)
    reasons = {s: pending.get(s, r) for s, r in tl.features.get("sell", {}).items()}
    reasons.update({s: r for s, r in pending.items() if s in held and s not in reasons})
    weights = {s: w for s, w in tl.weights.items() if s not in pending}
    market: dict[str, Instrument] = {}
    gaps: list[str] = []
    for s in [*held, *weights]:
        if s in market:
            continue
        j = data.col(s)
        sj = data.split_at(i, j)
        atr, px = float(data.atr20[k, j]) / sj, float(data.px[k, j]) / sj
        if s in held:  # without a carried close the harness does not resize it: no ATR, so the builder keeps it
            last = float(held[s][1])
            if math.isfinite(px) and px != last:
                gaps.append(s)
            market[s] = Instrument(last, atr if math.isfinite(px) and s not in as_is else math.nan, data.sector.get(s),
                                   adv20=float(data.adv[k, j]))
        else:  # the harness refuses an entry without the previous close or a 14-session ATR, after sizing it
            a14 = data.atr14[k, j]
            market[s] = Instrument(px, atr, data.sector.get(s),
                                   can_open=bool(math.isfinite(data.raw_c[k, j]) and math.isfinite(a14) and a14 > 0),
                                   adv20=float(data.adv[k, j]))
    p = builder.build([replace(tl, weights=weights)], {(name, s): q for s, (q, _) in held.items()}, market,
                      equity=eq, cash=cash)
    sell = {s: reasons.get(s, "rank") for (_, s) in p.sequence if p.targets[(name, s)] == 0}
    resize = [(s, float(p.targets[(name, s)])) for (_, s) in p.sequence if s in held and p.targets[(name, s)] > 0]
    buy = [(s, float(p.targets[(name, s)])) for (_, s) in p.sequence if s not in held]
    skipped = sum(1 for x in p.skipped if x.reason == "unaffordable" and x.symbol not in held)
    return Plan(sell, resize, buy, skipped, {s: why for (_, s), why in p.guarded.items()}, gaps,
                *_plan_record(builder, p, market, still))


# ---------------------------------------------------------------- the decision core shared with the live path


# a holding's average price paid a share, the session of its first buy (date or text) and, where something was sold for
# the owner's exits, which part when (`Sleeve.parts`); live also `ledger.Basis`:
# only there can a split be booked late or a stock merger make a holding another stock (this runner books the splits of
# its own prices, and a merger ends a holding)
Lot = tuple


def decide_after_close(strategy, data: DailyData, k: int, fill_session: date,
                       held: Mapping[str, float], lots: Mapping[str, Lot] | None = None,
                       past: Past | None = None) -> TargetList | None:
    """After the close of session k: the strategy reads the daily bars up to that close (`data.view(k)`, nothing
    after row k) and its own book (`held`: symbol -> shares; `lots`: what was paid and since when, for the owner's
    shortest holding time; `past`: the run's finished sales, for the wait before buying back) and returns its target
    list for `fill_session`, or None on a day it does not decide. The research runner and the live daily path
    (engine/live_daily.py) both call exactly this (decision 15: one decision core)."""
    lots, wait = lots or {}, getattr(strategy, "rebuy_wait", None)
    ctx = DailyContext(Event.AFTER_CLOSE, data.day(k), fill_session, data.view(k), dict(held),
                       {s: lot[1] for s, lot in lots.items()},
                       frozenset() if wait is None or past is None else frozenset(
                           s for day, s, _ in past.sales if held_sessions(data, k, day) < wait))
    tl = strategy.on_event(ctx)
    if tl is None:
        return None
    # what a part sale left, or leaves at the next close, is neither added to nor trimmed
    part = split_exits(strategy, price_exits(strategy, data, k, lots), lots)[1]
    runs_on = [s for s, lot in lots.items() if s in part or parts_of(lot)]
    return replace(tl, features={**tl.features, "runs_on": runs_on}) if runs_on else tl


PRICE_EXITS = ("stop_loss", "stop_swings", "break_even", "trailing_stop", "take_profit", "max_hold")


def has_price_exits(strategy) -> bool:
    return any(getattr(strategy, f, None) is not None for f in PRICE_EXITS) or _sells_all(strategy)


def _sells_all(strategy) -> bool:
    return getattr(strategy, "market_action", None) == "sell_all"


def price_exits(strategy, data: DailyData, k: int, lots: Mapping[str, Lot]) -> dict[str, str]:
    """After the close of session k, decision day or not: the held names one of the owner's own exits sells
    (docs/prereg/addenda/price_exits.md) -> which, the first of `PRICE_EXITS` that holds, or "weak_market" (the owner's
    "sell everything" while the market is weak, docs/prereg/addenda/market_weak.md). The price paid is in the shares of
    session k. They are sold at the next close, like a sale of the target list. No close that day, no column or no price
    paid: no sale. Shared by the research runner, side runs and the live path (decision 15).
    A split that the prices and the ledger do not agree on: `split_basis`; the longest time and a weak market go by no
    price, so they still sell. A holding that a stock merger made (`ledger.Sleeve.moved`) is judged on this stock's
    prices from that day on and on what its old stock did before.
    After a part sale (addenda/sell_parts_limits.md; `owner_limits.split_exits`: how much each sells) take profit
    does not fire again, and the stops start anew from the close of the session a stop's half was sold in."""
    out: dict[str, str] = {}
    if not has_price_exits(strategy):
        return out
    stop, swings, even, trail, take, longest = (getattr(strategy, f, None) for f in PRICE_EXITS)
    weak = bool(lots) and _sells_all(strategy) and market_weak(strategy, data.view(k))
    for sym, lot in lots.items():
        cost, opened, done = lot[0], lot[1], parts_of(lot)
        j = data._col.get(sym)
        px = float(data.raw_c[k, j]) if j is not None else math.nan
        if not (math.isfinite(px) and px > 0 and math.isfinite(cost) and cost > 0):
            continue
        basis = lot[3] if len(lot) > 3 else None
        same = split_basis(data, k, j, basis) if basis is not None else SameShares()
        cost, moved = cost * same.rate, (basis.moved if basis is not None else None) or {}
        n_moved = held_sessions(data, k, moved["on"]) if moved else None
        # a half-millionth of slack: a close exactly at the level counts, whatever the last binary digit says
        low, high = px * (1 - 5e-7), px * (1 + 5e-7)
        n = held_sessions(data, k, opened) if swings is not None or even is not None or trail is not None \
            or longest is not None else None  # sessions since the first buy, this one not counted
        old = "stop" in done and moved and done["stop"] < moved["on"]  # a part sold while it was the old stock
        fresh = moved if moved and ("stop" not in done or old) else None  # the peak reaches back over the merger
        sig = same.series(data, k, j) if n is not None or "stop" in done else None
        peak = _peak(sig, n if n_moved is None else min(n, n_moved), px) \
            if n is not None and (even is not None or trail is not None) else None
        swing = _swing(data, k - (n if n_moved is None else n_moved) - 1, j) if n is not None and swings is not None \
            else None
        base = cost  # what the stop loss and the stop by its own swings are measured from
        if "stop" in done:
            m = n_moved if old else held_sessions(data, k, done["stop"])
            now = float(sig[k])
            base = float(sig[k - m]) * px / now if math.isfinite(now) and now > 0 else math.nan
            if old and moved["base"] is not None:
                base = moved["base"] * same.unit
            peak = _peak(sig, m, px)
        if peak is not None and fresh and fresh["peak"] is not None:
            peak = max(peak, fresh["peak"] * same.unit)
        if not same.judged:
            base, peak = math.nan, None
        if stop is not None and low <= base * (1 - stop):
            out[sym] = "stop_loss"
        elif swing is not None and low <= base * (1 - swings * swing):
            out[sym] = "stop_swings"
        elif even is not None and peak is not None and peak * (1 + 5e-7) >= cost * (1 + even) and low <= cost:
            out[sym] = "break_even"
        elif trail is not None and peak is not None and low <= peak * (1 - trail):
            out[sym] = "trailing_stop"
        elif take is not None and "profit" not in done and high >= cost * (1 + take):
            out[sym] = "take_profit"
        elif longest is not None and n is not None and n + 1 >= longest:  # sold at the next close: n + 1 sessions
            out[sym] = "max_hold"
        elif weak:
            out[sym] = "weak_market"
    return out


SPLIT_NEAR_DAYS = 10  # calendar days between the days the ledger, the price list and the price itself have a split
SMALL_SPLIT = math.log(1.2)  # a smaller split (a stock dividend) cannot be told from an ordinary day by its price


@dataclass(frozen=True)
class SameShares:
    """What brings a holding's cost and its closes into the shares of the evening's price (`split_basis`)."""

    rate: float = 1.0  # the cost a share is multiplied with; NaN: not known, so nothing is judged on a price
    unit: float = 1.0  # the same for one old share (the peak a merger carries over)
    fixes: tuple[tuple[int, float], ...] = ()  # (row, factor): the closes before it are multiplied with the factor
    why: str | None = None  # what to say

    @property
    def judged(self) -> bool:
        return math.isfinite(self.rate)

    def series(self, data: DailyData, k: int, j: int) -> np.ndarray:
        sig = data.sig_c[:k + 1, j]
        if self.fixes:
            sig = sig.copy()
            for t, f in self.fixes:
                sig[:t] *= f
        return sig


def split_basis(data: DailyData, k: int, j: int, basis: Basis) -> SameShares:
    """Brings the cost and the closes into the shares of session k's price. Which splits that price is after is read
    from the prices themselves (`_split_step`), not from their list of splits:
    - booked by the ledger and the price made the step: the cost is right, whether the list has the split or not;
    - booked and the price plainly did not: it is in the old shares, nothing is judged on it, for SPLIT_NEAR_DAYS at
      most: after that the ledger is right and that day's own move hid the step;
    - listed, not booked, and the price made the step: the cost is divided, for the shares bought before it;
    - listed, not booked, and the price plainly did not: no split, the list is wrong;
    - listed, not booked, and a step that fits neither: nothing is judged.
    A split the ledger books after session k (a decision taken late): the cost goes back to the old shares."""
    if basis.known is None:
        return SameShares()
    first, today = int(np.searchsorted(data.dates, np.datetime64(basis.known), side="right")), data.day(k)
    listed = [(data.day(t), r, t) for t in range(first, k + 1) if (r := data.split_at(t, j)) != 1.0]
    known: list[tuple[date, float, int | None, bool]] = []  # (day, ratio, row in the list, booked)
    for text, ratio in basis.splits:
        on = date.fromisoformat(text)
        near = [x for x in listed if abs((x[0] - on).days) <= SPLIT_NEAR_DAYS and abs(math.log(x[1] / ratio)) < 0.05]
        if near:
            listed.remove(hit := min(near, key=lambda x: abs((x[0] - on).days)))
            known.append((*hit, True))
        else:
            known.append((on, ratio, None, True))
    known += [(*x, False) for x in listed]
    shares, unit = 1.0, 1.0  # what one share of the ledger's is in the price's shares; `unit`: of an old one
    fixes: list[tuple[int, float]] = []
    lost, said = False, []
    for on, ratio, row, booked in sorted(known, key=lambda x: x[0]):
        at, sure = _split_step(data, k, j, first, on, ratio)
        if booked and at is None and (today - on).days > SPLIT_NEAR_DAYS:
            # by now no price is in the old shares: that day's own move hid the step
            at = row if row is not None else next((t for t in range(first, k + 1) if data.day(t) >= on), None)
        if at != row:  # the closes go by the list: moved to the session of the step
            fixes += [(row, ratio)] if row is not None else []
            fixes += [(at, 1 / ratio)] if at is not None else []
        text = f"the split of {on} ({ratio:g} for 1)"
        new = _new_part(basis, on if at is None else data.day(at))
        if booked and at is None and on > today:
            shares, unit = (shares - new) / ratio + new, unit * ratio
        elif booked and at is None:
            lost = True
            said.append(f"stop not judged: the ledger has {text}, the daily prices are still in the old shares")
        elif not booked and at is not None and not sure:
            lost = True
            said.append(f"stop not judged: {text} is not booked, and the price that day fits neither a split nor none")
        elif not booked and at is not None:
            shares, unit = (shares - new) * ratio + new, unit / ratio
            said.append(f"{text} is not booked yet: judged on the price paid a new share")
    return SameShares(math.nan if lost or shares <= 0 else 1 / shares, unit, tuple(fixes), "; ".join(said) or None)


def _new_part(basis: Basis, on: date) -> float:
    """The part of a holding bought on or after `on`: new shares already. A sale takes from old and new alike, as it
    does from the average price paid."""
    after = [q for day, q in basis.trades if day >= str(on)]
    held, new = 1.0 - sum(after), 0.0
    for q in after:
        if q > 0:
            new = (new * held + q) / (held + q) if held + q > 0 else 1.0
        held += q
    return new


def _split_step(data: DailyData, k: int, j: int, first: int, on: date, ratio: float) -> tuple[int | None, bool]:
    """(the session from which on the price is after this split, whether that is plain); None: it is before it.
    The step of the split's own session (its first close from `on` on) against a full split's, in logs: over two
    thirds is plainly a split, under one third plainly none. Failing that, a session close by whose step is the
    split's to a tenth. A small split's own session always: the record that names it is Alpaca's, and the price
    cannot say otherwise."""
    steps = {t: math.log(data.raw_c[t, j] / data.px[t - 1, j]) for t in range(max(first, 1), k + 1)
             if data.raw_c[t, j] > 0 and data.px[t - 1, j] > 0}
    own, full = next((t for t in steps if data.day(t) >= on), None), -math.log(ratio)
    if own is not None and (abs(full) < SMALL_SPLIT or steps[own] / full > 2 / 3):
        return own, True
    near = [t for t, x in steps.items() if abs((data.day(t) - on).days) <= SPLIT_NEAR_DAYS and abs(x - full) < 0.1]
    if near and abs(full) >= SMALL_SPLIT:
        return min(near, key=lambda t: abs((data.day(t) - on).days)), True
    return (own, False) if own is not None and steps[own] / full > 1 / 3 else (None, False)


def split_notes(data: DailyData, k: int, lots: Mapping[str, Lot]) -> dict[str, tuple[bool, str]]:
    """The holdings with a split the ledger and the prices of session k do not agree on: (judged all the same, what to
    say)."""
    out = {}
    for sym, lot in lots.items():
        j = data._col.get(sym)
        if j is not None and len(lot) > 3 and lot[3] is not None and data.raw_c[k, j] > 0:
            same = split_basis(data, k, j, lot[3])
            if same.why is not None:
                out[sym] = (same.judged, same.why)
    return out


def _peak(sig: np.ndarray, n: int, px: float) -> float:
    """The highest close since the first buy (that session's own included), in the shares of the last session."""
    w = sig[max(0, len(sig) - 1 - n):]
    now = w[-1]
    return float(np.nanmax(w)) * px / float(now) if math.isfinite(now) and now > 0 else px


def _swing(data: DailyData, row: int, j: int) -> float | None:
    """A normal day's range (ATR 20) as a share of the price at the close before the first buy: fixed while it is
    held, so a stock that gets jumpy does not move its own stop away. None when it is not known."""
    if row < 0:
        return None
    a, p = float(data.atr20[row, j]), float(data.px[row, j])
    return a / p if math.isfinite(a) and a > 0 and math.isfinite(p) and p > 0 else None


def plan_session(builder: PortfolioBuilder, tl: TargetList | None, name: str,
                 held: Mapping[str, tuple[float, float]], pending: Mapping[str, str], data: DailyData, i: int,
                 eq: float, cash: float,
                 forced: set[str] | frozenset = frozenset()) -> tuple[Plan | None, list[Target]]:
    """Session i's targets for the target loop (engine/targets.py), in the order the venue should get them: the
    builder's plan of the target list decided after the close of i - 1 (sales, then resizes, then buys best first),
    or without a new list the sales still pending (a sale whose stock had no bar is tried again every session).
    `forced`: names sold at this close anyway (a disputed split next); their resize is not sent. Shared by the
    research runner and the live daily path."""
    if tl is None:
        return None, [Target(name, s, 0, "sell", {"why": r}) for s, r in pending.items()]
    plan = builder_sizing(builder, tl, held, pending, data, i, eq, cash)
    targets = [Target(name, s, 0, "sell", {"why": r}) for s, r in plan.sell.items()]
    targets += [Target(name, s, int(t), "resize", {"why": t}) for s, t in plan.resize if s not in forced]
    targets += [Target(name, s, int(t), "buy", {"why": t}) for s, t in plan.buy]
    return plan, targets


# ---------------------------------------------------------------- #363: the latest decision's buys, carried over

CARRY = "carry"  # the purpose of a carried buy (its client ids say `-carry-`)
UNBOOKED = "unbooked"  # a finished buy whose fill the venue reported and the ledger has not booked yet
NOT_CARRIED = ("canceled", "rejected", "sold", UNBOOKED)  # a buy is not sent again after these


def ended_buys(om: OrderManager, strategy: str, since: str, before: str, *,
               base: Mapping[str, float] | None = None, held: Mapping[str, float] | None = None,
               failsafe_cancels: Collection[str] = ()) -> dict[str, str]:
    """symbol -> how the last buy order of `strategy` from session `since` up to (not including) `before` ended
    (the order manager's state word), oldest first so the latest wins; "sold" when any sale of the symbol went out
    in that time (a forced sale before a disputed split, a sale pending from the decision): such a name is never
    bought back before the next decision. An order refused as `lost` (it never reached the venue) does not count:
    it is sent again under a new attempt. Nor does one the lease's fence refused for a failed renewal, or whose
    submit the venue's rate limit answered as not taken (`fence.unproved`, audit 2 5.8 and the soak of 30 Nov): it
    never reached the venue either, its own session's send stays open for it, and when that session ends before
    a new attempt went out (the renewal still failing at the close, a kill), the buy is carried like a lost one.
    Soak of 4 Dec 2026 (run 47377580681, seeds 797402395 and 797403181, also on the live release f672068): it
    counted as "rejected" (refused by the venue), so the name was never carried, and the book ended without a name
    the latest decision wanted. Nor does a buy the watchdog cancelled (M9 1.6: `failsafe_cancels`, the
    order ids and client ids in the watchdog's local record, engine/failsafe.watchdog_cancels): that cancel was
    ours, not the venue's answer to the order, so the buy is carried like a lost one. What it filled before the
    cancel stays counted, and the live path alone passes the record (the research venue has no watchdog).

    QA-Ops on #366:
    - `base` (shares held when the plan was made) and `held` (shares held now): a sleeve that holds less than its
      base plus what the plan's buys have booked since has lost shares since the decision, by whatever path (a
      protective stop, the watchdog's or the dead-man's emergency stop, a flatten, a sale the owner accepted): it
      is "sold" too, and not bought back before the next decision. Without `base` only the orders are read;
    - a protective or fail-safe stop (purpose `stop`, adopted by the manager) counts as a sale once it SOLD
      shares, up to and including `before` (a stop adopted at this morning's restart carries today's session): a
      resting stop is no sale, a filled one is;
    - "unbooked" when a finished buy of that time filled shares at the venue that the ledger has not booked yet
      (`cum` above `booked`, the #337 case across sessions): `held` does not know those shares, so the difference
      to the target must not be sent again until they are booked.

    Soak 4 Dec (run 46440728327, seed 797049690): a fail-safe sale booked to the sleeve (the watchdog's close or a
    dead-man sale, `OrderManager.book_failsafe_sale`: a ledger fill, not an order of the manager) in the same
    window is "sold" by its own record (`om.failsafe_sales`), not only by the shares. The shares alone miss it when
    the decision's `base` did not know the shares the fail-safe sold: a buy of an earlier session filled at the
    venue, its fill activity late, so the decision saw none held and planned the buy again; the watchdog closed
    those shares as unexplained, and once both fills were booked the sleeve held its base again (0 = 0 + 0) and
    the carry-over bought the name back before the next decision.

    Audit loop, 28 Dec 2026 (R68-PHONE-1; trend_momentum.md "This run only"): only the running run's orders and
    fail-safe sales. The manager also knows the run before it: the old book sold on the day of the new run's first
    orders counted as the new run's own sale, and a first buy that stayed open was not sent again for a week."""
    out: dict[str, str] = {}
    sold: set[str] = set()
    unbooked: set[str] = set()
    bought: dict[str, float] = {}
    marks = frozenset(failsafe_cancels)
    runs = (None, getattr(om, "run_id", None))  # without a run (research, an adopted stop): the running run's
    for r in sorted(om.orders.values(), key=lambda r: (r.session, r.created or "")):
        if r.strategy != strategy or getattr(r, "run_id", None) not in runs:
            continue
        if r.side == "sell":
            if r.purpose == "stop":
                if since <= r.session <= before and r.booked > 1e-9:
                    sold.add(r.symbol)
            elif since <= r.session < before:
                sold.add(r.symbol)
            continue
        if r.purpose == "stop" or not (since <= r.session < before):
            continue
        bought[r.symbol] = bought.get(r.symbol, 0.0) + r.booked
        if not r.open and r.cum > r.booked + 1e-9:
            unbooked.add(r.symbol)
        if r.state is St.REJECTED and (str(r.reason or "").startswith("lost") or unproved(r.reason)):
            continue
        if r.state is St.CANCELED and marks and not marks.isdisjoint((r.coid, r.order_id, *r.ids, *r.client_ids)):
            continue
        out[r.symbol] = str(r.state)
    for first, sleeves, _ in getattr(om, "failsafe_sales", {}).values():  # the fail-safe's sales, by their record
        if since <= str(first.get("session") or "") <= before \
                and first.get("run_id") in runs and any(st == strategy and float(q) > 1e-9 for st, q in sleeves):
            sold.add(str(first.get("symbol")))
    if base is not None and held is not None:
        for sym in set(base) | set(bought):
            if float(held.get(sym, 0.0)) + 1e-6 < float(base.get(sym, 0.0)) + bought.get(sym, 0.0):
                sold.add(sym)
    return {**out, **{s: UNBOOKED for s in unbooked}, **{s: "sold" for s in sold}}


def carry_targets(strategy, name: str, plan: Sequence[tuple[str, int, str]], held: Mapping[str, float],
                  data: DailyData, fill_i: int, k: int, ended: Mapping[str, str]) -> tuple[list[Target], dict]:
    """#363 (trend_momentum.md Amendments 11 to 13, mom_12_1_band.md Amendments 9 to 11), shared by the research
    runner and the live daily path. Between two decisions, each session sends again what the latest decision's buys
    still lack:
    `plan` is that decision's targets [(symbol, shares, purpose)] as sent on its fill session `fill_i`; `held` the
    shares held now; `data` the daily bars up to the previous close `k`; `ended` how each symbol's last buy order
    since the fill session ended (`ended_buys`). A buy or resize increase is carried at the plan's own target
    shares (the target loop sends target - held - open: never above the target, the plan is never re-sized), unless:
    - SPY closed below its 200-day average at k (section 2: new buys only while the market filter is on);
    - the stock had no bar on the fill day (section 4: such a buy is dropped);
    - its last order was cancelled or refused by the venue, or it was sold since (never sent again), or a fill of
      it is not booked yet (`ended_buys`);
    - the rule could not buy it at k: it is outside the rule's ranked universe (section 2's universe filter: price,
      liquidity, point-in-time membership; or no score), or below its 100-day average or with a 15% move
      (trend_momentum's "Not buyable"). Its rank is not read again: that is the next decision's;
    - it split since the fill session (the plan's shares are on the old basis; the next decision sizes it again).
    Returns the carried targets and the note the send journals (`of`, `carried`, `skipped`, `risk_off`)."""
    def since(sym: str) -> float:  # #1308: the splits since the fill session (new shares per old), 1.0 when none
        j = data._col.get(sym)
        f = 1.0
        if j is not None:
            for t in range(fill_i + 1, k + 1):
                f *= data.split_at(t, j)
        return f

    def short(sym: str, q: int) -> bool:
        # short now, or (#1308) short on the plan's own basis: a forward split lifted the holding above the plan's
        # old-basis target. Such a buy is skipped below ("split since the decision"), with its reason journalled
        h = float(held.get(sym, 0.0))
        return int(q) > h + 1e-9 or int(q) > h / since(sym) + 1e-9

    want = [(sym, int(q)) for sym, q, p in plan if p in ("buy", "resize", CARRY) and short(sym, q)]
    if not want:
        return [], {}
    note: dict = {"of": str(data.day(fill_i)), "carried": [], "skipped": {}, "risk_off": False}
    v = data.view(k)
    if market_weak(strategy, v):
        note["risk_off"] = True
        note["skipped"] = {sym: "market filter off" for sym, _ in want}
        return [], note
    score, in_universe, sell_if = strategy.signals(v)
    fit = strategy.buyable(v) if hasattr(strategy, "buyable") else None  # the owner's own checks (own_rule)
    out = []
    for sym, q in want:
        j = data._col.get(sym)
        state = ended.get(sym)
        why = ("not in the daily view" if j is None else
               "no bar on the fill day" if not math.isfinite(float(data.raw_c[fill_i, j])) else
               "sold since the decision" if state == "sold" else
               "a fill the venue reported is not booked yet" if state == UNBOOKED else
               f"order {state}" if state in NOT_CARRIED else
               "split since the decision" if any(data.split_at(t, j) != 1.0 for t in range(fill_i + 1, k + 1))
               else None)
        if why is None:  # the rule's own ranked universe at k: the universe filter, a score, its buy conditions
            reason = ("universe" if not bool(in_universe[j]) else
                      "no score" if not math.isfinite(float(score[j])) else
                      "checks" if fit is not None and not fit[j] else sell_if(j))
            why = f"not buyable: {reason}" if reason is not None else None
        if why is not None:
            note["skipped"][sym] = why
            continue
        out.append(Target(name, sym, q, CARRY, {"why": CARRY}))
        note["carried"].append([sym, q, float(held.get(sym, 0.0))])
    return out, note


def carry_room(builder: PortfolioBuilder, carry: Sequence[Target], held: Mapping[str, tuple[float, float | None]],
               eq: float, cash: float, data: DailyData, k: int, selling: Collection[str] = ()) -> dict[str, str]:
    """Shared by the research runner and the live daily path, like `carry_targets`. QA-Ops on #366: a carried buy
    keeps the plan's share count, which was sized at the decision's prices and against that day's cash. Nothing
    downstream sizes it again, and the paper account is a margin account (the venue lends, it does not refuse). So
    before a carried buy goes out it must still fit at the previous close `k`, as a decision-day buy must in the
    builder: the per-name cap, its sector's cap, the cash less the builder's reserve, and the book's gross and
    overnight cap with the cash floor. Best-ranked first (the plan's order); as in the ranked fill, a name over its
    own or its sector's cap is skipped and the next may fit, and once the cash or the book's cap is reached buying
    stops. `held`: symbol -> (shares, last mark); `eq`, `cash`: the book's. Returns symbol -> why it is not sent
    this session (it is tried again at the next). Only ever removes a buy; a book that cannot be valued carries
    nothing.
    #1510: a holding this send sells in full (`selling`) leaves the book before the carried buys: it is not
    valued (a merger's new ticker has no column in the daily view and may have no mark yet), and its proceeds
    are not counted as cash either (the cash is read before the sale fills)."""
    if not carry:
        return {}
    lim = builder.limits
    if not (math.isfinite(eq) and eq > 0 and math.isfinite(cash)):
        return {t.symbol: "the book's equity or cash cannot be read" for t in carry}
    tol = 1e-9 * eq

    def close(sym: str) -> float:
        j = data._col.get(sym)
        return float(data.px[k, j]) if j is not None else math.nan

    def bucket(sym: str) -> str:
        return data.sector.get(sym) or f"own:{sym}"  # a stock without a sector is its own (Amendment 4)

    exposure, used = 0.0, {}
    for sym, (q, mark) in held.items():
        if sym in selling:
            continue
        px = float(mark) if mark is not None and math.isfinite(float(mark)) and float(mark) > 0 else close(sym)
        if not (math.isfinite(px) and px > 0):
            return {t.symbol: f"the book cannot be valued (no price for {sym})" for t in carry}
        exposure += float(q) * px
        used[bucket(sym)] = used.get(bucket(sym), 0.0) + float(q) * px
    money = cash - float(builder.cash_reserve or 0.0) * eq
    cap = eq * min(lim.max_gross_pct, lim.max_overnight_pct, 100 - lim.min_cash_pct) / 100
    out: dict[str, str] = {}
    stopped: str | None = None
    for t in carry:
        px, have = close(t.symbol), float(held.get(t.symbol, (0.0, None))[0])
        add = (t.shares - have) * px
        if stopped is not None:
            out[t.symbol] = stopped
        elif not (math.isfinite(px) and px > 0):
            out[t.symbol] = "no price at the last close"
        elif t.shares * px > eq * lim.max_name_pct / 100 + tol:
            out[t.symbol] = "above the per-name cap at the last close"
        elif used.get(bucket(t.symbol), 0.0) + add > eq * lim.max_sector_pct / 100 + tol:
            out[t.symbol] = "its sector is at the sector cap at the last close"
        elif add > money + tol:
            out[t.symbol] = stopped = "no cash room at the last close (the cash reserve is kept)"
        elif exposure + add > cap + tol:
            out[t.symbol] = stopped = "the book is at its exposure cap at the last close"
        else:
            money, exposure = money - add, exposure + add
            used[bucket(t.symbol)] = used.get(bucket(t.symbol), 0.0) + add
    return out


# ---------------------------------------------------------------- the ledger (#117) and the trade rows


@dataclass
class Trade:
    """A closed position or a partial sale, in the research harness's trade-row shape (`MTrade`)."""

    symbol: str
    date: np.datetime64
    exit_date: np.datetime64
    hold_days: int
    qty: float
    entry: float
    exit: float
    stop: float
    reason: str
    pnl: float
    risk: float
    gross_pnl: float
    cost_spread: float
    cost_impact: float
    cost_slippage: float
    cost_fees: float
    gap: bool
    equity: float
    rule: str
    config: str
    entry_at: str
    dividends: float = 0.0


@dataclass
class _Stats:
    """What a trade row needs about an open position that the ledger does not keep."""

    qty: float
    entry_i: int
    fill: float
    mid: float
    half: float
    imp: float
    risk: float
    equity: float
    dividends: float = 0.0


@dataclass
class Book:
    """The run's research view: what the Gate B report and the parity test read."""

    equity: float
    trades: list[Trade] = field(default_factory=list)
    daily: list[dict] = field(default_factory=list)
    bought: float = 0.0
    sold: float = 0.0
    dividends: float = 0.0


@dataclass(frozen=True)
class DayPosition:
    """An open position between two sessions (#1910): the ledger's shares, cost and mark, and what its trade row
    needs (`_Stats`, with the entry session as a date)."""

    symbol: str
    qty: float
    cost: float  # the ledger's cost of all the shares, fees included
    mark: float
    entry: date
    fill: float
    mid: float
    half: float
    imp: float
    risk: float
    equity: float
    dividends: float = 0.0
    realized: float = 0.0  # the ledger's `Sleeve.realized` and `Sleeve.parts`
    parts: Mapping[str, str] | None = None


@dataclass(frozen=True)
class DayPlan:
    """The latest decision's targets as sent (#363), between two sessions: what `carry_targets` needs."""

    session: date  # the decision's fill session
    targets: tuple[tuple[str, int, str], ...]
    base: Mapping[str, float]  # the shares held after the last session played
    ended: Mapping[str, str] = field(default_factory=dict)  # how each symbol's buys since then ended (`ended_buys`)


@dataclass(frozen=True)
class DayState:
    """One account of `run_daily` between two sessions (#1910): hand it back as `resume` and the next session is
    played exactly as in one continuous run (tests/unit/test_run_daily_resume.py compares the two). `target`: the
    list decided after the last session's close for the next one (the caller decides it with `decide_after_close`,
    since the next session is not in the data yet); None: the rule did not decide."""

    equity: float
    cash: float
    positions: tuple[DayPosition, ...] = ()
    target: TargetList | None = None
    pending: Mapping[str, str] = field(default_factory=dict)  # sales that found no bar yet -> why
    plan: DayPlan | None = None
    part_sales: Mapping[str, Sequence[str]] = field(default_factory=dict)  # decided after the last close, as `target`
    past: Past | None = None  # the run so far, for the owner's limits; None (a state from before them): starts here


class RunLedger:
    """One strategy's run: entries in the ledger's journal shapes (`run`, `fill`, `dividend`, `split`, `mark`;
    every body carries `run_id` and `strategy`; marks keyed `strategy|symbol`; cash in lieu of a split's fraction
    through the split entry's `price`; a delisting is a `fill` without fees), written to the journal first and
    folded by `engine.ledger.Ledger`, the source of truth for cash, shares, marks and venue equity
    (`close_equity_venue`). The runner keeps only what the ledger does not have: the harness's trade rows and daily
    rows (`book`). `Ledger.fold(self.entries)` gives the same book."""

    def __init__(self, strategy: str, rule: str, data: DailyData, amount: float, mult: float,
                 journal: Journal | None = None, run_id: int = 1,
                 half: Callable[[float, str, int, str], float] | None = None) -> None:
        self.strategy, self.rule, self.d, self.mult, self.run_id = strategy, rule, data, mult, run_id
        # the spread part of a fill's cost, for the trade rows' split (#559: the cost model's own; v1 by default)
        self.half = half or (lambda mid, symbol, i, at: half_spread(mid) * self.mult)
        self.journal = journal
        self.entries: list[tuple[str, dict]] = []
        self.ledger = Ledger()
        self.before: Past | None = None  # what a resumed account had behind it
        self.equity = float(amount)  # venue equity at the last close
        self.stats: dict[str, _Stats] = {}
        self.book = Book(float(amount))
        self.overdrafts: list[tuple[str, float]] = []
        self._day = {"cost": 0.0, "traded": 0.0, "dividends": 0.0, "exits": 0}
        self.apply("run", {"amount": float(amount)})

    # -- reads (from the ledger)

    @property
    def lb(self) -> LedgerBook:
        return self.ledger.book(self.run_id)

    @property
    def cash(self) -> float:
        return self.lb.cash

    @property
    def pos(self) -> dict[str, float]:
        """symbol -> shares of this strategy's sleeves, in the book's order."""
        return {sym: s.qty for (st, sym), s in self.lb.sleeves.items() if st == self.strategy and s.qty > 0}

    def held(self) -> dict[str, tuple[float, float]]:
        """symbol -> (shares, last mark)."""
        return {sym: (s.qty, s.mark) for (st, sym), s in self.lb.sleeves.items() if st == self.strategy and s.qty > 0}

    def past(self) -> Past:
        return past_of(self.lb, self.strategy, self.before)

    def lots(self) -> dict[str, Lot]:
        """symbol -> (the average price paid a share, fees included, in today's shares; the first buy's session; the
        parts sold)."""
        return {sym: (s.avg_cost, s.opened, s.parts) for (st, sym), s in self.lb.sleeves.items()
                if st == self.strategy and s.qty > 0}

    def exposure(self) -> float:
        return sum(s.qty * s.mark for s in self.lb.sleeves.values() if s.mark is not None)

    # -- writes

    def apply(self, kind: str, body: dict) -> None:
        body = canon({"run_id": self.run_id, "strategy": self.strategy, **body})
        if self.journal is not None:
            self.journal.append(kind, body)
        self.entries.append((kind, body))
        self.ledger.apply(kind, body)
        getattr(self, f"_{kind}")(body)

    def mark(self, i: int, session: str, prices: Mapping[str, float]) -> None:
        """The close: every open sleeve marked at its finite close (a session without a bar keeps the last mark)."""
        px = {price_key(self.strategy, s): float(p) for s, p in prices.items() if math.isfinite(p) and s in self.pos}
        b = self.lb
        venue = b.cash + sum(s.qty * px.get(price_key(*k), s.mark if s.mark is not None else s.avg_cost)
                             for k, s in b.sleeves.items())
        self.apply("mark", {"i": i, "session": session, "prices": px, "pnl_venue": venue - self.equity,
                            "pnl_shadow": venue - self.equity})

    # -- the trade-row statistics, from the same entries

    def _run(self, e: dict) -> None:
        pass

    def _position(self, e: dict) -> None:
        pass

    @classmethod
    def resumed(cls, state: DayState, strategy: str, rule: str, data: DailyData, mult: float,
                journal: Journal | None = None, half=None) -> RunLedger:
        """#1910: the ledger as it stood after the last session of `state`: its cash, sleeves (cost and mark) and
        trade-row statistics, opened as `run` and `position` entries (no fill, no cost, no trade row)."""
        cost = sum(p.qty * (p.cost / p.qty) for p in state.positions)
        led = cls(strategy, rule, data, state.cash + cost, mult, journal, half=half)
        led.before = state.past or Past(float(state.equity))
        for p in state.positions:
            led.apply("position", {"symbol": p.symbol, "qty": p.qty, "px": p.cost / p.qty, "mark": p.mark,
                                   "session": str(p.entry), **({"realized": p.realized} if p.realized else {}),
                                   **({"parts": dict(p.parts)} if p.parts else {})})
            led.stats[p.symbol] = _Stats(p.qty, data._row.get(p.entry, 0), p.fill, p.mid, p.half, p.imp, p.risk,
                                         p.equity, p.dividends)
        led.equity = led.book.equity = float(state.equity)
        return led

    def positions(self) -> tuple[DayPosition, ...]:
        """#1910: the open positions as `DayState` keeps them, in the book's order."""
        out = []
        for (st, sym), s in self.lb.sleeves.items():
            if st == self.strategy and s.qty > 0:
                t = self.stats[sym]
                out.append(DayPosition(sym, float(s.qty), float(s.cost), float(s.mark), self.d.day(t.entry_i), t.fill,
                                       t.mid, t.half, t.imp, t.risk, t.equity, t.dividends, s.realized, s.parts))
        return tuple(out)

    def _fill(self, e: dict) -> None:
        i, s, qty, px, mid = e["i"], e["symbol"], float(e["qty"]), float(e["px"]), float(e["mid"])
        fees = float(e.get("fees", 0.0))
        costless = e.get("reason") == "delisted"
        half = 0.0 if costless else self.half(mid, s, i, e.get("at", "close"))
        if e["side"] == "buy":
            imp = px - mid - half
            p = self.stats.get(s)
            if p is None:
                j = self.d.col(s)
                atr = self.d.atr14[i - 1, j] / self.d.split_at(i, j)
                self.stats[s] = _Stats(qty, i, px, mid, half, imp, qty * GAP_ATR * atr, e["equity"])
            else:
                q = p.qty + qty
                p.half, p.imp = (p.half * p.qty + half * qty) / q, (p.imp * p.qty + imp * qty) / q
                p.fill, p.mid = (p.fill * p.qty + px * qty) / q, (p.mid * p.qty + mid * qty) / q
                p.risk *= q / p.qty
                p.qty = q
            self.book.bought += px * qty
            self._day["cost"] += (px - mid) * qty
            self._day["traded"] += px * qty
            return
        self._sold(i, s, qty, px, mid, fees, half, costless, e["reason"], e.get("at", "close"))

    def _sold(self, i: int, s: str, qty: float, px: float, mid: float, fees: float, half: float, costless: bool,
              reason: str, at: str) -> None:
        p = self.stats[s]
        lot = min(qty, p.qty)
        risk, divs = p.risk * (lot / p.qty), p.dividends * (lot / p.qty)
        if lot >= p.qty - 1e-12:
            del self.stats[s]
        else:
            p.qty -= lot
            p.risk -= risk
            p.dividends -= divs
        x_imp = 0.0 if costless else abs(px - mid) - half
        self.book.sold += px * lot
        self._day["cost"] += (mid - px) * lot + fees
        self._day["traded"] += px * lot
        d = self.d.dates
        self.book.trades.append(Trade(
            s, d[p.entry_i], d[i], i - p.entry_i, lot, p.fill, px, math.nan, reason, (px - p.fill) * lot - fees,
            risk, (mid - p.mid) * lot, (p.half + half) * lot, (p.imp + x_imp) * lot, 0.0, fees, False, p.equity,
            self.rule, self.strategy, at, divs))
        self._day["exits"] += 1

    def _dividend(self, e: dict) -> None:
        p = self.stats.get(e["symbol"])
        if p is not None:
            paid = p.qty * float(e["per_share"])
            p.dividends += paid
            self.book.dividends += paid
            self._day["dividends"] += paid

    def _split(self, e: dict) -> None:
        p, r = self.stats.get(e["symbol"]), float(e["ratio"])
        if p is None:
            return
        p.qty *= r
        p.fill, p.mid, p.half, p.imp = (x / r for x in (p.fill, p.mid, p.half, p.imp))
        frac = p.qty - math.floor(p.qty + 1e-9)
        if frac > 1e-9 and e.get("price") is not None:  # the ledger paid the fraction in cash: its trade row
            px = float(e["price"])
            self._sold(e["i"], e["symbol"], frac, px, px, 0.0, 0.0, True, "cash_in_lieu", "open")

    def _mark(self, e: dict) -> None:
        eq = self.equity
        c = self.lb.closes[-1]
        self.equity = c.close_equity_venue
        if c.cash < -1e-6:
            self.overdrafts.append((str(e["session"]), c.cash))
        n = len(self.pos)
        self.book.daily.append({"date": self.d.dates[e["i"]], "start": eq, "end": self.equity,
                                "pnl": self.equity - eq, "trades": self._day["exits"], "positions": n,
                                "exposure": c.invested / self.equity if self.equity > 0 else 0.0,
                                "cost": self._day["cost"], "traded": self._day["traded"],
                                "dividends": self._day["dividends"]})
        self._day = {"cost": 0.0, "traded": 0.0, "dividends": 0.0, "exits": 0}


# ---------------------------------------------------------------- the runner


@dataclass
class DailyRun:
    """What one run of one strategy through the engine path produced."""

    strategy: str
    book: Book
    ledger: RunLedger
    orders: list[tuple[int, str, str, object]]  # (session, sell|resize|buy, symbol, reason or target shares)
    fills: list[dict]  # every fill: session, symbol, side, qty, px, fees, reason
    targets: dict[int, TargetList]  # fill session -> the target list decided after the close before it
    rejected: list[tuple[int, str, str]]  # (session, symbol, the venue's reason)
    skipped: int
    opened: list[tuple[int, int, float]]  # (session, column, value / equity) of every new position
    resized: list[tuple[int, int, float]]  # (session, column, value / equity after the resize)
    broker: SimBroker
    i0: int
    i1: int
    cash_gap: float = 0.0  # largest |venue cash - ledger cash| at any close
    om: OrderManager | None = None  # every order of the run went through it (#118)
    refused: list[tuple[int, list]] = field(default_factory=list)  # sessions reconciliation refused to trade
    stops: dict = field(default_factory=dict)  # (strategy, symbol) -> protective stop price, when protect_atr
    guards: list[tuple[int, str, str]] = field(default_factory=list)  # (session, symbol, guard) an outer cap cut
    basis_gaps: list[tuple[int, str]] = field(default_factory=list)  # (session, held symbol) see builder_sizing
    carried: list[tuple[int, str, int]] = field(default_factory=list)  # #363: (session, symbol, target) carried
    cost_model: str = "v1"  # #578: the cost model the run's fills were priced with (its control uses the same)
    state: DayState | None = None  # #1910: the open book after i1 (`keep_open=True` only)
    booked: list[tuple[str, dict]] = field(default_factory=list)  # #1910: the ledger entries of i0..i1 (keep_open)
    loss_stops: list[int] = field(default_factory=list)  # #1910: sessions whose buys `daily_loss_pct` stopped
    fill_model: FillModel | None = None  # E1: the research fill model of the run; None: every order fills

    @property
    def entries(self) -> dict[int, int]:
        out: dict[int, int] = {}
        for i, _, _ in self.opened:
            out[i] = out.get(i, 0) + 1
        return out


def _at(d: date, t: time) -> datetime:
    return datetime.combine(d, t, NY).astimezone(UTC)


def protect_sleeves(stops: ProtectiveStops, strategy: str, pos: Mapping[str, float], prices: Mapping, now: datetime,
                    session: str, only: set[str] | None = None) -> list[str]:
    """One strategy's protective stops (`ensure` for its sleeves `pos`, shares per symbol), scoped to that
    strategy (issue #199): when two strategies share one order manager, this call never cancels the other
    strategy's stops as "gone" (its sleeves are not in `pos`). `only`: these symbols alone (a split)."""
    sleeves = {(strategy, s): q for s, q in pos.items() if only is None or s in only}
    return stops.ensure(sleeves, prices, now, session, only=only, strategies={strategy})


def _venue_actions(broker: SimBroker, symbol: str, *, split: float = 1.0, delist: bool = False) -> None:
    """The venue's corporate actions on its positions (stand-in; Alpaca applies these itself)."""
    p = broker.pos.get(symbol)
    if p is None:
        return
    if delist:
        broker.pos.pop(symbol)
        return
    q = float(p["qty"]) * split
    p["qty"] = int(q) if q.is_integer() else q
    p["avg_entry_price"] = float(p["avg_entry_price"]) / split


def run_daily(strategy, data: DailyData, pol: RiskPolicy, i0: int, i1: int, *, fill: str = "base",
              cost: float = 1.0, exposure_pct: float = 100.0, equity0: float = 100_000.0,
              on_session: Callable[[int], None] | None = None, protect_atr: float | None = None,
              builder: PortfolioBuilder | None = None, execution: str = "near_close",
              carry: bool = True, cost_model: str = "v1", resume: DayState | None = None,
              keep_open: bool = False, daily_loss_pct: float | None = None, buys: bool = True,
              fill_model: FillModel | None = None) -> DailyRun:
    """One continuous account of one multi-day strategy over sessions i0..i1, starting flat: the strategy decides
    after each close, the portfolio builder sizes (`momentum_builder`: the pre-registered sizing at the rule's own
    limits), the target loop (engine/targets.py) sends
    target minus held minus working through the order manager (engine/orders.py) as closing-auction orders,
    `SimBroker` fills them at the next close (`fill="base"`) or open (`"stress"`, the research cost model), the
    manager books the venue's fills from its account activities and the ledger books them (`RunLedger`). Each
    session starts with a reconciliation of the ledger with the venue (shares and cash); a difference refuses
    that session's orders (`DailyRun.refused`).
    `protect_atr`: a protective GTC stop that far below the entry (in ATR(20)) rests at the venue for every
    position (decision 15; off by default: the pre-registrations have no stop, so the Gate B runs keep none).
    What is still held after i1 is valued at its last mark less the cost model's sale (the harness's
    `end_of_data`), so every dollar of the equity curve is in a trade row.
    `builder`: the portfolio builder to size with (default `momentum_builder`: the pre-registered sizing); the live
    path's parity test passes the live book's builder (`engine/live_daily.live_builder`).
    `execution` (base fill only): "near_close" (default, the live path's orders since issue #333: DAY market
    orders at 15:50 ET, filled at the closing print) or "close" (`cls` orders sent at 09:00). Both give the same
    fills, costs and equity; only the orders' type and send time differ. "at_1550" (#454, research only;
    docs/prereg/trend_momentum.md Amendment 31): the same near-close orders, filled at the 15:50 price of
    `DailyData.with_1550` (the closing print where a session has none) at cost model v2's continuous venue, as a
    15:50 market order trades on a real exchange (decision 15 section 12, question 1). Base fill only.
    `carry` (#363, default on, as the live path): between decisions, the latest decision's buys the venue left
    unfilled are sent again (`carry_targets`) if they still fit at the last close (`carry_room`). This venue leaves
    no buy to carry (see `carry_targets`), so it fires only for buys that were held back: by a pause of buying
    (`owner_limits.paused`), `daily_loss_pct` or `buys`. False is for the test that shows it.
    `cost_model` (#559): "v1" (default, `AuctionImpactCosts`: every earlier run and every parity test, unchanged
    to the bit) or "v2" (`AuctionCostsV2`, cost model v2: ADV buckets, the venue of each print, capped impact,
    2026 fees; Product, 22 Nov 2026: gate v3's final verdicts use it). The orders are the same code either way;
    only fill prices and fees differ, and through them the equity later decisions size on. Under v2 the stress fill
    prices at v2's "open" venue, which already charges twice the midday half-spread, so its extra factor is 1.
    `resume`, `keep_open` (#1910, side runs played one evening at a time; both off by default: every earlier run is
    unchanged): `resume` starts session i0 from an earlier run's `DailyRun.state` (its book, its target list for i0,
    its unsent rest) instead of flat with `equity0`; `keep_open` does not value the book as sold after i1 and
    returns it as `DailyRun.state`. Not with `protect_atr` (resting stops are not part of the state).
    `daily_loss_pct` (#1910; None, the default: off, every earlier run unchanged; near-close orders only): the engine's
    daily stop as far as daily bars can show it. A book that opens this much below the previous close sends no buy that
    session; sales go out, and the buys are carried to the next session as on the live path. A loss reached after the
    open is not seen: the close is not known when the orders go out.
    `buys` (default on: every earlier run unchanged): False sends no buy and no increase in these sessions, sales go
    out (a side run whose new version is refused, as the live engine's refused session).
    `fill_model` (engine audit E1; research only; None or the neutral model, the default: off, every earlier run
    unchanged to the bit): `broker.sim.FillModel`, orders that fill in part or not at all and a price moved against the
    order, for every `execution`, the judged "at_1550" included. What did not fill expires; its buys are carried as on
    the live path and its sales are due again. Another value is a parameter change: it needs a pre-registration
    amendment and logs a trial. The run keeps it (`DailyRun.fill_model`) so a report can say it."""
    if daily_loss_pct is not None and not (math.isfinite(daily_loss_pct) and daily_loss_pct > 0):
        raise ValueError(f"daily_loss_pct={daily_loss_pct!r} must be a number above 0, or None")
    if protect_atr and (resume is not None or keep_open):
        raise ValueError("resume and keep_open carry no resting stops: not with protect_atr")
    if execution not in ("near_close", "close", "at_1550"):
        raise ValueError("execution is near_close, close or at_1550")
    at1550 = execution == "at_1550"
    if at1550 and data.raw_1550 is None:
        raise ValueError("execution at_1550 needs the 15:50 prices (DailyData.with_1550)")
    if at1550 and fill != "base":
        raise ValueError("execution at_1550 is for the base fill only")
    if i0 < 1 or i1 >= len(data.dates) or i0 > i1:
        raise ValueError("sessions i0..i1 must lie inside the data, with i0 >= 1")
    if cost_model not in COST_MODELS:
        raise ValueError(f"cost_model is one of {COST_MODELS}")
    where, factor = FILLS[fill]
    if cost_model == "v2" and fill == "stress":
        factor = 1.0
    mult = cost * factor
    tif = "cls" if where == "close" else "opg"
    near = tif == "cls" and execution in ("near_close", "at_1550")
    def sigma(sym: str, day) -> float:
        return data.sigma_at(data.index_of(day), data.col(sym))

    def adv(sym: str, day) -> float:  # the 20-session dollar volume known before the fill session (point in time)
        i = data.index_of(day)
        return float(data.adv[i - 1, data.col(sym)]) if i > 0 else math.nan

    ledger_half = None
    if cost_model == "v2":
        costs = AuctionCostsV2(sigma=sigma, adv=adv, mult=mult)

        def ledger_half(mid: float, s: str, i: int, at: str) -> float:
            return costs.half_at(mid, s, data.day(i), at if at in ("open", "continuous") else "close")
    else:
        costs = AuctionImpactCosts(sigma=sigma, mult=mult)
    clock = SimClock(_at(data.day(i0 - 1), AFTER_CLOSE) - timedelta(minutes=1))
    journal = Journal(now=clock)
    if resume is None:
        led = RunLedger(strategy.name, strategy.rule, data, equity0, mult, journal, half=ledger_half)
    else:
        led = RunLedger.resumed(resume, strategy.name, strategy.rule, data, mult, journal, half=ledger_half)
        equity0 = led.cash  # the venue starts with the book's cash and shares; reconciled like any other start
    seeded = len(led.entries)
    broker = SimBroker(data.bar_history(at_1550=at1550), clock, costs=costs, cash=equity0,
                       calendar=data.calendar(), cash_at="fill",
                       near_close=NEAR_CLOSE if near and not at1550 else None,  # at_1550: the 15:50 bar fills
                       fill_model=fill_model)
    broker.pos.update({s: {"qty": int(q) if float(q).is_integer() else q, "avg_entry_price": m}
                       for s, (q, m) in led.held().items()})  # empty unless resumed
    om = OrderManager(broker, journal, clock)
    builder = builder or momentum_builder(strategy, pol, exposure_pct)
    run = DailyRun(strategy.name, led.book, led, [], [], {}, [], 0, [], [], broker, i0, i1, om=om,
                   cost_model=cost_model, fill_model=broker.fill_model)
    if daily_loss_pct is not None and not near:
        raise ValueError("daily_loss_pct reads the open: only for near-close orders")
    policy = ExecutionPolicy("near_close" if near else "close" if tif == "cls" else "open",
                             research_open=tif == "opg")
    at_close = ExecutionPolicy("near_close" if near else "close")
    stops = ProtectiveStops(om) if protect_atr else None
    recon = Reconciler(lambda: {"ledger_qty": led.pos,
                                "broker_positions": broker.positions(), "om": om, "ledger_cash": led.cash,
                                "ledger_cash0": float(equity0), "broker_cash": broker.cash,
                                "broker_cash0": float(equity0), "equity": led.equity}, om.journal)
    pending: dict[str, str] = {}
    part_sales: dict[str, Sequence[str]] = {}  # tonight's, for the next session only: judged anew every evening
    # #363: the latest decision's fill session, its targets and the shares held when they were planned
    last_plan: tuple[int, list[tuple[str, int, str]], dict[str, float]] | None = None
    ended_before: dict[str, str] = {}  # #1910: how the plan's buys ended in sessions played before this call
    if resume is not None:
        pending, part_sales = dict(resume.pending), dict(resume.part_sales)
        if resume.plan is not None and resume.plan.session in data._row:
            last_plan = (data.index_of(resume.plan.session), list(resume.plan.targets), dict(resume.plan.base))
            ended_before = dict(resume.plan.ended)

    def ended_since(upto: str, held_: Mapping[str, float]) -> dict[str, str]:
        now_ = ended_buys(om, strategy.name, str(data.dates[last_plan[0]]), upto, base=last_plan[2], held=held_)
        return {**ended_before, **now_, **{s: w for s, w in ended_before.items() if w == "sold"}}

    exits_on: dict[int, list[int]] = {}
    for j, sessions in data.exits.items():
        for s in sessions:
            exits_on.setdefault(int(s), []).append(j)

    def decide(k: int) -> None:
        """After the close of session k: the strategy's target list for session k + 1."""
        clock.set(_at(data.day(k), AFTER_CLOSE))
        tl = decide_after_close(strategy, data, k, data.day(k + 1), {s: q for s, (q, _) in led.held().items()},
                                led.lots(), led.past() if getattr(strategy, "rebuy_wait", None) is not None else None)
        if tl is not None:
            run.targets[k + 1] = tl
        whole, part = split_exits(strategy, price_exits(strategy, data, k, led.lots()), led.lots())
        pending.update(whole)  # the owner's own exits
        part_sales.clear()
        part_sales.update(part)

    def send(i: int, targets: list[Target], pol_: ExecutionPolicy) -> None:
        """The target loop, in the plan's order (the venue fills a print in the order the orders arrived)."""
        held_now = {(strategy.name, s): q for s, (q, _) in led.held().items()}
        # audit 4, S-1: the live path's cash budget, the same function (one decision core). This venue keeps the
        # run's own cash book and makes Amendment 3's cut itself, at the print (`SimBroker(cash_at="fill")` above):
        # the budget leaves every buy whole for it, so research is the written rule and the harness's, unchanged.
        presend = budget_presend(om, str(data.dates[i]), cash=lambda: float(led.cash), floor=0.0,
                                 price=lambda sym, side: None, venue_cuts_at_print=True)
        res = reconcile_targets(om, pol_, targets, held_now, now=clock(), session=str(data.dates[i]),
                                reconciler=recon, stops=stops, sells_first=False, presend=presend)
        for (_, sym), _side, why in res.withheld:
            run.rejected.append((i, sym, why[:120]))
        for r in res.sent:
            if r.state is St.REJECTED:
                run.rejected.append((i, r.symbol, (r.reason or "")[:120]))
            else:
                sent[r.coid] = (r.purpose, r.symbol, r.meta.get("why"))
        for (_, sym), why in res.skipped:
            run.rejected.append((i, sym, why[:120]))

    name = strategy.name
    if resume is None:
        decide(i0 - 1)
    elif resume.target is not None:
        run.targets[i0] = resume.target
    for i in range(i0, i1 + 1):
        d = data.day(i)
        # -- before the open: corporate actions of the session
        clock.set(_at(d, CORP_ACTIONS))
        for s in list(led.pos):
            j = data.col(s)
            dv = float(data.div[i, j]) if data.div is not None else 0.0
            if math.isfinite(dv) and dv > 0:
                broker.cash += led.pos[s] * dv  # the venue credits the dividend too (Alpaca: DIV activity)
                led.apply("dividend", {"symbol": s, "ex_date": str(d), "per_share": dv, "i": i})
            r = data.split_at(i, j)
            if r != 1.0:
                if stops is not None:  # protective orders are cancelled before a split and re-created after it
                    stops.before_split(s)
                    om.sync()
                _venue_actions(broker, s, split=r)
                q, last = led.held()[s]
                exact = q * r
                frac = exact - math.floor(exact + 1e-9)
                px = last / r  # the fraction of a share is paid in cash (Alpaca), at the previous close / ratio
                led.apply("split", {"symbol": s, "ex_date": str(d), "ratio": r, "i": i, "price": px})
                if (name, s) in run.stops:
                    run.stops[(name, s)] = round(run.stops[(name, s)] / r, 2)
                if stops is not None:  # re-protected at once, before the open: no session without a stop
                    stops.after_split(s)
                    protect_sleeves(stops, name, {s: led.pos.get(s, 0.0)}, run.stops, clock(), str(d), only={s})
                if frac > 1e-9:
                    broker.pos[s]["qty"] = int(math.floor(float(broker.pos[s]["qty"]) + 1e-9))
                    broker.cash += frac * px
                    run.fills.append({"i": i, "symbol": s, "side": "sell", "qty": frac, "px": px, "fees": 0.0,
                                      "reason": "cash_in_lieu"})
                    if not broker.pos[s]["qty"]:
                        broker.pos.pop(s)
        # -- 09:00 (cls, opg) or after the opening print at 15:50 (near-close): size the target list, send the
        # difference as closing-auction, opening or near-close orders
        if near:
            broker.advance(_at(d, OPEN_BAR))
            clock.set(_at(d, NEAR_CLOSE))
        else:
            clock.set(_at(d, SEND))
        sent: dict[str, tuple[str, str, object]] = {}
        eq = led.equity
        tl = run.targets.get(i)
        held = led.held()
        pending = {s: r for s, r in pending.items() if s in held}
        forced = {data.symbols[j] for j in exits_on.get(i, ()) if data.symbols[j] in held}
        targets: list[Target] = []
        if recon.check("startup" if i == i0 else "session_start").diffs:  # the ledger and the venue disagree:
            run.refused.append((i, recon.last.summary()["diffs"]))  # the target loop refuses buys, sales go out
        now_held = {s: q for s, (q, _) in held.items()}
        most = getattr(strategy, "orders", None)
        plan, planned = plan_session(builder, tl, name, held, pending, data, i, eq, led.cash, forced)
        planned = with_parts(name, planned, part_sales, now_held, forced)
        if plan is not None:  # what `orders` leaves out is dropped; what a pause stops stays due
            planned = at_most(planned, now_held, most)
        targets += planned
        if plan is None and carry and last_plan is not None and last_plan[0] < i:
            sold = {t.symbol for t in planned}
            ended = ended_since(str(data.dates[i]), now_held)
            more, _ = carry_targets(strategy, name, last_plan[1], now_held, data, last_plan[0], i - 1, ended)
            more = [t for t in more if t.symbol not in sold and t.symbol not in forced and t.symbol not in part_sales]
            out = {t.symbol for t in planned if t.shares == 0} | forced
            full = carry_room(builder, more, held, eq, led.cash, data, i - 1, out)  # as the live path (audit 8 F2)
            more = [t for t in more if t.symbol not in full]
            more = at_most([*planned, *more], now_held, most)[len(planned):]
            targets += more
            run.carried += [(i, t.symbol, t.shares) for t in more]
        if plan is not None:
            last_plan = (i, [(t.symbol, int(t.shares), t.purpose) for t in planned],
                         {s: float(q) for s, (q, _) in held.items()})
            ended_before = {}
            run.skipped += plan.skipped
            run.guards += [(i, s, why) for s, why in plan.guarded.items()]
            run.basis_gaps += [(i, s) for s in plan.basis_gaps]
            run.orders += [(i, "sell", s, r) for s, r in plan.sell.items()]
            run.orders += [(i, "resize", s, t) for s, t in plan.resize] + [(i, "buy", s, t) for s, t in plan.buy]
            pending = {}
        if has_pause(strategy) and paused(strategy, led.past(), d) is not None:
            targets = [t for t in targets if t.shares <= now_held.get(t.symbol, 0.0)]
        if not buys:
            targets = [t for t in targets if t.shares <= now_held.get(t.symbol, 0.0)]
        if daily_loss_pct is not None and held:
            opened = led.cash + sum(q * (float(o) if math.isfinite(o := data.raw_o[i, data.col(s)]) else mark)
                                    for s, (q, mark) in held.items())
            if opened <= eq * (1 - daily_loss_pct / 100):  # as Engine: the equity against the day's start equity
                run.loss_stops.append(i)
                targets = [t for t in targets if t.shares <= held.get(t.symbol, (0.0, 0.0))[0]]
        send(i, targets, policy)
        sold = {t.symbol for t in targets if t.shares == 0}
        send(i, [Target(name, s, 0, "split_dispute", {"why": "split_dispute"}) for s in forced if s not in sold],
             at_close)  # at the close, always
        # -- the session: opening print (already traded for near-close orders), closing print
        if not near:
            broker.advance(_at(d, OPEN_BAR))
        if at1550:  # #454: the near-close orders trade at the 15:50 bar
            broker.advance(_at(d, NEAR_CLOSE))
        clock.set(_at(d, CLOSE_BAR))
        broker.advance(_at(d, CLOSE_BAR))
        # -- after the close: book the fills, terminal closes, marks
        clock.set(_at(d, AFTER_CLOSE))
        filled: set[str] = set()
        for f in om.sync():  # the venue's fills, from its account activities, each booked once
            r = om.get(f.coid)
            if r.purpose == "stop":  # a protective stop fired: a sale like any other, at the stop's fill
                sent.setdefault(f.coid, ("sell", f.symbol, "protective_stop"))
            kind, s, why = sent.get(f.coid, ("sell", f.symbol, "sell"))
            j = data.col(s)
            qty, px = f.qty, f.px
            at = "close" if r.tif == "cls" or (near and (r.type, r.tif) == ("market", "day")) else "open"
            mid = float(data.raw_c[i, j] if at == "close" else data.raw_o[i, j])
            if at1550 and (r.type, r.tif) == ("market", "day") and r.purpose != "stop":
                p5 = float(data.raw_1550[i, j])  # #454: the 15:50 bar's price (the close where there was none)
                at, mid = "continuous", (p5 if math.isfinite(p5) and p5 > 0 else float(data.raw_c[i, j]))
            if cost_model == "v2" and r.purpose == "stop" and r.stop is not None:
                # #578: a protective stop's no-cost price is its level, unless the open gapped through it (then
                # the open); its venue is v2's continuous or open one, as SimBroker priced it. Under v1 the split
                # stays as it always was (every earlier run unchanged)
                level, o_ = float(r.stop), float(data.raw_o[i, j])
                gapped = o_ <= level if f.side == "sell" else o_ >= level
                at, mid = ("open", o_) if gapped else ("continuous", level)
            ref = float(data.px[i - 1, j]) / data.split_at(i, j)
            reason = why if kind != "resize" else "resize"
            led.apply("fill", {"i": i, "session": str(d), "symbol": s, "side": f.side, "qty": qty, "px": px,
                               "mid": mid, "fees": f.fees, "reason": reason, "at": at, "equity": eq, "ref": ref,
                               "coid": f.coid, **({"purpose": kind} if kind in PART_SALES else {})})
            run.fills.append({"i": i, "symbol": s, "side": f.side, "qty": qty, "px": px, "fees": f.fees,
                              "reason": reason})
            filled.add(f.coid)
            if stops is not None and f.side == "buy" and (name, s) not in run.stops:
                run.stops[(name, s)] = round(ref - protect_atr * float(data.atr20[i - 1, j]) / data.split_at(i, j),
                                             2)
            if kind in ("buy", CARRY):
                run.opened.append((i, j, qty * ref / eq))
            elif kind == "resize" and s in led.pos:
                run.resized.append((i, j, led.pos[s] * ref / eq))
        for coid, (kind, s, why) in sent.items():
            if coid not in filled and kind in ("sell", "split_dispute") and s in led.pos:
                pending[s] = why  # a sale without a bar waits for the next session that has one
        for s in list(led.pos):
            j = data.col(s)
            term = data.terminal.get(j)
            if term is not None and term[0] == i and math.isfinite(data.raw_c[i, j]):
                px = max(float(data.raw_c[i, j]) * (1.0 + term[1]), 0.0)  # bars stop: closed at the terminal return
                _venue_actions(broker, s, delist=True)
                broker.cash += led.pos[s] * px
                run.fills.append({"i": i, "symbol": s, "side": "sell", "qty": led.pos[s], "px": px, "fees": 0.0,
                                  "reason": "delisted"})
                led.apply("fill", {"i": i, "session": str(d), "symbol": s, "side": "sell", "qty": led.pos[s],
                                   "px": px, "mid": px, "fees": 0.0, "reason": "delisted", "at": "close"})
                pending.pop(s, None)
        led.mark(i, str(d), {s: float(data.raw_c[i, data.col(s)]) for s in led.pos})
        if stops is not None:  # every position keeps a protective GTC stop at the venue, in whole shares
            run.stops = {k: v for k, v in run.stops.items() if k[1] in led.pos}
            stops.suspended.clear()
            protect_sleeves(stops, name, led.pos, run.stops, clock(), str(d))
        run.cash_gap = max(run.cash_gap, abs(broker.cash - led.cash))  # the venue's cash book against the ledger
        if on_session:
            on_session(i)
        if i < i1:
            decide(i)
    if keep_open:  # #1910: the open book goes on in the next call
        now_held = {s: float(q) for s, (q, _) in led.held().items()}
        plan_ = None if last_plan is None else DayPlan(data.day(last_plan[0]), tuple(last_plan[1]), now_held,
                                                       ended_since(str(data.day(i1) + timedelta(days=1)), now_held))
        run.state = DayState(led.equity, led.cash, led.positions(), None, dict(pending), plan_,
                             past=led.past().trimmed())
        run.booked = led.entries[seeded:]
        led.book.equity = led.equity
        return run
    # -- end of data: what is still held is valued at its last mark less the modelled sale
    if led.pos:
        row = led.book.daily[-1]
        cost0, traded0 = led._day["cost"], led._day["traded"]
        for s, (q, last) in list(led.held().items()):
            j = data.col(s)
            vol = float(data.v_last[i1, j]) if math.isfinite(data.v_last[i1, j]) and data.v_last[i1, j] > 0 else 1.0
            px = (costs.price_at("sell", last, q, s, data.day(i1), vol) if cost_model == "v2"
                  else costs.price("sell", last, q, data.sigma_at(i1, j), vol))
            fees = costs.fees("sell", q, px)
            run.fills.append({"i": i1, "symbol": s, "side": "sell", "qty": q, "px": px, "fees": fees,
                              "reason": "end_of_data"})
            led.apply("fill", {"i": i1, "session": str(data.day(i1)), "symbol": s, "side": "sell", "qty": q,
                               "px": px, "mid": last, "fees": fees, "reason": "end_of_data", "at": "close"})
        led.equity = led.cash
        row.update(end=led.equity, pnl=led.equity - row["start"], positions=0, exposure=0.0,
                   trades=row["trades"] + led._day["exits"], cost=row["cost"] + led._day["cost"] - cost0,
                   traded=row["traded"] + led._day["traded"] - traded0)
    led.book.equity = led.equity
    return run


def sessions_window(data: DailyData, start, end) -> tuple[int, int]:
    """(i0, i1): the first session on or after `start` (at least 1) and the last on or before `end`."""
    i0 = max(int(np.searchsorted(data.dates, np.datetime64(start, "D"), side="left")), 1)
    i1 = int(np.searchsorted(data.dates, np.datetime64(end, "D"), side="right")) - 1
    return i0, i1


def daily_returns(book: Book) -> np.ndarray:
    return np.array([r["pnl"] / r["start"] for r in book.daily], dtype=float)


__all__: Sequence[str] = ("DailyData", "DailyView", "Plan", "momentum_limits", "momentum_builder", "builder_sizing",
                          "decide_after_close", "plan_session", "RunLedger", "Book", "Trade", "DailyRun", "DayPosition",
                          "DayPlan", "DayState", "run_daily",
                          "sessions_window", "daily_returns")
