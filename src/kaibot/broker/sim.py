"""SimBroker: the simulated venue behind the `Broker` protocol (decision 15, section 3; issue #115).

Promoted from tests/fakes.FakeBroker. Orders fill on stored 1-minute bars by the replay's rules (replay/sim.py),
priced by the cost model (broker/shadow_costs.py), and every submission is checked against Alpaca's real order
rules, so an order the paper account would refuse is refused in simulation too.

Fill rules. One `advance(t)` trades the bar that starts at `t`:
- a market order fills at the open of the first bar that starts at or after the minute it was submitted in:
  "decide at the close of minute m, fill at the open of m + 1". Buys pay, sells give up, half the modelled
  spread plus impact;
- a limit order fills at its limit once a bar trades THROUGH it by a cent (no price improvement, no cost);
- a stop is elected when a bar touches it and is then a market order: a sell stop fills at
  min(stop, bar open), so a stop that is gapped through fills at the open, less market costs;
- bracket and OTO legs are `held` until the entry is COMPLETELY filled; from that bar on they work, and the stop
  is checked before the target (the stop wins a tie);
- `opg` orders fill at the session's first print and `cls` orders at its last, at half a spread;
- with `near_close` (the daily venue, issue #333), a DAY market order submitted at or after that ET time is a
  closing-print order too: it fills at the session's last print exactly as a `cls` order (same price, same cost
  model, same cash check). Daily bars have no price between 15:50 and the close but the close;
- a minute without trades is the session's last close carried forward with zero volume (as
  replay.data.from_frame); before a symbol's first print of the session nothing fills. #1687 (T6-6): a plain market
  order does not fill on such a carried minute (no print, no trade); it fills at the next minute that trades;
- `near_close` applies only to an order submitted inside its own session: a DAY market order sent after the close
  is queued for the next open, as Alpaca does (#1687, T6-6 item 1).

Alpaca's rules, checked when an order is submitted (docs/research/engine_v3/notes_engine_architecture.md):
- `opg` orders are accepted only from 19:00 to 09:28 ET, `cls` orders are rejected from 15:50 to 19:00 ET;
- fractional orders are day orders only; bracket and OTO orders are day or GTC only;
- a sell needs shares that no other working sell order holds (Kaibot never shorts);
- with a cash book, a buy needs the cash;
and as time passes: day orders (and day legs) expire at the session's close, GTC orders and legs are cancelled
90 days after creation at 16:15 ET.

Fill model (issue #1249, audit 4 R-10; research only, default off): `fill_model=FillModel(...)` gives an order worked
at a print (`opg`, `cls` or near-close) or a plain market order in the session (engine audit E1: the judged 15:50
fill) a fill share drawn once per order and session: in full with `p_full`, in part with `p_part`
(a uniform share, whole shares; the rest expires at the close as an unfilled day order of the paper venue does) and
otherwise not at all. `slip_bp` moves every modelled market, stop and print price against the order on top of the
cost model; a limit still fills at its limit. The draw is a hash of the seed and the order (symbol, session, client
order id, side), so a replay with the same seed gives the same book. A scripted fill (`script.fills`) wins over it.

Deterministic: time comes from the injected clock, prices from the bars, ids from a counter; no randomness.
`script` lets a test make the venue reject, time out, fill in parts, sit on an order or report a fill twice;
`down` cuts the network (every call raises BrokerError 0). `replace_new_id` makes `replace` behave as Alpaca's
PATCH does (the old order becomes `replaced`, a new order id works on); `replaced_leg` says where a replaced
bracket leg is listed then, under its parent ("nested") or as an order of its own ("detached"): which one Alpaca
does is the open question of issue #11, so the order manager is tested against both (#118).
"""

from __future__ import annotations

import bisect
import hashlib
import itertools
import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from kaibot.broker import payloads
from kaibot.broker.protocol import (
    ORDER_CLASSES,
    ORDER_TYPES,
    SIDES,
    TIMES_IN_FORCE,
    BrokerBase,
    BrokerError,
    OrderRequest,
    unknown_activity_types,
)
from kaibot.broker.shadow_costs import buy_px, half_spread, sell_fees, sell_px
from kaibot.replay.history import Bar, BarHistory

NY = ZoneInfo("America/New_York")
WORKING = ("new", "accepted", "pending_new", "partially_filled")
REGULAR_HOURS = ("09:30", "16:00")
OPG_FROM, OPG_UNTIL = time(19, 0), time(9, 28)  # accepted from 19:00 until 09:28 ET
CLS_UNTIL, CLS_FROM = time(15, 50), time(19, 0)  # rejected from 15:50 until 19:00 ET
GTC_DAYS, GTC_CANCEL_AT = 90, time(16, 15)
THROUGH = 0.01  # a limit fills only when the bar trades through it by a cent


@dataclass(frozen=True)
class ShadowCosts:
    """Cost model v1, applied to simulated fills exactly as replay/sim.py applies it."""

    def market(self, side: str, price: float, qty: float, sigma_1m: float, vol_1m: float) -> float:
        return (buy_px if side == "buy" else sell_px)(price, qty, sigma_1m, vol_1m)

    def auction(self, side: str, price: float) -> float:
        """Opening and closing prints: half the modelled spread, no impact (as replay/spy_momentum.py)."""
        return price + half_spread(price) if side == "buy" else price - half_spread(price)

    def fees(self, side: str, qty: float, price: float) -> float:
        return sell_fees(qty, price) if side == "sell" else 0.0


COSTS_V1 = ShadowCosts()


@dataclass(frozen=True)
class AuctionCostsV2(ShadowCosts):
    """Cost model v2 (`broker/costs_v2.CostV2`) at the daily venue's prints (issue #559; Product, 22 Nov 2026:
    gate v3's final verdicts use cost model v2). Opt-in, as `AuctionImpactCosts` is: nothing that does not ask for
    it changes.

    A fill at the closing print pays v2's "close" venue (one full half-spread of the stock's ADV bucket and half the
    continuous impact), one at the opening print its "open" venue (twice the midday half-spread), and a market or
    stop order in the session its "continuous" venue. ADV is the 20-session average dollar volume of the session
    before the fill (`adv(symbol, day)`, point in time); unknown ADV pays v2's floor bucket. Fees are v2's 2026 SEC
    and FINRA TAF on sales. `mult` scales spread and impact (the 2x and 3x cost runs), never the fees."""

    sigma: Callable[[str, date], float] | None = None
    adv: Callable[[str, date], float] | None = None
    mult: float = 1.0
    model: Any = None  # a `costs_v2.CostV2` (default: v2 at its pre-declared parameters)

    name = "v2"

    def _m(self):
        from kaibot.broker.costs_v2 import CostV2

        return self.model if self.model is not None else CostV2()

    def _ctx(self, price: float, qty: float, symbol: str | None, day: date | None, vol: float, venue: str):
        from kaibot.broker.costs_v2 import FillCtx

        sig = self.sigma(symbol, day) if self.sigma is not None and symbol is not None and day is not None else 0.0
        adv = self.adv(symbol, day) if self.adv is not None and symbol is not None and day is not None else math.nan
        vol = float(vol) if math.isfinite(vol) and vol > 0 else 1.0
        return FillCtx(price, qty, sig if math.isfinite(sig) else 0.0, vol, adv if math.isfinite(adv) else math.nan,
                       venue, raw_mid=price, symbol=symbol)

    def _px(self, side: str, ctx) -> float:
        px = self._m().fill(side, ctx).price
        return px if self.mult == 1.0 else ctx.mid + (px - ctx.mid) * self.mult

    def market(self, side: str, price: float, qty: float, sigma_1m: float, vol_1m: float) -> float:
        from kaibot.broker.costs_v2 import FillCtx

        return self._px(side, FillCtx(price, qty, sigma_1m, vol_1m if vol_1m > 0 else 1.0, math.nan, "continuous",
                                      raw_mid=price))

    def market_at(self, side: str, price: float, qty: float, symbol: str, t: datetime, sigma_1m: float, vol: float,
                  gapped: bool = False) -> float:
        """A market or stop order in the session (QA on #572): v2's "continuous" venue at the stock's ADV bucket
        (the session before the fill); a stop gapped through at the open is an opening fill (v2's "open" venue)."""
        from kaibot.broker.costs_v2 import FillCtx

        day = t.astimezone(NY).date()
        adv = self.adv(symbol, day) if self.adv is not None else math.nan
        vol = float(vol) if math.isfinite(vol) and vol > 0 else 1.0
        return self._px(side, FillCtx(price, qty, sigma_1m if math.isfinite(sigma_1m) else 0.0, vol,
                                      adv if math.isfinite(adv) else math.nan, "open" if gapped else "continuous",
                                      raw_mid=price, symbol=symbol))

    def limit_fills(self, side: str, limit: float, low: float, high: float, key: str) -> bool:
        """v2's limit fill-probability haircut (QA on #572): through by a tick AND the deterministic draw for `key`."""
        return self._m().limit_fill(side, limit, low, high, key) is not None

    def auction_fill_at(self, side: str, price: float, qty: float, symbol: str, t: datetime, vol: float) -> float:
        et = t.astimezone(NY)
        venue = "open" if et.time() < time(12, 0) else "close"
        return self._px(side, self._ctx(price, qty, symbol, et.date(), vol, venue))

    def auction_fill(self, side: str, price: float, qty: float, symbol: str, day: date, vol: float) -> float:
        return self._px(side, self._ctx(price, qty, symbol, day, vol, "close"))

    def price_at(self, side: str, mid: float, qty: float, symbol: str, day: date, vol: float) -> float:
        """The closing print's price of a sale or buy (the runner's end-of-data valuation)."""
        return self._px(side, self._ctx(mid, qty, symbol, day, vol, "close"))

    def half_at(self, mid: float, symbol: str, day: date, venue: str) -> float:
        """$ per share of spread at this venue, scaled like the price (the ledger's split of a fill's cost)."""
        return self._m().half_spread(self._ctx(mid, 1.0, symbol, day, 1.0, venue)) * self.mult

    def fees(self, side: str, qty: float, price: float) -> float:
        return self._m().sell_fees(qty, price, raw_price=price) if side == "sell" else 0.0


@dataclass(frozen=True)
class AuctionImpactCosts(ShadowCosts):
    """Cost model v1 at the opening and closing prints as the momentum pre-registrations price a daily rule's fill
    (docs/prereg/trend_momentum.md section 4: half a spread a side PLUS the model's impact, `sim.buy_px` /
    `sim.sell_px`), with `mult` scaling spread and impact (2x / 3x cost runs; regulatory fees are not scaled).
    Issue #161. Opt-in: `COSTS_V1` keeps pricing the prints at half a spread, so every other run is unchanged.

    `sigma(symbol, day)`: the 1-minute volatility the impact term uses for a fill on `day` (the daily path gives
    the 20 split-adjusted daily returns before it, as the research harness does); the volume is the print's bar
    volume (the first or the last minute)."""

    sigma: Callable[[str, date], float] | None = None
    mult: float = 1.0

    def price(self, side: str, mid: float, qty: float, sigma: float, vol: float) -> float:
        px = (buy_px if side == "buy" else sell_px)(mid, qty, sigma, vol)
        return px if self.mult == 1.0 else mid + (px - mid) * self.mult

    def auction_fill(self, side: str, price: float, qty: float, symbol: str, day: date, vol: float) -> float:
        sig = self.sigma(symbol, day) if self.sigma is not None else 0.0
        vol = float(vol) if math.isfinite(vol) and vol > 0 else 1.0
        return self.price(side, price, qty, sig, vol)


def fill_key(symbol: str, session: str, coid: str, side: str) -> str:
    """The key of one order's fill draw (#1249): stable across runs (the client order id, not the venue's id)."""
    return f"{symbol}|{session}|{coid}|{side}"


def _uniform(key: str) -> float:
    return int.from_bytes(hashlib.blake2b(key.encode(), digest_size=8).digest(), "big") / 2**64


@dataclass(frozen=True)
class FillModel:
    """Research-only fill share and slippage for SimBroker (issue #1249, audit 4 R-10). The defaults are neutral:
    every order fills in full at the cost model's price, exactly as without a model. Any other value is a parameter
    change of the run that uses it: it needs its pre-registration amendment and logs a trial.

    `p_full`: chance a market order (at a print or in the session) fills in full; `p_part`: chance it fills in
    part (a uniform share of its quantity); otherwise it does not fill and expires at the close. `slip_bp`: basis points
    every modelled market, stop and print price moves against the order on top of the cost model. `seed`: the run's
    seed for the draws."""

    p_full: float = 1.0
    p_part: float = 0.0
    slip_bp: float = 0.0
    seed: int = 0

    def __post_init__(self) -> None:
        for k in ("p_full", "p_part", "slip_bp"):
            if not math.isfinite(getattr(self, k)):
                raise ValueError(f"FillModel.{k} must be finite")
        if not (0.0 <= self.p_full <= 1.0 and 0.0 <= self.p_part <= 1.0 and self.p_full + self.p_part <= 1.0 + 1e-12):
            raise ValueError("FillModel needs 0 <= p_full, p_part and p_full + p_part <= 1")
        if self.slip_bp < 0:
            raise ValueError("FillModel.slip_bp must be >= 0 (slippage is against the order)")

    @property
    def neutral(self) -> bool:
        return self.p_full >= 1.0 and self.slip_bp == 0.0

    def share(self, key: str) -> float:
        """The share of the order's quantity that fills: 1.0, a share in (0, 1), or 0.0."""
        u = _uniform(f"{self.seed}|{key}|state")
        if u < self.p_full:
            return 1.0
        if u < self.p_full + self.p_part:
            return _uniform(f"{self.seed}|{key}|part")
        return 0.0

    def expected_share(self) -> float:
        return self.p_full + self.p_part / 2

    def slip(self, side: str, px: float) -> float:
        if not self.slip_bp:
            return px
        return px * (1 + self.slip_bp / 1e4) if side == "buy" else px * (1 - self.slip_bp / 1e4)


def _part_qty(left: float, share: float) -> float:
    """The shares of `left` that a drawn share fills: whole shares for a whole order, else to 1e-9."""
    if share >= 1.0:
        return left
    x = left * share
    return float(math.floor(x + 1e-9)) if float(left).is_integer() else round(x, 9)


@dataclass
class _Plan:
    kind: str  # reject | timeout | fills | hold | duplicate
    symbol: str | None
    times: int = 1
    status: int = 403
    message: str = ""
    accepted: bool = True
    parts: list[float] = field(default_factory=list)
    bars: int | None = None


class Script:
    """What a test tells the venue to do with the next order (for `symbol`, or any symbol when None)."""

    def __init__(self):
        self._plans: list[_Plan] = []

    def reject(self, symbol: str | None = None, status: int = 403, message: str = "insufficient buying power",
               times: int = 1) -> None:
        """The next submission is refused with `status` (403 or 422) and nothing reaches the book."""
        self._plans.append(_Plan("reject", symbol, times, status=status, message=message))

    def timeout(self, symbol: str | None = None, accepted: bool = True, times: int = 1) -> None:
        """The next submission gets no answer (BrokerError status 0). With `accepted` the order IS at the venue,
        as Alpaca warns: "the order may have been sent to the market for execution"."""
        self._plans.append(_Plan("timeout", symbol, times, accepted=accepted))

    def fills(self, symbol: str | None, parts: list[float]) -> None:
        """The next market order fills in these share counts, one per bar; what is left over never fills."""
        self._plans.append(_Plan("fills", symbol, parts=list(parts)))

    def hold(self, symbol: str | None = None, bars: int | None = None) -> None:
        """The next order does not trade for `bars` bars (None: never), like a slow or halted venue."""
        self._plans.append(_Plan("hold", symbol, bars=bars))

    def duplicate(self, symbol: str | None = None) -> None:
        """Every fill of the next order is reported twice in the account activities (same activity id), as a
        replayed websocket or a repeated page would."""
        self._plans.append(_Plan("duplicate", symbol))

    def _take(self, symbol: str, kinds: tuple[str, ...]) -> _Plan | None:
        for p in self._plans:
            if p.kind in kinds and p.symbol in (None, symbol):
                p.times -= 1
                if p.times <= 0:
                    self._plans.remove(p)
                return p
        return None


@payloads.checked  # #545: the paper adapter's checks, so a test cannot pass a payload the live path refuses
class SimBroker(BrokerBase):
    name = "sim"
    strict_time = True  # bars trade once, in order, and never fill an order submitted after they began

    def __init__(self, bars: BarHistory, clock: Callable[[], datetime], *, costs: ShadowCosts | None = COSTS_V1,
                 cash: float | None = 100_000.0, calendar: Mapping[str, tuple[str, str]] | None = None,
                 cash_at: str = "submit", replace_new_id: bool = False, replaced_leg: str = "nested",
                 near_close: time | None = None, fill_model: FillModel | None = None):
        """`costs=None` fills at raw bar prices; `cash=None` keeps no cash book (the account then reports no
        buying power); `calendar` {date: (open, close)} in ET, by default every date with bars, 09:30-16:00.

        `cash_at`: when a buy must fit in the cash. "submit" (default): at submission, at the last close.
        "fill" (the daily path, #161 / Amendment 3 of the momentum pre-registrations): an opening or closing
        auction buy is checked at its print, after the print's earlier fills (sales first, as sent); a buy
        that does not fit is cut to the whole shares that fit at the print's price, re-priced for that quantity
        (the rest is cancelled), so the cash book never goes below zero. Every other buy is still checked at
        submission (review of #164).

        `near_close` (ET wall time, issue #333; None: off): a DAY market order submitted at or after it is worked as
        a closing-print order (see the module's fill rules), and with cash_at="fill" its buy is checked at the
        print. Scripted partial fills (`script.fills`) give such an order its first part at the print; the rest
        expires at the close, as Alpaca paper's random partial fills of a late order do.

        `fill_model` (#1249, research only; None: off): the fill share of orders worked at a print and the slippage
        of modelled prices (see `FillModel`). The neutral model changes nothing."""
        if cash_at not in ("submit", "fill"):
            raise ValueError("cash_at is submit or fill")
        if replaced_leg not in ("nested", "detached"):
            raise ValueError("replaced_leg is nested or detached")
        self.replace_new_id, self.replaced_leg = replace_new_id, replaced_leg
        # Alpaca's wash-trade rule: a new order is refused while an opposite-side market or stop order is open in
        # the symbol (#206). Off by default so every replay and research run is unchanged; the live daily path's
        # tests switch it on.
        self.wash_check = False
        # the paper account's shorting setting as Alpaca reports it (`account()`); None: not reported
        self.shorting_enabled: bool | None = None
        # #1146 (audit G3): the account's own state as Alpaca reports it; a test restricts the account with these
        self.account_status = "ACTIVE"
        self.trading_blocked = False
        self.account_blocked = False
        self.down = False  # a network cut: every call raises BrokerError(0) until it is False again
        self._unpriced: set[str] = set()  # #1595 R6-9: buys whose cash check waits for their first fill price
        self.calls: list[str] = []  # every write the venue received (submit / cancel / replace), for drills
        self._dup: set[str] = set()
        self._fill_ts: list[datetime] = []  # transaction time of each row of `fills`
        self._gone: dict[str, dict] = {}  # legs a nested replace took out of their parent's list
        self.cash_at = cash_at
        self.near_close = near_close
        self.fill_model = None if fill_model is None or fill_model.neutral else fill_model
        self.bars, self.clk = bars, clock
        self.costs = costs
        self.cash = cash
        self.orders: dict[str, dict] = {}  # entry / standalone orders by id; exit legs are nested under "legs"
        self.pos: dict[str, dict] = {}
        self.fills: list[dict] = []
        self.non_trade: list[dict] = []  # dividends and splits a test books on the account (Alpaca's shape)
        self.script = Script()
        self.ids = itertools.count(1)
        self._calendar = dict(calendar) if calendar is not None else None
        self._sessions: list[str] | None = None
        self._plans: dict[str, _Plan] = {}
        self._last_bar: datetime | None = None
        self._live: dict[str, dict] = {}
        self._seen = 0

    def _net(self) -> None:
        if self.down:
            raise BrokerError(0, "sim: network down")

    # ================= time =================
    def _days(self) -> list[str]:
        if self._sessions is None:
            self._sessions = sorted(self._calendar) if self._calendar is not None else self.bars.sessions()
        return self._sessions

    def _hours(self, day: str) -> tuple[str, str] | None:
        if self._calendar is not None:
            return self._calendar.get(day)
        days = self._days()
        i = bisect.bisect_left(days, day)
        return REGULAR_HOURS if i < len(days) and days[i] == day else None

    def session(self, day: str) -> tuple[datetime, datetime] | None:
        """(open, close) of a session as UTC datetimes; None when the market is closed that day."""
        h = self._hours(day)
        if h is None:
            return None
        d = date.fromisoformat(day)
        return tuple(datetime.combine(d, time.fromisoformat(x), NY).astimezone(UTC) for x in h)

    def calendar(self, day: str) -> dict | None:
        h = self._hours(day)
        return None if h is None else {"date": day, "open": h[0], "close": h[1]}

    def _next_session(self, now: datetime, still_open: bool) -> tuple[datetime, datetime] | None:
        """The first session that has not closed yet (`still_open`) or has not opened yet."""
        days = self._days()
        for day in days[bisect.bisect_left(days, str(now.astimezone(NY).date())):]:
            s = self.session(day)
            if s is not None and (now < s[1] if still_open else now < s[0]):
                return s
        return None

    def clock(self) -> dict:
        self._net()
        now = _utc(self.clk())
        self._expire(now)
        cur = self._next_session(now, still_open=True)
        is_open = cur is not None and cur[0] <= now
        nxt = self._next_session(now, still_open=False)
        if nxt is None:  # past the last stored session: the next weekday, so callers still get a time
            d = now.astimezone(NY).date() + timedelta(days=1)
            while d.weekday() >= 5:
                d += timedelta(days=1)
            nxt = (datetime.combine(d, time(9, 30), NY).astimezone(UTC),
                   datetime.combine(d, time(16), NY).astimezone(UTC))
        close = cur[1] if is_open else nxt[1]
        return {"timestamp": now.astimezone(NY).isoformat(), "is_open": bool(is_open),
                "next_open": nxt[0].astimezone(NY).isoformat(), "next_close": close.astimezone(NY).isoformat()}

    # ================= account =================
    def account(self) -> dict:
        self._net()
        if self.cash is None:
            return {**self._state(), **self._shorting()}
        now = _utc(self.clk())
        value = sum(float(p["qty"]) * (self.mark(s, now) or float(p["avg_entry_price"]))
                    for s, p in self.pos.items())
        return {**self._state(), "cash": str(self.cash), "equity": str(self.cash + value),
                "buying_power": str(max(self.cash, 0.0)), **self._shorting()}

    def mark(self, symbol: str, now: datetime) -> float | None:
        """The price a position is marked at: the last regular-session print before `now` (the session's own
        hours, an early close included). 23/5 (from 6 Dec 2026): the SIP's pre-market, after-hours and overnight
        prints never mark the account, so its value between two sessions is the last session's close."""
        closes = None if self._calendar is None else {d: h[1] for d, h in self._calendar.items() if h}
        return self.bars.last_regular_close(symbol, now, closes)

    def _state(self) -> dict:
        return {"status": self.account_status, "trading_blocked": self.trading_blocked,
                "account_blocked": self.account_blocked}

    def _shorting(self) -> dict:
        return {} if self.shorting_enabled is None else {"shorting_enabled": self.shorting_enabled}

    def positions(self) -> dict[str, dict]:
        self._net()
        return dict(self.pos)

    # ================= corporate actions a test applies (#266; Alpaca applies them before the open)
    def spin_off(self, parent: str, new: str, *, ratio: float, basis_share: float, day: str,
                 price: float | None = None) -> None:
        """`ratio` new shares per parent share, whole shares credited (the fraction paid in cash at `price`);
        `basis_share` of the parent's cost basis moves to the new shares. A SPIN activity (the older guide: SSO)
        names the new symbol."""
        p = self.pos.get(parent)
        if p is None:
            return
        qty, avg = float(p["qty"]), float(p["avg_entry_price"])
        exact = qty * ratio
        whole = math.floor(exact + 1e-9)
        moved = qty * avg * basis_share
        p["avg_entry_price"] = avg * (1.0 - basis_share)
        p["cost_basis"] = str(qty * avg * (1.0 - basis_share))  # Alpaca's field, as a spin-off sets it
        if whole >= 1:
            self.pos[new] = {"qty": _num(whole), "avg_entry_price": moved / whole, "cost_basis": str(moved)}
        if price is not None and exact - whole > 1e-9 and self.cash is not None:
            self.cash += (exact - whole) * price
        self.non_trade.append({"activity_type": "SPIN", "id": f"{day}::sso{len(self.non_trade) + 1}", "date": day,
                               "symbol": new, "qty": str(_num(whole))})

    def cash_merger(self, symbol: str, *, price: float, day: str) -> None:
        """Alpaca's cash merger (its documented MA rows): the position is removed (an MA row with the negative
        quantity, no cash) and the cash is posted (an MA row with quantity 0 and the net amount)."""
        p = self.pos.pop(symbol, None)
        if p is None:
            return
        qty = float(p["qty"])
        if self.cash is not None:
            self.cash += qty * price
        n = len(self.non_trade)
        self.non_trade.append({"activity_type": "MA", "id": f"{day}::ma{n + 1}", "date": day, "symbol": symbol,
                               "qty": str(-qty), "net_amount": "0"})
        self.non_trade.append({"activity_type": "MA", "id": f"{day}::ma{n + 2}", "date": day, "symbol": symbol,
                               "qty": "0", "net_amount": str(qty * price)})

    def post_fee(self, amount: float, *, day: str, sub_type: str = "TAF") -> None:
        """#238: a fee Alpaca charges apart from the fill (its regulatory fees, e.g. TAF, SEC, CAT): the cash is
        taken and a FEE activity posted, as Alpaca paper does the evening after the trades (seen on 18 Nov 2026:
        `{"activity_type": "FEE", "activity_sub_type": "CAT", "net_amount": "-0.01", ...}`)."""
        if self.cash is not None:
            self.cash -= amount
        n = len(self.non_trade)
        self.non_trade.append({"activity_type": "FEE", "activity_sub_type": sub_type, "id": f"{day}::fee{n + 1}",
                               "date": day, "created_at": f"{day}T23:59:00Z", "net_amount": f"{-amount:.2f}",
                               "status": "executed", "currency": "USD"})

    def symbol_change(self, old: str, new: str, *, day: str) -> None:
        """Alpaca updates the asset's symbol: the position is renamed (an SC activity names the new symbol)."""
        if old not in self.pos:
            return
        self.pos[new] = self.pos.pop(old)
        self.non_trade.append({"activity_type": "NC", "id": f"{day}::sc{len(self.non_trade) + 1}", "date": day,
                               "symbol": new, "qty": self.pos[new]["qty"]})

    def asset(self, symbol: str) -> dict | None:
        """S68: the simulator has no listing data, so every custom ticker is unknown and refused (fail closed)."""
        return None

    def activities(self, after: datetime | None = None, types: tuple[str, ...] = ("FILL",)) -> list[dict]:
        """Fills, plus the non-trade activities a test puts in `non_trade` (dividends, splits) of the types asked.
        A type outside Alpaca's request enum is refused with 422, as Alpaca refuses it (#392)."""
        self._net()
        bad = unknown_activity_types(types)
        if bad:
            raise BrokerError(422, f'{{"code":40010001,"message":"invalid activity type: {",".join(bad)}"}}')
        # fills are booked in time order: start after `after` (unless a test wrote rows into `fills` itself)
        if after is not None and "FILL" in types and len(self._fill_ts) == len(self.fills):
            k = bisect.bisect_right(self._fill_ts, _utc(after))
            rows = self.fills[k:] + [a for a in self.non_trade if a.get("activity_type") in types]
        else:
            rows = (list(self.fills) if "FILL" in types else []) + [
                a for a in self.non_trade if a.get("activity_type") in types]
        if after is None:
            return rows
        def when(f: dict) -> datetime:
            t = datetime.fromisoformat(f.get("transaction_time") or f["date"])
            return t if t.tzinfo else t.replace(tzinfo=UTC)

        return [f for f in rows if when(f) > after]

    # ================= orders: reads =================
    def open_orders(self) -> list[dict]:
        self._net()
        self._expire(_utc(self.clk()))
        return [o for o in self.orders.values() if o["status"] in WORKING]

    def order(self, order_id: str) -> dict:
        self._net()
        self._expire(_utc(self.clk()))
        o = self.orders.get(order_id)
        if o is None:
            _, o = self._leg(order_id)
        if o is None:
            o = self._gone.get(order_id)
        if o is None:
            raise BrokerError(404, f"order not found: {order_id}")
        return o

    def order_by_client_id(self, coid: str) -> dict | None:
        self._net()
        return next((o for o in self.orders.values() if o.get("client_order_id") == coid), None)

    def _leg(self, leg_id: str) -> tuple[dict | None, dict | None]:
        for o in self.orders.values():
            for leg in o.get("legs") or []:
                if leg["id"] == leg_id:
                    return o, leg
        return None, None

    # ================= orders: writes =================
    def submit(self, order: OrderRequest) -> dict:
        self._net()
        self.calls.append(f"submit {order.client_order_id}")
        now = _utc(self.clk())
        self._expire(now)
        plan = self.script._take(order.symbol, ("reject", "timeout"))
        if plan is not None and plan.kind == "reject":
            raise BrokerError(plan.status, plan.message)
        if order.client_order_id:
            existing = self.order_by_client_id(order.client_order_id)
            if existing is not None:
                return self._duplicate(existing, order)
        self.check(order, now)
        # #1595 R6-9: a buy the cash book could not price at submission (no print of the symbol yet) is checked
        # against the cash at its first fill instead (`_fill`), never taken unchecked
        unpriced = self._cash_checked_at_submit(order, now) and self._cash_price(order, now) is None
        if plan is not None and plan.kind == "timeout":
            if plan.accepted:
                o = self._place(order, now)
                if unpriced:
                    self._unpriced.add(o["id"])
            raise BrokerError(0, f"sim: no answer to the order for {order.symbol}")
        o = self._place(order, now)
        if unpriced:
            self._unpriced.add(o["id"])
        return o

    def _duplicate(self, existing: dict, order: OrderRequest) -> dict:
        """Alpaca refuses a reused client_order_id (422) and the paper adapter then returns the order that is
        already there. The simulator does the same in one step."""
        return existing

    def check(self, r: OrderRequest, now: datetime) -> None:
        """Alpaca's submission rules. Raises BrokerError (422 invalid, 403 not enough shares or cash)."""
        if self.trading_blocked or self.account_blocked:  # #1595 R6-9: reported AND enforced, as the venue does
            raise BrokerError(403, "account is not allowed to trade (trading_blocked / account_blocked)")
        if r.side not in SIDES or r.type not in ORDER_TYPES or r.time_in_force not in TIMES_IN_FORCE \
                or r.order_class not in ORDER_CLASSES:
            raise BrokerError(422, f"invalid order: {r}")
        if r.type == "stop_limit" or r.order_class == "oco" or r.time_in_force in ("ioc", "fok"):
            raise BrokerError(422, "sim: stop-limit, OCO, IOC and FOK orders are not modelled")
        if not (r.qty > 0 and math.isfinite(r.qty)):
            raise BrokerError(422, "qty must be > 0")
        if (r.type == "limit") != (r.limit_price is not None) or (r.type == "stop") != (r.stop_price is not None):
            raise BrokerError(422, f"{r.type} order with the wrong price fields")
        t = now.astimezone(NY).time()
        if r.time_in_force == "opg" and OPG_UNTIL <= t < OPG_FROM:
            raise BrokerError(422, "opg orders must be submitted after 7:00pm and before 9:28am")
        if r.time_in_force == "cls" and CLS_UNTIL <= t < CLS_FROM:
            raise BrokerError(422, "cls orders must be submitted before 3:50pm or after 7:00pm")
        if r.fractional and r.time_in_force != "day":
            raise BrokerError(422, "fractional orders must be DAY orders")
        legs = (r.take_profit is not None, r.stop_loss is not None)
        if r.order_class == "simple" and any(legs):
            raise BrokerError(422, "take_profit / stop_loss need order_class bracket or oto")
        if r.order_class != "simple":
            if r.time_in_force not in ("day", "gtc"):
                raise BrokerError(422, "bracket orders must be DAY or GTC")
            if r.order_class == "bracket" and not all(legs) or r.order_class == "oto" and sum(legs) != 1:
                raise BrokerError(422, f"{r.order_class} order with the wrong legs")
        if self.wash_check:
            other = self._opposite(r.symbol, r.side, r.type, r.limit_price)
            if other is not None:  # Alpaca: "potential wash trade detected. use complex orders" (#206, QA-Ops)
                raise BrokerError(403, f"potential wash trade detected. use complex orders (opposite {other['type']} "
                                       f"order {other['id']} in {r.symbol})")
        if r.side == "sell":
            free = self._free_shares(r.symbol)
            if r.qty > free + 1e-9:
                raise BrokerError(403, f"insufficient qty available for order (requested: {r.qty:g}, "
                                       f"available: {free:g})")
        elif self._cash_checked_at_submit(r, now):
            px = self._cash_price(r, now)
            if px is not None and r.qty * px > self.cash + 1e-9:
                raise BrokerError(403, "insufficient buying power")

    def _cash_checked_at_submit(self, r: OrderRequest, now: datetime) -> bool:
        return r.side == "buy" and self.cash is not None and (self.cash_at == "submit" or not (
            r.time_in_force in ("cls", "opg") or self._near(r.type, r.time_in_force, now)))

    def _cash_price(self, r: OrderRequest, now: datetime) -> float | None:
        return r.limit_price or r.stop_price or self.bars.last_close(r.symbol, now)

    def _opposite(self, symbol: str, side: str, kind: str = "market", limit: float | None = None) -> dict | None:
        """An open order (or armed leg) of the other side in `symbol` that the new one could trade against: Alpaca
        refuses the new order then (wash-trade protection). An existing market or stop order always counts; an
        existing limit order counts against a new market or stop order (#211), and against a new limit order whose
        price reaches it (a buy at or above the sell's limit, a sell at or below the buy's)."""
        for o in self._live_orders():
            if o["symbol"] != symbol:
                continue
            for x in [o, *(o.get("legs") or [])]:
                live = x["status"] in WORKING if x is o else x["status"] == "new"
                if not live or x.get("side", o["side"]) == side:
                    continue
                t = x.get("type")
                if t in ("market", "stop"):
                    return x
                if t == "limit":
                    if kind != "limit" or limit is None:
                        return x
                    theirs = float(x.get("limit_price") or 0)
                    if (side == "buy" and limit >= theirs) or (side == "sell" and limit <= theirs):
                        return x
        return None

    def _near(self, kind: str, tif: str | None, submitted: datetime) -> bool:
        """A DAY market order the daily venue works at the closing print (`near_close`, issue #333). #1687 (T6-6,
        item 1): only an order submitted inside its own session; one sent after the close is a plain DAY market
        order, which Alpaca queues for the next open."""
        if self.near_close is None or kind != "market" or tif != "day" \
                or submitted.astimezone(NY).time() < self.near_close:
            return False
        sess = self.session(str(submitted.astimezone(NY).date()))
        return sess is not None and sess[0] <= submitted < sess[1]

    def _free_shares(self, symbol: str) -> float:
        """Shares of the position that no working sell order or leg holds."""
        held = 0.0
        for o in self._live_orders():
            if o["symbol"] != symbol:
                continue
            if o["side"] == "sell" and o["status"] in WORKING:
                held += float(o["qty"]) - float(o.get("filled_qty") or 0)
            if o["side"] == "buy" and any(x["status"] == "new" for x in o.get("legs") or []):
                held += float(o.get("filled_qty") or o["qty"])
        p = self.pos.get(symbol)
        return max((float(p["qty"]) if p else 0.0) - held, 0.0)

    def _place(self, r: OrderRequest, now: datetime) -> dict:
        oid = f"o{next(self.ids)}"
        legs = []
        if r.stop_loss is not None:
            legs.append({"id": f"{oid}s", "type": "stop", "stop_price": f"{r.stop_loss:.2f}", "status": "held"})
        if r.take_profit is not None:
            legs.append({"id": f"{oid}t", "type": "limit", "limit_price": f"{r.take_profit:.2f}", "status": "held"})
        for leg in legs:
            leg.update(symbol=r.symbol, side="sell" if r.side == "buy" else "buy", qty=r.qty)
        o = {"id": oid, "client_order_id": r.client_order_id, "symbol": r.symbol, "qty": r.qty, "side": r.side,
             "type": r.type, "status": "new", "legs": legs, "time_in_force": r.time_in_force,
             "order_class": r.order_class, "filled_qty": 0, "filled_avg_price": None, "filled_at": None,
             "created_at": now.isoformat(), "submitted_at": now.isoformat(),
             "expires_at": _iso(self._expiry(r.time_in_force, now))}
        if r.limit_price is not None:
            o["limit_price"] = f"{r.limit_price:.2f}"
        if r.stop_price is not None:
            o["stop_price"] = f"{r.stop_price:.2f}"
        plan = self.script._take(r.symbol, ("fills", "hold"))
        if plan is not None:
            self._plans[oid] = plan
        if self.script._take(r.symbol, ("duplicate",)) is not None:
            self._dup.add(oid)
        self.orders[oid] = o
        return o

    def _expiry(self, tif: str, now: datetime) -> datetime | None:
        if tif == "gtc":
            d = now.astimezone(NY).date() + timedelta(days=GTC_DAYS)
            return datetime.combine(d, GTC_CANCEL_AT, NY).astimezone(UTC)
        s = self._next_session(now, still_open=True)  # day, opg, cls: good for the session it can trade in
        return None if s is None else s[1]

    def replace(self, order_id: str, *, stop_price: float | None = None, limit_price: float | None = None,
                qty: float | None = None, client_order_id: str | None = None) -> dict:
        """Change a working order's or leg's price (and an order's quantity). By default in place, keeping the id.
        `client_order_id` (issue #197): the order works under it from now on (in place too); one the account
        already used is refused (422), as Alpaca does. Without it a new order gets `sim-<id>`, as Alpaca
        generates one.
        With `replace_new_id` as Alpaca's PATCH does: the old order turns `replaced` (`replaced_by` names the new
        one) and a new order with a new id and a new client order id works on (`replaces` names the old one); a
        replaced bracket leg is then listed under its parent (`replaced_leg="nested"`) or as an order of its own
        (`"detached"`, still cancelled when its sibling fills, and cancelling it when the stop fills)."""
        self._net()
        self.calls.append(f"replace {order_id}")
        self._expire(_utc(self.clk()))
        parent = None
        o = self.orders.get(order_id)
        if o is None:
            parent, o = self._leg(order_id)
        if o is None:
            raise BrokerError(404, f"order not found: {order_id}")
        if o["status"] not in (*WORKING, "held"):
            raise BrokerError(422, f"order is not open: {order_id} is {o['status']}")
        if qty is not None:
            done = float(o.get("filled_qty") or 0)
            if parent is not None or not (float(qty).is_integer() and qty > done):
                raise BrokerError(422, f"qty {qty:g} cannot replace {order_id}")
            if o["side"] == "sell" and qty - float(o["qty"]) > self._free_shares(o["symbol"]) + 1e-9:
                raise BrokerError(403, "insufficient qty available for order")
        if client_order_id and self.order_by_client_id(client_order_id) is not None:
            raise BrokerError(422, "client_order_id must be unique")
        if not self.replace_new_id:
            _reprice(o, stop_price, limit_price, qty)
            if client_order_id:
                o["client_order_id"] = client_order_id
            return o
        now = _utc(self.clk())
        nid = f"o{next(self.ids)}"
        if parent is None:
            if float(o.get("filled_qty") or 0):
                raise BrokerError(422, "sim: replacing a partly filled order is not modelled")
            new = {**o, "id": nid, "client_order_id": client_order_id or f"sim-{nid}", "replaces": o["id"],
                   "status": "new", "created_at": now.isoformat(), "submitted_at": now.isoformat(),
                   "expires_at": _iso(self._expiry(o["time_in_force"], now)),
                   "legs": [dict(x) for x in o.get("legs") or []]}
            _reprice(new, stop_price, limit_price, qty)
            o.update(status="replaced", replaced_by=nid)
            if o["id"] in self._plans:
                self._plans[nid] = self._plans.pop(o["id"])
            self.orders[nid] = new
            return new
        if o["status"] != "new":
            raise BrokerError(422, "sim: replacing a leg that is not armed is not modelled")
        new = {**o, "id": nid, "replaces": o["id"], "status": "new"}
        if client_order_id:
            new["client_order_id"] = client_order_id
        _reprice(new, stop_price, limit_price, None)
        o.update(status="replaced", replaced_by=nid)
        if self.replaced_leg == "nested":
            parent["legs"] = [new if x is o else x for x in parent["legs"]]
            self._gone[o["id"]] = o
        else:  # an order of its own: Alpaca's answer to issue #11 may be this
            new.update(client_order_id=client_order_id or f"sim-{nid}", time_in_force="gtc", order_class="simple",
                       legs=[], filled_qty=0, filled_avg_price=None, filled_at=None, parent_id=parent["id"],
                       created_at=now.isoformat(), submitted_at=now.isoformat(),
                       expires_at=_iso(self._expiry("gtc", now)))
            self.orders[nid] = new
        return new

    def cancel(self, order_id: str) -> None:
        self._net()
        self.calls.append(f"cancel {order_id}")
        o = self.orders.get(order_id)
        if o is not None:
            if o["status"] in WORKING:  # also drops the exit legs: they only arm on a complete fill
                self._end(o, "canceled")
            return
        parent, leg = self._leg(order_id)
        if leg is None or leg["status"] not in ("new", "held"):
            return  # unknown or already gone: not an error, as with the paper adapter
        leg["status"] = "canceled"
        if parent.get("order_class", "bracket") == "bracket":  # cancelling one bracket leg cancels the other
            for other in parent["legs"]:
                if other["status"] in ("new", "held"):
                    other["status"] = "canceled"

    def close_position(self, symbol: str) -> dict | None:
        """Cancel the symbol's open orders and legs, then sell the whole position at market (a day order).
        #1595 R6-9: like every other write it fails while the network is down (`down`), is written to `calls` and
        takes the script's next reject or timeout for the symbol (a timeout with `accepted`: the sale is placed and
        its answer lost)."""
        self._net()
        self.calls.append(f"close_position {symbol}")
        plan = self.script._take(symbol, ("reject", "timeout"))
        if plan is not None and plan.kind == "reject":
            raise BrokerError(plan.status, plan.message)
        if symbol not in self.pos:
            if plan is not None:
                raise BrokerError(0, f"sim: no answer to the close of {symbol}")
            return None
        for o in list(self.orders.values()):
            if o["symbol"] != symbol:
                continue
            if o["status"] in WORKING:
                self._end(o, "canceled")
            for leg in o.get("legs") or []:
                if leg["status"] in ("new", "held"):
                    leg["status"] = "canceled"
        o = self._place(OrderRequest(symbol, "sell", self.pos[symbol]["qty"], "market", "day"), _utc(self.clk()))
        if plan is not None:  # a timeout: the sale is at the venue, its answer is lost
            raise BrokerError(0, f"sim: no answer to the close of {symbol}")
        return o

    # ================= the venue trades one bar =================
    def advance(self, t) -> None:
        """Trade the bar that starts at `t`. Bars are processed once and in order: an earlier or repeated `t`
        is ignored, so nothing ever fills in the past."""
        t = _utc(t)
        if self.strict_time:
            if self._last_bar is not None and t <= self._last_bar:
                return
            self._last_bar = t
        self._expire(t)
        day = str(t.astimezone(NY).date())
        sess = self.session(day)
        open_utc = sess[0] if sess else datetime.combine(t.astimezone(NY).date(), time(9, 30), NY).astimezone(UTC)
        for o in self._live_orders():
            real = self.bars.bar(o["symbol"], t)
            bar = real if real is not None else self.bars.bar_or_carried(o["symbol"], t, open_utc)
            if bar is None:
                continue
            if o["status"] in WORKING and (not self.strict_time or _minute(o.get("submitted_at"), t) <= t):
                self._carried = real is None  # #1687 (T6-6): read by `_work` (subclasses keep its signature)
                self._work(o, bar, t, sess)
            if o["status"] == "filled":
                self._work_legs(o, bar, t)

    def _live_orders(self) -> list[dict]:
        """Orders that can still trade: working entries and filled entries with a working or held leg."""
        if not self.strict_time or self._seen != len(self.orders):  # tests put raw orders straight into `orders`
            self._live = {k: o for k, o in self.orders.items() if _alive(o)}
            self._seen = len(self.orders)
        else:
            self._live = {k: o for k, o in self._live.items() if _alive(o)}
        return list(self._live.values())

    _carried = False  # the bar `_work` is given is the last close carried forward (no print in the minute)

    def _work(self, o: dict, bar: Bar, t: datetime, sess) -> None:
        """#1687 (T6-6 item 2): on a carried minute (`_carried`: no print of the symbol, the last close carried
        forward) a plain market order waits for a real print (a stock that is not trading does not fill)."""
        plan = self._plans.get(o["id"])
        if plan is not None and plan.kind == "hold":
            if plan.bars is None:
                return
            plan.bars -= 1
            if plan.bars >= 0:
                return
            del self._plans[o["id"]]
            plan = None
        side, left = o["side"], float(o["qty"]) - float(o.get("filled_qty") or 0)
        tif = o.get("time_in_force")
        near = self._near(o["type"], tif, _minute(o.get("submitted_at"), t))
        if tif in ("cls", "opg") or near:
            closing = tif == "cls" or near
            at = None if sess is None else sess[1] - timedelta(minutes=1) if closing else sess[0]
            if at is not None and t == at:
                price = bar.c if closing else bar.o
                part = None
                if near and plan is not None and plan.kind == "fills":  # scripted: one part, the rest expires
                    part = min(plan.parts.pop(0), left) if plan.parts else 0.0
                    if part <= 0:
                        return
                    left = part
                elif plan is None and self.fill_model is not None:  # #1249: the research fill model's draw
                    q = _part_qty(left, self.fill_model.share(self._draw_key(o, t)))
                    if q <= 0:
                        return  # nothing fills: the order expires at the close
                    if q < left - 1e-9:
                        part = left = q
                px = self._auction(side, price, left, o["symbol"], bar, t)
                cut = side == "buy" and self.cash is not None and self.cash_at == "fill" and px * left > self.cash
                if cut:
                    left = float(math.floor(self.cash / px))  # cut to the whole shares that fit at the print
                    if left < 1:
                        self._end(o, "canceled")
                        return
                    px = self._auction(side, price, left, o["symbol"], bar, t)
                self._fill(o, o, left, px, t)
                if o["status"] == "partially_filled" and (part is None or cut):
                    self._end(o, "canceled")  # the rest of a cut auction order does not trade
        elif o["type"] == "market":
            if self._carried:
                return
            qty = left
            if plan is not None:  # scripted partial fills: one part per bar, the rest never
                qty = min(plan.parts.pop(0), left) if plan.parts else 0.0
            elif self.fill_model is not None:  # E1: the same draw as at a print, and the same cut to the cash
                qty, cut = self._market_share(o, left, bar, t)
                if qty <= 0:
                    if cut:
                        self._end(o, "canceled")
                    return  # nothing (more) fills: the order expires at the close
            if qty > 0:
                self._fill(o, o, qty, self._market(side, bar.o, qty, o["symbol"], bar, t), t)
                if plan is None and self.fill_model is not None and cut and o["status"] == "partially_filled":
                    self._end(o, "canceled")
        elif o["type"] == "limit":
            limit = float(o["limit_price"])
            if ((bar.l <= limit - THROUGH) if side == "buy" else (bar.h >= limit + THROUGH)) \
                    and self._limit_ok(o, side, limit, bar, t):
                self._fill(o, o, left, limit, t)
        elif o["type"] == "stop":
            stop = float(o["stop_price"])
            if side == "sell" and bar.l <= stop:
                self._fill(o, o, left, self._market(side, min(stop, bar.o), left, o["symbol"], bar, t,
                                                    gapped=bar.o <= stop), t)
            elif side == "buy" and bar.h >= stop:
                self._fill(o, o, left, self._market(side, max(stop, bar.o), left, o["symbol"], bar, t,
                                                    gapped=bar.o >= stop), t)
        if o["status"] == "filled":
            for leg in o.get("legs") or []:
                if leg["status"] == "held":
                    leg["status"] = "new"  # the exit legs arm only now
            parent = self.orders.get(o.get("parent_id") or "")
            for leg in parent.get("legs") or [] if parent is not None else []:
                if leg["status"] in ("new", "held"):
                    leg["status"] = "canceled"  # a detached replaced leg filled: its sibling goes (one-cancels-other)

    @staticmethod
    def _draw_key(o: dict, t: datetime) -> str:
        return fill_key(o["symbol"], str(t.astimezone(NY).date()), o.get("client_order_id") or o["id"], o["side"])

    def _market_share(self, o: dict, left: float, bar: Bar, t: datetime) -> tuple[float, bool]:
        """E1: what the fill model lets a plain market order trade on this bar, and whether the cash cut it. One draw
        an order and session, of the whole order: a part that has filled is never topped up on a later bar. With
        `cash_at="fill"` a buy is cut to the whole shares its cash pays for, as at a print: a sale that did not fill
        has paid nothing."""
        qty = float(o["qty"])
        q = min(_part_qty(qty, self.fill_model.share(self._draw_key(o, t))) - (qty - left), left)
        if q <= 0 or o["side"] != "buy" or self.cash is None or self.cash_at != "fill":
            return max(q, 0.0), False
        px = self._market("buy", bar.o, q, o["symbol"], bar, t)
        if px * q <= self.cash:
            return q, False
        fits = float(math.floor(max(self.cash, 0.0) / px))
        return (fits if fits >= 1 else 0.0), True

    def _work_legs(self, o: dict, bar: Bar, t: datetime) -> None:
        legs = o.get("legs") or []
        stop = next((x for x in legs if x["type"] == "stop" and x["status"] == "new"), None)
        tgt = next((x for x in legs if x["type"] == "limit" and x["status"] == "new"), None)
        qty = float(o.get("filled_qty") or o["qty"])
        if stop is not None and bar.l <= float(stop["stop_price"]):
            gross = min(float(stop["stop_price"]), bar.o)  # elected: a market order; gapped through: the open
            self._fill(o, stop, qty, self._market("sell", gross, qty, o["symbol"], bar, t,
                                                  gapped=bar.o <= float(stop["stop_price"])), t)
            if tgt is not None:
                tgt["status"] = "canceled"
        elif tgt is not None and bar.h >= float(tgt["limit_price"]) + THROUGH \
                and self._limit_ok(tgt, "sell", float(tgt["limit_price"]), bar, t):
            self._fill(o, tgt, qty, float(tgt["limit_price"]), t)
            if stop is not None:
                stop["status"] = "canceled"
            for child in self.orders.values():
                if child.get("parent_id") == o["id"] and child["status"] in WORKING:
                    child["status"] = "canceled"

    # ---------- prices ----------
    def _slip(self, side: str, px: float) -> float:
        return px if self.fill_model is None else self.fill_model.slip(side, px)

    def _market(self, side: str, price: float, qty: float, symbol: str, bar: Bar, t: datetime,
                gapped: bool = False) -> float:
        return self._slip(side, self._market_px(side, price, qty, symbol, bar, t, gapped))

    def _market_px(self, side: str, price: float, qty: float, symbol: str, bar: Bar, t: datetime,
                   gapped: bool = False) -> float:
        if self.costs is None:
            return price
        sigma = self.bars.sigma_1m(symbol, t.astimezone(NY).date())
        at = getattr(self.costs, "market_at", None)  # AuctionCostsV2 (QA on #572): ADV bucket, gapped stop = open
        if at is not None:
            return at(side, price, qty, symbol, t, sigma if math.isfinite(sigma) else 0.0, bar.v, gapped)
        return self.costs.market(side, price, qty, sigma if math.isfinite(sigma) else 0.0, bar.v)

    def _limit_ok(self, o: dict, side: str, limit: float, bar: Bar, t: datetime) -> bool:
        """Cost model v2's fill-probability haircut on a resting limit (QA on #572); every other model: True."""
        ok = getattr(self.costs, "limit_fills", None) if self.costs is not None else None
        if ok is None:
            return True
        key = f"{o.get('symbol') or ''}|{t.astimezone(NY).isoformat()}|{o['id']}|{side}"
        return bool(ok(side, limit, bar.l, bar.h, key))

    def _auction(self, side: str, price: float, qty: float, symbol: str, bar: Bar, t: datetime) -> float:
        return self._slip(side, self._auction_px(side, price, qty, symbol, bar, t))

    def _auction_px(self, side: str, price: float, qty: float, symbol: str, bar: Bar, t: datetime) -> float:
        if self.costs is None:
            return price
        at = getattr(self.costs, "auction_fill_at", None)  # AuctionCostsV2 (#559): the print's venue from its time
        if at is not None:
            return at(side, price, qty, symbol, t, bar.v)
        full = getattr(self.costs, "auction_fill", None)  # AuctionImpactCosts: spread plus impact (#161)
        if full is not None:
            return full(side, price, qty, symbol, t.astimezone(NY).date(), bar.v)
        return self.costs.auction(side, price)

    # ---------- booking ----------
    def _fill(self, parent: dict, o: dict, qty: float, px: float, t: datetime) -> None:
        """Book `qty` shares of order or leg `o` at `px`. `filled_at` is set by the fill that completes it."""
        side = o.get("side") or ("sell" if parent["side"] == "buy" else "buy")
        if o.get("id") in self._unpriced:  # #1595 R6-9: the cash check its submission could not make
            self._unpriced.discard(o["id"])
            total = float(o.get("qty") or parent["qty"])
            if self.cash is not None and total * px > self.cash + 1e-9:
                self._end(o, "rejected")  # Alpaca would have refused it: insufficient buying power
                return
        done = float(o.get("filled_qty") or 0)
        total = float(o.get("qty") or parent["qty"])
        avg = px if not done else (float(o["filled_avg_price"]) * done + px * qty) / (done + qty)
        complete = done + qty >= total - 1e-9
        o.update(status="filled" if complete else "partially_filled", filled_qty=_num(done + qty),
                 filled_avg_price=str(avg), filled_at=t.isoformat() if complete else None)
        symbol = parent["symbol"]
        p = self.pos.get(symbol)
        if side == "buy":
            if p is None:
                self.pos[symbol] = {"qty": _num(qty), "avg_entry_price": px}
            else:
                have = float(p["qty"])
                p["avg_entry_price"] = (float(p["avg_entry_price"]) * have + px * qty) / (have + qty)
                p["qty"] = _num(have + qty)
        elif p is not None:
            left = float(p["qty"]) - qty
            if left <= 1e-9:
                self.pos.pop(symbol)
            else:
                p["qty"] = _num(left)
        fees = self.costs.fees(side, qty, px) if self.costs is not None else 0.0
        if self.cash is not None:
            self.cash += (-qty * px) if side == "buy" else (qty * px - fees)
        self.fills.append({"id": f"{t.strftime('%Y%m%d%H%M%S')}::{len(self.fills) + 1}", "activity_type": "FILL",
                           "transaction_time": t.isoformat(), "type": "fill" if complete else "partial_fill",
                           "price": str(px), "qty": str(_num(qty)), "side": side, "symbol": symbol,
                           "leaves_qty": str(_num(max(total - done - qty, 0.0))), "cum_qty": str(_num(done + qty)),
                           "order_id": o["id"], "order_status": o["status"], "fees": fees})
        self._fill_ts.append(t)
        if parent["id"] in self._dup or o["id"] in self._dup:
            self.fills.append(dict(self.fills[-1]))  # the same activity reported twice (same id)
            self._fill_ts.append(t)

    def _end(self, o: dict, status: str) -> None:
        o["status"] = status
        for leg in o.get("legs") or []:
            if leg["status"] in ("new", "held"):
                leg["status"] = status if leg["status"] == "new" else "canceled"

    def _expire(self, now: datetime) -> None:
        """Day orders and day legs end at their session's close; GTC orders and legs 90 days after creation."""
        for o in self._live_orders():
            at = o.get("expires_at")
            if not at or now < datetime.fromisoformat(at):
                continue
            status = "canceled" if o.get("time_in_force") == "gtc" else "expired"
            if o["status"] in WORKING:
                self._end(o, status)
            else:
                for leg in o.get("legs") or []:
                    if leg["status"] in ("new", "held"):
                        leg["status"] = status


def _reprice(o: dict, stop: float | None, limit: float | None, qty: float | None) -> None:
    if stop is not None:
        o["stop_price"] = f"{stop:.2f}"
    if limit is not None:
        o["limit_price"] = f"{limit:.2f}"
    if qty is not None:
        o["qty"] = _num(qty)


def _alive(o: dict) -> bool:
    return o["status"] in WORKING or any(x["status"] in ("new", "held") for x in o.get("legs") or [])


def _utc(t) -> datetime:
    """A python datetime in UTC from a datetime or pandas Timestamp (naive values are UTC)."""
    if hasattr(t, "to_pydatetime"):
        t = t.to_pydatetime()
    return t.replace(tzinfo=UTC) if t.tzinfo is None else t.astimezone(UTC)


def _minute(iso: str | None, default: datetime) -> datetime:
    """The start of the minute an order was submitted in (raw test orders have no time: always eligible)."""
    return default if not iso else datetime.fromisoformat(iso).replace(second=0, microsecond=0)


def _iso(t: datetime | None) -> str | None:
    return None if t is None else t.isoformat()


def _num(x: float):
    return int(x) if float(x).is_integer() else float(x)
