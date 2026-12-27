"""The owner's part sales and limits on new buys (addenda/sell_parts_limits.md), all off by default. Pure, shared by
the research runner (daily.run_daily), side runs and the live daily path: one decision core (decision 15).

Nothing here is kept between two evenings. What was sold in part, the finished sales and the closes are read from
the ledger (`Sleeve.parts`, `Book.sold`, `Book.closes`), a fold of the journal: a restart finds the same state."""

from __future__ import annotations

import math
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date

from kaibot.engine.ledger import PART_SALES
from kaibot.engine.targets import Target

STOPS = ("stop_loss", "stop_swings", "break_even", "trailing_stop")
PAUSE_SESSIONS = 5  # a row of losing sales pauses the buys this long
KEEP_CLOSES = 40  # what `Past.trimmed` keeps: more than a month and the close before it
TOL = 1e-9


@dataclass(frozen=True)
class Past:
    """A run so far, as the limits read it. `closes`: (session, the pot's value); `sales`: (session, symbol, the whole
    holding's result) of each holding sold out. Both in the order they were booked."""

    amount: float  # the pot at the start
    closes: tuple[tuple[str, float], ...] = ()
    sales: tuple[tuple[str, str, float], ...] = ()

    def trimmed(self) -> Past:
        return replace(self, closes=self.closes[-KEEP_CLOSES:])


def past_of(book, strategy: str, before: Past | None = None) -> Past:
    """`Past` from a ledger book (engine/ledger.Book); `before`: what a resumed account had already. The closes with
    every split booked since (`Book.true_closes`): one booked a night late is no loss, and hides none."""
    closes = tuple(book.true_closes())
    sales = tuple((s, sym, pnl) for st, sym, s, pnl in book.sold if st == strategy)
    if before is None:
        return Past(float(book.amount), closes, sales)
    return Past(before.amount, before.closes + closes, before.sales + sales)


# ---------------------------------------------------------------- part sales


def split_exits(strategy, exits: Mapping[str, str], lots: Mapping[str, Sequence]) \
        -> tuple[dict[str, str], dict[str, list[str]]]:
    """`price_exits` as (sales of the whole holding: symbol -> why, part sales: symbol -> [purpose, why]). A stop or
    take profit sells its part once in a holding's life; the next stop sells the rest."""
    whole, part = {}, {}
    for sym, why in exits.items():
        kind = "stop" if why in STOPS else "profit" if why == "take_profit" else None
        size = getattr(strategy, f"{kind}_part", "all") if kind else "all"
        if size == "all" or kind in parts_of(lots.get(sym)):
            whole[sym] = why
        else:
            part[sym] = [f"{size}_{kind}", why]
    return whole, part


def parts_of(lot: Sequence | None) -> Mapping[str, str]:
    """{"stop" | "profit": the session its part was sold} of a holding (`daily.Lot`)."""
    return (lot[2] if lot is not None and len(lot) > 2 else None) or {}


def with_parts(name: str, targets: Sequence[Target], parts: Mapping[str, Sequence[str]], held: Mapping[str, float],
               skip: Collection[str] = ()) -> list[Target]:
    """The plan with tonight's part sales after its whole sales. A name the plan sells whole, or in `skip`, gets none;
    any other order of the name gives way (a deeper reduction keeps its lower count)."""
    out = list(targets)
    gone = {t.symbol for t in out if t.shares == 0} | set(skip)
    new = []
    for sym, (purpose, why) in parts.items():
        if sym in gone or not held.get(sym, 0.0) > 0:
            continue
        rest = math.floor(held[sym] * (1 - PART_SALES[purpose][1]) + TOL)
        rest = min([rest, *(int(t.shares) for t in out if t.symbol == sym)])
        out = [t for t in out if t.symbol != sym]
        new.append(Target(name, sym, rest, purpose if rest > 0 else "sell", {"why": why}))
    n = next((i for i, t in enumerate(out) if t.shares != 0), len(out))
    return [*out[:n], *new, *out[n:]]


# ---------------------------------------------------------------- limits on new buys


def adds(t: Target, held: Mapping[str, float]) -> bool:
    return float(t.shares) > float(held.get(t.symbol, 0.0)) + TOL


def at_most(targets: Sequence[Target], held: Mapping[str, float], n: int | None) -> list[Target]:
    """At most `n` orders: every sale and reduction, then the buys and additions in their order while there is room."""
    if n is None:
        return list(targets)
    room = n - sum(1 for t in targets if float(t.shares) < float(held.get(t.symbol, 0.0)) - TOL)
    out = []
    for t in targets:
        if adds(t, held):
            room -= 1
            if room < 0:
                continue
        out.append(t)
    return out


def has_pause(strategy) -> bool:
    return any(getattr(strategy, f, None) is not None for f in ("week_loss", "month_loss", "losing_sales"))


def paused(strategy, past: Past, fill: date) -> str | None:
    """Why nothing is bought in session `fill` ("week_loss", "month_loss" or "losing_sales"), or None. Reads only what
    was booked before it."""
    day = str(fill)
    closes = [(d, v) for d, v in past.closes if d < day]
    week, month, row = (getattr(strategy, f, None) for f in ("week_loss", "month_loss", "losing_sales"))
    this = fill.isocalendar()[:2]
    if week is not None and _lost(past, closes, week, lambda d: date.fromisoformat(d).isocalendar()[:2] == this):
        return "week_loss"
    if month is not None and _lost(past, closes, month, lambda d: d[:7] == day[:7]):
        return "month_loss"
    if row is not None:
        since = _row_full(past, row, day)
        if since is not None and sum(1 for d, _ in closes if d > since) < PAUSE_SESSIONS:
            return "losing_sales"
    return None


def pause_words(strategy, why: str) -> str:
    """`paused`'s answer for the heartbeat: the limit's name, then the rule's own numbers."""
    if why == "losing_sales":
        return f"losing sales: {strategy.losing_sales} in a row, no buys for {PAUSE_SESSIONS} sessions"
    kind = why.removesuffix("_loss")
    return f"{kind} loss: {getattr(strategy, why) * 100:g}% or more, no buys for the rest of the {kind}"


def _lost(past: Past, closes, share: float, same) -> bool:
    inside = [v for d, v in closes if same(d)]
    before = [v for d, v in closes if not same(d)]
    start = before[-1] if before else past.amount
    return any(v <= start * (1 - share) * (1 + TOL) for v in inside)


def _row_full(past: Past, n: int, day: str) -> str | None:
    """The latest session whose sales completed a row of `n` losing ones; each full row starts the count again."""
    count, full = 0, None
    for session, _, pnl in sorted((s for s in past.sales if s[0] < day), key=lambda s: (s[0], s[2] < 0)):
        count = count + 1 if pnl < 0 else 0
        if count >= n:
            count, full = 0, session
    return full
