"""The one broker interface (decision 15, section 3): `AlpacaPaper` trades the paper account, `SimBroker` stands in
for it in tests and research. The engine is typed against `Broker` and never imports a vendor SDK.

Synchronous on purpose: the engine is one single-threaded loop. Orders, positions, the account, the clock and the
calendar are plain dicts in Alpaca's shape, because that is what the engine reads and stores today.

Nine primitives carry everything (`submit`, `cancel`, `replace`, `open_orders`, `positions`, `account`,
`activities`, `clock`, `calendar`), plus three reads the engine needs (`order`, `order_by_client_id`,
`close_position`). The engine's present call sites (`submit_bracket`, `replace_stop`, ...) are one-line wrappers
defined once in `BrokerBase`, so the paper venue and the simulator receive the SAME `OrderRequest` for the same
engine call. The order manager (S78, engine/orders.py) calls the primitives directly.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol, runtime_checkable

SIDES = ("buy", "sell")
ORDER_TYPES = ("market", "limit", "stop", "stop_limit")
TIMES_IN_FORCE = ("day", "gtc", "opg", "cls", "ioc", "fok")
ORDER_CLASSES = ("simple", "bracket", "oto", "oco")


# #392: the `activity_types` values Alpaca's Trading API reference accepts for GET /v2/account/activities (the
# `ActivityType` enum, checked 20 Nov 2026). Alpaca refuses a whole request with one code outside it (422
# "invalid activity type: SSP"), so `activities` refuses such a request itself, before it is sent.
ALPACA_ACTIVITY_TYPES = frozenset({
    "FILL", "TRANS", "MISC", "ACATC", "ACATS", "CFEE", "CGD", "CSD", "CSW", "DIV", "DIVCGL", "DIVCGS", "DIVFEE",
    "DIVFT", "DIVNRA", "DIVROC", "DIVTW", "DIVTXEX", "FEE", "INT", "INTNRA", "INTTW", "JNL", "JNLC", "JNLS", "MA",
    "NC", "OPASN", "OPCA", "OPCSH", "OPEXC", "OPEXP", "OPTRD", "PTC", "PTR", "REORG", "SPIN", "SPLIT", "FOPT",
})


def unknown_activity_types(types) -> list[str]:
    """The codes of `types` that Alpaca's request enum does not have (an empty list: the request is valid)."""
    return [t for t in types if t not in ALPACA_ACTIVITY_TYPES]


# Audit 3, E-1: what may name a stock at the venue. The shape the repo already asks of a ticker it did not write
# itself (news/desk.py, news/feed.py, ingest/edgar_8k_feed.py): a capital letter, then at most nine capitals, digits,
# dots or hyphens (AAPL, BRK.B, BF.B). A daily-store key (`APP@2026-11-05`: SYMBOL@ASOF, ingest/sp500_pit.py) or a
# company id (`DOW#2017`) is not one: the venue knows no such asset, and one such name in a quote request makes
# Alpaca refuse the whole request. The stricter shape of ingest/alpaca_history.SYMBOL_RE is not used here: it would
# refuse a real ticker of an unusual form (a held one must always be sellable), and it tells keys apart no better.
TICKER = re.compile(r"[A-Z][A-Z0-9.\-]{0,9}")


def is_ticker(symbol) -> bool:
    """Is `symbol` a plain ticker (see TICKER)? Anything else must not be bought, quoted or looked up."""
    return isinstance(symbol, str) and TICKER.fullmatch(symbol) is not None


def not_sendable(symbol, side) -> str | None:
    """Audit 3, E-1, the guard at the venue's door: why an order of `side` in `symbol` may not be sent (None: it
    may). A buy needs a ticker. A sale is refused only for a name no venue can hold, a store key or a company id
    (`@`, `#`): the sale of a position is never held back by the shape of its ticker."""
    if is_ticker(symbol):
        return None
    if side == "sell" and "@" not in str(symbol) and "#" not in str(symbol):
        return None
    return (f"{symbol!r} is not a ticker (a daily-store key or company id, not a stock the venue knows): "
            f"the {side} is not sent")


class BrokerError(RuntimeError):
    """The venue refused or failed a request. `status` follows HTTP: 403 and 422 are rejections, 0 means no
    answer at all (the order may or may not exist at the venue: look it up by its client order id). `repeat`: with
    status 0, the refusal its repeat got (R7-ORDER-1: the order is still in doubt, but the words are kept)."""

    repeat: BrokerError | None = None

    def __init__(self, status: int, body: str, message: str | None = None):
        super().__init__(message if message is not None else f"broker {status}: {body[:300]}")
        self.status = status
        self.body = body


class NotSent(BrokerError):
    """#1561 (audit 6, R6-3): the call never left this process: the local request budget (config/sources.yaml) had no
    slot before the call's deadline, so nothing was sent. Status 0 like "no answer", but definite: the venue cannot
    have the order (engine/orders.refusal: "not_taken", a new attempt at the next pass)."""


# Fuzz run 49018996752 (crash-3e874f29..., after audit 4 E-4): the venue's answer that it already HAS an order under
# the client order id. Alpaca's only such body is the duplicate refusal, "client_order_id must be unique" (code
# 40010001, which alone proves nothing: it is the code of any invalid request). It is recognised from the body under
# ANY status, before the status says anything: the order is read back by its client id, never booked rejected and never
# sent again under a new id. (The Idempotency-Key answers, 409/422, do not apply: no such header is sent.)
_CLIENT_ID = re.compile(r"client[\s_-]?order[\s_-]?id", re.IGNORECASE)


def names_client_order_id(body) -> bool:
    """The body of a refused submit names the client order id: the order may exist at the venue (duplicate)."""
    return bool(body) and _CLIENT_ID.search(str(body)) is not None


@dataclass(frozen=True)
class OrderRequest:
    """One order as the venue receives it. Prices are sent with two decimals, as Alpaca requires above $1."""

    symbol: str
    side: str  # buy | sell
    qty: float  # shares; a fractional quantity makes it a fractional order (day only at Alpaca)
    type: str = "market"  # market | limit | stop | stop_limit
    time_in_force: str = "day"  # day | gtc | opg (opening auction) | cls (closing auction) | ioc | fok
    client_order_id: str | None = None  # kb-<run>-<signal>-<attempt>: the idempotency key at the venue
    limit_price: float | None = None
    stop_price: float | None = None
    order_class: str = "simple"  # simple | bracket (entry + stop + target) | oto (entry + stop) | oco
    take_profit: float | None = None  # limit price of the profit leg (bracket, oco)
    stop_loss: float | None = None  # stop price of the protective leg (bracket, oto, oco)

    @property
    def fractional(self) -> bool:
        return not float(self.qty).is_integer()

    def body(self) -> dict:
        """Alpaca's order body. Key order is fixed: the request bytes are part of the golden tests."""
        b: dict = {"symbol": self.symbol, "qty": _qty(self.qty), "side": self.side, "type": self.type,
                   "time_in_force": self.time_in_force}
        if self.limit_price is not None:
            b["limit_price"] = f"{self.limit_price:.2f}"
        if self.stop_price is not None:
            b["stop_price"] = f"{self.stop_price:.2f}"
        if self.order_class != "simple":
            b["order_class"] = self.order_class
        if self.client_order_id:
            b["client_order_id"] = self.client_order_id
        if self.take_profit is not None:
            b["take_profit"] = {"limit_price": f"{self.take_profit:.2f}"}
        if self.stop_loss is not None:
            b["stop_loss"] = {"stop_price": f"{self.stop_loss:.2f}"}
        return b


def _qty(q: float) -> str:
    return str(int(q)) if float(q).is_integer() else f"{float(q):.9f}".rstrip("0")


@runtime_checkable
class Broker(Protocol):
    name: str

    # ---- orders ----
    def submit(self, order: OrderRequest) -> dict:
        """Place the order and return it. A client_order_id the venue already knows returns that order."""

    def cancel(self, order_id: str) -> None:
        """Cancel an open order or leg. An order that is already gone is not an error."""

    def replace(self, order_id: str, *, stop_price: float | None = None, limit_price: float | None = None,
                qty: float | None = None, client_order_id: str | None = None) -> dict:
        """Change the price (or the quantity) of a working order; returns the order that now works (its id may be
        new: Alpaca replaces the order, the old one turns `replaced`). `client_order_id`: the client id the order
        works under from now on (Alpaca generates a new one if none is sent; issue #197)."""

    def order(self, order_id: str) -> dict:
        """One order with its legs nested."""

    def order_by_client_id(self, coid: str) -> dict | None: ...

    def open_orders(self) -> list[dict]: ...

    # ---- book ----
    def positions(self) -> dict[str, dict]:
        """Open positions by symbol."""

    def close_position(self, symbol: str) -> dict | None:
        """Cancel the symbol's open orders and sell the position at market; None if there is nothing to sell."""

    def account(self) -> dict: ...

    def activities(self, after: datetime | None = None, types: tuple[str, ...] = ("FILL",)) -> list[dict]:
        """Account activities of these types (Alpaca's codes: FILL, DIV, SSP, ...), oldest first, optionally only
        those after a time. The ledger (S77) reads dividends and splits through it."""

    # ---- reference data ----
    def asset(self, symbol: str) -> dict | None:
        """Read-only asset record (S68: custom tickers): {symbol, class, exchange, status, tradable, name}, or None
        when the venue does not know the symbol. Unknown means refused."""

    # ---- time ----
    def clock(self) -> dict:
        """{timestamp, is_open, next_open, next_close}."""

    def calendar(self, day: str) -> dict | None:
        """{date, open, close} of a session (ET wall times), or None when the market is closed that day."""

    # ---- today's call sites in Engine and Watchdog: see BrokerBase ----
    def submit_bracket(self, coid: str, symbol: str, qty: int, stop: float, target: float) -> dict: ...

    def submit_oto_stop(self, coid: str, symbol: str, qty: int, stop: float) -> dict: ...

    def submit_moc_sell(self, coid: str, symbol: str, qty: int) -> dict: ...

    def replace_stop(self, order_id: str, stop: float) -> dict: ...

    def replace_limit(self, order_id: str, limit: float) -> dict: ...

    def cancel_order(self, order_id: str) -> None: ...


BrokerAdapter = Broker  # the name CLAUDE.md and the tech design use: "never bypass BrokerAdapter"


class BrokerBase:
    """The engine's present order calls, written once over `submit`, `replace` and `cancel`."""

    def submit_bracket(self, coid: str, symbol: str, qty: int, stop: float, target: float) -> dict:
        """Market buy with a broker-held stop and take-profit.

        GTC, not DAY: day legs expire at 16:00, so if the engine is dead at the close the position would sit
        overnight with no stop. GTC legs keep protecting it until the engine closes it at the next open."""
        return self.submit(OrderRequest(symbol, "buy", int(qty), "market", "gtc", coid, order_class="bracket",
                                        take_profit=target, stop_loss=stop))

    def submit_oto_stop(self, coid: str, symbol: str, qty: int, stop: float) -> dict:
        """Market buy with a broker-held protective stop only (OTO), for exits the engine times itself (MOC)."""
        return self.submit(OrderRequest(symbol, "buy", int(qty), "market", "gtc", coid, order_class="oto",
                                        stop_loss=stop))

    def submit_moc_sell(self, coid: str, symbol: str, qty: int) -> dict:
        """Market-on-close sell (time_in_force=cls; Alpaca accepts these until 15:50 ET)."""
        return self.submit(OrderRequest(symbol, "sell", int(qty), "market", "cls", coid))

    def replace_stop(self, order_id: str, stop: float) -> dict:
        return self.replace(order_id, stop_price=stop)

    def replace_limit(self, order_id: str, limit: float) -> dict:
        return self.replace(order_id, limit_price=limit)

    def cancel_order(self, order_id: str) -> None:
        self.cancel(order_id)
