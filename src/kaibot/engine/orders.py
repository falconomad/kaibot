"""The order manager (S78, issue #118; decision 15 section 3; audit D3-D8 and D11). Every order the daily path
sends goes through it, whatever created it; it never decides what to trade, only how an order's life is kept.

One record per logical order, keyed by its client order id (deterministic: `client_order_id`). Its state is a
pure fold over the local journal (engine/journal.py), so a restart rebuilds it exactly:

    om_intent  {coid, strategy, symbol, side, qty, type, tif, limit, stop, purpose, session, meta, run_id}  BEFORE
               the call
    om_terms   {coid, qty?, stop?, limit?}                       the new terms of a replace the venue accepted
    om_state   {coid, state, order_id?, venue?, cum?, avg?, reason?, ids?, client_id?}              every transition
               (the first one after a submit also: sent, answered; measurements, not folded)
    om_fill    {coid, activity, strategy, symbol, side, qty, px, fees, ts}  a fill read from the account activities
               (or the ledger's own `fill` entry with the same fields plus run_id, when the manager books the ledger)

States (Alpaca's statuses mapped in `VENUE`):

    intent -> submitted -> accepted -> partially_filled -> filled | canceled | expired | rejected
                           pending_cancel, pending_replace (not terminal)        unknown (no answer: see below)

Rules, each from Alpaca's documentation or NautilusTrader's reconciliation (docs/research/engine_v3/
notes_engine_architecture.md section 4):
- the intent is journalled before the venue is called (D5); a crash in between leaves an intent without a state;
- a submission without an answer (timeout, network cut, crash) is `unknown`: never re-sent blind, and no new order
  in that symbol is accepted (`blocked`) until a lookup BY CLIENT ORDER ID resolves it. A lookup that finds the
  order adopts it; an order not found on `LOST_LOOKUPS` lookups (at least `LOOKUP_GAP_S` apart) at least
  `LOST_AFTER_S` after the intent is called lost (`rejected`, reason `lost`). #944: that is the manager's
  reading, not the venue's word, so the next order of the decision is the same client id sent again
  (`lost_attempt`, `_send_lost_again`): the venue refuses a duplicate (the order was there after all: read back and
  adopted, or the record stays `unknown` until a lookup finds it) or takes it (it never arrived). There are never
  two orders for one lost one.
  M9 1.11 (issue #436): before that word the venue is read three more ways (`_lost_evidence`), because a lookup by
  client id that lags behind an accepted order would otherwise end in two orders: the open orders (the order
  found there is adopted), the fills since the intent (a fill on an order the manager does not know, in the
  symbol and on the order's side: adopted when it is this order, evidence when that order cannot be read), and the
  venue's position against the ledger plus the fills the manager's other orders still have to book (shares the
  ledger cannot explain, in the order's direction). Evidence, or a venue that cannot be read, keeps the order
  `unknown` (reason `not lost: ...`, the symbol stays blocked) and everything is read again at the next miss.
  The hold is bounded (QA-Ops on #495): an `unknown` order blocks every new order in its symbol, sales included,
  and a position difference or an unreadable fill can stand for days for reasons that have nothing to do with the
  order. So from the New York day after the intent on (`_day_over`: a lookup cannot lag overnight) only the
  order itself counts: found among the open orders or by its fill it is adopted, a venue that cannot be read
  still keeps it `unknown`, and otherwise it is lost. Shares the ledger does not have are then a reconciliation
  difference, which refuses buys in the stock and never a sale;
- `recover()` runs those lookups for every open record before anything else, at start-up;
- fills come from the account activities (FILL rows), each booked once by its activity id: a duplicate event
  is ignored, a partial fill is booked at its own quantity and price (D3), a fill on an order the manager does
  not know is a reconciliation difference (engine/reconcile.py), never a silent position;
- a 403 or 422 rejects that one order (D4); nothing else is stopped;
- cancel and replace are transitions (`pending_cancel`, `pending_replace`) confirmed by the venue's next answer;
  a replace may answer with a new order id (Alpaca): the record follows it and keeps every id it ever had, so a
  fill on a replaced bracket leg is found whether or not Alpaca lists that leg under its parent (D11, issue #11);
- every replace sends a client id (issue #197: Alpaca generates a new one otherwise, and the watchdog and the
  dead-man recognise a multi-day stop by its client id alone). It is deterministic and of the order's own family
  (`replacement_coid`): the next attempt number of the manager's `kb<run>-...-<n>`, or `<root>.r<generation>` of an
  adopted `kbwd-`/`kbdm-` stop. It is journalled (`om_state` pending_replace, `client_id`) BEFORE the call, and
  the record keeps every client id it had (`client_ids`, `owner`), so a replaced order is the same record.

Nothing here reads the wall clock: `now` is injected (the engine's clock, or `SimClock`).
"""

from __future__ import annotations

import contextlib
import logging
import math
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo

from kaibot.broker import payloads
from kaibot.broker.payloads import PayloadError
from kaibot.broker.protocol import Broker, BrokerError, NotSent, OrderRequest, names_client_order_id
from kaibot.engine import order_path

log = logging.getLogger(__name__)

# #529: `om_covered`: a late activity of an order the owner booked by hand (OrderManager.book_missing), not booked
OM_KINDS = ("om_intent", "om_terms", "om_state", "om_fill", "fill", "om_covered")
OWNER_FILL = "owner:"  # #529: the activity id prefix of a fill the owner booked from the order's own view
COID_MAX = 128  # Alpaca's limit on client_order_id
# #944, with the double-buy fix (#959, soak seed 797035261, where a lookup lagged 60 s and more behind an order
# Alpaca took): an order is called lost only after lookups by client id have answered "not found" for at least the
# venue's lag window after the intent. Even then it is a reading, not a proof: a buy whose own submit had no answer
# (`LOST_UNANSWERED`) is not sent again on its day (`lost_today`), and anything else called lost goes again only
# under its own client id (`lost_attempt`: the venue refuses a duplicate), never under a new one
LOST_LOOKUPS, LOST_AFTER_S = 2, 120.0
_NY = ZoneInfo("America/New_York")  # the day an order belongs to (`_day_over`)
LOOKUP_GAP_S = 30.0  # a miss counts only this long after the previous one (two lookups with real time between)
REFUSED = (403, 422)
# Audit 4, E-4: a submit the venue ANSWERED is never "no answer" (`refusal`). Before, 400, 401 and 404 were booked
# `unknown`, called lost ("its submit had no answer") and the buy was held for its day (`lost_today`).
# The order's own fault: a final rejection and an alarm (`OrderManager.refusals`; the engine's `order_refused`)
FINAL_REFUSALS = (400, 404, 405, 422)
# The call was refused before any order was made, for a reason that passes (credentials refused by the venue's front
# end, the rate limit): rejected as not taken (`fence.unproved`), and the caller sends a new attempt at its next pass
NOT_TAKEN_AUTH = "not taken (auth)"
# The reason of an order called lost (`_miss`): two lookups by client id, the lag window, no trace at the venue.
LOST = "lost: never reached the venue"
# Soak of 30 Nov 2026 (run 46401219740, seed 797035261): the same verdict on an order whose submit THIS process made
# and got no answer for (`unknown`). The call went out, so the venue may have it while every read lags; until its
# New York day ends no new attempt goes out beside it (`lost_today`, engine/targets.reconcile_targets). An orphaned
# intent of a dead process (`intent`, #775) is sent again under its own client id before it can be called lost
LOST_UNANSWERED = f"{LOST} (its submit had no answer)"
# Soak of 30 Nov 2026 (audit 3, T-5): a submit answered 429 was refused by the venue's rate limit before the order was
# processed, so it never reached the venue: rejected with this reason (engine/fence.unproved), and the caller sends a
# new attempt (a new client id) at its next pass. Never `unknown`: that record's shares count as working, and a send
# that found nothing else to do closed on it
NOT_TAKEN = "not taken (rate limit)"
# #1561 (audit 6, R6-3): the submit never left this process (no slot of the local request budget before its deadline,
# broker/protocol.NotSent): rejected as not taken, like the venue's 429 (`fence.unproved`), never `unknown`
NOT_SENT = "not taken (not sent: no request slot)"
# #944 and the double-buy fix (soak seed 797035261): why a buy whose submit got no answer, then called lost, is not
# sent again in its session
LOST_BUY = "a buy called lost after its submit had no answer is not sent again on its day: the venue may have it"
# #491: a cancel request the venue has not acted on is sent again when a poll still finds the order working this
# long after the last request (at once after a restart: nothing says the request before the kill was ever made)
CANCEL_RESEND_S = 15.0
# QA-Ops second key on #521: the wait doubles after every repeat (15 s, 30 s, 60 s, ...) up to this, so a venue that
# reads orders but does not act on cancels is asked a few times a minute at first and then once every five minutes
# per order, not four times a minute per order for as long as it lasts (the order path has a rate budget)
CANCEL_RESEND_MAX_S = 300.0
FILL_LOOKBACK = timedelta(minutes=10)  # activities are read from a little before the last one seen (ids dedupe)
# #535: an order called lost stays under watch this long after its intent: a fill in its symbol and side on an order
# the manager cannot name is looked up by its venue id, and adopted when that order carries the record's client id.
# A day order trades on its own day; the rest covers an activity reported late (#529). The live path drops a foreign
# fill after three days (live_daily.FOREIGN_MAX_AGE), so the watch is no longer.
LOST_WATCH = timedelta(days=3)


class St(StrEnum):
    INTENT = "intent"
    SUBMITTED = "submitted"
    ACCEPTED = "accepted"
    PARTIAL = "partially_filled"
    FILLED = "filled"
    CANCELED = "canceled"
    EXPIRED = "expired"
    REJECTED = "rejected"
    PENDING_CANCEL = "pending_cancel"
    PENDING_REPLACE = "pending_replace"
    UNKNOWN = "unknown"


TERMINAL = frozenset({St.FILLED, St.CANCELED, St.EXPIRED, St.REJECTED})
UNCONFIRMED = frozenset({St.INTENT, St.SUBMITTED, St.UNKNOWN})  # the venue has not told us yet: blocks the symbol
VENUE = {  # Alpaca order status -> state
    "new": St.ACCEPTED, "accepted": St.ACCEPTED, "pending_new": St.ACCEPTED, "accepted_for_bidding": St.ACCEPTED,
    "calculated": St.ACCEPTED, "done_for_day": St.ACCEPTED, "stopped": St.ACCEPTED, "suspended": St.ACCEPTED,
    "held": St.ACCEPTED, "partially_filled": St.PARTIAL, "filled": St.FILLED, "canceled": St.CANCELED,
    "expired": St.EXPIRED, "rejected": St.REJECTED, "pending_cancel": St.PENDING_CANCEL,
    "pending_replace": St.PENDING_REPLACE,
}


class OrderBlocked(RuntimeError):
    """The manager refused to send: an unresolved order or reconciliation difference blocks the symbol."""


def client_order_id(run: int | str, strategy: str, symbol: str, session: str, purpose: str, attempt: int = 1) -> str:
    """kb<run>-<strategy>-<symbol>-<yyyymmdd>-<purpose>-<attempt>: the same decision always gives the same id, so
    the venue itself refuses a second copy (Alpaca: client order ids are unique per account)."""
    def clean(x, n: int) -> str:
        return re.sub(r"[^A-Za-z0-9_.]", "", str(x))[:n]

    coid = (f"kb{clean(run, 12)}-{clean(strategy, 40)}-{clean(symbol, 12)}-{str(session).replace('-', '')[:8]}-"
            f"{clean(purpose, 16)}-{int(attempt)}")
    assert len(coid) <= COID_MAX
    return coid


@dataclass
class OrderRecord:
    coid: str
    strategy: str
    symbol: str
    side: str
    qty: float
    type: str = "market"
    tif: str = "day"
    limit: float | None = None
    stop: float | None = None
    order_class: str = "simple"
    take_profit: float | None = None
    stop_loss: float | None = None
    purpose: str = "target"  # target | buy | sell | resize | stop | entry | exit ...
    session: str = ""
    meta: dict = field(default_factory=dict)
    state: St = St.INTENT
    order_id: str | None = None
    ids: list[str] = field(default_factory=list)  # every venue id this order had (replacements, bracket legs)
    venue: str | None = None  # the venue's last status word
    cum: float = 0.0  # filled quantity the venue reported on the order
    booked: float = 0.0  # filled quantity booked from activities
    value: float = 0.0  # $ of the booked fills
    reason: str | None = None
    created: str = ""
    misses: int = 0  # lookups by client id that found nothing
    last_miss: str | None = None
    expires_at: str | None = None
    client_ids: list[str] = field(default_factory=list)  # the client ids replaces gave it, oldest first (#197)
    waived: float = 0.0  # #529: filled shares the owner accepted without a booking (no longer "unbooked")
    run_id: int | None = None  # the run that sent it, whole (the client id cuts it); None: journalled before this
    refused: str | None = None  # R7-ORDER-1: the venue's last refusal of an order whose first call had no answer

    @property
    def open(self) -> bool:
        return self.state not in TERMINAL

    @property
    def avg(self) -> float | None:
        return self.value / self.booked if self.booked else None

    @property
    def left(self) -> float:
        """Shares still to trade (0 once terminal)."""
        return max(self.qty - self.booked, 0.0) if self.open else 0.0

    def request(self) -> OrderRequest:
        return OrderRequest(self.symbol, self.side, self.qty, self.type, self.tif, self.coid, self.limit, self.stop,
                            self.order_class, self.take_profit, self.stop_loss)


@dataclass(frozen=True)
class Fill:
    coid: str
    activity: str
    strategy: str
    symbol: str
    side: str
    qty: float
    px: float
    fees: float
    ts: str | None
    purpose: str
    run_id: int | None = None  # audit 6, E16-6: the run whose order this is (`run_of`), the ledger's book for it


RUN_TAG_MAX = 12
_RUN_TAG = re.compile(r"kb([A-Za-z0-9_.]*)-")


def run_tag(run) -> str:
    """The run's part of its client order ids (`client_order_id`: at most 12 characters of the run id)."""
    return re.sub(r"[^A-Za-z0-9_.]", "", str(run))[:RUN_TAG_MAX]


def run_of(coid: str | None) -> str | None:
    """Audit 6, E16-6 (#1590) / E26-1 (#1533): the run part of an order's client id (`kb<run>-...`, cut to 12
    characters: compare it with `run_tag`); None when the id has none (a research or a fail-safe id)."""
    m = _RUN_TAG.match(str(coid or ""))
    return m.group(1) or None if m else None


class OrderManager:
    """`journal`: engine.journal.Journal (append, entries). `run_id`: with it, every fill is also the ledger's
    own `fill` entry (one append: the ledger and the manager can never disagree); without it (research) the
    manager writes `om_fill` and the caller books its own ledger from `on_fill`."""

    def __init__(self, broker: Broker, journal, now: Callable[[], datetime], *, run_id: int | None = None,
                 on_fill: Callable[[Fill, OrderRecord], None] | None = None,
                 position: Callable[[str], float | None] | None = None, gate: Callable | None = None) -> None:
        """`position(symbol)`: the ledger's shares in the symbol, all sleeves together (None: not known now), for
        the check before an order is called lost (M9 1.11). Without it that check reads the orders and fills only.
        `gate`: the engine's trading state (`Engine.trading_state`, #446 step 3), asked by engine/order_path before
        every submit and replace; None (research, tools): not gated."""
        self.broker, self.journal, self.now, self.run_id = broker, journal, now, run_id
        self.on_fill, self.position, self.gate = on_fill, position, gate
        self.orders: dict[str, OrderRecord] = {}
        self.live: dict[str, OrderRecord] = {}  # the open ones (index: ten-year research runs make many orders)
        self.bases: dict[str, int] = {}  # client id without its attempt number -> orders made for it
        self.by_id: dict[str, str] = {}  # venue id -> coid
        self.aliases: dict[str, str] = {}  # a client id a replace gave the order -> its record's coid (#197)
        self.seen: set[str] = set()  # activity ids booked
        self.foreign: dict[str, dict] = {}  # activity id -> a fill on an order this manager does not know
        self.lost: set[str] = set()  # #535: coids called lost ("never reached the venue"), watched for LOST_WATCH
        self.named: dict[str, None] = {}  # #535: venue order ids looked up and found not to be ours (not folded)
        # #545: broker payloads refused (broker/payloads.py), counted for the caller's event and heartbeat. A refused
        # FILL activity is also kept in `foreign` (marked payloads.INVALID), so the reconciliation blocks its symbol
        self.invalid: dict[str, str] = {}  # activity id or "order:<coid>" -> why
        self.invalid_count = 0
        # #333 (QA-Ops): finished orders whose fills the venue reported (`cum`) but whose FILL activities are not all
        # booked yet. Such an order is no longer working and its shares are not yet held: the target loop must wait
        self.settling: dict[str, OrderRecord] = {}
        self.owner_booked: set[str] = set()  # #529: coids whose missing fill the owner booked from the order's view
        self.last_fill: datetime | None = None
        # R19-ENGINE-3: for the next read of the fills only: a stock whose sale the books may have missed -> since when
        # the run holds it (`_missed_sales`)
        self.look: Mapping[str, datetime] = {}
        # #491: coid -> this process's last cancel request and how many it made (not folded)
        self.cancel_asked: dict[str, tuple[datetime, int]] = {}
        self.errors: list[tuple[str, str]] = []  # (coid, what failed) of the last calls, for the caller's events
        # audit 4, E-4: coid -> reason of each order the venue refused for its own fault (FINAL_REFUSALS) in this
        # process, for the engine's alarm (`Engine._order_refusals`); not folded
        self.refusals: dict[str, str] = {}
        # audit 3 E-7 (#855): a fail-safe sale's booking (`book_failsafe_sale`): activity id -> (its first entry,
        # every sleeve it books, the sleeves journalled so far). A kill between two sleeves' entries leaves the rest
        # here, and `finish_failsafe_sales` books it (folded)
        self.failsafe_sales: dict[str, tuple[dict, list[tuple[str, float]], set[str]]] = {}
        # audit A2, E2 (a measurement, not folded): coid -> when the call to the venue began and ended, written with
        # the order's next state
        self._timed: dict[str, dict] = {}
        for _, _t, kind, body in journal.entries(kinds=OM_KINDS):
            self._fold(kind, body)

    # ---------------------------------------------------------------- the fold
    def _fold(self, kind: str, b: dict) -> None:
        if kind == "om_intent":
            r = OrderRecord(**{k: b[k] for k in OrderRecord.__dataclass_fields__ if k in b and k not in ("state",)})
            self.orders[r.coid] = r
            self.live[r.coid] = r
            base = _base(r.coid)
            self.bases[base] = self.bases.get(base, 0) + 1
        elif kind == "om_terms":
            r = self.orders.get(b["coid"])
            for k in ("stop", "limit", "qty"):
                if r is not None and b.get(k) is not None:
                    setattr(r, k, float(b[k]))
            if r is not None and b.get("type") is not None:  # #1014: a new style; its prices as given (None too)
                r.type, r.tif = str(b["type"]), str(b["tif"])
                r.limit, r.stop = (None if b.get(k) is None else float(b[k]) for k in ("limit", "stop"))
        elif kind == "om_state":
            r = self.orders.get(b["coid"])
            if r is None:
                return
            r.state = St(b["state"])
            if r.state in TERMINAL:
                self.live.pop(r.coid, None)
            else:  # #535: a lost order adopted while the venue still works it is managed again
                self.live[r.coid] = r
            for k in ("venue", "reason", "expires_at", "last_miss", "refused"):
                if k in b:
                    setattr(r, k, b[k])
            if r.state is St.REJECTED and str(r.reason or "").startswith("lost"):
                self.lost.add(r.coid)
            else:
                self.lost.discard(r.coid)
            if b.get("cum") is not None:
                r.cum = float(b["cum"])
            if "misses" in b:
                r.misses = int(b["misses"])
            if b.get("waived") is not None:
                r.waived = float(b["waived"])
            for k in ("qty", "limit", "stop"):  # the venue's terms (a replace answered after a restart)
                if b.get(k) is not None:
                    setattr(r, k, float(b[k]))
            for i in [*(b.get("ids") or []), b.get("order_id")]:
                if i and i not in r.ids:
                    r.ids.append(i)
                    self.by_id[i] = r.coid
            if b.get("order_id"):
                r.order_id = b["order_id"]
            cid = b.get("client_id")
            if cid and cid != r.coid and cid not in r.client_ids:
                r.client_ids.append(cid)
                self.aliases[cid] = r.coid
                base = _base(cid)  # counted with the intents: a later attempt never reuses it
                self.bases[base] = self.bases.get(base, 0) + 1
            self._settle(r)
        elif kind == "om_covered":
            self.seen.add(b["activity"])
        elif kind in ("om_fill", "fill") and b.get("activity"):
            self.seen.add(b["activity"])
            if kind == "fill" and isinstance(b.get("sleeves"), list):  # #855: one sleeve of a fail-safe sale
                first, plan, done = self.failsafe_sales.setdefault(
                    str(b["activity"]), (dict(b), [(str(x[0]), float(x[1])) for x in b["sleeves"]], set()))
                done.add(str(b.get("strategy")))
            r = self.orders.get(b.get("coid") or "")
            if r is not None and str(b["activity"]).startswith(OWNER_FILL):
                self.owner_booked.add(r.coid)
            if r is not None:
                q = float(b["qty"])
                r.booked += q
                r.value += q * float(b["px"])
                self._settle(r)
            if b.get("ts"):
                t = _ts(b["ts"])
                self.last_fill = t if self.last_fill is None else max(self.last_fill, t)

    def _settle(self, r: OrderRecord) -> None:
        if not r.open and r.cum > max(r.booked, r.waived) + 1e-9:
            self.settling[r.coid] = r
        else:
            self.settling.pop(r.coid, None)

    def unbooked(self, symbol: str, strategy: str | None = None, session: str | None = None) -> float:
        """#333 (QA-Ops): shares finished orders of the sleeve filled at the venue that are not booked yet (the order's
        status can show the fill before the account activities do)."""
        return sum(r.cum - max(r.booked, r.waived) for r in list(self.settling.values()) if r.symbol == symbol
                   and (strategy is None or r.strategy == strategy) and (session is None or r.session == session))

    def unbooked_sold(self, symbol: str, strategy: str, now: datetime) -> float | None:
        """QA-Ops second key on #524: the bound of the target loop's wait for an unbooked fill. None while an
        unbooked finished order of the sleeve is of today (New York): its activity is on its way, wait. Otherwise
        every unbooked order of the sleeve is from an earlier day (an activity that old may never come), and the
        answer is the shares its unbooked SALES took at the venue: the ledger still counts them, the venue does
        not hold them, so a sale must not count on them."""
        rs = [r for r in list(self.settling.values()) if r.symbol == symbol and r.strategy == strategy]
        if not rs or any(not _day_over(r, now) for r in rs):
            return None
        return sum(r.cum - max(r.booked, r.waived) for r in rs if r.side == "sell")

    def _append(self, kind: str, body: dict) -> None:
        # None values are left out, except `last_miss=None`, which clears the record's last miss (#1119: a lost order
        # sent again counts its lookups from zero; dropped, the old miss stayed and made the orphan `resendable`)
        body = {k: v for k, v in body.items() if v is not None or k == "last_miss"}
        self.journal.append(kind, body)
        self._fold(kind, body)

    def _state(self, r: OrderRecord, state: St, **kw) -> None:
        self._append("om_state", {"coid": r.coid, "state": str(state), **kw, **self._timed.pop(r.coid, {})})

    def _stamp(self) -> str | None:
        """The clock for a measurement: never raises (an order may just have reached the venue)."""
        try:
            return self.now().isoformat()
        except Exception:
            return None

    def _call(self, r: OrderRecord, req: OrderRequest) -> dict:
        """One submit to the venue, timed (`sent`, `answered` of the next `om_state`; audit A2, E2)."""
        sent = self._stamp()
        try:
            return order_path.submit(self.broker, req, gate=self.gate)
        finally:
            self._timed[r.coid] = {"sent": sent, "answered": self._stamp()}

    # ---------------------------------------------------------------- reads
    def get(self, coid: str) -> OrderRecord | None:
        return self.orders.get(coid)

    def owner(self, client_id: str) -> OrderRecord | None:
        """The record of an order working under this client id: its own, or one a replace gave it (#197)."""
        return self.orders.get(client_id) or self.orders.get(self.aliases.get(client_id, ""))

    def replacement_coid(self, r: OrderRecord) -> str:
        """The client id the next replace of `r` sends (issue #197). Deterministic (a fold of the journal) and
        of the order's own family, so the fail-safes still recognise it (engine/failsafe.COID, FAILSAFE_COID,
        migration 0019): the manager's `kb<run>-<strategy>-<symbol>-<day>-<purpose>-<n>` takes the decision's
        next attempt number; anything else (an adopted `kbwd-`/`kbdm-` stop) becomes `<root>.r<generation>`."""
        if _OWN.match(r.coid):
            base = _base(r.coid)
            return f"{base}-{self.attempts(base) + 1}"
        g = len(r.client_ids) + 2  # the root is generation 1
        tail = f".r{g}"
        return f"{r.coid[:COID_MAX - len(tail)]}{tail}"

    def working(self, symbol: str | None = None, strategy: str | None = None,
                purposes: Iterable[str] | None = None) -> list[OrderRecord]:
        ps = set(purposes) if purposes is not None else None
        return [r for r in list(self.live.values()) if r.open and (symbol is None or r.symbol == symbol)
                and (strategy is None or r.strategy == strategy) and (ps is None or r.purpose in ps)]

    def blocked(self, symbol: str, but: str | None = None) -> str | None:
        """Why no new order may go out in `symbol` (None: it may): an order the venue has not confirmed yet (other
        than `but`, the one about to be sent again: `resend`)."""
        for r in self.live.values():
            if r.symbol == symbol and r.state in UNCONFIRMED and r.coid != but:
                return f"order {r.coid} is {r.state}: look it up by its client order id first"
        return None

    def attempts(self, base: str) -> int:
        """How many orders were already made for this decision (the client id without its attempt number)."""
        return self.bases.get(base, 0)

    def next_coid(self, run, strategy: str, symbol: str, session: str, purpose: str, side: str | None = None) -> str:
        """The client id of the decision's next order: an open one of it (reused, never doubled), else #944 its
        attempt called lost on the same side (`side`, when the caller knows it; a purpose such as `target` serves
        both sides, and an order of the other side is a new attempt), else a new attempt."""
        base = _base(client_order_id(run, strategy, symbol, session, purpose, 1))
        for r in self.live.values():  # an open order of this decision is reused, never doubled
            if r.open and _base(r.coid) == base:
                return r.coid
        lost = self.lost_attempt(base)  # #944: an attempt called lost is never followed by a new client id on its side
        if lost is not None and (side is None or lost.side == side):
            return lost.coid  # sent again under it; a buy whose submit had no answer is held (`lost_today`)
        return client_order_id(run, strategy, symbol, session, purpose, self.attempts(base) + 1)

    def lost_attempt(self, base: str) -> OrderRecord | None:
        """#944: the latest attempt of this decision when it was called lost (`_miss`), else None. "Lost" is the
        manager's best reading (no lookup by client id found it, nor the open orders, the fills or the position),
        not a proof: a lookup can lag behind an order the venue took (seed 69 of the 30 Nov soak). So the next
        order of the decision reuses that client id, and the venue's own rule, one order per client id, decides:
        it refuses a duplicate (the order was there: adopted, broker/alpaca.py reads it back) or takes it (it
        never arrived). There are never two."""
        last = None
        for coid, r in self.orders.items():
            if _base(coid) == base and (last is None or _attempt(coid) > _attempt(last.coid)):
                last = r
        if last is not None and last.state is St.REJECTED and str(last.reason or "").startswith("lost"):
            return last
        return None

    def _fills_from(self) -> datetime | None:
        """#1564 (audit 6, R6-6): where a journal that has booked no fill yet starts its read of the account's
        fills: its first order, or the reconciliation's first look (`recon_fills_since`, engine/live_daily), or now;
        the earliest of them, less FILL_LOOKBACK. Never the account's first fill: on a fresh journal (a move to
        another machine) over a long history, that read was 50 pages of old fills that never reached today's.
        None (from the start, as before) only when an order's time is not known."""
        starts: list[datetime] = []
        for r in self.orders.values():
            if not r.created:
                return None
            t = _ts_or_none(r.created)
            if t is None:
                return None
            starts.append(t)
        for e in self.journal.entries(kinds=("recon_fills_since",)):
            t = _ts_or_none((e[3] or {}).get("ts"))
            if t is not None:
                starts.append(t)
        now = self.now()
        if isinstance(now, datetime):
            starts.append(now)
        return min(starts) - FILL_LOOKBACK if starts else None

    # ---------------------------------------------------------------- writes
    def submit(self, req: OrderRequest, *, strategy: str, purpose: str, session: str, meta: dict | None = None,
               override_block: bool = False) -> OrderRecord:
        """Journal the intent, then send. Returns the record in its new state (rejected and unknown included: a
        refusal is that order's answer, not an exception). The same client id twice is the same order: an open
        or filled record is returned as it is, nothing is sent again."""
        coid = req.client_order_id
        if not coid:
            raise ValueError("the order manager sends only orders with a client order id")
        have = self.orders.get(coid)
        if have is not None and have.state is not St.REJECTED and have.state is not St.CANCELED \
                and have.state is not St.EXPIRED:
            return have
        if have is not None and have is self.lost_attempt(_base(coid)) and have.side == req.side \
                and have.symbol == req.symbol:
            if have.side == "buy" and have.reason == LOST_UNANSWERED:  # its own submit had no answer: held
                raise OrderBlocked(f"{coid}: {LOST_BUY}")
            return self._send_lost_again(have, req, override_block)
        if have is not None:
            raise ValueError(f"{coid} already ended ({have.state}); a new attempt needs a new client order id")
        why = None if override_block else self.blocked(req.symbol)
        if why:
            raise OrderBlocked(f"{req.symbol}: {why}")
        self._append("om_intent", {
            "coid": coid, "strategy": strategy, "symbol": req.symbol, "side": req.side, "qty": req.qty,
            "type": req.type, "tif": req.time_in_force, "limit": req.limit_price, "stop": req.stop_price,
            "order_class": req.order_class, "take_profit": req.take_profit, "stop_loss": req.stop_loss,
            "purpose": purpose, "session": session, "meta": dict(meta or {}), "created": self.now().isoformat(),
            "run_id": self._own_run(coid)})
        r = self.orders[coid]
        try:
            o = self._call(r, req)
        except BrokerError as e:
            kind = refusal(e)
            if kind in ("refused", "final"):
                self._state(r, St.REJECTED, reason=f"{e.status}: {_reason(e)}")
                if kind == "final":
                    self.refusals[coid] = str(r.reason)
            elif kind == "not_taken" and isinstance(e, NotSent):  # #1561: nothing left this process
                self._state(r, St.REJECTED, reason=f"{e.status}: {NOT_SENT}: {_reason(e)}")
            elif kind == "not_taken" and e.status == 429:  # (the kind first: a 429 naming the id is unknown)
                self._state(r, St.REJECTED, reason=f"429: {NOT_TAKEN}: {_reason(e)}")
            elif kind == "not_taken":  # audit 4, E-4: 401 (or the front end's 403): the venue made no order
                self._state(r, St.REJECTED, reason=f"{e.status}: {NOT_TAKEN_AUTH}: {_reason(e)}")
            else:  # no answer, 5xx, or "client order id must be unique" without the order read back
                self._state(r, St.UNKNOWN, reason=f"{e.status}: {_reason(e)}", refused=_said_no(e))
            return r
        except Exception as e:  # anything else: the order may be at the venue
            self._state(r, St.UNKNOWN, reason=f"{type(e).__name__}: {str(e)[:160]}")
            return r
        self._adopt(r, o)
        return r

    def _send_lost_again(self, r: OrderRecord, req: OrderRequest, override_block: bool) -> OrderRecord:
        """#944: an attempt called lost is sent again under its OWN client id (`lost_attempt`): journalled as an
        intent again (reason `resent: called lost`, its lookups counted from zero) and, when the caller's terms
        moved (the target's shares, a price), its new terms; then sent as in `submit`. The venue refuses a second
        order under the same id: an order it had all along is read back and adopted (the target loop then decides
        again on a working order of the old size), and a refusal without the order read back keeps the record
        `unknown` until a lookup finds it. Only an order the venue never had is taken as new."""
        why = None if override_block else self.blocked(req.symbol, but=r.coid)
        if why:
            raise OrderBlocked(f"{req.symbol}: {why}")
        self._state(r, St.INTENT, reason="resent: called lost; sent again under its own client id (the venue "
                                         "refuses a duplicate)", misses=0, last_miss=None)
        terms = {k: v for k, v in (("qty", req.qty), ("limit", req.limit_price), ("stop", req.stop_price))
                 if v is not None and float(v) != float(getattr(r, k) or 0.0)}
        if (req.type, req.time_in_force) != (r.type, r.tif):
            # #1014 (stateful seed 650006997): a near-close market buy called lost at 15:52 was sent again at 19:54
            # on its OLD terms (market, day) when the caller asked for a closing-auction order: the order left
            # outside its window. The caller's policy built `req` for now: its style is the order's style
            terms |= {"type": req.type, "tif": req.time_in_force, "limit": req.limit_price, "stop": req.stop_price}
        if terms:
            self._append("om_terms", {"coid": r.coid, **terms})
        try:
            o = self._call(r, r.request())
        except BrokerError as e:
            kind = refusal(e)
            if kind == "final":
                self._state(r, St.REJECTED, reason=f"{e.status}: {_reason(e)}")
                self.refusals[r.coid] = str(r.reason)
            elif kind == "refused":  # R6-ORDER-1, R7-ORDER-1: the venue's 403 (the first call may be what holds the
                # cash or the shares), the fence's or the gate's (nothing left this process): none says anything of
                # the first call. Still lost: never a new client id beside it, and it blocks no other order. The
                # venue's own words are kept (`refused`: the evening's alarm, live_daily._refused_sales)
                self._state(r, St.REJECTED, reason=f"lost: {e.status}: {_reason(e)}", refused=_said_no(e))
            elif kind == "not_taken" and isinstance(e, NotSent):  # #1561: nothing left this process
                self._state(r, St.REJECTED, reason=f"lost: {e.status}: {NOT_SENT} on the resend")
            elif kind == "not_taken" and e.status == 429:  # the rate limit took nothing: the venue's word that it
                # is not there (the kind first: a 429 whose body names the client order id says it IS there)
                self._state(r, St.REJECTED, reason=f"lost: {e.status}: {NOT_TAKEN} on the resend")
            elif kind == "not_taken":  # audit 4, E-4: nor did a 401; it stays in the lost chain (its own id again)
                self._state(r, St.REJECTED, reason=f"lost: {e.status}: {NOT_TAKEN_AUTH} on the resend")
            else:  # no answer, 5xx, or "client order id must be unique" without the order read back
                self._state(r, St.UNKNOWN, reason=f"{e.status}: {_reason(e)}", refused=_said_no(e))
            return r
        except Exception as e:
            self._state(r, St.UNKNOWN, reason=f"{type(e).__name__}: {str(e)[:160]}")
            return r
        self._adopt(r, o)
        return r

    def orphan(self, r: OrderRecord, session: str) -> bool:
        """#775: `r` is an intent of `session` that a process which has died journalled and never got an answer for
        (still `intent`: in a living process `submit` always journals the venue's answer, or `unknown`, before it
        returns). The kill may have come before the venue call or after it."""
        return r.state is St.INTENT and r.session == session and r.purpose != "stop"

    @staticmethod
    def resendable(r: OrderRecord) -> bool:
        """#775: an orphan that a lookup BY CLIENT ORDER ID has looked for and not found (`last_miss`): `resend` may
        send it. One whose lookup has not answered yet (the venue unreadable) is only waited on."""
        return r.state is St.INTENT and bool(r.last_miss)

    def resend(self, coid: str) -> OrderRecord:
        """#775: send an orphaned intent (`orphan`) again, exactly as journalled and under its OWN client order id,
        never a new one. If the dead process's call did reach the venue, the venue refuses a second order under
        the same id (Alpaca: client order ids are unique per account; broker/alpaca.py then reads back the order
        that is there, broker/sim.py the same) and the record adopts that order: there can never be two. A refusal
        or no answer is handled as in `submit`. Journalled (`om_state` intent, reason `resent`) before the call; a
        record that is not `resendable` is returned unchanged and nothing is sent."""
        r = self.orders[coid]
        if not self.resendable(r):
            return r
        self._state(r, St.INTENT, reason="resent: the intent of a process that died, never answered")
        try:
            o = self._call(r, r.request())
        except BrokerError as e:
            if refusal(e) == "final":  # audit 4, E-4: the request itself is refused (as it was then)
                self._state(r, St.REJECTED, reason=f"{e.status}: {_reason(e)}")
            elif isinstance(e, order_path.NotAllowed):  # R7-ORDER-1: the gate stopped the repeat, not the first call:
                self._state(r, St.REJECTED, reason=f"lost: {e.status}: {_reason(e)}")  # its own id again, later
            else:  # no answer, 5xx, a 429, a 401 or a 403 (R6-ORDER-1: the first order may hold the cash or the
                # shares; the lease's fence: they say nothing of the dead process's own call), or "client
                # order id must be unique" without the order read back
                self._state(r, St.UNKNOWN, reason=f"{e.status}: {_reason(e)}", refused=_said_no(e))
            return r
        except Exception as e:  # anything else: the order may be at the venue
            self._state(r, St.UNKNOWN, reason=f"{type(e).__name__}: {str(e)[:160]}")
            return r
        self._adopt(r, o)
        return r

    def adopt_order(self, o: dict, *, strategy: str, purpose: str, session: str,
                    meta: dict | None = None) -> OrderRecord:
        """Take over an order another process placed at the venue (issue #188: the watchdog's or the dead-man's
        protective stop), under the venue's own client id: journalled as an intent (nothing is sent) and then the
        venue's state, so from here on it is this manager's order like any other (polled, replaced, cancelled,
        its fills booked) and a restart folds it from the journal. The same client id twice is the same order."""
        coid = str(o["client_order_id"])
        have = self.orders.get(coid)
        if have is not None:
            return have
        self._append("om_intent", {
            "coid": coid, "strategy": strategy, "symbol": o["symbol"], "side": o["side"], "qty": float(o["qty"]),
            "type": o.get("type") or "stop", "tif": o.get("time_in_force") or "gtc",
            "limit": _num(o.get("limit_price")), "stop": _num(o.get("stop_price")), "purpose": purpose,
            "session": session, "meta": {**(meta or {}), "adopted": True},
            "created": o.get("created_at") or self.now().isoformat(), "run_id": self._own_run(coid)})
        r = self.orders[coid]
        self._adopt(r, o)
        return r

    def cancel(self, coid: str) -> OrderRecord:
        r = self.orders[coid]
        if not r.open or r.state is St.PENDING_CANCEL:
            return r
        if r.order_id is None:
            raise OrderBlocked(f"{coid} is {r.state}: resolve it before cancelling")
        self._state(r, St.PENDING_CANCEL)
        self._ask_cancel(r)
        self._poll(r)
        return r

    def _ask_cancel(self, r: OrderRecord) -> None:
        """The cancel request itself. Cancelling twice is harmless (the adapters answer an order that is gone
        without an error: the broker contract), so it may be repeated."""
        self.cancel_asked[r.coid] = (self.now(), self.cancel_asked.get(r.coid, (None, 0))[1] + 1)
        try:
            order_path.cancel(self.broker, r.order_id)
        except BrokerError as e:
            self.errors.append((r.coid, f"cancel: {e.status}: {_reason(e)}"))

    def replace(self, coid: str, *, stop: float | None = None, limit: float | None = None,
                qty: float | None = None) -> OrderRecord:
        """Change a working order's price or quantity. The answer may be a new order id (Alpaca): the record
        follows it. A refused replace leaves the order as it was (polled again)."""
        r = self.orders[coid]
        if not r.open or r.order_id is None or r.state in (St.PENDING_CANCEL, St.PENDING_REPLACE):
            raise OrderBlocked(f"{coid} is {r.state}: it cannot be replaced now")
        cid = self.replacement_coid(r)
        self._state(r, St.PENDING_REPLACE, client_id=cid)  # journalled before the call (#197)
        try:
            o = order_path.replace(self.broker, r.order_id, gate=self.gate, stop_price=stop, limit_price=limit, qty=qty,
                                   client_order_id=cid)
        except BrokerError as e:
            self.errors.append((coid, f"replace: {e.status}: {_reason(e)}"))
            self._poll(r)
            return r
        self._append("om_terms", {"coid": coid, "stop": stop, "limit": limit, "qty": qty})
        self._adopt(r, o)
        return r

    def replace_leg(self, coid: str, leg_id: str, *, stop: float | None = None,
                    limit: float | None = None) -> str | None:
        """Re-price one leg of a bracket or OTO order. Returns the id the leg has now (Alpaca: a new one); the
        record keeps both, so a fill on the replaced leg is booked whether Alpaca lists it under the parent or
        on its own (issue #11)."""
        r = self.orders[coid]
        try:
            o = order_path.replace(self.broker, leg_id, gate=self.gate, stop_price=stop, limit_price=limit)
        except BrokerError as e:
            self.errors.append((coid, f"replace leg {leg_id}: {e.status}: {_reason(e)}"))
            return None
        new = o.get("id") if isinstance(o, dict) else None
        self._state(r, r.state, ids=[leg_id, new])
        return new

    # ---------------------------------------------------------------- the venue's answers
    def _refused(self, key: str, why: str, what: str) -> None:
        """#545: a broker payload that is not booked: logged, counted, kept by its key (never guessed at)."""
        self.invalid_count += 1
        if self.invalid.get(key) != why:
            log.error("broker payload refused (%s): %s", what, why)
        self.invalid[key] = why

    def _adopt(self, r: OrderRecord, o: dict, *, reason: str | None = None) -> None:
        """Take the venue's view of the order (and follow a replacement). #545: a view whose fill cannot be read
        (broker/payloads.order) is not taken: the order stays as it was, and one the venue has not confirmed yet
        becomes `unknown`, which blocks its symbol until a readable view comes."""
        if isinstance(o, dict) and o.get("replaced_by"):
            with contextlib.suppress(BrokerError):
                o = self.broker.order(o["replaced_by"])
        try:
            payloads.order(o, r.qty)
        except PayloadError as e:
            why = f"order {r.coid}: {e}"[:200]
            self._refused(f"order:{r.coid}", why, "order view")
            if r.state in (St.INTENT, St.SUBMITTED):
                self._state(r, St.UNKNOWN, reason=f"the venue's answer cannot be read: {e}"[:200])
            return
        self.invalid.pop(f"order:{r.coid}", None)
        ids = [o.get("id")] + [x.get("id") for x in o.get("legs") or []]
        state = VENUE.get(str(o.get("status")), St.ACCEPTED)
        if state is St.ACCEPTED and float(o.get("filled_qty") or 0) > 0:
            state = St.PARTIAL
        terms = {"qty": _num(o.get("qty")), "limit": _num(o.get("limit_price")), "stop": _num(o.get("stop_price"))}
        cid = o.get("client_order_id")  # the id it works under (a venue that chose its own: recorded too)
        cid = str(cid) if cid and cid != r.coid and cid not in r.client_ids else None
        self._state(r, state, order_id=o.get("id"), venue=o.get("status"), cum=float(o.get("filled_qty") or 0),
                    ids=[i for i in ids if i], expires_at=o.get("expires_at"), misses=0, client_id=cid, reason=reason,
                    **terms)

    def watching(self) -> bool:
        """#535: an order called lost is still under watch (LOST_WATCH): its fills must still be read."""
        return bool(self._watched())

    def _watched(self) -> list[OrderRecord]:
        """#535: the orders called lost that are still under watch."""
        now = self.now()
        return [r for c in sorted(self.lost) if (r := self.orders.get(c)) is not None and r.created
                and now - _ts(r.created) <= LOST_WATCH]

    def lost_today(self, symbol: str, strategy: str, side: str, now: datetime) -> OrderRecord | None:
        """Soak of 30 Nov 2026 (run 46401219740, seed 797035261): the sleeve's order on `side` called lost whose New
        York day has not ended, or None. "Lost" is a verdict on evidence that can lag (a submit without an answer,
        lookups by client id and the open-orders list behind the venue, no fill yet): such an order may still be
        working at the venue until its day order expires, exactly as "Flatten and stop" already treats it
        (commands._om_unsettled). A new attempt beside it would be a second order for one decision. Only an order
        whose submit this process made without an answer (`LOST_UNANSWERED`) counts: an orphaned intent of a dead
        process is #775's (sent again under its own client id first). A definite "not taken" (a 429, the fence's
        refusal: `rejected` with another reason) is not lost and not returned."""
        for c in sorted(self.lost):
            r = self.orders.get(c)
            if r is not None and r.symbol == symbol and r.strategy == strategy and r.side == side \
                    and r.purpose != "stop" and r.reason == LOST_UNANSWERED and not _day_over(r, now):
                return r
        return None

    def _claim(self, a: dict) -> OrderRecord | None:
        """#535: a fill on an order no record names. While an order of the same symbol and side was called lost
        less than LOST_WATCH ago, the venue's order is read once by its id; when it carries that record's client
        order id, "lost" was a guess and the venue's order is the fact: the record adopts it (whatever the venue
        shows: filled, or still working) and the fill is booked to it. A venue id found to carry another client id
        is not read again by this process; a read that failed or found nothing is tried at the next read."""
        oid = str(a.get("order_id") or "")
        if not oid or not self.lost or oid in self.named:
            return None
        watched = [r for r in self._watched() if r.symbol == a.get("symbol") and r.side == a.get("side")]
        if not watched:
            return None
        try:
            o = self.broker.order(oid)
        except BrokerError as e:  # a 404 too: the venue's reads can lag the order (the case of #535), so tried again
            # logged, not in `errors`: there an entry means "the activities were not read" (LiveDaily.recon_view)
            log.warning("fill on unknown order %s: lookup %s: %s (tried again)", oid, e.status, _reason(e))
            return None
        if o is None:
            return None
        cid = o.get("client_order_id")
        for r in watched:
            if cid and cid in (r.coid, *r.client_ids):
                self._adopt(r, o, reason=f"adopted: the venue filled order {oid}, called lost before"[:200])
                log.warning("%s: an order called lost was at the venue (order %s): adopted", r.coid, oid)
                return r
        self.named[oid] = None
        return None

    def _poll(self, r: OrderRecord, again: bool = False) -> None:
        try:
            o = self.broker.order(r.order_id) if r.order_id else self.broker.order_by_client_id(r.coid)
        except BrokerError as e:
            if e.status == 404:
                o = None
            else:
                if (r.state is St.PENDING_CANCEL or self._session_over(r)) and self._gone_from_open(r, e):
                    return  # #926: the open orders, the activities and the position confirmed it instead
                self.errors.append((r.coid, f"poll: {e.status}: {_reason(e)}"))
                return
        if o is None:
            self._miss(r)
            return
        if o.get("status") == "replaced" and o.get("replaced_by"):
            self._adopt(r, o)
            return
        if r.state is St.PENDING_CANCEL and o.get("status") not in ("canceled", "filled", "expired", "rejected"):
            # #491: still working. The venue's own `pending_cancel` says it has the request. Otherwise the request
            # may never have arrived (a network error, or a kill between the journal entry and the call, after
            # which this process has no request of its own): it is sent again, then read once more.
            asked, n = self.cancel_asked.get(r.coid, (None, 0))
            wait = min(CANCEL_RESEND_S * 2 ** max(n - 1, 0), CANCEL_RESEND_MAX_S)
            due = asked is None or (self.now() - asked).total_seconds() >= wait
            if o.get("status") == "pending_cancel" or not due or again:
                return  # still being cancelled
            self.errors.append((r.coid, f"cancel sent again (request {n + 1}): the venue still shows the order "
                                        f"{o.get('status')}"))
            self._ask_cancel(r)
            self._poll(r, again=True)
            return
        self.cancel_asked.pop(r.coid, None)
        self._adopt(r, o)

    def _session_over(self, r: OrderRecord) -> bool:
        """Nightly soak 29 Dec (seed 956698356): an order the venue had taken for one session (never a resting stop or
        a gtc order), and that session and the New York day of its intent are both over. It cannot trade any more, so
        a failing single-order read need not hold what waits for its end: "Flatten and stop" sold 8 of 11 shares, the
        engine died until the next morning, the venue had expired the rest, and with only `GET /v2/orders/{id}` down
        the last 3 shares were not sold all session. `_gone_from_open` decides from the other reads, as it does for a
        cancel. An order without a usable session is not judged over."""
        if r.state not in (St.ACCEPTED, St.PARTIAL) or r.purpose == "stop" or r.tif == "gtc" or not r.order_id:
            return False
        now = self.now()
        today = now.astimezone(_NY).date().isoformat()
        return bool(r.created) and _day_over(r, now) and "" < str(r.session) < today

    def _gone_from_open(self, r: OrderRecord, e: BrokerError) -> bool:
        """#926: the single-order read failed for an order whose cancel was asked. Before, the cancel waited for that
        one endpoint: a down `GET /v2/orders/{id}` held every due sale whose fail-safe stop the venue had already
        cancelled (the rule of #737 is the opposite: one failing read must not hold a due sale behind it). The other
        reads decide instead, as `_lost_evidence` does for an unconfirmed order:
        - the open orders (Alpaca's `status=open` lists `pending_cancel` too): the order, a leg of it or one of its
          client ids listed there is still working, and the cancel waits (the next pass reads again);
        - not listed: it is canceled or filled, and the account activities say which: its fills since the intent
          (an activity is the venue's record; booking stays with `read_fills`). Filled when they cover its shares,
          else canceled (after a partial fill: `cum` is what was filled);
        - the venue's position against the ledger: a sale's shares the ledger still has but the venue no longer
          does may be a fill whose activity is late, so a sale's order is not called canceled then. The same for a
          buy when the venue holds more than the ledger.
        Any of these reads failing (or an answer that cannot be used) keeps the order as it is, as before: never
        confirmed on a guess. The same for an order whose session is over (`_session_over`): it ends as expired, not
        canceled, and no cancel is asked for one still listed. True when the order was confirmed (its state is
        terminal now)."""
        ids, cids = {i for i in (r.order_id, *r.ids) if i}, {r.coid, *r.client_ids}
        try:
            for o in self.broker.open_orders():
                for x in (o, *(o.get("legs") or [])):
                    if x.get("id") in ids or x.get("client_order_id") in cids:
                        if r.state is St.PENDING_CANCEL:
                            self._resend_listed(r, x)
                        return False  # still working (or its cancel is still under way)
            after = _ts(r.created) - FILL_LOOKBACK if r.created else None
            # soak 7 Dec (seed 797652350): an activity delivered twice (same id) is one fill, as `read_fills` books
            # it; summed twice, a 28-share buy read "56 of 28 filled" and stayed "unbooked" for ever
            fills = {str(a.get("id")) if a.get("id") is not None else f"row{n}": a
                     for n, a in enumerate(self.broker.activities(after, types=("FILL",)))
                     if isinstance(a, dict) and str(a.get("order_id") or "") in ids}
            # #980 (nightly fuzz): a fill's quantity the venue gave as "inf", a negative or not a number is an
            # answer that cannot be used: the cancel is not confirmed on it (an "inf" read as "filled" before)
            # (read through broker/payloads.number, as read_fills does: PayloadError is a ValueError, caught below).
            # A row with no quantity at all is not a fill read_fills would book either: it is left out of the sum
            # (not counted) and the open orders and the remaining fills decide; only a quantity that is there but
            # cannot be used confirms nothing.
            # #1345 (nightly fuzz): the sum too. Two finite quantities of 1e308 added up to inf ("filled", cum=inf),
            # and no venue fills an order beyond its quantity: such a sum confirms nothing either (recorded once). A
            # fill of the other side under the record (a bracket's leg, as read_fills books it) is not its quantity.
            filled = float(sum(payloads.number(a["qty"], "fill qty", positive=True) for a in fills.values()
                               if a.get("qty") is not None and a.get("side") != _OTHER.get(r.side)))
            if not math.isfinite(filled) or filled > r.qty + 1e-9:
                why = "not finite" if not math.isfinite(filled) else f"above the order's quantity {r.qty:g}"
                self._refused(f"order:{r.coid}", f"order {r.coid}: its fills add up to {filled:g}, {why}"[:200],
                              "fill activities")
                return False
            want = self.position(r.symbol) if self.position is not None else None
            if want is not None:  # #1345: a position the venue gave as "nan" compared False and confirmed the cancel
                have = payloads.number((self.broker.positions().get(r.symbol) or {}).get("qty") or 0.0,
                                       "position qty")
                late = sum((x.cum - x.booked) * (1 if x.side == "buy" else -1) for x in self.orders.values()
                           if x.symbol == r.symbol and x is not r and x.cum > x.booked + 1e-9)
                # this order's own fills the ledger has not booked yet, by the activities or by its last view (`cum`)
                late += max(max(filled, r.cum) - r.booked, 0.0) * (1 if r.side == "buy" else -1)
                off = have - float(want) - late  # soak 24 Dec (seed 74969467): a buy's fill can be late as well
                if off < -1e-9 if r.side == "sell" else off > 1e-9:
                    log.warning("%s: not among the open orders, but the venue holds %g %s and the ledger %g: its "
                                "end waits for the order's own view", r.coid, have, r.symbol, float(want) + late)
                    return False
        except Exception as x:  # BrokerError, or an answer of the wrong shape: nothing is confirmed
            log.warning("%s: cancel not confirmed: the order read failed (%s) and so did the open orders, the "
                        "activities or the position (%s)", r.coid, e.status, str(x)[:120])
            return False
        self.invalid.pop(f"order:{r.coid}", None)
        cum = float(max(filled, r.cum))  # #980: a float always (an int 0 was journalled when nothing filled)
        ended = St.CANCELED if r.state is St.PENDING_CANCEL else St.EXPIRED
        state = St.FILLED if cum >= r.qty - 1e-9 else ended
        self.cancel_asked.pop(r.coid, None)
        self._state(r, state, venue=str(state), cum=cum,
                    reason=(f"{state}: not among the open orders, {cum:g} of {r.qty:g} filled by the activities (the "
                            f"order read failed: {e.status})")[:200])
        log.warning("%s: confirmed %s from the open orders and the activities (the order read failed: %s)",
                    r.coid, state, e.status)
        return True

    def _resend_listed(self, r: OrderRecord, o: dict) -> None:
        """#1462 (DST 2797259896): the open orders list an order whose cancel this record asked for, while the
        single-order read is down. The venue's own `pending_cancel` says it has the request: wait. Any other status
        says the request never arrived (a kill between the journal entry and the call, a dropped request): it is
        asked again on #491's schedule, as `_poll` does when the order read answers. Before, the resend lived only
        behind that read, so a down order endpoint held the cancel, and every due sale behind it, until it came
        back. The resend changes nothing else: the cancel is confirmed only by a later read."""
        if o.get("status") == "pending_cancel":
            return
        asked, n = self.cancel_asked.get(r.coid, (None, 0))
        wait = min(CANCEL_RESEND_S * 2 ** max(n - 1, 0), CANCEL_RESEND_MAX_S)
        if asked is not None and (self.now() - asked).total_seconds() < wait:
            return
        self.errors.append((r.coid, f"cancel sent again (request {n + 1}): the open orders still list the order "
                                    f"{o.get('status')} (the order read is down)"))
        self._ask_cancel(r)

    def _miss(self, r: OrderRecord) -> None:
        """A lookup by client id found nothing."""
        now = self.now()
        if r.last_miss and (now - _ts(r.last_miss)).total_seconds() < LOOKUP_GAP_S:
            return  # looked a moment ago: this miss says nothing new
        misses = r.misses + 1
        age = (now - _ts(r.created)).total_seconds() if r.created else 1e9
        if r.state in UNCONFIRMED and misses >= LOST_LOOKUPS and age >= LOST_AFTER_S:
            found, why = self._lost_evidence(r, over=_day_over(r, now))
            if found is not None:  # the venue has it after all (the lookup lags): this record's order
                self._adopt(r, found)
            elif why:
                self._state(r, St.UNKNOWN, reason=f"not lost: {why}"[:200], misses=misses, last_miss=now.isoformat())
                self.errors.append((r.coid, f"not lost: {why}"[:200]))
            else:  # soak 30 Nov (seed 797035261): after a submit without an answer the call was made: say so
                self._state(r, St.REJECTED, reason=LOST_UNANSWERED if r.state is St.UNKNOWN else LOST, misses=misses,
                            last_miss=now.isoformat(), refused=r.refused)
        else:
            self._state(r, r.state, misses=misses, last_miss=now.isoformat())

    def _lost_evidence(self, r: OrderRecord, *, over: bool = False) -> tuple[dict | None, str | None]:
        """M9 1.11 (#436): the last reads before an unconfirmed order is called lost. (order, None): the venue has
        it, adopt it. (None, why): it may have reached the venue, or the venue could not be read: not lost.
        (None, None): no trace of it anywhere. `over` (the New York day of the intent has ended): circumstantial
        evidence no longer holds the order (a fill on an order that cannot be read, the position against the
        ledger); the order itself is still looked for, and a venue that cannot be read is still not lost."""
        ids = {r.coid, *r.client_ids}
        try:
            for o in self.broker.open_orders():
                if o.get("client_order_id") in ids:
                    return o, None
            after = _ts(r.created) - FILL_LOOKBACK if r.created else None
            checked: set[str] = set()
            for a in self.broker.activities(after, types=("FILL",)):
                oid = str(a.get("order_id") or "")
                if not oid or oid in self.by_id or oid in checked or a.get("symbol") != r.symbol \
                        or a.get("side") != r.side:
                    continue
                checked.add(oid)
                try:
                    o = self.broker.order(oid)
                except BrokerError as e:
                    if e.status != 404:
                        raise
                    o = None
                if o is not None and o.get("client_order_id") in ids:
                    return o, None
                if (o is None or not o.get("client_order_id")) and not over:  # a fill nobody can name: maybe its
                    return None, f"a {r.side} fill in {r.symbol} since the intent on order {oid}, which cannot be read"
            want = self.position(r.symbol) if self.position is not None and not over else None
            if want is not None:
                p = self.broker.positions().get(r.symbol)
                have = payloads.number((p or {}).get("qty") or 0.0, "position qty")  # #1345: never a NaN
                late = sum((x.cum - x.booked) * (1 if x.side == "buy" else -1) for x in self.orders.values()
                           if x.symbol == r.symbol and x is not r and x.cum > x.booked + 1e-9)
                extra = have - float(want) - late  # shares the ledger and the known orders do not explain
                if (extra > 1e-9 and r.side == "buy") or (extra < -1e-9 and r.side == "sell"):
                    return None, (f"the venue's position in {r.symbol} is {have:g}, the ledger and the known "
                                  f"fills give {float(want) + late:g}")
        except BrokerError as e:
            return None, f"the venue could not be read ({e.status}: {_reason(e)})"
        except Exception as e:
            return None, f"the venue could not be read ({type(e).__name__}: {str(e)[:120]})"
        return None, None

    def resolve(self) -> list[OrderRecord]:
        """Look up every order the venue has not confirmed, BY CLIENT ORDER ID, before anything else."""
        out = []
        for r in list(self.live.values()):
            if r.state in UNCONFIRMED:
                try:
                    o = self.broker.order_by_client_id(r.coid)
                except BrokerError as e:
                    self.errors.append((r.coid, f"lookup: {e.status}: {_reason(e)}"))
                    continue
                if o is None:
                    self._miss(r)
                else:
                    self._adopt(r, o)
                out.append(r)
        return out

    def recover(self) -> list[OrderRecord]:
        """Start-up: unconfirmed orders are looked up by client id, then every open one is polled and the
        activities are read, so the book is the venue's before any decision."""
        out = self.resolve()
        self.sync()
        return out

    def sync(self) -> list[Fill]:
        """Book new fills from the account activities, then poll every open order the venue knows."""
        self.resolve()
        fills = self.read_fills()
        for r in list(self.live.values()):
            if r.open and r.order_id and r.state not in UNCONFIRMED:
                self._poll(r)
        return fills

    def _own_run(self, coid: str) -> int | None:
        """This manager's run for the order's `om_intent`; None when the client id names another run."""
        return self.run_id if run_of(coid) in (None, run_tag(self.run_id)) else None

    def fill_run(self, r: OrderRecord) -> int | None:
        """Audit 6, E16-6 (#1590) / E26-1 (#1533): the run a fill of `r` is booked to: the run that sent the order,
        also when its activity comes after a new run began. It is the run its `om_intent` names. An order journalled
        before that says it only in its client id, which keeps 12 of a live run id's 16 digits, so runs of one
        journal share them: then it is the run whose `run` entry stood last before the order's. Else this manager's
        run. None for a manager without a run (research: `om_fill`)."""
        if self.run_id is None:
            return None
        if r.run_id is not None:
            return r.run_id
        tag = run_of(r.coid)
        if tag is None or (tag == run_tag(self.run_id) and len(tag) < RUN_TAG_MAX):  # not cut: the run itself
            return self.run_id
        found, sent = [], False
        try:
            for _, _, kind, b in self.journal.entries(kinds=("run", "om_intent")):
                if kind == "om_intent":
                    sent = sent or b.get("coid") == r.coid
                elif b.get("run_id") is not None and run_tag(b["run_id"]) == tag and not (sent and found):
                    found.append(b["run_id"])
        except Exception:  # a journal that cannot list its runs: as before, this manager's run
            return self.run_id
        if found:
            return found[-1]
        return int(tag) if tag.isdigit() and len(tag) < RUN_TAG_MAX else self.run_id  # an id not cut: the run itself

    def _missed_sales(self, look: Mapping[str, datetime], before: datetime) -> list[dict]:
        """R19-ENGINE-3: the sales `read_fills` no longer asks for, because Alpaca listed them later than FILL_LOOKBACK
        after a newer fill was booked. Only sales of the stocks in `look` since the run holds them, on orders this
        manager does not know (its own late fills have `settling`): no other old fill comes back. A read of its own, so
        one that fails (years of fills are refused as truncated) costs the usual read nothing."""
        if not look or min(look.values()) >= before:
            return []
        try:
            rows = self.broker.activities(min(look.values()), types=("FILL",))
        except BrokerError as e:
            self.errors.append(("", f"activities since {min(look.values())}: {e.status}: {_reason(e)}"))
            return []
        return [a for a in (rows if isinstance(rows, list) else ()) if isinstance(a, dict)
                and str(a.get("side")).startswith("sell") and a.get("symbol") in look
                and str(a.get("order_id")) not in self.by_id
                and (t := _ts_or_none(a.get("transaction_time"))) is not None and look[a["symbol"]] <= t < before]

    def _late_lost(self, before: datetime) -> list[dict]:
        """Soak of 28 Dec 2026 (seed 913289748): the fills of an order called lost that `read_fills` no longer asks
        for, because the venue listed them after a newer fill was booked (a day late, there): they were never read and
        the shares stayed unbooked. Only while the order is under watch, and only fills `_claim` proves to be of a
        watched order (its client order id): no other old fill comes back. A read of its own, as `_missed_sales` has:
        the usual read, and what it does with every other fill, stays as it is, also when this one fails."""
        lost = self._watched()
        if not lost or (after := min(_ts(r.created) for r in lost) - FILL_LOOKBACK) >= before:
            return []
        try:
            rows = self.broker.activities(after, types=("FILL",))
        except BrokerError as e:  # tried again at the next read; not in `errors`: the usual read was answered
            log.warning("fills of orders called lost, since %s: %s: %s", after, e.status, _reason(e))
            return []
        want, out = {(r.symbol, r.side) for r in lost}, []
        for a in rows if isinstance(rows, list) else ():
            if not isinstance(a, dict) or (a.get("symbol"), a.get("side")) not in want \
                    or str(a.get("id")) in self.seen or str(a.get("id")) in self.foreign \
                    or (t := _ts_or_none(a.get("transaction_time"))) is None or t >= before:
                continue
            try:
                payloads.fill(a)
            except PayloadError:
                continue  # as the usual read, which never sees it
            if str(a.get("order_id")) in self.by_id or self._claim(a) is not None:
                out.append(a)
        return out

    def read_fills(self) -> list[Fill]:
        look, self.look = self.look, {}
        after = self._fills_from() if self.last_fill is None else self.last_fill - FILL_LOOKBACK
        # QA-Ops on #545: a refused fill (kept in `foreign`) may carry a time that cannot be read: it is left out of
        # the window instead of raising on every read (which froze the booking of every later fill)
        pending = [t for a in self.foreign.values() if a.get("transaction_time")
                   and (t := _ts_or_none(a["transaction_time"])) is not None]
        if after is not None and pending:  # a fill not yet attributed is read again until it is
            after = min(after, min(pending) - FILL_LOOKBACK)
        waiting = [_ts(r.created) for r in list(self.settling.values()) if r.created]
        if after is not None and waiting:  # #507: a finished order's unbooked fill may be older than the last fill
            after = min(after, min(waiting) - FILL_LOOKBACK)  # booked: read from its order's start until it is
        try:
            rows = self.broker.activities(after, types=("FILL",))
        except BrokerError as e:
            self.errors.append(("", f"activities: {e.status}: {_reason(e)}"))
            return []
        out = []
        if not isinstance(rows, list):  # #545: an answer that is not a list of activities: nothing is read
            self.errors.append(("", f"activities: not a list ({type(rows).__name__})"))
            return []
        if look and after is not None:
            rows = self._missed_sales(look, after) + rows
        if after is not None:
            rows = self._late_lost(after) + rows
        for a in rows:
            if not isinstance(a, dict):  # #545: cannot even be named: counted, nothing booked
                self._refused(f"activity:{len(self.invalid)}", f"an activity is not an object: {a!r}"[:200],
                              "activity")
                continue
            aid = str(a.get("id"))
            if aid in self.seen:
                continue  # a duplicate event: booked once
            try:
                a = payloads.fill(a)
            except PayloadError as e:  # #545: never booked; a fill nobody can attribute, so the symbol is blocked
                self._refused(aid, f"activity {aid}: {e}"[:200], "fill activity")
                self.foreign[aid] = {**a, payloads.INVALID: str(e)}
                continue
            coid = self.by_id.get(str(a.get("order_id")))
            r = self.orders.get(coid) if coid else None
            if r is None:
                r = self._claim(a)  # #535: an order called lost that the venue had after all
            if r is None:  # not ours, or not yet known to be ours (an unknown order is resolved later)
                self.foreign[aid] = dict(a)
                continue
            self.foreign.pop(aid, None)
            if r.symbol != a["symbol"]:  # #545: our order's id on another stock: not booked (the side may differ:
                # a bracket's stop leg sells under the buy's record)
                why = f"activity {aid}: a {a['side']} of {a['symbol']} on order {r.coid} ({r.side} {r.symbol})"
                self._refused(aid, why[:200], "fill activity")
                self.foreign[aid] = {**a, payloads.INVALID: why[:200]}
                continue
            if r.coid in self.owner_booked and r.booked + float(a["qty"]) > r.cum + 1e-9:
                # #529: the owner booked this order's missing fill from its view; its activity came after all. The
                # shares are in the book already: recorded as seen, not booked twice (a price difference to the
                # owner's booking, if any, shows in the cash reconciliation)
                self._append("om_covered", {"coid": r.coid, "activity": aid, "qty": float(a["qty"]),
                                            "px": float(a["price"])})
                log.warning("%s: activity %s came after the owner's booking: not booked again", r.coid, aid)
                continue
            # #1345: each fill is checked (payloads.fill), their sum on one order was not: two 1e308 fills made its
            # `booked` inf (the ledger's sleeve with it). No venue fills an order beyond its own quantity (a bracket's
            # one exit leg books under the entry's record: twice it): such a fill is kept as one nobody can attribute
            cap = r.qty * (2 if r.order_class in ("bracket", "oto") else 1)
            booked, value = r.booked + float(a["qty"]), r.value + float(a["qty"]) * float(a["price"])
            if not (math.isfinite(booked) and math.isfinite(value) and booked <= cap + 1e-9):
                why = (f"activity {aid}: {a['qty']:g} more of {r.coid} ({r.booked:g} booked) is beyond the order's "
                       f"quantity {cap:g}")
                self._refused(aid, why[:200], "fill activity")
                self.foreign[aid] = {**a, payloads.INVALID: why[:200]}
                continue
            rid = self.fill_run(r)
            f = Fill(r.coid, aid, r.strategy, str(a["symbol"]), str(a["side"]), float(a["qty"]), float(a["price"]),
                     float(a.get("fees") or 0.0), a.get("transaction_time"), r.purpose, rid)
            body = {"coid": f.coid, "activity": aid, "strategy": f.strategy, "symbol": f.symbol, "side": f.side,
                    "qty": f.qty, "px": f.px, "fees": f.fees, "ts": f.ts, "purpose": f.purpose,
                    "session": r.session}
            if rid is not None:
                if rid != self.run_id:
                    log.warning("%s: fill %s of run %s booked to that run, not to run %s (E16-6)", r.coid, aid, rid,
                                self.run_id)
                self._append("fill", {"run_id": rid, **body})
            else:
                self._append("om_fill", body)
            out.append(f)
            if self.on_fill is not None:
                self.on_fill(f, r)
        return out

    # ---------------------------------------------------------------- 5.13 (#693): a fail-safe's sale, booked
    def book_failsafe_sale(self, aid: str, parts: Sequence[tuple[str, float]], *, session: str,
                           reason: str, by: str = "watchdog", client_order_id: str | None = None) -> list[dict]:
        """Audit 2, 5.13 (#693, #529's watchdog half): the fill `aid`, kept in `foreign` (an order this manager does
        not know), is a sale the watchdog made (its close record names the order): booked as the ledger's `fill`
        entries of this run, one per sleeve in `parts` [(strategy, shares)], at the activity's price, its fee
        shared by shares, under the activity's id (so it is read and booked once, also after a restart). Purpose
        `flatten`, like the engine's own flatten sales. The caller has checked that the sleeves hold the shares.
        Returns the journalled bodies (the caller folds them into the engine's ledger).
        Audit 3 E-7 (#855): every entry names all the sale's sleeves (`sleeves`), so the first one written holds the
        whole booking: a kill before the last is completed by `finish_failsafe_sales` (the activity is already
        `seen` and is never read as foreign again). `by`: the fail-safe that sold (watchdog or deadman);
        `client_order_id`: the sale's shared fail-safe id, when it is known."""
        a = self.foreign.get(aid)
        if a is None or a.get(payloads.INVALID) or self.run_id is None or str(a.get("side")) != "sell":
            return []
        total = sum(q for _, q in parts)
        if total <= 1e-9 or abs(total - float(a["qty"])) > 1e-9:
            return []
        if len({st for st, _ in parts}) != len(parts):
            return []  # one entry per sleeve: a sleeve named twice is not a booking this can complete
        fees = float(a.get("fees") or 0.0)
        sleeves = [[str(st), float(q)] for st, q in parts]
        out = []
        for strategy, q in parts:
            body = {"run_id": self.run_id, "activity": aid, "strategy": strategy, "symbol": str(a["symbol"]),
                    "side": "sell", "qty": float(q), "px": float(a["price"]), "fees": fees * float(q) / total,
                    "ts": a.get("transaction_time"), "purpose": "flatten", "session": session,
                    "order_id": str(a.get("order_id")), "by": str(by), "reason": str(reason)[:200],
                    "client_order_id": client_order_id, "sleeves": sleeves}
            self._append("fill", body)
            out.append({k: v for k, v in body.items() if v is not None})
        self.foreign.pop(aid, None)
        return out

    def finish_failsafe_sales(self) -> list[dict]:
        """Audit 3 E-7 (#855): the sleeves of a fail-safe sale whose booking a kill cut short (its first entry is
        in the journal, a later sleeve's is not), journalled now from the first entry's own facts (price, fee share,
        time, order): nothing is read from the venue. Returns the bodies (the caller folds them into the ledger).
        Without a run nothing is written."""
        if self.run_id is None:
            return []
        out = []
        for first, plan, done in list(self.failsafe_sales.values()):
            if float(first.get("qty") or 0) <= 1e-9:
                continue
            per_share = float(first.get("fees") or 0.0) / float(first["qty"])  # the sale's fee, shared by shares
            for strategy, q in plan:
                if strategy in done:
                    continue
                body = {**first, "strategy": strategy, "qty": float(q), "fees": per_share * float(q)}
                self._append("fill", body)
                out.append({k: v for k, v in body.items() if v is not None})
        return out

    # ---------------------------------------------------------------- #529: the owner's word on an unbooked fill
    def owner_check(self, coid: str, venue: float, booked: float, now: datetime) -> tuple[OrderRecord, dict]:
        """#529 (the rule of #493: confirm exactly what you saw): the finished order `coid` whose filled shares
        (`venue`) the ledger has not all booked (`booked`), as the owner's screen showed it. The venue is read
        again; ValueError, in the owner's words, unless everything is still exactly that: the order is finished,
        its New York day is over (until then its activity is on its way, #524), nothing was booked or waived for
        it since, and the venue's view still has that filled quantity, readable (broker/payloads.order) with an
        average fill price above zero. Returns the record and the venue's view. Changes nothing."""
        r = self.orders.get(str(coid))
        if r is None:
            raise ValueError(f"the order {coid} is not one of the engine's")
        if r.coid not in self.settling:
            raise ValueError(f"the order {coid} has nothing unbooked any more: check again")
        if not _day_over(r, now):
            raise ValueError(f"the order {coid} is of today: its fill is usually reported within the day")
        try:
            shown = (float(venue), float(booked))
        except (TypeError, ValueError):
            raise ValueError(f"the command does not say what was shown for the order {coid}") from None
        if abs(shown[0] - r.cum) > 1e-9 or abs(shown[1] - r.booked) > 1e-9:
            raise ValueError(f"the order {coid} has changed since it was shown: check again and decide again")
        if not r.order_id:
            raise ValueError(f"the order {coid} has no id at the venue to read it by")
        try:
            o = self.broker.order(r.order_id)
        except BrokerError as e:
            raise ValueError(f"the venue could not be read for the order {coid} ({e.status}): nothing done") from None
        filled, px = _pos(o.get("filled_qty")), _pos(o.get("filled_avg_price"))  # the checks of #545, locally
        if filled is None or px is None or filled > float(_pos(o.get("qty")) or r.qty) + 1e-9:
            raise ValueError(f"the venue's view of the order {coid} cannot be read (filled {o.get('filled_qty')!r} "
                             f"at {o.get('filled_avg_price')!r}): nothing done")
        if abs(filled - r.cum) > 1e-9:
            raise ValueError(f"the venue now shows {o.get('filled_qty')} filled for the order {coid}, not "
                             f"{r.cum:g}: check again")
        return r, {**o, "filled_avg_price": px}

    def book_missing(self, r: OrderRecord, o: dict, *, by: str, reason: str) -> Fill:
        """#529 "book it": the shares the venue filled and no activity reported are booked to the order, at the
        venue's average fill price (`o` from `owner_check`), without fees (a fee shows in the cash reconciliation
        as before). Its activity id is `owner:<coid>:<filled>`, so it is booked once; an activity of the order that
        still comes is then recorded as covered (`om_covered`), not booked again."""
        qty = r.cum - r.booked
        px = float(o["filled_avg_price"])
        aid = f"{OWNER_FILL}{r.coid}:{r.cum:g}"
        rid = self.fill_run(r)
        f = Fill(r.coid, aid, r.strategy, r.symbol, r.side, qty, px, 0.0, self.now().isoformat(), r.purpose, rid)
        body = {"coid": f.coid, "activity": aid, "strategy": f.strategy, "symbol": f.symbol, "side": f.side,
                "qty": f.qty, "px": f.px, "fees": 0.0, "ts": f.ts, "purpose": f.purpose, "session": r.session,
                "by": by, "reason": str(reason)[:200]}
        self._append("fill", {"run_id": rid, **body} if rid is not None else body)
        if self.on_fill is not None:
            self.on_fill(f, r)
        return f

    def waive(self, r: OrderRecord, *, by: str, reason: str) -> None:
        """#529 "accept it": the order's filled shares that no activity booked are no longer counted as unbooked
        (the books stay as they are: the owner accepts the difference). An activity that still comes is booked as
        any fill, so the books follow the venue's report."""
        self._state(r, r.state, waived=r.cum, reason=f"unbooked accepted by {by}: {reason}"[:200])

    def snapshot(self) -> dict:
        return {c: {**asdict(r), "state": str(r.state)} for c, r in self.orders.items()}


_OTHER = {"buy": "sell", "sell": "buy"}


def _num(v) -> float | None:
    try:
        return None if v is None else float(v)
    except (TypeError, ValueError):
        return None


_OWN = re.compile(r"^kb\d+-[A-Za-z0-9_.]+-[A-Za-z0-9_.]+-\d{8}-[A-Za-z0-9_.]+-\d+$")  # client_order_id's form


def _base(coid: str) -> str:
    return coid.rsplit("-", 1)[0]


def _attempt(coid: str) -> int:
    tail = coid.rsplit("-", 1)[-1]
    return int(tail) if tail.isdigit() else 0


def refusal(e: BrokerError) -> str:
    """Audit 4, E-4: what a submit's error says of the order.

    - "unknown": no answer, a 5xx, or "client_order_id must be unique" without the order read back, recognised from
      the body under ANY status and before every class below (fuzz run 49018996752: a 429 with that body was booked
      "not taken" and the next pass would have sent a new id): the venue may have the order (looked up by its
      client id, as before);
    - "not_taken": the venue answered and made no order, for a reason that passes: 401 (credentials refused; the
      12 Dec 08:57 UTC burst from Alpaca's front end), a 403 whose body is an HTML page (the front end's, not
      the venue's JSON refusal of the order) and 429 (the rate limit, soak of 30 Nov). A new attempt may go at
      the next pass. So is #1561's `NotSent` (status 0, but no request left this process: the local budget had
      no slot before the deadline);
    - "refused": any other 403 (buying power, a wash trade, the lease's fence): rejected, as before;
    - "final": 400, 404, 405, 422: the order itself is wrong (an asset not found or not active, a bad quantity):
      rejected, and an alarm (`OrderManager.refusals`)."""
    body = str(e.body or "")
    if names_client_order_id(body):  # fuzz 49018996752: body first, under ANY status (a 429, a 401, a 403 too)
        return "unknown"
    if isinstance(e, NotSent):  # #1561 (audit 6, R6-3): the call never left this process: the venue has nothing
        return "not_taken"
    if e.status in (401, 429):
        return "not_taken"
    if e.status == 403:
        return "not_taken" if body.lstrip().startswith("<") else "refused"
    if e.status in FINAL_REFUSALS:
        return "final"
    return "unknown"


def _said_no(e: BrokerError) -> str | None:
    """R7-ORDER-1: the venue's own refusal (status and words) in the error of an order that may be there from an
    earlier call, else None: no answer, a rate limit, a refused sign-in, the lease's fence, the trading gate."""
    e = e.repeat or e
    if refusal(e) not in ("refused", "final") or isinstance(e, order_path.NotAllowed) \
            or str(e.body or "").startswith("fenced:"):
        return None
    return f"{e.status}: {_reason(e)}"


def _reason(e: BrokerError) -> str:
    return str(e.body or e)[:160]


def _pos(v) -> float | None:
    """#529: a finite number above zero from the venue (a decimal string or a number), else None."""
    if isinstance(v, bool) or not isinstance(v, (str, int, float)):
        return None
    try:
        x = float(v)
    except ValueError:
        return None
    return x if math.isfinite(x) and x > 0 else None


def _day_over(r: OrderRecord, now: datetime) -> bool:
    """The New York calendar day of the order's intent has ended (an intent without a time: long ago)."""
    if not r.created:
        return True
    return now.astimezone(_NY).date() > _ts(r.created).astimezone(_NY).date()


def _ts_or_none(v) -> datetime | None:
    try:
        return _ts(v)
    except (TypeError, ValueError):
        return None


def _ts(v) -> datetime:
    t = v if isinstance(v, datetime) else datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=UTC)
