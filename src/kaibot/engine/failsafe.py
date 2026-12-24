"""Overnight-safe fail-safes (S80, issue #120; decision 15 sections 4 and 6; audit B1 items 7 and 8). Pure.

When the engine is silent, the watchdog (engine/watchdog.py) and the database dead-man (migration 0019) no longer
sell the whole account. Both follow one plan, built here from what the broker says (positions, open orders) and
what the book says (which sleeve holds which shares, at which stop):

1. cancel every open ENTRY order of Kaibot not yet completely filled (a partly filled one has its rest cancelled):
   a buy whose client order id starts with `kb`, the intraday `kb-<run>-<signal>-<n>` and the order manager's
   `kb<run>-<strategy>-<symbol>-...`;
2. verify that every multi-day sleeve has its protective stop resting at the broker, and re-create a missing one
   (a GTC stop sell, whole shares, at the sleeve's last known stop; if none is known or it is not below the last
   price, `EMERGENCY_STOP_PCT` below the last price), never for more shares than the position has free;
3. raise the alarm (the caller writes the halt and the event);
4. at the close minus 5 minutes (watchdog) or 4 minutes (dead-man), sell only the INTRADAY shares: the shares of
   a symbol that no multi-day sleeve explains. With no multi-day shares anywhere this is exactly the old flatten.
   Seed 772049902 (14 Dec 2026): except a symbol with a REVERSE split in the last SPLIT_HOLD_DAYS days whose venue
   count differs from the book's (a paper split not applied yet: the venue's excess does not exist); it is held with
   an alarm. Reverse: the ratio the ledger booked is below 1; for a split only the venue posted (no ratio on its
   SPLIT row) the venue's own prices tell (`split_reverse_like`), and with no usable price it is held too. A forward
   split left unapplied shows FEWER shares than exist: selling them is no wrong order (seed 2797244405), as before.
   The watchdog applies this; the database dead-man (its SQL in migrations/) does not know the splits yet.

Which shares are multi-day, per symbol: the larger of what the book says (the local journal, else the ledger rows in
Supabase) and what the multi-day stops at the broker cover (their client ids name the strategy and the symbol), and
never more than the broker holds. Fail closed: a position that neither the book nor a multi-day stop explains is
treated as intraday, so an unprotected position nobody can attribute is not carried over the close.

The SQL in migrations/0019_deadman_overnight.sql implements the same plan; tests/test_failsafe_drills.py runs both on
the same accounts and compares them.
"""

from __future__ import annotations

import logging
import math
import re
import sqlite3
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from kaibot.risk.gate import GAP_SCENARIO_PCT

log = logging.getLogger("kaibot.failsafe")

# M9 1.6, both in the engine's data directory (next to journal.sqlite):
CANCELS_FILE = "watchdog_cancels.jsonl"  # the watchdog appends a line before each entry cancel; the engine reads it
# Audit 2, 5.13 (#693, #529's watchdog half): the watchdog appends a line after each position close it made (the venue
# order id `close_position` answered with); the engine books such a sale against shares the ledger holds (or comes to
# hold: a buy whose activity came late), instead of leaving a fill on an unknown order for the owner to accept
CLOSES_FILE = "watchdog_closes.jsonl"
PID_FILE = "engine.pid"  # the engine writes {"pid", "host"} at start; the watchdog checks the process

EMERGENCY_STOP_PCT = GAP_SCENARIO_PCT  # 10%: the gap the book is sized to survive (risk/gate.py)
OPEN_STATES = frozenset({"new", "accepted", "pending_new", "partially_filled", "held", "accepted_for_bidding",
                         "pending_replace"})
LEG_OPEN = frozenset({"new", "held", "accepted", "pending_new"})
# the order manager's client ids (engine/orders.client_order_id): kb<run>-<strategy>-<symbol>-<yyyymmdd>-<purpose>-<n>
COID = re.compile(r"^kb(\d+)-([A-Za-z0-9_.]+)-([A-Za-z0-9_.]+)-(\d{8})-([A-Za-z0-9_.]+)-(\d+)$")
# the stops the fail-safes re-create: kbwd-... (watchdog), kbdm-... (database dead-man, migration 0019)
FAILSAFE_COID = re.compile(r"^kb(wd|dm)-([A-Za-z0-9_.]+)-([A-Za-z0-9_.]+)-(\d{8,14})-([A-Za-z0-9_.]+)$")
EPS = 1e-9
# Audit 3 E-7 (#855): the purpose part of a fail-safe's SALE of intraday shares, kbdm-intraday-<symbol>-<session>-x.g<n>
# (#585: the watchdog and the dead-man, migration 0044, send it under the same id; before 0044 `-x` with a timestamp)
SALE_PURPOSE = re.compile(r"^x(\.g\d+)?$")
# Soak seed 772049902 (14 Dec 2026): how long after a split's ex-date a symbol whose venue count differs from the book
# is not sold by the flatten. The paper venue may leave a split unapplied until support corrects it by hand
# (#1179/#1180; commands.SPLIT_CREDIT_WAIT_DAYS is the same wait for "Flatten and stop"): shares the venue shows
# beyond the book's after a reverse split do not exist in post-split terms, and selling them is a wrong order
SPLIT_HOLD_DAYS = 10
# Seed 772049902: a split only the venue posted carries no ratio. An unapplied reverse split leaves the venue's average
# entry price on the old basis and its current price on the new one, current / entry = 1 / ratio (2 for 1-for-2);
# an unapplied forward split gives 1 / ratio below 1 (0.5 for 2-for-1), an applied one about 1. Entry / current
# below this is taken as reverse-like (also a stock up a third since its entry: then held too, never sold wrongly)
SPLIT_REVERSE_PRICE = 0.75


def clean(x) -> str:
    """As engine/orders.client_order_id writes a name into a client id."""
    return re.sub(r"[^A-Za-z0-9_.]", "", str(x))


def is_failsafe_sale(coid: str | None, symbol: str | None) -> bool:
    """Audit 3 E-7 (#855): `coid` is a fail-safe's sale of `symbol`'s intraday shares, the shared id of the watchdog
    and the dead-man (kbdm-intraday-<symbol>-<session>-x.g<n>; kbwd- and the pre-0044 `-x` read too). A stop
    (`dmstop`), an engine id, an owner's order or another symbol's sale is not one."""
    m = FAILSAFE_COID.match(str(coid or ""))
    return bool(m and symbol and m.group(2) == "intraday" and m.group(3) == clean(symbol)[:12]
                and SALE_PURPOSE.match(m.group(5)))


# The protective stop each rule's pre-registration declares, in ATR(20) below the entry (None: the rule has none).
# Moved here from engine/live_daily.py (which imports it, the same dict) for audit 6, E36-2 (#1539): the fail-safes
# place a stop only on a sleeve whose rule has one.
PREREG_STOP_ATR: dict[str, float | None] = {"trend_momentum": None, "mom_12_1_band": None,
                                            "mom_12_1_band_nofilter": None, "own_rule": None}


def exit_kind(rule: str) -> str:
    """How a rule's positions leave (Product, 18 Nov 2026, for the dashboard's stop alarm): "target_list" when its
    pre-registration has no protective stop (the position is sold when it drops out of the rule's target list, so a
    missing broker stop is expected), "broker_stop" when it has one (a missing stop is a real alarm). An unknown rule
    is "broker_stop" (fail closed: its sleeve is shown as wanting a stop)."""
    base = rule.split("~", 1)[0]
    return "target_list" if base in PREREG_STOP_ATR and PREREG_STOP_ATR[base] is None else "broker_stop"


def wants_stop(strategy: str) -> bool:
    """Audit 6, E36-2 (#1539; backend-quant's choice, see the PR): a fail-safe places a protective stop on a sleeve
    only when its rule's pre-registration has one. A rule that exits by its target list gets none: an emergency stop
    10% below the last price is an exit the rule was never tested with, it sells at market into a gap (the scenario
    the book is sized to survive, risk/gate.GAP_SCENARIO_PCT), and it rests at the venue after the engine is back."""
    return exit_kind(strategy) != "target_list"


def multi_day_names() -> tuple[str, ...]:
    from kaibot.strategies import registry

    return tuple(sorted({s.name for s in registry.MULTI_DAY}
                        | set(registry.registered_multi_day())))


def is_multi_day(strategy: str | None, names: Iterable[str] | None = None) -> bool:
    """A strategy (or the strategy part of a client id) that holds across sessions. Neighbours of a rule
    (`trend_momentum~reg60`) count as the rule."""
    if not strategy:
        return False
    s = clean(strategy)
    return any(s.startswith(clean(n)) for n in (names if names is not None else multi_day_names()))


def parse_coid(coid: str | None) -> tuple[str, str, str] | None:
    """(strategy, symbol, purpose) of an order manager client id; None for anything else."""
    m = COID.match(str(coid or "")) or FAILSAFE_COID.match(str(coid or ""))
    return (m.group(2), m.group(3), m.group(5)) if m else None


@dataclass(frozen=True)
class SleeveView:
    strategy: str
    symbol: str
    qty: float
    stop: float | None = None  # the sleeve's protective stop price, if known
    # #344: opened in its own row's session (a planned or just-bought buy): never a holding renamed overnight
    opened_today: bool = False


@dataclass
class BookView:
    """Who holds what, as the fail-safes see it. `source`: journal | store | none."""

    sleeves: list[SleeveView] = field(default_factory=list)
    source: str = "none"
    run_id: int | None = None
    # seed 772049902: symbol -> the ratio (new per old) of the split the ledger booked in the last SPLIT_HOLD_DAYS
    # days (`recent_splits`; the smallest when several)
    split_names: Mapping[str, float] = field(default_factory=dict)

    def multi_day(self, names: Iterable[str] | None = None) -> list[SleeveView]:
        return [s for s in self.sleeves if s.qty > EPS and is_multi_day(s.strategy, names)]


@dataclass(frozen=True)
class StopOrder:
    strategy: str
    symbol: str
    qty: int
    stop: float
    why: str  # "known stop" | "emergency: ..."


@dataclass
class Plan:
    cancel: list[dict] = field(default_factory=list)  # entry orders to cancel: {id, symbol}
    stops: list[StopOrder] = field(default_factory=list)
    close: list[str] = field(default_factory=list)  # symbols with intraday shares only: close the position
    sell: list[tuple[str, int, list[str]]] = field(default_factory=list)  # (symbol, intraday shares, orders to cancel)
    multi_day: dict[str, float] = field(default_factory=dict)  # symbol -> shares kept over the close
    unprotected: dict[str, float] = field(default_factory=dict)  # symbol -> multi-day shares no stop could cover
    # seed 772049902: symbol -> the venue's shares the flatten did not sell (a recent split, counts differ)
    split_held: dict[str, float] = field(default_factory=dict)
    # E36-7 (#1544): symbol -> shares the flatten did not sell although no multi-day sleeve explains them (the
    # intraday path is off, or the book is unknown)
    unexplained: dict[str, float] = field(default_factory=dict)
    alarms: list[str] = field(default_factory=list)

    def summary(self) -> dict:
        return {"cancel": [o["symbol"] for o in self.cancel],
                "stops": [{"strategy": s.strategy, "symbol": s.symbol, "qty": s.qty, "stop": s.stop, "why": s.why}
                          for s in self.stops],
                "close": list(self.close), "sell": [{"symbol": s, "qty": q} for s, q, _ in self.sell],
                "multi_day": {k: round(v, 6) for k, v in self.multi_day.items()},
                "unprotected": {k: round(v, 6) for k, v in self.unprotected.items()}, "alarms": list(self.alarms)}


def is_entry(o: dict) -> bool:
    """An open Kaibot buy not yet completely filled: an entry (intraday) or a target purchase (multi-day). A partly
    filled one counts (as before S80): cancelling its rest only takes risk off, and the shares already filled keep
    their bracket legs (intraday) or get their protective stop (multi-day). `filled_at` is set only by the fill
    that completes an order (Alpaca, SimBroker)."""
    return (o.get("side") == "buy" and str(o.get("client_order_id") or "").startswith("kb")
            and o.get("status") in OPEN_STATES and not o.get("filled_at"))


def _left(o: dict) -> float:
    return max(float(o.get("qty") or 0) - float(o.get("filled_qty") or 0), 0.0)


def _open_sells(orders: Iterable[dict], symbol: str) -> list[dict]:
    """Working sell orders and legs on `symbol` (each holds shares at the venue)."""
    out = []
    for o in orders:
        if o.get("symbol") != symbol:
            continue
        if o.get("side") == "sell" and o.get("status") in OPEN_STATES:
            out.append(o)
        for leg in o.get("legs") or []:
            if leg.get("side", "sell") == "sell" and leg.get("status") in LEG_OPEN and o.get("status") == "filled":
                out.append({**leg, "symbol": symbol, "qty": leg.get("qty") or o.get("filled_qty") or o.get("qty")})
    return out


def _md_stop(o: dict, names) -> tuple[str, str] | None:
    """(strategy, symbol) of a resting multi-day protective stop, from its client id."""
    if o.get("type") not in ("stop", "stop_limit") or o.get("side") != "sell":
        return None
    p = parse_coid(o.get("client_order_id"))
    return (p[0], p[1]) if p is not None and is_multi_day(p[0], names) else None


SPLIT_RATIOS = (2.0, 3.0, 4.0, 5.0, 6.0, 8.0, 10.0, 15.0, 20.0, 1.5)  # #291: forward splits (3-for-2 the smallest)


def split_like(have: float, book: float) -> float | None:
    """#291: the broker's shares over the book's when that is a split's ratio (forward, or its inverse for a reverse
    split, whole shares, +-1 share for cash in lieu); None otherwise. Without a record the fail-safes cannot know
    a split happened; a split ratio is the only case where they keep shares the book does not explain. Any other
    excess is intraday, as decision 15's plan says (one stock held both ways)."""
    if book <= EPS or have <= EPS:
        return None
    for r in SPLIT_RATIOS:
        for x in (r, 1.0 / r):
            if abs(have - math.floor(book * x + EPS)) <= 1.0 + EPS and abs(have - book) >= 1.0 - EPS:
                return x
    return None


def plan(positions: Mapping[str, dict], orders: list[dict], book: BookView | None, *, flatten: bool,
         names: Iterable[str] | None = None, split_names: Iterable[str] = (),
         sell_unexplained: bool = True) -> Plan:
    """The fail-safe plan for a silent engine. `positions`: the broker's, by symbol (qty, current_price); `orders`:
    its open orders (Alpaca shape, legs nested); `flatten`: it is the close minus 5 (or 4) minutes.
    `split_names`: symbols the venue posted a split for in the last SPLIT_HOLD_DAYS days (ratio unknown; the book's
    own `split_names` carry theirs): at the flatten, such a symbol whose split is reverse (`split_reverse_like`) and
    whose venue count differs from the book's is not sold (seed 772049902: the paper venue's unapplied reverse
    split), it is held with an alarm.
    Audit 6, E36-7 / B6-5 (#1544, #1521): the flatten sells shares no multi-day sleeve explains only while
    `sell_unexplained` (the intraday path is on: config/profiles.yaml `intraday.enabled`) and the book is known
    (a book of source "none", or None, would make every position look intraday). Otherwise nothing is sold: such
    shares are listed in `unexplained` and in an alarm.
    E36-2 (#1539): a stop is planned only for a sleeve whose rule has one (`wants_stop`)."""
    names = tuple(names if names is not None else multi_day_names())
    book_known = book is not None and book.source != "none"
    booked_splits = dict(book.split_names) if book is not None else {}
    venue_splits = set(split_names)
    out = Plan()
    out.cancel = [{"id": o["id"], "symbol": o.get("symbol")} for o in orders if is_entry(o)]
    canceled = {o["id"] for o in out.cancel}
    live = [o for o in orders if o.get("id") not in canceled]
    sleeves = book.multi_day(names) if book is not None else []
    # #291: a multi-day symbol gone at the broker (a symbol change while the engine was down?): an unexplained
    # position holding exactly its shares is taken as the renamed holding and kept, never closed as intraday
    # (#344: only sleeves held over a close: one opened today, e.g. a planned buy that never filled, is not gone; its
    # book row still explains its own symbol)
    booked = {s.symbol for s in sleeves}
    book_qty: dict[str, float] = {}
    for s in sleeves:
        if not s.opened_today:
            book_qty[s.symbol] = book_qty.get(s.symbol, 0.0) + s.qty
    gone = {sym: q for sym, q in book_qty.items() if float((positions.get(sym) or {}).get("qty") or 0) <= EPS}
    renamed: dict[str, str] = {}
    for sym in sorted(positions):
        if sym in booked or _open_sells(live, sym):
            continue
        have = float(positions[sym].get("qty") or 0)
        old = next((o for o, q in sorted(gone.items()) if abs(q - have) <= EPS and o not in renamed.values()), None)
        if old is not None:
            renamed[sym] = old
    for sym in sorted(positions):
        p = positions[sym]
        have = float(p.get("qty") or 0)
        if have <= EPS:
            continue
        sells = _open_sells(live, sym)
        md_orders = {}
        for o in sells:
            k = _md_stop(o, names)
            if k is not None:
                md_orders.setdefault(clean(k[0]), []).append(o)
        covered = {s: sum(_left(o) for o in os) for s, os in md_orders.items()}
        mine = [s for s in sleeves if s.symbol == sym]
        book_md = sum(s.qty for s in mine)
        md = min(max(book_md, sum(covered.values())), have)
        if sym in renamed:
            md = have
            mine = [s for s in sleeves if s.symbol == renamed[sym]]  # #291 QA: its stop went with the old symbol
            out.alarms.append(f"{sym}: {have:g} shares, no book row, and {renamed[sym]} with the same shares is gone "
                              f"at the broker (a symbol change?): kept as multi-day, not sold")
        # #291: the broker's count differs from the book's (a split or a spin-off went ex while the engine was
        # down: the book is on yesterday's basis). Shares that nothing explains (no intraday leg holds them) are
        # kept as multi-day, and stops cover at most the broker's shares
        other = sum(_left(o) for o in sells if _md_stop(o, names) is None)
        split = split_like(have, book_md)
        if split is not None:
            md = have - other if split > 1 else min(md, have)
            out.alarms.append(f"{sym}: the broker holds {have:g} shares, the book {book_md:g}, a {split:g} ratio (a "
                              f"split today?): {md:g} kept as multi-day, nothing of them sold")
        free = max(have - sum(_left(o) for o in sells), 0.0)
        # #291: on a split or a renamed holding the book is on yesterday's basis: a stop covers the sleeve's shares
        # times the ratio, never more than the shares kept (no false alarm after a reverse split), and the book's
        # stop price (the old basis, or another symbol's) is not used: the emergency stop below the last price is
        rebased = split is not None or sym in renamed
        scale = split if split is not None else 1.0
        cap = int(math.floor(md + EPS)) if rebased else 10 ** 12
        last = float(p.get("current_price") or 0) or None
        for s in mine:
            if not wants_stop(s.strategy):  # E36-2: the rule has no stop by design; its shares stay multi-day
                continue
            want = int(math.floor(s.qty * scale + EPS)) - int(math.floor(covered.get(clean(s.strategy), 0.0) + EPS))
            want = min(want, cap - int(math.floor(sum(covered.values()) + EPS)))
            if want < 1:
                continue
            q = min(want, int(math.floor(free + EPS)))
            px, why = _stop_price(None if rebased else s.stop, last)
            if q >= 1 and px is not None:
                out.stops.append(StopOrder(s.strategy, sym, q, px, why))
                free -= q
                cap -= q
            if q < want or px is None:
                miss = want - (q if px is not None else 0)
                out.unprotected[sym] = out.unprotected.get(sym, 0.0) + miss
                out.alarms.append(f"{sym} ({s.strategy}): {miss} multi-day shares without a protective stop "
                                  f"({'no price known' if px is None else 'shares held by other orders'})")
        if md > EPS:
            out.multi_day[sym] = md
        intraday = int(math.floor(have - md + EPS))
        if not flatten or intraday < 1:
            continue
        if abs(have - book_md) > EPS and split_reverse_like(sym, p, booked_splits, venue_splits):
            # seed 772049902: a reverse split in the last days and the venue's count is not the book's: the excess
            # may be a paper split support has not corrected (shares that do not exist): never sold by a fail-safe
            out.split_held[sym] = have
            out.alarms.append(f"{sym}: the broker holds {have:g} shares, the book {book_md:g}, and {sym} split in the "
                              f"last {SPLIT_HOLD_DAYS} days (a paper split not applied yet?): nothing sold at the "
                              f"flatten; the owner checks the position")
            continue
        if not sell_unexplained or not book_known:
            # E36-7 (#1544): with the intraday path off nothing legitimate is intraday (the shares nobody explains
            # are multi-day shares the book does not show yet, or the owner's), and with the book unknown every
            # position would look intraday: nothing is sold, the alarm lists the shares
            out.unexplained[sym] = float(intraday)
            continue
        if md <= EPS:
            out.close.append(sym)
        else:  # keep the multi-day shares and their stops; free and sell the rest
            others = [o["id"] for o in sells if _md_stop(o, names) is None and o.get("id")]
            out.sell.append((sym, intraday, others))
    if not book_known:
        out.alarms.append("book unknown: multi-day shares taken from the resting multi-day stops only")
    if out.unexplained:
        why = "the book is unknown" if not book_known else "the intraday path is off"
        out.alarms.append(f"close minus 5 min: shares no multi-day sleeve explains NOT sold ({why}): "
                          + ", ".join(f"{k} {v:g}" for k, v in sorted(out.unexplained.items()))
                          + "; the owner checks them")
    return out


def split_reverse_like(sym: str, position: Mapping, booked: Mapping[str, float], venue: Iterable[str]) -> bool:
    """Seed 772049902: `sym` had a split in the last SPLIT_HOLD_DAYS days that may leave the venue showing shares
    that do not exist (a reverse split the paper venue has not applied). The ledger's booked ratio decides; for a
    split only the venue posted, its prices (SPLIT_REVERSE_PRICE); no usable price: True (held, never sold wrongly).
    No recent split, or a forward one: False (the flatten as before)."""
    if sym in booked:
        return float(booked[sym]) < 1 - EPS
    if sym not in set(venue):
        return False
    try:
        entry, last = float(position.get("avg_entry_price") or 0), float(position.get("current_price") or 0)
    except (TypeError, ValueError):
        return True
    if not (entry > 0 and last > 0 and math.isfinite(entry) and math.isfinite(last)):
        return True
    return entry / last < SPLIT_REVERSE_PRICE


def _stop_price(stop: float | None, last: float | None) -> tuple[float | None, str]:
    if stop is not None and stop > 0 and (last is None or stop < last):
        return round(float(stop), 2), "known stop"
    if last is None:
        if stop is not None and stop > 0:
            return round(float(stop), 2), "known stop (no last price)"
        return None, "no stop and no last price"
    px = math.floor(last * (1 - EMERGENCY_STOP_PCT / 100) * 100) / 100
    return px, (f"emergency: {EMERGENCY_STOP_PCT:g}% below the last price "
                + ("(no stop known)" if stop is None else f"(stop {stop:g} not below the last price {last:g})"))


# ---------------------------------------------------------------- the book, read without the engine


class ReadOnlyJournal:
    """The engine's local journal (engine/journal.py), opened read-only: the watchdog never writes to it."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def entries(self, after: int = 0, kinds: tuple[str, ...] | None = None, limit: int | None = None) -> list:
        import json

        if not self.path.exists():
            raise FileNotFoundError(self.path)
        from kaibot.engine.journal import SUM_COLUMNS, checked, entry_has_sums

        db = sqlite3.connect(f"file:{self.path}?mode=ro", uri=True, timeout=2.0)
        try:
            # #496: a journal with checksums is checked here too (a changed entry raises, and the watchdog reads
            # the ledger rows in Supabase instead); a file from before them reads as it always did. #770: only a
            # file that is one; a damaged schema that hides the `sum` column raises JournalCorrupt, not unchecked
            sums = entry_has_sums(db)
            # #543: `not indexed`: a damaged kind index must not hide an entry from the watchdog, which opens no
            # `Journal` and so runs no structure check; the scan reads the rows the checksums protect
            q, args = (f"select {SUM_COLUMNS if sums else 'seq, ts, kind, body'} from entry not indexed "
                       "where seq > ?", [after])
            if kinds:
                q += f" and kind in ({','.join('?' * len(kinds))})"
                args += list(kinds)
            q += " order by seq"
            rows = db.execute(q, args).fetchall()
            if sums:
                r = db.execute("select v from meta where k = 'checksum_from'").fetchone()
                return checked(rows, int(r[0]) if r else 1)
        finally:
            db.close()
        return [(s, ts, k, json.loads(b)) for s, ts, k, b in rows]

    def last_ts(self) -> datetime | None:
        """When the engine last appended an entry (M9 1.6): its sign of life on this disk, with Supabase or without.
        None: no file, no entry, or unreadable."""
        if not self.path.exists():
            return None
        try:
            db = sqlite3.connect(f"file:{self.path}?mode=ro", uri=True, timeout=2.0)
            try:
                row = db.execute("select ts from entry order by seq desc limit 1").fetchone()
            finally:
                db.close()
            if not row or not row[0]:
                return None
            t = datetime.fromisoformat(str(row[0]).replace("Z", "+00:00"))
            return t if t.tzinfo else t.replace(tzinfo=UTC)
        except Exception:
            log.exception("journal's last write unreadable")
            return None


def watchdog_cancels(path: str | Path | None) -> set[str]:
    """M9 1.6: the venue order ids and client order ids of the buys the watchdog cancelled, from the local file it
    appends to before each cancel (engine/watchdog.py, CANCELS_FILE). A cancel of ours, not the venue's: the
    carry-over sends such a buy again (engine/daily.ended_buys). No file, or a torn last line: what can be read."""
    import json

    out: set[str] = set()
    if path is None:
        return out
    try:
        lines = Path(path).read_text().splitlines()
    except OSError:
        return out
    for line in lines:
        try:
            b = json.loads(line)
        except ValueError:
            continue
        if isinstance(b, dict):
            out.update(str(b[k]) for k in ("order_id", "client_order_id") if b.get(k))
    return out


def watchdog_closes(path: str | Path | None) -> dict[str, dict]:
    """Audit 2, 5.13 (#693): the venue order ids of the position closes the watchdog made, from the local file it
    appends to after each close (engine/watchdog.py, CLOSES_FILE): order id -> {symbol, ts}; since audit 3 E-7
    (#855) also its partial sales, with their shared fail-safe id (`client_order_id`). A close whose answer
    was lost (no order id) is not there: its fill stays a fill on an unknown order, for the owner. No file, or a
    torn last line: what can be read."""
    import json

    out: dict[str, dict] = {}
    if path is None:
        return out
    try:
        lines = Path(path).read_text().splitlines()
    except OSError:
        return out
    for line in lines:
        try:
            b = json.loads(line)
        except ValueError:
            continue
        if isinstance(b, dict) and b.get("order_id") and b.get("symbol"):
            out[str(b["order_id"])] = {"symbol": str(b["symbol"]), "ts": b.get("ts"),
                                       **({"client_order_id": str(b["client_order_id"])}
                                          if b.get("client_order_id") else {})}
    return out


def stops_from_journal(journal) -> dict[tuple[str, str], float]:
    """The last protective stop price the order manager sent per (strategy, symbol), whatever became of it."""
    from kaibot.engine.orders import OM_KINDS, OrderManager

    om = OrderManager(None, _Entries(journal.entries(kinds=OM_KINDS)), lambda: None)  # a fold only: nothing is sent
    out: dict[tuple[str, str], float] = {}
    for r in sorted(om.orders.values(), key=lambda r: r.created or ""):
        if (r.purpose == "stop" or (r.type == "stop" and r.side == "sell")) and r.stop:
            out[(r.strategy, r.symbol)] = float(r.stop)
    return out


class _Entries:
    def __init__(self, rows: list) -> None:
        self.rows = rows

    def entries(self, kinds=None, **_):
        return [r for r in self.rows if kinds is None or r[2] in kinds]


def pending_from_journal(journal, today) -> dict[tuple[str, str], float]:
    """Follow-up of #333: shares TODAY's (ET date) daily-path buys may have added that the ledger has not booked: an
    open order's whole rest (the engine may have died before it filled), a finished order's reported fills not yet
    booked. Orders of earlier sessions are DAY orders that have expired: never counted. Protective stops and sales
    are not buys."""
    from kaibot.engine.orders import OM_KINDS, OrderManager

    om = OrderManager(None, _Entries(journal.entries(kinds=OM_KINDS)), lambda: None)  # a fold only: nothing is sent
    out: dict[tuple[str, str], float] = {}
    for r in om.orders.values():
        if r.session != str(today) or r.side != "buy" or r.purpose in ("stop", "entry") or not parse_coid(r.coid):
            continue
        left = (r.qty - r.booked) if r.open else (r.cum - r.booked)
        if left > EPS:
            out[(r.strategy, r.symbol)] = out.get((r.strategy, r.symbol), 0.0) + left
    return out


def recent_splits(journal, run_id: int | None, today: date, days: int = SPLIT_HOLD_DAYS) -> dict[str, float]:
    """Seed 772049902: symbol -> ratio (new shares per old; the smallest when several) of the splits `run_id`'s
    ledger booked with an ex-date in the last `days` days (the journal's `split` rows; the ex-date from the row or
    its `split:<symbol>:<ex date>:<ratio>` key). A row without a usable ratio counts as 0 (reverse: held). Never
    raises: unreadable is none."""
    out: dict[str, float] = {}
    try:
        since = str(today - timedelta(days=days))
        for _, _, _, x in journal.entries(kinds=("split",)):
            sym, ref = x.get("symbol"), str(x.get("ref") or "")
            on = str(x.get("ex_date") or "")[:10] or (ref.split(":")[2] if ref.startswith("split:")
                                                       and ref.count(":") >= 3 else "")
            if x.get("run_id") != run_id or not sym or not on or on < since:
                continue
            try:
                r = float(x.get("ratio"))
                r = r if r > 0 and math.isfinite(r) else 0.0
            except (TypeError, ValueError):
                r = 0.0
            out[str(sym)] = min(out.get(str(sym), r), r)
        return out
    except Exception:
        log.exception("the journal's split rows are unreadable: no recent split known from the book")
        return {}


def book_from_journal(journal, run_id: int | None = None, today=None) -> BookView:
    """The ledger's sleeves of `run_id` (default: the last run the journal opened) with their stops; with `today`
    (the ET date), plus the shares today's daily-path buys may have added unbooked (`pending_from_journal`)."""
    from kaibot.engine.ledger import LEDGER_KINDS, Ledger

    rows = journal.entries(kinds=LEDGER_KINDS)
    lg = Ledger.fold(rows)
    if run_id is None:
        runs = [int(r[3]["run_id"]) for r in rows if r[2] == "run"]
        run_id = runs[-1] if runs else None
    b = lg.book(run_id)
    if b is None:
        return BookView([], "journal", run_id)
    stops = stops_from_journal(journal)
    qty = {k: float(s.qty) for k, s in b.sleeves.items() if s.qty > EPS}
    held = set(qty)  # #344: a sleeve only today's buys make (not booked yet) is opened today
    for k, q in (pending_from_journal(journal, today) if today is not None else {}).items():
        qty[k] = qty.get(k, 0.0) + q
    return BookView([SleeveView(k[0], k[1], q, stops.get(k), opened_today=k not in held) for k, q in qty.items()],
                    "journal", run_id,
                    split_names=recent_splits(journal, run_id, today) if today is not None else {})


def book_from_store(store) -> BookView:
    """The ledger rows Supabase has (migration 0018): the active run's positions at its last session close."""
    runs = [r for r in store.select("run", {"status": "in.(running,paused)", "order": "id.desc", "limit": "1"})]
    if not runs:
        return BookView([], "store", None)
    rid = runs[0]["id"]
    last = store.select("ledger_position", {"run_id": f"eq.{rid}", "order": "session.desc", "limit": "1"})
    if not last:
        return BookView([], "store", rid)
    rows = store.select("ledger_position", {"run_id": f"eq.{rid}", "session": f"eq.{last[0]['session']}"})
    return BookView([SleeveView(r["strategy"], r["symbol"], float(r["qty"]),
                                float(r["stop_px"]) if r.get("stop_px") is not None else None,
                                # #344: the row's own session opened it (a planned or just-bought buy)
                                opened_today=r.get("opened_session") is not None
                                and str(r["opened_session"]) == str(r["session"])) for r in rows],
                    "store", rid)
