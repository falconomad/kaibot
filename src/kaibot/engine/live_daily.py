"""The live daily path (issue #206; decision 15 sections 3, 5 and 11): multi-day rules in the live engine on Alpaca
paper, through the SAME decision core as the research runner (engine/daily.py). Only with KAIBOT_MULTIDAY=on (the
engine builds this object only then; with the flag off nothing here is imported and the engine is unchanged).

Nothing here is a second implementation of the rule or of its sizing. What it reuses:

    the daily view           engine/daily.DailyData / DailyView (point-in-time daily bars, the research loader
                             engine/daily_report.load_store on the daily store, rows <= the decision's close only)
    the decision             engine/daily.decide_after_close -> strategies/momentum (the frozen rule)
    the sizing               engine/daily.plan_session -> risk/portfolio.PortfolioBuilder (ranked fill, 3% cash
                             reserve, 40% sector cap at most), at the live book's limits (`live_limits`)
    the orders               engine/targets.reconcile_targets -> engine/execution.ExecutionPolicy("near_close")
                             (DAY market orders, whole shares, 15:50-15:57 ET; issue #333) ->
                             engine/orders.OrderManager (deterministic client ids, intent journalled before the
                             call, unknown orders looked up by client id)
    the fills                OrderManager(run_id=...): every FILL activity of its orders becomes the ledger's own
                             `fill` entry in one journal append; the engine folds it into its ledger (`book_fill`)
    reconciliation, stops    the engine's Reconciler (engine/reconcile.py) and ProtectiveStops (engine/protect.py:
                             fail-safe stops of the watchdog / dead-man are adopted and released before a sale)

The steps, per session (times ET):

    after the close of k     `after_close`: once the daily store holds session k (its bars carry `available_ts`,
                             20:15 ET; nothing is read before it) each enabled rule decides for the next session
                             and the target list is journalled (`md_decision`), once per (rule, session)
    session i, 15:50-15:57   `send`: the target list decided after k (i's previous session) is sized by the
                             portfolio builder against the ledger (equity at the last close, cash) and the targets
                             are journalled (`md_send`) BEFORE any order; the target loop sends the difference as
                             near-close DAY market orders; `md_sent` closes the step. Sales go out even when entries
                             are blocked; buys need `entry_block() is None` and a clean reconciliation. On an early
                             close the window is the close minus 10 to the close minus 3 minutes
    every tick               `sync`: the order manager books the venue's fills; a remainder the venue let expire at
                             the close is journalled once (`md_unfilled`) and reported (`multi_day_unfilled`)

Why not the closing auction (issue #333): Alpaca paper does not run one. It works a `cls` order as a market order in
the last seconds before 16:00 and lets the rest expire ("Paper trading treats these simply like market orders placed
at the close"); on 18 Nov 2026 23 of 30 `cls` buys got nothing. A DAY market order from 15:50 gives paper minutes to
fill, and a partial fill's remainder is worked again while the order is marketable. The research venue fills it at
the closing print at cost model v1, as it did the `cls` order (SimBroker `near_close`), so the fills of the ten-year
runs do not change (Amendment 10 of trend_momentum, Amendment 8 of mom_12_1_band). A remainder that still expires is
not sent again that session; a sale is sent again at the next session, and so is a buy (below). Audit 2, 5.9: so is a
reduction (a `resize` down) that did not fill, at its target, until the next decision sizes the name anew
(`_pending_cuts`); a sale the venue REFUSES is sent again at every tick to the window's end, then the
`multi_day_sale_refused` alarm, and it is pending at the next session, the owner's part sales too (`_refused_parts`;
a refused buy waits, as before).

Carry-over (issue #363; Amendments 11 to 13 of trend_momentum, 9 to 11 of mom_12_1_band). On a session that is not a
decision's fill session, `send` plans again what the latest decision's buys still lack: the plan's own target shares
(`md_send` of the fill session, of this run) less the shares held, through the same target loop, so never above the
target. Left out, each with its reason in `md_send.carry.skipped` and the `multi_day_carry` event: while the market
filter is off, a stock outside the rule's ranked universe or that it could not buy now, one without a bar on the fill
day, one whose last order the venue cancelled or refused, one that lost shares since the decision (by any path), one
with a fill not booked yet, a split, an announced corporate action, the overnight cap, and whatever does not fit the
cash less the reserve or the book's caps at the previous close (`daily.carry_room`: the paper account lends, so the
engine checks). A failure in the carry-over carries nothing and never holds back the session's sales. No decision
record for the session, no send of the decision, or no daily view of the previous close: nothing is carried that
session.

Pre-send gate (M9 ticket 1.16, #441; Amendments 14-15 of trend_momentum, 12-13 of mom_12_1_band). With a quote source
(`quotes`: the engine's IEX latest quotes; None on the research path and in replays: no gate, nothing read), each
BUY the target loop is about to send is checked by engine/execution.PreSendGate against the stock's latest quote
and its sizing close (the previous session's raw close, on today's share basis): a quote that is not fresh (halted or
not trading), a move outside the collar, or a value above the book's per-name cap is WITHHELD: no order, one
`md_withheld` record per (rule, session, stock, side), and the reason in the `multi_day_orders` event. The loop asks
again on every tick of the window. A buy still withheld when the window ends is carried to the next session by the
carry-over above (it has no order, so `ended_buys` has nothing against it). A sale (to zero or a reduction) is
never withheld: it goes out whatever its quote says (QA-Ops on #490; decision 15: sales go out, the book is never
locked in). Without a quote (the read failed or timed out, or the feed has no ask for the stock) the buy is
withheld too (the owner's choice of 24 Dec 2026; Amendment 35 of trend_momentum, 31 of mom_12_1_band). A quote read
more than 30 s ago is read again before its buy is judged (`_refresh_quotes`).

Late start (M9 1.3; Amendment 19 of trend_momentum, 17 of mom_12_1_band). A session that is open without its decision
record (no tick ran between the last close and the open) takes the after-close step during the session (`catch_up`,
from `send` at any time of the session and from `_plan` in the window): the same code on the same daily view, the
record marked `late`. Only when that fails (the daily store not refreshed) does the session go without a decision.

Late send (M9 1.4; Amendment 20 of trend_momentum, 18 of mom_12_1_band). The latest decision's targets stay due until
they were sent or a newer decision exists. When the latest decision of this run has no send of its plan (its fill
session's window was missed, or that session's view went away), the next session with a decision record builds the
send (`_unsent`, `_plan`): the builder sizes the decision's target list at that session's prices, equity and cash,
and the record carries `late_of` (the missed fill session), once. Its buys pass the carry-over's skip rules of that
session (`late.skipped`); a buy left out by them stays due (`late.due`) and is carried like any short buy.

A held name outside the view (audit 3, finding E-2). The rule is asked about the held names the evening's view has a
column for. A held name without one (a ticker change the ledger adopted, engine/corporate.py: the daily store keys
by the old ticker; a spin-off's shares whose sale has not filled; a key that left the store) is a sale of that
decision, journalled with its reason (`md_decision.outside_view`, the target list's `sell`: `not_in_daily_view`, or
`spin_off_adopted`), as the pre-registrations have it (trend_momentum choice 6: a holding outside the ranked
universe is sold; Amendment 7.2: a spin-off's shares are sold), and `_plan` sends it as a full-position sale without
a daily bar (#780). The rule's look-up of such a name used to raise KeyError on every decision evening: no decision,
no sale, no buy. A held stock the integrity gate dropped tonight is not such a name: it is kept as it is and the
rule decides the rest (#1523; it used to hold the whole rule's decision).
A decision step that raises, for any reason, stops only its own rule that tick; the heartbeat and one
`multi_day_error` event (step `decision`) give the rule, the session, the error and the symbol.

Pre-open review (#131, OFF by default: `review` is None unless KAIBOT_ROOM=on and KAIBOT_PREOPEN_REVIEW=on, and then
every step above is unchanged line for line). When on: from 08:30 ET `preopen` hands each rule's plan to the
review (agents/preopen_daily.PreopenDesk, a worker thread); its outcome is journalled (`md_review`) before the send;
`send` applies it to the plan (veto drops a buy, downgrade halves the increase, nothing else) before `md_send`.

Shadow pre-open review (#310, OFF by default: `shadow` is None unless KAIBOT_PREOPEN=shadow). An observer only: after
`md_send` is journalled, `send` hands a deep copy of it and of the holdings to agents/preopen_shadow.ShadowDesk (a
worker thread) and goes on; `sync` journals a finished record (`md_review_shadow`) and its event; `status` shows it.
Nothing on this path reads a shadow record back, and no step waits for it: the targets, the orders and the fills are
the same with it on or off (tests/unit/test_preopen_shadow_sim.py). Its errors only log.

Daily note (#311, OFF by default: `note` is None unless KAIBOT_DAILY_NOTE=on). After 16:10 ET `sync` hands the
day's records (plan, orders, fills, holdings, book) to agents/daily_note.NoteDesk, which writes one plain-words
paragraph in a worker thread; `sync` journals it (`daily_note`) with its event, `status` shows the latest. Nothing on
this path reads it back.

Restart safety: a restart between the decision and the send finds `md_decision` and sends from it (the rule is not
asked again); a restart in the middle of a send finds `md_send` without `md_sent` and runs the target loop again
on the SAME journalled targets (the open orders cover them, so nothing is sent twice; client ids are deterministic
and the venue refuses a second copy); a restart between order and fill finds the orders in the journal, looks
unconfirmed ones up by client id and books each fill once by its activity id.

Overnight: the book's limits come from config/profiles.yaml (#205): the level's multi-day book, the rule's exposure
cap, BOOK_HARD_CEILINGS, and `max_overnight_pct` = 0 while `all_levels.allow_overnight` is false, so then nothing
is bought (decisions are still journalled, sales still go out). The close-minus-5 flatten of the engine sells
intraday sleeves only (core.INTRADAY_ONLY); these sleeves are never `Pos` objects of the engine.

Protective stops: neither momentum pre-registration has a stop ("No fixed stop", docs/prereg/*.md), so none is
placed (`PREREG_STOP_ATR`). A rule whose pre-registration has one is refused here until the stop path is wired.

Tickers only (audit 3, finding E-1). The daily store holds a current index member outside the universe file under
a key, SYMBOL@ASOF (`APP@2026-11-05`; 225 of the 500 since #817), and the view names its columns by those keys. A key
is not a ticker: the venue knows no such asset, one key in a quote request makes Alpaca refuse the whole request,
and the corporate-action read finds nothing for it. So on this path, and only here (research trades every key on
`SimBroker`): the loader takes such a column out of the tradable set (`tickers_only`; said at the start and at each
decision, `multi_day_not_tradable`); a buy target that is not a ticker is refused before `md_send`
(`_refuse_non_tickers`, `multi_day_not_a_ticker`); the quote read and the corporate-action read ask for tickers only,
and a quote request the venue refuses is read again stock by stock (`read_quotes`); and the venue's adapter refuses
such an order without a request (`broker/protocol.not_sendable`). A sale of what the book holds is never held back.
"""

from __future__ import annotations

import dataclasses
import logging
import math
import secrets
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Protocol

import numpy as np
import pandas as pd

from kaibot.broker import payloads
from kaibot.broker.protocol import Broker, BrokerError, is_ticker
from kaibot.common import switches  # M10 1.23 (#448): KAIBOT_REENABLE, as loaded at start
from kaibot.engine import failsafe, standing
from kaibot.engine.corp_guard import Link
from kaibot.engine.daily import (
    CARRY,
    CASH_RESERVE,
    PRICE_EXITS,
    DailyData,
    carry_room,
    carry_targets,
    decide_after_close,
    ended_buys,
    has_price_exits,
    momentum_limits,
    plan_session,
    price_exits,
    sized,
    sizing_reasons,
    split_notes,
)
from kaibot.engine.execution import (
    NEAR_CLOSE_MIN,
    NY,
    REGULAR_CLOSE,
    WITHHELD,
    CashCut,
    ExecutionPolicy,
    PreSendGate,
    minus,
    name_ceiling_cut,
    quote_from_alpaca,
)
from kaibot.engine.fence import unproved
from kaibot.engine.journal import JournalCorrupt
from kaibot.engine.ledger import PART_SALES, split_ex_date
from kaibot.engine.orders import UNCONFIRMED, Fill, OrderBlocked, OrderManager, OrderRecord, St
from kaibot.engine.owner_limits import (
    Past,
    at_most,
    has_pause,
    parts_of,
    past_of,
    paused,
    split_exits,
    with_parts,
)
from kaibot.engine.protect import ProtectiveStops
from kaibot.engine.reconcile import NEVER_BLOCKED, accepted_foreign
from kaibot.engine.standing import Standing
from kaibot.engine.targets import (
    CAP_REACHED,
    WINDOW_OVER,
    PassCap,
    Target,
    budget_presend,
    ended_with_session,
    reconcile_targets,
)
from kaibot.risk import profiles
from kaibot.risk.gate import (
    BOOK_FLOORS,
    BOOK_HARD_CEILINGS,
    GAP_SCENARIO_PCT,
    BookLimits,
    RiskPolicy,
    book_room,
    held_value,
    send_limits,
    validate_book,
)
from kaibot.risk.portfolio import PortfolioBuilder
from kaibot.risk.profiles import allow_leverage
from kaibot.strategies.base import TargetList
from kaibot.strategies.momentum import CADENCES, RESIZE_BUFFER

log = logging.getLogger("kaibot.engine.daily")

# Issue #333: near-close DAY market orders, from the close minus 10 minutes; the last three minutes are left for
# the venue to fill them (and to work a partial fill's remainder) before the close.
SEND_FROM, SEND_UNTIL = minus(REGULAR_CLOSE, NEAR_CLOSE_MIN), minus(REGULAR_CLOSE, 3)  # 15:50 / 15:57 ET
SEND_LAST_MIN = 3
SEND_BEAT_S = 10.0  # E-1 (#1196): the send loop beats after an order once this long passed since its last beat
UNSENT_FROM = time(12, 57)  # E-11 (#1195): the earliest end of a send window (an early close's), for `_unsent_sales`
# QA-Ops audit (25 Nov 2026): the send window's fallback when the broker's calendar cannot be read. NYSE's early
# closes (13:00 ET) as NYSE Group announced them for 2026-2028 (23 Dec 2025), the same rows as the dead-man's table
# (migrations/0017_deadman_early_close.sql; tests check the two agree and match kaibot.ingest.nyse_sessions). A day
# in LOCAL_CLOSE_YEARS that is not listed closes at 16:00. Extend it every year with that table and
# config/macro_calendar.yaml. A day outside those years, with the calendar unreadable, is taken as a possible early
# close: the send window is UNKNOWN_CLOSE's (12:50-12:57 ET), so nothing is ever sent after an early close, and a
# `multi_day_close_unknown` event says so once per session.
LOCAL_EARLY_CLOSES: dict[date, time] = {
    date(2026, 11, 27): time(13, 0),  # the day after Thanksgiving
    date(2026, 12, 24): time(13, 0),  # Christmas Eve
    date(2027, 11, 26): time(13, 0),  # the day after Thanksgiving (24 Dec 2027 is the Christmas holiday)
    date(2028, 7, 3): time(13, 0),    # the day before Independence Day
    date(2028, 11, 24): time(13, 0),  # the day after Thanksgiving
}
LOCAL_CLOSE_YEARS = range(2026, 2029)
UNKNOWN_CLOSE = time(13, 0)  # the earliest close a regular session has
# #780: the reason journalled (`md_send.not_sent`) for a decision's buy the evening's daily view has no column for
NO_DAILY_BAR = "no_daily_bar"
# Audit 3, E-1: the reason journalled (`md_send.not_sent`) for a buy whose symbol is not a ticker (a daily-store key)
NOT_A_TICKER = "not_a_ticker"
# Audit 3, E-1: why a current index member is not in the live tradable set (`multi_day_not_tradable`, --check,
# scripts/check_pit_store.sh): the daily store holds it under SYMBOL@ASOF and nothing maps that key to its ticker yet
KEY_NOT_MAPPED = "store key not mapped"
NOT_TRADABLE_SHOWN = 40  # names listed in one event (the count is always whole)
# #849 (audit 3, 10C.7): why a current index member is not in the WIDE live tradable set: no sector (the 40% sector
# cap would not bind for it; config/universe_history.yaml and ingest/sp500/sectors.csv name none)
NO_SECTOR = "no sector"
# #849: the live universe (config/profiles.yaml `multi_day.live_universe`, read once at the engine's start)
TICKERS, FULL_INDEX = "tickers", "full_index"


# #1201: the reason a sale of a halted stock is held this tick (targets.reconcile_targets: withheld, asked again)
SALE_HELD_HALTED = "held: the stock is halted (the sale goes out once it trades again; never forced)"


def local_close(day: date) -> time | None:
    """The session's close from the local table (LOCAL_EARLY_CLOSES), or None for a day outside its years."""
    if day.year not in LOCAL_CLOSE_YEARS:
        return None
    return LOCAL_EARLY_CLOSES.get(day, REGULAR_CLOSE)


# #746: the local session calendar beside LOCAL_EARLY_CLOSES, for the two other reads of the broker's calendar that
# stopped a session's send while it was down: the sessions around the day (`sessions_from_calendar`: the plan's
# previous session) and the day's start (`Engine._start_day`: its open and length). The days are NYSE's rules
# (kaibot.ingest.nyse_sessions, offline), only for LOCAL_CLOSE_YEARS, the years whose closes the local table holds:
# outside them there is no local calendar and a failed read raises as before (nothing is sent). It is used only when
# the broker's read raises; an answer of the broker (also "closed") always wins, and a local answer is never cached.
LOCAL_OPEN = time(9, 30)


def local_session(day: date) -> bool | None:
    """Whether `day` is a regular NYSE session by the local calendar, or None outside LOCAL_CLOSE_YEARS."""
    if day.year not in LOCAL_CLOSE_YEARS:
        return None
    from kaibot.ingest import nyse_sessions

    return nyse_sessions.is_session(day)


def local_hours(day: date) -> tuple[datetime, int] | None:
    """(the open as a UTC datetime, the regular session's minutes) of `day` by the local calendar, as
    engine/clock.session_minutes gives them from a broker's row; None when the local calendar has no session that
    day (closed, or outside LOCAL_CLOSE_YEARS)."""
    close = local_close(day)
    if not local_session(day) or close is None:
        return None
    o, c = datetime.combine(day, LOCAL_OPEN, NY), datetime.combine(day, close, NY)
    return o.astimezone(UTC), int((c - o).total_seconds() // 60)


DAILY_KINDS = ("md_decision", "md_send", "md_sent", "md_cancel", "md_review", "md_unfilled")
PREOPEN_FROM, PREOPEN_UNTIL = time(8, 30), time(9, 31)  # #131: the pre-open review runs before the session
REVIEW_WAIT_UNTIL_S = 300.0  # the send stops waiting for a running review 5 minutes before the window ends
# #929: a failed read of the account's shorting_enabled is tried again in the same session, at most this many times
# and at least this far apart (one try per pass of the send window: the window has seven passes)
SHORTING_READS_MAX, SHORTING_READ_GAP_S = 10, 30.0
# Product call on #207 (13 Nov 2026): a rule whose book reached its run end stays RETIRED across runs and restarts,
# until the stakeholder re-enables it explicitly: KAIBOT_REENABLE=<rule>:<retirement date>, read once at start-up.
RETIRE_KINDS = ("md_retired", "md_reenabled")
REENABLE_FLAG = "KAIBOT_REENABLE"
FOREIGN_MAX_AGE = timedelta(days=3)  # see LiveDaily._prune
AUCTION, POLL_EVERY = time(15, 59), timedelta(minutes=15)  # see LiveDaily.sync
SETTLE_EVERY = timedelta(minutes=1)  # audit 3 (#822): a finished order of today whose fill is not booked yet
# Audit 6, E36-2 (#1539): how often `LiveDaily.sync` looks for fail-safe stops on a rule without stops (one open-orders
# read); the first sync after a start looks at once
RELEASE_EVERY = timedelta(minutes=1)
# M9 1.3: a session that opened without its decision record (the engine was off after the last close) takes it
# during the session; before the send window a failed try (the daily store not refreshed) is repeated this often
LATE_EVERY = timedelta(minutes=5)
# Audit 2, 5.11: how many sessions back `catch_up` looks for a decision day without a decision record (its daily
# prices came only after its fill session); older, or replaced by a newer decision day, it is journalled as lost
DECISION_LOOKBACK = 5
# Audit 8, round 6: after a longer gap (the engine off for weeks), how many sessions back its missed decision days are
# journalled as lost: five weekly decisions, one monthly. Each session costs at most one read of the broker's calendar
LOST_LOOKBACK = 25
# Audit 3, E-2: why a held name the evening's daily view has no column for is sold (a ticker change the ledger
# adopted, a key that left the store): the decision's reason for it (`LiveDaily._outside_view`) and the send's
NOT_IN_VIEW = "not_in_daily_view"
# The protective stop each rule's pre-registration declares and how a rule's positions leave: engine/failsafe.py
# (audit 6, E36-2: the fail-safes ask the same table). The same dict and function, re-exported here.
PREREG_STOP_ATR, exit_kind = failsafe.PREREG_STOP_ATR, failsafe.exit_kind


def seconds_between(a: datetime, b: datetime) -> float:
    """Seconds from `a` to `b` on the engine's clock, to the millisecond (0 when the clock was set back)."""
    return round(max((b - a).total_seconds(), 0.0), 3)


class DataNotReady(RuntimeError):
    """The daily store does not hold the decision's session yet (or not as available at this time)."""


class StoreHeld(DataNotReady):
    """D8-2 (audit 8): the prices are in the store, and the store waits for a person (`ingest/data_alarms`, the revision
    hold). A fetch does not cure it. The message is the reason and the cure."""


class StoreFailedCheck(DataNotReady):
    """The daily store holds the session, but a bar inside the decision's look-back fails a hard integrity check
    (kaibot.ingest.daily_integrity): no decision on those prices. The message is the check's plain reason."""


class Account(Protocol):
    """What the daily path needs from the engine (or, in the parity test, from a SimBroker account and a ledger)."""

    def run_id(self) -> int | None: ...

    def equity(self) -> float: ...  # the run's venue equity at the last close (what the builder sizes against)

    def cash(self) -> float: ...  # the ledger's cash now

    def held(self, strategy: str) -> dict[str, tuple[float, float | None]]: ...  # symbol -> (shares, last mark)

    # optional (#1782): `costs(strategy)` -> {symbol: average cost}, the send-time book check's bound for a holding
    # without a price (with its last close; neither: the check withholds the buy)

    # `lots(strategy)` -> {symbol: (average cost, the first buy's session, the parts sold)}: needed only for a rule with
    # an exit or a holding time of the owner's own (`_lots`)
    # `past(strategy)` -> owner_limits.Past: needed only for a rule with a wait before buying back or a pause of buying

    def book_fill(self, body: dict) -> None: ...  # fold a `fill` entry the order manager journalled

    # optional (follow-up of #333): `before_send(strategy, session, planned)` with planned = {symbol: target shares}
    # of the buys about to go out; the engine writes today's ledger_position rows for the fail-safes with them

    def entry_block(self) -> str | None: ...  # why no position may be opened now (None: it may)

    def allows(self, symbol: str, side: str, purpose: str, qty: float | None) -> str | None: ...  # reconciliation

    def splits(self, day: date) -> dict[str, float]: ...  # splits the ledger booked for this session: symbol -> ratio

    def book_ended(self) -> bool: ...  # the multi-day book reached its own run end this run (no more trading)

    def adopted(self, strategy: str) -> dict[str, str]: ...  # #266: held shares a corporate action credited -> why

    # optional (#1204): `ca_unapplied()` -> {symbol: why} of held stocks whose corporate action the venue has not
    # applied (no buys of them)


# ---------------------------------------------------------------- the live book's limits


# Audit 4, S-5: the heartbeat's `multi_day.limits` block (LiveDaily.limits_block): its keys, stable for the dashboard
LIMITS_KEYS = ("rule", "max_names", "name_cap_pct", "sector_cap_pct", "gross_cap_pct", "cash_floor_pct",
               "cash_reserve_pct", "book_line_pct", "leverage", "gap_scenario", "daily_stop")


def live_limits(strategy, pol: RiskPolicy, book: BookLimits) -> BookLimits:
    """The pre-registered limits of the rule (engine/daily.momentum_limits: k, per-name cap, max names, 40% sector)
    tightened field by field by the live book of #205 (`risk/profiles.rule_book_limits`: the level's multi-day book,
    the rule's exposure cap per level, and overnight 0 while allow_overnight is false). Never looser than either,
    never looser than BOOK_HARD_CEILINGS (the cash floor: the larger floor)."""
    pre = momentum_limits(strategy, pol, book.max_gross_pct)
    vals = {}
    for f in BookLimits.__dataclass_fields__:
        a, b = getattr(pre, f), getattr(book, f)
        vals[f] = max(a, b) if f in BOOK_FLOORS else min(a, b)
    out = BookLimits(**{**vals, "max_names": int(vals["max_names"])})
    validate_book(out)
    validate_book(out, BOOK_HARD_CEILINGS)
    return out


def live_builder(strategy, limits: BookLimits, ceilings: BookLimits | None = None) -> PortfolioBuilder:
    """`engine/daily.momentum_builder`'s construction (ranked fill, the rule's k, the 10% resize buffer, the 3% cash
    reserve) at `limits`. The rule's k is never clamped: a book whose k is below the rule's refuses to build."""
    b = PortfolioBuilder(limits, k=float(strategy.atr_risk), band=RESIZE_BUFFER, fill="ranked",
                         cash_reserve=CASH_RESERVE, ceilings=ceilings)
    if b.k > b.limits.atr_risk_pct / 100 + 1e-12:
        raise ValueError(f"{strategy.name}: the book's atr_risk_pct {limits.atr_risk_pct} is below the rule's k")
    return sized(b, strategy)


# ---------------------------------------------------------------- the journal shapes


def target_to_json(tl: TargetList | None) -> dict | None:
    """A target list as the journal keeps it. Orders matter (the builder buys in `weights` order), so mappings are
    written as lists of pairs (the journal's JSON keeps lists in order)."""
    if tl is None:
        return None
    f = dict(tl.features)
    sell = f.pop("sell", {}) or {}
    return {"strategy": tl.strategy, "session": str(tl.session), "weights": [[s, float(w)] for s, w in
                                                                            tl.weights.items()],
            "sizing": tl.sizing, "reasons": list(tl.reasons), "index_filter": bool(tl.index_filter),
            "resize": bool(tl.resize), "features": f, "sell": [[s, r] for s, r in sell.items()]}


def last_evening(decisions: Sequence[Mapping], reenabled: Sequence[Mapping], rule: str, rid: int,
                 before: date) -> date | None:
    """Audit 8, round 6: the last close before `before` after which `rule` was deciding in run `rid`, however long ago:
    the start of a gap in which the engine was off. None: no such close (a new run, a new journal), or the rule itself
    was off since (re-enabled after that close, or another rule of the run has an on-time record this one lacks)."""
    run = [b for b in decisions if b.get("run_id") == rid]
    mine = {str(b["session"]) for b in run if b.get("strategy") == rule}
    last = max((s for s in mine if s < str(before)), default=None)
    if last is None or any(b.get("rule") == rule and str(b.get("ts"))[:10] > last for b in reenabled) or any(
            str(b["session"]) > last and str(b["session"]) not in mine and not b.get("late") for b in run):
        return None
    return date.fromisoformat(last)


def sold_outside(tl: TargetList | None, outside: Mapping[str, str]) -> TargetList | None:
    """Audit 3, E-2: the rule's target list with the held names outside the evening's view (`outside`: symbol -> why)
    as sales, after the rule's own: in its `sell` map and its reasons, never in `weights` (a held name missing
    from the weights is sold). The rule's own entries are untouched. No target list (the rule did not decide), or
    nothing outside: unchanged."""
    if tl is None or not outside:
        return tl
    sell = {**(tl.features.get("sell") or {}), **outside}
    return replace(tl, reasons=(*tl.reasons, *(f"sell {s}: {w}" for s, w in outside.items())),
                   features={**tl.features, "sell": sell})


def decided_sales(tl: TargetList, held: Collection[str]) -> dict[str, str]:
    """#2087: the held names the decision `tl` sells, each with its reason: every one that is neither in its weights nor
    kept as held (#1523), as the full plan sells them. Needs no price: for a send that cannot use the evening's view."""
    keep, why = {*tl.weights, *(tl.features.get("kept_as_is") or {})}, dict(tl.features.get("sell") or {})
    return {s: str(why.get(s) or "rank") for s in held if s not in keep}


def kept_held(tl: TargetList | None, kept: Mapping[str, str]) -> TargetList | None:
    """#1523 (audit 6, D6-2): the rule's target list with the held names the integrity gate dropped tonight (`kept`:
    symbol -> why) kept as they are: first in `weights` (a held name missing from the weights is sold), in `keep`,
    and listed in the feature `kept_as_is`, which the send reads to leave their positions unchanged (no resize on
    prices that failed the check). No target list or nothing kept: unchanged."""
    if tl is None or not kept:
        return tl
    weights = {**{s: 1.0 for s in kept}, **{s: w for s, w in tl.weights.items() if s not in kept}}
    keep = [*kept, *(s for s in tl.features.get("keep") or [] if s not in kept)]
    buy = [s for s in tl.features.get("buy") or [] if s not in kept]
    return replace(tl, weights=weights, features={**tl.features, "keep": keep, "buy": buy, "kept_as_is": dict(kept)})


def target_from_json(d: dict | None) -> TargetList | None:
    if d is None:
        return None
    features = {**(d.get("features") or {}), "sell": {s: r for s, r in d.get("sell") or []}}
    return TargetList(d["strategy"], date.fromisoformat(d["session"]), {s: float(w) for s, w in d["weights"]},
                      sizing=d.get("sizing", "atr_risk"), reasons=tuple(d.get("reasons") or ()), features=features,
                      index_filter=bool(d.get("index_filter")), resize=bool(d.get("resize", True)))


# ---------------------------------------------------------------- the daily data, point-in-time


def with_session(data: DailyData, day: date, splits: Mapping[str, float] | None = None) -> DailyData:
    """`data` (rows up to the decision's close) with one more row for the fill session `day`: no prices (nothing of
    that session is known yet), only the splits the ledger booked at its open (shares per share). The builder reads
    row i only for the split; every other read is of row i - 1."""
    n = len(data.symbols)
    nan = np.full((1, n), np.nan)

    def add(a):
        return None if a is None else np.vstack([a, nan.astype(a.dtype) if a.dtype.kind == "f" else
                                                 np.zeros((1, n), dtype=a.dtype)])

    split = np.ones((len(data.dates) + 1, n)) if data.split is None else np.vstack([data.split, np.ones((1, n))])
    for s, r in (splits or {}).items():
        if s in data._col and r and math.isfinite(r) and r > 0:
            split[-1, data.col(s)] = float(r)
    div = None if data.div is None else np.vstack([data.div, np.zeros((1, n))])
    member = None if data.member is None else np.vstack([data.member, data.member[-1:]])
    return DailyData(
        dates=np.r_[data.dates, np.array([np.datetime64(day, "D")])], symbols=list(data.symbols),
        sig_c=add(data.sig_c), sig_h=add(data.sig_h), sig_l=add(data.sig_l), raw_o=add(data.raw_o),
        raw_c=add(data.raw_c), raw_h=add(data.raw_h), raw_l=add(data.raw_l), v_first=add(data.v_first),
        v_last=add(data.v_last), raw_v=add(data.raw_v), stocks=data.stocks, spy=data.spy, member=member, split=split,
        div=div, terminal={}, exits={}, spy_tr=None, universe=data.universe, notes=dict(data.notes),
        sig_unfilled_c=add(data.sig_unfilled_c), sector=dict(data.sector), dropped=dict(data.dropped))


def as_of(data: DailyData, k: int) -> DailyData:
    """The same data as it stood after the close of row k: rows > k are not there (the parity test's loader: what the
    live loader reads from the daily store on the evening of session k)."""
    cut = slice(0, k + 1)

    def c(a):
        return None if a is None else a[cut]

    return DailyData(
        dates=data.dates[cut], symbols=list(data.symbols), sig_c=c(data.sig_c), sig_h=c(data.sig_h),
        sig_l=c(data.sig_l), raw_o=c(data.raw_o), raw_c=c(data.raw_c), raw_h=c(data.raw_h), raw_l=c(data.raw_l),
        v_first=c(data.v_first), v_last=c(data.v_last), raw_v=c(data.raw_v), stocks=data.stocks, spy=data.spy,
        member=c(data.member), split=c(data.split), div=c(data.div), terminal={},
        exits={j: [s for s in v if s <= k] for j, v in data.exits.items()}, spy_tr=c(data.spy_tr),
        universe=data.universe, notes=dict(data.notes), sig_unfilled_c=c(data.sig_unfilled_c),
        sector=dict(data.sector))


def fetch_note(doc: Mapping | None) -> dict | None:
    """#1235 / #1236 (data lane hand-offs): what a decision records of the daily fetch it was taken on, from the
    store's "fetch complete" marker: `through`, and when the marker has them, the session's coverage (`session`,
    `live`, `holding`, the `missing` keys, recorded halted or late) and the store's `fingerprint`. None without a
    readable marker (a store filled before #848)."""
    if not isinstance(doc, Mapping) or not doc.get("through"):
        return None
    out: dict = {"through": str(doc["through"])}
    for k in ("session", "live", "holding"):
        if doc.get(k) is not None:
            out[k] = doc[k]
    if isinstance(doc.get("missing"), list):
        out["missing"] = [str(m.get("key")) if isinstance(m, Mapping) else str(m) for m in doc["missing"]]
    if doc.get("fingerprint"):
        out["fingerprint"] = str(doc["fingerprint"])
    return out


def fetch_record(data) -> dict | None:
    """#1236: the fetch note of a view (`fetch_note`), as each decision record and event carries it (`fetch`); at
    most 30 missing keys are named. None for a view without one (research, a store without the marker)."""
    note = (getattr(data, "notes", None) or {}).get("fetch")
    if not note:
        return None
    out = dict(note)
    if "missing" in out:
        out["missing"] = list(out["missing"])[:30]
    return out


def _names(symbol: str, moved: Mapping[str, str]) -> list[str]:
    """`symbol` and the tickers it became, in order (`LiveDaily._moved`)."""
    names = [symbol]
    while names[-1] in moved and moved[names[-1]] not in names:
        names.append(moved[names[-1]])
    return names


PRICED_EXITS = tuple(x for x in PRICE_EXITS if x != "max_hold")  # those that compare a price with the price paid


def _part_rank(part: Sequence[str]) -> tuple[float, bool]:
    kind, share = PART_SALES[part[0]]
    return share, kind == "stop"


def _never_taken(x: OrderRecord) -> bool:
    """The venue never had this order: refused, or the call never reached it. One called lost counts only when a lookup
    after its session's regular close found nothing either (`orders.LOST`: until then the answer can lag)."""
    if x.state is not St.REJECTED or max(x.cum, x.booked) > 0:
        return False
    if not str(x.reason or "").startswith("lost"):
        return True
    return x.last_miss is not None and datetime.fromisoformat(x.last_miss) >= \
        datetime.combine(date.fromisoformat(x.session), REGULAR_CLOSE, tzinfo=NY)


OWN_RHYTHM = {"trend_momentum": "weekly", "own_rule": "weekly", "mom_12_1_band": "monthly"}  # without a `cadence`
NEXT_FILL_SESSIONS = 100  # how far `next_fill` looks: more than a quarter


def rhythm(strategy) -> str | None:
    """How often the rule decides ("weekly", "two_weeks", "monthly", "quarterly"), or None: not one of these."""
    own = getattr(strategy, "cadence", None) or OWN_RHYTHM.get(getattr(strategy, "rule", None))
    return own if own in CADENCES else None


def next_fill(strategy, fill: date) -> date | None:
    """The first session after `fill` on which a decision of `strategy` fills, by the rule's own `decision_day`. By the
    local calendar: a report must not cost up to a hundred reads of the broker's. None past the calendar's years."""
    prev = day = fill
    for _ in range(NEXT_FILL_SESSIONS):
        day += timedelta(days=1)
        while (trades := local_session(day)) is False:
            day += timedelta(days=1)
        if trades is None:
            return None
        if strategy.decision_day(prev, day):
            return day
        prev = day
    return None


def view_since(k: date, opened: Iterable[object]) -> date | None:
    """Where the view of session k must start so that the owner's own exits (`daily.price_exits`) see every holding
    since the close before its first buy, with the 20 sessions its normal swing is measured over. None while
    StoreLoader.LOOKBACK_DAYS reaches that far (a stock held for less than about 18 months)."""
    days = [date.fromisoformat(str(d)[:10]) for d in opened if d is not None]
    if not days:
        return None
    first = min(days) - timedelta(days=60)
    return first if first < k - timedelta(days=StoreLoader.LOOKBACK_DAYS) else None


class StoreLoader:
    """The daily view of the evening of session k from the daily store (`<root>/daily`, written by
    scripts/fetch_daily.sh on the Mac; free Alpaca history under the shared budget). The same preparation as the
    ten-year test (`engine/daily_report.load_store`, `mode` "pit": the S&P 500 members of each date), read only up to
    k and only once k's bars are available (`available_ts`, 20:15 ET): otherwise DataNotReady (fail closed: no
    decision, no order). Before the view is read, the bars of the keys it loads, over its look-back, pass the live
    integrity gate (kaibot.ingest.daily_integrity.StoreGate, #230): a structural error, a bad bar in SPY or a sector
    ETF, more than 1% of the stocks failing, or an unreadable file: StoreFailedCheck (no decision for any rule).
    Otherwise a stock with a bad bar is dropped from the evening's view (never bought; `data.dropped`, key ->
    reason), and a rule that holds a dropped stock keeps it as it is and decides the rest (#1523). Live, a held company
    whose bars stop is the venue's business (Alpaca books a delisting), so the research runner's terminal closes
    are dropped. docs/ops/daily_bars.md says what to do when the gate trips.

    Audit 3, E-1 (live only; the research loader is not touched): a stock column whose name is not a ticker (a
    current index member the store holds under SYMBOL@ASOF, 225 of 500 since #817) is never tradable in the live
    view (`tickers_only`): the venue knows no such asset. The view says which (`data.notes["live_universe"]`), the
    path writes `multi_day_not_tradable` at its start and at each decision, and `./scripts/check_pit_store.sh`
    counts them apart.

    #849 (audit 3, 10C.7; `wide`, config/profiles.yaml `multi_day.live_universe: full_index`): the full index. At the
    view's boundary every stock column named by a store key whose company is an index member at the view's last
    session, or still trades then, is renamed to the ticker that denoted the company that session (`widen`:
    `APP@2026-11-05` -> APP, `PSKY@...` -> SKYD after 6 Oct 2026, `BNY@2026-11-05` -> BNY); the view keeps the
    ticker-to-key map (`data.notes["ticker_key"]`, `key_of`) for the reads that go to the store by key (the
    daily-data checks). Every current member gets a sector (the universe file's, else ingest/sp500/sectors.csv); a
    member with none is held back (`NO_SECTOR`), as is a key no ticker can be found for. Only with the store's
    "fetch complete" marker (#848, 10C.6): without it the wide view is not ready (fail closed). The narrow view
    (`wide` False, the default) is exactly as before."""

    LOOKBACK_DAYS = 600  # ~410 sessions: the longest signal window (SPY's 200-day average) plus ATR and ADV

    def __init__(self, root: Path, universe_file: Path, mode: str = "pit", market: str = "SPY", *,
                 wide: bool = False, sectors: Mapping[str, str] | None = None) -> None:
        self.root, self.universe_file, self.mode, self.market = Path(root), Path(universe_file), mode, market
        if wide and mode != "pit":
            raise ValueError("the full-index live universe (#849) needs the point-in-time view (mode 'pit')")
        self.wide = bool(wide)  # fixed for the life of the loader: the engine reads it once, at its start
        self._sectors = None if sectors is None else {str(k).upper(): str(v) for k, v in sectors.items()}
        self.ticker_key: dict[str, str] = {}  # #849: ticker -> store key of the last view (`widen`)
        self._gate = None  # kaibot.ingest.daily_integrity.StoreGate, made at the first decision
        self.view_from: date | None = None  # a longer view, from here (`view_since`); None: LOOKBACK_DAYS

    def held(self) -> str | None:
        """D8-2 (audit 8): why the store waits for a person, or None (`data_alarms.active_hold`)."""
        from kaibot.ingest import data_alarms

        hold = data_alarms.active_hold(self.root / "daily")
        return None if hold is None else data_alarms.held_reason(hold)

    def available(self, k: date, now: datetime) -> str | None:
        """None when session k's bars are in the store and were available at `now`; else why not. An open revision hold
        comes first: whatever else is missing, no fetch marks the store complete until a person has confirmed it."""
        return self.held() or self._missing(k, now)

    def _missing(self, k: date, now: datetime) -> str | None:
        """`available` without the hold: what the store itself lacks for session k."""
        from kaibot.ingest.daily_bars import complete_path, read_complete, refused_reason
        from kaibot.ingest.daily_store import DailyStore

        store = DailyStore(self.root / "daily")
        try:
            b = store.bars(self.market, start=k, end=k)
        except (FileNotFoundError, OSError) as e:
            return f"no daily store at {self.root / 'daily'} ({type(e).__name__})"
        if not len(b):
            return f"the daily store has no {self.market} bar for {k} (run ./scripts/fetch_daily.sh after 20:15 ET)"
        ts = b["available_ts"].iloc[-1] if "available_ts" in b else None
        if ts is None or pd.isna(ts):
            return f"{self.market} {k}: the bar has no available time (not written by scripts/fetch_daily.py)"
        ts = pd.Timestamp(ts)
        ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts
        if ts.to_pydatetime() > now:
            return f"{self.market} {k}: the bar is available from {ts.isoformat()}, not yet at {now.isoformat()}"
        # audit 3 D-7 (#848): SPY's bar says only that the fetch got as far as SPY. Once the store carries the
        # "fetch complete" marker of scripts/fetch_daily.py, session k is ready only when the last complete run
        # reached it (a fetch still running at 98% coverage is not finished: its tail names and its corporate
        # actions are missing). A store without the marker (filled before #848) is read as before
        done = read_complete(self.root / "daily")
        if done is None and self.wide:  # #849: the full index only on a store whose last full fetch finished
            return (f"the full-index live universe (#849) needs the daily fetch's completion marker "
                    f"{complete_path(self.root / 'daily')} (#848), which this store does not have yet: run "
                    "./scripts/fetch_daily.sh to the end")
        if done is not None:
            through = done.get("through")
            if not through:
                return f"the daily store's fetch marker {complete_path(self.root / 'daily')} cannot be read"
            if str(through) < str(k):
                return refused_reason(self.root / "daily", k) or (  # D9-2: the true reason and cure
                    f"the daily fetch for {k} has not finished (the last complete run reached {through}; "
                    "run ./scripts/fetch_daily.sh)")
            # #1235 (data lane hand-off): the marker says how many live keys hold k; the loader reads that number
            # instead of assuming it (a marker without it, written before #1235, reads as before)
            live, holding = done.get("live"), done.get("holding")
            if done.get("session") == str(k) and isinstance(live, int) and isinstance(holding, int) and live > 0 \
                    and holding < self.MIN_COVERAGE * live:
                return (f"the daily fetch of {k} has only {holding} of {live} live keys holding it (below "
                        f"{self.MIN_COVERAGE:.0%}): run ./scripts/fetch_daily.sh again")
        return None

    def __call__(self, k: date, now: datetime) -> DailyData:
        if held := self.held():
            raise StoreHeld(held)
        return self.stored(k, now)

    def stored(self, k: date, now: datetime) -> DailyData:
        """The view of session k whether or not the store is held: for the send of a decision already journalled, which
        a hold never stops (audit 8). A new decision asks the loader itself."""
        why = self._missing(k, now)
        if why:
            raise DataNotReady(why)
        from kaibot.engine import daily_report as dr

        usual = k - timedelta(days=self.LOOKBACK_DAYS)
        start = min(usual, self.view_from or k)
        if self._gate is None:
            from kaibot.ingest.daily_integrity import StoreGate

            self._gate = StoreGate(self.root / "daily", self.market)
        dropped: dict[str, str] = {}

        def screen(symbols, stocks):
            # judged over the usual look-back, also when the view is longer: an old bad bar must not stop a decision or
            # take a held stock's stops away. It is only said
            v = self._gate(usual, k, symbols, stocks)
            if v.block:
                raise StoreFailedCheck(v.block)
            if start < usual:
                self._say_old_errors(start, usual - timedelta(days=1), symbols)
            dropped.update(v.dropped)
            return sorted(v.dropped)

        try:  # D4-7: the membership in force at the view's last session, never the clock's date
            m, _ = dr.load_store(self.root, self.universe_file, self.mode, str(start), str(k), screen=screen,
                                 today=k)
        except (SystemExit, ValueError, FileNotFoundError) as e:
            raise DataNotReady(f"daily store unreadable: {e}") from None
        data = DailyData.from_market(m)
        if data.dates[-1].astype(object) != k:
            raise DataNotReady(f"the daily view ends {data.dates[-1]}, not {k}")
        data.terminal = {}
        data.dropped = dropped
        from kaibot.ingest.daily_bars import read_complete

        note = fetch_note(read_complete(self.root / "daily"))
        if note is not None:  # #1235 / #1236: the marker's coverage and fingerprint, for each decision to carry
            data.notes["fetch"] = note
        if not self.wide:
            why = self.incomplete(data)  # on every member and on the tickers alone (06b4ad8), before any is held back
            if why:
                raise DataNotReady(why)
            data.notes["live_universe"] = tickers_only(data)  # audit 3, E-1
            return data
        # #849: tickers at the view's boundary, then the coverage check on the stocks the wide view can trade
        from kaibot.ingest.sp500_pit import Membership

        ms = Membership.load(universe=self.universe_file, store=self.root / "daily", today=k)  # D4-7
        wide_boundary(data, ms, self.sectors(), self.universe_sectors())
        why = self.incomplete(data)
        if why:
            raise DataNotReady(why)
        self.ticker_key = dict(data.notes["ticker_key"])
        return data

    def _say_old_errors(self, start: date, end: date, symbols: Sequence[str]) -> None:
        """One warning for bad bars in the part of a longer view (`view_from`) before the usual look-back."""
        from kaibot.ingest.daily_integrity import failure_reason, window_errors
        from kaibot.ingest.daily_store import DailyStore

        try:
            why = failure_reason(window_errors(DailyStore(self.root / "daily"), start, end, symbols, self.market))
        except Exception as e:  # never what stops a decision
            why = f"not checked ({type(e).__name__}: {e})"
        if why:
            log.warning("prices from %s to %s, read for a stock held that long: %s", start, end, why)

    def sectors(self) -> dict[str, str]:
        """#849: company -> sector ETF for the members the universe file does not list (ingest/sp500/sectors.csv,
        or the mapping the loader was given)."""
        if self._sectors is None:
            from kaibot.ingest.sp500_pit import read_sectors

            self._sectors = read_sectors()
        return self._sectors

    def universe_sectors(self) -> dict[str, str]:
        """The universe file's sectors (symbol -> ETF), Amendment 4's source for its own names (the same reading as
        the research harness's `universe_sectors`, which the live path does not import)."""
        import yaml

        cfg = yaml.safe_load(self.universe_file.read_text())
        return {str(x): str(etf) for etf, syms in (cfg.get("sectors") or {}).items() for x in syms}

    def key_of(self, symbol: str) -> str:
        """#849: the store key of a ticker of the last view (the ticker itself when it is its own key, or on the
        narrow view)."""
        return self.ticker_key.get(symbol, symbol)

    def not_tradable(self, today: date | None = None) -> dict | None:
        """Audit 3, E-1, for the path's start (no bars are read; None in mode "today"): the current index members
        the live view will not trade because the store holds them under a key that is not a ticker. `key`: the key
        `sp500_pit.Membership.key_map` picks for each (its universe ticker, else its SYMBOL@ASOF key in the store).
        {"members": current members, "not_mapped": [keys]}. The tradable count is not here: it needs the evening's
        prices (a bar of the session, price, liquidity), so it is said at each decision. D4-7: `today` is the
        session date the membership stands on (the engine passes its New York date; None: the machine's date)."""
        if self.mode != "pit":
            return None
        import yaml

        from kaibot.ingest.daily_store import DailyStore
        from kaibot.ingest.sp500_pit import Membership

        cfg = yaml.safe_load(self.universe_file.read_text())
        listed = {str(x) for syms in cfg["sectors"].values() for x in syms}
        have = set(DailyStore(self.root / "daily").keys())
        ms = Membership.load(universe=self.universe_file, today=today)  # D4-7: the engine's session date
        current = sorted(ms.current())
        keys = {c: next((k for k in ms.keys(c) if k in listed or k in have), None) for c in current}
        if not self.wide:
            return {"members": len(current),
                    "not_mapped": sorted(k for k in keys.values() if k is not None and not is_ticker(k))}
        # #849: on the wide view a key is mapped to the company's ticker of today; only a member without one, or
        # without a sector, is held back
        today, uni, sec = ms.today, self.universe_sectors(), self.sectors()
        not_mapped, no_sector = [], []
        for c, k in keys.items():
            if k is None:
                continue
            t = k if is_ticker(k) else ms.ticker_on(c, today)
            if t is None or not is_ticker(t):
                not_mapped.append(k)
            elif not (uni.get(t) or uni.get(ms.universe_ticker(c) or "") or sec.get(c)):
                no_sector.append(t)
        return {"members": len(current), "not_mapped": sorted(not_mapped), "no_sector": sorted(no_sector),
                "wide": True}

    MIN_COVERAGE = 0.97  # of the stocks that had a bar the session before: a normal day misses a few halted names

    @classmethod
    def incomplete(cls, data: DailyData) -> str | None:
        """QA-Ops review of #207: SPY's bar of k says only that the refresh got as far as SPY. A refresh that stopped
        part-way (HTTP error, budget) leaves most stocks without k, and the view would carry their last close
        forward: a decision on yesterday's prices. So the view is ready only when at least MIN_COVERAGE of the stocks
        that had an (unfilled) close at k - 1 also have one at k; otherwise DataNotReady (no decision).

        Audit 3, E-1 (QA-Ops review of #824): judged twice, on every stock and on the tradable ones alone (tickers,
        the set the live path traded until #817). The second keeps the bar of 06b4ad8: the 225 keys held back
        (`tickers_only`) must not let the decision go ahead while more than 3% of the stocks it can trade lack k."""
        c = data.sig_unfilled_c if data.sig_unfilled_c is not None else data.raw_c
        if c is None or len(data.dates) < 2 or not len(data.stocks):
            return None
        cols = np.asarray(data.stocks, dtype=int)
        why = cls._coverage(data, c, cols, "stocks")
        tick = np.asarray([j for j in cols.tolist() if is_ticker(data.symbols[j])], dtype=int)
        if why is None and 0 < len(tick) < len(cols):
            why = cls._coverage(data, c, tick, "tradable stocks (tickers)")
        return why

    @classmethod
    def _coverage(cls, data: DailyData, c: np.ndarray, cols: np.ndarray, what: str) -> str | None:
        before = np.isfinite(c[-2, cols])
        if data.member is not None:
            before &= np.asarray(data.member[-2, cols], dtype=bool)
        n = int(before.sum())
        if n == 0:
            return None
        have = int((before & np.isfinite(c[-1, cols])).sum())
        if have < cls.MIN_COVERAGE * n:
            return (f"the daily store holds {data.dates[-1]} for only {have} of {n} {what}: the refresh has not "
                    "finished (run ./scripts/fetch_daily.sh again)")
        return None


def widen(data: DailyData, ms, sectors: Mapping[str, str], universe_sectors: Mapping[str, str]) -> dict:
    """#849 (audit 3, 10C.7; findings E-1, D-1, D-10): the full-index live view. Changes `data` in place:

    - every stock column named by a store key (SYMBOL@ASOF) is renamed to the ticker that denoted its company on the
      view's last session (`Membership.ticker_on`), when the company is an index member that session or its series
      still has a bar that session (a former member still trading: never bought, but a held one is still found and
      sold). A key of a company that is neither (a delisted name: WBD after 6 Oct 2026, SIVB) keeps its key: never
      tradable (`tickers_only`). A key whose ticker is already a column, or another key's, keeps its key too
      (`kept`, with why);
    - every stock column that is a member at the last session gets a sector: the universe file's (by its ticker, or
      the company's universe ticker: BNY reads BK's XLF), else `sectors` (company -> ETF, ingest/sp500/sectors.csv).
      A member without one is listed in `no_sector` (the caller holds it back: the sector cap must bind for it).

    The map is a pure function of the store's keys, the membership and the view's last session, so the same ticker
    names the same column every evening (a held name is found again the next session). Returns {"ticker_key":
    {ticker: key}, "kept": {key: why}, "no_sector": [tickers or keys]}."""
    cols = [int(j) for j in np.asarray(data.stocks, dtype=int)]
    last = data.dates[-1].astype(object)
    if data.member is None:
        raise ValueError("the full-index live universe (#849) needs the point-in-time membership mask")
    taken = set(data.symbols)
    ticker_key: dict[str, str] = {}
    kept: dict[str, str] = {}
    company: dict[int, str] = {}
    for j in cols:
        key = data.symbols[j]
        c = ms.company_of_store_key(key, last)
        if c is not None:
            company[j] = c
        if is_ticker(key):
            continue
        if c is None:
            kept[key] = "denotes no index member"
            continue
        member, alive = bool(data.member[-1, j]), math.isfinite(float(data.raw_c[-1, j]))
        if not (member or alive):
            continue  # a delisted name: no ticker to send, nothing to hold
        t = ms.ticker_on(c, last)
        if t is None or not is_ticker(t):
            kept[key] = f"no ticker of {c} on {last}"
        elif t in taken:
            kept[key] = f"{t} names another column"
        else:
            ticker_key[t] = key
            taken.add(t)
            data.symbols[j] = t
            if key in data.sector:
                data.sector[t] = data.sector.pop(key)
            if key in data.dropped:
                data.dropped[t] = data.dropped.pop(key)
    data._col = {s: j for j, s in enumerate(data.symbols)}
    no_sector: list[str] = []
    for j in cols:
        sym = data.symbols[j]
        if data.sector.get(sym):
            continue
        c = company.get(j)
        x = universe_sectors.get(sym) or (universe_sectors.get(ms.universe_ticker(c) or "") if c else None) \
            or (sectors.get(c) if c else None)
        if x:
            data.sector[sym] = str(x)
        elif bool(data.member[-1, j]):
            no_sector.append(sym)
    return {"ticker_key": ticker_key, "kept": kept, "no_sector": sorted(no_sector)}


def wide_boundary(data: DailyData, ms, sectors: Mapping[str, str], universe_sectors: Mapping[str, str]) -> dict:
    """#849: the full-index view's boundary, the one the live loader applies to the store's view (and the
    simulation to its own): `widen`, then `tickers_only` on what is left (a key no ticker was found for, a member
    without a sector). Changes `data` in place; sets `notes["live_universe"]` and `notes["ticker_key"]`."""
    wide = widen(data, ms, sectors, universe_sectors)
    info = tickers_only(data, wide["no_sector"])
    info.update(wide=True, mapped=len(wide["ticker_key"]), no_sector=list(wide["no_sector"]), kept=dict(wide["kept"]))
    data.notes["live_universe"] = info
    data.notes["ticker_key"] = dict(wide["ticker_key"])
    return info


def tickers_only(data: DailyData, hold_back: Sequence[str] = ()) -> dict:
    """Audit 3, E-1: take every stock column whose name is not a ticker (`protocol.is_ticker`) out of the live
    tradable set of this view, for every row: it is never a member here, so never ranked, bought or counted
    (`data.ok`). Such a name is a daily-store key (SYMBOL@ASOF): the venue knows no such asset, its quote request
    fails for every name in it, and nothing maps the key to its ticker yet. Changes `data` in place and returns
    {"not_mapped": the keys that were members at the last row (the current index members held back),
     "no_bar": the members left that have no bar of the last session (a series that stopped, as a ticker the
     company no longer uses: never bought either, and said so)}."""
    cols = [int(j) for j in np.asarray(data.stocks, dtype=int)]
    keys = [j for j in cols if not is_ticker(data.symbols[j])]
    held = set(hold_back)
    extra = [j for j in cols if data.symbols[j] in held and j not in keys]  # #849: a member without a sector
    not_mapped: list[str] = []
    if keys or extra:
        if data.member is None:  # mode "today": every stock of the file is a member
            data.member = np.ones(data.raw_c.shape, dtype=bool)
        not_mapped = sorted(data.symbols[j] for j in keys if bool(data.member[-1, j]))
        data.member[:, keys + extra] = False
        data.ok[:, keys + extra] = False
    no_bar = sorted(data.symbols[j] for j in cols if (data.member is None or bool(data.member[-1, j]))
                    and not math.isfinite(float(data.raw_c[-1, j])))
    return {"not_mapped": not_mapped, "no_bar": no_bar}


def universe_counts(data: DailyData) -> dict:
    """The live view's universe at its last row, in numbers (the `multi_day_not_tradable` event and
    ingest/pit_store_check): `tradable` (a member, a bar of the session, price and liquidity, a ticker, not dropped
    by the integrity gate), `members` (index members that session, the ones held back included), `not_mapped` and
    `no_bar` (`tickers_only`)."""
    cols = np.asarray(data.stocks, dtype=int)
    info = data.notes.get("live_universe") or {}
    not_mapped, no_bar = list(info.get("not_mapped") or []), list(info.get("no_bar") or [])
    no_sector = list(info.get("no_sector") or [])  # #849: members of the wide view held back for want of a sector
    dropped = {data.col(x) for x in data.dropped if x in data._col}
    member = data.member[-1, cols] if data.member is not None else np.ones(len(cols), dtype=bool)
    tradable = [j for j in cols[data.ok[-1, cols]].tolist() if j not in dropped]
    return {"stocks": len(cols), "members": int(member.sum()) + len(not_mapped) + len(no_sector),
            "tradable": len(tradable), "not_mapped": not_mapped, "no_bar": no_bar, "no_sector": no_sector,
            "wide": bool(info.get("wide"))}


def decision_universe(data: DailyData) -> dict:
    """#874 (audit 3 D-19): the size of the view a decision ranked, journalled with it (`md_decision.universe`), so
    a Gate C replay of the session can use the universe the engine had: `stocks` (columns), `members` and
    `tradable` of `universe_counts`. Never raises: a view it cannot count is recorded as such."""
    try:
        u = universe_counts(data)
    except Exception as e:  # noqa: BLE001 - a count must never stop a decision
        return {"error": type(e).__name__}
    out = {k: int(u[k]) for k in ("stocks", "members", "tradable")}
    if asof := (getattr(data, "notes", None) or {}).get("membership_asof"):  # D4-7: the rows in force that day
        out["membership_asof"] = str(asof)
    if u.get("wide"):  # #849: a decision on the full-index view says so
        out["universe"] = FULL_INDEX
    return out


def retired_note(b: dict) -> str:
    """The heartbeat's line for a retired rule, e.g. "trend_momentum retired: book fell 21.3% from its peak on
    2026-11-20"."""
    dd = b.get("drawdown_pct")
    fell = f"book fell {float(dd):.1f}% from its peak" if dd is not None else "book reached its drawdown end"
    return f"{b.get('rule')} retired: {fell} on {b.get('session')}"


def reenable_value(b: dict) -> str:
    """The one value that re-enables this retirement (#211: single-use, by its id)."""
    return f"{REENABLE_FLAG}={b.get('rule')}:{b.get('retirement_id') or b.get('session')}"


def store_state(root: Path, market: str = "SPY") -> dict:
    """`--check`: where the daily store is and the last session it holds."""
    from kaibot.ingest.daily_store import DailyStore

    try:
        b = DailyStore(Path(root) / "daily").bars(market)
        last = str(b["date"].iloc[-1])[:10] if len(b) else None
    except Exception as e:
        return {"path": str(Path(root) / "daily"), "last_session": None, "error": type(e).__name__}
    return {"path": str(Path(root) / "daily"), "last_session": last}


# ---------------------------------------------------------------- the path


@dataclass
class Rule:
    strategy: object
    builder: PortfolioBuilder
    nets_off: frozenset = frozenset()  # M38 B4 (#1908): the run's net switches off (a Custom profile; paper only)

    @property
    def name(self) -> str:
        return self.strategy.name


ACTIVE = frozenset({"new", "accepted", "pending_new", "partially_filled", "accepted_for_bidding", "pending_replace"})


BLOCKING = frozenset({"market", "stop", "limit", "stop_limit"})  # order types a new market order cannot pass


def opposite_orders(open_orders: Sequence[dict], mine: set[str]) -> dict[str, set[str]]:
    """symbol -> the sides of open market, stop or limit orders (and armed legs) that are not this path's: Alpaca
    refuses a new order of the other side in that symbol ("potential wash trade detected"; QA-Ops review of #207).
    Every order this path sends is a market (`cls`) order, which an opposite limit order blocks too (#211)."""
    out: dict[str, set[str]] = {}
    for o in open_orders:
        for x in [o, *(o.get("legs") or [])]:
            if str(x.get("id")) in mine or x.get("status") not in ACTIVE or x.get("type") not in BLOCKING:
                continue
            out.setdefault(str(x.get("symbol") or o.get("symbol")), set()).add(str(x.get("side") or o.get("side")))
    return out


OPEN_UNREAD = "open orders unreadable: buys wait (sales go out)"


class _KnownStops:
    """The target loop's `stops` while the open orders are unreadable: a sale frees the stops the manager knows
    (`ProtectiveStops.release(..., unread_ok=True)`); see `LiveDaily.send`."""

    def __init__(self, stops: ProtectiveStops) -> None:
        self.stops = stops

    def release(self, key, keep: float) -> bool:
        return self.stops.release(key, keep, unread_ok=True)


def account_restriction(acct: dict) -> str | None:
    """#1146 (audit G3): why an account read (Alpaca's GET /v2/account) is not open for trading, or None. Fails
    closed: a status other than ACTIVE, also a missing one, and either blocked flag set (true or "true")."""
    status = str(acct.get("status") or "").upper()
    why = [] if status == "ACTIVE" else [f"status {acct.get('status') or 'not reported'}"]
    why += [k for k in ("trading_blocked", "account_blocked")
            if acct.get(k) is True or str(acct.get(k)).lower() == "true"]
    return ", ".join(why) or None


class _Gate:
    """The target loop's `reconciler`: the account's reconciliation, no buy while entries are blocked, and no order
    against an open opposite-side market or stop order in the symbol (Alpaca would refuse it)."""

    def __init__(self, account: Account) -> None:
        self.account = account
        self.opposite: dict[str, set[str]] = {}
        # Open orders unreadable this tick (the opposite-side check and the fail-safe stops' adoption): buys wait,
        # sales go out (their client order id is deterministic, `OrderManager.next_coid`, so none is ever doubled)
        self.open_unread = False
        self.shorting: bool | None = False  # set by LiveDaily from the account before each send
        self.restricted: str | None = None  # #1146: set by LiveDaily: the account is not ACTIVE or is blocked
        # M12 3.11 (#473): symbol -> why the daily-data checks block a buy of it (LiveDaily.data_block); None: off
        self.data_block: Callable[[str], str | None] | None = None
        # audit 8, T8-2 (#1853): symbol -> why its buys wait this pass (`LiveDaily._check_unread`)
        self.unread: dict[str, str] = {}

    def allows(self, symbol: str, side: str, purpose: str = "target", qty: float | None = None) -> str | None:
        other = {"buy": "sell", "sell": "buy"}[side]
        if other in self.opposite.get(symbol, ()):
            return f"an open {other} market or stop order in {symbol} (Alpaca refuses a wash trade): waiting"
        if side == "buy" and self.open_unread:
            return OPEN_UNREAD
        if side == "buy" and self.restricted:
            return f"entries blocked: the paper account is restricted ({self.restricted})"
        if side == "buy" and self.shorting is not False:
            return "shorting is on at the paper account (or unread): run ./scripts/alpaca_no_shorting.sh"
        if side == "buy":
            why = self.account.entry_block()
            if why:
                return f"entries blocked: {why}"
            why = self.data_block(symbol) if self.data_block is not None else None
            if why:
                return f"entries blocked: {why}"
            if symbol in self.unread:
                return self.unread[symbol]
        return self.account.allows(symbol, side, purpose, qty)


class LiveDaily:
    """One engine's daily path. `load(k, now)`: the DailyData of the evening of session k (`StoreLoader`), raising
    DataNotReady. `next_session(day)`: the session after `day` (the broker's calendar). `prev_session(day)`: the one
    before. Every step is safe to call on every tick: what is done is in the journal and is never done twice."""

    def __init__(self, broker: Broker, journal, now: Callable[[], datetime],
                 rules: Sequence[Rule] | Callable[[], Sequence[Rule]],
                 load: Callable[[date, datetime], DailyData], account: Account, *,
                 next_session: Callable[[date], date], prev_session: Callable[[date], date],
                 event: Callable[[str, dict], None] = lambda kind, body: None,
                 known_order_ids: Callable[[], set[str]] = set,
                 session_close: Callable[[date], time | None] = lambda d: None,
                 store=None, reenable: str | None = None, ca=None, review=None,
                 shadow=None, note=None, filing_flags=None,
                 quotes: Callable[[Sequence[str]], Mapping[str, dict]] | None = None, entry_checks=None,
                 halts=None) -> None:
        """`rules`: the enabled rules with their builders, or a callable giving them now (the engine's: the run's
        level can change between sessions, and with it the book's caps). `ca`: the live-safety exclusion of
        announced corporate actions (engine/corp_guard.CorporateActionGuard; #266, Amendment 6); None: none."""
        self._rules = rules if callable(rules) else (lambda r=list(rules): r)
        if not callable(rules):
            self.rules  # noqa: B018 - a rule whose pre-registration has a stop is refused at once
        self.broker, self.journal, self.now = broker, journal, now
        self.load, self.account, self.event = load, account, event
        self.next_session, self.prev_session = next_session, prev_session
        self.known_order_ids = known_order_ids
        self.session_close = session_close  # the session's close (ET wall time), for early-close days
        self._closes: dict[date, time] = {}  # the session's close, read once (send_until)
        self._close_said: set[date] = set()  # sessions whose close came from the fallback (said once)
        self.store = store  # the Supabase replica: a second, durable record of a retirement (halt rows)
        self.reenable = reenable  # KAIBOT_REENABLE as read from the environment at start-up (used once)
        self._store_cache: dict[str, dict | None] = {}
        self._failsafe_ids: dict[str, str | None] = {}  # #855: venue order id -> its fail-safe sale id, or None
        self._failsafe_stops: dict[str, bool] = {}  # soak 30 Nov: venue order id -> is it a fail-safe stop
        # soak 13 Dec (seed 626475047): stocks a cash merger removed whose fail-safe stops could not be adopted yet
        # (open orders unreadable): `cancel_symbol` is asked again at the next sync
        self._gone_retry: dict[str, str] = {}
        self.shorting: bool | None = None  # the paper account's shorting_enabled, read at start-up and each session
        self.restricted: str | None = None  # #1146: why the paper account is not open for trading (None: open)
        self._shorting_day: date | None = None  # the session whose read SUCCEEDED (#929: a failed one is tried again)
        self._shorting_tries: tuple[date | None, int, datetime | None] = (None, 0, None)  # (session, failed, last)
        self._unfilled: set[str] | None = None  # client ids already reported as expired remainders (md_unfilled)
        # (rule, session) -> the planned buys the fail-safes were given (#1590 E16-7: a larger plan writes again)
        self._presend: dict[tuple[str, str], dict[str, int]] = {}
        # audit A2 E2: (rule, session) -> (the pass's quotes, the sold names already written) (`_keep_quotes`)
        self._pass_quotes: dict[tuple[str, str], tuple[dict, set[str]]] = {}
        self.gate = _Gate(account)
        # M12 3.11 (#473): kaibot.ingest.entry_checks.DailyEntryChecks, or None (KAIBOT_DAILY_CHECKS_BLOCK off: then
        # nothing is read and nothing is blocked). Buys only: sales, stops and cancels never ask
        self.entry_checks = entry_checks
        if entry_checks is not None:
            self.gate.data_block = lambda symbol: self.data_block() or self.data_block(symbol)
        self._blocks_said: set[tuple] | None = None  # (day, code, symbol, scope) journalled (md_data_block)
        self._market_blocked: list = []  # the market blocks at the last call (a clear is journalled once)
        self._late: dict[str, dict] = {}  # session -> the late-data alert in force (multi_day_data_late)
        self._late_said: set[str] = set()  # sessions already alerted in this process
        self.om: OrderManager | None = None
        self.stops: ProtectiveStops | None = None
        self._rid: int | None = None
        self._data: dict[date, DailyData] = {}  # the day's prices, read once per decision session
        self._since: date | None = None  # where they start, when longer than the loader's own look-back (`view_since`)
        self._narrowed: tuple = (None, None, None)  # (the prices, `view_key`, the view of them): `_view`
        self._next_fill: dict[str, tuple] = {}  # rule -> (its strategy, the standing fill, `next_fill` of both)
        self._waiting: dict[str, str] = {}  # rule -> why the last decision could not be taken (event once)
        self._failed_check: set[str] = set()  # rules whose last wait was a store failing the integrity check
        self._dropped: dict[str, tuple[str, str]] = {}  # rule -> (fill session, note): stocks the gate left out
        self._said: dict[str, str] = {}  # rule -> the last orders event (a retry that changes nothing is silent)
        self._sale_alarm: date | None = None  # audit 2 5.9: the session whose refused sales were last checked
        self._missed: dict[str, tuple[str, str]] = {}  # rule -> (session, the heartbeat's plain note)
        # audit 3, E-2: rule -> (the close its decision step failed after, why in plain words, the run), until it
        # decides again; and the failures already raised as an event in this process (rule, close, error)
        self._decision_error: dict[str, tuple[str, str, int | None]] = {}
        self._decision_error_said: set[tuple[str, str, str]] = set()
        self._synced: datetime | None = None
        self._released: datetime | None = None  # E36-2: the last look for fail-safe stops of a rule without stops
        self._fills_since: datetime | None = None  # M9 1.13: fills before it are not judged (recon_view)
        self._caught_up: date | None = None  # M9 1.3: the session whose decision records are all there
        self._late_tried: tuple[date, datetime] | None = None  # (session, when its late decision was last tried)
        self.ca = ca
        # M38 B4 (#1908): True while the run's Custom profile (paper only) has the automatic halts off (`for_engine`)
        self.auto_halts_off: Callable[[], bool] = lambda: False
        self._skips_said: set[tuple] = set()
        self.profile_view: Callable[[DailyData], DailyData] = lambda data: data  # M38 B5 (#1909), `for_engine`
        self.daily_stop_pct: Callable[[], float | None] = lambda: None  # E8-7: the engine's daily loss cap
        self.view_key: Callable[[], object] = lambda: None  # E8-2: whose view it is (the profile and its version)
        self._ca_unread: dict[str, tuple[str, str]] = {}  # rule -> (session, why the read failed): no buys then
        self._ca_evening: date | None = None  # the decision evening whose held names the heartbeat notes cover
        self._preopen_day: date | None = None
        self._preopen_ok = False
        self.review = review  # #131: agents/preopen_daily.PreopenDesk, or None (off: nothing below changes)
        self.shadow = shadow  # #310: agents/preopen_shadow.ShadowDesk, or None. An observer: never read back
        self.note = note  # #311: agents/daily_note.NoteDesk, or None. Writes the day's plain-words report; never read
        # #375: (symbols, as_of, session) -> a `filing_flag_shadow` event body, or None (KAIBOT_FILING_FLAG=shadow).
        # A logged observer: nothing on this path reads its answer, so targets and orders are the same on or off
        self.filing_flags = filing_flags
        # M9 1.16 (#441): symbols -> Alpaca latest-quote rows, for the pre-send gate. None: no gate (research, replays)
        self.quotes = quotes
        self.presend_gate = PreSendGate()
        # #1201 (audit 4, E-5): the trade-halt feed (kaibot.ingest.trade_halts.HaltFeed: `read(now)` -> HaltStatus),
        # read at most once per pass of the send loop (`_gate_check`). None: no feed (research, replays, tests that
        # do not inject one): nothing is read and nothing changes
        self.halts = halts
        self._halt_said: set[tuple[str, str, str]] = set()  # (side, session, symbol) whose halt event was written
        self.allow_leverage = allow_leverage()  # audit 4, S-1: read (false only; true is refused, the engine stops)
        self.pass_cap = profiles.pass_cap()  # E-9 (#1194): (orders, value as a multiple of equity) per send pass
        self._window_said: set[tuple[str, str, str]] = set()  # E-2/E-9 (#1193/#1194): (rule, session, step) said
        # E-1 (#1196): the engine's beat (heartbeat + lease renewal, engine/__main__.make_beat through
        # Engine.on_progress), called from inside the send loop at most every SEND_BEAT_S; None: no beat (research)
        self.progress: Callable[[dict], None] | None = None
        self._beat_at: float | None = None
        self._recheck_open = False  # audit 8, T8-2: the last check before a send failed or differed: made again
        self._unsent_said: date | None = None  # E-11 (#1195): the session whose unsent sales were last checked
        self._withheld: dict[tuple, str] | None = None  # (rule, session, symbol, side) -> why, journalled (md_withheld)

    # ---------------------------------------------------------------- state
    @property
    def rules(self) -> list[Rule]:
        rules = list(self._rules())
        for r in rules:
            if PREREG_STOP_ATR.get(r.name.split("~", 1)[0], "unknown") is not None:
                raise ValueError(f"{r.name}: its pre-registration's protective stop is not wired on the live daily "
                                 "path")
        return rules

    def _manager(self) -> OrderManager | None:
        rid = self.account.run_id()
        if rid is None:
            return self.om  # no run: the open orders and fills are still managed
        if self.om is None or self._rid != rid:
            self._rid = rid
            self.om = OrderManager(self.broker, self.journal, self.now, run_id=rid, on_fill=self._on_fill,
                                   position=getattr(self.account, "ledger_qty", None),  # M9 1.11 (#436)
                                   gate=getattr(self.account, "trading_state", None))  # #446 step 3
            self.stops = ProtectiveStops(self.om, run=rid)
        return self.om

    def manager_for(self, rid: int) -> OrderManager:
        """M9 1.8 (#433): the order manager for the engine's flatten sales of run `rid`: this path's own manager;
        when the path has none because the run has ended and the engine restarted since, one for that run, so a
        flatten sale still in flight is looked up and its fills are booked to the run it belongs to."""
        om = self._manager()
        if om is None:
            self._rid = rid
            self.om = om = OrderManager(self.broker, self.journal, self.now, run_id=rid, on_fill=self._on_fill,
                                        position=getattr(self.account, "ledger_qty", None),  # M9 1.11 (#436)
                                        gate=getattr(self.account, "trading_state", None))  # #446 step 3
            self.stops = ProtectiveStops(om, run=rid)
        return om

    def _on_fill(self, f: Fill, r: OrderRecord) -> None:
        """The manager journalled the ledger's `fill` entry; fold the same body into the engine's ledger."""
        rid = f.run_id if f.run_id is not None else self.om.run_id  # E16-6: the run whose order filled
        body = {"run_id": rid, "coid": f.coid, "activity": f.activity, "strategy": f.strategy,
                "symbol": f.symbol, "side": f.side, "qty": f.qty, "px": f.px, "fees": f.fees, "ts": f.ts,
                "purpose": f.purpose, "session": r.session}
        self.account.book_fill({k: v for k, v in body.items() if v is not None})
        # Audit 3, W-7 (#884): the broker's own fill time (`ts`, the activity's transaction_time) and the order's
        # purpose ride along, so the dashboard's Activity shows when the broker filled it (not when it was booked) and
        # says a fail-safe stop's fill as that (kb_tape, migration 0056). Display only: the engine never reads them.
        extra = {k: v for k, v in (("ts", f.ts), ("purpose", f.purpose)) if v is not None}
        self.event("multi_day_fill", {"strategy": f.strategy, "symbol": f.symbol, "side": f.side, "qty": f.qty,
                                      "px": f.px, "coid": f.coid, **extra})

    def _entries(self, kind: str) -> list[dict]:
        return [b for _, _, _, b in self.journal.entries(kinds=(kind,))]

    def _run_entry(self, kind: str, strategy: str, field: str, value: str) -> dict | None:
        """Audit 6, E16-1 (#1530): the latest `kind` entry of `strategy` with `field == value` written by the CURRENT
        run (None: none, or no run). A record of another run (an ended run's decision, plan, review or sent mark) is
        never this run's: a new run trades only what it decided itself, as the carry and standing code read it."""
        rid = self.account.run_id()
        if rid is None:
            return None
        find = getattr(self.journal, "find", None)  # M10 1.24 (#449): by the journal's index, not a full read
        if find is not None:
            got = find(kind, strategy=strategy, run_id=rid, **{field: value})
            return got[-1] if got else None
        out = None
        for b in self._entries(kind):
            if b.get("strategy") == strategy and b.get(field) == value and b.get("run_id") == rid:
                out = b
        return out

    def decision(self, strategy: str, session: date) -> dict | None:
        """The journalled decision of this run taken after the close of `session` (None: not taken)."""
        return self._run_entry("md_decision", strategy, "session", str(session))

    def _decision_for(self, strategy: str, fill: date) -> dict | None:
        """This run's decision whose fill session is `fill` (None: none)."""
        return self._run_entry("md_decision", strategy, "fill_session", str(fill))

    def _send_entry(self, strategy: str, session: date, kind: str = "md_send") -> dict | None:
        """This run's `kind` record (md_send, md_sent, md_review, md_review_shadow) of (strategy, session)."""
        return self._run_entry(kind, strategy, "session", str(session))

    def working_symbols(self) -> set[str]:
        """Symbols with an open order of this path (not a protective stop): the engine treats them as known and
        leaves them to this path until they settle."""
        om = self.om
        return {r.symbol for r in om.working() if r.purpose != "stop"} if om is not None else set()

    def filled_orders(self, session: date | str) -> int:
        """#1140: this path's orders of `session` with a booked fill (protective stops included), for the session's
        summary (`session_end.trades`). Read from the order manager's records, which are folded from the journal, so
        a restart during the session counts them too. Reporting only: nothing decides on it."""
        om = self.om
        if om is None:
            return 0
        return sum(1 for r in list(om.orders.values()) if r.session == str(session) and r.booked > 0)

    def unbooked_shares(self) -> dict[str, float]:
        """Soak of 8 Dec 2026 (seed 797728575): per symbol, the shares finished orders of this path filled at the
        venue that the ledger has not booked yet (`OrderManager.settling`: the order's status showed the fill, its
        account activity has not come), signed: a buy's shares are the venue's already (+), a sale's are gone (-).
        The drift check counts them on the engine's side, so its own fill whose activity lags is not drift."""
        om = self.om
        out: dict[str, float] = {}
        for r in list(om.settling.values()) if om is not None else ():
            q = r.cum - max(r.booked, r.waived)
            if q > 1e-9:
                out[r.symbol] = out.get(r.symbol, 0.0) + (q if r.side == "buy" else -q)
        return out

    def own_order_ids(self) -> set[str]:
        """The venue ids of every order this path's order manager placed or adopted (a fail-safe stop it took
        over included): never an unknown order to the account guard (`Engine.check_account`)."""
        om = self.om
        return set(om.by_id) if om is not None else set()

    def _retry_gone(self) -> None:
        """Soak of 13 Dec 2026: `cancel_symbol` again for each removed stock whose fail-safe stops could not be
        adopted (open orders unreadable at the merger)."""
        for sym, why in list(self._gone_retry.items()):
            self.cancel_symbol(sym, why)

    def _adopt_gone(self, symbol: str) -> list[str] | None:
        """Soak of 13 Dec 2026 (seed 626475047): every resting fail-safe stop of this path's rules in `symbol`, a
        stock no sleeve holds any more, adopted into the order manager so it can be cancelled. None when the open
        orders cannot be read."""
        if self.stops is None:
            return []
        keys = {(r.name, symbol) for r in self.rules}
        return self.stops.adopt(keys, str(self.now().astimezone(NY).date()), only={symbol}) if keys else []

    def cancel_symbol(self, symbol: str, why: str) -> list[str]:
        """Soak of 30 Nov 2026 (seed 797022191): the stock is gone from the venue (a cash merger booked), so every
        working order of this path in it is cancelled, a protective or adopted fail-safe stop included: it
        protects nothing, and left resting it made the account guard stop every buy for good. A cancel the venue
        does not confirm is asked again by the order manager's poll (with its backoff, #491). One
        `multi_day_canceled` event when something was cancelled.
        Nightly soak of 13 Dec 2026 (run 49135274574, seed 626475047): a fail-safe stop placed while the engine was
        only paused (no start-up, so no start-up adoption) and not yet adopted by a send rested on in the removed
        stock. Such a stop of one of this path's rules is adopted here first (the sleeve is already gone, so it is
        matched by the rule's name and this symbol alone) and then cancelled with the rest. When the open orders
        cannot be read, the symbol is asked again at the next sync (`_gone_retry`)."""
        om = self.om
        if om is None:
            return []
        self._gone_retry.pop(symbol, None)
        if self._adopt_gone(symbol) is None:
            self._gone_retry[symbol] = why
        out = []
        for r in om.working(symbol=symbol):
            if r.state is St.PENDING_CANCEL:
                continue
            try:
                om.cancel(r.coid)
            except OrderBlocked:  # not confirmed yet: no venue id to cancel; the poll resolves it first
                continue
            out.append(r.coid)
        if out:
            self.event("multi_day_canceled", {"coids": out, "sides": sorted({om.orders[c].side for c in out}),
                                              "symbol": symbol, "why": why})
        return out

    # ---------------------------------------------------------------- steps
    # ---------------------------------------------------------------- retirement (Product call on #207)
    def _store_state(self, rule: str, fresh: bool = False) -> dict | None:
        """The latest retirement or re-enabling of `rule` in the store's halt rows (kinds multi_day_retired /
        multi_day_reenabled, highest id last), or None. A second record: the journal is the engine's state, but a
        new journal (a new machine, a lost file) must not bring a retired rule back. Read at start-up (and after
        this engine writes one), never per tick."""
        if self.store is None:
            return None
        if not fresh and rule in self._store_cache:
            return self._store_cache[rule]
        try:
            rows = [r for k in ("multi_day_retired", "multi_day_reenabled")
                    for r in self.store.select("halt", {"kind": f"eq.{k}"}) or []]
        except Exception:
            log.exception("halt rows unreadable (retirement check); the journal decides")
            return None
        rows = [r for r in rows if f"rule={rule};" in str(r.get("reason") or "")]
        self._store_cache[rule] = max(rows, key=lambda r: int(r.get("id") or 0)) if rows else None
        return self._store_cache[rule]

    def retirement(self, rule: str) -> dict | None:
        """The rule's retirement in force, or None. Retired when the journal's latest record says so, or the store's
        does (fail closed: either record keeps it retired)."""
        last = None
        for _, _, kind, b in self.journal.entries(kinds=RETIRE_KINDS):
            if b.get("rule") == rule:
                last = (kind, b)
        if last is not None and last[0] == "md_retired":
            return last[1]
        st = self._store_state(rule)
        if st is not None and st.get("kind") == "multi_day_retired":
            if last is not None and int(last[1].get("store_id") or -1) > int(st.get("id") or 0):
                return None  # re-enabled after that row (journalled with the id of its own re-enabling row)
            reason = str(st.get("reason") or "")
            rid = next((x.strip()[3:] for x in reason.split(";") if x.strip().startswith("id=")), None)
            return {"rule": rule, "session": st.get("session"), "drawdown_pct": None, "source": "store",
                    "reason": reason, "retirement_id": rid or st.get("session")}
        return None

    def retire(self, rule: str, *, run_id, session: str | None, drawdown_pct: float, end_pct: float, peak: float,
               equity: float) -> dict:
        """Record the retirement durably: the journal (`md_retired`) and a `multi_day_retired` halt row."""
        # #211: each retirement has its own id (the session and a random part), the only key a re-enable accepts, so
        # a re-enable is single-use: a later retirement, even on the same date, needs its own
        ident = f"{session}.{secrets.token_hex(3)}"
        body = {"rule": rule, "run_id": run_id, "session": session, "retirement_id": ident,
                "drawdown_pct": round(drawdown_pct, 3), "end_pct": end_pct, "peak": round(peak, 2),
                "equity": round(equity, 2), "ts": self.now().isoformat()}
        self.journal.append("md_retired", body)
        if self.store is not None:
            try:
                self.store.insert("halt", {"run_id": run_id, "kind": "multi_day_retired", "session": session,
                                           "reason": f"rule={rule}; id={ident}; {retired_note(body)}"},
                                  returning=False)
                self._store_state(rule, fresh=True)
            except Exception:
                log.exception("retirement halt row not written (the journal holds it)")
        self.event("multi_day_retired", {**body, "note": retired_note(body), "reenable": reenable_value(body)})
        return body

    def _apply_reenable(self) -> None:
        """KAIBOT_REENABLE=<rule>:<retirement id>, read once at start-up: re-enables exactly that retirement
        (journalled `md_reenabled`, a `multi_day_reenabled` halt row, an event). The id is the retirement's own
        (`retirement_id`, shown on the heartbeat): anything else is refused with an event and changes nothing, so a
        value left in the .env can never re-enable a later retirement, not even one on the same date (#211)."""
        raw, self.reenable = (self.reenable or "").strip(), None
        if not raw:
            return
        rule, _, token = raw.partition(":")
        cur = self.retirement(rule)
        ident = None if cur is None else str(cur.get("retirement_id") or cur.get("session"))
        if cur is None or not token or token != ident:
            why = ("not retired" if cur is None else
                   f"the value must name this retirement: {reenable_value(cur)}")
            log.warning("%s=%s ignored: %s", REENABLE_FLAG, raw, why)
            self.event("multi_day_reenable_refused", {"value": raw[:80], "why": why})
            return
        store_id = None
        if self.store is not None:
            try:
                self.store.insert("halt", {"run_id": self.account.run_id(), "kind": "multi_day_reenabled",
                                           "session": str(self.now().astimezone(NY).date()),
                                           "reason": f"rule={rule}; re-enabled by the stakeholder ({REENABLE_FLAG})"},
                                  returning=False)
                st = self._store_state(rule, fresh=True)
                store_id = st.get("id") if st is not None else None
            except Exception:
                log.exception("re-enabling halt row not written")
        body = {"rule": rule, "retired_session": cur.get("session"), "retirement_id": ident, "by": REENABLE_FLAG,
                "value": raw[:80], "store_id": store_id,
                "ts": self.now().isoformat()}
        self.journal.append("md_reenabled", body)
        log.warning("%s re-enabled by %s=%s", rule, REENABLE_FLAG, raw)
        self.event("multi_day_reenabled", body)

    def active(self) -> list[Rule]:
        """The enabled rules that are not retired."""
        return [r for r in self.rules if self.retirement(r.name) is None]

    def say_retired(self, session: date) -> None:
        """Audit 8, E8-3: at a session's start, one `multi_day_no_decision` per retired rule of this run. `active` drops
        such a rule, so a run started on it sat in cash without a word. Not in the run whose own book ended."""
        if self.account.run_id() is None or self.account.book_ended():
            return
        for r in self.rules:
            ret = self.retirement(r.name)
            if ret is not None:
                self.event("multi_day_no_decision", {
                    "strategy": r.name, "session": str(session), "reenable": reenable_value(ret),
                    "note": f"this run buys nothing: {retired_note(ret)}; a new run does not switch it on again"[:240]})

    def startup(self) -> None:
        """Before any decision: the manager recovers its orders from the venue (unconfirmed ones by client id), the
        fail-safe stops of the sleeves are adopted, the fills since the last start are booked. Retirements are read
        from the store and KAIBOT_REENABLE is applied (once), with or without a run."""
        for r in self.rules:
            self._store_state(r.name, fresh=True)
        self._apply_reenable()
        self._not_tradable_at_start()
        om = self._manager()
        if om is None:
            return
        sleeves = {(r.name, s): q for r in self.rules for s, (q, _) in self.account.held(r.name).items()}
        today = str(self.now().astimezone(NY).date())
        self.stops.startup(sleeves, today)
        self._adopt_booked_at_start(om, sleeves, today)
        self._book_failsafe_closes(om)  # #1420 (seed 765383800): a fail-safe's sale made while the engine was down
        self._read_shorting()
        self._report_unfilled(om)  # #333: an expiry the last run saw but did not report (or from before #333)
        self._prune()
        self._cancel_due()  # a halt or a full flatten journalled before the restart still holds today

    def _adopt_booked_at_start(self, om: OrderManager, before: Mapping, today: str) -> list[str]:
        """Soak of 30 Nov 2026 (seeds 797023025, 797022191): a buy that filled while the engine was down is a sleeve
        only once the start-up's sync has booked it, so `ProtectiveStops.startup` (adopt, then sync) did not adopt
        the watchdog's stop on it. Adopted now, for the sleeves the sync added: the manager knows the stop from the
        start (it can fill at the next open after a split, or rest in a stock a cash merger removes), and a fill
        of it is booked. Returns what was adopted."""
        after = {(r.name, s): q for r in self.rules for s, (q, _) in self.account.held(r.name).items()}
        new = {k[1] for k in after if k not in before}
        done = (self.stops.adopt(after, today, only=new) or []) if new else []
        if done:
            om.sync()
        return done

    # ---------------------------------------------------------------- audit 3, E-1: members not tradable yet
    def _not_tradable_at_start(self) -> None:
        """One `multi_day_not_tradable` event at the path's start when the live loader will hold index members back
        (`StoreLoader.not_tradable`: their store key is not a ticker). A loader without that question (tests,
        replays) says nothing. Never raises: the start must not depend on a report."""
        ask = getattr(self.load, "not_tradable", None)
        if ask is None:
            return
        try:
            got = ask(today=self.now().astimezone(NY).date())  # D4-7: the session date, not the machine's
            if got and (got.get("not_mapped") or got.get("no_sector")):
                self._say_not_tradable({"at": "start", "members": got.get("members")}, got.get("not_mapped") or [],
                                       no_sector=got.get("no_sector") or ())
        except Exception as e:  # the decision's own load says why, loudly (`multi_day_waiting`)
            log.warning("E-1: the members not tradable yet could not be counted or said at the start (%s: %s)",
                        type(e).__name__, str(e)[:160])

    def _say_not_tradable(self, head: dict, not_mapped: Sequence[str], no_bar: Sequence[str] = (),
                          no_sector: Sequence[str] = ()) -> None:
        if not not_mapped and no_sector:  # #849: on the wide view, only members without a sector are held back
            n = len(no_sector)
            log.warning("#849: %d index member%s not tradable: %s (%s%s). Add %s to ingest/sp500/sectors.csv", n,
                        "" if n == 1 else "s", NO_SECTOR, ", ".join(no_sector[:8]), ", ..." if n > 8 else "",
                        "it" if n == 1 else "them")
            self.event("multi_day_not_tradable", {
                **head, "not_tradable": n, "why": NO_SECTOR, "symbols": list(no_sector[:NOT_TRADABLE_SHOWN]),
                **({"no_bar": list(no_bar[:NOT_TRADABLE_SHOWN])} if no_bar else {}),
                "text": f"{n} member{'' if n == 1 else 's'} not tradable: {NO_SECTOR}",
                "action": "add the company's sector to src/kaibot/ingest/sp500/sectors.csv (a release step, "
                          "docs/ops/pit_universe.md); until then it is left out of the ranking and not bought"})
            return
        n = len(not_mapped)
        log.warning("E-1: %d index member%s not tradable yet: %s (%s%s). They are never ranked or bought until "
                    "their keys are mapped to tickers", n, "" if n == 1 else "s", KEY_NOT_MAPPED,
                    ", ".join(not_mapped[:8]), ", ..." if n > 8 else "")
        self.event("multi_day_not_tradable", {
            **head, "not_tradable": n, "why": KEY_NOT_MAPPED, "symbols": list(not_mapped[:NOT_TRADABLE_SHOWN]),
            **({"no_bar": list(no_bar[:NOT_TRADABLE_SHOWN])} if no_bar else {}),
            **({"no_sector": list(no_sector[:NOT_TRADABLE_SHOWN])} if no_sector else {}),
            "text": f"{n} member{'' if n == 1 else 's'} not tradable yet: {KEY_NOT_MAPPED}",
            "action": "nothing to do: these index members are left out of the ranking and are not bought until "
                      "the live path names them by their tickers (the widening of the live universe)"})

    def sync(self, force: bool = False) -> None:
        """Book the venue's fills of this path's orders (each once, by activity id) and poll its open orders. Only
        while it has open orders (or, every POLL_EVERY, while an order called lost is under watch: #535); before
        the closing auction (15:59 ET) at most every POLL_EVERY (a `cls` order does not change until the
        auction), from then on at every call.
        """
        self._shadow_collect()  # #310: an observer's finished records (never read back by this path)
        self._sync(force)
        try:  # E36-2 (#1539): a fail-safe stop on a rule without stops goes as soon as the engine ticks again
            self._release_failsafe_stops()
        except Exception:
            log.exception("E36-2: the fail-safe stop release failed (tried again in a minute)")
        try:  # E-11 (#1195): also after the close, when the engine was down for the whole window (never raises)
            self._unsent_sales(self.now().astimezone(NY).date())
        except Exception:
            log.exception("E-11: the unsent-sales check failed")
        try:  # audit 8, T8-2: likewise the buys that waited for a clean reconciliation to the window's end
            self._unchecked_buys(self.now().astimezone(NY).date())
        except Exception:
            log.exception("T8-2: the check for buys that waited failed")
        # #311: the day's plain-words report, from 16:10 ET, after this tick's fills are booked (also after the early
        # returns). Not after a failed sync: its facts could miss fills, and a note is written once (never read back
        # by this path; never raises). A sync that keeps failing leaves the note to the engine's stop (note_final).
        self._note_step()

    @staticmethod
    def _due_before_auction(om, settle: bool) -> bool:
        """Whether `_sync` reads the venue now although the closing auction is not reached and POLL_EVERY has not
        passed. Looked up at every call: an unconfirmed order, or any order that can fill before the closing auction
        (a protective or fail-safe stop): its fill must be in the ledger before the next drift check. And (soak 3 Dec,
        #822, seed 797259961) `settle`, a finished order whose fill is not booked: read every SETTLE_EVERY, not every
        POLL_EVERY. Held to 15 min here, a buy found filled by Flatten and stop's cancel at 15:52 was booked only at
        15:59, and its sale missed the close: the flatten waited for the next session."""
        return settle or any(r.state in UNCONFIRMED or r.tif != "cls" for r in om.live.values())

    def _sync(self, force: bool) -> None:
        om = self._manager()
        if om is None:
            return
        watch = not om.live and om.watching()  # #535: a fill of an order called lost is looked for, every POLL_EVERY
        now = self.now()
        # audit 3 (#822, #831): an order that finished at the venue (filled) while no order of this path is open any
        # more, its fill not booked yet: the activities are read again every SETTLE_EVERY for the rest of its day.
        # A cancel's own poll (a "Flatten and stop" right after the 15:50 send) can see an order filled before any
        # sync has read its fill; without this read the fills waited for the next session, and so did the flatten
        from kaibot.engine.orders import _day_over

        settle = not om.live and any(not _day_over(r, now) for r in list(om.settling.values()))
        if not (om.live or force or watch or settle):
            if getattr(om, "foreign", None):  # #1420: a fail-safe sale waiting for its shares; no venue read
                self._book_failsafe_closes(om)
            return
        if (watch or settle) and not force and self._synced is not None \
                and now - self._synced < (SETTLE_EVERY if settle else POLL_EVERY):
            return
        if not (force or LiveDaily._due_before_auction(om, settle)) and now.astimezone(NY).time() < AUCTION \
                and self._synced is not None and now - self._synced < POLL_EVERY:
            return
        self._synced = now
        om.sync()
        self._report_unfilled(om)
        self._report_refused(om)
        self._adopt_filled_stops(om)
        self._retry_gone()  # soak 13 Dec: a merger's fail-safe stop not adopted yet
        self._book_failsafe_closes(om)
        self._prune()
        self._cancel_due()  # an order that was unconfirmed when the halt came is cancelled once it is confirmed

    def _before_send(self, rule: str, session: date, targets: Sequence[Target],
                     held: Mapping[tuple[str, str], float]) -> None:
        """Follow-up of #333: just before the first orders of (rule, session) go out, the account (the engine) is
        given each planned buy at its target shares, so today's ledger_position rows carry them before the venue
        can fill anything: a fill that lands after the engine died is then multi-day shares to the dead-man, not
        intraday shares it sells. Written again only when a pass plans a buy, or more shares of one, that the
        fail-safes were not given yet in (rule, session) (#1590 E16-7: a buy left out of the first pass was never
        given); a restart writes them again (idempotent).
        A failure is an event, and the orders still go out (the fail-safes then sell such a fill: a round trip,
        never an unprotected position)."""
        planned = {t.symbol: int(t.shares) for t in targets
                   if t.shares > float(held.get((rule, t.symbol), 0.0)) + 1e-9}
        hook = getattr(self.account, "before_send", None)
        given = self._presend.get((rule, str(session)), {})
        if not planned or hook is None or all(q <= given.get(s, 0) for s, q in planned.items()):
            return
        try:
            hook(rule, session, planned)
            self._presend[(rule, str(session))] = {s: max(q, given.get(s, 0))
                                                   for s, q in {**given, **planned}.items()}
        except Exception as e:
            log.exception("planned buys not written for the fail-safes")
            self.event("multi_day_error", {"step": "before_send", "strategy": rule,
                                           "error": f"{type(e).__name__}: {e}"[:200]})

    def _report_unfilled(self, om: OrderManager) -> None:
        """Issue #333, question 4: an order of this path (not a protective stop) the venue let expire with shares
        left is journalled once by client id (`md_unfilled`) and reported as `multi_day_unfilled`, once its fills
        are booked (the venue's filled quantity is in the ledger). Nothing is sent again for it here."""
        if self._unfilled is None:
            self._unfilled = {str(b.get("coid")) for b in self._entries("md_unfilled")}
        for r in om.orders.values():
            if r.purpose == "stop" or r.state is not St.EXPIRED or r.coid in self._unfilled:
                continue
            if r.booked + 1e-9 < r.cum or r.booked + 1e-9 >= r.qty:
                continue  # a fill still to book, or nothing left
            body = {"run_id": om.run_id, "strategy": r.strategy, "symbol": r.symbol, "side": r.side,
                    "qty": float(r.qty), "filled": float(r.booked), "left": float(r.qty - r.booked), "coid": r.coid,
                    "session": r.session, "status": str(r.state), "purpose": r.purpose, "type": r.type,
                    "tif": r.tif}
            self.journal.append("md_unfilled", body)
            self._unfilled.add(r.coid)
            self.event("multi_day_unfilled", {k: v for k, v in body.items() if k != "run_id"})

    # ---------------------------------------------------------------- halts and full flattens (QA-Ops, #207 review)
    def cancel_working(self, sides: Sequence[str], reason: str) -> list[str]:
        """The engine halts entries (`daily_stop`: sides ("buy",)) or flattens everything (run drawdown, new run,
        "Flatten and stop": ("buy", "sell")): this path's working closing-auction orders are cancelled, so a resting
        `cls` buy does not open a position after the halt, and a resting `cls` sale does not sell the shares the
        flatten sells at market again (that would be a short) or hold them so the flatten cannot sell them. The
        instruction is journalled (`md_cancel`, per run and New York day), so it survives a restart, and an order
        still unconfirmed now is cancelled at the next sync. Protective stops are not touched."""
        om = self._manager()
        if om is None:
            return []
        day = str(self.now().astimezone(NY).date())
        had = {s for b in self._entries("md_cancel") if b.get("run_id") == om.run_id and b.get("day") == day
               for s in b.get("sides") or ()}
        if not set(sides) <= had:  # M9 1.2: a pending "Flatten and stop" flattens on every loop pass: journalled once
            self.journal.append("md_cancel", {"run_id": om.run_id, "day": day, "sides": sorted(set(sides)),
                                              "reason": reason})
        return self._cancel_due()

    def _cancel_sides(self) -> set[str]:
        om, day = self.om, str(self.now().astimezone(NY).date())
        out: set[str] = set()
        for b in self._entries("md_cancel"):
            if om is not None and b.get("run_id") == om.run_id and b.get("day") == day:
                out |= set(b.get("sides") or ())
        if self.account.run_id() is None:  # the run has ended: nothing new may be bought for it
            out.add("buy")
        return out

    def _cancel_due(self) -> list[str]:
        om = self.om
        if om is None or not om.live:
            return []
        sides = self._cancel_sides()
        out = []
        for r in om.working():
            # a protective stop is not this path's; nor is the engine's own flatten sale (M9 1.8, #433): the flatten
            # that asked for this cancel sends it
            if r.purpose in ("stop", "flatten") or r.side not in sides or r.state is St.PENDING_CANCEL:
                continue
            try:
                om.cancel(r.coid)
            except OrderBlocked:  # the venue has not confirmed it yet: the next sync cancels it
                continue
            out.append(r.coid)
        if out:
            self.event("multi_day_canceled", {"coids": out, "sides": sorted(sides)})
        return out

    def _report_refused(self, om: OrderManager) -> None:
        """#545: one `multi_day_error` event (step `broker_payload`) per broker payload the order manager refused
        (broker/payloads.py): never booked, and a refused fill stays in `foreign`, so the reconciliation's
        `foreign_fill` difference blocks buys in its symbol until the owner accepts it."""
        said = getattr(self, "_refused_said", None)
        if said is None:
            said = self._refused_said = set()
        for key, why in sorted(om.invalid.items()):
            if (key, why) in said:
                continue
            said.add((key, why))
            self.event("multi_day_error", {"step": "broker_payload", "error": why, "refused": om.invalid_count,
                                           "action": "not booked; buys in the symbol wait for the reconciliation"})

    def _book_failsafe_closes(self, om: OrderManager) -> list[str]:
        """Audit 2, 5.13 (#693, #529's watchdog half): a sale the watchdog made (its close record, CLOSES_FILE, names
        the venue order) is booked against the shares it sold, instead of staying a fill on an unknown order that
        only the owner can accept. The watchdog closes a position the books do not show as multi-day: with a buy
        whose activity came late, shares the ledger books only after the close (#529), so the sale waits in
        `foreign` until the ledger holds at least its shares in the stock, and is then booked to those sleeves
        (`OrderManager.book_failsafe_sale`; the smallest sleeve names first, by rule). A sale larger than what the
        ledger holds is never booked here (it would book a short): it waits, and after FOREIGN_MAX_AGE it is the
        owner's, as before. One `watchdog_close_booked` warning per sale. Returns the activity ids booked.
        Audit 3 E-7 (#855): every fail-safe sale, by one shared record: the close record (the watchdog's closes and
        partial sales), or else the sale's own fail-safe id (kbdm-intraday-<symbol>-<session>-x.g<n>, #585), which
        the watchdog's partial sales and the database dead-man's sales carry; the venue is asked for a foreign
        sale's client id once per order (`_failsafe_sale_id`). The event says who sold (`by`: watchdog, or failsafe
        for a sale known by its id only). A booking a kill cut short between two sleeves is completed first
        (`OrderManager.finish_failsafe_sales`)."""
        out = []
        for b in om.finish_failsafe_sales():
            self.account.book_fill(b)
            log.warning("fail-safe sale %s of %s: sleeve %s booked after a restart", b.get("activity"),
                        b.get("symbol"), b.get("strategy"))
        if not om.foreign:
            return out
        closes = self._watchdog_closes()
        holders = getattr(self.account, "holders", None)
        for aid, a in sorted(om.foreign.items()):
            oid, sym = str(a.get("order_id")), str(a.get("symbol"))
            if a.get(payloads.INVALID) or str(a.get("side")) != "sell":
                continue
            rec = closes.get(oid)
            if rec is not None and rec.get("symbol") == sym:
                by, coid = "watchdog", rec.get("client_order_id")
            else:
                coid = self._failsafe_sale_id(oid, sym)
                if coid is None:
                    continue  # not a fail-safe's sale (or not known yet): the owner's, as before
                by = "failsafe"  # the id names no sender: the dead-man, or the watchdog (answer lost)
            have = holders(sym) if holders is not None else []
            want = float(a.get("qty") or 0)
            t = datetime.fromisoformat(str(a.get("transaction_time") or self.now().isoformat()).replace("Z", "+00:00"))
            session = str((t if t.tzinfo else t.replace(tzinfo=UTC)).astimezone(NY).date())
            adopt = getattr(self.account, "adopt_sold_spin_off", None)
            if want > 1e-9 and not have and adopt is not None:
                # soak of 5 Dec 2026 (seed 797469145): the new shares of a spin-off never adopted, sold by the
                # fail-safe: adopted from the sale and Alpaca's record, so the sale is booked to them
                px = a.get("price")
                if adopt(sym, want, float(px) if px not in (None, "") else None, session):
                    have = holders(sym)
            if want <= 1e-9 or sum(q for _, q in have) + 1e-9 < want:
                continue  # the shares are not (yet) in the ledger: read again at the next check
            parts, left = [], want
            for strategy, q in sorted(have):
                take = min(float(q), left)
                if take > 1e-9:
                    parts.append((strategy, take))
                    left -= take
            bodies = om.book_failsafe_sale(aid, parts, session=session, by=by, client_order_id=coid,
                                           reason="watchdog close" if by == "watchdog" else "fail-safe sale")
            for b in bodies:
                self.account.book_fill(b)
            if bodies:
                out.append(aid)
                log.warning("%s sale of %s (%g shares, order %s) booked to %s", by, sym, want, oid,
                            [f"{st}:{q:g}" for st, q in parts])
                # W-7 (#884): the broker's fill time and fee too, for Activity's "Buys & sells" (kb_tape, 0056)
                when = {"ts": str(a["transaction_time"])} if a.get("transaction_time") else {}
                self.event("watchdog_close_booked", {"symbol": sym, "qty": want, "px": float(a["price"]),
                                                     "order_id": oid, "activity": aid, "by": by,
                                                     **({"client_order_id": coid} if coid else {}),
                                                     "sleeves": {st: q for st, q in parts},
                                                     "fees": float(a.get("fees") or 0.0), **when})
        return out

    def _adopt_filled_stops(self, om: OrderManager) -> list[str]:
        """Soak of 30 Nov 2026 (seed 797023025): a fail-safe stop (`kbdm-...-dmstop.g<n>`) that FILLED while this
        process was running is adopted at the next read of the fills, and its fill booked to its sleeve, instead of
        staying a fill on an unknown order until the next send. Such a stop was placed while the engine was down
        and not adopted at the start (`startup` adopts the sleeves the ledger held then); a split made it fill at
        the open. Its `foreign_fill` and the share difference it made stopped every buy for two sessions, and at
        the send the adoption came in the same pass as the buy, which the last check (15 minutes old) still held
        back to the window's end. The venue is asked for each such order once (`_failsafe_stops`; a failed read is
        not kept: asked again at the next read); nothing is adopted for a stock no sleeve holds (the owner's).
        Returns what was adopted."""
        if self.stops is None or not om.foreign:
            return []
        sleeves = {(r.name, s): q for r in self.rules for s, (q, _) in self.account.held(r.name).items()}
        held = {s for _, s in sleeves}
        todo: set[str] = set()
        for a in list(om.foreign.values()):
            oid, sym = str(a.get("order_id") or ""), str(a.get("symbol") or "")
            if a.get(payloads.INVALID) or a.get("side") != "sell" or not oid or oid in om.by_id or sym not in held:
                continue
            if oid not in self._failsafe_stops:
                try:
                    o = self.broker.order(oid)
                except Exception as e:
                    log.warning("order %s (a sale of %s on an unknown order) not read: %s", oid, sym, e)
                    continue
                m = failsafe.FAILSAFE_COID.match(str((o or {}).get("client_order_id") or "")) \
                    if isinstance(o, dict) else None
                self._failsafe_stops[oid] = bool(m and o.get("type") in ("stop", "stop_limit")
                                                 and str(o.get("symbol")) == sym)
            if self._failsafe_stops[oid]:
                todo.add(sym)
        if not todo:
            return []
        done = self.stops.adopt(sleeves, str(self.now().astimezone(NY).date()), only=todo) or []
        if done:
            om.read_fills()  # the adopted stop's fill is booked to its sleeve now
            log.warning("fail-safe stops that filled while the engine ran adopted: %s", done)
        return done

    def _failsafe_sale_id(self, order_id: str, symbol: str) -> str | None:
        """Audit 3 E-7 (#855): the fail-safe sale id (failsafe.is_failsafe_sale) of the venue order `order_id`, or
        None. A FILL activity carries no client id, so the venue is asked, once per order: the answer is kept for
        the life of the process (an order's client id never changes). A failed read is not kept (asked again at the
        next check); nothing is booked on it."""
        cache = self._failsafe_ids
        if order_id in cache:
            return cache[order_id]
        try:
            o = self.broker.order(order_id)
        except Exception as e:
            log.warning("order %s (a sale of %s on an unknown order) not read: %s", order_id, symbol, e)
            return None
        coid = str((o or {}).get("client_order_id") or "") if isinstance(o, dict) else ""
        cache[order_id] = coid if failsafe.is_failsafe_sale(coid, symbol) and str(o.get("symbol")) == symbol \
            else None
        return cache[order_id]

    def _watchdog_closes(self) -> dict[str, dict]:
        """Audit 2, 5.13 (#693): the watchdog's position closes (its local record, next to the journal file). An
        in-memory journal (tests, research) has no such file."""
        path = str(getattr(self.journal, "path", "") or "")
        if not path or path == ":memory:":
            return {}
        return failsafe.watchdog_closes(Path(path).parent / failsafe.CLOSES_FILE)

    def _prune(self) -> None:
        """The account's FILL activities include the intraday engine's own fills, which this manager does not know
        (`foreign`). The manager reads activities again from the oldest unattributed one, so they are dropped here:
        fills of orders the engine knows, and anything older than FOREIGN_MAX_AGE (a fail-safe stop's fill is
        adopted at start-up or at the read of the fills after it, long before)."""
        om = self.om
        if om is None:
            return
        known = self.known_order_ids()
        cut = self.now() - FOREIGN_MAX_AGE
        accepted = None
        for aid, a in list(om.foreign.items()):
            if a.get(payloads.INVALID):  # #545: a refused fill stays until the owner accepts the difference
                if accepted is None:  # QA-Ops on #545: then it goes (else it pins every later read's window)
                    accepted = accepted_foreign(self.journal)
                if aid in accepted:
                    om.foreign.pop(aid, None)
                continue
            ts = a.get("transaction_time")
            old = False
            if ts:
                t = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
                old = t < cut
            if str(a.get("order_id")) in known or old:
                om.foreign.pop(aid, None)

    def recon_view(self):
        """M9 1.13 (#438, audit D2): what `reconcile.compare` reads of the order manager (`foreign`, `orders`), for
        the live reconciliation. The account's fills are read first, also when this path has no open order (a
        fill on an unknown order must not wait for the next order of ours), and the engine's own fills are
        dropped (`_prune`). Fills from before the first look on this journal are not judged: at the release that
        switched the checks on, and on a new journal after a takeover, the account's recent activities hold fills
        of orders this journal never saw (`recon_fills_since`, journalled once). None without a run. A failed
        read of the activities raises: the reconciliation then counts as a failed read, as for the positions."""
        om = self._manager()
        if om is None:
            return None
        if self._fills_since is None:
            got = self.journal.entries(kinds=("recon_fills_since",))
            if not got:
                self.journal.append("recon_fills_since", {"ts": self.now().isoformat()})
                got = self.journal.entries(kinds=("recon_fills_since",))
            self._fills_since = datetime.fromisoformat(got[0][3]["ts"])
        n = len(om.errors)
        om.read_fills()
        if len(om.errors) > n:  # the activities were not read: the check cannot say "no such fill" (fail closed)
            raise RuntimeError(f"fill activities not read ({om.errors[-1][1]})")
        self._report_refused(om)
        self._adopt_filled_stops(om)  # soak 30 Nov: a fail-safe stop that filled while this process ran
        self._book_failsafe_closes(om)  # #855: also when this path has no open order (its sync then reads nothing)
        self._prune()

        def judged(a: dict) -> bool:
            ts = a.get("transaction_time")
            if not ts:
                return True
            t = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
            return (t if t.tzinfo else t.replace(tzinfo=UTC)) >= self._fills_since

        return _ReconView({aid: a for aid, a in om.foreign.items() if judged(a)}, om.orders)

    def after_close(self, closed: date, late: bool = False, only: set[str] | None = None) -> list[str]:
        """After the close of session `closed`: the decision step (`_decide`), rule by rule. Returns the rules
        decided now. Audit 3, E-2: a rule whose step raises never stops the rules after it. It has no record then, so
        the step is taken again at the next tick (and during the fill session, by `catch_up`), and its real reason
        is said (`_decision_failed`: the heartbeat and one `multi_day_error` event)."""
        done: list[str] = []
        for r in self.active():
            if only is not None and r.name not in only:
                continue
            try:
                done += self._decide(closed, late, {r.name})
            except Exception as e:
                if isinstance(e, JournalCorrupt) or getattr(self.journal, "damage", None) is not None:
                    raise  # #551: a damaged journal stops the engine's pass at this step, at once (never a note)
                self._decision_failed(r.name, closed, e)
        return done

    def _decide(self, closed: date, late: bool = False, only: set[str] | None = None) -> list[str]:
        """After the close of session `closed`: each rule that has not decided for it decides once the daily view of
        that evening is available, and the target list is journalled (`md_decision`). Returns the rules decided now.
        `late` (M9 1.3, `catch_up`): the same step taken during the next session; the record says so. `only`
        (audit 2, 5.11): these rules alone (a decision day further back that they missed)."""
        mark = {"late": True} if late else {}
        rid = self.account.run_id()
        if rid is None or self.account.book_ended():
            return []
        for k in [k for k in self._late if k < str(closed)]:  # an older session's alert ends with a newer session
            self._late.pop(k)
        done = []
        for r in self.active():
            if (only is not None and r.name not in only) or self.decision(r.name, closed) is not None:
                continue
            now = self.now()
            fill = self.next_session(closed)
            day = getattr(r.strategy, "decision_day", None)
            rests = day is not None and not day(closed, fill)
            if rests and not has_price_exits(r.strategy):  # not its decision day: no target list, no data needed
                self.journal.append("md_decision", {"run_id": rid, "strategy": r.name, "session": str(closed),
                                                    "fill_session": str(fill), "decided_at": now.isoformat(),
                                                    "target": None, "note": "not a decision day", **mark})
                self._waiting.pop(r.name, None)
                done.append(r.name)
                continue
            try:
                data = self._view(closed, now, decide=True)
            except DataNotReady as e:
                if isinstance(e, StoreFailedCheck):
                    self._failed_check.add(r.name)
                else:
                    self._failed_check.discard(r.name)
                if self._waiting.get(r.name) != str(e):
                    self._waiting[r.name] = str(e)
                    self.event("multi_day_waiting", {"strategy": r.name, "session": str(closed), "why": str(e)[:200]})
                self._late_check(closed, r.name, str(e), held=isinstance(e, StoreHeld))
                continue
            held = all_held = {s: q for s, (q, _) in self.account.held(r.name).items()}
            # #1523 (audit 6, D6-2): a held stock that failed the check tonight is kept exactly as it is (never through
            # the "not in the view" path, which would sell it; never resized on prices that failed) and the rule
            # decides the rest. It used to hold the whole rule's decision (no sale or buy of any name) for up to 5
            # sessions, so a held stock's real fall of a split's size cost the week's rebalance
            kept_as_is = {s: data.dropped[s] for s in sorted(set(data.dropped) & set(held))}
            if kept_as_is:
                self.event("multi_day_held_kept", {"strategy": r.name, "session": str(closed),
                                                   "kept": {s: w[:200] for s, w in kept_as_is.items()}})
                held = {s: q for s, q in held.items() if s not in kept_as_is}
            # Audit 3, E-2: the rule judges the held names the view has a column for (`held`, from here on). A held
            # name without one (a ticker change the ledger adopted, a spin-off's shares not sold yet, a key that
            # left the store) is not the rule's to look up: it raised KeyError there and stopped every decision of
            # the rule. It is a sale of this decision with its own reason (`outside`), as the pre-registrations
            # have it (a holding outside the ranked universe is sold; a spin-off's shares are sold whatever the
            # rule decides). `holdings`: every held name, as the record and the event keep them
            holdings = all_held
            outside = self._outside_view(r.name, held, data)
            held = {s: q for s, q in held.items() if s not in outside}
            self._waiting.pop(r.name, None)
            self._late_done(closed, r.name)
            self._failed_check.discard(r.name)
            if data.dropped:
                left = sorted(s for s in data.dropped if s not in kept_as_is)
                text = "; ".join([*(["kept " + ", ".join(kept_as_is) + " as held"] if kept_as_is else []),
                                  *(["decided without " + ", ".join(left)] if left else [])])
                text += ": daily prices failed the check (" + "; ".join(data.dropped[s] for s in sorted(data.dropped))
                text += ")"
                self._dropped[r.name] = (str(fill), text[:240])
                self.event("multi_day_view_dropped", {"strategy": r.name, "session": str(closed),
                                                      "dropped": {s: w[:160] for s, w in data.dropped.items()}})
            else:
                self._dropped.pop(r.name, None)
            info = data.notes.get("live_universe") or {}
            if info.get("not_mapped") or info.get("no_sector"):
                uni = universe_counts(data)  # audit 3, E-1: index members the view holds back (key, not a ticker)
                self._say_not_tradable({"at": "decision", "strategy": r.name, "session": str(closed),
                                        "members": uni["members"], "tradable": uni["tradable"]},
                                       uni["not_mapped"], uni["no_bar"], uni["no_sector"])
            lots = self._lots(r, held)
            past = self.account.past(r.name) if getattr(r.strategy, "rebuy_wait", None) is not None else None
            tl = decide_after_close(r.strategy, data, data.index_of(closed), fill, held, lots, past)
            tl = sold_outside(tl, outside)
            tl = kept_held(tl, kept_as_is)
            # the owner's own exits (stop loss, take profit and so on), every evening (addenda/price_exits.md): sent
            # as sales at the next session (`_plan`), also when the list of a decision day would keep the stock
            exits, part = split_exits(r.strategy, price_exits(r.strategy, data, data.index_of(closed), lots), lots)
            odd = split_notes(data, data.index_of(closed), lots) if has_price_exits(r.strategy) else {}
            # audit 8 r9: a stock outside the evening's prices (a new ticker, the company it merged into) is sold by a
            # decision; on any other evening nothing can judge its stop, and that is said
            unseen = dict.fromkeys(outside, "not in the evening's prices") if tl is None else {}
            blind = self._not_judged(r, rid, closed, data, lots, {**kept_as_is, **unseen}, odd)
            body = {"run_id": rid, "strategy": r.name, "session": str(closed), "fill_session": str(fill),
                    "decided_at": now.isoformat(), "took_s": seconds_between(now, self.now()),
                    "held": holdings, "target": target_to_json(tl),
                    "universe": decision_universe(data),  # #874 (audit 3 D-19): the view this decision ranked
                    **({"fetch": rec} if (rec := fetch_record(data)) else {}),  # #1236: the fetch it was taken on
                    **({"exits": exits} if exits else {}), **({"part_exits": part} if part else {}),
                    **({"splits_differ": {s: w for s, (_, w) in odd.items()}} if odd else {}),
                    **({"not_judged": blind} if blind else {}),
                    **({"note": "not a decision day"} if rests else {}),
                    **({"outside_view": outside} if outside else {}), **mark}
            self.journal.append("md_decision", body)
            self._decision_error.pop(r.name, None)
            if outside:
                log.warning("%s holds %s, which the daily prices of %s do not have: %s", r.name,
                            ", ".join(f"{s} ({w})" for s, w in outside.items()), closed,
                            f"sold at the close of {fill}" if tl is not None else "the rule gave no target list")
            for s, (_, w) in odd.items():
                log.warning("%s: %s on %s: %s", r.name, s, closed, w)
            if unjudged := {s: w for s, (judged, w) in odd.items() if not judged}:  # every evening it lasts
                self.event("multi_day_held_kept", {"strategy": r.name, "session": str(closed), "kept": unjudged})
            if exits or part:
                log.warning("%s: sold at the close of %s: %s", r.name, fill,
                            ", ".join(f"{s} ({w})" for s, w in [*exits.items(), *((s, x[0]) for s, x in part.items())]))
                self.event("multi_day_price_exit", {"strategy": r.name, "session": str(closed),
                                                    "fill_session": str(fill), "sell": exits,
                                                    **({"sell_part": part} if part else {})})
            if rests:  # no decision to show: the last one stays the dashboard's plan
                done.append(r.name)
                continue
            buy = list(tl.features.get("buy") or []) if tl else []
            self._ca_prewarm(closed, fill, set(holdings) | set((tl.weights if tl else {}) or {}))
            self.event("multi_day_decision", {"strategy": r.name, "session": str(closed), "fill_session": str(fill),
                                              "decides": tl is not None, **mark,
                                              "buy": buy[:10],
                                              "sell": dict(tl.features.get("sell") or {}) if tl else {},
                                              # #229, reporting only: the dashboard's plan, sell readings, sectors
                                              "decided_at": now.isoformat(), "held": holdings,
                                              "buy_candidates": buy[:60],
                                              "ranked": tl.features.get("ranked") if tl else None,
                                              "sell_when": dict(tl.features.get("sell_when") or {}) if tl else {},
                                              "sectors": {s: data.sector.get(s) for s in [*holdings, *buy[:60]]},
                                              **({"fetch": rec} if rec else {}),
                                              **({"outside_view": outside} if outside else {})})
            self._filing_observe(r.name, closed, now, [*holdings, *buy])
            done.append(r.name)
        return done

    # ---------------------------------------------------------------- audit 3, E-2: held names outside the view
    def _outside_view(self, rule: str, held: Mapping[str, float], data: DailyData) -> dict[str, str]:
        """The held names the evening's view has no column for -> why each is sold: `spin_off_adopted` for shares a
        spin-off credited (`Account.adopted`: the send sells them whatever the rule decided), else NOT_IN_VIEW (the
        send's reason for a held name outside the view). In the ledger's order. A name the integrity gate dropped
        tonight is never here: it is kept as held (`_decide`, #1523)."""
        out = [s for s in held if s not in data._col]
        if not out:
            return {}
        adopted = self._adopted(rule)
        return {s: adopted.get(s, NOT_IN_VIEW) for s in out}

    def _decision_failed(self, rule: str, closed: date, e: Exception) -> None:
        """The rule's decision step after the close of `closed` raised. The real reason is kept for the heartbeat's
        note of the rule (`status`) and for the no-decision note of the send (`_no_decision`), and raised once per
        process as a `multi_day_error` event: step `decision`, the rule, the session, the error, and the symbol
        when the error is a missing key that is one of the rule's holdings. The same failure at a later tick only
        logs. Never raises."""
        why = f"{type(e).__name__}: {e}"[:200]
        sym = fill = rid = None
        try:
            rid = self.account.run_id()
            key = e.args[0] if isinstance(e, KeyError) and e.args else None
            sym = key if isinstance(key, str) and key in self.account.held(rule) else None
            fill = str(self.next_session(closed))
        except Exception:  # the note must not need what may be the very thing that failed
            log.debug("decision failure of %s: its run, symbol or fill session unreadable", rule, exc_info=True)
        text = f"the decision after the close of {closed} failed" + (f" on {sym}" if sym else "") + f" ({why})"
        self._decision_error[rule] = (str(closed), text[:240], rid)
        if (rule, str(closed), why) in self._decision_error_said:
            log.warning("%s: %s: still failing", rule, text)
            return
        self._decision_error_said.add((rule, str(closed), why))
        log.error("%s: %s: no decision of the rule until it works", rule, text, exc_info=e)
        self.event("multi_day_error", {"step": "decision", "strategy": rule, "session": str(closed),
                                       **({"fill_session": fill} if fill else {}), "error": why,
                                       **({"symbol": sym} if sym else {})})

    # ---------------------------------------------------------------- late daily prices (M12 3.11, #473)
    def _late_check(self, closed: date, rule: str, why: str, held: bool = False) -> None:
        """The wait for session `closed`'s daily prices has a deadline (entry_checks.data_deadline: 03:30 ET the
        night after it, after the nightly refresh and its catch-up). Past it, one ERROR log line and one
        `multi_day_data_late` event per session (per process), and the heartbeat says so (`data_late`) until the
        rule decides or a newer session takes over. An alert only: what is sent does not change.
        D8-2 (audit 8): prices held for a person's check (`held`) are in the heartbeat at once, with `held`: waiting
        for the deadline helps nobody. The event still comes at the deadline, and carries `held` too."""
        from kaibot.ingest.entry_checks import data_deadline

        due = data_deadline(closed)
        k = str(closed)
        if self.now() < due and not held:
            self._late.pop(k, None)  # held a moment ago, confirmed now: an ordinary wait again
            return
        late = self._late.setdefault(k, {"session": k, "deadline": due.isoformat(), "rules": []})
        late["why"] = why[:200]
        late.pop("held", None)
        if held:
            late["held"] = True
        if rule not in late["rules"]:
            late["rules"].append(rule)
        if k in self._late_said or self.now() < due:
            return
        self._late_said.add(k)
        log.error("daily prices for %s are not usable after their deadline %s ET: no multi-day decision until they "
                  "are (%s). %s", k, f"{due:%Y-%m-%d %H:%M}", why[:200],
                  "Another fetch does not help" if held else
                  "Run ./scripts/fetch_daily.sh and see logs/fetch_daily.log")
        self.event("multi_day_data_late", {"session": k, "deadline": due.isoformat(), "strategy": rule,
                                           "why": why[:200], **({"held": True} if held else {})})

    def _held_now(self) -> str | None:
        """E9-4: why the store waits for a person, with the cure, or None. Whatever else is missing then, another fetch
        does not help. Never raises."""
        ask = getattr(self.load, "held", None)
        try:
            return ask() if ask is not None else None
        except Exception:
            log.exception("the revision hold could not be read")
            return None

    def _late_now(self) -> list[dict]:
        """The heartbeat's `data_late`: the alerts in force, and an open hold also when no decision waits for it (E9-4:
        on a day without one nothing said that the next decision will wait)."""
        late, why = dict(self._late), self._held_now()
        if why is not None and not any(v.get("held") for v in late.values()):
            from kaibot.ingest.entry_checks import data_deadline

            now = self.now().astimezone(NY)
            k = self.prev_session(now.date() + timedelta(days=1 if now.time() >= REGULAR_CLOSE else 0))
            late[str(k)] = {"session": str(k), "deadline": data_deadline(k).isoformat(),
                            "rules": [r.name for r in self.active()], "why": why[:200], "held": True}
        return [dict(v) for _, v in sorted(late.items())]

    def _late_done(self, closed: date, rule: str) -> None:
        late = self._late.get(str(closed))
        if late is None or rule not in late["rules"]:
            return
        late["rules"].remove(rule)
        log.warning("daily prices for %s are usable now, after an alert: %s decides", closed, rule)
        if not late["rules"]:
            self._late.pop(str(closed))

    # ---------------------------------------------------------------- daily-data entry checks (M12 3.11, #473)
    def data_block(self, symbol: str | None = None) -> str | None:
        """Why the daily-data checks block a buy now (None: they do not; always None with the checks off). Without
        `symbol`: the market checks (every buy; `Engine.entry_block` reads this); with it: that stock's checks
        (`_Gate.allows`, buys only). A check that raises blocks (fail closed: `checks_failed`). Each new block is
        journalled once a day (`md_data_block`, with its code) and is one event; a market block that lets go is
        journalled too (`md_data_unblock`). Never raises.
        M38 B4 (#1908): with the run's automatic halts off the checks are asked just the same, block nothing, and
        what they would have blocked is one `halt_skipped` per session and code."""
        ec = self.entry_checks
        if ec is None:
            return None
        from kaibot.ingest.entry_checks import Block, expected_session

        now = self.now()
        try:
            if symbol is None:
                blocks = ec.market_blocks(now, expected_session(now, self.prev_session))
            else:
                # #849: the store holds a widened name under its key (APP@2026-11-05): its checks read that file,
                # and say the ticker
                key = getattr(self.load, "key_of", lambda x: x)(symbol)
                blocks = ec.stock_blocks(key)
                if key != symbol:
                    blocks = [replace(b, symbol=symbol) if b.symbol == key else b for b in blocks]
        except Exception as e:  # noqa: BLE001 - fail closed: no buy on data nobody could check
            log.exception("daily-data check failed: buys are blocked until it runs again")
            blocks = [Block("checks_failed", f"{type(e).__name__}: {e}"[:160], symbol)]
        if self.auto_halts_off():
            from kaibot.ingest.alpaca_history import ET

            for b in blocks:
                self._say_skip(str(now.astimezone(ET).date()), "data_check", b.code, b.text(), b.symbol)
            return None
        try:
            self._note_blocks(now, symbol, blocks)
        except Exception:  # the record must never be what lets a buy through or stops the tick
            log.exception("daily-data block not journalled")
        return blocks[0].text() if blocks else None

    def _say_skip(self, session: str, kind: str, code: str, reason: str, symbol: str | None = None) -> None:
        """M38 B4 (#1908): one `halt_skipped` per session, kind and code (the first stock is named). Never raises."""
        if (session, kind, code) in self._skips_said:
            return
        self._skips_said.add((session, kind, code))
        try:
            self.event("halt_skipped", {"kind": kind, "code": code, "reason": reason[:200], "symbol": symbol,
                                        "net_off": "net_auto_halts", "session": session})
        except Exception:
            log.exception("halt_skipped not written")

    def _note_blocks(self, now: datetime, symbol: str | None, blocks: list) -> None:
        from kaibot.ingest.alpaca_history import ET

        day = str(now.astimezone(ET).date())
        if self._blocks_said is None:  # after a restart: what the journal already holds (a clear ends a market block)
            said: set[tuple] = set()
            for _, _, kind, b in self.journal.entries(kinds=("md_data_block", "md_data_unblock")):
                if kind == "md_data_block":
                    said.add((b.get("day"), b.get("code"), b.get("symbol"), b.get("scope")))
                else:
                    said = {k for k in said if k[3] != "market"}
            self._blocks_said = said
        scope = "market" if symbol is None else "stock"
        for b in blocks:
            key = (day, b.code, b.symbol, scope)
            if key in self._blocks_said:
                continue
            self._blocks_said.add(key)
            body = {"day": day, "code": b.code, "symbol": b.symbol, "detail": b.detail, "scope": scope}
            self.journal.append("md_data_block", body)
            log.warning("daily-data check blocks buys: %s (sales and stops go on)", b.text())
            self.event("data_entry_block", body)
        if symbol is None:
            if self._market_blocked and not blocks:
                body = {"day": day, "codes": sorted({b.code for b in self._market_blocked})}
                self.journal.append("md_data_unblock", body)
                self._blocks_said = {k for k in self._blocks_said if k[3] != "market"}  # a new block is said again
                log.info("daily-data checks pass again: buys allowed (%s cleared)", ", ".join(body["codes"]))
                self.event("data_entry_unblocked", body)
            self._market_blocked = list(blocks)

    def catch_up(self, session: date, force: bool = False) -> list[str]:
        """M9 1.3 (audit M1): `session` is open and a rule has no decision record for it, because the engine was
        not running between the last close and this open (a late start; 20 Nov 2026). The after-close step of the
        previous session is taken now, by the same code (`after_close`): the daily view of that close holds rows up
        to it only, so the decision is the one an on-time engine would have journalled, marked `late`. A session
        that was not the rule's decision day gets its "not a decision day" record, as on time. Tried at every call
        with `force` (the send window), else at most every LATE_EVERY; nothing once every rule has its record.
        Never raises: a failure is an event (`multi_day_error`, step `late_decision`) and the session goes on
        without the decision, as before. Returns the rules decided now.

        Audit 2, 5.11: a decision day further back can have no record either, when its daily prices came only after
        its fill session had ended (the next evening then journalled "not a decision day" for a weekly rule, so the
        look one session back found a record and the rebalance was gone). `_lookback` finds, per rule, the latest
        decision day without a record within DECISION_LOOKBACK sessions; it is taken here by the same step, marked
        `late`, and its plan is then due (M9 1.4: sent late at this session's prices). One that a newer decision day
        replaced, or that is beyond the bound, is journalled once as lost (`md_decision_lost`)."""
        if self._caught_up == session and not force:  # `force` reads the records again (a rule re-enabled today)
            return []
        now = self.now()
        if not force and self._late_tried is not None and self._late_tried[0] == session \
                and now - self._late_tried[1] < LATE_EVERY:
            return []
        self._late_tried = (session, now)
        try:
            try:
                missed = self._lookback(session)
            except Exception as e:  # the look-back must never cost the previous session's own late decision
                log.exception("decision look-back failed: only the previous session is looked at")
                self.event("multi_day_error", {"step": "decision_lookback", "session": str(session),
                                               "error": f"{type(e).__name__}: {e}"[:200]})
                missed = {}
            mine = all(self._decision_for(r.name, session) is not None for r in self.active())
            if mine and not missed:
                self._caught_up = session
                return []
            done = [] if mine else self.after_close(self.prev_session(session), late=True)
            for day in sorted(missed):  # oldest first: journal order is the decisions' order (engine/standing.py)
                done += self.after_close(day, late=True, only=missed[day])
        except Exception as e:
            log.exception("late decision failed: the session goes on without it")
            self.event("multi_day_error", {"step": "late_decision", "session": str(session),
                                           "error": f"{type(e).__name__}: {e}"[:200]})
            return []
        if done:
            log.warning("late decision for %s taken during the session: %s", session, ", ".join(done))
        return done

    def _lookback(self, session: date) -> dict[date, set[str]]:
        """Audit 2, 5.11: the decision days before the previous session (that one is `catch_up`'s own step) that
        have no decision record: the latest per rule within DECISION_LOOKBACK sessions, as close -> the rules to
        decide for it. Only after a close where the rule was deciding in this run (a decision record of this run
        older than the gap, however long the gap is: `last_evening`): a new run, a new journal or a rule switched on
        since has nothing to make up. A missed decision day that a newer decision day replaced, or that is now beyond
        the bound, will never be taken: journalled once (`md_decision_lost`), with an event, at most LOST_LOOKBACK
        sessions back. In normal operation every decision day has its record and this returns nothing and writes
        nothing."""
        rid = self.account.run_id()
        if rid is None or self.account.book_ended():
            return {}
        closes, c = [], session
        for _ in range(DECISION_LOOKBACK + 2):  # the bound, and one close more: the anchor of the oldest
            c = self.prev_session(c)
            closes.append(c)
        out: dict[date, set[str]] = {}
        for r in self.active():
            day = getattr(r.strategy, "decision_day", None)
            recs = {c: self.decision(r.name, c) for c in closes}
            ran = [c for c in closes if recs[c] is not None and recs[c].get("run_id") == rid]
            # the rule was deciding in this run at that close
            since = min(ran, default=None)
            days = closes
            if recs[closes[-1]] is None:  # the gap may reach further back than these closes
                old = last_evening(self._entries("md_decision"), self._entries("md_reenabled"), r.name, rid, closes[-1])
                if old is not None:
                    since, days = old, list(closes)
                    while days[-1] > old and len(days) < LOST_LOOKBACK:
                        days.append(self.prev_session(days[-1]))
                        recs[days[-1]] = self.decision(r.name, days[-1])
                    if days[-1] > old:
                        log.error("%s: no decision was taken since the close of %s: missed decision days before %s are "
                                  "not listed", r.name, old, days[-1])
            if since is None:
                continue
            newer = False  # a newer decision day exists (with its record, or the previous session's own step)
            for i, c in enumerate(days):
                if c <= since:
                    break
                if day is not None and not day(c, self.next_session(c)):
                    continue
                if i == 0 or recs[c] is not None:  # i == 0: the previous session, decided by catch_up itself
                    newer = True
                    continue
                if not newer and i < DECISION_LOOKBACK:
                    out.setdefault(c, set()).add(r.name)
                else:
                    self._decision_lost(r.name, rid, c, "a newer decision day replaced it" if newer
                                        else f"no daily prices within {DECISION_LOOKBACK} sessions")
                newer = True
        return out

    def _decision_lost(self, rule: str, rid: int, closed: date, why: str) -> None:
        """Audit 2, 5.11: journal once that the decision after the close of `closed` will never be taken."""
        find = getattr(self.journal, "find", None)
        seen = find("md_decision_lost", strategy=rule, session=str(closed)) if find is not None else [
            b for b in self._entries("md_decision_lost")
            if b.get("strategy") == rule and b.get("session") == str(closed)]
        if seen:
            return
        body = {"run_id": rid, "strategy": rule, "session": str(closed),
                "fill_session": str(self.next_session(closed)), "why": why, "noted_at": self.now().isoformat()}
        self.journal.append("md_decision_lost", body)
        log.error("%s: the decision after the close of %s was never taken and is lost (%s)", rule, closed, why)
        self.event("multi_day_decision_lost", body)

    def _filing_observe(self, rule: str, session: date, now: datetime, symbols: list[str]) -> None:
        """#375: the 8-K do-not-buy flags of the decision's names, logged once per decision. Never raises."""
        if self.filing_flags is None:
            return
        try:
            body = self.filing_flags(sorted(set(symbols)), now, session)
            self.event("filing_flag_shadow", {"strategy": rule, "session": str(session), **body})
        except Exception:
            log.exception("filing flag observer failed (no effect on the plan or the orders)")

    def _view(self, k: date, now: datetime, decide: bool = False) -> DailyData:
        """The evening's view of session k. While the store is held for a person's check a new decision (`decide`) gets
        none (StoreHeld), also when the prices were read before; the send of a decision already journalled does: a hold
        stops new decisions only, never a decided sale or buy, before or after a restart (audit 8)."""
        held = getattr(self.load, "held", None) if decide else None
        if held is not None and (why := held()):
            raise StoreHeld(why)
        since = view_since(k, [lot[1] for r in self.active() if has_price_exits(r.strategy)
                               for lot in self.account.lots(r.name).values()])
        if k not in self._data or (since is not None and (self._since is None or since < self._since)):
            read = self.load if decide else getattr(self.load, "stored", self.load)
            if hasattr(self.load, "view_from"):
                self.load.view_from = since
            self._data, self._since = {k: read(k, now)}, since  # one evening's prices at a time
        # audit 8, E8-2: narrowed for the run that asks. Kept with the prices it was the first run's of the evening, and
        # a run started after it decided on the other run's stocks
        data, key = self._data[k], self.view_key()
        if self._narrowed[0] is not data or self._narrowed[1] != key:
            self._narrowed = (data, key, self.profile_view(data))
        return self._narrowed[2]

    def _close(self, day: date) -> time:
        """The session's close: the broker's calendar, read once per session (QA-Ops second key: not one per tick).
        `session_close` gives None for a regular 16:00 close it does not name (the replays' and tests' calendars).
        When the read fails (it raises; the engine's raises too when the broker has no close for the day), it is
        read again at the next call and meanwhile the local table (`local_close`) gives the close; outside its years
        the earliest close, UNKNOWN_CLOSE (13:00 ET), so the window is 12:50-12:57 ET and never after an early
        close, with one `multi_day_close_unknown` event per session."""
        if day in self._closes:
            return self._closes[day]
        try:
            read = self.session_close(day)
        except Exception as e:
            why = f"{type(e).__name__}: {e}"[:160]
        else:
            self._closes = {day: read or REGULAR_CLOSE}
            return self._closes[day]
        close = local_close(day)
        if close is None:
            close = UNKNOWN_CLOSE
            if day not in self._close_said:
                self._close_said.add(day)
                log.error("session close of %s unknown (calendar: %s; no local calendar for %d): taken as a possible "
                          "early close, multi-day orders only %s-%s ET", day, why, day.year,
                          minus(close, NEAR_CLOSE_MIN).strftime("%H:%M"), minus(close, SEND_LAST_MIN).strftime("%H:%M"))
                try:  # the alarm must never be what stops the send
                    self.event("multi_day_close_unknown", {
                        "session": str(day), "error": why, "assumed_close": close.strftime("%H:%M"),
                        "send_from": minus(close, NEAR_CLOSE_MIN).strftime("%H:%M"),
                        "send_until": minus(close, SEND_LAST_MIN).strftime("%H:%M")})
                except Exception:
                    log.exception("multi_day_close_unknown event not written")
        elif day not in self._close_said:
            self._close_said.add(day)
            log.warning("session close of %s from the local calendar (calendar: %s): %s ET", day, why,
                        close.strftime("%H:%M"))
        return close

    def policy_for(self, day: date) -> ExecutionPolicy:
        """The session's execution style: near-close DAY market orders (issue #333), against its close."""
        return ExecutionPolicy("near_close", close=min(self._close(day), REGULAR_CLOSE))

    def send_from(self, day: date) -> time:
        """15:50 ET, or on an early-close day the close minus 10 minutes (issue #333): 12:50 ET, also on a day whose
        close is unknown (`_close`)."""
        return minus(self.policy_for(day).close, NEAR_CLOSE_MIN)

    def send_until(self, day: date) -> time:
        """15:57 ET, or on an early-close day the close minus 3 minutes (issue #333: the last minutes are the
        venue's, to fill the orders before the close)."""
        return minus(self.policy_for(day).close, SEND_LAST_MIN)

    def in_window(self, now: datetime) -> bool:
        et = now.astimezone(NY)
        return self.send_from(et.date()) <= et.time() < self.send_until(et.date())

    def _read_shorting(self, day: date | None = None) -> bool:
        """QA-Ops review of #207: multi-day buys need shorting OFF at the paper account (a late stop must never open a
        short). Read at start-up and once per session; unreadable counts as on (fail closed).
        #929: only a read that worked marks the session as read. A failed one (a 429 or 503 on the account) keeps
        shorting on and is tried again at a later pass of the same window (`_shorting_due`): before, one failed read
        at 15:50 skipped every buy of the session. Returns whether the account was read."""
        try:
            acct = self.broker.account() or {}
            v = acct.get("shorting_enabled")
            on, read = (True if v is None else (v is True or str(v).lower() == "true")), True
        except Exception:
            acct, on, read = None, True, False
        if acct is not None:
            self._account_state(acct)
        if on and self.shorting is not True:
            self.event("multi_day_shorting_on", {"action": "multi-day buys refused until shorting is off at the "
                                                           "paper account: ./scripts/alpaca_no_shorting.sh",
                                                 **({} if read else {"why": "the account could not be read"})})
        self.shorting = on
        if read:
            self._shorting_day = day
        else:
            was, n, _ = self._shorting_tries
            self._shorting_tries = (day, (n if was == day else 0) + 1, self.now())
        return read

    def _account_state(self, acct: dict) -> None:
        """#1146 (final platforms audit, G3): the account itself must be open for trading. Read with shorting, at
        start-up and once a session. Restricted (status not ACTIVE, trading or account blocked): every buy waits
        (sales go out, `_Gate.allows`) and one critical `account_restricted` event pages the owner; it is said again
        only after the account was seen open in between."""
        why = account_restriction(acct)
        if why and self.restricted is None:
            self.event("account_restricted", {"why": why, "status": acct.get("status"),
                                              "trading_blocked": acct.get("trading_blocked"),
                                              "account_blocked": acct.get("account_blocked"),
                                              "action": "buys held back (sales still go out) until the paper "
                                                        "account is ACTIVE and unblocked: Alpaca dashboard"})
        self.restricted = why
        self.gate.restricted = why

    def _shorting_due(self, session: date) -> bool:
        """#929: read the account's shorting now? Once a session after a read that worked; after a failed read
        again, at most SHORTING_READS_MAX failed reads a session and at least SHORTING_READ_GAP_S apart (one try per
        pass, also with several rules). Shorting stays on (buys refused, sales unaffected) until a read works."""
        if self._shorting_day == session:
            return False
        day, n, last = self._shorting_tries
        if day != session:
            return True
        return n < SHORTING_READS_MAX and (last is None or (self.now() - last).total_seconds() >= SHORTING_READ_GAP_S)

    def send(self, session: date) -> list[str]:
        """Session `session`, inside the send window: each rule's targets, journalled before any order, sent once
        through the target loop. Returns the rules whose send step completed now."""
        om = self._manager()
        rid = self.account.run_id()
        if om is None or rid is None:
            return []
        window = self.in_window(self.now())
        if not window:
            self._refused_sales(session)  # audit 2 5.9: the window is over with a sale still refused: the alarm
            self._unsent_sales(session)  # E-11 (#1195): the window is over with a due sale never sent: the alarm
        if not window and self._caught_up == session:
            return []
        if self.account.book_ended():
            return []
        self.catch_up(session)  # M9 1.3: a late start takes the session's decision as soon as it is up
        if not window:
            return []
        done = []
        for r in self.active():
            if self._send_entry(r.name, session, "md_sent") is not None:
                continue
            if self._shorting_due(session):
                self._read_shorting(session)
            self.gate.shorting = self.shorting
            self.gate.open_unread = False  # read again below, at every tick
            # a fail-safe stop still holds a name's shares (or would block its buy): that name waits for the cancel,
            # the rest of the send goes out (audit 3, #822: never the whole send behind one stuck stop)
            stuck = self._drop_failsafe_stops(r.name, session)
            planned = self._send_entry(r.name, session)
            if planned is None:
                if self.review is not None and self._review_record(r.name, session) is None \
                        and self.review.pending(r.name, session):
                    if self._window_left(self.now()) > REVIEW_WAIT_UNTIL_S:
                        continue  # #131: the pre-open review is still running (it has its own hard deadline)
                    self._review_cut(r.name, session, rid)  # too close to the window's end: sales must go out
                t0 = self.now()
                planned = self._plan(r, session, rid)
                if planned is None:
                    continue
                planned = self._measured(r.name, planned, t0)  # audit A6 D4, A2 E2: for the record only
                planned = self._refuse_non_tickers(r.name, session, planned)  # audit 3, E-1: before it is journalled
                if self.review is not None:
                    planned = self._reviewed(r, session, rid, planned)
                    if planned is None:
                        continue
                self.journal.append("md_send", planned)
                rv = planned.get("review") or {}
                if rv.get("vetoed") or rv.get("downgraded"):
                    self.event("multi_day_review_applied", {"strategy": r.name, "session": str(session), **rv})
                held = {s: q for s, (q, _) in self.account.held(r.name).items()}  # #229: the plan, for the dashboard
                self.event("multi_day_plan", {"strategy": r.name, "session": str(session),
                                              "decided": planned.get("decided"), "note": planned.get("note"),
                                              "skipped": planned.get("skipped"),
                                              **({"sizing": planned["sizing"]} if planned.get("sizing") else {}),
                                              **({"late_of": planned["late_of"]} if planned.get("late_of") else {}),
                                              **({"paused": planned["paused"]["why"]} if planned.get("paused") else {}),
                                              **({"not_sent": planned["not_sent"]} if planned.get("not_sent")
                                                 else {}),
                                              "targets": [[s, float(held.get(s, 0.0)), q, p, w]
                                                          for s, q, p, w in planned["targets"]]})
            else:  # a plan journalled before a restart (or by code without the guard): the same refusal
                planned = self._refuse_non_tickers(r.name, session, planned)
            self._shadow_observe(r.name, session, rid, planned)  # #310: a copy, to an observer; nothing comes back
            targets = [Target(r.name, s, int(q), p, {"why": w}) for s, q, p, w in planned["targets"]]
            if not targets:
                self.journal.append("md_sent", {"run_id": rid, "strategy": r.name, "session": str(session),
                                                "sent": [], "skipped": []})
                done.append(r.name)
                continue
            # the venue said no to a BUY: not sent again today (an order that never reached it is: audit 2 5.8, a buy
            # the lease's fence refused because a renewal failed, or a 429, sent again at the next tick; a buy called
            # lost is not refused, but the target loop sends no second buy beside it on its day, soak of 30 Nov 2026,
            # seed 797035261: "lost" can be a lagging lookup, `OrderManager.lost_today`).
            # Audit 2 5.9: a refused SALE is sent again at every tick to the window's end (`_refused_sales` then
            # raises the alarm), under a new attempt: the venue took nothing, so there is nothing to double
            refused = {x.symbol for x in self.orders_of(session) if x.strategy == r.name and x.side == "buy"
                       and x.state is St.REJECTED and not str(x.reason or "").startswith("lost")
                       and not unproved(x.reason)}
            targets = [t for t in targets if t.symbol not in refused and t.symbol not in stuck]
            try:  # audit 8, T8-2: before `held_now`: it can book a fill
                seen = self._check_unread(om, r.name, session, targets)
            except JournalCorrupt:
                raise
            except Exception as e:  # only the buys wait for it: the sales below go out
                log.exception("T8-2: the check before the send failed: the buys wait, the sales go out")
                why = f"the check before the send failed ({type(e).__name__}): waiting"
                self.gate.unread, self._recheck_open = {t.symbol: why for t in targets}, True
                self._note_wait(r.name, session, self.gate.unread)
                seen = {}  # it proves nothing about the sales either
            targets = self._without_made_sales(om, r.name, session, targets, seen)  # audit 8, E10-1
            held_now = {(r.name, s): q for s, (q, _) in self.account.held(r.name).items()}
            try:
                mine = {i for x in om.live.values() if x.purpose != "stop" for i in x.ids}  # a stop counts
                self.gate.opposite = opposite_orders(self.broker.open_orders(), mine)
            except Exception:
                # Audit 2 5.10's shape for the open orders: unreadable, the due SALES still go out and the buys wait
                # (`_Gate.open_unread`; the loop skips them, so the send stays open and the next tick tries again).
                # A sale needs no open-orders read to be sent once: its client order id is deterministic, an open
                # or unconfirmed one is reused (`OrderManager.next_coid`, `blocked`), a new attempt follows only a
                # refusal, a confirmed cancel or "lost", and "lost" itself needs the open orders read
                # (`OrderManager._lost_evidence`: unreadable is "not lost"). An opposite order the read would have
                # shown makes the venue refuse the sale (a wash trade): nothing to double, sent again (5.9)
                self.gate.opposite, self.gate.open_unread = {}, True
            self._note_open_unread(r.name, session)
            self._before_send(r.name, session, targets, held_now)
            cap = self._pass_cap(r, session)
            res = reconcile_targets(om, self.policy_for(session), targets, held_now, now=self.now(),
                                    session=str(session), run=rid, reconciler=self.gate,
                                    stops=_KnownStops(self.stops) if self.gate.open_unread else self.stops,
                                    sells_first=False, presend=self._gate_check(r, session, targets),
                                    resend=True,  # #775: a dead process's unanswered intent: sent again, or waited on
                                    clock=self.now, until=self._window_end(session), cap=cap,  # E-2, E-9
                                    progress=self._send_beat(r.name, session, len(targets)))  # E-1
            self._note_pass_end(r.name, session, res, cap)
            self._note_sale_quotes(r.name, session, rid)
            withheld = self._note_withheld(r.name, session, rid, res.withheld)
            sent = [{"coid": x.coid, "symbol": x.symbol, "side": x.side, "qty": x.qty, "state": str(x.state),
                     "reason": x.reason} for x in res.sent]
            skipped = [[k[1], why[:160]] for k, why in res.skipped]
            # complete unless something may still go out today: an order nobody has confirmed yet, a stop still
            # holding the shares, a cancel under way, or a target the loop skipped (entries blocked, an unresolved
            # reconciliation difference): the next tick runs the loop again on the same journalled targets
            # (audit 2 5.8: or a buy the lease's fence refused for a failed renewal: it never reached the venue)
            retry = bool(stuck or res.deferred or res.canceled or skipped or withheld) \
                or any(x.state in UNCONFIRMED or (x.state is St.REJECTED and (unproved(x.reason) or x.side == "sell"))
                       for x in res.sent) \
                or bool(self._unconfirmed(r.name, session))  # (audit 2 5.9: a refused sale keeps it open too)
            # #944: so does an order of this send nobody has confirmed yet (a submit without an answer), also when
            # this pass sent nothing: its shares count as working, so a pass had nothing to send or skip and closed
            # the send, and when the order was called lost the due sale waited a session (seed 93). Open, the pass
            # after the verdict sends it again under its own client id (`OrderManager.lost_attempt`), which the
            # venue refuses when it had the order all along (seed 69): never two
            # soak of 30 Nov 2026 (audit 3, T-5): a submit the venue's rate limit answered (429) never reached it:
            # rejected as not taken (`orders.NOT_TAKEN`, `unproved`), so the send stays open and the next pass sends
            # a new attempt, as for the fence's refusal (5.8). Before, it was `unknown`: the next pass found its
            # shares working, closed the send, and the due sale waited a whole session
            aged = [[k[1], why] for k, why in res.aged]  # QA-Ops (#524): a sale that no longer waits for an old fill
            said = repr((sent, skipped, res.deferred, res.canceled, withheld, aged))
            if self._said.get(r.name) != said:
                self._said[r.name] = said
                self.event("multi_day_orders", {"strategy": r.name, "session": str(session), "sent": sent,
                                                "skipped": skipped, "deferred": [k[1] for k in res.deferred],
                                                "canceled": res.canceled, "retry": retry,
                                                **({"withheld": withheld} if withheld else {}),
                                                **({"aged": aged} if aged else {})})
                if aged:
                    self.event("multi_day_unbooked_aged", {"strategy": r.name, "session": str(session),
                                                           "sales": aged,
                                                           "action": "the account activity of an earlier day's "
                                                                     "fill never arrived: check the open "
                                                                     "'unbooked' difference"})
            if not retry:
                self.journal.append("md_sent", {"run_id": rid, "strategy": r.name, "session": str(session),
                                                "sent": [x["coid"] for x in sent], "skipped": skipped})
                done.append(r.name)
        return done

    # ---------------------------------------------------------------- audit A2 E2: measurements, for the record only
    def _measured(self, rule: str, planned: dict, t0: datetime) -> dict:
        """The plan with when it was made, how long that took and each target's price then: the builder's, else (a
        sale outside a plan) the ledger's mark. Never raises, reads nothing outside this process."""
        try:
            now, px = self.now(), dict(planned.get("px") or {})
            names = [t[0] for t in planned["targets"]]
            if any(s not in px for s in names):
                px = {**{s: m for s, (_, m) in self.account.held(rule).items() if m is not None}, **px}
            return {**planned, "planned_at": now.isoformat(), "took_s": seconds_between(t0, now),
                    "px": {s: round(float(px[s]), 4) for s in names if s in px and math.isfinite(px[s])}}
        except Exception:
            log.exception("the plan's measurements could not be made (the plan goes out without them)")
            return planned

    def _keep_quotes(self, rule: str, session: date, quotes: Mapping) -> None:
        """The quotes the pre-send gate read in this pass: the read is made for the buys, after the pass's sales went
        out, and covers the sold names too (`_note_sale_quotes`). No read of its own. Never raises."""
        try:
            key = (rule, str(session))
            self._pass_quotes = {k: v for k, v in self._pass_quotes.items() if k[1] == key[1]}
            got = {s: q for s, row in quotes.items() if (q := quote_from_alpaca(row)) is not None}
            _, said = self._pass_quotes.get(key, ({}, set()))
            self._pass_quotes[key] = ({s: [q.bid, q.ask, q.ts.isoformat()] for s, q in got.items()}, said)
        except Exception:
            log.exception("the pass's quotes could not be kept for the record")

    def _note_sale_quotes(self, rule: str, session: date, rid: int) -> None:
        """`md_sale_quotes`: sold symbol -> [bid, ask, the quote's time], each name once a session, written when the
        pass's orders are out (a day whose send never completes has no `md_sent`). For the record. Never raises."""
        try:
            quotes, said = self._pass_quotes.get((rule, str(session)), ({}, set()))
            if not quotes:
                return
            out = {x.symbol: quotes[x.symbol] for x in self.orders_of(session)
                   if x.strategy == rule and x.side == "sell" and x.symbol in quotes and x.symbol not in said}
            self._pass_quotes[(rule, str(session))] = ({}, said | set(out))
            if out:
                self.journal.append("md_sale_quotes", {"run_id": rid, "strategy": rule, "session": str(session),
                                                       "sale_quotes": out})
        except Exception:
            log.exception("the sold names' quotes could not be written for the record")

    def _window_end(self, session: date) -> datetime:
        """E-2 (fourth audit, #1193): the instant the send window of `session` ends (`send_until`: 15:57 ET, or an
        early close less three minutes). The target loop sends no order at or after it (it reads the clock before
        every order): what is left is withheld and carried. Always before the session's close."""
        return datetime.combine(session, self.send_until(session), tzinfo=NY)

    def _send_beat(self, rule: str, session: date, planned: int) -> Callable[[], None]:
        """E-1 (fourth audit, #1196): the target loop's `progress`. A send pass ran in one tick and the engine beat
        only after the tick: on 4 Dec 25 orders took 122 s, the watchdog (90 s) cancelled the healthy engine's buys
        and placed fail-safe stops, the SQL dead-man (180 s) opened a pass. Now the engine beats (heartbeat row and
        lease renewal) after an order whenever SEND_BEAT_S passed since the last beat, with state `sending`. The
        watchdog and the dead-man still judge the beat's age only: a send whose beat is fresh is left alone, a send
        that stops beating (a hung call) is acted on as before."""
        n = [0]

        def beat() -> None:
            n[0] += 1
            if self.progress is None:
                return
            t = self.now().timestamp()
            if self._beat_at is not None and t - self._beat_at < SEND_BEAT_S:
                return
            self._beat_at = t
            self.progress({"state": "sending", "sending": {"strategy": rule, "session": str(session),
                                                           "done": n[0], "planned": planned}})

        self._beat_at = None
        n[0] -= 1
        beat()  # once as the pass begins (the tick's sync and plan already took their time), then every SEND_BEAT_S
        return beat

    def _pass_cap(self, r: Rule, session: date) -> PassCap:
        """E-9 (#1194): this pass's cap (`profiles.pass_cap`). Its value limit is `max_turnover` times the equity
        (unreadable: no value limit, the order count still holds); an order's value is its shares at the sizing
        close (`_sizing_closes`, read once, only when a buy asks), else not counted."""
        if "pass_cap" in getattr(r, "nets_off", ()):  # M38 B4 (#1908): a Custom run on paper switched it off
            return PassCap(10**12, math.inf)
        n, turnover = self.pass_cap
        try:
            limit = float(self.account.equity()) * turnover
        except Exception:
            log.exception("E-9: the pass cap has no value limit (the equity is unreadable); its order count holds")
            limit = math.inf
        closes: dict[str, float] | None = None

        def price(symbol: str) -> float | None:
            nonlocal closes
            if closes is None:
                plan = self._send_entry(r.name, session) or {}
                closes = self._sizing_closes(r.name, session, sorted({str(x[0]) for x in plan.get("targets") or []}))
            return closes.get(symbol)

        return PassCap(n, limit if math.isfinite(limit) and limit > 0 else math.inf, price)

    def _note_pass_end(self, rule: str, session: date, res, cap: PassCap) -> None:
        """E-2 (#1193) and E-9 (#1194): one critical `multi_day_error` per rule, session and cause when this pass
        withheld orders because the send window ended under it (`send_window_over`: how many sales and buys, the
        first names; they stay due and follow the carry rules) or because the pass cap was reached (`pass_cap`)."""
        for step, mark, action in (
                ("send_window_over", WINDOW_OVER,
                 "the send window ended while orders were still to go out (a slow venue or a late pass): they were "
                 "not sent after it, so no order waits at the broker for the next open. Buys are carried to the next "
                 "session; sales go out at the next session's window. Check why the pass was slow"),
                ("pass_cap", CAP_REACHED,
                 "this send pass reached its cap of orders or value (config/profiles.yaml multi_day.pass_cap): the "
                 "remaining buys were withheld and are carried; sales still went out. Check the plan: a cap this "
                 "generous should never bind")):
            hit = [(k[1], side, why) for k, side, why in res.withheld if why.startswith(mark)]
            if not hit or (rule, str(session), step) in self._window_said:
                continue
            self._window_said.add((rule, str(session), step))
            body = {"step": step, "strategy": rule, "session": str(session),
                    "withheld": len(hit), "sales": sum(1 for _, side, _ in hit if side == "sell"),
                    "buys": sum(1 for _, side, _ in hit if side == "buy"),
                    "symbols": [s for s, _, _ in hit][:NOT_TRADABLE_SHOWN], "error": hit[0][2][:200],
                    "action": action}
            if step == "pass_cap":
                body |= {"sent": cap.sent, "value": round(cap.value, 2), "max_orders": cap.max_orders,
                         "max_value": None if not math.isfinite(cap.max_value) else round(cap.max_value, 2)}
            log.error("%s: %s, session %s: %d orders withheld (%s)", step, rule, session, len(hit), hit[0][2])
            self.event("multi_day_error", body)

    def _unsent_sales(self, session: date) -> None:
        """E-11 (fourth audit, #1195): after the send window of `session`, a due SALE that never went out (no sale
        order of the session for the stock, or the last try was turned away before the venue made an order,
        `unproved`: a rate limit, a refused sign-in; and the sleeve still holds more than its target). A sale the
        venue refused is `_refused_sales`'s; one called lost or not answered yet is neither's. One critical
        `multi_day_error` (step `sale_unsent`) per session and process. Due: the session's journalled plan, when its
        send never completed (the window ended under it, E-2), or, with no plan journalled at all (the engine was
        down for the whole window), the names the session's decision no longer wants. The sale stays due: it is sent
        at the next session (`_pending`, `_pending_cuts`, `_refused_parts`). Reads the journal and the ledger only."""
        now = self.now()
        if self._unsent_said == session or now.astimezone(NY) < datetime.combine(session, UNSENT_FROM, tzinfo=NY) \
                or self._window_left(now) > 0:
            return  # (before the earliest window end, not even the session's close is read: no extra calendar call)
        self._unsent_said = session
        out, answers = [], []
        for r in self.active():
            try:
                if self._send_entry(r.name, session, "md_sent") is not None:
                    continue
                held = {s: float(q) for s, (q, _) in self.account.held(r.name).items() if float(q) > 1e-9}
                if not held:
                    continue
                plan = self._send_entry(r.name, session)
                if plan is not None:
                    due = {str(s): int(q) for s, q, _, _ in plan.get("targets") or []}
                    due = {s: q for s, q in due.items() if s in held and held[s] > q + 1e-9}
                else:
                    dec = self._decision_for(r.name, session)
                    out_now, part = self._due_exits(r.name, session, self.account.run_id(), held)
                    part = self._parts_left(r, part, held)
                    if (dec is None or not dec.get("target")) and not out_now and not part:
                        continue
                    want = {str(s) for s, _ in ((dec or {}).get("target") or {}).get("weights") or []}
                    due = {t.symbol: int(t.shares) for t in with_parts(r.name, [], part, held)}
                    due.update({s: 0 for s in held
                                if s in out_now or (want or (dec or {}).get("target")) and s not in want})
                tries: dict[str, list[OrderRecord]] = {}  # in the order they were made
                for x in self.orders_of(session):
                    if x.strategy == r.name and x.side == "sell":
                        tries.setdefault(x.symbol, []).append(x)
                sold = {s for s, xs in tries.items() if any(x.open for x in xs)
                        or not (xs[-1].state is St.REJECTED and unproved(xs[-1].reason))}
                made = dict(self._made_sales(r.name, session))  # E10-1: left out on purpose, said when it was
                for s, xs in tries.items():  # what an earlier try sold and the ledger has not booked yet
                    made[s] = made.get(s, 0.0) + sum(max(x.cum - x.booked - x.waived, 0.0) for x in xs)
                mine = [[r.name, s, held[s], q] for s, q in sorted(due.items())
                        if s not in sold and math.floor(held[s] - q + 1e-9) > made.get(s, 0.0) + 1e-6]
                out += mine
                answers += [[r.name, s, str(tries[s][-1].reason or "")[:160]] for _, s, *_ in mine if s in tries]
            except Exception:
                log.exception("E-11: the unsent sales of %s on %s could not be checked", r.name, session)
        if not out:
            return
        log.error("E-11: due sales not sent in the window of %s: %s", session, out)
        why = ["the engine was down or slow, or the window ended under the send"] if len(out) > len(answers) else []
        if answers:
            why.append("the last try was turned away before the broker made an order, see `answers`")
        self.event("multi_day_error", {
            "step": "sale_unsent", "session": str(session), "sales": out[:NOT_TRADABLE_SHOWN], "count": len(out),
            **({"answers": answers[:NOT_TRADABLE_SHOWN]} if answers else {}),
            "error": f"{len(out)} due sale(s) did not go out in the send window",
            "action": f"these sales were due and did not go out in the window ({'; or '.join(why)}): they are sent "
                      "at the next session's window. Check the engine's heartbeat and the send's events of today"})

    def _check_unread(self, om: OrderManager, rule: str, session: date,
                      targets: Sequence[Target]) -> dict[str, tuple[float, float]]:
        """Audit 8, T8-2 (#1853): right before a send, a planned buy of a stock with an order of an EARLIER session
        whose end the manager never read (`targets.ended_with_session`: it counts as no working order today, so
        its shares would be bought again). Whether the venue filled it is known only from the reconciliation,
        and the session start's can be six hours old: it is made again now (`Account.fresh_reconcile`). While it
        fails or differs the buys wait, and the next pass asks again. An unread buy AND an unread sale of one
        stock (two rules) can cancel out in its shares and its cash, which no reconciliation can see: the
        stock's buys then wait until one of them is read. A share difference the owner ACCEPTED (audit 8, E9-1)
        makes the check clean and says nothing about the order: accepted while it was only the unread fill, the
        shares were bought a second time. The buys of such a stock wait until its order is read. Buys only: a
        sale, a stop or a cancel never waits for this. What waited is journalled when it changes
        (`md_buys_wait`), for `_unchecked_buys`. An account without the check (research, tests) changes
        nothing.

        E10-1: the check is made too when a due sale may be made already (`_maybe_made`) and the owner's acceptance
        stands for its stock (without one nothing can be left out, and a failed read would hold every buy for
        nothing). Returned for those stocks: the ledger's and the venue's shares, where the check is clean but for the
        accepted difference. This is a pass's ONLY check: the buys it holds and the sales it proves made rest on one
        reading. A second one could succeed where this one failed, and release a buy that no hold was set for."""
        held = {s: q for s, (q, _) in self.account.held(rule).items()}
        due = {t.symbol for t in targets if t.shares > float(held.get(t.symbol, 0.0)) + 1e-9}
        old = {s: sides for s, sides in self._unread_orders(om, session).items() if s in due}
        self.gate.unread = {s: f"an unread buy and an unread sale of {s} from an earlier session: waiting until one "
                               "is read" for s, sides in old.items() if len(sides) == 2}
        wait = dict(self.gate.unread)
        fresh = getattr(self.account, "fresh_reconcile", None)
        took, stands = (getattr(self.account, k, None) for k in ("accepted_shares", "accepted_symbols"))
        maybe = set(self._maybe_made(om, rule, session, targets)) if None not in (fresh, took, stands) else set()
        maybe = maybe & stands() if maybe else maybe
        seen: dict[str, tuple[float, float]] = {}
        if fresh is not None and (maybe or (due and (old or self._recheck_open))):
            got = fresh(sorted(due | maybe))
            self._recheck_open = bool(got)
            accepted = took() if took is not None else {}
            seen = {s: accepted[s] for s in maybe & set(accepted) - set(got)}
            for s in set(accepted) & set(old):
                self.gate.unread.setdefault(s, f"an order of an earlier session in {s} is still unread: the accepted "
                                               "difference may be its fill: waiting until the order is read")
            wait = {**{s: why for s, why in got.items() if s in due}, **self.gate.unread}
        self._note_wait(rule, session, wait)
        return seen

    def _without_made_sales(self, om: OrderManager, rule: str, session: date,
                            targets: Sequence[Target], seen: Mapping[str, tuple[float, float]]) -> list[Target]:
        """Audit 8, E10-1: `targets` without the sales an unread sale of an earlier session has already made: the
        owner accepted the share difference, the ledger still holds the shares, and the same sale went out again
        every day, refused each time with a critical event. Which ones: `_find_made_sales`. In any doubt the sale
        goes, as always. The next session asks again. The answer is journalled when it changes (`md_sales_made`),
        for the rules after this one, the alarms after the window and a restart, and said when it does."""
        try:
            made = self._find_made_sales(om, rule, session, targets, seen)
        except JournalCorrupt:
            raise
        except Exception:
            log.exception("E10-1: the check for sales already made failed: every sale goes out")
            made = {}
        if made != self._made_sales(rule, session):
            if made:  # said first: a crash between the two says it twice, never not at all
                self.event("multi_day_waiting", {
                    "strategy": rule, "session": str(session),
                    "why": f"not sent: the sale of {', '.join(f'{q:g} {s}' for s, q in made.items())}. A sale of an "
                           "earlier session is still unread and at least as many shares are already gone from the "
                           "paper account (difference accepted): it was very likely made"})
            self.journal.append("md_sales_made", {"run_id": self.account.run_id(), "strategy": rule,
                                                  "session": str(session), "made": made})
        return [t for t in targets if t.symbol not in made]

    def _maybe_made(self, om: OrderManager, rule: str, session: date, targets: Sequence[Target]) -> dict[str, float]:
        """E10-1: symbol -> shares of the due sales of `rule` that its OWN unread sale of an earlier session may have
        made: what that sale has not booked covers them. Whole shares: a split's fraction has its own sale
        (`reconcile_targets`)."""
        held = {s: float(q) for s, (q, _) in self.account.held(rule).items()}
        cut = {t.symbol: float(math.floor(held.get(t.symbol, 0.0) - t.shares + 1e-9)) for t in targets}
        unread: dict[str, float] = {}
        for x in om.working():
            if x.strategy == rule and x.side == "sell" and x.purpose != "stop" and ended_with_session(x, str(session)):
                unread[x.symbol] = unread.get(x.symbol, 0.0) + x.left
        return {s: q for s, q in cut.items() if q >= 1 and unread.get(s, 0.0) >= q - 1e-9}

    def _find_made_sales(self, om: OrderManager, rule: str, session: date, targets: Sequence[Target],
                         seen: Mapping[str, tuple[float, float]]) -> dict[str, float]:
        """symbol -> shares of the due sales of `rule` that are already made. Reads nothing from the venue: `seen` is
        what this pass's one check found (`_check_unread`). All of it must hold:

        - this rule's OWN sale of an earlier session is unread, and what it has not booked covers the due sale
          (`_maybe_made`, worked out again: the check can book a fill);
        - the check is clean but for the difference the owner accepted (`seen`), and that difference was worked out on
          the ledger's shares of now (a fill booked during the check, or since a check of the same minute, changes
          them: then nothing is proved);
        - the shares missing at the venue, less those another rule's sale of the stock was left out for today and
          those another rule's open stop may have sold (its fill can be unread too), cover the WHOLE due sale. A sale
          that filled in part leaves fewer missing: the rest is still to be sold."""
        if not seen:
            return {}
        now = self._maybe_made(om, rule, session, targets)
        out: dict[str, float] = {}
        for s in sorted(set(now) & set(seen)):
            ledger, venue = seen[s]
            mine = self.account.ledger_qty(s)
            if mine is None or abs(mine - ledger) > 1e-6:
                continue
            others = sum(m.get(s, 0.0) for r, m in self._all_made_sales(session).items() if r != rule)
            others += sum(x.left for x in om.working()
                          if x.purpose == "stop" and x.side == "sell" and x.symbol == s and x.strategy != rule)
            if ledger - venue - others >= now[s] - 1e-6:
                out[s] = now[s]
        return out

    def _all_made_sales(self, session: date) -> dict[str, dict[str, float]]:
        """rule -> symbol -> shares of its sales left out of `session`'s send as already made (the last answer)."""
        rid = self.account.run_id()
        return {str(b["strategy"]): {str(s): float(q) for s, q in (b.get("made") or {}).items()}
                for b in self._entries("md_sales_made") if b.get("run_id") == rid and b.get("session") == str(session)}

    def _made_sales(self, rule: str, session: date) -> dict[str, float]:
        return self._all_made_sales(session).get(rule, {})

    @staticmethod
    def _unread_orders(om: OrderManager, session: date) -> dict[str, set[str]]:
        """symbol -> the sides of its orders of an earlier session whose end the manager never read (no stops)."""
        old: dict[str, set[str]] = {}
        for x in om.working():
            if x.purpose != "stop" and ended_with_session(x, str(session)):
                old.setdefault(x.symbol, set()).add(x.side)
        return old

    def unread_symbols(self) -> set[str]:
        """The stocks with an unread order of an earlier session now (for the reconciliation's alarm)."""
        return set(self._unread_orders(self.om, self.now().astimezone(NY).date())) if self.om is not None else set()

    def _note_wait(self, rule: str, session: date, wait: Mapping[str, str]) -> None:
        """Audit 8, T8-2: journal which buys wait for a clean check, and why, when that changed (empty: none)."""
        last = self._send_entry(rule, session, "md_buys_wait")
        if wait != ((last or {}).get("wait") or {}):
            self.journal.append("md_buys_wait", {"run_id": self.account.run_id(), "strategy": rule,
                                                 "session": str(session), "wait": dict(wait)})

    def _unchecked_buys(self, session: date) -> None:
        """Audit 8, T8-2: the send window of `session` ended while buys still waited for a clean check
        (`_check_unread`): one critical `multi_day_error` (step `buys_not_checked`) per rule and session, across
        restarts (the journal says it was said). Reads the journal only."""
        now = self.now()
        if now.astimezone(NY) < datetime.combine(session, UNSENT_FROM, tzinfo=NY):
            return
        for r in self.active():
            last = self._send_entry(r.name, session, "md_buys_wait")
            if not last or not last.get("wait") or last.get("said") or self._window_left(now) > 0 \
                    or self._send_entry(r.name, session, "md_sent") is not None:
                continue
            syms = sorted(last["wait"])
            log.error("T8-2: %s, session %s: buys waited to the end of the window: %s", r.name, session, last["wait"])
            self.event("multi_day_error", {
                "step": "buys_not_checked", "strategy": r.name, "session": str(session),
                "symbols": syms[:NOT_TRADABLE_SHOWN], "count": len(syms), "error": last["wait"][syms[0]][:200],
                "action": "these buys were not sent today: an order of an earlier day could not be read, and the "
                          "books could not be matched with the broker's before the send window ended. Sales went "
                          "out. The buys are tried again at the next session once the books match"})
            # E9-2: after the event: an engine that dies between the two says it twice, never not at all
            self.journal.append("md_buys_wait", {**last, "said": True})

    def _refuse_non_tickers(self, rule: str, session: date, planned: dict) -> dict:
        """Audit 3, E-1, the guard before the send: a BUY (a target above the shares held) whose symbol is not a
        ticker (`protocol.is_ticker`; a daily-store key such as `APP@2026-11-05`) is taken out of the plan: never
        journalled as a target, never an order, a quote read or a corporate-action read. It is journalled in
        `not_sent` (reason `not_a_ticker`) and said once per session (`multi_day_not_a_ticker`); the rest of the
        plan goes out. A sale is never touched: what the book holds is sold whatever its name looks like."""
        held = self.account.held(rule)
        bad = sorted({str(x[0]) for x in planned.get("targets") or []
                      if not is_ticker(x[0]) and int(x[1]) > float(held.get(x[0], (0.0, None))[0])})
        if not bad:
            return planned
        if self._said.get(f"{rule}:not_a_ticker") != (str(session), tuple(bad)):
            self._said[f"{rule}:not_a_ticker"] = (str(session), tuple(bad))
            log.error("E-1: %s, session %s: buys refused before the send, their symbols are not tickers: %s", rule,
                      session, bad)
            self.event("multi_day_not_a_ticker", {
                "strategy": rule, "session": str(session), "symbols": bad[:NOT_TRADABLE_SHOWN], "why": NOT_A_TICKER,
                "action": "these buys were not sent: their names are daily-store keys, not tickers the broker "
                          "knows. The rest of the plan goes out. Tell the team: the daily view should never name "
                          "a tradable stock this way"})
        return {**planned, "targets": [x for x in planned["targets"] if str(x[0]) not in bad],
                "not_sent": {**(planned.get("not_sent") or {}), **{x: NOT_A_TICKER for x in bad}}}

    def _refused_sales(self, session: date) -> None:
        """Audit 2, 5.9: after the send window of `session`, every sale (not a stop) whose LAST attempt of the
        session the venue refused (and that was not left out afterwards as already made, E10-1): one
        `multi_day_sale_refused` alarm per session (and per process). The sale is not lost: it is still a target, and
        `_pending` (a part: `_refused_parts`) sends it again at the next session. Nothing is journalled when no sale
        was refused, and nothing is read from the venue."""
        if self._sale_alarm == session or self._window_left(self.now()) > 0:
            return  # before the window ends (or already said)
        last: dict[tuple[str, str], OrderRecord] = {}
        for x in self.orders_of(session):  # the order manager keeps them in the order they were made
            if x.side == "sell":
                last[(x.strategy, x.symbol)] = x
        self._sale_alarm = session
        made = self._all_made_sales(session)
        bad = sorted((k, x) for k, x in last.items() if x.state is St.REJECTED and k[1] not in made.get(k[0], {})
                     and not str(x.reason or "").startswith("lost") and not unproved(x.reason))
        if not bad:
            return
        sales = [[k[0], k[1], x.coid, str(x.reason or "")[:160]] for k, x in bad]
        log.error("audit 2 5.9: sales still refused at the end of the send window of %s: %s", session, sales)
        self.event("multi_day_sale_refused", {"session": str(session), "sales": sales,
                                              "action": "the venue refused these sales at every try of the "
                                                        "window: they are sent again at the next session; "
                                                        "check the reason at the broker"})

    # ---------------------------------------------------------------- the pre-send gate (M9 1.16, issue #441)
    def _sizing_closes(self, rule: str, session: date, symbols: Sequence[str]) -> dict[str, float]:
        """The close each order's shares were sized at: the previous session's raw close from the evening's daily
        view, on today's share basis (a split the ledger booked for today divides it), else the ledger's mark of a
        held name. A stock without either has no entry (the gate then has no move to check). Never raises."""
        out: dict[str, float] = {}
        try:
            prev = self.prev_session(session)
            data = self._view(prev, self.now())
            k, splits = data.index_of(prev), self.account.splits(session)
            for s in symbols:
                j = data._col.get(s)
                px = float(data.raw_c[k, j]) if j is not None else math.nan
                if math.isfinite(px) and px > 0:
                    out[s] = px / float(splits.get(s) or 1.0)
        except Exception as e:
            log.warning("pre-send gate: no daily view of the sizing close (%s): the ledger's marks", e)
        try:
            for s, (_, mark) in self.account.held(rule).items():
                if s in symbols and s not in out and mark is not None and math.isfinite(mark) and mark > 0:
                    out[s] = float(mark)
        except Exception:
            log.exception("pre-send gate: the ledger's marks are unreadable")
        return out

    def _gate_check(self, r: Rule, session: date, targets: Sequence[Target]):
        """The target loop's `presend` for this tick. The quotes are read once, only when the loop has a BUY to
        send (sales go out first and never wait for the read), for every stock of the plan in one request
        (`read_quotes`). Audit 3, E-1: when the venue refuses that request because of one name in it, each stock is
        read on its own, so the others keep their live-quote check. The buys of the stocks that still have no
        quote are withheld (24 Dec 2026), and one `multi_day_error` event (step `presend_quotes`) per session names
        them (`no_quote`); when no stock has one, that is every stock and no buy goes out. Without a
        quote source (replays) there is no per-order gate and every price is the sizing close.

        Audit 4, S-1: then the pass's cash budget (`targets.budget_presend`, execution.CashBudget; the research
        runner calls the same, where its venue makes the cut at the print): each buy, in the plan's order, against
        the run's cash, the session's working sales and buys, less the book's cash floor (`min_cash_pct` of equity),
        priced at the live quote (a buy at the ask, a sale at the bid; else the sizing close). A buy that does not
        fit is cut to the whole shares that do or, with room for none, withheld (Amendment 3's cut at the fill,
        which the paper account does not make: it lends); each such buy is journalled once (`md_withheld`). This
        is `all_levels.allow_leverage: false` (`risk.profiles.allow_leverage`, read at the start; true is
        refused).

        #1201 (audit 4, E-5): the trade-halt feed (`self.halts`), read at most once per pass (`halted`, a sub-step
        of `load` that a sale's check also reaches without the quote read). A stock the feed says is halted now
        (`halted(sym) is True`): its BUY is withheld by `PreSendGate.check(halted=True)` (one `buy_skipped_halted`
        event per stock and session); its SALE is held, never forced: no order, its protective stop stays, and
        the loop asks again at every tick of the window like any withheld order (one `sale_held_halted` event per
        stock and session; still held at the window's end, it is due at the next session, E-11). Unknown (feed
        down, stale, outside its window) or no feed: exactly as before."""
        symbols = sorted({t.symbol for t in targets})
        state: dict = {}
        halt: dict = {}

        def halted(sym: str) -> bool | None:
            if self.halts is None:
                return None
            if "status" not in halt:
                halt["status"] = self._read_halts()
            st = halt["status"]
            try:
                return st.halted(sym) if st is not None else None
            except Exception:
                return None

        def load() -> None:
            if state:
                return
            halted("")  # the pass's one read of the halt feed
            state["closes"] = self._sizing_closes(r.name, session, symbols)
            state["cap"], state["floor"], state["quotes"] = None, 0.0, {}
            state["ceiling"], state["unread"], state["equity"] = None, None, None
            state["limits"] = None
            state["not_paper"] = self._relaxed_not_paper(r, session)
            state["sectors"] = self._send_sectors(session)
            state["session"], state["book_closes"] = session, {}
            try:
                lim, eq = r.builder.limits, float(self.account.equity())
                if not (math.isfinite(eq) and eq > 0):
                    raise ValueError(f"the equity read is {eq}")
                state["cap"] = eq * float(lim.max_name_pct) / 100 * (1 + self.presend_gate.collar)
                state["floor"] = eq * float(lim.min_cash_pct) / 100
                # M38 B3 (#1907): the run's ceiling set (a Custom run on paper: CUSTOM_PAPER_CEILINGS)
                state["ceil"] = getattr(r.builder, "ceilings", None) or BOOK_HARD_CEILINGS
                # audit A3, D1: the run's own caps (level or Custom) with the day's allowance, inside those ceilings
                state["limits"] = send_limits(lim, state["ceil"])
                state["ceiling"] = eq * float(state["limits"].max_name_pct) / 100  # audit 6, R6-1
                state["equity"] = eq  # readable; the book's limits use the equity at send prices (`_book_room`)
            except Exception as e:
                # audit 6, R6-4: no cap and no floor is no check: every BUY of this pass is withheld (sales go on)
                log.exception("pre-send gate: the book's limits or equity are unreadable: no buy this pass")
                state["unread"] = f"{type(e).__name__}: {e}"[:160]
                if self._said.get(f"{r.name}:limits") != str(session):  # once per session, not per tick
                    self._said[f"{r.name}:limits"] = str(session)
                    self.event("multi_day_error", {
                        "step": "presend_limits", "strategy": r.name, "session": str(session),
                        "error": state["unread"],
                        "action": "no buy is sent while the equity or the book's limits cannot be read (the value "
                                  "cap and the cash floor need them); sales still go; asked again at every tick, "
                                  "carried to the next session if the window ends first"})
            else:
                self._said.pop(f"{r.name}:limits", None)
            if self.quotes is None:
                return
            asked = self.now()
            state["quotes"], unread, why = read_quotes(self.quotes, symbols)
            state["read_at"] = {x: asked for x in symbols if x not in unread}  # E3: `_refresh_quotes`
            self._note_no_quotes(r.name, session, targets, state["quotes"], unread, why)
            self._keep_quotes(r.name, session, state["quotes"])

        def gate(t: Target, side: str, qty: float) -> str | None:
            if side != "buy":
                return None  # the gate withholds no sale, and a sale never waits for the quote read (QA-Ops, #490)
            stop = halted(t.symbol) is True  # #1201: unknown (None) is not a halt
            load()
            if state["not_paper"] and not stop:  # #1907: relaxed limits never buy on a broker not proven paper
                return f"{WITHHELD}the book's limits are relaxed and the broker is not proven paper: no buy this pass"
            if state["unread"] is not None and not stop:  # audit 6, R6-4: fail closed for a buy
                return (f"{WITHHELD}the book's equity or limits cannot be read ({state['unread']}): no value cap "
                        "and no cash floor, so no buy this pass")
            if self.quotes is None:
                why = self.presend_gate.check(side, qty, close=None, quote=None, now=self.now(), halted=True) \
                    if stop else None
            else:
                if not stop:
                    self._refresh_quotes(t, targets, state)
                why = self.presend_gate.check(side, qty, close=state["closes"].get(t.symbol),
                                              quote=quote_from_alpaca(state["quotes"].get(t.symbol)), now=self.now(),
                                              max_value=state["cap"], halted=stop)
            if stop:
                body = self._halt_once("buy", r.name, session, t.symbol, halt.get("status"),
                                       "the buy is not sent while the stock is halted; asked again at the next "
                                       "tick, carried to the next session if the window ends first")
                if body is not None:
                    self.event("buy_skipped_halted", body)
            return why

        def price(sym: str, side: str) -> float | None:
            load()
            q = quote_from_alpaca(state["quotes"].get(sym))
            px = (q.ask if side == "buy" else q.bid) if q is not None else None
            if px is not None and math.isfinite(px) and px > 0:
                return float(px)
            px = state["closes"].get(sym)
            if px is None:  # a working order of a stock outside this plan: the ledger's mark
                mark = self.account.held(r.name).get(sym, (0.0, None))[1]
                px = float(mark) if mark is not None else None
            return px

        def floor() -> float:
            load()
            return state["floor"]

        check = None

        def presend(t: Target, side: str, qty: float):
            nonlocal check
            if side != "buy":
                if halted(t.symbol) is True:  # #1201: held, never forced into a halted stock; asked again next tick
                    t.meta["presend"] = {"v": 1, "side": side, "qty": float(qty), "result": "held",
                                         "checks": {"halt": self._halt_check(halt.get("status"), True)}}
                    body = self._halt_once("sell", r.name, session, t.symbol, halt.get("status"),
                                           "the sale is held while the stock is halted and sent at the first tick "
                                           "after it trades again (never forced); still held at the window's end, "
                                           "it is due at the next session")
                    if body is not None:
                        self.event("sale_held_halted", body)
                    return SALE_HELD_HALTED
                t.meta["presend"] = {"v": 1, "side": side, "qty": float(qty), "result": "pass",
                                     "checks": {"sale": "a sale is never withheld"}}
                return None
            if check is None:
                check = budget_presend(self.om, str(session), cash=self.account.cash, floor=floor(), price=price,
                                       gate=gate)
            why = check(t, side, qty)
            if why is None or isinstance(why, CashCut):
                # audit 6, R6-1 (#1559): the book's limits (name, gross with the cash floor, overnight, sector) on
                # the finished book at send-time prices, through the risk gate (gate.book_room)
                n = why.shares if isinstance(why, CashCut) else qty
                room, what = self._book_room(t.symbol, state, price)
                over = name_ceiling_cut(n, price(t.symbol, "buy"), room, what)
                if over is not None:
                    # audit A3, D1: like the cash (R6-2), a sale still working makes no room until it fills; a buy
                    # that fits once it has waits whole for the next tick instead of being cut now
                    later, _ = self._book_room(t.symbol, state, price, sold=True)
                    if name_ceiling_cut(n, price(t.symbol, "buy"), later, what) is None:
                        over = (f"{WITHHELD}{what} limit: no room for {float(n):g} shares until the working sales "
                                f"fill (room ${max(room or 0.0, 0.0):,.0f} now)")
                why = over if over is not None else why
            t.meta["presend"] = self._verdict(t.symbol, qty, why, state, check.budget.last)
            if self.halts is not None:
                t.meta["presend"]["checks"]["halt"] = self._halt_check(halt.get("status"), halted(t.symbol))
            return why

        return presend

    def _note_no_quotes(self, rule: str, session: date, targets: Sequence[Target], quotes: Mapping[str, dict],
                        unread: Mapping[str, str], why: str | None) -> None:
        """24 Dec 2026: one `multi_day_error` event (a critical alarm; step `presend_quotes`) per session when the read
        failed for a buy, or the feed gave no usable quote for any stock of the plan and `NO_QUOTES_BUYS` buys or more
        wait for one. One more only when it was some stocks and is now all. Only the buys still to make are counted and
        named (a sale needs no quote). Fewer stocks the feed simply has no quote for are no failure of the feed: each
        held buy and its reason are in `md_withheld` and the `multi_day_orders` event."""
        held = self.account.held(rule)
        buys = {t.symbol for t in targets if t.shares > held.get(t.symbol, (0.0, None))[0] + 1e-9}
        got = {t.symbol: quote_from_alpaca(quotes.get(t.symbol)) for t in targets if t.symbol not in unread}
        ok = {x for x, q in got.items() if q is not None and q.usable}
        failed = {x: w for x, w in unread.items() if x in buys}
        none = failed | {x: "the feed has no ask" for x in buys & got.keys() - ok}
        every = not ok and bool(failed or len(none) >= NO_QUOTES_BUYS)
        if not every:
            none = failed
        if not none or self._said.get(f"{rule}:quotes_all") == str(session) \
                or (not every and self._said.get(f"{rule}:quotes") == str(session)):
            return
        self._said[f"{rule}:quotes_all" if every else f"{rule}:quotes"] = str(session)
        self.event("multi_day_error", {
            "step": "presend_quotes", "strategy": rule, "session": str(session),
            "error": why or f"no ask for {len(none)} of {len(buys)} buys",
            "no_quote": {x: w[:120] for x, w in sorted(none.items())[:NOT_TRADABLE_SHOWN]},
            "action": ("no buy is sent while the feed has no price quote for any stock" if every else
                       f"{len(none)} of {len(buys)} buys without a price quote (named in no_quote) are held; the "
                       "others are checked at their live quotes")
            + "; sales still go; asked again at every tick, carried to the next session if the window ends first"})

    def _refresh_quotes(self, t: Target, targets: Sequence[Target], state: dict) -> None:
        """Engine audit A2, E3: a pass reads its quotes once and its last orders can leave minutes later. Before the buy
        of `t` is judged, a quote read more than `PRESEND_REFRESH_S` ago is read again, with those of the next stocks of
        the plan (one request, at most `PRESEND_REFRESH_BATCH` stocks). Bounded: a pass spends at most
        `PRESEND_REFRESH_TOTAL_S` on it, and a read that failed is not tried again for `PRESEND_REFRESH_S`: the
        quote it had stays, under the gate's own age limit. An answer without a usable quote for a stock leaves it the
        old one too, while that is under the limit (`_kept_quote`). Never before a sale still to come in the plan:
        that sale would wait for it."""
        now, read_at = self.now(), state["read_at"]
        old = {x for x, at in read_at.items() if (now - at).total_seconds() > PRESEND_REFRESH_S}
        if t.symbol not in old or now < state.get("refresh_from", now) \
                or state.get("refresh_s", 0.0) + PRESEND_QUOTE_DEADLINE_S > PRESEND_REFRESH_TOTAL_S:
            return
        rest = list(targets)[next((i for i, x in enumerate(targets) if x.symbol == t.symbol), 0):]
        held = self.account.held(t.strategy)
        if any(x.shares < held.get(x.symbol, (0.0, None))[0] - 1e-9 for x in rest):
            return
        batch = [x.symbol for x in rest if x.symbol in old][:PRESEND_REFRESH_BATCH]
        try:
            got = dict(self.quotes(batch) or {})
        except Exception as e:
            log.warning("pre-send gate: %d quotes could not be read again (%s): the ones read before stay",
                        len(batch), str(e)[:200])
            state["refresh_from"] = self.now() + timedelta(seconds=PRESEND_REFRESH_S)
        else:
            for x in batch:
                read_at[x] = now
                state["quotes"][x] = self._kept_quote(state["quotes"].get(x), got.get(x))
        state["refresh_s"] = state.get("refresh_s", 0.0) + max((self.now() - now).total_seconds(), 0.0)

    def _kept_quote(self, old, new):
        """The row a refreshed stock goes on with: the new one, unless it has no ask and the old one has and is still
        inside the pre-send gate's age limit (an empty answer is no news about the price)."""
        q, was = quote_from_alpaca(new), quote_from_alpaca(old)
        if (q is None or not q.usable) and was is not None and was.usable \
                and (self.now() - was.ts).total_seconds() <= self.presend_gate.max_age_s:
            return old
        return new

    def _send_sectors(self, session: date) -> dict[str, str | None] | None:
        """#1559: symbol -> sector of the evening's daily view the plan was sized on (Amendment 4's map; a stock
        without one is its own sector). None when the view cannot be read: the book check then withholds buys."""
        try:
            return dict(self._view(self.prev_session(session), self.now()).sector)
        except Exception as e:
            log.warning("pre-send gate: no daily view for the sector map (%s): no buy this pass", str(e)[:200])
            return None

    def _unbooked(self) -> list[tuple[str, str, float, float]]:
        """Audit A3, D1: (symbol, side, shares filled at the venue the ledger has not booked, shares still to fill) of
        each order of this manager that counts at the send: working or finished with fills on their way (stops: what
        they filled). An order that ended with an earlier session has nothing left to fill. As `budget_presend`."""
        out, seen = [], set()
        for o in [*self.om.working(), *getattr(self.om, "settling", {}).values()]:
            if o.coid in seen:
                continue
            seen.add(o.coid)
            done = max(float(o.cum) - max(float(o.booked), float(o.waived)), 0.0)
            ended = not o.open or o.purpose == "stop" or ended_with_session(o, str(self.now().astimezone(NY).date()))
            out.append((o.symbol, o.side, done, 0.0 if ended else max(float(o.left) - done, 0.0)))
        return out

    def _book_room(self, sym: str, state: dict, price, sold: bool = False) -> tuple[float | None, str]:
        """Audit 6, R6-1 (#1559): (the $ `sym` may still take, the binding limit) under the book's limits at the send
        (risk/gate.book_room at `state["limits"]`, gate.send_limits: the run's own caps plus the day's allowance,
        inside the hard ceilings; audit A3, D1: before, the hard ceilings alone) of the equity now: the ledger's cash
        plus the held shares at the book's own prices, which is the last close's equity plus their move since their
        marks and the day's booked fills (audit A3, D1b: against the last close's equity a full Balanced book on a
        +1.7% day was over its cap by the day's rise alone, and the plan's buys were cut). A doubtful price never
        makes room (`_held_prices`).
        `sold`: with the working sales counted as filled (for the question "does it fit once they are"); shares a
        sale has filled and the ledger has not booked are gone either way, and a buy's are held.
        The book: every rule's shares and every working buy, priced as the buy is (the quote,
        else the sizing close) or else at the ledger's mark. #1782 (seed 162): a stock with none of these (held, not
        in this pass's plan, its mark bad) counts at the higher of its last close in the daily view and its cost
        (gate.held_value), so it does not stop the other buys. (None, ...) when the buy itself cannot be valued (the
        gate withholds a buy without its equity; no price: the cash budget). Fail closed: a holding nothing bounds
        (no price, no last close, no cost) or an unreadable sector map gives no room."""
        px = price(sym, "buy")
        if state.get("equity") is None or px is None:
            return None, "name"
        lots: list[tuple[str, float]] = []  # what the ledger's cash has paid for: (symbol, shares)
        shares: dict[str, float] = {}
        marks: dict[str, float] = {}
        costs: dict[str, float] = {}
        read_costs = getattr(self.account, "costs", None)  # optional: symbol -> average cost of a rule's sleeve
        for r in self.rules:
            for s, (q, mark) in self.account.held(r.name).items():
                shares[s] = shares.get(s, 0.0) + float(q)
                lots.append((s, float(q)))
                if mark is not None and math.isfinite(mark) and mark > 0:
                    marks.setdefault(s, float(mark))
            if read_costs is not None:
                try:
                    for s, c in (read_costs(r.name) or {}).items():
                        if c is not None and math.isfinite(c) and c > 0:
                            costs[s] = max(costs.get(s, 0.0), float(c))
                except Exception:
                    log.exception("pre-send gate: the ledger's costs are unreadable")
        for s, side, done, left in self._unbooked():
            if side == "buy":
                shares[s] = shares.get(s, 0.0) + done + left
            elif s in shares:
                shares[s] = max(shares[s] - done - (left if sold else 0.0), 0.0)
        book: dict[str, float] = {}
        now = {s: self._held_prices(state, s, price(s, "buy") or marks.get(s),
                                      marks.get(s) or costs.get(s)) for s in shares}
        unpriced: list[str] = []
        for s, q in shares.items():
            if q <= 1e-9:
                continue
            p = now[s][1]
            if p is None:
                unpriced.append(s)
            else:
                book[s] = q * float(p)
        if unpriced:
            closes = self._book_closes(state, unpriced)
            for s in unpriced:
                v = held_value(shares[s], None, closes.get(s), costs.get(s))
                if v is None:
                    return 0.0, f"book (no price for {s})"
                book[s] = v
                now[s] = (min(x for x in (closes.get(s), costs.get(s)) if x is not None), None)
        if state.get("sectors") is None:
            return 0.0, "sector (no sector map)"
        eq = float(self.account.cash()) + sum(q * float(now[s][0] or 0.0) for s, q in lots)
        room, rule = book_room(sym, eq, book, state["sectors"], state.get("limits") or BOOK_HARD_CEILINGS)
        return room, rule.removesuffix("_pct")

    def _held_prices(self, state: dict, sym: str, px: float | None, base: float | None) -> tuple:
        """Audit A3, D1b: the prices a held stock counts at in `_book_room`: (in the equity, in the book). `px`: the
        send's price of it (`price`: the ask, else the sizing close or the mark). `base`: its last close mark, or the
        cost of shares bought today. A quote the pre-send gate would take for a buy (both sides, fresh, inside the
        collar from `base`): the book at `px`, the equity at the side nearest `base` (`base` itself between the two:
        one far side of one exchange's book is no gain). Any other price is doubtful: the equity takes the lower of
        it and `base`, the book the higher, so it can only leave less room. (None, None): no price at all."""
        if px is None or base is None:
            return px, px
        q = quote_from_alpaca((state.get("quotes") or {}).get(sym))
        if q is not None and q.two_sided and q.bid <= q.ask \
                and self.presend_gate.check("buy", 0.0, close=base, quote=q, now=self.now()) is None:
            return min(max(base, float(q.bid)), float(q.ask)), px
        return min(px, base), max(px, base)

    def _relaxed_not_paper(self, r: Rule, session: date) -> bool:
        """M38 B3 (#1907, QA-Ops on #1935): asked again at every send pass, not only at the session open: a book on
        the relaxed ceilings (`gate.CUSTOM_PAPER_CEILINGS`) and a broker that is not provably paper. True withholds
        every buy of the pass (sales go on), with one `multi_day_error` per rule and session. A check that fails
        counts as not paper."""
        from kaibot.engine import profile_limits
        from kaibot.risk.gate import CUSTOM_PAPER_CEILINGS

        if getattr(r.builder, "ceilings", None) is not CUSTOM_PAPER_CEILINGS:
            return False
        try:
            if profile_limits.broker_is_paper(self.broker):
                return False
        except Exception:
            log.exception("the paper check at the send failed: no buy this pass")
        if self._said.get(f"{r.name}:paper") != str(session):
            self._said[f"{r.name}:paper"] = str(session)
            self.event("multi_day_error", {
                "step": "presend_paper", "strategy": r.name, "session": str(session),
                "error": "the book's limits are relaxed (a Custom profile) and the broker is not proven paper",
                "action": "no buy is sent; sales still go; asked again at every pass"})
        return True

    def _book_closes(self, state: dict, symbols: Sequence[str]) -> dict[str, float]:
        """#1782: the previous session's raw close of each of `symbols` from the evening's daily view, on today's
        share basis (as `_sizing_closes`), for a holding the send has no price for. Read once per pass and kept in
        `state`. A stock without one has no entry; never raises."""
        have = state.setdefault("book_closes", {})
        want = [s for s in symbols if s not in have]
        session = state.get("session")
        if want and session is not None:
            try:
                prev = self.prev_session(session)
                data = self._view(prev, self.now())
                k, splits = data.index_of(prev), self.account.splits(session)
                for s in want:
                    j = data._col.get(s)
                    px = float(data.raw_c[k, j]) if j is not None else math.nan
                    if math.isfinite(px) and px > 0:
                        have[s] = px / float(splits.get(s) or 1.0)
            except Exception as e:
                log.warning("pre-send gate: no daily view for the book's last closes (%s)", str(e)[:200])
        return {s: have[s] for s in symbols if s in have}

    def _read_halts(self):
        """#1201: the trade-halt feed's status now (HaltStatus), or None when the read itself failed (unknown). The
        real feed never raises, fetches at most once a minute and only inside its source's window (09:25 ET to five
        minutes after the close), which holds the send window."""
        try:
            return self.halts.read(self.now())
        except Exception as e:
            log.warning("trade halts: the feed's read failed (%s): unknown, nothing changes", str(e)[:200])
            return None

    @staticmethod
    def _halt_check(status, halted: bool | None) -> dict:
        """#1201: the halt check of an order's pre-trade verdict (S-2)."""
        as_of = getattr(status, "as_of", None)
        out: dict = {"halted": halted, "as_of": as_of.isoformat() if as_of is not None else None}
        if halted is None:
            out["why"] = (getattr(status, "why", "") or "unknown")[:120]
        return out

    def _halt_once(self, side: str, rule: str, session: date, symbol: str, status, action: str) -> dict | None:
        """#1201: the body of a halt event (`buy_skipped_halted`, `sale_held_halted`), once per (side, session,
        stock) in this process; None when already said."""
        key = (side, str(session), symbol)
        if key in self._halt_said:
            return None
        self._halt_said.add(key)
        as_of = getattr(status, "as_of", None)
        return {"strategy": rule, "session": str(session), "symbol": symbol,
                "feed_as_of": as_of.isoformat() if as_of is not None else None, "action": action}

    def _verdict(self, sym: str, qty: float, why, state: dict, cash: dict | None) -> dict:
        """Audit 4, S-2: a buy's pre-trade verdict, kept in its order's meta (journalled with its `om_intent`, so
        every live multi-day order has one): which checks ran and their numbers. `quote`: the per-order gate
        (execution.PreSendGate: halted or stale quote, the 10% collar from the sizing close, the value cap; absent
        without a quote source); `cash`: the pass's cash budget (execution.CashBudget). The checks the target loop
        made before (pause and kill, reconciliation, unconfirmed orders, data checks) passed, or no order would
        follow. `result`: pass, cut (CashCut: fewer shares go out) or withheld (no order; `md_withheld`). Never
        raises."""
        try:
            out: dict = {"v": 1, "side": "buy", "qty": float(qty),
                         "result": "cut" if isinstance(why, CashCut) else "withheld" if why else "pass",
                         "checks": {}}
            if why:
                out["why"] = str(getattr(why, "why", why))[:160]
            close = (state.get("closes") or {}).get(sym)
            if self.quotes is not None:
                q = quote_from_alpaca((state.get("quotes") or {}).get(sym))
                ref = None
                qd: dict = {"close": close, "collar_pct": 100 * self.presend_gate.collar,
                            "cap": None if state.get("cap") is None else round(float(state["cap"]), 2)}
                if q is not None:
                    qd.update(bid=q.bid, ask=q.ask, age_s=round((self.now() - q.ts).total_seconds(), 1))
                    sides = q.sides()
                    if sides:
                        ref = min(sides, key=lambda x: abs(x - close)) if close else sum(sides) / len(sides)
                else:
                    qd["quote"] = "none: the buy is held"
                ref = ref if ref is not None else close
                if ref is not None and close:
                    qd["move_pct"] = round(100 * (ref / close - 1), 3)
                if ref is not None:
                    qd["value"] = round(float(qty) * ref, 2)
                out["checks"]["quote"] = qd
            if cash is not None:
                out["checks"]["cash"] = cash
            return out
        except Exception:
            log.exception("pre-send verdict unreadable")
            return {"v": 1, "side": "buy", "qty": float(qty), "result": "unknown"}

    def _note_withheld(self, rule: str, session: date, rid: int, withheld) -> list[list]:
        """Journal each withheld buy once per (rule, session, stock, side) (`md_withheld`: the record for the
        review of the gate's reasons) and return [[symbol, why]] for the orders event."""
        out = [[k[1], why[:160]] for k, _, why in withheld]
        if not out:
            return out
        if self._withheld is None:
            self._withheld = {(b.get("strategy"), b.get("session"), b.get("symbol"), b.get("side")): str(b.get("why"))
                              for b in self._entries("md_withheld")}
        plan = self._send_entry(rule, session) or {}
        for (_, sym), side, why in withheld:
            held = float(self.account.held(rule).get(sym, (0.0, None))[0])
            target = next((int(q) for s, q, _, _ in plan.get("targets", []) if s == sym), None)
            key = (rule, str(session), sym, side)
            if key in self._withheld:
                continue
            self._withheld[key] = why
            self.journal.append("md_withheld", {"run_id": rid, "strategy": rule, "session": str(session),
                                                "symbol": sym, "side": side, "target": target, "held": held,
                                                "why": why[:160]})
            self._note_held_again(rule, session, sym, side, why)
        return out

    def _note_held_again(self, rule: str, session: date, sym: str, side: str, why: str) -> None:
        """One log warning (no alarm; no registered event says this) when a buy is held for the same quote reason in
        `HELD_AGAIN` sessions in a row and was not sent in the ones before: the feed may never quote the stock. Said at
        the third session, not again at the fourth. For the record. Never raises."""
        try:
            reason = next((x for x in QUOTE_REASONS if why.startswith(WITHHELD + x)), None)
            if reason is None:
                return

            def held(day: date) -> bool:
                return (self._withheld or {}).get((rule, str(day), sym, side), "").startswith(WITHHELD + reason) \
                    and not any(x.strategy == rule and x.symbol == sym and x.side == side for x in self.orders_of(day))

            days = [session]
            for _ in range(HELD_AGAIN):
                days.append(self.prev_session(days[-1]))
            if all(held(d) for d in days[1:-1]) and not held(days[-1]):
                log.warning("%s: the buy of %s is held for the same reason (%s) in %d sessions in a row, since %s",
                            rule, sym, reason, HELD_AGAIN, days[-2])
        except Exception:
            log.exception("the sessions a buy was held before could not be read (its hold stands)")

    # ---------------------------------------------------------------- the pre-open review (#131, off by default)
    def _window_left(self, now: datetime) -> float:
        """Seconds left in today's send window (15:57 ET, or the early close minus 3 minutes)."""
        et = now.astimezone(NY)
        end = datetime.combine(et.date(), self.send_until(et.date()), tzinfo=NY)
        return (end - et).total_seconds()

    def _review_cut(self, rule: str, session: date, rid: int) -> None:
        """Backend-quant key on #248: a review still running this close to the end of the send window must not
        hold back the rule's SALES (the send waits for the whole plan). It is journalled as a timeout: fail closed,
        no buys this session, sales go out now. A late outcome from the worker is ignored (the journal's wins)."""
        from kaibot.agents.preopen_daily import EVENT, event_body

        rec = {"run_id": rid, "strategy": rule, "session": str(session), "status": "timeout",
               "error": f"still running {REVIEW_WAIT_UNTIL_S:.0f} s before the send window closes: no buys, sales "
                        "go out", "verdicts": {}, "answer": None, "latency_ms": None, "cost_usd": 0.0, "arms": {},
               "candidates": [], "targets": [], "vetoed": [], "downgraded": [], "allowed": [],
               "pass_through": False}
        self.journal.append("md_review", rec)
        self.event(EVENT, event_body(rec))

    def _review_record(self, rule: str, session: date) -> dict | None:
        """The journalled `md_review` of (rule, session), collecting a finished one first (journal, then event)."""
        rec = self._send_entry(rule, session, "md_review")
        if rec is not None or self.review is None:
            return rec
        rec = self.review.collect(rule, session)
        if rec is not None:
            from kaibot.agents.preopen_daily import EVENT, event_body

            self.journal.append("md_review", rec)
            self.event(EVENT, event_body(rec))
        return rec

    def _reviewed(self, r: Rule, session: date, rid: int, planned: dict) -> dict | None:
        """The plan with the review's verdicts applied, or None while the review runs (it is started here when the
        pre-open step did not, e.g. an engine started after 09:31)."""
        from kaibot.agents.preopen_daily import reviewed_plan

        held = self.account.held(r.name)
        rec = self._review_record(r.name, session)
        if rec is None and self._window_left(self.now()) <= REVIEW_WAIT_UNTIL_S:
            # QA-Ops key on #248: no review yet and too close to the window's end to wait for one (an engine started
            # in the last minutes, whose next tick may be past the window): no call is started, the review is a
            # timeout (no buys) and the sales go out on this tick
            self._review_cut(r.name, session, rid)
            rec = self._review_record(r.name, session)
        if rec is None:
            if not self.review.pending(r.name, session):
                dec = self._decision_for(r.name, session)
                tl = target_from_json(dec["target"]) if dec is not None else None
                self.review.submit(r.name, session, planned, tl, held, self.now(), rid)
            rec = self._review_record(r.name, session)  # an inline review (replays) is done now
            if rec is None:
                return None
        return reviewed_plan(r.name, planned, held, rec)[0]

    # ---------------------------------------------------------------- the shadow review (#310, off by default)
    def _shadow_observe(self, rule: str, session: date, rid: int, planned: dict) -> None:
        """Hand the journalled plan to the shadow observer (a deep copy is taken there). Never raises."""
        if self.shadow is None:
            return
        try:
            if self._send_entry(rule, session, "md_review_shadow") is not None or self.shadow.pending(rule, session):
                return
            dec = self._decision_for(rule, session)
            tl = target_from_json(dec["target"]) if dec is not None else None
            self.shadow.observe(rule, session, planned, tl, self.account.held(rule), self.now(), rid)
        except Exception:
            log.exception("shadow pre-open review not started (no effect on the plan or the orders)")

    def _shadow_collect(self) -> None:
        """Journal every finished shadow record once (`md_review_shadow`) and send its event. Never raises."""
        if self.shadow is None:
            return
        try:
            from kaibot.agents.preopen_shadow import ALARM_EVENT, EVENT, KIND, alarm_event, event_body

            for rule, session in self.shadow.finished():
                rec = self.shadow.collect(rule, date.fromisoformat(session))
                if rec is None or self._send_entry(rule, date.fromisoformat(session), KIND) is not None:
                    continue
                self.journal.append(KIND, rec)
                self.event(EVENT, event_body(rec))
                alarm = alarm_event(rec)  # A6-4 (#1704): failed ALARM_AFTER sessions in a row: a health event
                if alarm is not None:
                    self.event(ALARM_EVENT, alarm)
        except Exception:
            log.exception("shadow pre-open record not journalled (no effect on the plan or the orders)")

    def note_final(self) -> None:
        """#311: the engine is stopping. From the close on, today's note is written now if it was not yet (the last
        tick may come before NOTE_FROM); it changes nothing else. Never raises."""
        self._note_step(final=True)

    def _note_step(self, final: bool = False) -> None:
        """#311: start the day's plain-words report once and journal it (`daily_note`) with its event. Never raises."""
        if self.note is None:
            return
        try:
            from kaibot.agents.daily_note import EVENT, KIND, event_body

            # third audit, W-5: the note says "equity at the last close". While that close stands on provisional
            # marks (the last minute bar; its official close is booked half an hour after the session) the note
            # waits, so its figure is the official one. Not at the engine's stop: then it is written as it is.
            waits = getattr(self.account, "close_provisional", None)
            if not final and waits is not None and waits():
                return
            for rec in self.note.tick(self, final=final):
                if any(b.get("session") == rec.get("session") for b in self._entries(KIND)):
                    continue
                self.journal.append(KIND, rec)
                self.event(EVENT, event_body(rec))
            self._note_corrections()
        except Exception:
            log.exception("daily note not journalled (no effect on trading)")

    def _note_corrections(self) -> None:
        """The book figures of a written note follow the ledger's close of its session, the one source `ledger_day`
        is written from. A note written from a close that was later marked again at its official closes (W-5: at
        the engine's stop before the official close, or by a release without the wait) gets one corrected record,
        journalled with its event, once that close is official. Idempotent: the corrected record states the close."""
        figures = getattr(self.account, "close_figures", None)
        if figures is None:
            return
        from kaibot.agents.daily_note import EVENT, KIND, book_of, corrected, event_body

        latest: dict[str, dict] = {}
        for b in self._entries(KIND):
            latest[str(b.get("session"))] = b
        for session, rec in sorted(latest.items()):
            had = book_of(rec)
            got = figures(session)  # (equity, cash) of the session's official close; None: none, or provisional
            if had is None or got is None:
                continue
            eq, cash = round(float(got[0]), 2), round(float(got[1]), 2)
            if abs(had[0] - eq) < 0.005 and (had[1] is None or abs(had[1] - cash) < 0.005):
                continue
            new = corrected(rec, eq, cash, self.now())
            self.journal.append(KIND, new)
            self.event(EVENT, event_body(new))
            log.info("daily note of %s corrected to the official close: equity %s -> %s", session, had[0], eq)

    def preopen(self) -> list[str]:
        """#131: from 08:30 ET until 09:31 ET, start the review of each rule's plan for today's
        session and journal finished reviews. Nothing at all when the review is off. Returns the rules started."""
        if self.review is None or not self.review.enabled:
            return []
        now = self.now()
        et = now.astimezone(NY)
        if not (PREOPEN_FROM <= et.time() < PREOPEN_UNTIL):
            return []
        rid = self.account.run_id()
        if rid is None or self.account.book_ended() or self._manager() is None:
            return []
        session = et.date()
        if self._preopen_day != session:  # one calendar read per day: is today a session?
            try:
                self._preopen_day, self._preopen_ok = session, self.next_session(self.prev_session(session)) == session
            except Exception:
                return []  # unreadable: the send step starts the review instead
        if not self._preopen_ok:
            return []
        started = []
        for r in self.active():
            if self._send_entry(r.name, session) is not None or self._review_record(r.name, session) is not None:
                continue
            if self.review.pending(r.name, session):
                continue
            planned = self._plan(r, session, rid)
            if planned is None:
                continue
            self._reviewed(r, session, rid, planned)  # started (an inline review is journalled at once)
            started.append(r.name)
        return started

    def _release_failsafe_stops(self) -> None:
        """Audit 6, E36-2 (#1539): a stop the watchdog or the dead-man placed on a rule whose pre-registration has
        none (`exit_kind` "target_list") is cancelled at the first sync after the engine is ticking again (a start,
        or the end of a silent spell), at any time of day, then looked for again every RELEASE_EVERY. Before, only
        the send step cancelled them (15:50-15:57 ET, and only before that session's send was done), so a stop
        placed during a two-minute stall rested overnight or over a weekend, an exit the rule does not have. The gate
        is not touched here: the send's own call still holds a stuck name's buy back."""
        now = self.now()
        if self._released is not None and now - self._released < RELEASE_EVERY:
            return
        if self.stops is None or self._manager() is None:
            return
        self._released = now
        session = now.astimezone(NY).date()
        for r in self.active():
            if exit_kind(r.name) == "target_list":
                self._drop_failsafe_stops(r.name, session, gate=False)

    def _drop_failsafe_stops(self, rule: str, session: date, gate: bool = True) -> set[str]:
        """QA-Ops review of #207: a stop the watchdog or the dead-man placed while the engine was silent (hung, not
        restarted) is adopted into the order manager and, because the rule's pre-registration has no stop
        (`PREREG_STOP_ATR`), cancelled, before anything is sent: it would hold the shares of a sale and make
        Alpaca refuse a buy of the same stock (wash trade). Returns the symbols whose stop is still open (or not
        confirmed yet): empty once no such stop is open (or none existed).
        Audit 3 (#822, #831): only those symbols wait for their stop's cancel; the rest of the send goes out (one
        cancel the venue keeps losing held back the whole send, its other sales and buys included)."""
        sleeves = {(rule, s): q for s, (q, _) in self.account.held(rule).items()}
        if not sleeves:
            return set()
        if self.stops.adopt(sleeves, str(session)) is None and gate:
            # open orders unreadable: a fail-safe stop the manager does not know yet cannot be adopted (nor
            # cancelled) now, so the buys wait; the sales go out (a stop still holding the shares makes the venue
            # refuse a sale: nothing to double, sent again at the next tick)
            self.gate.open_unread = True
        left, stuck = [], set()
        for key in sleeves:
            for x in self.stops.stops_of(key):
                if x.state in UNCONFIRMED:
                    left.append(x.coid)
                    stuck.add(key[1])
                    continue
                if x.state is not St.PENDING_CANCEL and x.order_id is not None:
                    self.om.cancel(x.coid)
                if x.open:
                    left.append(x.coid)
                    stuck.add(key[1])
        if left:
            said = repr(left)
            if self._said.get(f"{rule}:stops") != said:
                self._said[f"{rule}:stops"] = said
                self.event("multi_day_stops_cancelled", {"strategy": rule, "session": str(session), "coids": left,
                                                         "why": "the rule has no stop: a fail-safe stop is cancelled "
                                                                "before the rule's orders go out",
                                                         "held": sorted(stuck)})
        return stuck

    def _note_open_unread(self, rule: str, session: date) -> None:
        """One `multi_day_waiting` event per spell of unreadable open orders (not one per tick)."""
        key, was = f"{rule}:open_unread", self._said.get(f"{rule}:open_unread")
        if not self.gate.open_unread:
            self._said.pop(key, None)
            return
        if was == str(session):
            return
        self._said[key] = str(session)
        log.warning("%s: open orders unreadable in the send of %s: sales go out, buys wait", rule, session)
        self.event("multi_day_waiting", {"strategy": rule, "session": str(session), "why": OPEN_UNREAD})

    def _not_judged(self, r: Rule, rid: int, closed: date, data: DailyData, lots: Mapping[str, tuple],
                    failed: Mapping[str, str], odd: Mapping[str, tuple[bool, str]]) -> dict[str, str]:
        """The holdings whose own stop or take profit this evening's prices could not judge -> why. The second evening
        in a row is an alarm, once for as long as it lasts (from the journal, so a restart does not repeat it; before
        the decision is journalled, so a crash does not lose it)."""
        if all(getattr(r.strategy, x, None) is None for x in PRICED_EXITS):
            return {}
        k = data.index_of(closed)
        blind = {**{s: "no closing price" for s in lots if s in data._col and not data.raw_c[k, data.col(s)] > 0},
                 **{s: str(w)[:200] for s, w in failed.items()},
                 **{s: w for s, (judged, w) in odd.items() if not judged}}
        if blind:
            past = [b.get("not_judged") or {} for b in self._entries("md_decision") if b.get("strategy") == r.name
                    and b.get("run_id") == rid and str(b["session"]) < str(closed)][-2:]
            new = {s: w for s, w in blind.items() if past and s in past[-1] and not (len(past) > 1 and s in past[0])}
            if new:
                self.event("stop_not_judged", {"strategy": r.name, "session": str(closed), "stocks": new})
        return blind

    def _lots(self, r: Rule, held: Mapping[str, float]) -> dict[str, tuple[float, object]]:
        """What was paid for each of `held`, since when, and the parts sold (they count also once the owner's exits are
        off). An account without them serves a rule without an exit or holding time of the owner's own."""
        if not held or not (hasattr(self.account, "lots") or has_price_exits(r.strategy)
                            or getattr(r.strategy, "min_hold", None) is not None):
            return {}
        lots = self.account.lots(r.name)
        return {s: lots[s] for s in held if s in lots}

    def _pending(self, rule: str, session: date, held: Mapping[str, object]) -> dict[str, str]:
        """Sales sent on an earlier session that did not fill (no closing print): sent again, with their reason."""
        last, rid = None, self.account.run_id()
        for b in self._entries("md_send"):
            if b.get("strategy") == rule and b.get("session") < str(session):
                last = b
        if last is None or last.get("run_id") != rid:  # E16-1 (#1530): another run's sale is never this run's
            return {}
        due = {s: str(w) for s, q, _, w in last["targets"] if int(q) == 0 and s in held}
        judged = {s: w for s, w in due.items() if w in PRICED_EXITS}
        off = self._split_since(rid, "md_send", last,
                                str(date.fromisoformat(last["session"]) - timedelta(days=1))) if judged else set()
        return {s: w for s, w in due.items() if s not in off or s not in judged}

    def _split_since(self, rid: int, kind: str, entry: Mapping, day: str) -> set[str]:
        """The stocks whose split was in the prices of session `day` already and was booked only after this entry: a
        stop or take profit it holds compared a price after the split with a cost before it."""
        if not any(b.get("run_id") == rid and split_ex_date(b) <= day for b in self._entries("split")):
            return set()
        rows = [x for x in self.journal.entries(kinds=("split",))
                if x[3].get("run_id") == rid and split_ex_date(x[3]) <= day]
        at = max((x[0] for x in self.journal.entries(kinds=(kind,)) if x[3] == entry), default=0)
        return {str(x[3]["symbol"]) for x in rows if x[0] > at}

    def _judged_right(self, rid: int, dec: Mapping, exits: Mapping) -> dict:
        """`exits` of a decision without those on a split booked since: judged again the next evening."""
        off = {s for s, w in exits.items() if (w if isinstance(w, str) else w[1]) in PRICED_EXITS
               and s not in (dec.get("splits_differ") or {})}
        since = self._split_since(rid, "md_decision", dec, str(dec.get("session") or "")) if off else set()
        off = {s for s in off if not since.isdisjoint(_names(s, self._moved(rid)))} if since else set()
        key = f"{dec['strategy']}:split_since"
        if off and self._said.get(key) != (said := f"{dec['session']}:{sorted(off)}"):
            self._said[key] = said
            why = f"not sold: the stop of {dec['session']} was judged before the split was booked; judged again tonight"
            log.warning("%s: %s: %s", dec["strategy"], ", ".join(sorted(off)), why)
            self.event("multi_day_held_kept", {"strategy": dec["strategy"], "session": str(dec["session"]),
                                               "kept": dict.fromkeys(sorted(off), why)})
        return {s: w for s, w in exits.items() if s not in off}

    def _moved(self, rid: int) -> dict[str, str]:
        """Old ticker -> new one: the symbol changes and stock mergers the ledger adopted in this run."""
        return {str(b["symbol"]): str(b["new_symbol"])
                for b in self._entries("symbol_change") + self._entries("stock_merger")
                if b.get("run_id") == rid and b.get("symbol") and b.get("new_symbol")}

    def _due_exits(self, rule: str, session: date, rid: int,
                   held: Collection[str]) -> tuple[dict[str, str], dict[str, list[str]]]:
        """The owner's own exits (whole, part) decided for `session`, and those of earlier evenings that no send has
        carried yet: a session whose window was missed does not cancel a stop, also when the price has recovered since.
        Once sent, `_pending` sends an unfilled sale again, and `_refused_parts` a part the venue never took. Named as
        `held` now, also after a ticker change. Of two parts of one stock the larger is due (a stop's before a
        profit's): the other is judged again after it."""
        last = max((b for b in self._entries("md_send") if b.get("strategy") == rule
                    and b.get("run_id") == rid and str(b["session"]) < str(session)),
                   key=lambda b: str(b["session"]), default=None)
        sent = str(last["session"]) if last is not None else ""
        whole: dict[str, str] = {}
        part = self._refused_parts(rule, rid, last, session) if last is not None else {}
        for b in self._entries("md_decision"):
            if b.get("strategy") == rule and b.get("run_id") == rid and sent < str(b["fill_session"]) <= str(session):
                whole.update(self._judged_right(rid, b, b.get("exits") or {}))
                for s, p in self._judged_right(rid, b, b.get("part_exits") or {}).items():
                    if s not in part or _part_rank(p) >= _part_rank(part[s]):
                        part[s] = p
        moved = self._moved(rid) if any(s not in held for s in (*whole, *part)) else {}

        def now(s: str) -> str:
            return s if s in held else _names(s, moved)[-1]

        due: dict[str, list[str]] = {}  # decided under the old ticker and again under the new one: the larger here too
        for s, p in part.items():
            if (n := now(s)) not in due or _part_rank(p) >= _part_rank(due[n]):
                due[n] = p
        return {now(s): w for s, w in whole.items()}, due

    def _refused_parts(self, rule: str, rid: int, last: Mapping, session: date) -> dict[str, list[str]]:
        """The part sales of the last send that the venue never took: refused at every try, or no order was made (a
        crash, the window's end). Due again, of the shares held now. Left to the next evening's judgement instead: one
        with an order the venue took, filled or not; one already made (E10-1); one whose split was booked since."""
        parts = {str(s): [str(p), str(w)] for s, _, p, w in last.get("targets") or () if p in PART_SALES}
        if not parts:
            return {}
        day = date.fromisoformat(str(last["session"]))
        off = {x.symbol for x in self.orders_of(day) if x.strategy == rule and x.side == "sell" and not _never_taken(x)}
        off |= set(self._made_sales(rule, day))
        if split := self._split_since(rid, "md_send", last, str(session)):
            moved = self._moved(rid)
            off |= {s for s in parts if not split.isdisjoint(_names(s, moved))}
        return {s: p for s, p in parts.items() if s not in off}

    def _parts_left(self, r: Rule, part: Mapping[str, list[str]], held: Mapping[str, float]) -> dict[str, list[str]]:
        """`part` without those whose sale the ledger has booked since the decision (a fill reported a day late)."""
        lots = self._lots(r, held) if part else {}
        return {s: p for s, p in part.items() if PART_SALES[p[0]][0] not in parts_of(lots.get(s))}

    def _booked_late(self, rule: str, session: date, rid: int,
                     held: Mapping[str, tuple[float, float | None]]) -> dict[str, str]:
        """Audit 2, 5.13 (#529): shares held now that the decision in force never saw and does not want: a buy of
        its own session or earlier (a `fill` of this run and rule whose order's session is on or before the
        decision's evening) that the ledger booked only after the decision was taken (the fill's account activity
        came a day late), of a name neither held at the decision nor in its target list or its plan. The decision's
        own send could not sell them (the ledger did not have them then) and the sessions after it send no new
        list, so they are sold here, as the decision would have sold them had it seen them. Names a corporate
        action credited (spin-offs) have no such fill and are never in this list; a late buy whose ticker the
        ledger changed since (a symbol change, a stock merger) is found under its new ticker (#1510). In normal
        operation every fill is booked before the evening's decision, and this is empty."""
        st = self.standing(rule, session, rid)
        if st is None or not held:
            return {}
        d = st.decision
        keep = {str(s) for s, _ in (d.get("target") or {}).get("weights") or []} | set(d.get("held") or {})
        keep |= {s for s, _, _ in st.plan()}
        find = getattr(self.journal, "find", None)
        fills = find("fill", run_id=rid, strategy=rule, side="buy") if find is not None else [
            b for b in self._entries("fill") if b.get("run_id") == rid and b.get("strategy") == rule
            and b.get("side") == "buy"]
        # #1510 (soak seed 966654434): a late buy whose ticker changed since is found under the new one. Kept when the
        # decision wants either name
        moved = self._moved(rid)
        out = {}
        for b in fills:
            names = _names(str(b.get("symbol")), moved)
            sym = names[-1]
            if sym in held and not keep & set(names) and str(b.get("session") or "9999") <= str(d["session"]) \
                    and float(held[sym][0]) > 1e-9:
                out[sym] = "booked after the decision"
        if out:
            log.warning("#529: %s holds %s, bought on or before %s and booked only after that evening's decision, "
                        "which does not want them: sold on %s", rule, sorted(out), d["session"], session)
        return out

    def _pending_cuts(self, rule: str, session: date, held: Mapping[str, tuple[float, float | None]],
                      skip: set[str]) -> list[Target]:
        """Audit 2, 5.9: reductions sent on an earlier session that did not fill, in whole or in part (a `resize`
        to fewer shares than are held now): sent again at their target, as `_pending` sends a sale again, until
        the rule's next decision sizes the name anew (only a session without a new target list asks). Names in
        `skip` (sold anyway) are left out, and so is a name the ledger booked a split for since that send (the
        target's shares are on the old basis): it waits for the next decision, as before."""
        last, rid = None, self.account.run_id()
        for b in self._entries("md_send"):
            if b.get("strategy") == rule and b.get("session") < str(session):
                last = b
        if last is None or last.get("run_id") != rid:  # a reduction of another run is never this run's to send
            return []
        cuts = [(s, int(q), w) for s, q, p, w in last["targets"] if p == "resize" and int(q) > 0 and s in held
                and s not in skip and float(held[s][0]) > int(q) + 1e-9]
        if not cuts:
            return []
        split = {str(b.get("symbol")) for b in self._entries("split") if b.get("run_id") == rid
                 and last["session"] < split_ex_date(b) <= str(session)}
        out = [Target(rule, s, q, "resize", {"why": w}) for s, q, w in cuts if s not in split]
        if out or split:
            log.warning("audit 2 5.9: unfilled reductions of %s sent again on %s: %s%s", last["session"], session,
                        [[t.symbol, t.shares] for t in out],
                        f" (split since, left to the next decision: {sorted(split & {c[0] for c in cuts})})"
                        if split & {c[0] for c in cuts} else "")
        return out

    def _paused(self, r: Rule, session: date) -> str | None:
        """The owner's own pause of buying in force in `session` (docs/prereg/addenda/sell_parts_limits.md), or None."""
        return paused(r.strategy, self.account.past(r.name), session) if has_pause(r.strategy) else None

    def _plan(self, r: Rule, session: date, rid: int) -> dict | None:
        """`_plan_base` with the owner's part sales, the most orders at a time and the pauses of buying, by the research
        runner's functions (engine/owner_limits.py). A pause's buys stay due (`paused.due`: `Standing.plan`)."""
        body = self._plan_base(r, session, rid)
        held = {s: float(q) for s, (q, _) in self.account.held(r.name).items()}
        part = self._due_exits(r.name, session, rid, held)[1]
        most = getattr(r.strategy, "orders", None)
        if body is None or not (part or most is not None or has_pause(r.strategy)):
            return body
        part = self._parts_left(r, part, held)  # none is sold twice
        before = [Target(r.name, s, int(q), p, {"why": w}) for s, q, p, w in body["targets"]]
        targets = at_most(with_parts(r.name, before, part, held), held, most)
        why = self._paused(r, session)
        due = [t for t in targets if t.shares > held.get(t.symbol, 0.0)] if why else []
        sent = [t for t in targets if t not in due]
        out = {**body, "targets": [[t.symbol, int(t.shares), t.purpose, t.meta.get("why")] for t in sent]}
        if why:
            out["paused"] = {"why": why, "due": [[t.symbol, int(t.shares), t.purpose] for t in due
                                                 if t.purpose != CARRY]}
        if left := [t.symbol for t in before if t.shares > 0 and t.symbol not in {x.symbol for x in targets}]:
            out["over_orders_max"] = left
        return out

    def _plan_base(self, r: Rule, session: date, rid: int) -> dict | None:
        """The builder's targets for `session` from the decision taken after the previous close."""
        prev = self.prev_session(session)
        dec = self._decision_for(r.name, session)
        if dec is None and self.catch_up(session, force=True):  # M9 1.3: no decision yet: take it before giving up
            dec = self._decision_for(r.name, session)
        held = self.account.held(r.name)
        pending = {**self._pending(r.name, session, held),
                   **{s: str(w) for s, w in self._due_exits(r.name, session, rid, held)[0].items() if s in held},
                   **{s: w for s, w in self._adopted(r.name).items() if s in held}}
        tl = target_from_json(dec["target"]) if dec is not None else None
        late = self._unsent(r.name, session, rid) if dec is not None and tl is None else None
        if late is not None:  # M9 1.4: the latest decision was never sent: it is still due, at this session's prices
            tl = target_from_json(late["target"])
            if (newer := self._replaced_by(r, late, prev)) is not None:  # audit 8, round 6: only its sales still go out
                pending = {**self._old_sales(r.name, session, late, tl, newer, held), **pending}
                tl = late = None
        if dec is None:
            self._no_decision(r.name, session, prev)
        if tl is None:  # audit 2, 5.13 (#529): a buy booked after the decision in force, which does not want it
            pending = {**self._booked_late(r.name, session, rid, held), **pending}
        cuts = self._pending_cuts(r.name, session, held, set(pending)) if tl is None else []
        if dec is None and not pending and not cuts:
            return {"run_id": rid, "strategy": r.name, "session": str(session), "decided": None, "targets": [],
                    "note": "no decision"}
        if tl is None:
            plan, targets = plan_session(r.builder, None, r.name, {}, pending, None, 0, 0.0, 0.0)
            targets += cuts  # audit 2 5.9: after the pending sales, the unfilled reductions
            if dec is None:  # no decision was taken after the last close: nothing is carried on an old plan
                return self._planned(r, session, rid, prev, targets, None)
            sales = list(targets)  # the pending sales: they go out whatever happens to the carry-over
            ca: dict = {}
            try:
                carry, note = self._carry(r, session, rid, prev, held, {t.symbol for t in sales})
                if carry:
                    targets = self._overnight_cut(r, session, sales + carry, held)
                    targets, ca = self._ca_cut(r.name, session, prev, targets, held)
                    kept = {t.symbol for t in targets}
                    for sym in sorted({t.symbol for t in carry} - kept):
                        note["skipped"][sym] = "corporate action or overnight cap"
                    out_now = {t.symbol for t in sales if int(t.shares) == 0}  # sold in full this send (#1510)
                    for sym, why in self._carry_room(r, prev, [t for t in targets if t.purpose == CARRY],
                                                     held, selling=out_now).items():
                        note["skipped"][sym] = why
                    if off := self._paused(r, session):  # they stay due, as with the market filter off
                        note["skipped"].update({t.symbol: f"buying is paused: {off}" for t in carry})
                    targets = [t for t in targets if t.purpose != CARRY or t.symbol not in note["skipped"]]
                    kept = {t.symbol for t in targets if t.purpose == CARRY}
                    note = {**note, "carried": [c for c in note["carried"] if c[0] in kept]}
            except Exception as e:  # QA-Ops on #366: a failed carry-over never holds back the session's sales
                log.exception("carry-over failed: nothing is carried this session")
                why = f"{type(e).__name__}: {e}"[:200]
                self.event("multi_day_error", {"step": "carry", "strategy": r.name, "session": str(session),
                                               "error": why})
                targets, ca, note = sales, {}, {"carried": [], "skipped": {}, "risk_off": False, "error": why}
            if note:  # every carry-over and every skip, with its reason (also when nothing is carried)
                self.event("multi_day_carry", {"strategy": r.name, "session": str(session), **note})
            return {**self._planned(r, session, rid, prev, targets, None), **ca, **({"carry": note} if note else {})}
        try:
            data = self._view(prev, self.now())
        except DataNotReady as e:  # the evening's view went away (store moved): only sales, no buy and no resize
            self.event("multi_day_waiting", {"strategy": r.name, "session": str(session),
                                             "why": (self._held_now() or str(e))[:200]})
            _, targets = plan_session(r.builder, None, r.name, {}, {**decided_sales(tl, held), **pending}, None, 0,
                                      0.0, 0.0)  # #2087: the decision's own sales too
            return self._planned(r, session, rid, prev, targets, None)
        kept = {s for s in (tl.features.get("kept_as_is") or {}) if s in held}  # #1523: never resized, never sold
        hit = sorted((set(data.dropped) & (set(held) | set(tl.weights))) - kept)
        if hit:  # the store changed since the decision (restart) and a name of it now fails the check: no new
            # sizing on those prices, only the sales (as when the view went away)
            self.event("multi_day_waiting", {"strategy": r.name, "session": str(session),
                                             "why": ("failed the check since the decision: "
                                                     + "; ".join(data.dropped[s] for s in hit))[:200]})
            _, targets = plan_session(r.builder, None, r.name, {}, {**decided_sales(tl, held), **pending}, None, 0,
                                      0.0, 0.0)  # #2087: the decision's own sales too
            return self._planned(r, session, rid, prev, targets, None)
        live = with_session(data, session, self.account.splits(session))
        i = len(live.dates) - 1
        if kept:  # #1523: no close and no ATR for a name kept as held: the builder keeps its position as it is
            live.px = live.px.copy()
            for s in kept:
                if s in live._col:
                    live.px[:, live._col[s]] = np.nan
        # #780: a name the decision wants that the view has no column for is not bought (it cannot be sized): left
        # out, journalled (`not_sent`, reason `no_daily_bar`), said once; the rest of the plan goes out
        not_sent = {s: NO_DAILY_BAR for s in tl.weights if s not in live._col}
        if not_sent:
            tl = replace(tl, weights={s: w for s, w in tl.weights.items() if s not in not_sent})
            self._say_no_bar(r.name, session, rid, sorted(not_sent))
        sized = {}
        for s, (q, mark) in held.items():  # held names are sized at the daily close (the research runner's mark)
            j = live._col.get(s)
            px = float(live.px[i - 1, j]) / live.split_at(i, j) if j is not None else math.nan
            sized[s] = (q, px if math.isfinite(px) else (mark if mark is not None else math.nan))
        adopted = {s: w for s, w in self._adopted(r.name).items() if s in held}
        unknown = [s for s in held if s not in live._col and s not in adopted]
        if unknown:  # a held name outside the daily view (it left the store): only sold, never sized
            pending = {**pending, **{s: NOT_IN_VIEW for s in unknown}}
        # #780: neither is sized; a spin-off's new ticker is never in the view (`daily.builder_sizing` would raise
        # KeyError and fail the whole send): its shares are sold below as a full-position sale, without a daily bar
        unsized = {*unknown, *(s for s in adopted if s not in live._col)}
        eq, cash = float(self.account.equity()), float(self.account.cash())
        plan, targets = plan_session(r.builder, tl, r.name, {s: v for s, v in sized.items() if s not in unsized},
                                     {s: w for s, w in pending.items() if s not in unsized}, live, i, eq, cash)
        targets += [Target(r.name, s, 0, "sell", {"why": NOT_IN_VIEW}) for s in unknown]
        if adopted:  # #266: shares a spin-off credited are sold at this closing auction, whatever the rule decided
            targets = [t for t in targets if t.symbol not in adopted]
            targets = [Target(r.name, s, 0, "sell", {"why": w}) for s, w in adopted.items()] + targets
        note = None
        if late is not None:
            targets, note = self._late_cut(r, session, prev, late, targets, held, data)
        targets = self._overnight_cut(r, session, targets, held)
        targets, ca = self._ca_cut(r.name, session, prev, targets, held)
        body = {**self._planned(r, session, rid, prev, targets, plan, eq=eq, cash=cash), **ca,
                **({"not_sent": not_sent} if not_sent else {})}
        if late is not None:
            body.update(decided=late["session"], late_of=late["fill_session"], late=note)
            self.event("multi_day_carry", {"strategy": r.name, "session": str(session),
                                           "late_of": late["fill_session"], "of": late["fill_session"],
                                           "carried": [], "skipped": note["skipped"], "risk_off": note["risk_off"]})
        return body

    def _say_no_bar(self, rule: str, session: date, rid: int, symbols: Sequence[str]) -> None:
        """#780: once per run and name (an earlier send entry of the run that left the name out means it was said),
        the `multi_day_no_daily_bar` event: a decision's buy the daily view has no column for was not sent."""
        said = {s for b in self._entries("md_send") if b.get("run_id") == rid and b.get("strategy") == rule
                for s in (b.get("not_sent") or {})}
        new = [s for s in symbols if s not in said]
        if not new:
            return
        log.warning("#780: no daily bar for %s (%s, session %s): not bought; the rest of the send goes out", new,
                    rule, session)
        self.event("multi_day_no_daily_bar", {"strategy": rule, "session": str(session), "symbols": new,
                                              "why": NO_DAILY_BAR,
                                              "action": "the decision wanted these names, but the daily data has "
                                                        "no prices for them: they are not bought"})

    def _latest(self, rule: str, session: date, rid: int) -> dict | None:
        """The latest decision of this run with a target list whose fill session is before `session`."""
        st = self.standing(rule, session, rid)
        return dict(st.decision) if st is not None else None

    def standing(self, rule: str, session: date | None, rid: int) -> Standing | None:
        """M10 1.19 (#444), standing targets: the decision of this run that is in force on `session` (the latest
        with a target list whose fill session is before it; None: any session) and what became of it
        (engine/standing.py). `_latest`, `_sent_plan` and `_unsent` read this one record."""
        return standing.latest(self._entries("md_decision"), self._entries("md_send"), rule, rid,
                               before=str(session) if session is not None else None)

    def _sent_plan(self, rule: str, rid: int, dec: dict) -> dict | None:
        """The journalled send of decision `dec`'s plan, of this run: the `md_send` of its fill session that holds
        the builder's plan (`equity`; a send of that day without it sent only pending sales, the view was gone),
        or the late one (`late_of`, M9 1.4)."""
        out = None
        for b in self._entries("md_send"):
            if b.get("strategy") == rule and b.get("run_id") == rid and standing.holds_plan(b, dec):
                out = b
        return out

    def _unsent(self, rule: str, session: date, rid: int) -> dict | None:
        """M9 1.4 (audit M2): the latest decision of this run, when its plan was never sent (the engine was down
        in its fill session's 15:50-15:57 ET window). None when it was sent, on its fill session or late: a late
        send is built once. An older decision is never returned: the newer one replaced it. One that a missed decision
        day replaced is returned, and `_plan` sends its sales only (`_replaced_by`)."""
        st = self.standing(rule, session, rid)
        return dict(st.decision) if st is not None and st.state() == standing.DUE else None

    def _replaced_by(self, r: Rule, dec: Mapping, prev: date) -> date | None:
        """Audit 8, round 6: the newest decision day after the unsent decision `dec`, up to the close of `prev`, that
        has no decision record: the engine was off then. The rule would have decided anew, so `dec` is no longer what
        it wants. None: `dec` is still the rule's latest word. A rule without `decision_day` decides every session."""
        day = getattr(r.strategy, "decision_day", None)
        c = prev
        while str(c) > str(dec["session"]):
            if (day is None or day(c, self.next_session(c))) and self.decision(r.name, c) is None:
                return c
            c = self.prev_session(c)
        return None

    def _old_sales(self, rule: str, session: date, dec: Mapping, tl: TargetList, newer: date,
                   held: Mapping[str, object]) -> dict[str, str]:
        """Audit 8, round 6: what still goes out of an unsent decision that the missed decision day `newer` replaced:
        its sales of names still held (it holds the rule's exits, and an exit is never held back), at every session
        until they fill or the rule decides again. No buy and no resize; the buys left out are said."""
        left = {s: "a newer decision day replaced it" for s in tl.weights if s not in held}
        log.warning("%s: the decision of %s was never sent and the decision day %s has replaced it: only its sales go "
                    "out on %s", rule, dec["session"], newer, session)
        if left:
            self.event("multi_day_carry", {"strategy": rule, "session": str(session), "of": dec["fill_session"],
                                           "carried": [], "skipped": left, "risk_off": False})
        return decided_sales(tl, held)

    def _late_cut(self, r: Rule, session: date, prev: date, dec: dict, targets: list[Target],
                  held: Mapping[str, tuple[float, float | None]], data: DailyData) -> tuple[list[Target], dict]:
        """M9 1.4: a late send's buys are buys of their own session, so the carry-over's skip rules hold for them
        (engine/daily.carry_targets at the previous close: the market filter, the rule's ranked universe and buy
        conditions, a bar at that close, shares lost since the decision). Sales and reductions are never touched.
        Returns the targets left and the note the send journals: `skipped` (symbol -> why) and `due`, the buys
        left out with the builder's shares, which the carry-over tries again on the next sessions."""
        now_held = {s: float(q) for s, (q, _) in held.items()}
        buys = [(t.symbol, int(t.shares), t.purpose) for t in targets
                if t.purpose in ("buy", "resize") and t.shares > now_held.get(t.symbol, 0.0)]
        note: dict = {"of": dec["fill_session"], "skipped": {}, "risk_off": False, "due": []}
        if not buys:
            return targets, note
        k = data.index_of(prev)
        ended = ended_buys(self.om, r.name, dec["fill_session"], str(session),
                           base={s: float(q) for s, q in (dec.get("held") or {}).items()},
                           held=now_held, failsafe_cancels=self._watchdog_cancels()) if self.om is not None else {}
        _, got = carry_targets(r.strategy, r.name, buys, now_held, data, k, k, ended)
        skipped = dict(got.get("skipped") or {})
        skipped = {s: ("no bar at the last close" if why == "no bar on the fill day" else why)
                   for s, why in skipped.items()}
        note.update(skipped=skipped, risk_off=bool(got.get("risk_off")),
                    due=[[s, q, p] for s, q, p in buys if s in skipped])
        return [t for t in targets if t.symbol not in skipped], note

    def _overnight_cut(self, r: Rule, session: date, targets: list[Target],
                       held: Mapping[str, tuple[float, float | None]]) -> list[Target]:
        """allow_overnight false: nothing may be held over the close, so no buy goes out."""
        if r.builder.limits.max_overnight_pct > 0:
            return targets
        cut = [t for t in targets if t.shares > float(held.get(t.symbol, (0.0, None))[0])]
        if cut:
            self.event("multi_day_overnight_off", {"strategy": r.name, "session": str(session),
                                                   "not_bought": [t.symbol for t in cut][:30]})
        return [t for t in targets if t not in cut]

    def _carry(self, r: Rule, session: date, rid: int, prev: date,
               held: Mapping[str, tuple[float, float | None]], busy: set[str]) -> tuple[list[Target], dict]:
        """#363 (trend_momentum Amendment 11, mom_12_1_band Amendment 9): on a session that is not a decision's fill
        session, the latest decision's buys that are still short of their targets (engine/daily.carry_targets, the
        research runner's core). The plan is that decision's journalled send (`md_send` of its fill session: after
        the review, the corporate-action guard and the overnight cap of that day). The evening's daily view gives
        the market filter, the fill day's bar and the rule's buy conditions; without it nothing is carried.

        QA-Ops on #366: only a decision and a send of THIS run count (a plan's share counts were sized on its own
        run's equity: a new run started since never buys the old run's plan); a stock the ledger booked a split
        for today is skipped (the plan's shares are on yesterday's basis); the shares held at the decision go to
        `ended_buys`, so a name that lost shares since (an emergency stop that fired while the engine was down) is
        not bought back."""
        st = self.standing(r.name, session, rid)  # M10 1.19: the decision in force and its plan as sent
        if st is None or st.send is None or self.om is None:
            return [], {}
        last, plan_send = st.decision, st.send
        now_held = {s: float(q) for s, (q, _) in held.items()}
        # the plan, and after it (M9 1.4) a late send's buys that its session's skip rules left out: still due
        plan = [x for x in st.plan() if x[0] not in busy]
        sent_on = plan_send["session"]  # the plan's own session: the decision's fill session, or its late send's
        ratio = self._split_ratio_since(rid, sent_on, session)

        def is_short(s: str, q) -> bool:
            # #1308 (Amendment 12 item 6): short now, or short on the plan's own basis (a forward split since the
            # send lifted the holding above the plan's old-basis target): such a buy is skipped below with its
            # reason ("split today" / "split since the decision"), never carried
            h = now_held.get(s, 0.0)
            return q > h or q > h / ratio.get(s, 1.0) + 1e-9

        if not any(p in ("buy", "resize") and is_short(s, q) for s, q, p in plan):
            return [], {}
        note = {"of": sent_on, "carried": [], "skipped": {}, "risk_off": False}
        try:
            data = self._view(prev, self.now())
        except DataNotReady as e:
            why = self._held_now() or str(e)
            self.event("multi_day_waiting", {"strategy": r.name, "session": str(session),
                                             "why": ("no carry-over: " + why)[:200]})
            return [], {**note, "unread": why[:200]}
        short = {s for s, q, p in plan if p in ("buy", "resize") and is_short(s, q)}
        early = {s: "daily prices failed the check" for s in short if s in data.dropped}
        splits = self.account.splits(session)
        early.update({s: "split today" for s in short if s in splits})
        # #1510 (soak seed 760524406): the ledger changed the plan's ticker since (a stock merger or a symbol change
        # it adopted, also from a fail-safe's sale): the old ticker no longer trades (the venue refused the carry's
        # buy, 422 "not active"), and the new one is not what the rule decided: the next decision sizes it
        early.update({s: "ticker changed since the decision" for s in short if s in self._ticker_changed(rid, session)})
        plan = [x for x in plan if x[0] not in early]
        fill = date.fromisoformat(sent_on)
        if fill not in set(data.dates.astype(object)):
            return [], {}
        ended = ended_buys(self.om, r.name, str(fill), str(session),
                           base={s: float(q) for s, q in (last.get("held") or {}).items()}, held=now_held,
                           failsafe_cancels=self._watchdog_cancels())
        out, got = carry_targets(r.strategy, r.name, plan, now_held, data, data.index_of(fill),
                                 data.index_of(prev), ended)
        note = {**note, **got}
        if early:
            if note["risk_off"]:
                early = {s: "market filter off" for s in early}
            note["skipped"] = {**note["skipped"], **early}
        return out, note

    def _ticker_changed(self, rid: int, session: date) -> set[str]:
        """#1510: the old tickers of this run's symbol changes and stock mergers the ledger booked, ex-date up to
        `session`."""
        return {str(b["symbol"]) for k in ("symbol_change", "stock_merger") for b in self._entries(k)
                if b.get("run_id") == rid and b.get("symbol") and str(b.get("ex_date") or "")[:10] <= str(session)}

    def _split_ratio_since(self, rid: int, sent_on: str, session: date) -> dict[str, float]:
        """#1308: symbol -> new shares per old of the splits the ledger booked for this run after `sent_on` up to
        `session` (its ex-dates), multiplied; a symbol without one is absent."""
        out: dict[str, float] = {}
        for b in self._entries("split"):
            ex = split_ex_date(b)
            if b.get("run_id") != rid or not (sent_on < ex <= str(session)):
                continue
            try:
                r = float(b.get("ratio"))
            except (TypeError, ValueError):
                continue
            if math.isfinite(r) and r > 0:
                out[str(b["symbol"])] = out.get(str(b["symbol"]), 1.0) * r
        return out

    def _watchdog_cancels(self) -> set[str]:
        """M9 1.6: the buys the watchdog cancelled (its local record, next to the journal file): carried like lost
        ones. An in-memory journal (tests, research) has no such file."""
        path = str(getattr(self.journal, "path", "") or "")
        if not path or path == ":memory:":
            return set()
        return failsafe.watchdog_cancels(Path(path).parent / failsafe.CANCELS_FILE)

    def _carry_room(self, r: Rule, prev: date, carry: Sequence[Target],
                    held: Mapping[str, tuple[float, float | None]],
                    selling: Collection[str] = ()) -> dict[str, str]:
        """`engine/daily.carry_room` (the replay's check too) on the live book at the previous close: symbol -> why it
        is not sent this session."""
        if not carry:
            return {}
        data = self._view(prev, self.now())
        return carry_room(r.builder, carry, held, float(self.account.equity()), float(self.account.cash()), data,
                          data.index_of(prev), selling)

    def _adopted(self, rule: str) -> dict[str, str]:
        f = getattr(self.account, "adopted", None)  # an Account without corporate actions adopts nothing
        return dict(f(rule)) if f is not None else {}

    def _ca_prewarm(self, evening: date, session: date, symbols) -> None:
        """The evening's read of announced corporate actions for the held and decided names (the heartbeat's notes;
        the send step's read uses the same cache). A failure here only means the send step reads again."""
        if self.ca is None or not symbols:
            return
        try:
            self.ca.lookup(evening, session, symbols)
            self._ca_evening = evening
        except Exception:  # never stops a decision
            log.exception("corporate-actions read (evening) failed")

    def _ca_cut(self, rule: str, session: date, prev: date, targets: list[Target],
                held: Mapping[str, tuple[float, float | None]]) -> tuple[list[Target], dict]:
        """#266, trend_momentum.md Amendment 6 (a live-safety exclusion): no buy, and no add to a holding, of a
        stock with an announced split, reverse split, spin-off, merger or symbol change in the next 35 sessions; if
        the read fails, no buy at all this session. Sales and kept holdings are never touched. Returns the targets
        left and what the send entry journals (`ca_skipped`: [symbol, action, date, text]; `ca_unread`: why).

        #1204 (audit 4, E-12): also no buy, and no add, of a held stock whose symbol change, merger or spin-off is
        on record and the venue has not applied (`CorporateActions._unapplied_actions`), with or without the guard."""
        say = getattr(self.account, "ca_unapplied", None)
        unapplied = dict(say() or {}) if say is not None else {}
        if unapplied:
            stuck = [t for t in targets
                     if t.symbol in unapplied and t.shares > float(held.get(t.symbol, (0.0, None))[0])]
            if stuck:
                for t in stuck:
                    self.event("multi_day_ca_skip", {"strategy": rule, "session": str(session), "symbol": t.symbol,
                                                     "action": "unapplied", "on": None, "text": unapplied[t.symbol]})
                targets, got = self._ca_cut(rule, session, prev, [t for t in targets if t not in stuck], held)
                return targets, {**got, "ca_skipped": [*(got.get("ca_skipped") or []),
                                                       *([t.symbol, "unapplied", None, unapplied[t.symbol]]
                                                         for t in stuck)]}
        if self.ca is None:
            return targets, {}
        buys = [t for t in targets if t.shares > float(held.get(t.symbol, (0.0, None))[0])]
        if not buys:
            return targets, {}
        found, why = self.ca.lookup(prev, session, {t.symbol for t in buys} | set(held))
        if self.auto_halts_off():  # M38 B4 (#1908): asked and said, not applied; `unapplied` above always holds
            if why is not None:
                self._say_skip(str(session), "corporate_action", "unread", why)
            self._ca_unread.pop(rule, None)
            for t in buys:
                a = found.get(t.symbol.upper()) if why is None else None
                if a is not None:
                    self._say_skip(str(session), "corporate_action", t.symbol, f"{a.action} on {a.when}", t.symbol)
            return targets, {}
        self._ca_evening = prev if why is None else self._ca_evening
        if why is not None:
            self._ca_unread[rule] = (str(session), why)
            self.event("multi_day_ca_unread", {"strategy": rule, "session": str(session), "why": why[:200],
                                               "not_bought": [t.symbol for t in buys][:30],
                                               "text": "no new buys this session: " + why[:160]})
            return [t for t in targets if t not in buys], {"ca_unread": why}
        self._ca_unread.pop(rule, None)
        cut = [t for t in buys if t.symbol.upper() in found]
        if not cut:
            return targets, {}
        out = []
        for t in cut:
            a = found[t.symbol.upper()]
            out.append([t.symbol, a.action, a.on, a.skip_text()])
            self.event("multi_day_ca_skip", {"strategy": rule, "session": str(session), "symbol": t.symbol,
                                             "action": a.action, "on": a.on, "text": a.skip_text()})
        return [t for t in targets if t not in cut], {"ca_skipped": out}

    def _ca_notes(self, today: date | None) -> list[str]:
        """Heartbeat lines: why nothing was bought (a failed read), and each held stock with an announced action."""
        if self.ca is None:
            return []
        out = [f"{r}: no new buys this session: {w}" for r, (s, w) in sorted(self._ca_unread.items())
               if today is None or s == str(today)]
        if self._ca_evening is not None:
            held = {s for r in self.rules for s in self.account.held(r.name)}
            # QA-Ops (#271 follow-up): a note whose date has passed is dropped (the read it came from may be days
            # old on evenings without a decision); an undated one stays
            out += [a.note() for _, a in sorted(self.ca.known(self._ca_evening, held).items())
                    if not a.on or today is None or a.on >= str(today)]
        return out

    def _no_decision(self, rule: str, session: date, prev: date) -> None:
        """No decision for this session: say why, plainly (heartbeat `multi_day.note`, event)."""
        from kaibot.ingest.data_alarms import HELD

        why = self._waiting.get(rule)
        avail = getattr(self.load, "available", None)
        if why is None and avail is not None:
            try:
                why = avail(prev, self.now())
            except Exception as e:  # the note must never stop the send step
                why = f"{type(e).__name__}"
        first = not any(b.get("strategy") == rule for b in self._entries("md_decision"))
        failed = why is not None and rule in self._failed_check and self._waiting.get(rule) == why
        error = self._decision_error.get(rule)  # audit 3, E-2: the decision step itself raised after that close
        if error is not None and error[0] == str(prev) and error[2] == self.account.run_id():
            note, why = f"no decision today: {error[1]}", None
        elif why is not None and why.startswith(HELD):  # D8-2: the prices are in and wait for a person
            note, why = f"no decision today: {why}", None
        else:
            note = ("no decision today: daily prices failed the check" if failed else
                    "no decision today: daily store not refreshed (see logs/fetch_daily.log)" if why else
                    "no decision yet: the first one is taken after a close" if first else
                    "no decision today: none was taken after the last close (engine off then?)")
        self._missed[rule] = (str(session), note + (f" ({why})" if why else ""))
        self.event("multi_day_no_decision", {"strategy": rule, "session": str(session), "after_close_of": str(prev),
                                             "note": self._missed[rule][1][:240]})

    def close_book(self) -> list[str]:
        """The book's run end (engine/core.Engine._book_end): cancel every working order of this path (its
        closing-auction buys and sales; the engine then sells the sleeves at market). Returns the cancelled ids."""
        om = self.om
        out = []
        for x in (om.working() if om is not None else []):
            if x.purpose != "stop" and x.order_id is not None:
                om.cancel(x.coid)
                out.append(x.coid)
        return out

    def market_filter_off(self) -> list[tuple[str, str]]:
        """#446 (heartbeat `entry_block`): the active rules of this run whose latest send found the market filter
        off (SPY below its 200-day average at the close before it: `carry.risk_off` or, for a late send,
        `late.risk_off` of the journalled `md_send`), each with that send's session. A send that read nothing about
        the filter (a decision's own fill session, nothing short to carry) says nothing: not listed. Reads only."""
        rid = self.account.run_id()
        if rid is None:
            return []
        latest: dict[str, dict] = {}
        for b in self._entries("md_send"):
            if b.get("run_id") == rid:
                latest[str(b.get("strategy"))] = b
        out = []
        for r in self.active():
            b = latest.get(r.name)
            if b is not None and any(isinstance(b.get(k), dict) and b[k].get("risk_off") for k in ("carry", "late")):
                out.append((r.name, str(b.get("session"))))
        return out

    def limits_block(self) -> dict | None:
        """Audit 4, S-5: the limits that actually govern the live multi-day book, for the heartbeat
        (`multi_day.limits`; the dashboard's Settings page shows these, not profiles.yaml's `levels`, which govern
        only the retired intraday path). A stable block: its keys are `LIMITS_KEYS` (tests/unit/test_s5_live_limits.py
        pins them). From the first rule that is not retired (None when every rule is; one live rule today):
          rule              the rule whose book this is
          max_names         most distinct names held
          name_cap_pct      one name, % of equity (the level's max_position_pct)
          sector_cap_pct    one sector, % of equity
          gross_cap_pct     everything held, % of equity (the rule's exposure cap at the level; overnight cap too)
          cash_floor_pct    cash always kept, % of equity (the pre-send cash budget keeps it at live prices)
          cash_reserve_pct  cash the decision keeps aside when it sizes (on top of the floor)
          book_line_pct     the book's run end: % below the book's peak at which the engine sells everything
                            (a market sale after a one-minute confirmation: a gap can lose more)
          leverage          false: never (all_levels.allow_leverage; the pre-send cash budget enforces it)
          gap_scenario      {"cap_pct", "shock_pct"}: the per-name gap scenario's cap (% of equity) and the shock
                            each name is assumed to gap (it treats names alone: audit 4, S-4)
          daily_stop        the day's loss, in %, at which buying stops for the rest of the day
                            (`Engine.daily_loss_cap`: the level's, or a Custom profile's own; it sells nothing, and
                            three such days in 14 pause the run); null: switched off (E8-7)
        Never raises (a heartbeat must not fail on it): None on any error."""
        try:
            r = next((x for x in self.rules if self.retirement(x.name) is None), None)
            if r is None:
                return None
            lim = r.builder.limits
            return {"rule": r.name, "max_names": int(lim.max_names), "name_cap_pct": float(lim.max_name_pct),
                    "sector_cap_pct": float(lim.max_sector_pct),
                    "gross_cap_pct": float(min(lim.max_gross_pct, lim.max_overnight_pct)),
                    "cash_floor_pct": float(lim.min_cash_pct),
                    "cash_reserve_pct": round(float(getattr(r.builder, "cash_reserve", CASH_RESERVE)) * 100, 4),
                    "book_line_pct": float(lim.run_drawdown_end_pct), "leverage": False,
                    "gap_scenario": {"cap_pct": float(lim.max_gap_loss_pct), "shock_pct": float(GAP_SCENARIO_PCT)},
                    "daily_stop": self.daily_stop_pct()}
        except Exception:
            log.exception("the live limits are unreadable (heartbeat)")
            return None

    def status(self, today: date | None = None) -> dict:
        """The heartbeat's `multi_day` block: the book, each rule's last decision, and a plain note when today has no
        decision (for example "no decision today: daily store not refreshed")."""
        ended = self.account.book_ended()
        rules: dict[str, dict] = {}
        notes = []
        for r in self.rules:
            ret = self.retirement(r.name)
            if ret is not None:
                rules[r.name] = {"retired": True, "note": retired_note(ret), "reenable": reenable_value(ret),
                                 "exit": exit_kind(r.name)}
                notes.append(retired_note(ret))
                continue
            last = None
            dec: dict = {}
            for b in self._entries("md_decision"):
                if b.get("strategy") == r.name:
                    last, dec = b.get("session"), b
            row: dict = {"last_decision": last, "exit": exit_kind(r.name)}
            st = None
            try:  # M10 1.19: what the decision in force still owes (a report: it never stops the heartbeat)
                rid = self.account.run_id()
                st = self.standing(r.name, None, rid) if rid is not None else None
                if st is not None:
                    row["standing"] = st.summary({s: float(q) for s, (q, _) in self.account.held(r.name).items()})
            except Exception:
                log.exception("standing targets unreadable (heartbeat)")
            try:
                row |= self._rhythm_block(r.strategy, st.fill_session if st is not None else None)
            except Exception:
                log.exception("the rule's rhythm is unreadable (heartbeat)")
            miss = self._missed.get(r.name)
            if miss is not None and (today is None or miss[0] == str(today)):
                row["note"] = miss[1]
                notes.append(f"{r.name}: {miss[1]}")
            drop = self._dropped.get(r.name)
            if drop is not None and (today is None or drop[0] == str(today)) and "note" not in row:
                row["note"] = drop[1]
                notes.append(f"{r.name}: {drop[1]}")
            # audit 3, E-2: the decision step raised and the rule has not decided since: the real reason, from that
            # evening on (on the fill day the send's own note, above, says it)
            error = self._decision_error.get(r.name)
            if error is not None and error[2] == self.account.run_id() and "note" not in row:
                row["note"] = f"no decision: {error[1]}"
                notes.append(f"{r.name}: {row['note']}")
            # audit 3, E-2: the run's latest decision sells a held name the daily prices do not have (read off the
            # journal, so a restart keeps it): named on its fill day, with the reason
            stray: dict = {}
            if dec.get("target") is not None and dec.get("run_id") == self.account.run_id():
                stray = dec.get("outside_view") or {}
            if stray and (today is None or dec.get("fill_session") == str(today)):
                text = (", ".join(f"{s} ({str(w).replace('_', ' ')})" for s, w in stray.items())
                        + f": held but not in the daily prices of {dec.get('session')}, sold at the close of "
                        + str(dec.get("fill_session")))[:240]
                row["note"] = f"{row['note']}; {text}" if "note" in row else text
                notes.append(f"{r.name}: {text}")
            if r.name in self._waiting:  # the next decision cannot be taken yet
                row["waiting"] = self._waiting[r.name][:200]
            if self.review is not None:  # #131: absent while the review is off (the heartbeat is unchanged)
                from kaibot.agents.preopen_daily import status_block

                rv = status_block(self._send_entry(r.name, today, "md_review") if today else None, today)
                row["review"] = rv or {"status": "pending" if today and self.review.pending(r.name, today)
                                       else "not_yet", "note": "pre-open review: not run yet today"}
            if self.shadow is not None:  # #310: absent while the shadow review is off
                try:
                    from kaibot.agents.preopen_shadow import KIND
                    from kaibot.agents.preopen_shadow import status_block as shadow_block

                    row["review_shadow"] = shadow_block(
                        self._send_entry(r.name, today, KIND) if today else None, today)
                except Exception:
                    log.exception("shadow review status unreadable")
            rules[r.name] = row
        out: dict = {"book": "ended" if ended else "open", "rules": rules,
                     "exits": {name: row["exit"] for name, row in rules.items()}}  # rule -> exit kind (dashboard)
        lim = self.limits_block()
        if lim is not None:
            out["limits"] = lim
        if self.review is not None:
            out["preopen_review"] = "on" if self.review.enabled else "off"
        if self.shadow is not None:
            out["preopen_review_shadow"] = "on"
        if self.note is not None:  # #311: the latest plain-words report
            try:
                from kaibot.agents.daily_note import KIND
                from kaibot.agents.daily_note import status_block as note_block

                written = self._entries(KIND)
                out["daily_note"] = note_block(written[-1] if written else None)
            except Exception:
                log.exception("daily note status unreadable")
        if any(v.get("retired") for v in rules.values()):
            out["retired"] = sorted(k for k, v in rules.items() if v.get("retired"))
        ca_notes = self._ca_notes(today)
        if ca_notes:
            out["corporate_actions"] = ca_notes
            notes = ca_notes + notes
        if ended and not any(v.get("retired") for v in rules.values()):
            notes.insert(0, "multi-day book closed: its run-drawdown end was reached (no new multi-day trades)")
        if self.om is not None and self.om.invalid_count:  # #545: broker payloads refused since the start
            out["payload_refused"] = self.om.invalid_count
            notes.insert(0, f"{len(self.om.invalid)} broker answer(s) refused and not booked (Health: step "
                            "broker_payload)")
        try:
            late = self._late_now()
        except Exception:  # a report never stops the heartbeat
            log.exception("the late daily prices could not be listed")
            late = [dict(v) for _, v in sorted(self._late.items())]
        if late:  # M12 3.11 (#473): the daily prices missed their deadline, or are held for a person (D8-2)
            out["data_late"] = late
            held = next((v["why"] for v in late if v.get("held")), None)
            if held is not None and notes and not any(held[:60] in n for n in notes):
                notes.insert(0, held)  # E9-4: beside a rule's own note too
            if not notes:  # a rule's own note ("no decision today: daily store not refreshed") already says it
                notes += [v["why"] if v.get("held") else
                          f"daily prices for {v['session']} not in by their deadline: no decision until they are "
                          "(run ./scripts/fetch_daily.sh)" for v in out["data_late"]]
        if self.entry_checks is not None:  # M12 3.11 (#473): absent while KAIBOT_DAILY_CHECKS_BLOCK is off
            try:
                why = self.data_block()
                out["data_checks"] = {**self.entry_checks.status(), "entry_block": why}
            except Exception:
                log.exception("daily-data check status unreadable")
        if notes:
            out["note"] = "; ".join(notes)[:300]
        return out

    def _rhythm_block(self, strategy, fill: str | None) -> dict:
        """The rule's own rhythm for the heartbeat (a Custom rule's is the owner's): `rhythm`, `next_fill` (the session
        its next decision fills in, after the standing one's) and `price_exits`. What is not known is left out."""
        out: dict = {"price_exits": True} if has_price_exits(strategy) else {}
        if (how := rhythm(strategy)) is not None:
            out["rhythm"] = how
        if fill is not None:
            was = self._next_fill.get(strategy.name)
            if was is None or was[0] is not strategy or was[1] != fill:  # worked out once per decision, not per beat
                was = self._next_fill[strategy.name] = (strategy, fill, next_fill(strategy, date.fromisoformat(fill)))
            if was[2] is not None:
                out["next_fill"] = str(was[2])
        return out

    @staticmethod
    def _planned(r: Rule, session: date, rid: int, prev: date, targets: list[Target], plan, *, eq=None,
                 cash=None) -> dict:
        body = {"run_id": rid, "strategy": r.name, "session": str(session), "decided": str(prev),
                "targets": [[t.symbol, int(t.shares), t.purpose, t.meta.get("why")] for t in targets]}
        if plan is not None:
            body.update(equity=eq, cash=cash, skipped=plan.skipped, guarded=dict(plan.guarded),
                        basis_gaps=list(plan.basis_gaps), px=dict(plan.px))
            if why := sizing_reasons(plan):  # audit A6, D4: why a listed name got no size or less
                body["sizing"] = why
        return body

    def _unconfirmed(self, rule: str, session: date) -> list[str]:
        """#944: the client ids of `rule`'s orders of `session` (not stops) the venue has not confirmed yet."""
        return [x.coid for x in self.orders_of(session) if x.strategy == rule and x.state in UNCONFIRMED]

    def orders_of(self, session: date) -> list[OrderRecord]:
        om = self.om
        return [x for x in om.orders.values() if x.session == str(session) and x.purpose != "stop"] if om else []


__all__ = ["LiveDaily", "Rule", "StoreLoader", "DataNotReady", "StoreFailedCheck", "live_limits", "live_builder",
           "with_session",
           "as_of", "target_to_json", "target_from_json", "SEND_FROM", "SEND_UNTIL", "PREOPEN_UNTIL", "exit_kind",
           "PREREG_STOP_ATR"]


# ---------------------------------------------------------------- the engine's side


class EngineAccount:
    """`Account` over the live engine (engine/core.Engine): its run, its ledger (folded from the same journal the
    order manager writes), its reconciliation and its entry block. Duck-typed: this module never imports core."""

    def __init__(self, engine) -> None:
        self.e = engine

    def _book(self):
        rid = self.run_id()
        return self.e.ledger.book(rid) if rid is not None else None

    def run_id(self) -> int | None:
        return self.e._rid()

    def trading_state(self):
        """#446 step 3: the engine's one trading state, for the order manager's gate at the order seam."""
        return self.e.trading_state()

    def equity(self) -> float:
        b = self._book()
        if b is None:
            return 0.0
        return float(b.closes[-1].close_equity_venue) if b.closes else float(b.amount)

    def cash(self) -> float:
        b = self._book()
        return float(b.cash) if b is not None else 0.0

    def close_figures(self, session: str) -> tuple[float, float] | None:
        """The venue equity and cash of `session`'s ledger close (what `ledger_day` holds for it), or None when the
        run has no close for it or that close still waits for its official closes."""
        b = self._book()
        c = next((x for x in (b.closes if b is not None else ()) if x.session == session), None)
        if c is None or session in self.e.closes_provisional(b.run_id):
            return None
        return float(c.close_equity_venue), float(c.cash)

    def close_provisional(self) -> bool:
        """Third audit, W-5: does the last close (what `equity` and the sleeves' marks stand on) still wait for its
        official closes? Never on an engine without the official-close source."""
        b = self._book()
        return bool(b is not None and b.closes and b.closes[-1].session in self.e.closes_provisional(b.run_id))

    def held(self, strategy: str) -> dict[str, tuple[float, float | None]]:
        b = self._book()
        if b is None:
            return {}
        return {sym: (float(s.qty), s.mark) for (st, sym), s in b.sleeves.items() if st == strategy and s.qty > 1e-9}

    def lots(self, strategy: str) -> dict[str, tuple[float, object]]:
        """symbol -> (the average cost of the rule's open sleeve, the session of its first buy, the parts sold): the
        owner's own exits and shortest holding time (`daily.price_exits`)."""
        b = self._book()
        return {} if b is None else b.lots(strategy)

    def past(self, strategy: str) -> Past:
        """The run so far for the owner's own limits: its closes and the rule's finished sales."""
        b = self._book()
        return past_of(b, strategy) if b is not None else Past(0.0)

    def costs(self, strategy: str) -> dict[str, float]:
        """#1782: symbol -> the average cost of the rule's open sleeve (the send-time book check's bound for a
        holding without a price; optional on `Account`)."""
        b = self._book()
        if b is None:
            return {}
        return {sym: float(s.avg_cost) for (st, sym), s in b.sleeves.items() if st == strategy and s.qty > 1e-9}

    def ledger_qty(self, symbol: str) -> float | None:
        """M9 1.11 (#436): the ledger's shares in the symbol, all sleeves together, for the order manager's check
        before an order is called lost. None (no check on the position) without a run, and while an intraday entry
        or exit in the symbol is under way (the ledger books it when it settles, as `_recon_inputs` leaves it out)."""
        b = self._book()
        if b is None or any(p.symbol == symbol and (p.status != "open" or p.exit_order_id)
                            for p in self.e.pos.values()):
            return None
        return float(b.qty_by_symbol().get(symbol, 0.0))

    def holders(self, symbol: str) -> list[tuple[str, float]]:
        """Audit 2, 5.13 (#693): the run's sleeves in the stock, [(strategy, shares)], for a watchdog sale's booking."""
        b = self._book()
        if b is None:
            return []
        return [(st, float(s.qty)) for (st, sym), s in b.sleeves.items() if sym == symbol and s.qty > 1e-9]

    def adopt_sold_spin_off(self, symbol: str, qty: float, px: float | None, session: str) -> bool:
        """Soak of 5 Dec 2026 (seed 797469145): see `CorporateActions._adopt_sold_spin_off`."""
        f = getattr(self.e, "_adopt_sold_spin_off", None)
        return bool(f(symbol, qty, px, session)) if f is not None else False

    def book_fill(self, body: dict) -> None:
        self.e.ledger.apply("fill", body)
        self.e._md_filled = True  # #333 (QA-Ops): today's ledger_position rows are written for the fail-safes

    def before_send(self, strategy: str, session: date, planned: Mapping[str, int]) -> None:
        self.e._md_positions_planned(session, strategy, planned)  # follow-up of #333: rows before the venue call

    def entry_block(self) -> str | None:
        return self.e.entry_block()

    def allows(self, symbol: str, side: str, purpose: str = "target", qty: float | None = None) -> str | None:
        if side == "buy" and purpose not in NEVER_BLOCKED:
            # M12 3.11 (#473): a buy of a stock whose minute bars fail a blocking data check (a bad print, a move the
            # index does not share, no or stale bars) waits; None unless KAIBOT_DATA_CHECKS_BLOCK is on. Only the
            # stock's own findings: the index feed's health is the intraday path's business (sales never ask)
            why = self.e.data_block(symbol, index=False)
            if why:
                return f"entries blocked: {why}"
            # seeds 2797239635 / 2797244405: an add to a held stock waits while the session's corporate actions are
            # unread (the paper venue keeps the pre-split count, so the share check cannot see a missed split)
            block = getattr(self.e, "ca_buy_block", None)
            if block is not None and self.ledger_qty(symbol):
                why = block(symbol)
                if why:
                    return why
        return self.e.recon.allows(symbol, side, purpose, qty)

    def accepted_shares(self) -> dict[str, tuple[float, float]]:
        """E9-1: the stocks whose share difference to the venue stands as accepted by the owner now, each with the
        ledger's and the venue's shares the check compared (E10-1)."""
        return {str(d.symbol): (float(d.detail["ledger"]), float(d.detail["broker"]))
                for d in self.e.recon.last.accepted if d.symbol and d.kind == "quantity"}

    def accepted_symbols(self) -> set[str]:
        """E10-1: the stocks of which the owner's acceptance of a share difference stands, by the journal: unlike
        `accepted_shares` it needs no check that worked."""
        return {str(s) for kind, s in self.e.recon.accepted if s and kind == "quantity"}

    def fresh_reconcile(self, symbols: Sequence[str]) -> dict[str, str]:
        """Audit 8, T8-2: the ledger against the venue now; symbol -> why its buy waits (empty: none does)."""
        return self.e.fresh_reconcile(symbols)

    def book_ended(self) -> bool:
        rid = self.run_id()
        return rid is not None and any(b.get("run_id") == rid for _, _, _, b in
                                       self.e.journal.entries(kinds=("md_book_end",)))

    def adopted(self, strategy: str) -> dict[str, str]:
        b = self._book()
        if b is None:
            return {}
        out = {sym: "spin_off_adopted" for (st, sym), s in b.sleeves.items()
               if st == strategy and s.qty > 1e-9 and str(s.origin or "").startswith("spin_off:")}
        # #1181: the new shares support's split correction credited after the stock was sold
        out.update({sym: "split_credit_adopted" for (st, sym), s in b.sleeves.items()
                    if st == strategy and s.qty > 1e-9 and str(s.origin or "").startswith("split_credit:")})
        return out

    def ca_unapplied(self) -> dict[str, str]:
        """#1204: the held stocks whose corporate action the venue has not applied (`CorporateActions`)."""
        return dict(getattr(self.e, "_ca_unapplied", None) or {})

    def splits(self, day: date) -> dict[str, float]:
        out: dict[str, float] = {}
        for _, _, _, b in self.e.journal.entries(kinds=("split",)):
            if split_ex_date(b) == str(day) and b.get("run_id") == self.run_id() and b.get("ratio"):
                out[str(b["symbol"])] = float(b["ratio"])
        return out


def sessions_from_calendar(calendar: Callable[[str], dict | None],
                           on_local: Callable[[date, str], None] | None = None) -> tuple[Callable[[date], date],
                                                                                         Callable[[date], date]]:
    """next_session / prev_session from the broker's calendar (Alpaca: GET /v2/calendar), cached.
    #746: a day whose read raises is answered by the local calendar (`local_session`), not cached (the broker is read
    again at the next call), and `on_local(day, error)` is told (the engine journals it once per session); a day
    outside the local calendar's years raises as before."""
    cache: dict[str, bool] = {}

    def trades(d: date) -> bool:
        k = str(d)
        if k in cache:
            return cache[k]
        try:
            ans = calendar(k) is not None
        except Exception as e:
            local = local_session(d)
            if local is None:
                raise
            if on_local is not None:
                try:  # the note must never be what stops the send
                    on_local(d, f"{type(e).__name__}: {e}"[:160])
                except Exception:
                    log.exception("calendar fallback note not written")
            return local
        cache[k] = ans
        return ans

    def step(d: date, sign: int) -> date:
        for n in range(1, 11):
            x = d + timedelta(days=sign * n)
            if trades(x):
                return x
        raise RuntimeError(f"no session within ten days of {d}")

    return (lambda d: step(d, 1)), (lambda d: step(d, -1))


def for_engine(engine, load: Callable[[date, datetime], DailyData],
               rules: Sequence[Rule] | Callable[[], Sequence[Rule]] | None = None, ca=None,
               review=None, shadow=None, note=None, filing_flags=None, quotes=None, entry_checks=None,
               halts=None) -> LiveDaily:
    """The engine's daily path: its broker, its journal, its clock, its ledger and reconciliation. `rules` default:
    the multi-day rules the session runs (`Engine.live_strategies`, which loads them only with KAIBOT_MULTIDAY=on)
    at the run's level and its policy."""
    nxt, prev = sessions_from_calendar(engine.broker.calendar, on_local=getattr(engine, "calendar_local", None))
    cache: dict = {}

    def current() -> list[Rule]:
        from kaibot.strategies.base import Holding

        names = tuple(s.name for s in engine.live_strategies() if s.holding is Holding.MULTI_DAY)
        if not hasattr(engine, "session_profile"):  # a duck-typed engine (unit tests)
            return rules_for(names, engine.policy(), engine.level())
        from kaibot.engine import profile_rules

        prof, paper = engine.session_profile()  # M38 (#1907, #1906, #1908, #1909): the run's profile in force
        names, no = engine.session_rule_names(names), engine.profile_nets_off()
        key = (names, engine.level(), prof and (prof.profile_id, prof.version), paper, no)
        if key not in cache:
            cache.clear()
            cache[key] = profile_rules.profile_rules(prof, names, engine.policy(), engine.level(), paper=paper,
                                                     nets_off=no)
        return cache[key]

    def known_ids() -> set[str]:
        ids = {str(x) for p in engine.pos.values() for x in (p.order_id, p.stop_order_id, p.target_order_id,
                                                             p.exit_order_id) if x}
        return ids | set(engine._md_exits) | engine.own_order_ids()  # M9 1.13: closed trades' orders too

    ld = LiveDaily(engine.broker, engine.journal, engine.now, rules if rules is not None else current, load,
                     EngineAccount(engine), next_session=nxt, prev_session=prev,
                     event=lambda kind, body: engine.store.event(kind, body, engine._rid()),
                     known_order_ids=known_ids, session_close=lambda d: engine_close(engine.broker.calendar(str(d)), d),
                     store=engine.store, reenable=switches.get(REENABLE_FLAG), ca=ca, review=review,
                     shadow=shadow, note=note, filing_flags=filing_flags,
                     quotes=quotes if quotes is not None else presend_quotes(engine), entry_checks=entry_checks,
                     halts=halts)
    if hasattr(engine, "profile_nets_off"):  # M38 B4 (#1908)
        ld.auto_halts_off = lambda: "net_auto_halts" in engine.profile_nets_off()
    if hasattr(engine, "daily_loss_cap"):
        ld.daily_stop_pct = engine.daily_loss_cap
    if hasattr(engine, "session_profile"):  # M38 B5 (#1909): the stocks the run may choose from
        from kaibot.engine import profile_rules

        ld.profile_view = lambda data: profile_rules.profile_view(engine.session_profile()[0], data)
        ld.view_key = lambda: (p := engine.session_profile()[0]) and (p.profile_id, p.version)
    # E-1 (#1196): the send loop's beat, through the engine's progress hook (engine/__main__ sets it to its beat;
    # read at each call, so a hook set after this build is the one used)
    ld.progress = lambda st: engine.on_progress(engine._daily_status(dict(st)))
    return ld


PRESEND_QUOTE_DEADLINE_S = 8.0  # the gate's one quote read per tick ends by then (the send window is seven ticks)
# Audit 3, E-1: when the venue refuses the one request, the stocks are read one by one for at most this long in all
# (a single read still ends by its own deadline); a stock not reached by then has no quote (its buy is held)
PRESEND_QUOTES_EACH_S = 15.0
# Engine audit A2, E3 (`LiveDaily._refresh_quotes`): a quote read longer ago than this is read again before its buy is
# judged, this many stocks a request (one request of the `alpaca` budget), and at most this long a pass in all
PRESEND_REFRESH_S = 30.0
PRESEND_REFRESH_BATCH = 20
PRESEND_REFRESH_TOTAL_S = 15.0
NO_QUOTES_BUYS = 3  # `LiveDaily._note_no_quotes`: this many buys without a quote before "no quote at all" is an alarm
HELD_AGAIN = 3  # `LiveDaily._note_held_again`: a stock held for the same quote reason this many sessions in a row
QUOTE_REASONS = ("no price quote", "no fresh quote")
# the answers that mean "this request is wrong" (Alpaca: 400 "invalid symbol" for the whole request when it does not
# know one name; 404, 422 likewise). Not 401/403 (the keys), 429 (the budget) or no answer: reading again one by one
# would fail the same way and only cost time
REQUEST_REFUSED = (400, 404, 422)


def read_quotes(read: Callable[[Sequence[str]], Mapping[str, dict]], symbols: Sequence[str], *,
                each_s: float = PRESEND_QUOTES_EACH_S,
                clock: Callable[[], float] | None = None) -> tuple[dict[str, dict], dict[str, str], str | None]:
    """Audit 3, E-1: the pre-send gate's quote read. Returns (quotes by symbol, {symbol: why it could not be
    read}, the first error or None). One bad or unknown name must not switch the live-quote check off for the
    other names:

    - a name that is not a ticker (`protocol.is_ticker`: a daily-store key) is never asked for;
    - the tickers are asked for in one request, as before. When it fails without an answer (time-out, network, a
      5xx, the budget), none of them has a quote, as before;
    - when the venue REFUSES the request (`REQUEST_REFUSED`), each ticker is asked for on its own, for at most
      `each_s` seconds in all: the ones the venue answers for keep their check, the others are named.

    A stock the venue simply has no quote for (a good answer without a row) is not an error and is not named."""
    import time as _time

    clock = clock or _time.monotonic
    unread = {x: "not a ticker: not asked for" for x in symbols if not is_ticker(x)}
    names = [x for x in symbols if is_ticker(x)]
    if not names:
        return {}, unread, ("no ticker among the plan's symbols" if unread else None)
    try:
        return dict(read(names) or {}), unread, ("not a ticker: " + ", ".join(sorted(unread))[:160] if unread
                                                 else None)
    except Exception as e:
        first = f"{type(e).__name__}: {e}"[:200]
        if not (isinstance(e, BrokerError) and e.status in REQUEST_REFUSED) or len(names) == 1:
            return {}, {**unread, **dict.fromkeys(names, first)}, first
    out: dict[str, dict] = {}
    stop = clock() + each_s
    for x in names:
        if clock() > stop:
            unread[x] = f"not read: the one-by-one read took longer than {each_s:g} s"
            continue
        try:
            out.update({k: v for k, v in dict(read([x]) or {}).items() if k == x})
        except Exception as e:
            unread[x] = f"{type(e).__name__}: {e}"[:200]
    return out, unread, first


def presend_quotes(engine) -> Callable[[Sequence[str]], Mapping[str, dict]] | None:
    """M9 1.16 (#441): the pre-send gate's quote source for the live engine: the market-data client's latest IEX
    quotes with a deadline (`AlpacaData.quotes_within`). None for any other data client (a replay's stored bars, a
    test fake): no gate there, so research and replay results cannot change."""
    fn = getattr(getattr(getattr(engine, "market", None), "data", None), "quotes_within", None)
    return (lambda symbols: fn(list(symbols), PRESEND_QUOTE_DEADLINE_S)) if callable(fn) else None


@dataclass(frozen=True)
class _ReconView:
    """The two things `reconcile.compare` reads of an order manager."""

    foreign: dict
    orders: dict


def calendar_close(cal: dict | None) -> time | None:
    """The close of a session from the broker's calendar row (Alpaca: "16:00" or "13:00")."""
    v = str((cal or {}).get("close") or "")
    try:
        hh, mm = v.replace(":", "")[:2], v.replace(":", "")[2:4]
        return time(int(hh), int(mm))
    except ValueError:
        return None


def engine_close(cal: dict | None, day: date) -> time:
    """The live engine's session close: the broker's calendar row's close. QA-Ops audit (25 Nov 2026): a missing row
    or close is a failed read (it raises), so LiveDaily falls back to its local calendar instead of 16:00."""
    close = calendar_close(cal)
    if close is None:
        raise ValueError(f"the broker's calendar has no close for {day}")
    return close


def rules_for(names: Sequence[str], pol: RiskPolicy, level: str, *, custom: Mapping | None = None,
              paper: bool = False, market_filter: bool | None = None,
              nets_off: frozenset = frozenset()) -> list[Rule]:
    """The enabled multi-day rules at the run's level, each with its live builder (#205's book: risk/profiles).
    M38 B3 (#1907): `custom` (a Custom profile's settings, migration 0103's keys) sets the book's numbers on top of
    the level's live book, checked against `gate.book_ceilings("custom", paper)`: relaxed values only when `paper`
    is True, refused (ValueError) otherwise. Without `custom` the book is exactly today's.
    M38 B2 (#1906): `market_filter=False` (a Flexible or Custom profile with the filter off) runs each rule that has
    the SPY 200-day filter without it: its pre-registered `nofilter` neighbour (docs/prereg/addenda/
    trend_momentum_nofilter_profile.md), under the rule's own name, so the run's sleeves and orders stay the rule's.
    None (the default) keeps each rule exactly as registered.
    M38 B4 (#1908): `nets_off` (a Custom run's net switches off) is carried on each Rule (the send pass reads
    `pass_cap`); empty (the default) is today's."""
    from kaibot.risk.gate import CUSTOM_BOOK_KEYS, book_ceilings, custom_book_limits
    from kaibot.risk.profiles import rule_book_limits
    from kaibot.strategies import registry

    out = []
    for n in registry.multi_day_names(names):
        s = registry.get(n)
        if market_filter is False and getattr(s, "market_filter", False) is True \
                and "market_filter" in {f.name for f in dataclasses.fields(s)}:
            s = replace(s, market_filter=False)
        lim, ceil = live_limits(s, pol, rule_book_limits(n, level)), None
        if custom is not None:
            ceil = book_ceilings("custom", paper)
            lim = custom_book_limits(lim, {k: v for k, v in custom.items() if k in CUSTOM_BOOK_KEYS}, ceil)
        out.append(Rule(s, live_builder(s, lim, ceil), frozenset(nets_off)))
    return out


# #1204 (audit 4, E-12): the daily store's action types -> the kinds of corp_guard.Link
STORE_KINDS = {"name_change": "symbol_change", "spin_off": "spin_off", "cash_merger": "cash_merger",
               "redemption": "cash_merger", "stock_merger": "stock_merger",
               "stock_and_cash_merger": "stock_and_cash_merger", "worthless_removal": "worthless_removal"}


class StoreActions:
    """#1204 (audit 4, E-12), here and not in corp_guard.py because only this module may read the daily store (#124,
    test_the_live_engine_never_imports_the_daily_store): the second source of the corporate actions of held stocks:
    the daily store's action table (`<store>/corporate_actions.parquet`, written by scripts/fetch_daily.py from the
    same Alpaca endpoint, with the merger and removal types of #1240 and the verified fixes). `(today, symbols) ->
    [Link]` of symbol changes, spin-offs, mergers, redemptions and worthless removals of these symbols that went ex
    from LOOKBACK_DAYS before today up to today (point-in-time: nothing dated after today). A missing file is no
    action; an unreadable one raises (the caller says it once)."""

    LOOKBACK_DAYS = 60

    def __init__(self, root) -> None:
        from pathlib import Path

        self.root = Path(root)

    def __call__(self, today: date, symbols: Sequence[str]) -> list[Link]:
        import json

        from kaibot.ingest.daily_bars import actions_path  # research store: this module is its one live reader

        syms = {str(s).upper() for s in symbols if s}
        p = actions_path(self.root)
        if not syms or not p.is_file():
            return []
        import pyarrow.parquet as pq

        start = today - timedelta(days=self.LOOKBACK_DAYS)
        out: list[Link] = []
        for r in pq.read_table(p).to_pylist():
            kind = STORE_KINDS.get(str(r.get("type") or ""))
            sym = str(r.get("symbol") or "").upper()
            on = r.get("ex_date")
            if kind is None or sym not in syms or r.get("dup") or on is None or not (start <= on <= today):
                continue
            try:
                raw = json.loads(r.get("raw") or "{}")
            except ValueError:
                raw = {}
            new = ""
            if kind == "symbol_change":
                if str(raw.get("old_symbol") or "").upper() != sym:
                    continue  # the row of the new symbol
                new = str(raw.get("new_symbol") or "").upper()
            elif kind == "spin_off":
                new = str(raw.get("new_symbol") or "").upper()
            elif kind in ("stock_merger", "stock_and_cash_merger"):
                new = str(raw.get("acquirer_symbol") or "").upper()
            ratio = r.get("cash") if kind == "cash_merger" else r.get("ratio")
            ratio = float(ratio) if ratio is not None and ratio == ratio and ratio > 0 else None
            ref = "store-ca:" + (str(r.get("id") or "") or f"{sym}:{r.get('type')}:{on}")
            out.append(Link(kind, sym, new, str(on), ratio, ref))
        return out
