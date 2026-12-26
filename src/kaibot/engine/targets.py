"""The target reconciliation loop for multi-day sleeves (S78, issue #118; decision 15 section 3): once per decision
time, orders = target shares - (broker-confirmed position + working orders), per (strategy, symbol).

Self-healing and idempotent: a missed fill, a restart or a manual trade is corrected at the next run, and running
it twice sends nothing new, because the first run's orders are working when the second one looks. A working order
that no longer fits the target is cancelled first and the difference is sent at the next run, once the cancel is
confirmed (never two orders racing for one sleeve). An order is not sent when the order manager has an
unconfirmed order in the symbol, when a finished order's fill is not booked yet (#333: its shares are neither
held nor working), when reconciliation refuses it (engine/reconcile.py: an open difference refuses
buys, never a sale that only reduces exposure), or when the
execution style refuses it (window, fractional shares): each such key is reported with the reason. A sale first
frees the shares a protective stop holds (engine/protect.py) and goes out once they are free.

The pre-send gate (M9 1.16, issue #441): `presend(target, side, shares)` is asked once every other check has
passed, before a sale's protective stop is released, and its reason withholds the order (`LoopResult.withheld`):
nothing is journalled or sent for it and no attempt number is used, so the next run of the loop (the next tick, or
the next session's carry-over) asks again. The live gate (execution.PreSendGate) gives a reason for buys only: a
sale is never withheld. Audit 4, S-1: the gate's cash budget (execution.CashBudget) may answer a `CashCut` instead:
the shares that fit are sent (the order's meta says `cash_cut`) and the rest is withheld; while that order works,
the sleeve's missing shares are reported withheld again, not a moved book (the order is not cancelled).

The clock (fourth audit, E-2, #1193): the loop reads `clock()` before EVERY order, never one `now` for the pass.
`until` (the send window's end, 15:57 ET or the early close less three minutes) ends the pass: from then on every
order still to send is WITHHELD with the reason `WINDOW_OVER` (no journal, no order, no attempt number used: the
caller's carry rules take it, as for a buy the pre-send gate withheld). It is checked before a sale's protective
stop is released (a withheld sale keeps its stop) and again right before the submit, after a slow release, so no
order of the loop leaves at or after `until`. A slow venue (4.9 s an order on 4 Dec) or a late pass can no longer
send DAY market orders after the window or after the close (Alpaca queues those for the next open).

The pass cap (E-9, #1194): `cap` (`PassCap`) counts the orders this loop sends and their value at the caller's
prices; once its order count or value is reached every further BUY is withheld (`CAP_REACHED`). A sale is never
withheld by it (it only takes risk off), but it counts.

The targets come from the portfolio builder (`risk/portfolio.PortfolioBuilder.build(...).targets`, which `targets_
from_plan` turns into this loop's input) or, on the research path, from the frozen sizing of the pre-registrations
(engine/daily.py). The loop itself never sizes anything.
"""

from __future__ import annotations

import contextlib
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, time
from zoneinfo import ZoneInfo

from kaibot.broker.authority import sending_until
from kaibot.engine.execution import NY, CashBudget, CashCut, ExecutionPolicy, ExecutionRefused
from kaibot.engine.ledger import whole_count
from kaibot.engine.orders import UNCONFIRMED, OrderManager, OrderRecord

Key = tuple[str, str]


@dataclass(frozen=True)
class Target:
    strategy: str
    symbol: str
    shares: int
    purpose: str = "target"
    meta: dict = field(default_factory=dict)

    @property
    def key(self) -> Key:
        return (self.strategy, self.symbol)


@dataclass
class LoopResult:
    sent: list[OrderRecord] = field(default_factory=list)
    canceled: list[str] = field(default_factory=list)
    skipped: list[tuple[Key, str]] = field(default_factory=list)
    deferred: list[Key] = field(default_factory=list)  # a sale waiting for its protective stop to free the shares
    withheld: list[tuple[Key, str, str]] = field(default_factory=list)  # (key, side, why): the pre-send gate (1.16)
    aged: list[tuple[Key, str]] = field(default_factory=list)  # a sale no longer waiting for an old unbooked fill
    capped: list[tuple[Key, str]] = field(default_factory=list)  # #1590 E16-4: a sale cut to the venue's share count


WINDOW_OVER = "withheld: the send window is over"  # E-2 (#1193): the pass reached `until`; carried, never sent late
CAP_REACHED = "withheld: the pass cap is reached"  # E-9 (#1194): this pass's order count or value


@dataclass
class PassCap:
    """E-9 (#1194): the most one pass of the target loop sends: `max_orders` orders (sales and buys) and
    `max_value` dollars of them at `price(symbol)` (None: the value of that order is not known and not counted).
    Only BUYS are withheld once it is reached; `sent`, `value` and `hit` say what happened."""

    max_orders: int
    max_value: float
    price: Callable[[str], float | None] = lambda symbol: None
    sent: int = 0
    value: float = 0.0
    hit: list[str] = field(default_factory=list)  # symbols of the buys it withheld

    def _value(self, symbol: str, qty: float) -> float:
        try:
            px = self.price(symbol)
        except Exception:
            px = None
        return float(qty) * float(px) if px is not None and px == px and px > 0 else 0.0

    def allows(self, symbol: str, side: str, qty: float) -> str | None:
        if side != "buy":
            return None
        if self.sent >= self.max_orders:
            why = f"{CAP_REACHED}: {self.sent} orders sent this pass (cap {self.max_orders})"
        elif self.value + self._value(symbol, qty) > self.max_value:
            why = (f"{CAP_REACHED}: ${self.value + self._value(symbol, qty):,.0f} of orders this pass "
                   f"(cap ${self.max_value:,.0f})")
        else:
            return None
        self.hit.append(symbol)
        return why

    def took(self, symbol: str, qty: float) -> None:
        self.sent += 1
        self.value += self._value(symbol, qty)


def _late(clock: Callable[[], datetime], until: datetime | None) -> str | None:
    """WINDOW_OVER with the time, when `clock()` is at or after `until`; else None."""
    if until is None:
        return None
    t = clock()
    if t < until:
        return None
    return f"{WINDOW_OVER} ({t.astimezone(NY):%H:%M:%S} ET, the window ended at {until.astimezone(NY):%H:%M:%S} ET)"


def targets_from_plan(plan, purposes: Mapping[Key, str] | None = None) -> list[Target]:
    """The portfolio builder's whole-share targets as this loop's input: sales first, then the rest, by key."""
    out = [Target(s, sym, int(q), (purposes or {}).get((s, sym), "target")) for (s, sym), q in plan.targets.items()]
    return sorted(out, key=lambda t: (plan.orders.get(t.key, 0) >= 0, t.key))


SESSION_TIFS = frozenset({"day", "cls", "opg"})  # the times in force that end with their session's close
CLS_CUTOFF = time(15, 50)  # #1014: a closing-auction order sent at or after this (ET) joins the NEXT auction
_NY = ZoneInfo("America/New_York")


def ended_with_session(r: OrderRecord, session: str | None) -> bool:
    """Soak of 5 Dec 2026 (run 47560236263, seed 797499980): an order of an EARLIER session whose time in force ends
    with that session (a DAY, close or open order) can trade nothing today, whatever the manager's record still says:
    the venue expired its unfilled part at that session's close. The record stays open until the order's lookup by
    id answers (with that read down all day, after the window), so the target loop counted its unfilled shares as
    working, found nothing to send for a due top-up and closed the send: the carry of a partly filled buy never went
    out. Such an order is no working order of today's target loop. An order nobody has confirmed yet is not judged
    here: it still blocks its symbol (`OrderManager.blocked`). Shares it filled that the books do not know yet are
    guarded as before: a fill the order reported (`unbooked`, #333/#507) and shares the venue holds beyond the
    ledger (the reconciliation's difference refuses the buy). Audit 8, T8-2 (#1853): that check stood on the session
    start's reconciliation, which can be older than the fill's report: the live send reconciles again first while such
    an order is unread (`live_daily.LiveDaily._check_unread`), and buys wait until it is clean."""
    return bool(session) and bool(r.session) and r.session < str(session) and r.tif in SESSION_TIFS \
        and r.state not in UNCONFIRMED and not _next_auction(r)


def _next_auction(r: OrderRecord) -> bool:
    """#1014 (weekly stateful seed 650006997): a closing-auction order sent in its session's evening (after the
    auction's cutoff) is for the NEXT session's auction: it is still working there. Counted as ended, the next
    session's send bought the sleeve's shares a second time beside it. (An early close's earlier cutoff is not
    known here: such an order is judged as before.)"""
    if r.tif != "cls" or not r.created:
        return False
    try:
        t = datetime.fromisoformat(str(r.created).replace("Z", "+00:00")).astimezone(_NY)
    except ValueError:
        return False
    return t.date().isoformat() == r.session and t.time() >= CLS_CUTOFF


def _working(om: OrderManager, key: Key, session: str | None = None) -> list[OrderRecord]:
    """The working (non-protective) orders of a sleeve that can still trade in `session` (None: every one)."""
    return [r for r in om.working(symbol=key[1], strategy=key[0])
            if r.purpose != "stop" and not ended_with_session(r, session)]


def working_shares(om: OrderManager, key: Key, session: str | None = None) -> float:
    """Shares the working (non-protective) orders of a sleeve still add (+) or take away (-) in `session` (an order
    of an earlier session that ended with it adds nothing: `ended_with_session`; None: every working order)."""
    return sum((r.left if r.side == "buy" else -r.left) for r in _working(om, key, session))


def reconcile_targets(om: OrderManager, policy: ExecutionPolicy, targets: Sequence[Target],
                      held: Mapping[Key, float], *, now: datetime, session: str, run="0", reconciler=None,
                      stops=None, quotes: Mapping[str, tuple[float, float]] | None = None,
                      sells_first: bool = True,
                      presend: Callable[[Target, str, float], str | CashCut | None] | None = None,
                      resend: bool = False, clock: Callable[[], datetime] | None = None,
                      until: datetime | None = None, cap: PassCap | None = None,
                      progress: Callable[[], None] | None = None) -> LoopResult:
    """`held`: broker-confirmed shares per sleeve (the ledger after the manager booked the venue's fills).
    `quotes`: symbol -> (bid, ask) for marketable limits. `sells_first`: sales before purchases (they fund them);
    False keeps the caller's order (the research path matches the harness's order of the auction).
    `presend`: the pre-send gate (execution.PreSendGate through the caller's quotes); None: no gate.
    `resend` (#775, the live daily path): an orphaned intent of this session (`OrderManager.orphan`: a process
    journalled it and died before the venue's answer) does not count as working. When it is the sleeve's only
    order and every check a new order would meet passes now, for the same side and shares and the same request,
    it is sent again under its own client order id (`OrderManager.resend`: the venue refuses a duplicate);
    otherwise it is skipped as an unconfirmed order, so the caller keeps its send open until the order is
    resolved (found, or called lost and a new attempt made). An orphan its lookup has not answered for yet is only
    waited on. Off (research), nothing changes.
    `clock` (E-2, #1193): the time read before every order (None: `now` all along, the research path, whose
    simulated time does not move inside a pass). `until`: no order at or after it (`WINDOW_OVER`, withheld).
    `cap` (E-9, #1194): `PassCap`, the most this pass sends (buys withheld beyond it).
    `progress` (E-1, #1196): called after every order sent and every cancel (the caller beats, throttled: a long
    send must not leave the heartbeat silent); never raises into the loop."""
    res = LoopResult()
    clock = clock or (lambda: now)

    def beat() -> None:
        if progress is not None:
            with contextlib.suppress(Exception):  # a report only: never stops the send
                progress()

    todo = []
    for t in targets:
        diff = int(t.shares) - float(held.get(t.key, 0.0)) - working_shares(om, t.key, session)
        if resend:  # #775: as if an orphan's order had not gone out (it may not have)
            diff += sum((r.left if r.side == "buy" else -r.left) for r in _orphans(om, t, session))
        diff = whole_count(diff)  # R17-ENGINE-1: what a float's arithmetic leaves beside a whole number is no fraction
        if abs(diff) < 1e-9:
            continue
        if diff < 0 and abs(diff - round(diff)) > 1e-9:
            # seed 2797256256 (14 Dec 2026): the sleeve holds a split's fraction the venue kept. The sale goes out for
            # the whole shares (the policy refuses a fraction, and the due sale waited a session); the fraction is
            # sold by its own `split_fraction` sale (corporate.CorporateActions._sell_split_fractions)
            whole = math.floor(-diff + 1e-9)
            if whole < 1:
                res.skipped.append((t.key, f"{t.symbol}: only a fraction of a share ({-diff:g}) to sell: its "
                                           "split_fraction sale sells it"))
                continue
            diff = -float(whole)
        todo.append((t, diff))
    if sells_first:
        todo.sort(key=lambda x: x[1] > 0)  # stable: the caller's order within sales and within purchases
    sold: dict[str, float] = {}  # #1590 E16-4: shares sold per symbol in this pass (a share cap is shared)
    for t, diff in todo:
        late = _late(clock, until)
        if late:  # E-2 (#1193): the window is over: this and every order after it is withheld (carried)
            res.withheld.append((t.key, "buy" if diff > 0 else "sell", late))
            continue
        # #333 (QA-Ops): filled at the venue, not booked yet. #507: whatever session the finished order belongs to
        # (yesterday's fill still unbooked today is not in `held` either: the target would be bought, or sold, twice)
        if om.unbooked(t.symbol, t.strategy) > 1e-9:
            # QA-Ops second key on #524: the wait must not freeze a sleeve's SALES for good when the activity never
            # arrives. A buy always waits (and the reconciliation's "unbooked" difference blocks it anyway). A sale
            # waits while the unbooked order is of today; from the next day on it goes out for the shares the
            # ledger holds less what the unbooked sales already took at the venue, and the result says so (`aged`).
            gone = om.unbooked_sold(t.symbol, t.strategy, now) if diff < 0 else None
            if gone is not None:
                diff = whole_count(min(diff + gone, 0.0))
            if gone is None or diff > -1e-9:
                res.skipped.append((t.key, "a fill the venue reported is not booked yet: waiting"))
                continue
            res.aged.append((t.key, f"a fill of an earlier day is still not booked: the sale of {abs(diff):g} "
                                    f"shares goes out without it ({gone:g} shares of unbooked sales left out)"))
        working = _working(om, t.key, session)  # not an earlier session's order that ended with it (5 Dec soak)
        orphans = _orphans(om, t, session) if resend else []
        if orphans and working == orphans and len(orphans) == 1:  # #775: the dead process's order, alone
            why = _resend(om, policy, t, diff, orphans[0], held, now=clock(), reconciler=reconciler, stops=stops,
                          presend=presend, quotes=quotes, clock=clock, until=until, cap=cap)
            if why is None:
                if cap is not None:
                    cap.took(t.symbol, abs(diff))
                with sending_until(clock, until):
                    res.sent.append(om.resend(orphans[0].coid))
                beat()
            elif why[0] == "withheld":
                res.withheld.append((t.key, why[1], why[2]))
            elif why[0] == "deferred":
                res.deferred.append(t.key)
            else:
                res.skipped.append((t.key, why[1]))
            continue
        if any(r.state in UNCONFIRMED for r in working):  # never cancel or add to an order nobody has confirmed
            res.skipped.append((t.key, om.blocked(t.symbol) or "unconfirmed order"))
            continue
        cut = [r.meta.get("cash_cut") for r in working if r.side == "buy" and (r.meta or {}).get("cash_cut")]
        if diff > 0 and working and len(cut) == len(working):  # audit 4, S-1: the cash budget's cut buy works on;
            res.withheld.append((t.key, "buy", str(cut[-1])))  # the rest is withheld, it is no moved book
            continue
        if working:  # the book moved under a working order: cancel, decide again next time
            for r in working:
                om.cancel(r.coid)
                res.canceled.append(r.coid)
                beat()
            continue
        side = "buy" if diff > 0 else "sell"
        # soak of 30 Nov 2026 (seed 797035261): a buy of this sleeve called lost today may still be at the venue
        # (the lookups lag): never a second buy beside it on its day. Its fill, if it comes, is adopted (#535); a
        # buy it did not make is carried at the next session (daily.ended_buys), when the day order is gone
        lost = om.lost_today(t.symbol, t.strategy, "buy", now) if side == "buy" else None
        if lost is not None:
            res.skipped.append((t.key, f"order {lost.coid} was called lost today and may still be at the venue: "
                                       "no second buy on its day"))
            continue
        top = reconciler.sale_cap(t.symbol, t.purpose) if side == "sell" and hasattr(reconciler, "sale_cap") \
            else None
        if top is not None and not om.blocked(t.symbol):
            # #1590 E16-4: an open share difference caps sales at min(ledger, broker), shared by the symbol's
            # sleeves in this pass. A sale above it was refused whole (the 60 shares the venue holds never went
            # out); it now goes out for the whole shares under the cap, and the rest waits
            left = float(math.floor(top - sold.get(t.symbol, 0.0) + 1e-9))
            if 1 <= left < abs(diff):
                res.capped.append((t.key, f"sale of {abs(diff):g} {t.symbol} cut to {left:g}: a share difference "
                                          f"caps sales at the venue's count ({top:g})"))
                diff = -left
            elif left < 1 and sold.get(t.symbol):
                res.skipped.append((t.key, f"an open share difference caps sales of {t.symbol} at {top:g}: this "
                                           "pass already sold them"))
                continue
            elif left < 1 and (reconciler.allows(t.symbol, side, t.purpose, abs(diff)) is None):
                # R17-QA-4: the owner accepted the missing shares and none is left at the venue: nothing to send, and
                # nothing to wait for in this session either
                res.capped.append((t.key, f"no sale of {abs(diff):g} {t.symbol}: the paper account holds none of "
                                          "them (difference accepted)"))
                continue
        why = om.blocked(t.symbol) or (reconciler.allows(t.symbol, side, t.purpose, abs(diff)) if reconciler
                                       else None)  # a sale that reduces exposure is never refused
        if why:
            res.skipped.append((t.key, why))
            continue
        why = presend(t, side, abs(diff)) if presend is not None else None
        meta, cut = t.meta, None
        if isinstance(why, CashCut):  # audit 4, S-1: the cash budget cut a buy: the shares that fit go out, the
            cut, diff, why = why, float(why.shares), None  # rest is withheld (below, once the cap and clock allow it)
        why = why or (cap.allows(t.symbol, side, abs(diff)) if cap is not None else None)
        why = why or _late(clock, until)  # E-2: the gate's read may have taken time
        if why:  # before the stop release: a withheld sale leaves its protective stop where it is
            res.withheld.append((t.key, side, why))
            continue
        if side == "sell" and stops is not None and not stops.release(t.key, float(held.get(t.key, 0.0)) + diff):
            res.deferred.append(t.key)
            continue
        late = _late(clock, until)  # E-2: a slow release; the stop the release freed is placed again by protect.py
        if late:
            res.withheld.append((t.key, side, late))
            continue
        if cut is not None:  # the cut buy goes out (cap and clock allowed it); its missing shares are withheld
            res.withheld.append((t.key, side, cut.why))
            meta = {**t.meta, "cash_cut": cut.why}
        coid = om.next_coid(run, t.strategy, t.symbol, session, t.purpose, side)
        bid, ask = (quotes or {}).get(t.symbol, (None, None))
        try:
            req = policy.request(t.symbol, side, abs(diff), clock(), coid, bid=bid, ask=ask)
        except ExecutionRefused as e:
            res.skipped.append((t.key, str(e)))
            continue
        with sending_until(clock, until):  # engine audit A6 (D1): a call that slept sends nothing after the window
            res.sent.append(om.submit(req, strategy=t.strategy, purpose=t.purpose, session=session, meta=meta))
        if cap is not None:
            cap.took(t.symbol, abs(diff))
        if side == "sell":
            sold[t.symbol] = sold.get(t.symbol, 0.0) + abs(diff)
        beat()
    return res


def _orphans(om: OrderManager, t: Target, session: str) -> list[OrderRecord]:
    """#775: the sleeve's orphaned intents of this session (`OrderManager.orphan`)."""
    return [r for r in om.working(symbol=t.symbol, strategy=t.strategy) if om.orphan(r, session)]


def _resend(om: OrderManager, policy: ExecutionPolicy, t: Target, diff: float, r: OrderRecord,
            held: Mapping[Key, float], *, now: datetime, reconciler, stops, presend,
            quotes, clock: Callable[[], datetime] | None = None, until: datetime | None = None,
            cap: PassCap | None = None) -> tuple[str, ...] | None:
    """#775: None when the orphan `r` may be sent again now under its own client id: its lookup by client id found
    nothing (`OrderManager.resendable`), the target still wants
    exactly its side and shares, nothing else blocks the symbol, the reconciliation and the pre-send gate let a new
    order of it through, a sale's protective stop frees the shares, and the execution policy would build the same
    request now. Otherwise why not (("skipped", why), ("withheld", side, why) or ("deferred",)): never sent then,
    it waits for its lookup (found, or lost and a new attempt)."""
    side = "buy" if diff > 0 else "sell"
    if not om.resendable(r):
        return ("skipped", f"order {r.coid} is unconfirmed (a restart): waiting for its lookup by client order id")
    if r.side != side or abs(abs(diff) - float(r.qty)) > 1e-9:
        return ("skipped", f"order {r.coid} is unconfirmed (a restart) and the target moved: waiting for its lookup")
    why = om.blocked(t.symbol, but=r.coid) or (reconciler.allows(t.symbol, side, t.purpose, abs(diff))
                                                if reconciler else None)
    if why:
        return ("skipped", why)
    why = presend(t, side, abs(diff)) if presend is not None else None
    if isinstance(why, CashCut):  # audit 4, S-1: the orphan's exact shares do not fit the cash: nothing is sent
        return ("withheld", side, why.why)
    why = why or (cap.allows(t.symbol, side, abs(diff)) if cap is not None else None)
    why = why or _late(clock or (lambda: now), until)
    if why:
        return ("withheld", side, why)
    bid, ask = (quotes or {}).get(t.symbol, (None, None))
    try:
        req = policy.request(t.symbol, side, abs(diff), now, r.coid, bid=bid, ask=ask)
    except ExecutionRefused as e:
        return ("skipped", str(e))
    if req != r.request():
        return ("skipped", f"order {r.coid} is unconfirmed (a restart) and its terms are not today's: waiting for "
                           "its lookup")
    if side == "sell" and stops is not None and not stops.release(t.key, float(held.get(t.key, 0.0)) + diff):
        return ("deferred",)
    late = _late(clock or (lambda: now), until)
    if late:
        return ("withheld", side, late)
    return None


def budget_presend(om: OrderManager, session: str, *, cash: Callable[[], float], floor: float,
                   price: Callable[[str, str], float | None],
                   gate: Callable[[Target, str, float], str | None] | None = None,
                   venue_cuts_at_print: bool = False
                   ) -> Callable[[Target, str, float], str | CashCut | None]:
    """Audit 4, S-1: the target loop's `presend` for one pass, shared by the live daily path and the research runner
    (one decision core): `gate` first (the live per-order checks, execution.PreSendGate; None in research), then the
    pass's cash budget (execution.CashBudget) for a buy. `cash()`: the run's cash now (read at every buy, so a fill
    booked during the pass is neither counted twice nor missed). `floor`: the $ the book keeps (its cash floor).
    `price(symbol, side)`: the live price of a buy (the ask) or a sale (the bid), else the sizing close; None when
    unknown. The working orders are this manager's open, non-protective orders that can still trade in `session`
    (`_working`'s rule), each at its limit when it has one (the most a buy pays), else at `price`. A sale is never
    withheld and never waits for a price.
    Audit 6 (E16-2, R6-2): buys spend only cash that is certain. Every order's filled shares the ledger has not
    booked yet (`cum` above `booked`/`waived`: working, finished and `settling`, or protective) count at `price`:
    a buy's cost, a sale's proceeds. A working buy counts every share not booked (`left`). A sale's unfilled shares
    (unconfirmed by the venue, the rest of a partial) bring nothing; they are `pending` (CashBudget.check: a buy
    that fits only with them waits for them instead of being cut).

    `venue_cuts_at_print` (the venue's truth, given by the caller that built the venue): True when the venue keeps
    this run's own cash book and makes Amendment 3's cut itself, at the fill price: the research runner's
    `SimBroker(cash_at="fill")`, whose cash is the run's cash (engine/daily.run_daily). Then a buy goes out whole and
    the venue cuts it at the print, which is the written rule and what the independent harness does; cutting it
    here as well, at a price before the print, would be a second, different cut. False on the live path: the paper
    account lends and its cash is the account's, not the run's, so nothing cuts at the fill and the budget makes the
    same cut before the send, at the live quote (the residual difference: the quote is not the print; the cash
    floor absorbs that move)."""
    budget = CashBudget(cash=0.0, floor=float(floor))

    def check(t: Target, side: str, qty: float):
        budget.last = None
        why = gate(t, side, qty) if gate is not None else None
        if why or side != "buy" or venue_cuts_at_print:
            return why
        working, pending, seen = [], 0.0, set()
        for r in list(om.working()) + list(getattr(om, "settling", {}).values()):
            if r.coid in seen:
                continue
            seen.add(r.coid)
            # audit 6, E16-2: filled at the venue, not in the ledger's cash yet (its FILL activity is on its way)
            unbooked = max(float(r.cum) - max(float(r.booked), float(r.waived)), 0.0)
            ended = not r.open or r.purpose == "stop" or ended_with_session(r, session)
            if r.side == "buy":
                # a working buy: every share not booked (left counts its filled-unbooked part); otherwise only that
                shares = r.left if not ended else unbooked
                if shares > 1e-9:
                    px = r.limit if r.limit is not None and r.limit > 0 else price(r.symbol, r.side)
                    working.append(("buy", shares, px))
                continue
            # audit 6, R6-2: a sale brings only what it has filled; its unfilled rest may never fill (`pending`)
            if unbooked > 1e-9:
                working.append(("sell", unbooked, price(r.symbol, r.side)))
            rest = max(float(r.left) - unbooked, 0.0) if not ended else 0.0
            if rest > 1e-9:
                px = price(r.symbol, r.side)
                if px is not None and math.isfinite(px) and px > 0:
                    pending += rest * px
        budget.cash = float(cash())
        return budget.check(t.symbol, qty, price(t.symbol, "buy"), working=working, pending=pending)

    check.budget = budget  # audit 4, S-2: the caller reads `budget.last` for the order's verdict
    return check
