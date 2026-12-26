"""Reconciliation of the ledger with the venue (S78, issue #118; audit D8): quantity per symbol and cash, from the
account's own records, at start-up and periodically. The engine refuses to ADD risk on a difference it cannot
explain; it never refuses to take risk off.

`compare` is pure. What it checks:
- quantity: the ledger's shares per symbol (all sleeves) against the broker's positions;
- fills: every FILL activity is booked once to an order the manager knows (`OrderManager.foreign`), and no order
  reports more filled shares than its booked activities (`unbooked`: the activity has not arrived yet);
- cash: the broker's cash change since the run began against the ledger's, plus dividends accrued at the ex-date
  and not yet paid (receivables).

Tolerance (cash): max(CASH_TOLERANCE_USD, CASH_TOLERANCE_PCT % of equity), $1 or 0.05%, $50 at $100k. It absorbs
what the ledger does not model to the cent: a regulatory fee taken and not yet posted (Alpaca's FEE activities are
booked at the next session start, #238), cash in lieu and dividend amounts rounded by the broker, and a dividend's
withholding. Quantity has no tolerance.

What is refused while a difference is open (`Reconciler.allows`):
- a buy in a symbol with a share, fill or unbooked difference, and every buy while cash differs;
- a sale of more shares than min(ledger, broker) in a symbol whose shares differ (it could sell shares that are
  not there). A smaller sale only reduces exposure and goes out;
- never: exits, flattens, protective stops, cancels (purposes in `NEVER_BLOCKED`).

A split the venue did not apply (#868 follow-up; Alpaca support, 12 Dec 2026: a PAPER account does not apply
splits like live, and a paper position can keep its OLD share count until support corrects it by hand). With the
ratio of the split the ledger booked for the symbol (`splits`), a share difference where the venue still holds
exactly the pre-split count (`split_not_applied`) is its own kind, `split_not_applied_at_venue`, not a trade
nobody explains. It names one stock and its cause, so it stops buys in that stock only (`SYMBOL_ONLY`, like the
fill differences) and caps a sale there at the smaller count, as a share difference does. It carries the ratio and
both counts, and tells the owner to ask Alpaca support to correct the position. It cannot be accepted (no offset):
when the venue shows the post-split count the books agree and it heals by itself.

Resolving. A difference heals by itself when the next check finds none (a late activity). A real, persistent one
(an unmodelled fee, a broker correction) is accepted by the owner, with a reason: `Reconciler.resolve(reason)`
journals the differences of the last check as ACCEPTED OFFSETS (`reconcile_resolved`). Every later check, and every
restart (folded from the journal), subtracts them; the same difference stays accepted, a CHANGED one (beyond the
tolerance around the accepted value) is a new difference and blocks again.

Edge cases (issue #179):
- a difference that has HEALED is never accepted: a clean check that follows a journalled difference is journalled
  too, so the owner's command sees that the last check is clean and refuses; the engine's command reads the venue
  again first and accepts only the differences still there at the value the owner was shown (a healed or a changed
  one is refused: the owner looks again). Otherwise a later recurrence of the same amount would pass unseen;
- accepted offsets EXPIRE at the next session start, where they are re-evaluated: the session-start check (and
  the start-up check) keeps an offset only while its difference is still there at the accepted value; one that
  healed or changed expires (`reconcile_expired`, journalled, and an event of the same body) and no longer covers
  anything. A persistent, unchanged difference stays accepted from session to session without a daily
  re-acceptance; a failed read expires nothing (the read fails closed by itself).

The owner's command: `python -m kaibot.engine.reconcile --accept "reason"` (accepts the last check's differences
in the engine's journal; `--status` shows them). From the dashboard (M9 1.14, #439; migration 0037):
`kb_command('accept_reconcile', {"reason": ..., "shown": [{"kind", "symbol", "offset"}, ...]})`, applied by the
engine like `pause` (`ACCEPT_COMMAND`). `shown` is what the owner's screen displayed when they confirmed (the
heartbeat's `reconcile.diffs`, `Reconciler.status`): `resolve(..., shown=...)` refuses unless it is exactly the set
of acceptable differences the engine has now, at the same values, so a tap never accepts a difference that
appeared or changed after the screen was drawn.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import math
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

CASH_TOLERANCE_USD, CASH_TOLERANCE_PCT = 1.0, 0.05
QTY_EPS = 1e-6
NEVER_BLOCKED = ("stop", "cancel", "exit", "flatten")
ACCEPT_COMMAND = "accept_reconcile"
SESSION_CHECKS = ("startup", "session_start")  # checks at which accepted offsets are re-evaluated (and expire)
# QA-Ops (#522): the fill differences name one stock and say nothing about the rest of the book, so they stop buys
# in that stock only (`Difference.blocks`); every other difference stops every buy (`Reconciler.blocks_every_buy`)
SPLIT_UNAPPLIED = "split_not_applied_at_venue"  # a share difference: the venue kept the pre-split count
SYMBOL_ONLY = ("foreign_fill", "unbooked", SPLIT_UNAPPLIED)
SHARE_KINDS = ("quantity", SPLIT_UNAPPLIED)
SPLIT_UNAPPLIED_ACTION = ("ask Alpaca support to apply the split to the paper position (paper accounts do not apply "
                          "splits by themselves); buys in the stock stay blocked and sales are capped at the venue's "
                          "count until the venue shows the post-split count")
Key = tuple[str, str | None]


@dataclass(frozen=True)
class Difference:
    kind: str  # quantity | split_not_applied_at_venue | foreign_fill | unbooked | cash
    symbol: str | None
    detail: dict

    @property
    def key(self) -> Key:
        return (self.kind, self.symbol)

    @property
    def offset(self) -> float | None:
        """The amount an owner accepts: broker minus ledger (quantity: shares; cash: dollars)."""
        if self.kind == "quantity":
            return float(self.detail["broker"]) - float(self.detail["ledger"])
        if self.kind == "cash":
            return float(self.detail["broker_change"]) - float(self.detail["ledger_change"])
        return None

    def blocks(self, symbol: str, side: str, purpose: str, qty: float | None = None) -> bool:
        if purpose in NEVER_BLOCKED:
            return False
        if self.kind == "cash":
            return side == "buy"
        if self.symbol != symbol:
            return False
        if side == "buy":
            return True
        if self.kind in SHARE_KINDS and qty is not None:  # a sale that only reduces exposure goes out
            return float(qty) > min(float(self.detail["ledger"]), float(self.detail["broker"])) + QTY_EPS
        return False


@dataclass
class Reconciliation:
    diffs: list[Difference] = field(default_factory=list)
    accepted: list[Difference] = field(default_factory=list)  # differences an owner resolution covers

    @property
    def ok(self) -> bool:
        return not self.diffs

    def summary(self) -> dict:
        return {"ok": self.ok, "diffs": [{"kind": d.kind, "symbol": d.symbol, **d.detail} for d in self.diffs],
                "accepted": [{"kind": d.kind, "symbol": d.symbol, **d.detail} for d in self.accepted]}


def cash_tolerance(equity: float | None) -> float:
    return max(CASH_TOLERANCE_USD, CASH_TOLERANCE_PCT / 100 * abs(equity or 0.0))


def split_not_applied(ledger: float, broker: float, ratio: float | None) -> bool:
    """The venue still holds the pre-split count of a split the ledger booked at `ratio` (new shares per old): the
    ledger's shares are the venue's times the ratio (whole shares after a fraction paid in cash, or exactly)."""
    try:
        r, led, bro = float(ratio), float(ledger), float(broker)
    except (TypeError, ValueError):
        return False
    if not (math.isfinite(r) and r > 0) or abs(r - 1.0) < 1e-9 or bro <= QTY_EPS or abs(led - bro) <= QTY_EPS:
        return False
    exact = bro * r
    return abs(exact - led) <= QTY_EPS or abs(math.floor(exact + 1e-9) - led) <= QTY_EPS


def splits_booked(journal, run_id) -> dict[str, float]:
    """symbol -> the ratio of the latest split the ledger booked for it in run `run_id` (journal `split` entries)."""
    out: dict[str, float] = {}
    if journal is None or run_id is None:
        return out
    for *_, b in journal.entries(kinds=("split",)):
        if str(b.get("run_id")) == str(run_id) and b.get("symbol") and b.get("ratio") is not None:
            with contextlib.suppress(TypeError, ValueError):
                out[str(b["symbol"])] = float(b["ratio"])
    return out


def compare(ledger_qty: Mapping[str, float], broker_positions: Mapping[str, dict], *, om=None,
            ledger_cash: float | None = None, ledger_cash0: float | None = None, broker_cash: float | None = None,
            broker_cash0: float | None = None, receivable: float = 0.0, equity: float | None = None,
            accepted: Mapping[Key, float] | None = None, accepted_fills=(), now: datetime | None = None,
            splits: Mapping[str, float] | None = None) -> Reconciliation:
    """`splits`: symbol -> ratio of the split the ledger booked (`splits_booked`): a share difference where the
    venue holds the pre-split count is `split_not_applied_at_venue`.
    `accepted`: owner-accepted offsets per (kind, symbol), broker minus ledger. `accepted_fills`: the activity
    ids of the foreign fills the owner accepted (`accepted_foreign`). `now`: an "unbooked" difference then says
    whether its order's New York day is over (`aged`): from then on the owner can book it or accept it (#529)."""
    out = Reconciliation()
    acc = accepted or {}
    tol = cash_tolerance(equity)

    def add(d: Difference, band: float) -> None:
        off = acc.get(d.key)
        if off is not None and d.offset is not None and abs(d.offset - off) <= band:
            out.accepted.append(d)
        else:
            out.diffs.append(d)

    bq = {s: float(p.get("qty") or 0) for s, p in broker_positions.items()}
    for s in sorted(set(bq) | {s for s, q in ledger_qty.items() if abs(q) > QTY_EPS}):
        mine, theirs = float(ledger_qty.get(s, 0.0)), bq.get(s, 0.0)
        if abs(mine - theirs) > QTY_EPS:
            r = (splits or {}).get(s)
            if r is not None and split_not_applied(mine, theirs, r):
                add(Difference(SPLIT_UNAPPLIED, s, {"ledger": mine, "broker": theirs, "ratio": float(r),
                                                    "action": SPLIT_UNAPPLIED_ACTION}), QTY_EPS)
            else:
                add(Difference("quantity", s, {"ledger": mine, "broker": theirs}), QTY_EPS)
    if om is not None:
        for aid, a in sorted(om.foreign.items()):
            d = Difference("foreign_fill", a.get("symbol"), {"activity": aid, "order_id": a.get("order_id"),
                                                             "qty": a.get("qty"), "side": a.get("side")})
            (out.accepted if str(aid) in accepted_fills else out.diffs).append(d)
        for r in sorted(om.orders.values(), key=lambda r: r.coid):
            if r.cum > max(r.booked, getattr(r, "waived", 0.0)) + QTY_EPS:  # #529: waived by the owner: accepted
                detail = {"coid": r.coid, "venue": r.cum, "booked": r.booked}
                if now is not None:
                    detail["aged"] = bool(r.open is False and _day_over(r, now))
                out.diffs.append(Difference("unbooked", r.symbol, detail))
    if None not in (ledger_cash, ledger_cash0, broker_cash, broker_cash0):
        theirs = broker_cash - broker_cash0
        mine = ledger_cash - ledger_cash0 - receivable
        if abs(theirs - mine) > tol:
            add(Difference("cash", None, {"ledger_change": round(mine, 2), "broker_change": round(theirs, 2),
                                          "receivable": round(receivable, 2), "tolerance": tol}), tol)
    return out


def accepted_offsets(journal) -> dict[Key, float]:
    """The owner's accepted offsets, folded from the journal (the latest resolution of a key wins)."""
    out: dict[Key, float] = {}
    if journal is None:
        return out
    for _, _, kind, b in journal.entries(kinds=("reconcile_resolved", "reconcile_expired")):
        for d in b.get("offsets") or []:
            if kind == "reconcile_expired":
                out.pop((d["kind"], d.get("symbol")), None)
            else:
                out[(d["kind"], d.get("symbol"))] = float(d["offset"])
    return out


def accept_covers(accepted: Mapping[Key, float], symbol: str, offset: float) -> bool:
    """R17-QA-4: the share difference `offset` (broker minus ledger) of `symbol` is the one the owner accepted: the rule
    of `compare` (this stock, exactly this amount), for the drift check."""
    off = accepted.get(("quantity", symbol))
    return off is not None and abs(offset - off) <= QTY_EPS


def accepted_at(journal) -> dict[Key, int]:
    """R17-QA-4: the journal entry of the accept in force for each (kind, symbol) of `accepted_offsets`."""
    out: dict[Key, int] = {}
    for seq, _, kind, b in journal.entries(kinds=("reconcile_resolved", "reconcile_expired")):
        for d in b.get("offsets") or []:
            if kind == "reconcile_expired":
                out.pop((d["kind"], d.get("symbol")), None)
            else:
                out[(d["kind"], d.get("symbol"))] = seq
    return out


def last_accept(journal) -> int:
    """R17-QA-4: the journal entry of the owner's last accept, of whatever kind (0: none)."""
    es = journal.entries(kinds=("reconcile_resolved",)) if journal is not None else ()
    return es[-1][0] if es else 0


def accepted_foreign(journal) -> set[str]:
    """QA-Ops (#522): the activity ids of the foreign fills an owner's acceptance covered (`reconcile_resolved`,
    `foreign`). A fill is one event that never changes, so its acceptance does not expire; a later fill on an
    unknown order has another id and is a new difference."""
    if journal is None:
        return set()
    return {str(i) for *_, b in journal.entries(kinds=("reconcile_resolved",)) for i in b.get("foreign") or []}


UNBOOKED_ACTIONS = ("book", "accept")  # #529


def unbooked_plan(om, last: Sequence[Difference], rows, now: datetime) -> list[tuple[dict, object, dict]]:
    """#529, the rule of #493 (confirm exactly what you saw): the owner's word on the "unbooked" differences, as
    `shown` rows {"kind": "unbooked", "symbol", "coid", "venue", "booked", "action": "book" | "accept"}. The rows
    must be exactly the aged unbooked differences of the last check (all of them, at the numbers shown), and each
    one is read again at the venue (`OrderManager.owner_check`). ValueError, in the owner's words, otherwise;
    nothing is changed here. Returns [(row, record, venue view)] for `apply_unbooked`."""
    have = {str(d.detail.get("coid")): d for d in last if d.kind == "unbooked" and d.detail.get("aged")}
    want: dict[str, dict] = {}
    for x in rows:
        if not isinstance(x, Mapping) or x.get("action") not in UNBOOKED_ACTIONS or not x.get("coid"):
            raise ValueError("the command does not say what to do with an unbooked fill (book or accept)")
        want[str(x["coid"])] = dict(x)
    if om is None:
        raise ValueError("the engine has no order book to look the order up in")
    if set(want) != set(have):
        raise ValueError("the unbooked fills have changed since they were shown: check again and decide again")
    plan = []
    for coid, x in sorted(want.items()):
        r, o = om.owner_check(coid, x.get("venue"), x.get("booked"), now)
        plan.append((x, r, o))
    return plan


def apply_unbooked(om, plan, *, by: str, reason: str) -> list[dict]:
    """#529: each row of `unbooked_plan`, done: "book" books the missing shares from the venue's view, "accept"
    stops counting them as unbooked. The journal entries are the order manager's (a `fill`, an `om_state`)."""
    done = []
    for x, r, o in plan:
        if x["action"] == "book":
            f = om.book_missing(r, o, by=by, reason=reason)
            done.append({"coid": r.coid, "action": "book", "qty": f.qty, "px": f.px, "symbol": r.symbol})
        else:
            om.waive(r, by=by, reason=reason)
            done.append({"coid": r.coid, "action": "accept", "qty": r.cum - r.booked, "symbol": r.symbol})
    return done


def _day_over(r, now: datetime) -> bool:
    from kaibot.engine.orders import _day_over as over

    return over(r, now)


def _foreign_ids(diffs) -> set[str]:
    return {str(d.detail.get("activity")) for d in diffs if d.kind == "foreign_fill"}


def _same(a: Difference, b: Difference) -> bool:
    """The same difference at the same value (cash: within the tolerance; quantity: exactly)."""
    if a.key != b.key or a.offset is None or b.offset is None:
        return False
    band = float(b.detail.get("tolerance") or a.detail.get("tolerance") or 0.0) if a.kind == "cash" else QTY_EPS
    return abs(a.offset - b.offset) <= band


def _shown_mismatch(have: list[Difference], shown) -> str | None:
    """None when `shown` (the owner's screen: [{"kind", "symbol", "offset"}]) is exactly `have` at the same values;
    else why not, in the owner's words."""
    seen: dict[Key, float] = {}
    try:
        for x in shown:
            seen[(str(x["kind"]), x.get("symbol"))] = float(x["offset"])
    except (TypeError, KeyError, ValueError, AttributeError):
        return "the command does not say which differences were shown"
    if not seen:
        return "the command does not say which differences were shown"
    if not have:
        return "the difference has healed"
    for d in have:
        band = float(d.detail.get("tolerance") or 0.0) if d.kind == "cash" else QTY_EPS
        if d.key not in seen or abs(seen[d.key] - float(d.offset)) > band:
            return "the difference has changed since it was shown: check again and accept the new value"
    if set(seen) - {d.key for d in have}:
        return "a difference that was shown has healed: check again and accept what is left"
    return None


def _split_foreign(shown) -> tuple[set[str] | None, list]:
    """#1591 E26-8: (the activity ids of the `foreign_fill` rows of the owner's `shown`, the other rows). None for
    the ids when a `foreign_fill` row names no activity, or `shown` is not a list of rows."""
    if not isinstance(shown, list | tuple):
        return None, []
    named: set[str] = set()
    rest = []
    for x in shown:
        if isinstance(x, Mapping) and x.get("kind") == "foreign_fill":
            act = x.get("activity")
            if act is None or not str(act).strip():
                return None, []
            named.add(str(act))
        else:
            rest.append(x)
    return named, rest


def _diff(d: dict) -> Difference:
    return Difference(d["kind"], d.get("symbol"), {k: v for k, v in d.items() if k not in ("kind", "symbol")})


def resolve_last(journal, reason: str, by: str = "owner") -> list[dict]:
    """Accept the differences of the last journalled check (what the owner was shown), with a reason."""
    if not str(reason or "").strip():
        raise ValueError("a resolution needs a reason")
    last = journal.entries(kinds=("reconcile",))
    if not last:
        raise ValueError("nothing to accept: no reconciliation check in the journal")
    diffs = last[-1][3].get("diffs") or []
    if not diffs:
        raise ValueError("nothing to accept: the last check found no difference (it has healed)")
    offsets = [{"kind": x.kind, "symbol": x.symbol, "offset": x.offset} for x in map(_diff, diffs)
               if x.offset is not None]
    foreign = sorted(_foreign_ids(map(_diff, diffs)))  # QA-Ops (#522): the fills on unknown orders that were shown
    if not offsets and not foreign:
        raise ValueError("nothing to accept: these differences cannot be accepted (" +
                         ", ".join(sorted({d["kind"] for d in diffs})) + "); they heal only when the books agree")
    journal.append("reconcile_resolved", {"reason": str(reason).strip(), "by": by, "offsets": offsets,
                                          "foreign": foreign, "diffs": diffs})
    return offsets + [{"kind": "foreign_fill", "activity": i} for i in foreign]


class Reconciler:
    """`check` reads the venue through `read` (a callable returning the keyword arguments of `compare`), so the
    same object serves the daily runner and the live engine. Checks with differences, and every resolution, are
    journalled; accepted offsets are folded from the journal at every check (a resolution written by the owner's
    command while the engine runs counts at the next check)."""

    def __init__(self, read: Callable[[], dict], journal=None) -> None:
        self.read, self.journal = read, journal
        self.last = Reconciliation()
        self.checked = False
        self._mem: dict[Key, float] = {}  # accepted offsets when there is no journal
        self._mem_fills: set[str] = set()  # accepted foreign fills when there is no journal
        self._was_dirty: bool | None = None
        self.expired: list[dict] = []  # R17-APP-1: expiries the engine has not said yet (`reconcile_expired` event)

    @property
    def accepted(self) -> dict[Key, float]:
        return accepted_offsets(self.journal) if self.journal is not None else dict(self._mem)

    @property
    def accepted_fills(self) -> set[str]:
        return accepted_foreign(self.journal) if self.journal is not None else set(self._mem_fills)

    def _compare(self) -> Reconciliation:
        return compare(**self.read(), accepted=self.accepted, accepted_fills=self.accepted_fills)

    def blocks_every_buy(self) -> bool:
        """QA-Ops (#522): a difference of the last check stops every buy (shares, cash, a failed read). False when
        only fill differences are open: those stop buys in their own stock (`allows`)."""
        return any(d.kind not in SYMBOL_ONLY or not d.symbol for d in self.last.diffs)

    def check(self, when: str = "periodic") -> Reconciliation:
        """`when` in SESSION_CHECKS: accepted offsets not matched by a difference of this check expire."""
        acc = self.accepted
        self.last = compare(**self.read(), accepted=acc, accepted_fills=self.accepted_fills)
        self.checked = True
        if when in SESSION_CHECKS:
            keep = {d.key for d in self.last.accepted}
            gone = [{"kind": k[0], "symbol": k[1], "offset": v} for k, v in sorted(acc.items(), key=str)
                    if k not in keep]
            if gone:
                body = {"when": when, "offsets": gone, "why": "healed or changed at the session start"}
                if self.journal is not None:
                    self.journal.append("reconcile_expired", body)
                self.expired.append(body)
                for g in gone:
                    self._mem.pop((g["kind"], g["symbol"]), None)
        if self.journal is not None and (self.last.diffs or when == "startup" or self._dirty()):
            self.journal.append("reconcile", {"when": when, **self.last.summary()})
            self._was_dirty = bool(self.last.diffs)
        return self.last

    def _dirty(self) -> bool:
        """The last journalled check had differences (a clean check after it is journalled: it healed)."""
        if self._was_dirty is None:
            last = self.journal.entries(kinds=("reconcile",))
            self._was_dirty = bool(last and last[-1][3].get("diffs"))
        return self._was_dirty

    def allows(self, symbol: str, side: str, purpose: str = "target", qty: float | None = None) -> str | None:
        """None when an order may go out; else why not."""
        if purpose in NEVER_BLOCKED:
            return None
        if not self.checked:
            return None if side == "sell" else "not reconciled yet"
        for d in self.last.diffs:
            if d.blocks(symbol, side, purpose, qty):
                return f"unresolved {d.kind} difference" + (f" in {d.symbol}" if d.symbol else "")
        return None

    def sale_cap(self, symbol: str, purpose: str = "target") -> float | None:
        """#1590 E16-4: the most shares of `symbol` a sale may take while a share difference is open
        (min(ledger, broker) over its share differences); None: no share difference caps it."""
        if purpose in NEVER_BLOCKED or not self.checked:
            return None
        caps = [min(float(d.detail["ledger"]), float(d.detail["broker"])) for d in self.last.diffs
                if d.symbol == symbol and d.kind in SHARE_KINDS]
        return max(min(caps), 0.0) if caps else None

    def status(self, limit: int = 20) -> dict:
        """The last check for the heartbeat (the dashboard shows it before the owner accepts, #439). Each difference
        carries `offset` (broker minus ledger; None: it cannot be accepted and heals only when the books agree)."""
        out: dict = {"ok": not self.last.diffs, "checked": self.checked}
        if self.last.diffs:
            out["diffs"] = [{"kind": d.kind, "symbol": d.symbol, **d.detail, "offset": d.offset}
                            for d in self.last.diffs[:limit]]
            if len(self.last.diffs) > limit:
                out["more"] = len(self.last.diffs) - limit
        return out

    def resolve(self, reason: str, by: str = "owner", shown=None) -> None:
        """The owner looked at the differences and accepts them as they are (journalled with the reason).
        `shown` (the dashboard's command): what the owner's screen displayed; anything else is refused.
        QA-Ops (#522): the fills on unknown orders (`foreign_fill`) of the last check are accepted with it, each
        by its activity id, when they are still there; one that arrived since is a new difference. With nothing
        else open they are accepted alone (the command line; the dashboard's command needs a `shown` row)."""
        if not str(reason or "").strip():
            raise ValueError("a resolution needs a reason")
        owner = shown
        shown = [d for d in self.last.diffs if d.offset is not None]
        seen_fills = _foreign_ids(self.last.diffs)
        if owner is not None:
            # #1591 E26-8: the dashboard names each fill on an unknown order it showed (`foreign_fill` rows with the
            # activity id, migration 0099); only those are accepted. A named fill that is not open refuses it all.
            named, owner = _split_foreign(owner)
            if named is None:
                raise ValueError("nothing accepted: the command does not say which differences were shown")
            if named - seen_fills:
                raise ValueError("nothing accepted: a fill on an unknown order that was shown is no longer open: "
                                 "check again and accept what is left")
            seen_fills = named
            if owner or shown:
                why = _shown_mismatch(shown, owner)
                if why:
                    raise ValueError("nothing accepted: " + why)
            elif not named:
                raise ValueError("nothing accepted: the command does not say which differences were shown")
        if not shown and not seen_fills:
            return
        # issue #179: read the venue again; accept only what is still there at the value shown
        fresh = self._compare()
        take = [d for d in fresh.diffs if any(_same(s, d) for s in shown)]
        fills = [d for d in fresh.diffs if d.kind == "foreign_fill" and str(d.detail.get("activity")) in seen_fills]
        why = None
        if not shown:  # only fills on unknown orders were open
            if not fills:
                why = "nothing to accept: the difference has healed"
        elif not take:
            healed = not any(d.key in {s.key for s in shown} for d in fresh.diffs)
            why = "nothing to accept: the difference " + ("has healed" if healed else
                  "has changed since it was shown: check again and accept the new value")
        elif owner is not None:  # the dashboard's command is all or nothing: the owner agreed to one screen
            why = _shown_mismatch([d for d in fresh.diffs if d.offset is not None], owner)
            why = why and "nothing accepted: " + why
        if why:
            self.last, self.checked = fresh, True
            if self.journal is not None:
                self.journal.append("reconcile", {"when": "resolve", **fresh.summary()})
                self._was_dirty = bool(fresh.diffs)
            raise ValueError(why)
        if self.journal is not None:
            self.journal.append("reconcile", {"when": "resolve", **fresh.summary()})
            self._was_dirty = bool(fresh.diffs)
            # #1106: a fill on an unknown order is picked by its activity id, not by its (kind, symbol) key, so a
            # second fill in the same stock that arrived after the owner's screen is not recorded as accepted
            took, ids = {d.key for d in take}, _foreign_ids(fills)
            self.journal.append("reconcile_resolved", {
                "reason": str(reason).strip(), "by": by,
                "diffs": [x for x in fresh.summary()["diffs"]
                          if (str(x.get("activity")) in ids if x["kind"] == "foreign_fill" else _diff(x).key in took)],
                "offsets": [{"kind": d.kind, "symbol": d.symbol, "offset": d.offset} for d in take],
                "foreign": sorted(ids)})
        else:
            self._mem.update({d.key: d.offset for d in take})
            self._mem_fills.update(_foreign_ids(fills))
        self.last = self._compare()


# ---------------------------------------------------------------- the owner's command
def main(argv: list[str] | None = None, journal=None) -> int:
    """`python -m kaibot.engine.reconcile --status | --accept "reason"` on the engine's journal."""
    ap = argparse.ArgumentParser(description="reconciliation differences: show them, or accept them with a reason")
    ap.add_argument("--journal", type=Path, default=None)
    ap.add_argument("--accept", default=None, metavar="REASON")
    ap.add_argument("--status", action="store_true")
    a = ap.parse_args(argv)
    if journal is None:
        from kaibot.engine.config import Settings
        from kaibot.engine.journal import Journal, journal_path

        journal = Journal(a.journal or journal_path(Settings.from_env().data_dir))
    if a.accept is not None:
        try:
            got = resolve_last(journal, a.accept, by="owner (command line)")
        except ValueError as e:
            print(str(e), file=sys.stderr)
            return 2
        print(json.dumps({"accepted": got}))
        return 0
    last = journal.entries(kinds=("reconcile",))
    print(json.dumps({"last": last[-1][3] if last else None, "accepted": [
        {"kind": k[0], "symbol": k[1], "offset": v} for k, v in accepted_offsets(journal).items()]}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
