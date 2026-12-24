"""Execution styles and holding policy (S78, issue #118; decision 15 section 3, "Architecture decisions"). Pure:
the time is passed in, nothing is sent from here; the order manager (engine/orders.py) sends what this builds.

Styles, with Alpaca's rules (docs/research/engine_v3/notes_engine_architecture.md section 4):
- `close`: the closing auction (`cls`). Whole shares (fractional orders are DAY only). Submitted before 15:50 ET,
  or from 19:00 ET for the next session's close; refused in between.
- `near_close`: a DAY market order in the session's last ten minutes (from the close minus 10 minutes, 15:50 ET on
  a normal day, until the close), whole shares; refused at any other time. The daily rules' style since issue #333:
  Alpaca paper does not run an auction, it works a `cls` order as a market order in the last seconds before 16:00
  and lets the rest expire (on 18 Nov 2026, 23 of 30 got nothing). The research venue fills it at the closing
  print at cost model v1, as it did the `cls` order (broker/sim.SimBroker `near_close`; prereg amendments).
- `marketable_limit`: a DAY limit order at the ask plus `offset_bp` (a buy) or the bid less it (a sell), whole
  shares, only from 09:45 ET (the opening is the most expensive time to trade) until the close; cancelled by
  `timed_out` after `timeout_s` if it has not filled.
- `limit`: a DAY or GTC limit order at a price the caller gives.
- `bracket`: intraday rules keep their entry bracket (market buy, GTC stop and target legs at the broker).
- no market-on-open: an `opg` order is refused (the open is the most expensive venue). The research stress fill
  of decision 15 ("fill at the open of T+1 at twice the half-spread") is a cost model, not an order the engine
  sends live: only `ExecutionPolicy(research_open=True)` builds it, and the live path never sets that.

The pre-send gate (M9 ticket 1.16, issue #441; `PreSendGate`, pure like the rest of this module): the last check
before a near-close market BUY goes out. The share count was sized at the previous close, so the gate reads the
stock's latest quote and WITHHOLDS the buy when the stock is halted, when its quote is not fresh (no update for
`max_age_s`: halted or not trading), when both sides of the quote are further than `collar` from the sizing close,
or when the buy is worth more than the caller's cap. A buy without a quote, or whose quote has no
ask, is WITHHELD too (the owner's choice of 24 Dec 2026; Amendment 35 of trend_momentum; before, it was checked at the
prior close and went out). An ask without a bid (IEX near the close) is enough: the buy is judged on it.
The gate never changes a quantity or a price.
A SALE IS NEVER WITHHELD (QA-Ops on #490; decision 15, section 12:
"Sales go out even when entries are blocked"; the audit: the book cannot be locked in): a sale only takes risk
off, its quantity is never above the shares held, and a stock whose IEX quote is stale or far from the close day
after day would otherwise never be sold. The caller carries a withheld buy to the next session
(engine/live_daily.py); the research venue has no quotes and no gate (the pre-registrations' amendments).

Holding policy per rule: intraday sleeves are flattened at the close minus 5 minutes, multi-day sleeves are not
(`flatten_at_close`).
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import UTC, datetime, time
from zoneinfo import ZoneInfo

from kaibot.broker.protocol import OrderRequest

NY = ZoneInfo("America/New_York")
CLS_UNTIL, CLS_FROM = time(15, 50), time(19, 0)
MLIMIT_FROM, MLIMIT_UNTIL = time(9, 45), time(16, 0)
NEAR_CLOSE_MIN = 10  # near_close: DAY market orders from the close minus 10 minutes until the close
REGULAR_CLOSE = time(16, 0)
STYLES = ("close", "near_close", "marketable_limit", "limit", "bracket", "open")


def minus(t: time, minutes: int) -> time:
    """`t` less `minutes` (wall time, same day)."""
    m = t.hour * 60 + t.minute - minutes
    return time(m // 60, m % 60, t.second)


class ExecutionRefused(ValueError):
    """The style cannot be used for this order now (window, fractional shares, missing price)."""


@dataclass(frozen=True)
class ExecutionPolicy:
    style: str = "close"
    offset_bp: float = 5.0  # marketable limit: ask + 0.05% (the approved v2 design, audit D1)
    timeout_s: float = 120.0  # marketable limit: cancelled after 2 minutes
    research_open: bool = False  # the stress fill model only (opg at the open); never live
    close: time = REGULAR_CLOSE  # near_close: the session's close (ET), earlier on an early-close day

    def __post_init__(self) -> None:
        if self.style not in STYLES:
            raise ValueError(f"unknown execution style {self.style!r}")
        if self.style == "open" and not self.research_open:
            raise ExecutionRefused("no market-on-open orders (decision 15): use the close or a marketable limit")

    def request(self, symbol: str, side: str, qty: float, now: datetime, coid: str, *,
                bid: float | None = None, ask: float | None = None, limit: float | None = None,
                stop: float | None = None, target: float | None = None, tif: str = "day") -> OrderRequest:
        t = now.astimezone(NY).time()
        if not float(qty).is_integer() or qty < 1:
            raise ExecutionRefused(f"{symbol}: whole shares only ({qty:g})")
        q = int(qty)
        if self.style == "close":
            if CLS_UNTIL <= t < CLS_FROM:
                raise ExecutionRefused(f"{symbol}: closing-auction orders go in before 15:50 or after 19:00 ET")
            return OrderRequest(symbol, side, q, "market", "cls", coid)
        if self.style == "near_close":
            start = minus(self.close, NEAR_CLOSE_MIN)
            if not (start <= t < self.close):
                raise ExecutionRefused(f"{symbol}: near-close orders go in from {start:%H:%M} until the close "
                                       f"({self.close:%H:%M} ET)")
            return OrderRequest(symbol, side, q, "market", "day", coid)
        if self.style == "open":
            return OrderRequest(symbol, side, q, "market", "opg", coid)
        if self.style == "marketable_limit":
            if not (MLIMIT_FROM <= t < MLIMIT_UNTIL):
                raise ExecutionRefused(f"{symbol}: marketable limits only from 09:45 ET until the close")
            ref = ask if side == "buy" else bid
            if not (ref is not None and math.isfinite(ref) and ref > 0):
                raise ExecutionRefused(f"{symbol}: no {'ask' if side == 'buy' else 'bid'} for a marketable limit")
            px = ref * (1 + self.offset_bp / 1e4) if side == "buy" else ref * (1 - self.offset_bp / 1e4)
            px = math.ceil(px * 100 - 1e-6) / 100 if side == "buy" else math.floor(px * 100 + 1e-6) / 100
            return OrderRequest(symbol, side, q, "limit", "day", coid, limit_price=px)
        if self.style == "limit":
            if not (limit is not None and limit > 0):
                raise ExecutionRefused(f"{symbol}: a limit order needs a price")
            return OrderRequest(symbol, side, q, "limit", tif, coid, limit_price=float(limit))
        if stop is None or target is None or side != "buy":
            raise ExecutionRefused(f"{symbol}: a bracket is a buy with a stop and a target")
        return OrderRequest(symbol, "buy", q, "market", "gtc", coid, order_class="bracket", take_profit=target,
                            stop_loss=stop)

    def timed_out(self, created: str, now: datetime) -> bool:
        """A marketable limit older than the timeout is cancelled (it chased nothing; the next run decides)."""
        t = datetime.fromisoformat(created)
        return self.style == "marketable_limit" and (now - t).total_seconds() >= self.timeout_s


# ---------------------------------------------------------------- the pre-send gate (M9 1.16, issue #441)

WITHHELD = "withheld: "  # every reason the gate gives starts with this


@dataclass(frozen=True)
class Quote:
    """A stock's latest quote: bid, ask (0 or less: that side is absent) and when the venue stamped it."""

    bid: float
    ask: float
    ts: datetime

    def sides(self) -> list[float]:
        return [float(x) for x in (self.bid, self.ask) if x is not None and math.isfinite(x) and x > 0]

    @property
    def usable(self) -> bool:
        """An ask, the price a buy pays (24 Dec 2026): a buy without one is held. A missing bid holds nothing."""
        return self.ask is not None and math.isfinite(self.ask) and self.ask > 0

    @property
    def two_sided(self) -> bool:
        """Both a bid and an ask: what a holding's new price needs before it makes room (`LiveDaily._held_prices`)."""
        return len(self.sides()) == 2


def quote_from_alpaca(row) -> Quote | None:
    """Alpaca's latest-quote row ({"bp", "ap", "t": RFC 3339 with nanoseconds}) as a `Quote`; None when it is not
    one (no row, no number, no time: a quote whose age is unknown is no quote)."""
    try:
        m = re.match(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d+))?(Z|[+-]\d\d:\d\d)?$", str(row["t"]))
        frac, zone = (m.group(2) or "0")[:6], (m.group(3) or "Z").replace("Z", "+00:00")
        ts = datetime.fromisoformat(f"{m.group(1)}.{frac:0<6}{zone}")
        return Quote(float(row.get("bp") or 0.0), float(row.get("ap") or 0.0), ts.astimezone(UTC))
    except (AttributeError, KeyError, TypeError, ValueError):
        return None


@dataclass(frozen=True)
class PreSendGate:
    """`check` gives the reason a buy is withheld, or None (it may go out); a sale always gets None (never
    withheld: see the module's text). Frozen constants, not tuned:
    `max_age_s` 300 s (a limit-up/limit-down pause lasts five minutes; a liquid stock's quote changes every few
    seconds), `collar` 10% from the sizing close (the rule's sizing assumed that close), and for a buy the caller's
    value cap (the live path: the book's per-name cap with the collar's head-room, so a price inside the collar
    never trips it and a wrong quantity does).
    `max_ahead_s` (engine audit A3, D5): a quote stamped this far in the future is no fresh quote either: its age is
    unknown (a bad vendor stamp could hide any staleness). 60 s, well above the 5 s two honest clocks may differ by
    (core_common.CLOCK_SKEW_MAX_S, beyond which no order goes out at all)."""

    max_age_s: float = 300.0
    max_ahead_s: float = 60.0
    collar: float = 0.10

    def check(self, side: str, qty: float, *, close: float | None, quote: Quote | None, now: datetime,
              max_value: float | None = None, halted: bool = False) -> str | None:
        if side != "buy":
            return None  # a sale is never withheld (decision 15: sales go out; the book cannot be locked in)
        if halted:
            return f"{WITHHELD}the stock is halted"
        close = float(close) if close is not None and math.isfinite(close) and close > 0 else None
        if quote is None or not quote.usable:  # the owner's choice of 24 Dec 2026 (before: the prior close)
            return f"{WITHHELD}no price quote: the feed has no ask for the stock"
        sides = quote.sides()
        age = (now - quote.ts).total_seconds()
        if age > self.max_age_s:
            return f"{WITHHELD}no fresh quote ({age:.0f} s old, limit {self.max_age_s:.0f} s): halted or not trading"
        if not age >= -self.max_ahead_s:
            return (f"{WITHHELD}no fresh quote (stamped {-age:.0f} s in the future, limit {self.max_ahead_s:.0f} "
                    "s): its age is unknown")
        # the side nearest the sizing close: one exchange's book can show one far side (IEX), a gap moves both
        ref = min(sides, key=lambda x: abs(x - close)) if close is not None else sum(sides) / len(sides)
        if close is not None and abs(ref / close - 1) > self.collar + 1e-12:
            return (f"{WITHHELD}moved {100 * (ref / close - 1):+.1f}% since the sizing close "
                    f"({close:.2f} -> {ref:.2f}; collar {100 * self.collar:.0f}%)")
        if max_value is not None and float(qty) * ref > max_value + 1e-6:
            return f"{WITHHELD}order value ${float(qty) * ref:,.0f} is above the cap ${max_value:,.0f}"
        return None


def name_ceiling_cut(qty: float, price: float | None, room: float | None,
                     what: str = "name") -> str | CashCut | None:
    """Audit 6, R6-1 (the value cap): the book's limits at send time. `room`: the $ the name may still take
    (`gate.book_room` at `gate.send_limits`, less what every rule holds and has working, at `price`).
    None: the buy fits (or there is nothing to judge: no price, which the cash budget withholds, or no room
    known, which the caller withholds); a room that is no finite number is no room (audit A3, D6);
    a `CashCut` to the whole shares that fit; else a withheld reason. Pure.
    `what`: the limit that binds (#1559: name, gross, overnight or sector, `gate.book_room`), for the text."""
    if room is None or not (price is not None and math.isfinite(price) and price > 0):
        return None
    if not math.isfinite(room):
        return f"{WITHHELD}{what} ceiling: the room left in the book is not a number"
    if float(qty) * float(price) <= room + 1e-6:
        return None
    fit = min(int(math.floor(max(room, 0.0) / float(price) + 1e-9)), int(qty) - 1)
    said = (f"{what} ceiling: {float(qty):g} shares at {float(price):.2f} would take the {what} past the book's limit "
            f"(room ${max(room, 0.0):,.0f})")
    if fit >= 1:
        return CashCut(fit, f"{WITHHELD}reduced to {fit} of {float(qty):g} shares; {said}")
    return f"{WITHHELD}{said}"


def flatten_at_close(holding) -> bool:
    """Holding policy per rule: an intraday sleeve is flattened at the close minus 5 minutes, a multi-day one is
    not (it keeps its protective stop at the broker overnight)."""
    return str(getattr(holding, "value", holding)) != "multi_day"


# ---------------------------------------------------------------- audit 4, S-1: the running cash budget
@dataclass(frozen=True)
class CashCut:
    """A buy the cash budget reduced: send `shares` (at least one, fewer than asked); the rest is withheld for
    `why` (journalled once, `md_withheld`). The target loop sends the cut order and does not cancel it while it
    works for the shares it does not add (engine/targets.reconcile_targets)."""

    shares: int
    why: str


@dataclass
class CashBudget:
    """Audit 4, S-1 (P1): the pre-send gate adds a send's buys up against the cash. The paper account lends
    (multiplier 4), so the venue does not refuse a buy the pot cannot pay for: the engine must. `allow_leverage:
    false` (config/profiles.yaml, `risk.profiles.allow_leverage`; true is refused) is this ceiling: with no short
    and cash kept at or above zero, gross at live prices is at most 100% of equity at live prices.

    The cut is the written rule's, not a new one: Amendment 3 of trend_momentum (Amendment 3 of mom_12_1_band) says
    a buy that would still exceed the cash at the fill price "is cut to whole shares that fit". On the research venue
    `SimBroker(cash_at="fill")` makes that cut at the print (broker/sim.py: `floor(cash / price)` whole shares, in the
    order the orders arrived, after the print's earlier fills, sales first; a buy with room for no share is cancelled;
    a later buy that still fits is filled). This is the same arithmetic, made before the send because the paper
    account does not make it: each buy on its own, in the plan's order, cut to the whole shares the room holds or,
    with room for none, withheld. No buy waits because an earlier one was cut (the venue does not stop either).

    The room is the run's cash now (the ledger's: booked fills) plus what the session's sales have brought and the
    ledger has not booked yet (choice 11: a decision's sale proceeds fund its purchases), less what its working
    buys will cost and what its filled buys the ledger has not booked yet cost (audit 6, E16-2), less `floor`
    (the book's hard cash floor, `min_cash_pct` of equity, BOOK_HARD_CEILINGS; decision 15, the
    decisions of 13 Nov 2026, item 2: "the 3% cash reserve ... on the 1% hard floor"; Amendment 12 item 4 checks a
    carried buy against the same floor). On the live path the floor also absorbs the move between the quote and the
    fill. `working`: the working, non-protective orders of the run as (side, shares left, price or None), priced by
    the caller at the live quote (a buy at its ask, a sale at its bid; else the sizing close). A buy whose own price
    is unknown, or any buy while a working buy's price is unknown, is withheld (its cost cannot be bounded); a sale
    whose price is unknown brings nothing. Sales are never asked here (they are never withheld).
    Audit 6, R6-2: only cash that is certain is spent. A sale's shares that have not filled (an order the venue has
    not confirmed, the rest of a partial) may never fill: the caller passes their proceeds as `pending`, never in
    `working`. A buy that fits only with them is withheld this pass ("waiting until the working sales fill"), not
    cut; once they fill it goes out whole, and if they never do, it is carried. Pure: no reads, no clock."""

    cash: float
    floor: float
    last: dict | None = None  # audit 4, S-2: the numbers of the latest check (the order's pre-trade verdict)

    def room(self, working) -> float:
        r = float(self.cash) - float(self.floor)
        for side, shares, px in working:
            ok = px is not None and math.isfinite(px) and px > 0
            if side == "sell":
                r += float(shares) * px if ok else 0.0
            elif not ok:
                return -math.inf
            else:
                r -= float(shares) * px
        return r

    def check(self, symbol: str, qty: float, price: float | None, *, working=(),
              pending: float = 0.0) -> str | CashCut | None:
        self.last = {"cash": round(float(self.cash), 2), "floor": round(float(self.floor), 2),
                     "price": price, "cost": None, "room": None}
        if pending > 0:
            self.last["pending"] = round(float(pending), 2)
        if not (price is not None and math.isfinite(price) and price > 0):
            return f"{WITHHELD}cash: no price to value the buy against the cash"
        room = self.room(working)
        cost = float(qty) * float(price)
        self.last.update(cost=round(cost, 2), room=round(room, 2) if math.isfinite(room) else None)
        if cost <= room + 1e-6:
            return None
        if math.isfinite(room) and pending > 0 and math.isfinite(pending) and cost <= room + float(pending) + 1e-6:
            # audit 6, R6-2: it fits only with the unfilled shares of working sales; they may never fill (an order
            # the venue has not confirmed, the rest of a partial): no cut now, the buy waits for their fills
            return (f"{WITHHELD}cash: {float(qty):g} shares at {float(price):.2f} cost ${cost:,.0f}, the certain room "
                    f"is ${max(room, 0.0):,.0f}; waiting until the working sales fill (${float(pending):,.0f} "
                    "unfilled)")
        fit = int(math.floor(max(room, 0.0) / float(price) + 1e-9)) if math.isfinite(room) else 0
        fit = min(fit, int(qty) - 1)
        said = (f"cash: {float(qty):g} shares at {float(price):.2f} cost ${cost:,.0f}, the room is "
                f"${max(room, 0.0):,.0f} (cash ${self.cash:,.0f} with the working orders, less the floor "
                f"${self.floor:,.0f})" if math.isfinite(room) else
                "cash: a working buy has no price, so the room is unknown")
        if fit >= 1:
            return CashCut(fit, f"{WITHHELD}reduced to {fit} of {float(qty):g} shares; {said}")
        return f"{WITHHELD}{said}"
