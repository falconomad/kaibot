"""The momentum core of decision 15 as engine strategies (issue #161, story S94): `trend_momentum` (rule 1, Clenow's
"Stocks on the Move") and `mom_12_1_band` (rule 2, banded 12-1 momentum, with and without the index filter).

Frozen exactly as docs/prereg/trend_momentum.md and docs/prereg/mom_12_1_band.md (with Amendments 1 to 3) say;
nothing here is tuned. The research harness (replay/, the momentum core of #127) implements the same rules; the parity
test (tests/unit/test_engine_momentum.py) proves both give the same targets, order by order.

These are multi-day strategies (`Holding.MULTI_DAY`). The research path runs them through `engine/daily.py`
(`python -m kaibot.engine.research --strategy trend_momentum`). On the live paper path `trend_momentum` runs as the
stakeholder's EXPERIMENT (decision 15 section 11, 13 Nov 2026; decisions 22 and 23): it failed Gate B, trades paper
only, through the multi-day book loop (`engine/live_daily.py`, `config/profiles.yaml` `multi_day.rules`, with
KAIBOT_MULTIDAY=on). `mom_12_1_band` stays off. They are not in `registry.STRATEGIES` (the intraday levels' list),
so no level's strategy list switches them on; `multi_day.rules` does.

Two things the rule does by its pre-registration that an owner should know (audit 4 S-3, #1207):
- it has no exit between its weekly decisions and no stop at the broker ("No fixed stop", section 2); the book's
  end line (27% at Hunter) is a trigger the engine checks, and a one-day crash can go past it;
- after a day on which a stock moves more than 15%, the stock is "not buyable" until that move leaves the 90-return
  window (up to 90 sessions). After a market-wide crash that can be most of the universe; the target list says so in
  `features["not_buyable"]` with the sessions until each clears.

What a strategy does here, and what it does not:
- asked once per session after the close (`Event.AFTER_CLOSE`), it reads the daily bars up to that close through
  `ctx.view` (point-in-time: row `ctx.view.k` is the last row it can see) and, on its decision day, returns a
  `TargetList`: the names to keep, the ranked names it would buy (best first), and why each held name is sold;
- it never sizes and never sends an order. Share counts come from the portfolio builder (`risk/portfolio.py`,
  its ranked fill configured per rule by `engine/daily.momentum_builder`, #168), orders from the daily runner,
  fills from `SimBroker`.

Signals are on split-adjusted closes without dividends (pre-registrations, choice 1; Amendment 2: the daily store's
official close for `--universe pit`). A missing close carries the last one for at most 5 sessions.
"""

from __future__ import annotations

import dataclasses
import math
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import numpy as np
import pandas as pd

from kaibot.risk.portfolio import SCORE_LOW, SCORE_TOP, score_weights
from kaibot.strategies.base import Event, Holding, Mode, TargetList, When

# ---- frozen settings (the pre-registrations, section 2) ----
SMA_STOCK, SMA_MARKET = 100, 200  # the stock's trend average; SPY's market filter
MOVE_WINDOW, MOVE_MAX = 90, 0.15  # no 15% one-day move in the last 90 returns
ANNUAL_SESSIONS = 250  # the published annualisation of the regression slope
SKIP = 21  # a month is 21 sessions; 12-1 skips the latest month
DECISION_WEEKDAY = 2  # Wednesday (Monday = 0)
RESIZE_BUFFER = 0.10  # no resize trade within 10% of the target


@dataclass
class DailyContext:
    """What a multi-day strategy sees after the close of `session`: the daily bars up to that close (`view`), the
    session its orders fill on (`fill_session`), and its own book (`held`: symbol -> shares). Reads only."""

    event: Event
    session: date  # the close the decision reads (T)
    fill_session: date  # the session its orders fill on (T + 1)
    view: Any  # engine.daily.DailyView, rows <= view.k only
    held: dict[str, float] = field(default_factory=dict)
    opened: dict[str, object] = field(default_factory=dict)  # symbol -> the session of its first buy, where known
    waiting: frozenset[str] = frozenset()  # sold too short a time ago to be bought again (`rebuy_wait`)


def held_sessions(data, k: int, opened: object) -> int | None:
    """Sessions between the first buy and row k of the daily data (0: bought at that close); None when unknown."""
    if opened is None:
        return None
    return max(0, k - int(np.searchsorted(data.dates, np.datetime64(str(opened)[:10]))))


# ---------------------------------------------------------------- calendar


def week_number(d: date) -> int:
    """Monday-based weeks since 1970 (prereg choice 8: resize weeks are the even ones)."""
    days = (np.datetime64(d, "D") - np.datetime64("1970-01-01", "D")).astype(int)
    return int((days + 3) // 7)


def is_weekly_decision(prev: date, fill: date, weekday: int = DECISION_WEEKDAY) -> bool:
    """`fill` is the first session of its week that falls on `weekday` or later (that day itself when it trades;
    Monday = 0). The default is every pre-registered rule's Wednesday; #1392 (decision 25): a user rule card names
    its own day, and a holiday moves it to the next session of the same week (none left that week: no decision)."""
    late = fill.weekday() >= weekday
    return late and not (prev.weekday() >= weekday and week_number(prev) == week_number(fill))


def is_monthly_decision(prev: date, fill: date) -> bool:
    """`fill` is the first session of its month."""
    return (fill.year, fill.month) != (prev.year, prev.month)


CADENCES = ("weekly", "two_weeks", "monthly", "quarterly")  # a Custom profile's choices (#1909, one builder)


def is_cadence_decision(cadence: str, prev: date, fill: date, weekday: int = DECISION_WEEKDAY) -> bool:
    """`two_weeks`: the weekly day in even weeks (the weeks the rules resize in). `quarterly`: the first session of
    January, April, July and October. The weekday counts for the two weekly ones only."""
    if cadence == "monthly":
        return is_monthly_decision(prev, fill)
    if cadence == "quarterly":
        return is_monthly_decision(prev, fill) and fill.month % 3 == 1
    return is_weekly_decision(prev, fill, weekday) and (cadence != "two_weeks" or week_number(fill) % 2 == 0)


# ---------------------------------------------------------------- signals at one row (reads rows <= k)


def regression_score(c: np.ndarray) -> np.ndarray:
    """Annualised slope of the least-squares line through the window's log closes (rows = sessions, oldest
    first), times its R-squared; NaN when a close is missing or the price did not move."""
    n = c.shape[0]
    with np.errstate(invalid="ignore", divide="ignore"):
        y = np.log(c)
    w = np.lib.stride_tricks.sliding_window_view(y, n, axis=0)  # (1, symbols, n): the harness's arithmetic
    x = np.arange(n) - (n - 1) / 2
    sxx = float((x * x).sum())
    mean = w.mean(axis=-1)
    sxy = np.einsum("tsn,n->ts", w, x)
    syy = np.einsum("tsn,tsn->ts", w, w) - n * mean * mean
    with np.errstate(invalid="ignore", divide="ignore", over="ignore"):
        slope = sxy / sxx
        r2 = np.where(syy > 1e-12, sxy * sxy / (sxx * syy), np.nan)
        return ((np.exp(slope * ANNUAL_SESSIONS) - 1) * np.clip(r2, 0.0, 1.0))[0]


def momentum_score(c: np.ndarray, ok: np.ndarray, lookbacks: tuple[int, ...]) -> np.ndarray:
    """Average cross-sectional percentile rank of the returns from each lookback to 21 sessions ago, among the
    names that pass the universe filter and have every return (`c`: the last max(lookbacks) + 1 closes)."""
    last = c.shape[0] - 1
    rets = [c[last - SKIP] / c[last - n] - 1 for n in lookbacks]
    have = ok & np.all([np.isfinite(r) for r in rets], axis=0)
    ranks = [pd.DataFrame(np.where(have, r, np.nan)[None, :]).rank(axis=1, pct=True).to_numpy()[0] for r in rets]
    return np.mean(ranks, axis=0)


def below_average(c: np.ndarray, n: int = SMA_STOCK) -> np.ndarray:
    """The last close is below its n-session simple average, 100 in every registered rule (True also when there are
    not n closes)."""
    w = c[-n:]
    avg = w.mean(axis=0) if w.shape[0] == n else np.full(c.shape[1], np.nan)
    with np.errstate(invalid="ignore"):
        return ~(c[-1] >= avg)


def big_move(c: np.ndarray) -> np.ndarray:
    """A one-day close-to-close move above 15% (absolute) among the last 90 returns (`c`: the last 91 closes)."""
    with np.errstate(invalid="ignore", divide="ignore"):
        r = np.abs(c[1:] / c[:-1] - 1)[-MOVE_WINDOW:]
        m = np.where(np.isfinite(r).any(axis=0), np.nanmax(np.where(np.isfinite(r), r, -np.inf), axis=0), np.nan)
        return m > MOVE_MAX


def clears_in(c: np.ndarray) -> np.ndarray:
    """Sessions until the last one-day move above 15% leaves the 90-return window, per column (`c`: the last 91
    closes); 0 where there is none. Reporting only (#1207): the rule's own test is `big_move`."""
    with np.errstate(invalid="ignore", divide="ignore"):
        r = np.abs(c[1:] / c[:-1] - 1)[-MOVE_WINDOW:]
        hit = np.isfinite(r) & (r > MOVE_MAX)
    n = hit.shape[0]
    last = np.where(hit.any(axis=0), n - 1 - np.argmax(hit[::-1], axis=0), -1)
    return np.where(last >= 0, last + 1 + (MOVE_WINDOW - n), 0).astype(int)


def market_on(spy: np.ndarray, n: int = SMA_MARKET) -> bool:
    """SPY's last close above its n-session simple average, 200 in every registered rule; a missing average is "off"
    (choice 12 / 10)."""
    w = spy[-n:]
    if w.shape[0] < n or not np.isfinite(w).all():
        return False
    return bool(spy[-1] > w.mean())


MARKET_ACTIONS = ("stop_buying", "hold_half", "sell_all")
YEAR = 252  # the high the market's fall is measured from
STEP = 5  # "come back slowly": three steps of this many sessions


def market_weak(strategy, v) -> bool:
    """No new buys at row k: the one test of the decision, the carry-over and "sell everything". A rule without the
    owner's market settings: its market filter alone (SPY not above its 200-day average)."""
    test = getattr(strategy, "market_weak", None)
    if test is not None:
        return test(v)
    return bool(getattr(strategy, "market_filter", False)) and not market_on(v.close(SMA_MARKET)[:, v.spy])


def ranking(score: np.ndarray, ok: np.ndarray) -> np.ndarray:
    """Columns of the ranked universe, best first; ties keep the column (universe file) order."""
    js = np.flatnonzero(np.isfinite(score) & ok)
    return js[np.argsort(-score[js], kind="stable")]


# ---------------------------------------------------------------- the two rules


@dataclass(frozen=True)
class _Momentum:
    """Shared shape of both rules. Fields are the frozen settings; a neighbour (prereg section 3) is
    `dataclasses.replace(rule, name=..., <setting>=...)`."""

    name: str
    max_names: int
    enter_top: float
    exit_top: float = 0.20
    market_filter: bool = True
    atr_risk: float = 0.001  # read by the sizing rule: shares = equity x atr_risk / ATR(20)
    mode: Mode = Mode.SHADOW  # the strategy-mode field of the intraday path; the multi-day loop ignores it
    holding: Holding = Holding.MULTI_DAY
    schedule: tuple[When, ...] = (When(Event.AFTER_CLOSE),)
    owner_filters: bool = False
    room: bool = False
    # M38 B5 (#1909): a Custom profile's own settings; the defaults are the registered rules, unchanged
    cadence: str | None = None  # one of CADENCES: when it decides (None: the rule's own day)
    trend_exit: bool = True  # False: a held name is sold only when it leaves the top band (never bought broken)
    # the single rule builder (docs/prereg/addenda/price_exits.md), all off in every registered rule; read on each close
    stop_loss: float | None = None  # sold after a close this share below the average price paid
    stop_swings: float | None = None  # sold after a close this many normal days' ranges below it
    break_even: float | None = None  # once a close was this share above it: sold after a close at or below it
    trailing_stop: float | None = None  # sold after a close this share below the highest close since the buy
    take_profit: float | None = None  # sold after a close this share above the average price paid
    max_hold: int | None = None  # sold at the close of the session this many after the first buy
    min_hold: int | None = None  # its rank does not sell it before this many sessions; every other exit still does
    trend_days: int = SMA_STOCK  # the average of the trend exit
    # the owner's market settings (docs/prereg/addenda/market_weak.md); the defaults are the market filter above
    market_days: int = SMA_MARKET  # the market filter's average
    market_fall: float | None = None  # also weak: SPY this share below its highest close of 252 sessions
    market_wait: int = 1  # weak only after this many weak closes in a row
    market_action: str = "stop_buying"  # one of MARKET_ACTIONS
    market_steps: bool = False  # after a weak spell the free places fill in three steps of five sessions
    # the owner's sizes (docs/prereg/addenda/position_sizes.md), read by engine/daily.sized
    size_by: str = "swings"  # one of risk/portfolio.SIZES
    resize_off: float | None = None  # at every decision, a holding this share off its size is resized (None: as before)
    max_traded: float | None = None  # one buy at most this percent of the stock's 20-day average traded value
    weekday: int = DECISION_WEEKDAY  # with a weekly cadence: the session its orders go out (Monday = 0)
    new_names: int | None = None  # at most this many stocks it does not hold yet in one decision (None: no such cap)
    # part sales and limits on new buys (docs/prereg/addenda/sell_parts_limits.md; read by engine/owner_limits.py)
    rebuy_wait: int | None = None  # a stock sold out is not bought for this many sessions
    stop_part: str = "all"  # all | half: what the first stop of a holding sells
    profit_part: str = "all"  # all | half | third: what take profit sells, once
    week_loss: float | None = None  # no buys for the rest of the week once the pot lost this share in it
    month_loss: float | None = None  # the same for the month
    losing_sales: int | None = None  # no buys for five sessions after this many losing sales in a row
    orders: int | None = None  # at most this many orders in one session's plan (sales always go out)

    rule = ""  # trend_momentum | mom_12_1_band: the pre-registration this version belongs to

    def with_params(self, **kw) -> _Momentum:
        return dataclasses.replace(self, **kw)

    # -- what the engine reads

    def decision_day(self, prev: date, fill: date) -> bool:
        if self.cadence is not None:
            return is_cadence_decision(self.cadence, prev, fill, self.weekday)
        return self.own_day(prev, fill)

    def own_day(self, prev: date, fill: date) -> bool:  # pragma: no cover - each rule overrides
        raise NotImplementedError

    def on_event(self, ctx: DailyContext) -> TargetList | None:
        if ctx.event is not Event.AFTER_CLOSE or not self.decision_day(ctx.session, ctx.fill_session):
            return None
        v = ctx.view
        score, ok, sell_if = self.signals(v)
        order = ranking(score, ok)
        n = len(order)
        keep_top = set(order[:math.ceil(self.exit_top * n)].tolist())
        col = v.col
        sell: dict[str, str] = {}
        kept: set[str] = set()  # out of the top, and kept by the shortest holding time
        for sym in ctx.held:
            j = col(sym)
            reason = sell_if(j) if self.trend_exit else None
            if reason is None and j not in keep_top:
                # out of the top band, or no longer in the ranked universe (choice 6 / 4). The shortest holding time
                # also keeps a stock its signal has no score for today; one that left the universe is sold
                n_held = held_sessions(v.d, v.k, ctx.opened.get(sym)) if self.min_hold is not None and ok[j] else None
                young = n_held is not None and n_held + 1 < self.min_hold  # its sale would fill one session later
                reason = None if young else "rank"
                if young:
                    kept.add(sym)
            if reason is not None:
                sell[sym] = reason
        keep = [s for s in ctx.held if s not in sell]
        buy: list[str] = []
        # the owner's own checks (own_rule only): the buy band is the top of the stocks that pass; a holding is judged
        # by its place among all of them, never sold because a check for buying no longer holds
        fit = self.buyable(v)
        best = order if fit is None else order[fit[order]]
        weak = self.market_weak(v)
        step = self.market_step(v) if self.market_steps and not weak else 3
        if not weak:
            for j in best[:math.ceil(self.enter_top * len(best))].tolist():
                sym = v.symbols[j]
                if sym in ctx.held or sym in ctx.waiting or sell_if(j) is not None:
                    continue  # already held (a holding being sold is not bought back the same day), or not buyable
                buy.append(sym)
        buy = buy[:self.new_names]
        if step < 3:  # a third of the free places, then half of what is left, then all
            buy = buy[:math.ceil(max(0, self.max_names - len(keep)) / (4 - step))]
        halves = self.market_action == "hold_half"
        size = 1.0 if not halves else 0.5 if weak else {1: 2 / 3, 2: 5 / 6, 3: 1.0}[step]
        weights = {**{s: size for s in keep}, **{s: 1.0 for s in buy}}  # held names first, then the buys best first
        if self.size_by == "score":  # the book it is about to have, best place first; weights below stay bounded
            place = {v.symbols[int(j)]: n for n, j in enumerate(order)}
            book = [*keep, *buy[:max(0, self.max_names - len(keep))]]
            parts = score_weights(sorted(book, key=lambda s: place.get(s, len(place))))
            weights = {s: w * parts.get(s, SCORE_LOW / SCORE_TOP) for s, w in weights.items()}
        resize = self.resize_week(ctx.fill_session) or halves or self.resize_off is not None
        not_buyable = self.not_buyable(v, best, ctx.held, sell_if)
        return TargetList(self.name, ctx.fill_session, weights,
                          sizing="atr_risk" if self.size_by == "swings" else self.size_by,
                          resize=resize,
                          reasons=tuple(f"sell {s}: {r}" for s, r in sell.items()),
                          features={"keep": keep, "buy": buy, "sell": sell, "ranked": n,
                                    "max_names": self.max_names, "atr_risk": self.atr_risk,
                                    "resize": resize,
                                    "sell_when": self.sell_when(v, order, ctx.held, str(ctx.session), kept),
                                    "not_buyable": not_buyable,
                                    **({"risk_off": True} if weak else {}),  # R50-WEB-1: why `buy` is empty
                                    **({} if fit is None else {"passed_checks": len(best)}),
                                    **({"market_weak": True, "market_action": self.market_action}
                                       if weak and self.market_action != "stop_buying" else {}),
                                    **({"market_step": step} if step < 3 else {})})

    def market_weak(self, v) -> bool:
        return self._weak_at(v.close(max(self.market_days, YEAR) + self.market_wait)[:, v.spy], 0)

    def _weak_at(self, spy: np.ndarray, back: int) -> bool:
        """Weak at the close `back` sessions before the last of `spy`: every one of the `market_wait` closes up to it
        is below the average (with the market filter on) or fallen from the year's high (with that on). A missing
        value is weak, as in the market filter."""
        for i in range(back, back + self.market_wait):
            c = spy[:len(spy) - i]
            low = self.market_filter and not market_on(c, self.market_days)
            if not low and self.market_fall is not None:
                w = c[-YEAR:]
                low = not (np.isfinite(w).all() and len(w) and w[-1] > w.max() * (1 - self.market_fall))
            if not low:
                return False
        return True

    def market_step(self, v) -> int:
        """1, 2 or 3: within 5, within 10, or more than 10 sessions after the last weak close."""
        spy = v.close(max(self.market_days, YEAR) + self.market_wait + 2 * STEP)[:, v.spy]
        back = next((i for i in range(1, 2 * STEP + 1) if self._weak_at(spy, i)), None)
        return 3 if back is None else 1 if back <= STEP else 2

    def buyable(self, v) -> np.ndarray | None:
        """A mask of the stocks that may be bought at all, or None: every ranked one (each registered rule)."""
        return None

    def not_buyable(self, v, order: np.ndarray, held, sell_if) -> dict[str, dict]:
        """#1207, reporting only: the names of the entry band the rule may not buy at this decision, and why ("gap":
        a one-day move above 15% in the window, with the sessions until it clears; "trend": below the 100-day
        average). Read from the same arrays the decision used; nothing here decides anything."""
        top = [int(j) for j in order[:math.ceil(self.enter_top * len(order))].tolist()]
        out: dict[str, dict] = {}
        blocked = [(v.symbols[j], j, sell_if(j)) for j in top if v.symbols[j] not in held]
        blocked = [(s, j, why) for s, j, why in blocked if why is not None]
        if not blocked:
            return out
        wait = clears_in(v.close(MOVE_WINDOW + 1)) if any(why == "gap" for *_, why in blocked) else None
        for sym, j, why in blocked:
            out[sym] = {"why": why, "clears_in_sessions": int(wait[j]) if why == "gap" else None}
        return out

    def sell_when(self, v, order: np.ndarray, held, as_of: str, kept=()) -> dict[str, list[dict]]:
        """#229, reporting only: each held name's readings of the rule's sell conditions at this decision (the
        dashboard's "Sells when"). Read from the same arrays the decision used; nothing here decides anything.
        `kept`: out of the top, and not sold before the shortest holding time is over (R54-WEB-1): not "met"."""
        n = len(order)
        cutoff = math.ceil(self.exit_top * n)
        place = {int(j): k + 1 for k, j in enumerate(order.tolist())}
        out: dict[str, list[dict]] = {}
        for sym in held:
            j = v.col(sym)
            rank = place.get(j)
            out[sym] = [{"code": "rank", "reading": rank, "threshold": cutoff, "of": n,
                         "met": (rank is None or rank > cutoff) and sym not in kept, "as_of": as_of,
                         **({"min_hold": self.min_hold} if sym in kept else {})},
                        *(self.readings(v, j, as_of) if self.trend_exit else [])]
        return out

    def readings(self, v, j: int, as_of: str) -> list[dict]:
        """The rule's other sell conditions for column j (none for a rank-only rule)."""
        return []

    def resize_week(self, fill: date) -> bool:
        return False

    def signals(self, v):  # pragma: no cover - each rule overrides
        raise NotImplementedError

    # exits are part of the target list (a held name missing from it is sold); there is no stop to manage
    def on_fill(self, fill: float, risk_ps: float) -> tuple[float, float | None]:
        return fill - risk_ps, None

    def manage(self, ctx, pos):
        return None

    def close_out(self, ctx, pos):
        return None


@dataclass(frozen=True)
class TrendMomentum(_Momentum):
    """Rule 1 (docs/prereg/trend_momentum.md): weekly; rank by the annualised 90-session exponential regression
    slope x R-squared; a name below its 100-day average or with a >15% day in the window is not buyable and is
    sold; buys only while SPY is above its 200-day average; sold when out of the top 20%; resized every second
    week. At most 30 names."""

    name: str = "trend_momentum"
    max_names: int = 30
    enter_top: float = 0.20
    reg_window: int = 90
    resize: bool = True
    rule = "trend_momentum"

    @property
    def warmup(self) -> int:
        return max(self.reg_window, self.trend_days, MOVE_WINDOW + 1, SMA_MARKET)

    def own_day(self, prev: date, fill: date) -> bool:
        return is_weekly_decision(prev, fill)

    def resize_week(self, fill: date) -> bool:
        return self.resize and week_number(fill) % 2 == 0

    def signals(self, v):
        c = v.close(max(self.reg_window, self.trend_days, MOVE_WINDOW + 1))
        score = regression_score(c[-self.reg_window:])
        below, gap = below_average(c, self.trend_days), big_move(c[-(MOVE_WINDOW + 1):])
        ok = v.ok()

        def sell_if(j: int) -> str | None:
            return "gap" if gap[j] else "trend" if below[j] else None

        return score, ok, sell_if

    def readings(self, v, j: int, as_of: str) -> list[dict]:
        c = v.close(max(self.trend_days, MOVE_WINDOW + 1))[:, j]
        w = c[-self.trend_days:]
        avg = float(w.mean()) if w.shape[0] == self.trend_days else math.nan
        trend = (float(c[-1]) / avg - 1) * 100 if math.isfinite(avg) and avg > 0 else None
        with np.errstate(invalid="ignore", divide="ignore"):
            r = np.abs(c[1:] / c[:-1] - 1)[-MOVE_WINDOW:]
        r = r[np.isfinite(r)]
        move = float(r.max()) * 100 if len(r) else None
        below = bool(below_average(c[:, None], self.trend_days)[0])
        gap = bool(big_move(c[-(MOVE_WINDOW + 1):, None])[0])
        return [{"code": "trend", "reading_pct": None if trend is None else round(trend, 2), "threshold_pct": 0.0,
                 "window_days": self.trend_days, "met": below, "as_of": as_of},
                {"code": "gap", "reading_pct": None if move is None else round(move, 2),
                 "threshold_pct": round(MOVE_MAX * 100, 6), "window_days": MOVE_WINDOW, "met": gap, "as_of": as_of,
                 # #1207: how long the stock stays not buyable after the move (0 when there is none)
                 "clears_in_sessions": int(clears_in(c[-(MOVE_WINDOW + 1):, None])[0])}]


@dataclass(frozen=True)
class MomBand(_Momentum):
    """Rule 2 (docs/prereg/mom_12_1_band.md): monthly; score = average percentile rank of the t-6..t-2, t-9..t-2
    and t-12..t-2 returns; enter in the top 10%, up to 20 names; exit below the top 20%; sized once at entry.
    `mom_12_1_band` with the SPY 200-day filter for new buys, `mom_12_1_band_nofilter` without it."""

    name: str = "mom_12_1_band"
    max_names: int = 20
    enter_top: float = 0.10
    lookbacks: tuple[int, ...] = (126, 189, 252)
    rule = "mom_12_1_band"

    @property
    def warmup(self) -> int:
        return max(self.lookbacks) + SKIP

    def own_day(self, prev: date, fill: date) -> bool:
        return is_monthly_decision(prev, fill)

    def signals(self, v):
        ok = v.ok()
        score = momentum_score(v.close(max(self.lookbacks) + 1), ok, self.lookbacks)
        return score, ok, lambda j: None


VERSIONS: dict[str, _Momentum] = {
    "trend_momentum": TrendMomentum(),
    "mom_12_1_band": MomBand(),
    "mom_12_1_band_nofilter": MomBand(name="mom_12_1_band_nofilter", market_filter=False),
}
# At most five per rule, declared in the pre-registrations (section 3). A plateau check, not a menu.
NEIGHBOURS: dict[str, dict[str, dict]] = {
    "trend_momentum": {"reg60": {"reg_window": 60}, "reg125": {"reg_window": 125}, "exit30": {"exit_top": 0.30},
                       "nofilter": {"market_filter": False}, "risk15": {"atr_risk": 0.0015}},
    "mom_12_1_band": {"only12": {"lookbacks": (252,)}, "only6": {"lookbacks": (126,)}, "exit30": {"exit_top": 0.30},
                      "names10": {"max_names": 10}, "risk15": {"atr_risk": 0.0015}},
}


def neighbours(version: str) -> list[_Momentum]:
    base = VERSIONS[version]
    return [base.with_params(name=f"{version}~{n}", **kw) for n, kw in NEIGHBOURS[base.rule].items()]
