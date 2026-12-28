"""The ledger (S77, #117; decision 15 section 3): positions per (strategy, symbol), cash, a mark-to-market close per
session, dividends and splits. Its state is a pure fold over journal entries (engine/journal.py), in journal order;
nothing here reads a clock, the broker or a database.

Entries (kind, body), every body carries `run_id`:

    run       {amount, prior_days?, prior_cash?, broker_cash0?}  a run starts (or, for a run that began before the
              ledger existed, is imported: its realised daily results so far and the cash they leave)
              E26-2 (takeover, engine/takeover.py): an import from Supabase's ledger rows also carries `closes` (the
              run's closed sessions, `ledger_day`), `carry` (reported equity in neither the daily results nor the
              open sleeves: dividends, fees) and `book_carry` (the multi-day book's realised P&L and dividends)
    position  {strategy, symbol, qty, px, session}               an open position imported with its run
    fill      {strategy, symbol, side, qty, px, fees, pnl_venue?, pnl_shadow?}
    dividend  {symbol, ex_date, per_share | amount, ref, by?}   cash to every sleeve holding the symbol; #1307: with
              `by` {strategy: weight}, `amount` (a payment's difference to its accrual) to those strategies, held or not
    split     {symbol, ex_date, ratio, price?, ref}             new shares per old share; a fraction is paid in cash
              live (audit v1): `ref` split:<symbol>:<announced ex date>:<ratio>, `row_ref` the SPLIT row's id (either
              booked: skipped); `whole` with `price`: every sleeve ends whole (`_split_whole`), `kept` the venue kept
              the account's fraction
    spinoff   {symbol, new_symbol, ex_date, qty, cost, ref}     #266: `qty` new shares credited by the venue, `cost`
              the basis it moved from the parent to them (Alpaca's cost basis), both split over the parent's holders
              by shares; cash and the parent's shares do not change
    symbol_change {symbol, new_symbol, ex_date, ref}            #266: the sleeves move to the new symbol
    stock_merger {symbol, new_symbol, ex_date, ratio, qty, cash?, ref}  #856 (audit 3 E-9): a merger paid in the
              acquirer's shares: the sleeves move to the acquirer, `qty` the whole shares the venue credited (split
              over the holders by shares), their cost kept; `cash` the venue's cash in lieu of a fraction, booked as a
              sale of the fraction (realised against its share of the cost)
    fee       {amount, date, ref, sub_type?}                    #238: a fee the venue took apart from any fill
              (Alpaca's FEE activities: TAF, SEC, CAT), `amount` negative; the run's cash and equity, no sleeve
    mark      {session, prices {(strategy, symbol) | "strategy|symbol": px}, pnl_venue, pnl_shadow, ts?}
              the session's close: every open sleeve is marked, the day is closed. Live, these marks are
              provisional (the last minute bar before the close, or the broker's price) until:
    official_close {session, prices {"strategy|symbol": px}, was?, spy?, moved?, source?, ts?}
              third audit, W-1 / W-5: the same session's close marked again at its official closing prices (the
              SIP daily bars, engine/official_close.py), once they can be read. A correction, never a new day

Two equity figures per close:

- `close_equity` (what the engine sizes and stops on, "report the worse"): the pot, plus the reported result of
  every closed session (the lower of venue and shadow, exactly the figure `daily_result.pnl_reported` holds), plus
  the open sleeves at their marks against their cost, plus dividends. With no open position this is, to the last
  bit, the start equity the engine used before the ledger (pot + sum of reported daily results), so intraday
  sizing does not move.
- `close_equity_venue`: cash plus the open sleeves at their marks (the broker's view).

Start equity of a session is the last close (`start_equity`), i.e. yesterday's mark-to-market equity.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from kaibot.broker import payloads
from kaibot.broker.payloads import PayloadError

log = logging.getLogger(__name__)

LEDGER_KINDS = ("run", "position", "fill", "dividend", "split", "spinoff", "symbol_change", "stock_merger", "mark",
                "fee", "official_close", "split_credit")
# R11-ENGINE-1: the kinds that change a sleeve or book a result after the last close. What such an entry changed at the
# last close marks is measured (`Ledger.apply`), so no branch below can forget it
VALUE_KINDS = ("fill", "split", "spinoff", "symbol_change", "stock_merger", "split_credit")

# The purposes of the owner's part sales (addenda/sell_parts_limits.md) -> (what sold, the share of the holding).
# They ride in the order's id and its `fill` entry, so the fold knows what a holding was already sold in part for
PART_SALES = {"half_stop": ("stop", 1 / 2), "half_profit": ("profit", 1 / 2), "third_profit": ("profit", 1 / 3)}

COUNT_EPS = 1e-9  # a share count this near a whole number is that number: what a float's arithmetic leaves, no fraction


def whole_count(qty: float) -> float:
    """R17-ENGINE-1: `qty` as the whole number it stands beside (25 shares x 1.1, less the half share sold, is
    27.000000000000004: the order policy refuses it as a fraction), else `qty` itself: a real fraction stays."""
    if not math.isfinite(qty):
        return qty
    n = float(round(qty))
    return n if qty != n and abs(qty - n) <= COUNT_EPS else qty


@dataclass
class Sleeve:
    strategy: str
    symbol: str
    qty: float = 0.0
    cost: float = 0.0  # total cost basis of the shares held, buy fees included
    opened: str | None = None  # session of the first buy (or of the import)
    mark: float | None = None  # last close mark; None until the sleeve has been held over a close
    dividends: float = 0.0
    origin: str | None = None  # #266: "spin_off:<parent>" for shares a spin-off credited (sold at the next close)
    realized: float = 0.0  # what its sales so far brought against their cost (fees in, dividends out)
    parts: dict[str, str] | None = None  # "stop" | "profit" -> the session a part was sold for it (`PART_SALES`)
    known: str | None = None  # the shares and the cost are in the shares of this session, times `splits` booked since
    splits: list[tuple[str, float]] = field(default_factory=list)  # (ex-date, new shares per old), those after `known`
    moved: dict | None = None  # a stock merger made it this stock: {"on", "peak", "base"} (`Ledger._moved`)
    was: tuple[str, ...] = ()  # its earlier tickers

    @property
    def avg_cost(self) -> float:
        return self.cost / self.qty if self.qty else 0.0


@dataclass(frozen=True)
class Basis:
    """On which shares a sleeve's cost is (`Sleeve.known`, `splits`), its merger (`Sleeve.moved`), and its trades after
    `known`: (day, shares as a part of those held now, sales negative). They are what a split booked late does not
    split (`Book.split_exact`)."""

    known: str | None = None
    splits: tuple[tuple[str, float], ...] = ()
    moved: Mapping | None = None
    trades: tuple[tuple[str, float], ...] = ()


@dataclass
class Close:
    session: str
    start_equity: float
    close_equity: float
    close_equity_venue: float
    cash: float
    invested: float
    realized_venue: float  # the day's, from fills
    pnl_venue: float  # the day's result as the engine reports it (daily_result)
    pnl_shadow: float
    dividends: float  # the day's
    positions: list[dict] = field(default_factory=list)
    ts: str | None = None
    # W-5: False while the marks are the provisional ones of the `mark` entry (the last minute bar before the close,
    # or the broker's price); True once an `official_close` entry has marked the session at its official closes
    official: bool = False

    @property
    def change(self) -> float:
        return self.close_equity - self.start_equity


@dataclass
class Book:
    run_id: int
    amount: float
    cash: float
    prior_days: list[float] = field(default_factory=list)  # reported results of sessions closed before the import
    days: list[float] = field(default_factory=list)  # reported results of sessions closed by this ledger
    sleeves: dict[tuple[str, str], Sleeve] = field(default_factory=dict)
    closes: list[Close] = field(default_factory=list)
    dividends_total: float = 0.0
    fees_total: float = 0.0  # #238: account fees (negative) the venue took apart from the fills
    realized_venue: float = 0.0  # since the run began (fills only)
    day_realized: float = 0.0
    day_dividends: float = 0.0
    booked: set = field(default_factory=set)  # refs of corporate actions already booked
    broker_cash0: float | None = None
    # #206: realised P&L and dividends since the run began, per strategy (the multi-day book's own P&L)
    realized_by: dict[str, float] = field(default_factory=dict)
    # audit 6, E46-1: per rule, the realised result booked since the last `mark` (against cost: what the next close
    # adds to `days` for the rules its entry names, `md`) and what every entry since then changed with each sleeve at
    # its last close mark (R11-ENGINE-1: a buy of a held stock at today's price too, not only the sales; with the open
    # sleeves' move since that mark, the session's gain on the start equity: `Engine.equity_now`). Folded from the
    # journal, so a fill booked after a close, at start-up or before a restart is counted all the same
    day_by: dict[str, float] = field(default_factory=dict)
    day_mark_by: dict[str, float] = field(default_factory=dict)
    day_fees: float = 0.0  # the account fees booked since the last `mark` (negative)
    # before the first close: the equity and each rule's open result as the run began (or was imported), taken before
    # the first entry that changes anything
    first: tuple[float, dict[str, float]] | None = None
    dividends_by: dict[str, float] = field(default_factory=dict)
    # T-3 (fourth audit): symbol -> the splits booked, in journal order: {"on": ex date, "ratio", "cil": the price of
    # a whole split's fraction paid in cash (None: kept, or not a whole split), "exact": the account's exact count
    # after it, "more": the shares it brought, "after": how many closes there were, "late": `_split_seen`, "seen":
    # the places in `closes` of all that were at the price of after it already (`true_closes`)}. A fill folded later
    # that traded before `on` is booked in post-split terms (`in_split_terms`)
    splits: dict[str, list[dict]] = field(default_factory=dict)
    # #1446 (triage 4, seed 2797261547): (strategy, symbol) -> the fills folded into the open sleeve, as (trade day,
    # signed shares as booked). A split folded after a trade on or after its ex-date splits only the shares held over
    # the ex-date (`split_exact`); the trade is already in the venue's post-split terms. Cleared when the sleeve closes
    traded: dict[tuple[str, str], list[tuple[str, float]]] = field(default_factory=dict)
    # E26-2 (audit 6): a book imported at a takeover (engine/takeover.py) does not have the fills that made it. What
    # they left beyond the open sleeves is carried as two figures: `carried` in the reported equity (dividends, fees
    # and rounding: `equity` then equals the imported close to the cent) and `book_carried` in the multi-day book's
    # P&L (`strategy_pnl`: its realised P&L and dividends since the run began). 0.0 for every book the ledger made
    carried: float = 0.0
    book_carried: float = 0.0
    # each holding sold out: (strategy, symbol, session, the whole holding's result), in booked order
    sold: list[tuple[str, str, str, float]] = field(default_factory=list)

    def split_exact(self, s: Sleeve, on: str, ratio: float) -> float:
        """#1446: the exact shares of sleeve `s` after a split of `ratio` with ex-date `on`: the shares it held over
        the ex-date times the ratio, plus the trades folded so far that traded on or after it (as they were)."""
        after = sum(q for d, q in self.traded.get((s.strategy, s.symbol), ()) if d and on and d >= on)
        return (s.qty - after) * ratio + after

    def strategy_pnl(self, strategies, prices: Mapping[tuple[str, str], float] | None = None) -> float:
        """P&L since the run began of these strategies' sleeves: realised, dividends, and the open sleeves at
        `prices` (missing: the last mark, else the cost). The multi-day book's equity is the pot plus this."""
        names = set(strategies)
        # E26-2: an imported book's P&L before the import (the book's own: `strategy_pnl`'s only caller is the book)
        out = self.book_carried if names else 0.0
        out += sum(v for k, v in self.realized_by.items() if k in names)
        out += sum(v for k, v in self.dividends_by.items() if k in names)
        for k, sl in self.sleeves.items():
            if k[0] in names:
                px = (prices or {}).get(k)
                px = px if px is not None else (sl.mark if sl.mark is not None else sl.avg_cost)
                out += sl.qty * px - sl.cost
        return out

    def pnl_at_last_close(self, strategies) -> float:
        """R10-ENGINE-1: `strategy_pnl` as it was at the last close, the moment of `Ledger.start_equity`: without what
        was booked since (sales, dividends, buys, corporate actions). Before the first close: as the run began."""
        names = set(strategies)
        if not self.closes:
            began = self.first[1] if self.first is not None else self.open_result()
            return (self.book_carried if names else 0.0) + sum(v for k, v in began.items() if k in names)
        out = self.book_carried if names else 0.0
        out += sum(v - self.day_by.get(k, 0.0) for k, v in self.realized_by.items() if k in names)
        out += sum(v for k, v in self.dividends_by.items() if k in names)
        return out - self.day_dividends + sum(float(p["qty"]) * (float(p["mark"]) - float(p["avg_cost"]))
                                              for p in self.closes[-1].positions if p["strategy"] in names)

    def open_result(self, symbols=None) -> dict[str, float]:
        """Per rule: its open sleeves (of `symbols`; None: all) at their last close marks, else at cost, less their
        cost."""
        out: dict[str, float] = {}
        for (strategy, sym), s in self.sleeves.items():
            if symbols is None or sym in symbols:
                mark = s.mark if s.mark is not None else s.avg_cost
                out[strategy] = out.get(strategy, 0.0) + (s.qty * mark - s.cost)
        return out

    def _late_splits(self, symbol: str) -> list[dict]:
        return [x for x in self.splits.get(symbol, ()) if x["late"] and x["after"] == len(self.closes)]

    def close_mark(self, s: Sleeve) -> float | None:
        """R22-ENGINE-1: the price of the last close in the shares held now. It is `s.mark`, except after a split booked
        since then whose first day that close already was: its price was the new shares' own, and booking the split
        divided it a second time (2-for-1: half the holding seemed lost; 1-for-10: ten times its worth)."""
        return None if s.mark is None else s.mark * math.prod(x["ratio"] for x in self._late_splits(s.symbol))

    def late_split_value(self) -> float:
        """R22-ENGINE-1: what the last close's equity is short of (+) or over (-), for the splits of `close_mark`: it
        counted the old shares at the new price. The close itself stays as it was booked."""
        marks = {p["symbol"]: float(p["mark"]) for p in (self.closes[-1].positions if self.closes else ())}
        return sum(x["more"] * px for sym, px in marks.items() for x in self._late_splits(sym))

    def true_closes(self) -> list[tuple[str, float]]:
        """R23-ENGINE-1: (session, `close_equity_venue`) of every close, with what a split booked after it left out: it
        counted the old shares at the new price (as `late_split_value`, for any close). For the limits that compare
        closes (`owner_limits.past_of`); the closes themselves stay as they were booked."""
        out = [(c.session, float(c.close_equity_venue)) for c in self.closes]
        for sym, splits in self.splits.items():
            for x in splits:
                for i in x["seen"]:
                    px = next(float(p["mark"]) for p in self.closes[i].positions if p["symbol"] == sym)
                    out[i] = (out[i][0], out[i][1] + x["more"] * px)
        return out

    def qty_by_symbol(self) -> dict[str, float]:
        out: dict[str, float] = {}
        for (_, sym), s in self.sleeves.items():
            out[sym] = out.get(sym, 0.0) + s.qty
        return out

    def lots(self, strategy: str) -> dict[str, tuple]:
        """The rule's open sleeves as the owner's own exits read them (`daily.Lot`), with what the ledger alone knows:
        which splits it has booked and since when it is this stock (`Basis`)."""
        return {sym: (float(s.avg_cost), s.opened, s.parts, Basis(
            s.known, tuple(s.splits), s.moved, tuple((d, q / s.qty) for d, q in self.traded.get((st, sym), ())
                                                     if d and s.known and d > s.known)))
                for (st, sym), s in self.sleeves.items() if st == strategy and s.qty > 1e-9}

    def holders(self, symbol: str) -> list[Sleeve]:
        return [s for (_, sym), s in self.sleeves.items() if sym == symbol and s.qty > 0]

    def equity(self, prices: Mapping[tuple[str, str], float]) -> float:
        """Reported-basis equity at these prices (missing price: the last mark, else the cost)."""
        reported = self.amount + float(sum(self.prior_days + self.days))
        open_term = 0.0
        for k, s in self.sleeves.items():
            px = prices.get(k)
            px = px if px is not None else (s.mark if s.mark is not None else s.avg_cost)
            open_term += s.qty * px - s.cost
        return reported + open_term + self.dividends_total + self.fees_total + self.carried


def _realize(b: Book, strategy: str, pnl: float) -> None:
    """A realised result of `strategy` (against cost): since the run began (`realized_by`) and since the last close
    (`day_by`, audit 6 E46-1)."""
    b.realized_by[strategy] = b.realized_by.get(strategy, 0.0) + pnl
    b.day_by[strategy] = b.day_by.get(strategy, 0.0) + pnl


class Ledger:
    def __init__(self) -> None:
        self.books: dict[int, Book] = {}

    @classmethod
    def fold(cls, entries: Iterable) -> Ledger:
        """Entries are (kind, body) pairs or journal rows (seq, ts, kind, body)."""
        lg = cls()
        for e in entries:
            kind, body = (e[2], e[3]) if len(e) == 4 else (e[0], e[1])
            lg.apply(kind, body)
        return lg

    def book(self, run_id) -> Book | None:
        return self.books.get(int(run_id)) if run_id is not None else None

    def start_equity(self, run_id) -> float | None:
        b = self.book(run_id)
        if b is None:
            return None
        return b.closes[-1].close_equity if b.closes else b.equity({})

    # ---------------------------------------------------------------- the fold
    def apply(self, kind: str, body: dict) -> None:
        if kind not in LEDGER_KINDS:
            return
        rid = int(body["run_id"])
        if kind == "run":
            prior = [float(x) for x in body.get("prior_days") or []]
            amount = float(body["amount"])
            b = Book(rid, amount, float(body.get("prior_cash", amount)), prior_days=prior,
                     broker_cash0=body.get("broker_cash0"))
            b.carried, b.book_carried = float(body.get("carry") or 0.0), float(body.get("book_carry") or 0.0)
            b.closes = [_imported_close(c) for c in body.get("closes") or ()]  # E26-2: a takeover's import
            b.sold = [(str(st), str(sym), str(day), float(x)) for st, sym, day, x in body.get("sold") or ()]
            self.books[rid] = b
            return
        b = self.books.get(rid)
        if b is None:  # an entry for a run this ledger never opened: nothing to fold it into
            return
        if not b.closes and b.first is None and kind != "position":
            b.first = (b.equity({}), b.open_result())
        book = getattr(self, f"_{kind}")
        if kind not in VALUE_KINDS:
            book(b, body)
            if kind == "position":
                self._whole_counts(b, {str(body["symbol"])})
            return
        # R11-ENGINE-1: what this entry changed, with every sleeve it touches at its last close mark
        symbols = {str(body[k]) for k in ("symbol", "new_symbol") if body.get(k) is not None}
        open0, day0 = b.open_result(symbols), dict(b.day_by)
        book(b, body)
        self._whole_counts(b, symbols)
        open1 = b.open_result(symbols)
        for k in {*open0, *open1, *(x for x, v in b.day_by.items() if v != day0.get(x))}:
            b.day_mark_by[k] = b.day_mark_by.get(k, 0.0) + (b.day_by.get(k, 0.0) - day0.get(k, 0.0)) \
                + (open1.get(k, 0.0) - open0.get(k, 0.0))

    @staticmethod
    def _whole_counts(b: Book, symbols: set[str]) -> None:
        """R17-ENGINE-1: after every entry that does arithmetic on a share count (a trade, a split, a spin-off, a
        merger, a rename, an import), so no branch can forget it, and an old journal is repaired as it is folded. The
        count only: cash and cost are what the entry made them."""
        for (_, sym), s in b.sleeves.items():
            if sym in symbols:
                s.qty = whole_count(s.qty)

    def _position(self, b: Book, e: dict) -> None:
        s = self._sleeve(b, e["strategy"], e["symbol"], e.get("session"))
        qty, px = float(e["qty"]), float(e["px"])
        s.qty += qty
        s.cost += qty * px
        b.cash -= qty * px
        if e.get("mark") is not None:
            s.mark = float(e["mark"])
        s.realized += float(e.get("realized") or 0.0)
        s.parts = e.get("parts") or s.parts
        s.origin, s.moved = e.get("origin") or s.origin, e.get("moved") or s.moved  # R2-ENGINE-2: a takeover's
        if b.closes and s.known is not None:  # E26-2: a takeover's book is in the shares of its last close
            s.known = max(s.known, b.closes[-1].session)
        if e.get("dividends"):
            s.dividends += float(e["dividends"])

    def _fill(self, b: Book, e: dict) -> None:
        qty, px, fees = float(e["qty"]), float(e["px"]), float(e.get("fees") or 0.0)
        if qty > 0 and px > 0 and math.isfinite(qty) and math.isfinite(px) and e.get("side") in ("buy", "sell"):
            qty, px = in_split_terms(b, e)  # T-3: a late execution of a trade before a booked split's ex-date
        # #545: the order manager journals only checked fills (broker/payloads.fill); an entry that is not one (an
        # older release, a hand-written body) is never guessed at: anything but "buy" was booked as a sale
        # #1078: the research runner (engine/daily.py) closes a held company whose bars stop at its terminal return;
        # a return of -100% or worse is a sale at 0 (a write-off, reason "delisted", no fees). Only that runner
        # writes the reason, so every other fill still needs a price above 0
        written_off = px == 0 and e.get("side") == "sell" and e.get("reason") == "delisted" and fees == 0
        if e.get("side") not in ("buy", "sell") or not (math.isfinite(qty) and qty > 0 and math.isfinite(px)
                                                        and (px > 0 or written_off) and math.isfinite(fees)
                                                        and fees >= 0):
            log.error("ledger: fill entry not booked (side %r, qty %r, px %r, fees %r): %s", e.get("side"),
                      e.get("qty"), e.get("px"), e.get("fees"), e.get("activity") or e.get("coid"))
            return
        # #656: nor one whose value, or the cash after it, a float cannot hold (finite numbers, an infinite product)
        if not (math.isfinite(qty * px + fees) and math.isfinite(b.cash - qty * px - fees)
                and math.isfinite(b.cash + qty * px - fees)):
            log.error("ledger: fill entry not booked (its value %r x %r is beyond a number): %s", qty, px,
                      e.get("activity") or e.get("coid"))
            return
        key = (e["strategy"], e["symbol"])
        # #1345: nor one after which the sleeve (its shares, its cost) or a sale's result would be beyond a number
        # (two buys of 1e308 shares at a tiny price: each value finite, the sleeve's shares inf)
        held = b.sleeves.get(key)
        hq, hc = (held.qty, held.cost) if held is not None else (0.0, 0.0)
        after = (hq + qty, hc + qty * px + fees) if e["side"] == "buy" else \
            ((held.avg_cost * qty if held is not None else qty * px),)
        if e["side"] == "sell":
            after = (*after, b.realized_venue + qty * px - fees - after[0])
        if not all(math.isfinite(x) for x in after):
            log.error("ledger: fill entry not booked (the sleeve or the sale's result would be beyond a number): %s",
                      e.get("activity") or e.get("coid"))
            return
        if e["side"] == "buy":
            s = self._sleeve(b, *key, e.get("session"))
            s.qty += qty
            s.cost += qty * px + fees
            b.cash -= qty * px + fees
            b.traded.setdefault(key, []).append((fill_trade_day(e), qty))
            self._retrue_split_fraction(b, e, qty)
            return
        s = b.sleeves.get(key)
        basis = s.avg_cost * qty if s is not None else qty * px
        b.cash += qty * px - fees
        b.realized_venue += qty * px - fees - basis
        b.day_realized += qty * px - fees - basis
        _realize(b, e["strategy"], qty * px - fees - basis)
        if s is None:
            return
        s.cost -= basis
        s.qty -= qty
        s.realized += qty * px - fees - basis
        day = str(e.get("session") or fill_trade_day(e))[:10]
        if e.get("purpose") in PART_SALES:
            s.parts = {**(s.parts or {}), PART_SALES[e["purpose"]][0]: day}
        b.traded.setdefault(key, []).append((fill_trade_day(e), -qty))
        self._retrue_split_fraction(b, e, -qty)
        if s.qty <= 1e-9:
            b.sleeves.pop(key, None)
            b.traded.pop(key, None)
            b.sold.append((*key, day, s.realized))

    @staticmethod
    def _retrue_split_fraction(b: Book, e: dict, signed: float) -> None:
        """T-3: a whole split whose fraction the venue paid in cash (`_split_whole`, not kept) was booked on the
        shares the ledger held then; the venue split the account's whole holding, this late execution included. The
        sleeve moves to the venue's whole count, the difference at the split's cash-in-lieu price (as
        `_split_whole` moves its parts), so the cash paid in lieu is the venue's. Only the latest such split of the
        symbol that the fill traded before."""
        day = fill_trade_day(e)
        recs = [r for r in b.splits.get(e["symbol"], ()) if day and day < r["on"]]
        if not recs:
            return
        for r in recs[:-1]:  # `signed` is in the latest split's terms: each record keeps its own
            r["exact"] += signed / _ratio_after(recs, r)
        if recs[-1]["cil"] is None:
            recs[-1]["exact"] += signed
            return
        r = recs[-1]
        old = r["exact"]
        r["exact"] = old + signed
        d = (math.floor(r["exact"] + 1e-9) - math.floor(old + 1e-9)) - signed  # venue's whole shares - booked
        s = b.sleeves.get((e["strategy"], e["symbol"]))
        if abs(d) <= 1e-9 or s is None:
            return
        px = float(r["cil"])
        if d > 0:
            s.qty += d
            s.cost += d * px
            b.cash -= d * px
        else:
            out = min(-d, s.qty)
            cost_out = s.avg_cost * out
            pnl = out * px - cost_out
            s.qty -= out
            s.cost -= cost_out
            b.cash += out * px
            b.realized_venue += pnl
            b.day_realized += pnl
            _realize(b, s.strategy, pnl)

    def _dividend(self, b: Book, e: dict) -> None:
        if self._seen(b, e):
            return
        by = e.get("by")
        if isinstance(by, Mapping):  # #1307: a payment's difference to its accrual, in the accrual's split
            self._dividend_by(b, e["symbol"], float(e["amount"]), by)
            return
        holders = b.holders(e["symbol"])
        total_qty = sum(s.qty for s in holders)
        if not holders or total_qty <= 0:
            return
        for s in holders:
            cash = s.qty * float(e["per_share"]) if e.get("per_share") is not None \
                else float(e["amount"]) * s.qty / total_qty
            s.dividends += cash
            b.dividends_by[s.strategy] = b.dividends_by.get(s.strategy, 0.0) + cash
            b.cash += cash
            b.dividends_total += cash
            b.day_dividends += cash

    @staticmethod
    def _dividend_by(b: Book, symbol: str, amount: float, by: Mapping) -> None:
        """#1307: `amount` (any sign) split over strategies by the weights `by` (they add up to 1), whether or not
        a sleeve still holds the stock: the run's cash moves by `amount` in all. Empty `by` (an accrual journalled
        before its split was): the cash and the run's dividends only."""
        if not math.isfinite(amount):
            return
        b.cash += amount
        b.dividends_total += amount
        b.day_dividends += amount
        for strategy, w in by.items():
            cash = amount * float(w)
            b.dividends_by[strategy] = b.dividends_by.get(strategy, 0.0) + cash
            s = b.sleeves.get((strategy, symbol))
            if s is not None:
                s.dividends += cash

    def _fee(self, b: Book, e: dict) -> None:
        """#238: once per ref. The daily results (`days`) do not hold it, so equity counts it on its own."""
        if self._seen(b, e):
            return
        amount = float(e["amount"])
        b.cash += amount
        b.fees_total += amount
        b.day_fees += amount

    def _split(self, b: Book, e: dict) -> None:
        row = e.get("row_ref")  # audit v1 #2: the SPLIT row's own id, booked under the split's key (`ref`) too
        if row and row in b.booked:
            return
        if self._seen(b, e):
            return
        if row:
            b.booked.add(row)
        ratio = float(e["ratio"])
        if not (ratio > 0 and math.isfinite(ratio)):
            return
        on = split_ex_date(e)
        whole_cash = e.get("whole") and not e.get("kept") and e.get("price") is not None
        exact = sum(b.split_exact(s, on, ratio) for s in b.holders(e["symbol"]))
        b.splits.setdefault(e["symbol"], []).append({
            "on": on, "ratio": ratio, "cil": float(e["price"]) if whole_cash else None, "exact": exact,
            "more": exact - sum(s.qty for s in b.holders(e["symbol"])), "after": len(b.closes),
            "late": self._split_seen(b.closes, str(e["symbol"]), on, ratio),
            "seen": [i for i, c in enumerate(b.closes) if on and c.session >= on
                     and self._split_seen(b.closes[:i + 1], str(e["symbol"]), on, ratio)]})
        for s in b.holders(e["symbol"]):
            if s.known is not None and on > s.known:
                s.splits.append((on, ratio))
            if s.moved is not None and on > s.moved["on"]:
                s.moved = {**s.moved, **{k: s.moved[k] / ratio for k in ("peak", "base") if s.moved[k] is not None}}
        if e.get("whole") and e.get("price") is not None:
            self._split_whole(b, e, ratio, on)
            return
        for s in b.holders(e["symbol"]):
            exact = max(b.split_exact(s, on, ratio), 0.0)  # #1446: the shares held over the ex-date only
            whole = math.floor(exact + 1e-9)
            frac = exact - whole
            if frac > 1e-9 and e.get("price") is not None:  # cash in lieu of the fraction, at the price given
                b.cash += frac * float(e["price"])
                cost_out = s.cost * frac / exact
                s.cost -= cost_out
                b.realized_venue += frac * float(e["price"]) - cost_out
                _realize(b, s.strategy, frac * float(e["price"]) - cost_out)
                b.day_realized += frac * float(e["price"]) - cost_out
                s.qty = float(whole)
            else:
                s.qty = exact
            if s.mark is not None:
                s.mark /= ratio
        self._close_split_out(b, e["symbol"])

    @staticmethod
    def _split_seen(closes: Sequence[Close], symbol: str, on: str, ratio: float) -> bool:
        """R22-ENGINE-1: was the last of these closes at the price of after this split already? Its session is the
        split's first day or a later one, and its price is nearer to the other side of the split than to the last
        close before `on` (without one, the day decides)."""
        if not closes or not on or on > closes[-1].session:
            return False
        marks = [(c.session, float(p["mark"])) for c in closes for p in c.positions if p["symbol"] == symbol]
        if not marks or marks[-1][0] != closes[-1].session:
            return False
        before = [m for day, m in marks if day < on]
        if not before or not before[-1] > 0 or not marks[-1][1] > 0 or ratio == 1:
            return ratio != 1
        return abs(math.log(marks[-1][1] / before[-1] * ratio)) < abs(math.log(marks[-1][1] / before[-1]))

    def _split_whole(self, b: Book, e: dict, ratio: float, on: str = "") -> None:
        """Audit v1 #1: a live split that leaves fractions. The venue holds whole shares of the account's total
        (cash in lieu of its fraction) or the total with its fraction (`kept`). Every sleeve ends whole: the
        account's whole shares go to the sleeves by largest remainder (ties: sleeve order), so the sum equals the
        venue's; a sleeve's part above or below its exact count moves at `price` (Alpaca's cash in lieu per share,
        else the first price after the split). Without `kept` the account's fraction is sold for cash at `price`
        (cash in lieu); with `kept` it stays in one sleeve (the first by largest remainder not rounded up), whose
        engine sells it at the venue as a fractional order (`CorporateActions._sell_split_fractions`)."""
        px = float(e["price"])
        holders = sorted(b.holders(e["symbol"]), key=lambda s: (s.strategy, s.symbol))
        exact = {id(s): max(b.split_exact(s, on, ratio), 0.0) for s in holders}  # #1446
        total = sum(exact.values())
        target = math.floor(total + 1e-9)
        alloc = {id(s): float(math.floor(exact[id(s)] + 1e-9)) for s in holders}
        order = sorted(holders, key=lambda s: -(exact[id(s)] - alloc[id(s)]))
        extra = int(round(target - sum(alloc.values())))
        for s in order[:max(extra, 0)]:
            alloc[id(s)] += 1.0
        rest = total - target
        if e.get("kept") and rest > 1e-9 and holders:
            keeper = order[max(extra, 0)] if extra < len(order) else order[0]
            alloc[id(keeper)] += rest
        for s in holders:
            x, a = exact[id(s)], alloc[id(s)]
            d = a - x  # shares in (+) or out (-) at the price
            if d < -1e-9:
                out = -d
                cost_out = s.cost * out / x if x > 0 else 0.0
                s.cost -= cost_out
                pnl = out * px - cost_out
                b.cash += out * px
                b.realized_venue += pnl
                _realize(b, s.strategy, pnl)
                b.day_realized += pnl
            elif d > 1e-9:
                s.cost += d * px
                b.cash -= d * px
            s.qty = a
            if s.mark is not None:
                s.mark /= ratio
        self._close_split_out(b, e["symbol"])

    @staticmethod
    def _close_split_out(b: Book, symbol: str) -> None:
        """#1446: a sleeve a split leaves without shares closes. A sale on or after the ex-date folded before the
        split took its basis at the pre-split average, so a cost can be left: it is realised (the cash is the
        venue's already; only the realised and open parts of the result move)."""
        for key, s in list(b.sleeves.items()):
            if key[1] != symbol or s.qty > 1e-9:
                continue
            if abs(s.cost) > 1e-9:
                b.realized_venue -= s.cost
                b.day_realized -= s.cost
                _realize(b, s.strategy, -s.cost)
            del b.sleeves[key]
            b.traded.pop(key, None)

    def _spinoff(self, b: Book, e: dict) -> None:
        holders = b.holders(e["symbol"])
        total = sum(s.qty for s in holders)
        qty, cost = float(e["qty"]), float(e["cost"])
        if (not holders or total <= 0) and e.get("sleeves"):
            self._spinoff_of_sold_parent(b, e, qty)
            return
        if not holders or total <= 0 or not qty > 0 or self._seen(b, e):
            return
        held = {str(k): float(v) for k, v in dict(e.get("held_over") or {}).items() if float(v) > 0}
        if held:  # R18-ENGINE-1: other rules, or other counts, held the parent over the ex-date than hold it now
            total = sum(held.values())
            for strategy in sorted(set(held) - {s.strategy for s in holders}):  # sold since: its cost is realised
                child = self._sleeve(b, strategy, str(e["new_symbol"]), e.get("ex_date"))
                child.qty += qty * held[strategy] / total
                child.origin = f"spin_off:{e['symbol']}"
            holders = [s for s in holders if s.strategy in held]
        for s in holders:
            w = (held.get(s.strategy, 0.0) if held else s.qty) / total
            moved = min(cost * w, s.cost)
            f = moved / s.cost if s.cost > 0 else 0.0  # the share of the parent's value the venue's basis moved
            s.cost -= moved
            child = self._sleeve(b, s.strategy, str(e["new_symbol"]), e.get("ex_date"))
            if s.mark is not None:  # value kept: the last close's value is split in the same proportion
                value = s.mark * s.qty * f
                child.mark = ((child.mark or 0.0) * child.qty + value) / (child.qty + qty * w)
                s.mark *= 1.0 - f
            child.qty += qty * w
            child.cost += moved
            child.origin = f"spin_off:{e['symbol']}"

    def _spinoff_of_sold_parent(self, b: Book, e: dict, qty: float) -> None:
        """Soak of 5 Dec 2026 (seed 797469145): a spin-off adopted from a fail-safe's sale of its new shares after
        the parent's sleeves were sold too (`CorporateActions._adopt_sold_spin_off`). `sleeves` names the parent's
        shares each rule held over the ex-date; the new shares go to them in that proportion. Their cost is the
        entry's `cost` (0 when the parent's whole cost was realised by its own sale): the sale of the new shares
        then books what the venue paid, so the cash follows the broker's."""
        held = {str(k): float(v) for k, v in dict(e["sleeves"]).items() if float(v) > 0}
        total = sum(held.values())
        if total <= 0 or not qty > 0 or self._seen(b, e):
            return
        cost = float(e["cost"])
        for strategy, q in sorted(held.items()):
            w = q / total
            child = self._sleeve(b, strategy, str(e["new_symbol"]), e.get("ex_date"))
            child.qty += qty * w
            child.cost += cost * w
            child.origin = f"spin_off:{e['symbol']}"

    def _split_credit(self, b: Book, e: dict) -> None:
        """#1181: Alpaca support's correction of a split the paper account did not apply, credited after the run
        sold the stock (`CorporateActions._adopt_split_credits`). `sleeves` names the shares each rule held over
        the ex-date; the credited whole shares go to them by largest remainder, at `cost` (0: the old shares' sale
        realised their whole cost), with an origin that makes the daily path sell them at the next closing
        auction. Booked once under the split's key (#1158), so no SPLIT row books the split again."""
        held = {str(k): float(v) for k, v in dict(e.get("sleeves") or {}).items() if float(v) > 0}
        total, qty = sum(held.values()), float(e["qty"])
        if total <= 0 or not (qty > 0 and math.isfinite(qty)) or self._seen(b, e):
            return
        exact = {k: qty * v / total for k, v in held.items()}
        alloc = {k: float(math.floor(x + 1e-9)) for k, x in exact.items()}
        for k in sorted(exact, key=lambda k: (-(exact[k] - alloc[k]), k))[:max(int(round(qty - sum(alloc.values()))),
                                                                              0)]:
            alloc[k] += 1.0
        cost = float(e.get("cost") or 0.0)
        for strategy, q in sorted(alloc.items()):
            if q <= 0:
                continue
            s = self._sleeve(b, strategy, str(e["symbol"]), e.get("ex_date"))
            s.qty += q
            s.cost += cost * q / qty
            s.origin = f"split_credit:{e['symbol']}"

    def _symbol_change(self, b: Book, e: dict) -> None:
        old, new = str(e["symbol"]), str(e["new_symbol"])
        if not b.holders(old) or self._seen(b, e):
            return
        for (strategy, sym) in [k for k in b.sleeves if k[1] == old]:
            s = b.sleeves.pop((strategy, sym))
            s.symbol, s.was = new, (*s.was, old)
            have = b.sleeves.get((strategy, new))
            if have is None:
                b.sleeves[(strategy, new)] = s
            else:
                have.qty += s.qty
                have.cost += s.cost
                have.dividends += s.dividends
                have.realized += s.realized

    @staticmethod
    def _moved(b: Book, s: Sleeve, on: str, ratio: float) -> dict:
        """What the owner's exits carry over a stock merger (addenda/price_exits.md, Amendment 3), in the acquirer's
        shares: `on` its day, `peak` the old stock's highest close since the buy (or since a stop sold a part), `base`
        its close of the session of that part sale. From the closes this book has; None where it has none."""
        part = (s.parts or {}).get("stop")
        since, names, before = part or s.opened or "", {s.symbol, *s.was}, s.moved or {}
        marks: dict[str, float] = {}
        for c in b.closes:
            if since <= c.session < on and c.session >= before.get("on", ""):
                for p in c.positions:
                    if p["strategy"] == s.strategy and p["symbol"] in names and p.get("priced"):
                        later = math.prod(r for ex, r in s.splits if ex > c.session)
                        marks[c.session] = float(p["mark"]) / later
        base = marks.get(part) if part else None
        peaks = list(marks.values())
        if since < before.get("on", ""):  # a second merger of the same holding
            base = before["base"]
            peaks += [before["peak"]] if before["peak"] is not None else []
        return {"on": on, "peak": max(peaks) / ratio if peaks else None, "base": base / ratio if base else None}

    def _stock_merger(self, b: Book, e: dict) -> None:
        """#856: the acquired company's sleeves become the acquirer's, in the venue's whole shares."""
        old, new = str(e["symbol"]), str(e["new_symbol"])
        holders = b.holders(old)
        total = sum(s.qty for s in holders)
        qty, ratio = float(e["qty"]), float(e["ratio"])
        if not holders or total <= 0 or not qty > 0 or not (ratio > 0 and math.isfinite(ratio)) or self._seen(b, e):
            return
        cash = float(e.get("cash") or 0.0)
        exact = total * ratio  # the acquirer's shares before the venue rounded them down
        frac = max(exact - qty, 0.0)
        for s in holders:
            w = s.qty / total
            if cash > 0 and frac > 1e-9:  # cash in lieu of the fraction: a sale of it, as a split's
                part = cash * w
                cost_out = s.cost * (frac / exact)
                s.cost -= cost_out
                b.cash += part
                b.realized_venue += part - cost_out
                _realize(b, s.strategy, part - cost_out)
                b.day_realized += part - cost_out
            b.sleeves.pop((s.strategy, old))
            mark = s.mark / ratio if s.mark is not None else None
            have = b.sleeves.get((s.strategy, new))
            if have is None:
                on = str(e["ex_date"])[:10]
                s.moved = self._moved(b, s, on, ratio)
                s.symbol, s.qty, s.mark = new, qty * w, mark
                s.known, s.was = on, ()
                s.splits = [(x["on"], x["ratio"]) for x in b.splits.get(new, ()) if x["on"] > on]
                b.sleeves[(s.strategy, new)] = s
            else:
                have.qty += qty * w
                have.cost += s.cost
                have.dividends += s.dividends
                have.realized += s.realized

    def _mark(self, b: Book, e: dict) -> None:
        prices = {_key(k): float(v) for k, v in (e.get("prices") or {}).items() if v is not None}
        start = b.closes[-1].close_equity if b.closes else b.equity({})
        for k, s in b.sleeves.items():
            if k in prices:
                s.mark = prices[k]
            elif s.mark is None:
                s.mark = s.avg_cost  # no price at all: held at cost, and said so in the position row
        venue, shadow = float(e.get("pnl_venue") or 0.0), float(e.get("pnl_shadow") or 0.0)
        if e.get("md") is not None:
            # audit 6, E46-1: the multi-day rules' result since the last close comes from the ledger itself, not from
            # the session's Day (which lost a fill booked after the close, at start-up or before a restart). An
            # older entry without `md` carried it in its pnl_* (folded as it was written)
            part = sum(float(b.day_by.get(str(x), 0.0)) for x in e["md"])
            venue, shadow = venue + part, shadow + part
        b.days.append(min(venue, shadow))
        invested = sum(s.qty * s.mark for s in b.sleeves.values())
        positions = [{"strategy": s.strategy, "symbol": s.symbol, "qty": s.qty, "avg_cost": s.avg_cost,
                      "mark": s.mark, "priced": (s.strategy, s.symbol) in prices, "opened": s.opened,
                      "dividends": s.dividends} for s in b.sleeves.values()]
        b.closes.append(Close(str(e["session"]), start, b.equity({}), b.cash + invested, b.cash, invested,
                              b.day_realized, venue, shadow, b.day_dividends, positions, e.get("ts")))
        b.day_realized = b.day_dividends = b.day_fees = 0.0
        b.day_by, b.day_mark_by = {}, {}

    def _official_close(self, b: Book, e: dict) -> None:
        """Third audit, W-5: a closed session marked again at its official closing prices. Each position of that
        close with a price takes it; the close's invested value and both equity figures move by the difference, and
        the session after it starts where this one now closed. When it is the last close, the sleeves take the new
        mark too: by the same ratio, so a split booked since the close stays applied. Cash, shares, cost and the
        day's reported result do not change. A session this book never closed, a position without a price and a
        price that is not a positive number are left as they are; a second entry for the same session corrects the
        first.

        The figures are computed the way `_mark` computes them (the invested value as the sum over the positions,
        the venue equity as cash plus that sum, and, for the last close with nothing booked since, the reported
        equity as `Book.equity`), so a close marked again is, to the last bit, the close a `mark` at these prices
        would have been: the next session's equity arithmetic does not pick up a rounding difference."""
        session = str(e.get("session"))
        i = next((k for k, c in enumerate(b.closes) if c.session == session), None)
        if i is None:
            return
        c = b.closes[i]
        prices = {_key(k): float(v) for k, v in (e.get("prices") or {}).items() if v is not None}
        last = i == len(b.closes) - 1
        delta = 0.0
        for p in c.positions:
            key = (p["strategy"], p["symbol"])
            px, old = prices.get(key), float(p["mark"])
            if px is None or not (math.isfinite(px) and px > 0):
                continue
            delta += float(p["qty"]) * (px - old)
            p["mark"], p["priced"] = px, True
            s = b.sleeves.get(key) if last else None
            moved = 0.0
            if s is not None and s.mark is not None:
                was = s.mark
                s.mark = px if was == old or not old > 0 else was * px / old
                moved = s.qty * (s.mark - was)
            if last and (gap := moved - float(p["qty"]) * (px - old)):
                # R11-ENGINE-1: bought or sold since that close: those shares are measured against the new mark
                b.day_mark_by[key[0]] = b.day_mark_by.get(key[0], 0.0) + gap
        c.official = True
        if delta == 0.0:
            return
        c.invested = sum(p["qty"] * p["mark"] for p in c.positions)
        c.close_equity_venue = c.cash + c.invested
        c.close_equity += delta
        if last:
            fresh = b.equity({})  # what a `mark` at these prices gives now
            if abs(fresh - c.close_equity) < 1e-6:  # nothing was booked since the close
                c.close_equity = fresh
        else:
            b.closes[i + 1].start_equity = c.close_equity

    # ---------------------------------------------------------------- helpers
    @staticmethod
    def _sleeve(b: Book, strategy: str, symbol: str, session: str | None) -> Sleeve:
        key = (strategy, symbol)
        if key not in b.sleeves:
            known = None if session is None else str(session)[:10]
            b.sleeves[key] = Sleeve(strategy, symbol, opened=session, known=known, splits=[
                (x["on"], x["ratio"]) for x in b.splits.get(symbol, ()) if known is not None and x["on"] > known])
        return b.sleeves[key]

    @staticmethod
    def _seen(b: Book, e: dict) -> bool:
        ref = e.get("ref") or f"{e['symbol']}:{e['ex_date']}:{e.get('ratio')}:{e.get('per_share')}:{e.get('amount')}"
        if ref in b.booked:
            return True
        b.booked.add(ref)
        return False

    def snapshot(self, run_id) -> dict:
        b = self.book(run_id)
        return {"cash": b.cash, "sleeves": {f"{k[0]}|{k[1]}": asdict(s) for k, s in b.sleeves.items()},
                "closes": [{**asdict(c), "change": c.change} for c in b.closes]}


_NY = ZoneInfo("America/New_York")


def _imported_close(c: Mapping) -> Close:
    """E26-2: one closed session of an imported run, as Supabase's `ledger_day` row holds it (engine/takeover.py)."""
    f = {k: float(c.get(k) or 0.0) for k in ("start_equity", "close_equity", "close_equity_venue", "cash", "invested",
                                             "realized_venue", "pnl_venue", "pnl_shadow", "dividends")}
    return Close(str(c["session"]), f["start_equity"], f["close_equity"], f["close_equity_venue"], f["cash"],
                 f["invested"], f["realized_venue"], f["pnl_venue"], f["pnl_shadow"], f["dividends"],
                 [dict(p) for p in c.get("positions") or ()], c.get("ts"), bool(c.get("official", True)))


def fill_trade_day(body: Mapping) -> str:
    """#1181, T-3: the New York day a journalled fill traded on: its venue time (`ts`) when it has one, else its
    order's session ("" when neither is known)."""
    ts = body.get("ts")
    t = ts if isinstance(ts, datetime) else None
    if t is None and ts:
        try:
            t = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        except ValueError:
            t = None
    if t is not None:
        return str((t if t.tzinfo else t.replace(tzinfo=UTC)).astimezone(_NY).date())
    return str(body.get("session") or "")[:10]


def _ratio_after(recs: list[dict], r: dict) -> float:
    """The product of the ratios of `r` and the splits after it in `recs` (the shares one old share became)."""
    out, seen = 1.0, False
    for x in recs:
        seen = seen or x is r
        if seen and x is not r:
            out *= x["ratio"]
    return out


def in_split_terms(b: Book, body: Mapping) -> tuple[float, float]:
    """T-3 (fourth audit, seed 2797083388): (qty, px) of a fill entry as the ledger books it. A fill that traded
    before the ex-date of a split this book has already folded (a late activity of an execution before the split)
    is in pre-split terms at the venue: x the ratio of every such split, price / the same; the cash is unchanged.
    A fill folded before the split is multiplied by the split itself, so it is adjusted exactly once."""
    qty, px = float(body["qty"]), float(body["px"])
    day = fill_trade_day(body)
    if not day:
        return qty, px
    r = 1.0
    for x in b.splits.get(str(body.get("symbol")), ()):
        if day < x["on"]:
            r *= x["ratio"]
    return (qty * r, px / r) if r != 1.0 else (qty, px)


def _key(k) -> tuple[str, str]:
    if isinstance(k, tuple | list):
        return str(k[0]), str(k[1])
    strategy, _, symbol = str(k).partition("|")
    return strategy, symbol


def price_key(strategy: str, symbol: str) -> str:
    """How a mark entry names a sleeve in JSON."""
    return f"{strategy}|{symbol}"


# ---------------------------------------------------------------- corporate actions
@dataclass(frozen=True)
class Action:
    symbol: str
    ex_date: str
    kind: str  # "split" | "dividend"
    ratio: float | None = None  # split: new shares per old share
    per_share: float | None = None  # dividend per share (research: the daily store's table)
    amount: float | None = None  # dividend in dollars for the whole account (live: Alpaca's net amount)
    price: float | None = None  # split: price for cash in lieu of a fraction
    ref: str = ""
    row_ref: str = ""  # live split: the SPLIT row's id (`ref` is the split's own key, audit v1 #2)
    whole: bool = False  # live split (audit v1 #1): every sleeve ends whole, by `Ledger._split_whole`, at `price`
    kept: bool = False  # live split: the venue kept the account's fraction (sold by the engine as an order)

    def entry(self, run_id) -> tuple[str, dict]:
        body = {"run_id": run_id, "symbol": self.symbol, "ex_date": self.ex_date, "ref": self.ref}
        for k in ("ratio", "per_share", "amount", "price"):
            if getattr(self, k) is not None:
                body[k] = getattr(self, k)
        if self.row_ref:
            body["row_ref"] = self.row_ref
        if self.whole:
            body["whole"] = True
            body["kept"] = bool(self.kept)
        return self.kind, body


SPLIT_TYPES = ("forward_split", "reverse_split", "stock_dividend")


def actions_from_daily_store(df, session: str) -> list[Action]:
    """Research: the daily store's corporate-actions table (docs/ops/daily_bars.md) for one ex-date. Splits and
    stock dividends change the share count by `ratio`; cash dividends pay `cash` per share. Duplicates (`dup`) and
    information-only types (spin-offs, name changes) are skipped."""
    out = []
    if df is None or not len(df):
        return out
    for r in df.to_dict("records"):
        if bool(r.get("dup")) or str(r.get("ex_date"))[:10] != str(session):
            continue
        ref = f"daily:{r.get('id')}"
        if r.get("type") in SPLIT_TYPES and r.get("ratio"):
            out.append(Action(str(r["symbol"]), str(session), "split", ratio=float(r["ratio"]), ref=ref))
        elif r.get("type") == "cash_dividend" and r.get("cash"):
            out.append(Action(str(r["symbol"]), str(session), "dividend", per_share=float(r["cash"]), ref=ref))
    return out


# The `activity_types` the engine asks Alpaca for. Every code must be in Alpaca's documented request enum
# (`broker/alpaca.ALPACA_ACTIVITY_TYPES`, pinned by a test): one unknown code makes Alpaca refuse the whole request
# (#392: "invalid activity type: SSP", 422). A stock split is `SPLIT` in the API reference; `SSP` is only the
# older guide's name and is refused as a filter.
DIVIDEND_ACTIVITIES = ("DIV", "DIVNRA", "DIVFEE", "DIVROC", "DIVTXEX", "DIVCGL", "DIVCGS", "DIVFT", "DIVTW", "CGD")
SPLIT_ACTIVITIES = ("SPLIT",)
CORPORATE_ACTIVITIES = DIVIDEND_ACTIVITIES + SPLIT_ACTIVITIES
# #392: asked one group at a time when the combined request is refused, so one refused code never blanks the rest
CORPORATE_ACTIVITY_GROUPS = (("dividends", DIVIDEND_ACTIVITIES), ("splits", SPLIT_ACTIVITIES))
# a split row is read whichever name it comes back under (the guide's `SSP` or the reference's `SPLIT`)
SPLIT_ROW_TYPES = ("SPLIT", "SSP")


def share_row(r: Mapping) -> bool:
    """Is this activity one of shares: a split's row, or (R18-ENGINE-2) a stock dividend's, which Alpaca documents as
    `DIV` with the sub-type `SDIV` ("add qty shares to the position", net_amount 0)? Never a cash dividend."""
    return r.get("activity_type") in SPLIT_ROW_TYPES or (
        r.get("activity_type") == "DIV" and str(r.get("activity_sub_type") or "").upper() == "SDIV")


FEE_ACTIVITIES = ("FEE",)  # #238: Alpaca's fees charged apart from the fills (activity_sub_type TAF, SEC, CAT, ...)


def fees_from_activities(rows: Iterable[dict]) -> list[dict]:
    """#238: Alpaca's FEE activities as ledger `fee` bodies (without run_id): the net amount (negative), the date,
    the activity id as the ref (documented on every activity). A row without an id is named by its posting time,
    sub-type and amount instead; a row without either, or without an amount, is skipped (it could not be booked
    exactly once). A canceled one (status `canceled`) took no cash and is skipped too."""
    out = []
    for r in rows:
        if r.get("activity_type") not in FEE_ACTIVITIES or r.get("net_amount") in (None, ""):
            continue
        if str(r.get("status") or "executed").lower() == "canceled":  # Alpaca: executed | correct | canceled
            continue
        amount = float(r["net_amount"])
        if not math.isfinite(amount) or amount == 0:
            continue
        if r.get("id"):
            ref = f"alpaca:{r['id']}"
        elif r.get("created_at"):
            ref = f"alpaca-fee:{r['created_at']}:{r.get('activity_sub_type') or ''}:{r['net_amount']}"
        else:
            continue
        body = {"amount": amount, "date": str(r.get("date") or "")[:10], "ref": ref}
        if r.get("activity_sub_type"):
            body["sub_type"] = str(r["activity_sub_type"])
        out.append(body)
    return out


SPLIT_MATCH_DAYS = 5  # audit 3 (#822): a SPLIT row and the announced record of the same symbol, ex dates this close


def announced_split(announced: Mapping[str, Sequence[tuple]], symbol: str, day: str) -> float | None:
    """The announced ratio of `symbol`'s split nearest `day` (see `announced_split_on`); None when none."""
    hit = announced_split_on(announced, symbol, day)
    return None if hit is None else hit[1]


def split_ex_date(e: Mapping) -> str:
    """Audit 6, E46-4 (#1548): the ex-date of a journalled `split` entry, as the ledger applies it. A live split is
    matched to Alpaca's announced record within `SPLIT_MATCH_DAYS` (`announced_split_on`) and keyed by the ANNOUNCED
    ex-date (`ref` split:<symbol>:<ex date>:<ratio>), while its `ex_date` is the SPLIT row's `date`, which Alpaca
    documents only as "the date on which the activity occurred or on which the transaction associated with the
    activity settled" (its corporate-action events are processed the evening before the ex-date). Every reader of
    a split's day (the send step's prices, the resize and reduction checks, the flatten's wait) takes it from here,
    so they agree with the ledger's fold. Other entries (research, older inferred splits): their `ex_date`."""
    ref = str(e.get("ref") or "")
    if ref.startswith("split:") and ref.count(":") >= 3:
        on = ref.split(":")[-2]
        if len(on) == 10:
            return on
    return str(e.get("ex_date") or "")[:10]


def split_key(symbol: str, on: str, ratio: float) -> str:
    """Audit v1 #2: the booking key of one announced split. Any number of SPLIT rows of it book once."""
    return f"split:{symbol}:{str(on)[:10]}:{float(ratio):g}"


def announced_split_on(announced: Mapping[str, Sequence[tuple]], symbol: str,
                       day: str) -> tuple[str, float] | None:
    """The announced ratio (new shares per old share) of `symbol`'s split nearest the SPLIT row's `day`, within
    SPLIT_MATCH_DAYS; None when the record names none. R17-QA-1: a stock dividend's third field is the day its shares
    arrive, weeks after the ex-date: the row may be dated by either. What is returned is always the ex-date."""
    best = None
    for on, ratio, *paid in announced.get(symbol) or ():
        try:
            gap = min(abs((date.fromisoformat(str(d)[:10]) - date.fromisoformat(day)).days) for d in (on, *paid))
        except ValueError:
            continue
        if gap <= SPLIT_MATCH_DAYS and ratio > 0 and math.isfinite(ratio) and (best is None or gap < best[0]):
            best = (gap, float(ratio), str(on)[:10])
    return None if best is None else (best[2], best[1])


def actions_from_activities(rows: Iterable[dict], ledger_qty: Mapping[str, float],
                            broker_qty: Mapping[str, float],
                            announced: Mapping[str, Sequence[tuple[str, float]]] | None = None,
                            unbooked: list | None = None) -> list[Action]:
    """Live: Alpaca's non-trade account activities. A dividend books its `net_amount` (withholding and fees are
    their own negative rows). Alpaca does not document the fields of a split row (SPLIT, formerly SSP), so the
    ratio is never read from it.
    Audit 3 (#822, #831): with `announced` (symbol -> [(ex date, ratio)], Alpaca's corporate-actions record of
    the last days, `corp_guard.RecentActions`), a split is booked at its ANNOUNCED ratio, and a SPLIT row the
    record does not name is not booked (appended to `unbooked` as (symbol, day, why)): the drift check then stops
    entries and says why, and the next read books it once the record is there. Inferring the ratio from the
    broker's share count over the ledger's was wrong whenever anything else had moved the venue's shares (a
    resting fail-safe stop that sold part of the position at the open: seeds 796779451, 796779001, 796863339).
    Without `announced` (no record wired: older callers and tests) the inference stays: the broker's share count
    after the split over the ledger's before; with either count unknown the split is not booked."""
    out = []
    for r in rows:
        t, sym = r.get("activity_type"), r.get("symbol")
        if not sym:
            continue
        ref, day = f"alpaca:{r.get('id')}", str(r.get("date") or "")[:10]
        shares = share_row(r)
        if t in DIVIDEND_ACTIVITIES and not shares and r.get("net_amount") is not None:
            try:  # #545: a net_amount that is not a finite number is not booked (as fees_from_activities)
                amount = payloads.dividend_amount(r)
            except PayloadError as e:
                log.error("dividend activity %s of %s not booked: %s", r.get("id"), sym, e)
                continue
            out.append(Action(sym, day, "dividend", amount=amount, ref=ref))
        elif shares and announced is not None:
            hit = announced_split_on(announced, sym, day)
            if hit is None:
                if unbooked is not None:
                    unbooked.append((sym, day, "Alpaca's corporate-actions record names no split of this symbol "
                                               f"within {SPLIT_MATCH_DAYS} days"))
            elif float(ledger_qty.get(sym) or 0) > 0 and hit[1] != 1.0:
                # audit v1 #2: keyed by the split, not the row: two rows of one split book it once
                out.append(Action(sym, day, "split", ratio=hit[1], ref=split_key(sym, *hit), row_ref=ref))
        elif shares:
            before, after = float(ledger_qty.get(sym) or 0), float(broker_qty.get(sym) or 0)
            if before > 0 and after > 0 and after != before:
                out.append(Action(sym, day, "split", ratio=after / before, ref=ref))
    return out
