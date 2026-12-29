"""The deterministic simulation of M12 ticket 3.2 (#464): whole engine sessions under one seed.

One seed gives one run of the REAL engine (`Engine.tick`, the live daily path, the order manager, the journal, the
journal store and its replicator) against the simulated venue behind `FaultyBroker`, a faulty market-data client and
a faulty Supabase (`kaibot.broker.faulty`). Nothing in the engine is edited or patched; the simulation only owns
what the engine does not: the clock, the venue, the replica, the owner, the watchdog, and the power switch.

The run (`Scenario.from_seed`) covers four evenings and three sessions:

    D0 evening   a paper run starts; the rule decides for D1 once the daily view of D0 is there
    D1, D2       a send window each (15:50-15:57 ET), fills, the close, the evening's decision (or no decision day)
    D3           the world is healed before the open: no more faults. The last window carries, or sends late, what
                 the earlier sessions lost, and the run must end where the latest decision wanted it

in a week the seed draws (`Week`, audit 2 5.16): the four summer sessions of 31 Jul-6 Aug 2026 (half the seeds), or
Thanksgiving week 2026 (a holiday on Thu 26 Nov, a 13:00 close on Fri 27 Nov; also with the broker's calendar down
that Friday), or the March and October weeks in which New York changes its clocks while Berlin, where the Mac is, has
not yet or already has. The new weeks run the live process's engine (`Engine(intraday=False)`, engine/book_loop.py).

And on the way, drawn from the seed: which evenings decide and what they want; when each evening's daily view
arrives (sometimes only the next morning); the faults of `FaultProfile`; an owner who may press "Flatten and stop";
outages (the process is killed at a journal step or a venue call, counted from a moment of the run, and comes back
after seconds, minutes, a missed window or a missed night) and pauses (the process sleeps and wakes); and the real
watchdog (`engine/watchdog.Watchdog`), which acts on a stale heartbeat whether the engine is dead or only paused.

What is checked (`Checker`), after EVERY pass of the loop and once more at the end, are the nine invariants of the
engine audit (docs/research/engine_audit/report.md, "What to build so the engine keeps finding its own edge
cases"), in the form this engine gives them:

    1 the ledger's cash and shares are the fold of the journalled fills, to the cent
    2 every execution is booked at most once, and none is booked that the venue does not have
    3 at most one working venue order per decision (client order id without its attempt), across restarts
    4 an order's state never leaves a final state; its filled quantity never falls
    5 no buy beyond the target: shares held plus working buys never exceed the latest journalled target (per sleeve)
    6 no short position, no negative cash
    7 at quiescence the ledger equals the venue, no order is unconfirmed, the replica has every row
    8 journal sequence numbers are gapless; every order at the venue had its intent journalled first
    9 no order outside its window (the session's real one: 12:50-12:59 on a 13:00 close), and no daily view from
      the future
   11 a pass without an error inside a fill session's window, with its decision journalled, has journalled the send
      (audit 2 5.16: an engine that takes an early close for a regular one waits for 15:50 and misses it; #733)
   13 on the live process's engine, at quiescence: every session's close is official (third audit, W-1 / W-5: its
      SPY return is the daily close over the close before it, never a minute bar's), read from the complete bar, and
      the replica's rows of the day and of its positions say what the ledger says (`Checker.official_closes`)
   7b at every session's close plus 30 minutes, when nothing could have hidden or delayed a fill (no outage that
      session, no venue fault in its last hour, no account activity still held back), the ledger equals the venue
      (audit 3 T-6: until then books = broker was checked once, after the healed last session)
   14 "Flatten and stop" pressed at least five minutes before a session's close, with no outage from the press on and
      no venue fault that session: by that close plus 30 minutes the venue holds nothing of the run and the run has
      ended (audit 3 T-6, #822 class 2: a flatten a minute after the 15:50 send finished at 09:32 the next session)
   17 in the store mode (audit 8 T8-1, `run_seed(..., store=True)`, tests/dst/nightstore.py): the view comes from a
      real daily store the real night job fills, through the live loader, the entry checks and the corporate-action
      guard; a decision is missing only after a drawn data fault, and never without a reported reason
   12 due and refused sales, fenced buys (12a-c) and due buys (12d, audit 3 T-5) reach the venue in their window

A liveness mode (audit 3 T-5, `run_seed(..., liveness=True)`, `Scenario.keep`): two faults are not healed for the
last session, until 30 minutes after its close: the cancels of the stock whose fail-safe stop rests at the venue at
the heal are lost, and one read endpoint stays down. 12a then requires every other stock's due sale to go out in that
window, and 12d every due buy that does not need the kept read; the end state excuses only that stock and, with a
kept read a buy waits for, the buys. A seed in this mode is an extra run: its ordinary run keeps the healed last day.

and one liveness check at the end: after the healed last session the book holds exactly the names the latest
decision wanted (or nothing, when the owner flattened).

A failure names the seed; `python tests/dst/run_seed.py <seed>` runs it again and prints the trace.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import math
import os
import random
import shutil
import sqlite3
import tempfile
import uuid
from dataclasses import dataclass, field, fields, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

import nightstore
import numpy as np
import pandas as pd
import profiles
from dividends import NET_FACTORS, TWICE, Dividends
from fakes import FakeStore

from kaibot.broker import faulty
from kaibot.broker.faulty import (
    AUDIT2_FAULTS,
    CA_FAULTS,
    DEFAULT_FAULTS,
    DOWN_ENDPOINTS,
    DOWN_MINUTES,
    NETWORK_FAULTS,
    SPLIT_ORDER_RULES,
    SPLIT_ORDERS_DEFAULT,
    FaultProfile,
    FaultyBroker,
    FaultyData,
    FaultyStore,
    Forced,
)
from kaibot.broker.protocol import BrokerError
from kaibot.broker.sim import NY, WORKING, SimBroker
from kaibot.engine import failsafe, official_close
from kaibot.engine import live_daily as ld
from kaibot.engine.clock import SimClock
from kaibot.engine.core import Engine
from kaibot.engine.daily import DailyData
from kaibot.engine.journal import (
    ID_TABLES,
    JSEQ_TABLES,
    Journal,
    JournalCorrupt,
    JournalStore,
    Replicator,
    canon,
    select_rows,
)
from kaibot.engine.lease import LeaseLost
from kaibot.engine.market import LiveMarket
from kaibot.engine.official_close import DailyCloses
from kaibot.engine.orders import TERMINAL, UNCONFIRMED, St
from kaibot.engine.run_profile import main_run_net_off
from kaibot.engine.store import StoreError
from kaibot.engine.watchdog import Watchdog, book_reader
from kaibot.replay.history import HistoricalData
from kaibot.risk.profiles import load_profiles, rule_book_limits
from kaibot.strategies import momentum as mom
from kaibot.strategies.base import TargetList

D0, D1, D2, D3 = "2026-07-31", "2026-08-03", "2026-08-04", "2026-08-05"
D4 = "2026-08-06"  # the venue's calendar goes on: D3's evening has a next session to decide for
SESSIONS = (D1, D2, D3)
EVENINGS = (D0, D1, D2, D3)
REGULAR_CLOSE = "16:00"
FOCUS = {"lease_renew_fail": 6.0, "sale_refused": 2.5, "endpoint_down": 10.0}  # see Scenario.from_seed
NETWORK_FOCUS_SHARE, NETWORK_FOCUS = 0.25, 15.0  # final tests audit, finding 5: see Scenario.from_seed
# the liveness mode keeps one of them down: due sales go out all the same (#737). Not the open-orders list: without
# it the engine cannot learn of a stop the watchdog placed (it has no order id for it), so it can neither cancel it nor
# sell the shares it holds; that is the stop's design, not a lost send (the sale is refused and tried every minute).
# Nor the account activities: the books cannot equal the venue before they are read again, and with that read down
# to after the last close the next session would be the first chance (the world has none to give: invariant 7)
KEEP_ENDPOINTS = tuple(e for e in DOWN_ENDPOINTS if e not in ("open_orders", "activities"))
NEVER = datetime(2100, 1, 1, tzinfo=UTC)
BUYS_WITHOUT = ("order",)  # the one read a buy does not wait for: without the others the engine holds buys by design
# (positions: `reducing_only`; open orders: the send's `open_unread`; account: no buying power; activities: unbooked)
BAND_SHARE = 0.35  # audit 2, 5.20: the share of the new weeks' seeds whose book stop is in band mode
# fourth audit, E-2 (#1193): the share of the new weeks' seeds whose venue answers each submit slowly (`slow_venue`),
# and the seconds an answer takes, drawn per try: 4 Dec took 4.9 s an order; 20 s is the adapter's deadline
SLOW_SHARE = 0.3
WD_POLL_S = 15  # E-1 (#1196): the watchdog's poll interval (engine/watchdog.POLL_S)
DEADMAN_STALE_S = 180  # the SQL dead-man's age (engine/watchdog.DEADMAN_STALE_S)
SLOW_SECONDS = ((1.0, 2.0, 5.0), (2.0, 5.0, 10.0, 20.0))
PAPER_SPLIT_SHARE = 0.5  # #868 follow-up: the share of the new weeks' seeds whose paper venue leaves a split unapplied
# audit 3, T-9 (#865): the share of the seeds drawn into the watchdog's close of an unbooked buy (#807's path): the
# first buy's activity hidden for DROP_MINUTES' longest delay (1500 minutes, past the next session's close), the
# watchdog on, and the engine paused over the next session's close. Seeds 1-600 had no such case at all
WATCHDOG_CLOSE_SHARE = 0.1
# audit 4, T-7 (#1215): the share of the seeds (live process's engine, three stocks) whose venue pays cash dividends,
# and their chance per (held symbol, session); its own stream (nothing else the seed draws moves, `dividend_draw`)
DIVIDEND_SHARE = 0.3
# audit 4, T-7 (#1215): the share of the scripted seeds (three stocks, live process's engine) whose plan resizes: one
# later decision that keeps a held name sets `resize=True`, and that name opens far up in the session before it
# (`Scenario.spikes`, a drawn ATR change: one opening print, so its day's true range and its 20-session ATR jump and
# its size falls outside the 10% buffer, while the prices it trades and closes at stay as they were); its own stream
RESIZE_SHARE = 0.25
RESIZE_SPIKES = (1.3, 1.45, 1.6)
DIVIDEND_P = (0.35, 0.6, 0.9)
# The engine defects the dividend venue found, each held by a switch until Backend-quant's fix was on main. All
# three below are fixed (test_dst_dividends.py runs each as a plain test). Audit 6, T-3 (#1684) turned the switches
# on and the per-PR seeds found a fourth: #1779, a dividend and a spin-off of one stock on the same ex-date leave the
# ledger above the venue (seed 130, a strict xfail in test_dst_dividends.py). The switches stay off until it is fixed:
#   #1395  a dividend accrued on shares bought in the ex-date session: almost every dividend seed reaches it, so
#          until it is fixed the seeds draw dividends (`dividend_draw`) and the venue pays none (DIVIDEND_IN_SEEDS)
#   #1307  a payment at a different net amount leaves the ledger at the accrued cash for good
#   #1394  a DIV row listed twice in one read is booked as a second dividend
DIVIDEND_IN_SEEDS = False
DIVIDEND_NET_IN_SEEDS = False
DIVIDEND_TWICE_IN_SEEDS = False


def dividend_draw(seed: int) -> tuple[float, bool, bool]:
    """Audit 4, T-7 (#1215): a seed's dividends, from their own stream: the chance per (held symbol, session) (0.0:
    none), and whether the net may differ and the row may be listed twice. Before the switches above."""
    rv = random.Random(f"kaibot-dst-dividend-{seed}")
    if rv.random() >= DIVIDEND_SHARE:
        return 0.0, False, False
    return rv.choice(DIVIDEND_P), rv.random() < 0.5, rv.random() < 0.5
# audit 6, T-3 (#1684): kinds of event that existed only as hand-written single cases, now drawn by a share of the
# seeds (live process's engine, three stocks, the new weeks), from their own stream (`seed_events`): nothing else a
# seed draws moves. Each drawn seed gets one or two of them, on top of everything else it draws (kills, pauses, the
# venue's faults), so they meet the combinations no hand-written case has:
#   halt              ("halt", symbol, from, until) in `host`, with the trade-halt feed on (`halt_feed`)
#   refused_buy       Forced("submit_refused", "|<symbol>|buy", n): the venue refuses the buy n times (403)
#   auth_burst        Forced("auth_burst", "|<minute>"): every call of one to three minutes is refused 401
#   duplicate_answer  Forced("duplicate_answer", "|<symbol>|buy", status): the buy is taken, answered as a duplicate
#   ca_rename         Forced("ca_rename", "<symbol>|<session>"): a held stock changes its ticker before the open
#   ca_stock_merger   Forced("ca_stock_merger", "<symbol>|<session>"): a held stock is bought for the acquirer's shares
#   journal_fail      ("journal_fail", from, until) in `host`: the journal's disk fails for minutes
#   clock_back        ("clock_back", at, seconds, since) in `host`: the Mac's clock runs fast and steps back
SEED_EVENTS_SHARE = 0.3
SEED_EVENTS = ("halt", "refused_buy", "auth_burst", "duplicate_answer", "ca_rename", "ca_stock_merger",
               "journal_fail", "clock_back")


# the band table of a band-mode run (trend_momentum at balanced): a 95% line of 0.01%, so the alert (a record, nothing
# sold) is met about once a session, and a 99% line far beyond the simulation's gentle walks, so the band is read and
# judged at every check and never ends the book (the book's end is its own tests' business: test_m11_book_band)
BAND_TABLE = {"rule": "trend_momentum", "level": "balanced", "horizons": [5, 20, 252], "q95": [0.0001, 0.0001, 0.0001],
              "q99": [0.08, 0.12, 0.2], "source": {"window": ["2017-05-01", "2024-12-31"], "dst": True}}
MAC = ZoneInfo("Europe/Berlin")  # the owner's Mac: launchd runs the nightly bar refresh on its wall clock


# ---------------------------------------------------------------- the week a seed runs in (audit 2, 5.16)
@dataclass(frozen=True)
class Week:
    """The calendar of a run: the evening D0, the sessions D1-D3 and the next session D4 (the venue's calendar goes
    on, so D3's evening has a session to decide for). `closes`: early closes, ((day, "HH:MM" ET), ...); `holidays`:
    weekdays inside the run on which the market is closed (the world runs the engine through them, as the Mac
    would); `calendar_down`: spells in which the broker's calendar cannot be read, ((day, "HH:MM", "HH:MM" ET), ...):
    from just after the first read at or after the first time (that one still answers) to the second, every read
    raises, whatever day it asks for. With "09:31" the session's start at the open has read the day's row and the
    calendar goes down in the same second: the daily path's read of the day's close fails, and the session's close
    comes from the calendar-unreadable fallback (#733: the local early-close table)."""

    name: str
    days: tuple[str, str, str, str, str]
    closes: tuple = ()
    holidays: tuple = ()
    calendar_down: tuple = ()

    @property
    def evenings(self) -> tuple[str, ...]:
        return self.days[:4]

    @property
    def sessions(self) -> tuple[str, ...]:
        return self.days[1:4]

    def close(self, day: str) -> str:
        """The session's close, "HH:MM" ET."""
        return dict(self.closes).get(str(day), REGULAR_CLOSE)

    def minutes(self, day: str) -> int:
        """The session's length in minute bars (390, or 210 on a 13:00 close)."""
        hh, mm = (int(x) for x in self.close(day).split(":"))
        return hh * 60 + mm - 570

    def kinds(self) -> set[str]:
        """The session types this week has (what the generator must reach)."""
        k = set()
        if any(d in self.days for d, _ in self.closes):  # (a close of the history before the run is not one)
            k.add("early_close")
        if any(self.days[0] < h < self.days[4] for h in self.holidays):
            k.add("holiday")
        if len({d[:4] for d in self.days[:4]}) > 1:
            k.add("year_change")  # audit 3, T-11 (#863): the evenings and sessions cross 31 Dec
        if self.calendar_down:
            k.add("calendar_unreadable")
        utc = {pd.Timestamp(f"{d} 12:00", tz=NY).utcoffset() for d in self.days}
        if len(utc) > 1:
            k.add("dst_change")  # New York's clocks change inside the run
        gap = {pd.Timestamp(f"{d} 12:00", tz=NY).utcoffset() - pd.Timestamp(f"{d} 12:00", tz=MAC).utcoffset()
               for d in self.days}
        if gap != {timedelta(hours=-6)}:
            k.add("dst_gap")  # New York is five hours behind Berlin, not six: the Mac's schedule moves
        return k or {"regular"}


SUMMER = Week("summer", (D0, D1, D2, D3, D4))  # four summer sessions, the world as it was until 5.16
# Thanksgiving week 2026: Wed 25 Nov a regular session, Thu 26 Nov closed, Fri 27 Nov closes at 13:00 ET (send window
# 12:50-12:57), Mon 30 Nov regular; the run starts on the evening of Tue 24 Nov
THANKSGIVING = Week("thanksgiving", ("2026-11-24", "2026-11-25", "2026-11-27", "2026-11-30", "2026-12-01"),
                    closes=(("2026-11-27", "13:00"),), holidays=("2026-11-26",))
# the same week with the broker's calendar unreadable for the early close: the window must come from the engine's
# local table (live_daily.LOCAL_EARLY_CLOSES, #733), not from the regular 16:00 close
THANKSGIVING_NO_CALENDAR = Week("thanksgiving_no_calendar", THANKSGIVING.days, closes=THANKSGIVING.closes,
                                holidays=THANKSGIVING.holidays, calendar_down=(("2026-11-27", "09:31", "16:30"),))
# the March gap: New York moves to summer time on Sun 8 Mar 2026, Berlin only on Sun 29 Mar. The run crosses New
# York's change between D0 (Fri 6 Mar, EST, UTC-5) and D1 (Mon 9 Mar, EDT, UTC-4), inside the gap weeks
MARCH_GAP = Week("march_gap", ("2026-03-06", "2026-03-09", "2026-03-10", "2026-03-11", "2026-03-12"))
# the October gap: Berlin moves back on Sun 25 Oct 2026, New York only on Sun 1 Nov. The run starts in the gap
# (Thu 29 Oct, Fri 30 Oct: New York five hours behind Berlin) and crosses New York's change before D2 (Mon 2 Nov, EST)
OCTOBER_GAP = Week("october_gap", ("2026-10-29", "2026-10-30", "2026-11-02", "2026-11-03", "2026-11-04"))
# audit 3, T-11 (#863): the year-end weeks. Christmas week 2026: Mon 21 Dec the evening, Tue 22 and Wed 23 regular,
# Thu 24 Dec closes at 13:00 ET (send window 12:50-12:57), Fri 25 Dec closed; the next session is Mon 28 Dec
CHRISTMAS = Week("christmas", ("2026-12-21", "2026-12-22", "2026-12-23", "2026-12-24", "2026-12-28"),
                 closes=(("2026-12-24", "13:00"),), holidays=("2026-12-25",))
# the same week with the broker's calendar unreadable on 24 Dec (the window from live_daily.LOCAL_EARLY_CLOSES)
CHRISTMAS_NO_CALENDAR = Week("christmas_no_calendar", CHRISTMAS.days, closes=CHRISTMAS.closes,
                             holidays=CHRISTMAS.holidays, calendar_down=(("2026-12-24", "09:31", "16:30"),))
# the year change: Tue 29 Dec the evening, Wed 30 and Thu 31 Dec regular, Fri 1 Jan 2027 closed, Mon 4 Jan 2027 the
# last session (its decision is the first of the new year), Tue 5 Jan the next. Its history crosses 24 and 25 Dec
NEW_YEAR = Week("new_year", ("2026-12-29", "2026-12-30", "2026-12-31", "2027-01-04", "2027-01-05"),
                closes=(("2026-12-24", "13:00"),), holidays=("2026-12-25", "2027-01-01"))
WEEKS = (SUMMER, THANKSGIVING, THANKSGIVING_NO_CALENDAR, MARCH_GAP, OCTOBER_GAP, CHRISTMAS, CHRISTMAS_NO_CALENDAR,
         NEW_YEAR)
WEEK_WEIGHTS = (4, 1, 1, 1, 1)  # half the seeds stay in the summer week, the other half are spread over the new ones
YEAR_END = (CHRISTMAS, CHRISTMAS_NO_CALENDAR, NEW_YEAR)
YEAR_END_SHARE = 0.25  # #863: the share of the non-summer seeds moved to a year-end week (their own draw)


def first_draw(seed: int) -> Week:
    """The week a seed drew before the year-end weeks (#863): a test that keeps a seed for the scenario it found
    there runs it in this week (`run_seed(seed, week=first_draw(seed))`), as a regression line names its week."""
    return random.Random(f"kaibot-dst-week-{seed}").choices(WEEKS[:5], weights=WEEK_WEIGHTS)[0]


def week_of(seed: int) -> Week:
    """The week a seed runs in. Its own draw (not the scenario's stream), so a seed that stays in the summer week
    draws exactly the scenario it drew before 5.16."""
    week = first_draw(seed)
    ry = random.Random(f"kaibot-dst-year-end-{seed}")  # audit 3, T-11 (#863): its own draw; a summer seed stays
    if week is not SUMMER and ry.random() < YEAR_END_SHARE:
        week = ry.choice((*YEAR_END, NEW_YEAR))  # the year change as often as the two Christmas weeks together
    return week
STOCKS = ("B", "C", "D")
MD = "trend_momentum"
AMOUNT = 50_000.0
VENUE_CASH = 100_000.0
HISTORY_DAYS = 6  # sessions of minute bars before D0 (the market's history load; few, see daily_from)
DAILY_SESSIONS = 300  # sessions of daily bars up to D4 (daily_from): the real rule's 200-day market filter and more
SEND, CLOSE = 380, 390  # the minute bars at 15:50 and (one past the last) at 16:00
MARKET_PURPOSES = ("buy", "sell", "resize", "carry", "target")  # the daily path's near-close orders
# invariant 12: venue faults of a minute that leave it a chance to sell (what the invariant is about, and the marks)
# audit 4, T-6 (#1214), invariant 14b: an undisturbed "Flatten and stop" sells each sleeve in ONE sale, and the venue
# is flat this many minutes after the first of them (T-6's plant 2, a sale one share short, finished 34 minutes later)
FLATTEN_MINUTES = 10
SALE_NEUTRAL = ("sale_refused", "submit_refused", "calendar_down", "mark_bad")
CANCEL_FAULTS = ("cancel_lost", "cancel_late")  # 12d (and the kept ones for 12a): a fault of one stock's order
log = logging.getLogger("kaibot.dst")
SAID = {  # the journal entries the trace shows, with the fields that tell the story
    "md_sale_refused": ("session", "sales"),  # R7-QA-1
    "run": ("run_id", "amount"), "om_intent": ("coid", "side", "qty", "type"), "om_state": ("coid", "state", "reason"),
    "fill": ("coid", "activity", "side", "qty", "px"), "md_decision": ("session", "fill_session", "late", "note"),
    "md_send": ("session", "late_of", "targets"), "md_sent": ("session", "sent", "skipped"),
    "md_decision_lost": ("session", "fill_session", "why"),
    "md_cancel": ("day", "sides", "reason"), "md_withheld": ("session", "symbol", "why"),
    "md_book_end": ("drawdown_pct",), "reconcile": ("when", "ok"),
    "stock_merger": ("symbol", "new_symbol", "qty", "cash"),  # #856; in seeds since audit 6 T-3 (`seed_events`)
}


# Engine defects the simulation found that are still open: issue -> what the generator leaves out so that every
# seed does not trip over the same one. Each has a strict xfail (test_dst.py, or its kind's file); remove both then.
KNOWN: dict[int, str] = {
    # #529 is fixed (audit 2, 5.13, #693): a buy booked after the decision is sold by the decision in force
    # (LiveDaily._booked_late), and a watchdog close of its shares before the booking is booked against it
    # (LiveDaily._book_failsafe_closes); the generator draws the 1500-minute activity delay (faulty.DROP_MINUTES)
    # #780 is fixed: a spin-off's new ticker, which the daily store never has, is sold in the session's own window
    # as a full-position sale, unsized, and the rest of the send goes out (test_dst_corporate_actions.py)
    # #926 is fixed: a cancel whose single-order read fails is confirmed by the open orders, the activities and the
    # position (OrderManager._gone_from_open), so a down order read no longer holds sales behind cancelled stops
    # #929 is fixed: a failed read of the account's shorting_enabled is tried again at the next pass of the same send
    # window (LiveDaily._shorting_due), so one 429 at 15:50 no longer skips the session's buys
    # #989 is fixed by #987: a fail-safe sale booked to the sleeve counts as sold (daily.ended_buys), so the carry-over
    # no longer buys back a name the watchdog closed after the decision in force (#865's watchdog-close focus found it)
}


class Kill(BaseException):
    """The process dies here. Not an `Exception`: the engine must not be able to catch it."""


def et(day: str, hhmm: str, sec: int = 0) -> datetime:
    return (pd.Timestamp(f"{day} {hhmm}", tz=NY) + pd.Timedelta(seconds=sec)).tz_convert(UTC).to_pydatetime()


def session_open(day: str) -> datetime:
    return et(day, "09:30")


def mac_time(day: str, hhmm: str) -> datetime:
    """A wall time on the owner's Mac (Berlin), in UTC."""
    return pd.Timestamp(f"{day} {hhmm}", tz=MAC).tz_convert(UTC).to_pydatetime()


# ---------------------------------------------------------------- the scenario of a seed
@dataclass(frozen=True)
class Outage:
    """The engine goes away. `kill`: at the `effects`-th effect (a journal append, a venue write, a replica write;
    with `orders_only`, only those of the order path) counted from `arm`, before or after that effect; it is back
    `down` minutes later. Not `kill` (a pause): the process sleeps from `arm` for `down` minutes and wakes; its
    monotonic clock runs on (a process that is only stopped).

    `mac` (audit 2, 5.17): the whole Mac sleeps from `arm` to `until` (or `down` minutes): the engine, the watchdog
    (it runs on the same Mac) and the monotonic clock stop, while the wall clock, the venue, Supabase and the daily
    store go on. The pass at `arm` is the last one (its heartbeat is the last the watchdog and the dead-man see). At
    the wake the watchdog runs first, then the engine wakes where it was (one loop pass hours after the last) or,
    with `restart`, is started again (a new process)."""

    arm: datetime
    down: int
    kill: bool = True
    effects: int = 1
    orders_only: bool = False
    after: bool = False
    mac: bool = False
    until: datetime | None = None
    restart: bool = False

    @property
    def wake(self) -> datetime:
        return self.until if self.until is not None else self.arm + timedelta(minutes=self.down)


@dataclass(frozen=True)
class Scenario:
    seed: int
    plan: dict  # fill session -> the names the rule wants to hold (a tuple), or None: not a decision day
    ready: dict  # evening -> when its daily view is in the daily store
    outages: tuple = ()
    flatten: datetime | None = None  # the owner presses "Flatten and stop"
    watchdog: bool = False
    profile: FaultProfile = DEFAULT_FAULTS
    sparse: bool = True  # skip quiet minutes of the session (the loop runs, the tick is not due)
    forced: tuple = ()  # faults a hand-written scenario names (kaibot.broker.faulty.Forced)
    heal: str | None = None  # the session before whose open the faults stop (None: the week's D3)
    week: Week = SUMMER  # audit 2, 5.16: the calendar the run is in
    book_loop: bool = False  # the live process's engine, `Engine(intraday=False)` (engine/book_loop.py)
    # audit 2, 5.17: the live process's loop around the engine (engine/__main__.py): the cross-machine lease and its
    # order fence (FencedBroker), the heartbeat that renews it, `before_tick`, and the gap watch (engine/gap.py)
    lease: bool = False
    # audit 2, 5.20: the multi-day book's stop, config/book_stop.yaml's `mode` ("fixed", the repository's; "band": the
    # world's own band table for the book, `World.band_config`)
    book_stop: str = "fixed"
    # #868 follow-up: the paper venue does not apply a split to the position until support corrects it this many
    # sessions later (FaultyBroker.paper_split_unapplied; None: the venue applies it, as live)
    paper_split: int | None = None
    # audit 3, T-5 (#860): the liveness mode. Faults the heal does NOT switch off for the last session, until 30
    # minutes after its close: ("cancel", symbol) every cancel of that stock's orders is lost ("stop": the stock
    # whose fail-safe stop rests at the venue at the heal, if any); ("endpoint", call) that read answers 503. The
    # other stocks' due orders must still leave in the last window (12a, 12d)
    keep: tuple = ()
    # audit 3, T-8 (#864): two multi-day rules on the same plan (the second, `Scripted2`, under mom_12_1_band's
    # name), so a stock is held in two sleeves and a fail-safe sale of it is booked to both (#855)
    rules: int = 1
    # audit 3, T-7 (#862): the big book. 0: the three stocks B, C, D; else that many synthetic names (`book_names`),
    # decided by the real trend_momentum rule (`rule`, #862) or a scripted plan of 20-30 of them in rank order, the
    # run's cash binding, and the independent size check (invariant 15)
    book: int = 0
    # audit 3, T-11 (#867): faults of the engine's own host, named by a hand-written scenario or, since audit 6 T-3
    # (#1684), by a share of the seeds (`seed_events`). Each a tuple:
    #   ("journal_fail", from, until)    every journal append in [from, until) fails: sqlite's "disk I/O error"
    #                                    (a full or failing disk), nothing written
    #   ("clock_back", at, seconds[, since])  the Mac's wall clock runs `seconds` fast from `since` (default: an
    #                                    hour before) and at `at` steps back to the right time (an NTP
    #                                    correction): the engine lives those seconds again. With since=None it is
    #                                    right until `at` and then stays `seconds` slow. The venue's, Supabase's
    #                                    and the monotonic clock do not step
    #   ("halt", symbol, from, until)    the venue halts the stock: no print in [from, until) (no bar, so no fill,
    #                                    and its latest quote is the one before the halt)
    #   ("loop_error", from, until)      every pass of the engine's loop in [from, until) raises before its tick: a
    #                                    defect or a broken read that trips the kill switch (MAX_ERROR_STREAK)
    host: tuple = ()
    # #849 (audit 3, 10C.7): the full-index book. The engine's daily view is the STORE's: one column per company of
    # the committed S&P 500 membership (714), named by its store key (225 current members as SYMBOL@ASOF, renamed
    # ones under a key that predates the rename, delisted ones under a key whose bars stop), read through the live
    # loader's own boundary (`live_daily.wide_boundary`). The venue knows only the tickers that trade that week
    # (`wide_universe`): invariant 16 (`Checker.ticker_side`)
    wide: bool = False
    # #1201 (audit 4, E-5): the engine reads the trade-halt feed (kaibot.ingest.trade_halts.HaltFeed) with a fake
    # fetch: the world's `host` halts as Nasdaq Trader's RSS at the world's clock, never the network. Off: no feed,
    # as before (a halted stock is then seen only by its stale quote)
    halt_feed: bool = False
    # #862 (audit 3, T-11, the real rule): who decides the big book. "scripted": the plan above (`Scripted`); "real":
    # trend_momentum itself (`Real`: its signals, filters, weekly rhythm and resize weeks, on `history_shapes`' bars),
    # and the plan is what it decides, worked out by the world from the same bars (`real_plan`)
    rule: str = "scripted"
    # #862: price moves a hand-written scenario names, (symbol, day, factor): from that session's open on, the stock's
    # minute bars (so its daily bars too) are `factor` times what they were: a gap at the open that the evening's view,
    # the rule's ATR and the venue all see
    moves: tuple = ()
    # 23/5 (Nasdaq, NYSE Arca, Cboe EDGX, MEMX and 24X from Sun 6 Dec 2026): the SIP's minute bars also hold
    # pre-market, after-hours and overnight prints (`with_extended_prints`), at prices far from the session's, so a
    # reader that takes one for a regular print books a wrong close (invariant 13) or trades on it (invariant 9)
    overnight: bool = False
    # final tests audit, finding 6: the venue's rule for resting GTC orders at a split (faulty.SPLIT_ORDER_RULES),
    # drawn per seed until Alpaca answers owner step B5, and whether the corporate actions draw reverse splits too
    split_orders: str = SPLIT_ORDERS_DEFAULT
    reverse_splits: bool = False
    # R17-ENGINE-1: a drawn split takes a ratio a float cannot hold (faulty.INEXACT_SPLIT_RATIOS), from hash keys of its
    # own. Never set by `from_seed`: every recorded seed runs as it did (a test sets it with `replace`)
    inexact_splits: bool = False
    # final tests audit, findings 5 and 6: account-wide 429 minutes and 1-3 execution partial fills (False: as before)
    audit_v1_venue: bool = True
    # audit 4, S-1: the run's level (its rule's exposure cap: 60% at balanced, 100% at aggressive, so the pot binds)
    level: str = "balanced"
    # fourth audit, E-2 (#1193): the seconds each answer to a submit takes, drawn per try (None: at once). The world's
    # clock moves with them inside the pass, so a send can run past its window and past the close (invariant 9)
    slow_venue: tuple | None = None
    # audit 4, T-7 (#1215): cash dividends at the venue (tests/dst/dividends.py): the chance of a dividend per (held
    # symbol, session) (0: only the ones `forced` names), and whether the net paid may differ from the declared amount
    # (90% or 101%; False: the declared amount, unless `forced` names one)
    dividend_p: float = 0.0
    dividend_net: bool = False
    dividend_twice: bool = False  # whether a payment's DIV row may be listed twice in every read (False: unless forced)
    # audit 4, T-7 (#1215): the fill sessions whose scripted decision resizes the held names (`TargetList.resize`),
    # and (symbol, day, factor): the stock's opening print of that session is `factor` times what it was (a spike in
    # the 09:30 bar: the day's open, so its range and the ATR, jump; the closes and the window's prices do not move)
    resize: tuple = ()
    spikes: tuple = ()
    # soak of 22 Dec 2026 (seed 516450405): the seed's own drawn events (`seed_events`) are in this scenario. They are
    # drawn only when the week is the seed's own draw (no week named), so its report says to run it without --week
    drawn: bool = False
    # M38 Q1 (#1916, decision 31): the run is a Custom profile's, with these settings (sorted (key, value) pairs of
    # gate.CUSTOM_BOOK_KEYS; value None is "off"). The book's limits are `gate.custom_book_limits` over the level's,
    # checked against `gate.book_ceilings("custom", broker_is_paper(<the engine's broker>))`, so relaxed values build
    # only on a broker the engine's own check proves paper. () is every other profile: the book as before
    custom: tuple = ()
    # M38 Q1 (#1916): the run is started from a profile with these saved settings, and the engine reads them
    # itself at every open (tests/dst/profiles.py: `saved`, `SWITCHES`, `ALL_OFF`). () is a run without a profile
    switches: tuple = ()
    kind: str = "custom"  # that profile's kind: default (saved as {}) | guided | flexible | custom
    # audit 8, T8-1: the store mode (tests/dst/nightstore.py): the daily view comes from a real store filled by the real
    # night job, through the live loader, with the daily entry checks and the corporate-action guard: ((evening, kind,
    # detail), ...), the drawn nights. `ready` is then what the nights make it. () is the world's own view, as before
    store: tuple = ()
    # (orders, turnover) of one send pass, in place of config/profiles.yaml's generous backstop (#1194), so that a
    # small world reaches it; None: the configuration's
    pass_cap: tuple | None = None

    @property
    def stocks(self) -> tuple[str, ...]:
        if self.wide:
            return wide_universe(self.week).tickers
        return book_names(self.book) if self.book else STOCKS

    @property
    def heal_day(self) -> str:
        return self.heal or self.week.days[3]

    @classmethod
    def from_seed(cls, seed: int, profile: FaultProfile = DEFAULT_FAULTS, week: Week | None = None,
                  book_loop: bool | None = None, liveness: bool = False, book: int = 0,
                  wide: bool = False, rule: str | None = None, dividends: bool | None = None,
                  store: bool = False) -> Scenario:
        """The scenario of a seed. `week`: the calendar (None: the seed's own draw, `week_of`); `book_loop`: the
        engine (None: the live process's book loop, in every week since audit 3 T-9; False: the retired intraday
        build, for the regression lines that name it). `liveness` (audit 3, T-5): the same scenario with two
        faults kept for the last session (`keep`, its own stream: nothing else the seed draws moves). `book`
        (audit 3, T-7): the same scenario on a book of that many names (`big_plan`, its own stream), on the live
        process's engine, without corporate actions (the size check reads one share basis). `wide` (#849): the
        big book on the full index (`wide_universe`), in a week after the index's last change (the seed's own draw
        among them, `wide_week`), with the cash binding and invariants 15 and 16. `rule` (#862): who decides the big
        book (None: the real rule, except on the full index, whose plan stays scripted). `dividends` (#1215): the
        seed's dividend draw at the venue (None: as the DIVIDEND_*_IN_SEEDS switches say; True: all of it). `store`
        (audit 8, T8-1): the same scenario on a real daily store with drawn nights (`nightstore.draw`, its own
        stream), without the venue's corporate actions (the store's record is the vendor's, not the venue's)."""
        # audit 6, T-3 (#1684): the drawn events only where the seed's own week is drawn too (the per-PR seeds, the
        # soak); a test or regression line that names its week replays the scenario it was written for
        own_week = week is None
        if wide:
            week = wide_week(seed) if week is None else week
            book = book or BOOK_NAMES
        week = week_of(seed) if week is None else week
        # audit 3, T-9 (#865): every week, the summer one too, on the live process's engine (`Engine(intraday=False)`);
        # the retired intraday build runs only where a regression line names it
        book_loop = True if book_loop is None else book_loop
        lease = book_loop and week is not SUMMER  # the new weeks run the live process's loop, lease and all
        D0, D1, D2, D3 = week.evenings  # noqa: N806 (the week's days, named as the module's summer ones)
        r = random.Random(f"kaibot-dst-{seed}")
        names = list(STOCKS)
        first = tuple(sorted(r.sample(names, r.choice((1, 1, 2)))))
        plan: dict = {D1: first, D2: None, D3: None}
        held, dropped = set(first), set()
        for day, p in ((D2, 0.5), (D3, 0.3)):
            if r.random() < p:
                # a name a decision dropped is not wanted again: its sale, if it did not fill whole, stays a sale
                # on the later sessions whatever a newer list says (engine/daily.builder_sizing, pre-registered),
                # so "the book holds what the latest decision wanted" would not be the rule's own promise there
                free = [s for s in names if s not in dropped]
                want = set(r.sample(free, min(r.choice((0, 1, 1, 2, 2)), len(free))))
                dropped |= held - want
                held = want
                plan[day] = tuple(sorted(want))
        ready = {}
        rw = random.Random(f"kaibot-dst-mac-{seed}")  # draws only the new weeks make (the summer stream is unchanged)
        for ev, nxt in ((D0, D1), (D1, D2), (D2, D3)):
            if r.random() < 0.12:  # the daily store is refreshed only the next morning: a late decision
                ready[ev] = et(nxt, "09:30") + timedelta(minutes=r.choice((5, 40, 200)))
                if week is not SUMMER and rw.random() < 0.5:
                    # by the Mac's own night job (com.kaibot.daily, 03:15 and 07:45 on the Mac's clock,
                    # scripts/install_service.sh): Berlin time, so in a gap week an hour later in New York
                    ready[ev] = mac_time(nxt, rw.choice(("03:15", "07:45"))) + timedelta(minutes=rw.choice((2, 20)))
            else:
                ready[ev] = et(ev, week.close(ev)) + timedelta(minutes=r.choice((3, 12, 25, 70, 200)))
        ready[D3] = et(D3, week.close(D3)) + timedelta(minutes=10)
        outages = []
        for _ in range(r.choice((0, 1, 1, 2, 2, 3, 4))):
            day = r.choice((D1, D1, D2, D2, D0))
            where = r.random()
            send, close = week.minutes(day) - 10, week.minutes(day)
            if day == D0 or where < 0.2:  # an evening: the decision's journal steps
                arm = et(day, week.close(day)) + timedelta(minutes=r.randrange(0, 300))
            elif where < 0.75:  # around the send window and the fills
                arm = session_open(day) + timedelta(minutes=r.randrange(send - 8, close + 3))
            else:
                arm = session_open(day) + timedelta(minutes=r.randrange(-20, send - 8))
            down = r.choice((0, 0, 1, 1, 2, 3, 5, 9, 15, 45, 400, 1100))
            if r.random() < 0.25:
                outages.append(Outage(arm, max(down, 2), kill=False))
            else:
                outages.append(Outage(arm, down, effects=r.randrange(1, 25), orders_only=r.random() < 0.6,
                                      after=r.random() < 0.5))
        if week is not SUMMER:  # audit 2, 5.17: draws only the new weeks make (the summer stream is unchanged)
            rs = random.Random(f"kaibot-dst-sleep-{seed}")
            for ev, nxt in ((D0, D1), (D1, D2)):
                if rs.random() < 0.06:  # the daily store comes only after the fill session (#691: taken late, #751)
                    ready[ev] = et(nxt, week.close(nxt)) + timedelta(minutes=rs.choice((20, 90, 400)))
            # audit 2, 5.18: a third of the new weeks' seeds lean on one of the second audit's fault kinds
            focus = rs.choice((None, None, "lease_renew_fail", "sale_refused", "endpoint_down"))
            if focus is not None:
                profile = replace(profile, **{focus: min(getattr(profile, focus) * FOCUS[focus], 1.0)})
            if rs.random() < 0.35:  # the Mac sleeps through a night, maybe into the next session (24-25 Nov)
                day = rs.choice((D0, D1, D2))
                arm = et(day, week.close(day)) + timedelta(minutes=rs.randrange(30, 420), seconds=rs.randrange(60))
                hours = rs.choice((2, 5, 9, 14, 17, 19))
                outages.append(Outage(arm, hours * 60 + rs.randrange(60), kill=False, mac=True,
                                      restart=rs.random() < 0.5))
        flatten = None
        if r.random() < 0.15:
            day = r.choice((D2, D2, D3))
            send, close = week.minutes(day) - 10, week.minutes(day)
            minute = r.choice((r.randrange(5, send), r.randrange(send, close)))
            flatten = session_open(day) + timedelta(minutes=minute)
        scale = r.choice((0.0, 0.5, 1.0, 1.0, 1.0, 2.0))
        keep: tuple = ()
        if liveness:  # audit 3, T-5: its own stream (nothing else moves)
            keep = (("cancel", "stop"), ("endpoint", random.Random(f"kaibot-dst-keep-{seed}").choice(KEEP_ENDPOINTS)))
        book_stop = "fixed"
        split_orders, reverse_splits = SPLIT_ORDERS_DEFAULT, False
        if week is SUMMER:  # audit 2 5.18's and 5.20's fault kinds only in the new weeks: a summer seed runs as it did
            profile = profile.without(*AUDIT2_FAULTS, *CA_FAULTS, *NETWORK_FAULTS)
        else:  # final tests audit, findings 5 and 6: their own stream (nothing else the seed draws moves)
            rn = random.Random(f"kaibot-dst-v1audit-{seed}")
            if rn.random() < NETWORK_FOCUS_SHARE:  # a share of the seeds lean on the network outage
                profile = replace(profile, network_down=min(profile.network_down * NETWORK_FOCUS, 1.0))
            split_orders = rn.choice(SPLIT_ORDER_RULES)
            reverse_splits = True
            if random.Random(f"kaibot-dst-band-{seed}").random() < BAND_SHARE:
                book_stop = "band"  # audit 2, 5.20: the book's stop in band mode (its own stream: nothing else moves)
        paper_split = None
        rp = random.Random(f"kaibot-dst-paper-split-{seed}")  # #868 follow-up: its own stream (nothing else moves)
        if week is not SUMMER and not book and rp.random() < PAPER_SPLIT_SHARE:
            paper_split = rp.choice(faulty.SUPPORT_SESSIONS)
        slow = None
        rs = random.Random(f"kaibot-dst-slow-venue-{seed}")  # E-2 (#1193): its own stream (nothing else moves)
        if week is not SUMMER and rs.random() < SLOW_SHARE:
            slow = rs.choice(SLOW_SECONDS)
        profile = profile.scaled(scale)
        rule = rule or ("real" if book and not wide else "scripted")
        if book:
            if wide:
                plan = wide_plan(seed, week)
            elif rule == "real":
                plan = dict.fromkeys(week.sessions)  # the world works it out from the bars (`real_plan`)
            else:
                plan = big_plan(seed, week, book)
            profile = profile.without(*CA_FAULTS)
        watchdog = r.random() < 0.5
        forced: tuple = ()
        rd = random.Random(f"kaibot-dst-wdclose-{seed}")  # audit 3, T-9 (#865): its own stream (nothing else moves)
        draw = rd.random() < WATCHDOG_CLOSE_SHARE
        name = rd.choice(first)
        if not liveness and not book and draw:
            # the longest delay of DROP_MINUTES (1500 minutes: past the next session's close); without it in the menu
            # the delay is shorter, the buy is booked before the watchdog's close, and the path is not reached
            forced = (Forced("fill_dropped", f"|{name}|buy", max(faulty.DROP_MINUTES)),)
            watchdog = True
            outages.append(Outage(et(D2, week.close(D2)) - timedelta(minutes=2), 2, kill=False))
        resize: tuple = ()
        spikes: tuple = ()
        rz = random.Random(f"kaibot-dst-resize-{seed}")  # audit 4, T-7 (#1215): its own stream (nothing else moves)
        if book_loop and not book and rz.random() < RESIZE_SHARE:
            last, chances = plan[D1], []
            for before, fill in ((D1, D2), (D2, D3)):
                if plan[fill] is not None:
                    kept = sorted(set(plan[fill]) & set(last or ()))
                    if kept:
                        chances.append((before, fill, kept))
                    last = plan[fill]
            if chances:
                before, fill, kept = rz.choice(chances)
                resize = (fill,)
                spikes = ((rz.choice(kept), before, rz.choice(RESIZE_SPIKES)),)
        dividend_p, dividend_net, dividend_twice = 0.0, False, False
        on = DIVIDEND_IN_SEEDS if dividends is None else dividends
        if book_loop and not book and on:  # audit 4, T-7 (#1215): its own stream (nothing else moves)
            dividend_p, dividend_net, dividend_twice = dividend_draw(seed)
            if dividends is None:  # (`dividends=True`: every kind, the switches of the open issues aside)
                dividend_net &= DIVIDEND_NET_IN_SEEDS
                dividend_twice &= DIVIDEND_TWICE_IN_SEEDS
        host: tuple = ()
        halt_feed = drawn = False
        if own_week and book_loop and not book and not liveness and week is not SUMMER:  # T-3 (#1684): own stream
            extra, host, halt_feed = seed_events(seed, week, plan)
            forced = (*forced, *extra)
            drawn = bool(extra or host or halt_feed)
        nights: tuple = ()
        if store:
            nights = nightstore.draw(seed, week)
            profile = profile.without(*CA_FAULTS)
            forced = tuple(f for f in forced if not f.fault.startswith("ca_"))
        return cls(seed, plan, ready, tuple(sorted(outages, key=lambda o: o.arm)), flatten,
                   host=host, halt_feed=halt_feed, store=nights,
                   watchdog=watchdog, profile=profile, week=week, book_loop=book_loop, lease=lease,
                   book_stop=book_stop, keep=keep, book=book, forced=forced, wide=wide, rule=rule,
                   split_orders=split_orders, reverse_splits=reverse_splits, paper_split=paper_split,
                   slow_venue=slow, dividend_p=dividend_p, dividend_net=dividend_net,
                   dividend_twice=dividend_twice, resize=resize, spikes=spikes, drawn=drawn)

    def wanted(self, decidable: set[str] | None = None) -> tuple:
        """What the book must hold at the end: the latest decision's names. `decidable`: the fill sessions whose
        decision the engine had a chance to take (None: all of them)."""
        last = None
        for day in self.week.sessions:
            if self.plan[day] is not None and (decidable is None or day in decidable):
                last = self.plan[day]
        return () if self.flatten is not None else tuple(last or ())


def seed_events(seed: int, week: Week, plan: dict) -> tuple[tuple, tuple, bool]:
    """Audit 6, T-3 (#1684): a seed's draw of SEED_EVENTS, from its own stream: (forced venue faults, host faults,
    halt feed on). Most seeds draw none. The events aim at the stocks and sessions where they matter: a buy the plan
    sends, a stock the book holds, the send window of a fill session."""
    rv = random.Random(f"kaibot-dst-t63-{seed}")
    if rv.random() >= SEED_EVENTS_SHARE:
        return (), (), False
    _, d1, d2, d3 = week.evenings
    kinds = rv.sample(SEED_EVENTS, rv.choice((1, 1, 2)))
    buys = [(day, sym) for day in (d1, d2, d3) for sym in (plan.get(day) or ())]
    held = [(day, sym) for day, sym in buys if day != d3]  # bought before the last session: held at a later open
    forced: list = []
    host: list = []
    feed = False

    def window(day: str) -> datetime:  # the start of the session's send window
        return session_open(day) + timedelta(minutes=week.minutes(day) - 10)

    for kind in kinds:
        day = rv.choice((d1, d2, d3))
        if kind == "halt":
            sym = rv.choice(buys)[1] if buys else rv.choice(STOCKS)
            a = window(day) + timedelta(minutes=rv.choice((-40, -5, 0, 2, 6)))
            b = a + timedelta(minutes=rv.choice((3, 12, 60, 18 * 60)))
            host.append(("halt", sym, a, b))
            feed = True
        elif kind == "refused_buy" and buys:
            forced.append(Forced("submit_refused", f"|{rv.choice(buys)[1]}|buy", rv.choice((1, 1, 2))))
        elif kind == "auth_burst":
            start = window(day) + timedelta(minutes=rv.choice((-1, 0, 1, 3)))
            for m in range(rv.choice((1, 2, 3))):
                forced.append(Forced("auth_burst", "|" + (start + timedelta(minutes=m)).astimezone(UTC).strftime(
                    "%Y%m%dT%H%M")))
        elif kind == "duplicate_answer" and buys:
            forced.append(Forced("duplicate_answer", f"|{rv.choice(buys)[1]}|buy", rv.choice((422, 429, 403))))
        elif kind in ("ca_rename", "ca_stock_merger") and held:
            bought, sym = rv.choice(held)
            later = [x for x in (d2, d3) if x > bought]
            forced.append(Forced(kind, f"{sym}|{rv.choice(later)}"))
        elif kind == "journal_fail":
            a = rv.choice((window(day) + timedelta(minutes=rv.choice((-2, 0, 1, 4))),
                           et(day, week.close(day)) + timedelta(minutes=rv.choice((5, 40)))))
            host.append(("journal_fail", a, a + timedelta(minutes=rv.choice((1, 3, 10)))))
        elif kind == "clock_back":
            at = window(day) + timedelta(minutes=rv.choice((-3, 1, 3, 30)))
            host.append(("clock_back", at, rv.choice((30, 150, 600)), at - timedelta(minutes=rv.choice((20, 60)))))
    return tuple(forced), tuple(host), feed


# ---------------------------------------------------------------- the rule, the bars, the venue, the replica
@dataclass(frozen=True)
class Scripted(mom.TrendMomentum):
    """trend_momentum's name, holding policy, sizing and carry-over conditions; its decisions are the scenario's."""

    plan: tuple = ()  # ((fill session, names or None), ...): hashable, so the rule stays a frozen dataclass
    resizes: tuple = ()  # audit 4, T-7 (#1215): the fill sessions whose list resizes the held names

    def decision_day(self, prev, fill) -> bool:
        return dict(self.plan).get(str(fill)) is not None

    def on_event(self, ctx):
        want = dict(self.plan).get(str(ctx.fill_session))
        if want is None:
            return None
        # audit 3, E-2: the frozen rule looks up the column of every name it is given as held
        # (strategies/momentum.py), and so does this one: a held name the evening's view has no column for (a ticker
        # change, a spin-off's shares not sold yet) raises here as it raised there, unless the daily path keeps it
        # from the rule (LiveDaily._outside_view)
        for s in ctx.held:
            ctx.view.col(s)
        # always a list on a decision day, as the real rule gives one: the book the rule reads here can lack a fill
        # the ledger has not booked yet, and it is the list (a held name missing from it is sold), not this
        # moment's holdings, that the send works from
        held = set(ctx.held)
        return TargetList(self.name, ctx.fill_session, {s: 1.0 for s in want},
                          features={"keep": sorted(held & set(want)), "buy": sorted(set(want) - held),
                                    "sell": {s: "not wanted" for s in sorted(held - set(want))}},
                          resize=str(ctx.fill_session) in self.resizes)


@dataclass(frozen=True)
class Real(mom.TrendMomentum):
    """#862 (audit 3, T-11, the real rule): trend_momentum as it is, deciding the big book: its regression ranking, the
    universe filter (price, dollar volume), the trend and gap filters, the SPY market filter, its weekly decision day
    and its resize weeks. One thing is the world's: the run's first session (`opening`) is a decision day too, so that
    the week's own decision day finds a book bought by the rule (a new run of the live engine waits for its first
    Wednesday; a three-session week would then have one decision and no held book to keep, sell or resize)."""

    opening: str = ""

    def decision_day(self, prev, fill) -> bool:
        return str(fill) == self.opening or mom.TrendMomentum.decision_day(self, prev, fill)


def real_plan(rule: Real, daily: DailyData, week: Week) -> dict:
    """The real rule's decisions over the week (`Scenario.plan`'s shape: fill session -> names, best first, or None),
    from the evenings' views of the world's own bars, each with the previous decision's names as the book. While SPY
    is above its 200-day average, which names a decision wants does not depend on what is held (trend_momentum enters
    and exits at the same top 20%, and a name that fails a filter is neither kept nor bought), so a book the cash or a
    fault left short gets this list's names; only their order can differ (held names first). Below it the rule keeps
    only what it holds, so this list can name more than the engine's (names the previous decision wanted and the cash
    did not buy): the oracle reads a plan as what the book may hold, and invariant 15e judges the engine's own list."""
    from kaibot.engine.daily import decide_after_close

    plan: dict = {}
    prev, held = week.days[0], {}
    for fill in week.sessions:
        tl = decide_after_close(rule, daily, daily.index_of(date.fromisoformat(prev)), date.fromisoformat(fill), held)
        plan[fill] = None if tl is None else tuple(tl.weights)
        if tl is not None:
            held = dict.fromkeys(tl.weights, 1.0)
        prev = fill
    return plan


@dataclass(frozen=True)
class Scripted2(Scripted):
    """The second rule of a two-sleeve scenario (#864): the same scripted decisions under mom_12_1_band's name."""

    name: str = "mom_12_1_band"


def trading_days(week: Week = SUMMER) -> list[str]:
    """The sessions of minute bars: HISTORY_DAYS before D0 to D4, the week's holidays left out."""
    if not week.holidays:
        days = pd.bdate_range(end=week.days[4], periods=HISTORY_DAYS + 5)
    else:
        days = pd.bdate_range(end=week.days[4], periods=HISTORY_DAYS + 5, freq="C", holidays=list(week.holidays))
    return [str(d.date()) for d in days]


def book_names(n: int) -> tuple[str, ...]:
    """The big book's stocks (audit 3, T-7, #862): `n` synthetic tickers, plain ones (no dated key)."""
    return tuple(f"S{i:02d}" for i in range(n))


def big_plan(seed: int, week: Week, n: int) -> dict:
    """The big book's decisions (#862, its own stream): D1 wants 20-30 of the n names, in rank order (the builder
    buys best first until the room runs out); D2 (half the seeds) and D3 (a third) keep most of the held names, drop
    some and add new ones. As in the three-stock plan, a dropped name is not wanted again."""
    r = random.Random(f"kaibot-dst-book-{seed}")
    names = list(book_names(n))
    D1, D2, D3 = week.sessions  # noqa: N806
    first = r.sample(names, r.randint(20, 30))
    plan: dict = {D1: tuple(first), D2: None, D3: None}
    held, dropped = list(first), set()
    for day, p in ((D2, 0.5), (D3, 0.3)):
        if r.random() < p:
            keep = [s for s in held if r.random() < 0.8]
            free = [s for s in names if s not in held and s not in dropped]
            new = r.sample(free, min(len(free), r.randint(2, 8)))
            dropped |= set(held) - set(keep)
            held = keep + new
            plan[day] = tuple(held)
    return plan


# #849: the removed members that still trade (a held one must stay sellable under its ticker; never bought again)
STILL_TRADING = ("BLDR", "CTVA", "KVUE", "TAP", "TTD")
# a member that merged away inside the view's window: its key's bars stop on its last session
MERGED_AWAY = {"WBD": "2026-10-05"}
# a renamed member whose store key predates the rename (the store keeps a key for ever, #846)
OLD_KEYS = {"SKYD": "PSKY@2026-09-28"}


@dataclass(frozen=True)
class WideUniverse:
    """#849: the full index as the daily store holds it, for a week (`wide_universe`). `keys`: one store key per
    company of the committed membership, the column the loader reads (a universe-file ticker while its series is
    alive, else the company's dated key, `OLD_KEYS` planted); `ticker`: key -> the ticker the venue knows the company
    by that week (the change log's last ticker of a current member, or of a removed one that still trades), or None
    (delisted: the venue knows no such asset); `ends`: key -> its last bar (None: alive)."""

    keys: tuple
    ticker: dict
    ends: dict
    today: date

    @property
    def tickers(self) -> tuple:
        return tuple(sorted(t for t in self.ticker.values() if t))

    def membership(self):
        from kaibot.ingest import sp500_pit as pit

        return pit.Membership.load(today=self.today)


_WIDE: dict = {}


def wide_universe(week: Week) -> WideUniverse:
    """The committed membership's 714 companies on the week's last day. Written out from the spells (each company's
    tickers as listed) and the three planted tables above, not from the loader's own mapping (`Membership.ticker_on`):
    the simulation's expected tickers are its own."""
    if week.name in _WIDE:
        return _WIDE[week.name]
    from kaibot.ingest import sp500_pit as pit

    today = date.fromisoformat(week.days[4])
    m = pit.Membership.load(today=today)
    current = m.current()
    keys, ticker, ends = [], {}, {}
    for c, sps in m.spells.items():
        sp = sps[-1]
        u = m.universe_ticker(c)
        alive = c in current or c in STILL_TRADING
        if c in OLD_KEYS:
            k = OLD_KEYS[c]
        elif u is not None and u == sp.tickers[-1] and alive:
            k = u
        else:
            k = m.keys(c)[-1]  # the dated key a first fetch writes (the Mac's store: #846)
        keys.append(k)
        ticker[k] = sp.tickers[-1] if alive and c not in MERGED_AWAY else None
        ends[k] = (None if alive and c not in MERGED_AWAY else
                   MERGED_AWAY.get(c) or (sp.last_day.isoformat() if sp.last_day else None))
    _WIDE[week.name] = WideUniverse(tuple(keys), ticker, ends, today)
    return _WIDE[week.name]


def wide_week(seed: int) -> Week:
    """#849: a wide seed's week, among those after the index's last change in the committed log (4 Nov 2026), so the
    store's keys and the venue's tickers are the ones of that week. Its own draw (nothing else moves)."""
    return random.Random(f"kaibot-dst-wide-{seed}").choice(
        (THANKSGIVING, THANKSGIVING_NO_CALENDAR, CHRISTMAS, CHRISTMAS_NO_CALENDAR, NEW_YEAR))


def wide_plan(seed: int, week: Week) -> dict:
    """#849: the big book's decisions over the full index's tickers, as `big_plan`; the first decision ranks a renamed
    member under a key older than its ticker (SKYD), a renamed member under its dated key (BNY) and a member the
    store keys SYMBOL@ASOF (ACGL) first, so every seed buys them."""
    names = list(wide_universe(week).tickers)
    members = wide_universe(week).membership().current()
    names = [n for n in names if n in members or n not in STILL_TRADING]
    r = random.Random(f"kaibot-dst-wide-plan-{seed}")
    D1, D2, D3 = week.sessions  # noqa: N806
    lead = ["SKYD", "BNY", "ACGL"]
    first = lead + r.sample([n for n in names if n not in lead], r.randint(17, 27))
    plan: dict = {D1: tuple(first), D2: None, D3: None}
    held, dropped = list(first), set()
    for day, p in ((D2, 0.5), (D3, 0.3)):
        if r.random() < p:
            keep = [s for s in held if r.random() < 0.8]
            free = [s for s in names if s not in held and s not in dropped]
            new = r.sample(free, min(len(free), r.randint(2, 8)))
            dropped |= set(held) - set(keep)
            held = keep + new
            plan[day] = tuple(held)
    return plan


def store_view(daily: DailyData, wu: WideUniverse) -> DailyData:
    """#849: the daily store's view of the same bars: one column per company named by its store key (`wu.keys`),
    the venue's ticker's bars under it, a delisted key's bars stopping at its last day (none at all for a company
    gone before the view begins), the point-in-time membership mask; the sector ETF and SPY as they are."""
    n = len(daily.dates)
    cols = list(wu.keys)
    stocks = list(range(len(cols)))
    names = [*cols, "SPY"]
    shape = (n, len(names))
    arrays = {f: np.full(shape, np.nan) for f in ("sig_c", "sig_h", "sig_l", "raw_o", "raw_c", "raw_h", "raw_l",
                                                  "v_first", "v_last", "raw_v", "sig_unfilled_c")}
    days = daily.dates.astype(object)
    proxy = daily.col(wu.tickers[0])
    for j, k in enumerate(names):
        t = "SPY" if k == "SPY" else wu.ticker[k]
        src = daily.col(t) if t is not None else proxy
        end = wu.ends.get(k)
        keep = np.ones(n, dtype=bool) if t is not None or end is None else np.asarray(
            [d <= date.fromisoformat(end) for d in days])
        if t is None and end is None:
            keep[:] = False
        for f, a in arrays.items():
            a[keep, j] = getattr(daily, f)[keep, src]
    member = np.zeros(shape, dtype=bool)
    member[:, :len(cols)] = wu.membership().mask(daily.dates, cols)
    return DailyData(dates=daily.dates, symbols=names, **arrays, stocks=np.asarray(stocks), spy=len(cols),
                     member=member)


def minute_frames(seed: int, week: Week = SUMMER, stocks: tuple = ()) -> dict[str, pd.DataFrame]:
    """Minute bars of the three stocks, XLK and SPY from HISTORY_DAYS sessions before D0 to D4: gentle random walks,
    different for every seed. A session has bars only while it is open (none after a 13:00 close). `stocks`: the
    big book's names (#862), from their own stream after the five (which draw exactly what they drew before)."""
    rng = np.random.default_rng(seed)
    ns = []
    for d in trading_days(week):
        o = pd.Timestamp(f"{d} 09:30", tz=NY).tz_convert(UTC).value
        ns.append(o + np.arange(week.minutes(d)) * 60_000_000_000)
    ts = pd.to_datetime(np.concatenate(ns), utc=True)
    out = {}
    for s, p0, vol in (("B", 100.0, 2.5e-4), ("C", 60.0, 3e-4), ("D", 150.0, 2e-4), ("XLK", 200.0, 2e-4),
                       ("SPY", 500.0, 1.5e-4)):
        c = p0 * np.exp(np.cumsum(rng.normal(2e-6, vol, len(ts))))
        o = np.r_[p0, c[:-1]]
        h, lo = np.maximum(o, c) * 1.0003, np.minimum(o, c) * 0.9997
        out[s] = pd.DataFrame({"ts": ts, "o": o, "h": h, "l": lo, "c": c, "v": 2e5, "vw": (h + lo + c) / 3})
    rb = np.random.default_rng([seed, 862])
    for s in stocks:
        if s in out:
            continue
        p0, vol = float(rb.uniform(15.0, 400.0)), float(rb.uniform(1.5e-4, 4e-4))
        c = p0 * np.exp(np.cumsum(rb.normal(2e-6, vol, len(ts))))
        o = np.r_[p0, c[:-1]]
        h, lo = np.maximum(o, c) * 1.0003, np.minimum(o, c) * 0.9997
        out[s] = pd.DataFrame({"ts": ts, "o": o, "h": h, "l": lo, "c": c, "v": 2e5, "vw": (h + lo + c) / 3})
    return out


def regular_only(f: pd.DataFrame, week: Week | None = None) -> pd.DataFrame:
    """The minutes of `f` inside a regular session: 09:30 until the close (16:00 ET, or `week`'s early close)."""
    wall = pd.to_datetime(f["ts"], utc=True).dt.tz_convert(NY)
    mins = (wall.dt.hour * 60 + wall.dt.minute).to_numpy()
    end = np.full(len(f), 960)
    if week is not None:
        days = wall.dt.strftime("%Y-%m-%d").to_numpy()
        for d, hhmm in week.closes:
            hh, mm = (int(x) for x in hhmm.split(":"))
            end[days == d] = hh * 60 + mm
    return f[(mins >= 570) & (mins < end)].reset_index(drop=True)


EXTENDED_EVERY = 7  # minutes between two extended-hours prints
EXTENDED_AWAY = {"pre": 1.07, "post": 1.06, "overnight": 0.92}  # their price over the session's nearest print


def with_extended_prints(frames: dict[str, pd.DataFrame], week: Week) -> dict[str, pd.DataFrame]:
    """23/5 trading (from Sun 6 Dec 2026): the minute bars `frames` plus the prints the SIP now carries outside the
    regular session, every EXTENDED_EVERY minutes: the overnight session from 21:00 ET the evening before each
    session (a Monday's starts on Sunday evening, a date with no session) until 04:00, the pre-market until 09:30, and
    the after-hours from the session's close (13:00 on an early close) for four hours. Each is EXTENDED_AWAY times the
    nearest regular print (an overnight slump, a pre-market and after-hours jump) with heavy volume, so whatever takes
    one for a session's price, close or volume is far off. The regular minutes are left exactly as they were."""
    out = {}
    for s, f in frames.items():
        f = f.sort_values("ts").reset_index(drop=True)
        ts = pd.to_datetime(f["ts"], utc=True)
        rows = []
        for d in trading_days(week):
            day = pd.Timestamp(d)
            o = pd.Timestamp(f"{d} 09:30", tz=NY)
            c = pd.Timestamp(f"{d} {week.close(d)}", tz=NY)
            first = f.loc[ts >= o.tz_convert(UTC), "o"]
            last = f.loc[ts < c.tz_convert(UTC), "c"]
            if not len(first) or not len(last):
                continue
            spans = (("overnight", pd.Timestamp(f"{(day - pd.Timedelta(days=1)).date()} 21:00", tz=NY),
                      pd.Timestamp(f"{d} 04:00", tz=NY), float(first.iloc[0])),
                     ("pre", pd.Timestamp(f"{d} 04:00", tz=NY), o, float(first.iloc[0])),
                     ("post", c, c + pd.Timedelta(hours=4), float(last.iloc[-1])))
            for kind, a, b, ref in spans:
                for t in pd.date_range(a, b, freq=f"{EXTENDED_EVERY}min", inclusive="left"):
                    px = ref * EXTENDED_AWAY[kind]
                    rows.append({"ts": t.tz_convert(UTC), "o": px, "h": px * 1.001, "l": px * 0.999, "c": px,
                                 "v": 5e6, "vw": px})
        ext = pd.DataFrame(rows, columns=f.columns)
        ext["ts"] = pd.to_datetime(ext["ts"], utc=True)
        both = pd.concat([f.assign(ts=ts), ext], ignore_index=True)
        out[s] = both.drop_duplicates("ts", keep="first").sort_values("ts").reset_index(drop=True)
    return out


def history_shapes(seed: int, names, n: int = DAILY_SESSIONS) -> dict[str, tuple[np.ndarray, float]]:
    """#862 (audit 3, T-11, the real rule): the daily history of the real-rule big book, each name its own (its own
    stream, so nothing else a seed draws moves): log returns for the sessions before the minute bars' days, and the
    width of its daily bars (high and low that far from the open and close). Most names trend up at their own rate,
    some down (below their 100-day average at the decisions: the rule's `trend`, never bought, sold if held), some
    are flat, and one in ten has a day of 16-25% inside the last 90 returns (the rule's `gap`). With the widths the
    20-day ATR is 1-3% of the price, so the rule's sizes (equity x k / ATR) are 3-10% of equity and the cash binds
    once the best-ranked dozen or so are bought."""
    rng = np.random.default_rng([seed, 862, 11])
    m = n - (HISTORY_DAYS + 5)
    out = {}
    for s in names:
        kind = rng.choice(("up", "down", "flat", "gap"), p=(0.6, 0.15, 0.15, 0.1))
        annual = {"up": rng.uniform(0.05, 1.2), "down": rng.uniform(-0.6, -0.15), "flat": rng.uniform(-0.05, 0.05),
                  "gap": rng.uniform(0.2, 0.8)}[kind]
        sigma = float(rng.uniform(0.004, 0.012))
        r = np.log1p(annual) / 250 + rng.normal(0.0, sigma, m)
        if kind == "gap":
            r[m - int(rng.integers(5, 70))] = math.log1p(float(rng.choice((-1, 1)) * rng.uniform(0.16, 0.25)))
        out[s] = (r, float(rng.uniform(0.002, 0.007)))
    return out


def daily_from(frames: dict[str, pd.DataFrame], week: Week = SUMMER, stocks: tuple = STOCKS,
               shapes: dict | None = None) -> DailyData:
    """300 sessions of daily bars up to D4: the last ones are the minute bars' own days, the earlier ones a steady
    rise to them: enough history for the rule's averages, and steep enough against the few gentle days of minute bars
    that every stock stays above its 100-day average and SPY above its 200-day average. The carry-over and the late
    send skip a buy the rule could not make at the last close ("not buyable: trend", the market filter): by design,
    and not what this simulation is about, so the bars never give them a reason. `shapes` (#862, the real-rule big
    book, `history_shapes`): those names' history is their own walk to the same first minute-bar day instead, and
    their daily bars are their own width."""
    frames = {s: regular_only(f, week) for s, f in frames.items()}  # 23/5: a daily bar is the regular session's
    n = DAILY_SESSIONS
    dates = np.busday_offset(np.datetime64(week.days[4]), -np.arange(n)[::-1], roll="backward",
                             holidays=list(week.holidays)).astype("datetime64[D]")
    symbols = [*stocks, "SPY"]
    c = np.zeros((n, len(symbols)))
    o = np.zeros_like(c)
    tail = HISTORY_DAYS + 5
    ends = np.cumsum([week.minutes(d) for d in trading_days(week)])  # one past each session's last bar
    for j, s in enumerate(symbols):
        f = frames[s]
        day_c = f["c"].to_numpy()[ends - 1]
        day_o = f["o"].to_numpy()[np.r_[0, ends[:-1]]]
        if shapes and s in shapes:
            r = shapes[s][0]
            ramp = day_c[0] * np.exp(-np.cumsum(r[::-1])[::-1])  # its own walk, ending a step before day_c[0]
        else:
            ramp = np.linspace(day_c[0] * 0.6, day_c[0], n - tail + 1)[:-1]
        c[:, j] = np.r_[ramp, day_c]
        o[:, j] = np.r_[ramp, day_o]
    width = np.array([shapes[s][1] if shapes and s in shapes else 0.01 for s in symbols])
    h, lo, v = np.maximum(o, c) * (1 + width), np.minimum(o, c) * (1 - width), np.full(c.shape, 2e6)
    return DailyData(dates=dates, symbols=symbols, sig_c=c.copy(), sig_h=h, sig_l=lo, raw_o=o, raw_c=c.copy(),
                     raw_h=h, raw_l=lo, v_first=v * 0.02, v_last=v * 0.02, raw_v=v,
                     stocks=np.arange(len(stocks)), spy=len(stocks), sig_unfilled_c=c.copy())


class Venue(SimBroker):
    """The simulated paper account: cost model v1, a cash book, Alpaca's wash-trade rule, shorting off, and
    positions marked as Alpaca marks them (`current_price`)."""

    name = "dst"

    def __init__(self, history, clock, calendar=None) -> None:
        super().__init__(history, clock, cash=VENUE_CASH, calendar=calendar)
        self.wash_check = True
        self.shorting_enabled = False

    halts: list = []  # audit 3 T-11 (#867): (symbol, from, until): no trade in the stock while it is halted

    def _work(self, o: dict, bar, t: datetime, sess) -> None:
        if any(o["symbol"] == sym and a <= t < b for sym, a, b in self.halts):
            return  # halted: the order rests (a DAY order expires at the close, as at the exchange)
        super()._work(o, bar, t, sess)

    def positions(self):
        now = self.clk()
        out = {}
        for s, p in self.pos.items():
            px = self.mark(s, now)  # 23/5: the last regular print, never an after-hours or overnight one
            out[s] = {**p, "current_price": None if px is None else str(px)}
        return out


def spun_off_minutes(parent, ratio: float):
    """The minutes of a spin-off's new stock: the parent's, at the price `FaultyBroker` gives the new shares."""
    k = faulty.SPINOFF_BASIS / ratio
    return parent.assign(**{c: parent[c] * k for c in ("o", "h", "l", "c", "vw")})


class KeptBroker(Dividends, FaultyBroker):
    """The faulty venue, paying cash dividends (`Dividends`, #1215: none unless the scenario draws or forces them),
    with the liveness mode's kept faults (audit 3, T-5; `Scenario.keep`): while `keeping`, every
    cancel of `cancel_of`'s orders is lost and the `down` read endpoint answers 503, whatever `armed` says (the heal
    switches the drawn faults off, not these). Logged as the drawn kinds are, with "kept" in what they hit."""

    keeping = False
    cancel_of: str | None = None
    down: str | None = None

    def _limited(self, call: str) -> None:
        if self.keeping and call == self.down:
            self._note("endpoint_down", f"{call} kept")
            raise BrokerError(503, '{"message":"faulty: service unavailable (kept for the last session)"}')
        super()._limited(call)

    def cancel(self, order_id: str) -> None:
        o = self.sim.orders.get(order_id) or {}
        if self.keeping and self.cancel_of is not None and o.get("symbol") == self.cancel_of:
            what = f"venue.cancel {order_id}"
            self.on_write("before", what)
            try:
                self._note("cancel_lost", f"{order_id} kept")
                raise BrokerError(0, "faulty: the cancel never reached the venue (kept for the last session)")
            finally:
                self.on_write("after", what)
        super().cancel(order_id)


class Replica(FakeStore):
    """Supabase as the engine and the watchdog see it: a second insert of a row with the same id or jseq is refused
    as PostgREST refuses it (409, 23505); the heartbeat is a row with the database's time."""

    def __init__(self, clock) -> None:
        super().__init__()
        self.clock = clock
        self.lease_now = clock
        self.profile_versions: list[dict] = []  # M38 Q1 (#1916): the owner's saved versions (profiles.answer)

    def rpc(self, fn, args):
        if fn == "kb_engine_run_profile":
            run = next((r for r in self.tables.get("run", []) if r["id"] == args["p_run"]), None)
            return profiles.answer(run, self.profile_versions, datetime.fromisoformat(args["p_as_of"]))
        return super().rpc(fn, args)

    def insert(self, table, row, returning=True):
        for r in row if isinstance(row, list) else [row]:
            for key in ("id", "jseq"):
                if key in r and any(x.get(key) == r[key] for x in self.tables.get(table, [])):
                    raise StoreError(f'POST {table} -> 409: {{"code":"23505","details":"Key ({key})=({r[key]}) '
                                     f'already exists.","message":"duplicate key value violates unique constraint"}}')
        return super().insert(table, row, returning)

    def select(self, table, params):
        return select_rows(self.tables.get(table, []), params)

    def heartbeat(self, process, detail):
        self.upsert("heartbeat", {"process": process, "ts": self.clock(), "detail": detail}, "process")


class Fuse:
    """Counts the effects and kills at the armed one."""

    ORDER_PATH = ("venue.", "journal.om_", "journal.fill", "journal.md_")

    def __init__(self) -> None:
        self.left = 0
        self.orders_only = self.after = self._pending = False
        self.fired: list[str] = []

    def arm(self, o: Outage) -> None:
        self.left, self.orders_only, self.after, self._pending = o.effects, o.orders_only, o.after, False

    def disarm(self) -> None:
        self.left, self._pending = 0, False

    def __call__(self, phase: str, what: str) -> None:
        if phase == "before":
            if self.left <= 0 or (self.orders_only and not what.startswith(self.ORDER_PATH)):
                return
            self.left -= 1
            if self.left:
                return
            if self.after:
                self._pending = True
                return
            self.fired.append(f"before {what}")
            raise Kill(what)
        if self._pending:
            self._pending = False
            self.fired.append(f"after {what}")
            raise Kill(what)


class HostClock:
    """The Mac's wall clock as the engine reads it (audit 3 T-11, #867): the world's, with the backward steps of
    `Scenario.host` "clock_back" (at, seconds, since): `seconds` fast in [since, at), then right again; since None:
    right until `at`, then `seconds` slow. Without a step it is the world's clock."""

    def __init__(self, clock, steps: tuple = ()) -> None:
        self.clock, self.steps = clock, tuple(steps)

    def __call__(self) -> datetime:
        t = self.clock()
        off = 0.0
        for at, secs, since in self.steps:
            if since is None:
                off -= secs if t >= at else 0.0
            elif since <= t < at:
                off += secs
        return t + timedelta(seconds=off)


class FusedJournal(Journal):
    """The engine's journal with a crash point before and after every append."""

    def __init__(self, path, now, fuse: Fuse, failing=None) -> None:
        super().__init__(path, now)
        self.fuse = fuse
        self.failing = failing  # audit 3 T-11 (#867): () -> True while the host's disk fails every write
        # the kill is simulated inside one process, so the operating system never loses a write: no fsync per entry
        # (tests/crash/test_crash_sigkill.py keeps the engine's own settings and really kills)
        self.db.execute("pragma synchronous=off")

    def append(self, kind: str, body: dict) -> int:
        what = f"journal.{kind}"
        self.fuse("before", what)
        if self.failing is not None and self.failing(kind):
            raise sqlite3.OperationalError("disk I/O error")
        seq = super().append(kind, body)
        self.fuse("after", what)
        return seq


def same_shares(mine: dict, theirs: dict) -> bool:
    """The same stocks at the same counts. R17-ENGINE-1: a count of the stand-in venue or of this checker's own fold can
    stand a float's rounding beside the whole number the ledger books (2.0000000000000004 after 1 for 10); 1e-9 of a
    share is no difference. The LEDGER's own count is held to it exactly (`Checker.ledger_side`)."""
    return mine.keys() == theirs.keys() and all(abs(q - theirs[s]) <= 1e-9 for s, q in mine.items())


def share_defects(mine: dict, theirs: dict) -> set:
    """Audit 3 T-17 (#868): one defect per symbol whose ledger count is not the venue's (zero counts as absent)."""
    names = set(mine) | set(theirs)
    return {("shares", n, round(float(mine.get(n, 0.0)), 6), round(float(theirs.get(n, 0.0)), 6)) for n in names
            if abs(float(mine.get(n, 0.0)) - float(theirs.get(n, 0.0))) > 1e-9}


# ---------------------------------------------------------------- the world
@dataclass
class Result:
    scenario: Scenario
    violations: list[str]
    trace: list[str]
    stats: dict = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.violations

    def report(self, tail: int = 60) -> str:
        s = self.scenario
        lines = [f"seed {s.seed}: {len(self.violations)} violation(s)", *[f"  - {v}" for v in self.violations[:12]],
                 f"plan {s.plan}  flatten {s.flatten}  watchdog {s.watchdog}",
                 "outages " + str([(str(o.arm), o.down, "kill" if o.kill else "mac sleep" if o.mac else "pause")
                                   for o in s.outages]),
                 f"week {s.week.name}  engine {'book loop' if s.book_loop else 'intraday'}  book stop {s.book_stop}"
                 + (f"  kept for the last session {list(s.keep)}" if s.keep else ""),
                 f"run it again: PYTHONHASHSEED=0 PYTHONPATH=src python tests/dst/run_seed.py {s.seed}"
                 + (" --store" if s.store else "")
                 + ("" if s.drawn else f" --week {s.week.name}")  # a named week draws no events (T-3, #1684)
                 + f" {'--book-loop' if s.book_loop else '--intraday'}" + (" --liveness" if s.keep else "")
                 + (" --wide" if s.wide else f" --book {s.book}" if s.book else "")
                 + (" --scripted" if s.book and not s.wide and s.rule == "scripted" else "")
                 + (f" --switches-off {profiles.named(s.switches)}" if s.switches else ""),  # M38 Q1 (#1916)
                 f"regression line (tests/dst/regression_seeds.txt, #859): {s.seed} {s.week.name} "
                 f"{'book_loop' if s.book_loop else 'intraday'}" + (" liveness" if s.keep else "")
                 + ((" nets_off" if s.switches else " wide" if s.wide else " book" if s.rule == "real" else
                     " scripted_book") if s.book else " store" if s.store else "")
                 + "  # why" + (" (its events are drawn: a regression line names the week and replays it "
                                "without them; guard it with a test of run_seed(seed), as test_soak_*_drawn_*.py)"
                                if s.drawn else ""),
                 f"the last {tail} lines of the trace:", *[f"  {t}" for t in self.trace[-tail:]]]
        return "\n".join(lines)


class World:
    """Everything a crash does not touch, and the loop that drives the engine through the scenario."""

    def __init__(self, scenario: Scenario, root: Path | None = None) -> None:
        self.s = scenario
        self.own_root = root is None
        self.root = Path(tempfile.mkdtemp(prefix="kb-dst-")) if root is None else root
        self.root.mkdir(parents=True, exist_ok=True)
        self.week = week = scenario.week
        self.clock = SimClock(et(week.days[0], week.close(week.days[0])) + timedelta(minutes=1, seconds=7))
        self.stocks = scenario.stocks
        frames = minute_frames(scenario.seed, week, self.stocks)
        for sym, day, factor in scenario.moves:  # #862: a gap at that session's open, kept from then on
            df = frames[sym].copy()
            later = pd.to_datetime(df["ts"], utc=True) >= pd.Timestamp(session_open(day))
            df.loc[later, ["o", "h", "l", "c", "vw"]] *= float(factor)
            frames[sym] = df
        for sym, day, factor in scenario.spikes:  # #1215: the opening print, the day's range (so the ATR) with it
            df = frames[sym].copy()
            at = pd.to_datetime(df["ts"], utc=True) == pd.Timestamp(session_open(day))
            df.loc[at, "o"] = df.loc[at, "o"] * float(factor)
            df.loc[at, "h"] = np.maximum(df.loc[at, "h"], df.loc[at, "o"])
            frames[sym] = df
        if scenario.overnight:  # 23/5: the feed's minutes outside the regular session (never a daily bar's price)
            frames = with_extended_prints(frames, week)
        whole = dict(frames)  # the daily bars are made from every minute (a halt's day keeps its daily bar)
        self._whole = whole  # kept: a split's daily store is made again from it (not from the halted feed)
        self.halts = [(f[1], f[2], f[3]) for f in scenario.host if f[0] == "halt"]
        for f in scenario.host:  # audit 3 T-11 (#867): a halted stock has no print while it is halted
            if f[0] == "halt":
                _, sym, a, b = f
                df = frames[sym]
                ts = pd.to_datetime(df["ts"], utc=True)
                frames[sym] = df[~((ts >= pd.Timestamp(a)) & (ts < pd.Timestamp(b)))].reset_index(drop=True)
            elif f[0] not in ("journal_fail", "clock_back", "loop_error"):
                raise ValueError(f"Scenario.host: {f[0]!r} is not journal_fail, clock_back, halt or loop_error")
        self.host_clock = HostClock(self.clock, tuple(
            (f[1], f[2], f[3] if len(f) > 3 else f[1] - timedelta(hours=1)) for f in scenario.host
            if f[0] == "clock_back"))
        self.journal_fails = [(f[1], f[2]) for f in scenario.host if f[0] == "journal_fail"]
        self.history = HistoricalData(frames, self.clock, closes=dict(week.closes))
        # #862: the real rule's big book trades on names with their own history (`history_shapes`)
        self._shapes = history_shapes(scenario.seed, self.stocks) if scenario.rule == "real" else None
        self.daily_all = daily_from(whole, week, self.stocks, self._shapes)
        if scenario.store:  # audit 8, T8-1: a view is there when the night job has completed the store
            self.s = scenario = replace(scenario, ready=dict.fromkeys(week.evenings, NEVER))
        self.nights = None  # (made below, once the world can speak)
        self.wide = wide_universe(week) if scenario.wide else None  # #849: the store's keys, the venue's tickers
        if self.wide is not None:
            self.store_all = store_view(self.daily_all, self.wide)
            self._ms = self.wide.membership()
            import yaml

            from kaibot.ingest import sp500_pit as pit
            from kaibot.replay import multiday_core as mc

            self._sectors = pit.read_sectors()
            self._uni_sectors = mc.universe_sectors(yaml.safe_load(pit.UNIVERSE.read_text()))
        self.fuse = Fuse()
        # the summer week's venue takes its calendar from the bars, as it always did; every other week names its
        # sessions and their closes (a holiday has no row, an early close its 13:00)
        cal = None if week is SUMMER else {d: ("09:30", week.close(d)) for d in trading_days(week)}
        self.sim = Venue(self.history.history, self.clock, cal)
        self.sim.halts = self.halts
        self.broker = KeptBroker(self.sim, scenario.seed, scenario.profile, on_write=self._venue_write,
                                 forced=scenario.forced)
        self.faulty = self.broker  # (self.broker may become the lease's fence around it)
        self.faulty.paper_split_unapplied = scenario.paper_split  # #868 follow-up
        self.faulty.slow_venue = scenario.slow_venue  # E-2 (#1193): the answers take time of the world's clock
        self.faulty.on_slow = self._slow
        self.broker.split_orders = scenario.split_orders  # final tests audit, finding 6
        self.broker.reverse_splits = scenario.reverse_splits
        self.broker.inexact_splits = scenario.inexact_splits  # R17-ENGINE-1
        self.broker.rate_limit_account = self.broker.partial_executions = scenario.audit_v1_venue
        # audit 4, T-7 (#1215): cash dividends (none unless drawn or forced), paid on the week's own sessions
        self.faulty.dividend_p = scenario.dividend_p
        self.faulty.net_factors = NET_FACTORS if scenario.dividend_net else (1.0,)
        self.faulty.twice_options = TWICE if scenario.dividend_twice else (False,)
        self.faulty.sessions = trading_days(week)
        for what, x in scenario.keep:  # audit 3, T-5: the liveness mode's kept faults, switched on at the heal
            if what == "cancel":
                self.faulty.cancel_of = x
            elif what == "endpoint":
                self.faulty.down = x
            else:
                raise ValueError(f"Scenario.keep: {what!r} is not cancel or endpoint")
        self.broker.on_fault = lambda fault, what: self.say(f"fault {fault} {what}")
        self.broker.on_action = self._on_action  # audit 2, 5.20: a corporate action the venue applied
        self._calendar_went: set[str] = set()
        if week.calendar_down:
            self.broker.calendar = self._calendar
        if scenario.lease:  # the engine reaches the venue through the lease's fence, as engine/__main__.py builds it
            from kaibot.engine.fence import FencedBroker

            self.broker = FencedBroker(self.broker)  # an instance attribute: the wrapper's other calls are unchanged
        self.data = FaultyData(self.history, scenario.seed, scenario.profile)
        if self.halts:  # a halted stock's latest quote is the last one before the halt (audit 3 T-11, #867)
            quotes = self.data._faulty  # what latest_quotes and quotes_within (the pre-send gate's read) answer

            def halted_quotes(symbols, _q=quotes):
                out, now = _q(symbols), self.clock()
                for sym, a, b in self.halts:
                    if sym in out and a <= now < b:
                        out[sym] = {**out[sym], "t": a.isoformat()}
                return out

            self.data._faulty = halted_quotes
        if scenario.wide:  # #849, invariant 16b: every quote request the engine makes, as it reaches the venue
            asked = self.data._faulty

            def quotes_asked(symbols, _q=asked):
                self.check.quote_side(list(symbols))
                return _q(symbols)

            self.data._faulty = quotes_asked
        self.replica = Replica(self.clock)
        self.remote = FaultyStore(self.replica, scenario.seed, scenario.profile, now=self.clock, on_write=self.fuse)
        if scenario.switches:  # M38 Q1 (#1916): the book the engine must build from the saved settings itself
            from kaibot.risk.gate import CUSTOM_BOOK_KEYS

            self.s = scenario = replace(
                scenario, custom=tuple(x for x in scenario.switches if x[0] in CUSTOM_BOOK_KEYS))
        if scenario.rule == "real":  # #862: trend_momentum decides; the plan the oracle reads is what it decides
            self.registered = Real(opening=week.sessions[0])
        else:
            self.registered = Scripted(plan=tuple(sorted(scenario.plan.items())), resizes=tuple(scenario.resize))
        self.rule_s = profiles.with_settings(self.registered, dict(scenario.switches))
        if scenario.rule == "real":
            self.s = scenario = replace(scenario, plan=real_plan(self.rule_s, self.daily_all, week))
        pol = load_profiles()[scenario.level]
        self.rule = ld.Rule(self.rule_s, self._builder(self.rule_s, pol))
        self.rules = [self.rule]
        if scenario.rules == 2:
            r2 = Scripted2(plan=self.rule_s.plan, resizes=getattr(self.rule_s, "resizes", ()))
            self.rules.append(ld.Rule(r2, self._builder(r2, pol)))
        self.jpath = self.root / "journal.sqlite"
        self.eng: Engine | None = None
        self.rep: Replicator | None = None
        self.down_until: datetime | None = None  # the engine is dead until then
        self.asleep_until: datetime | None = None  # the engine is paused until then
        self.outages = [o for o in scenario.outages if not o.mac]
        self.mac_sleeps = [o for o in scenario.outages if o.mac]
        self.mac_asleep: Outage | None = None  # the Mac sleeps (audit 2, 5.17)
        self._last_pass: datetime | None = None  # the world's last moment with the Mac awake
        self.slept = 0.0  # seconds the Mac slept: the monotonic clock did not run then
        self.host = ("dst", "H-dst", "UUID-DST")  # the engine's machine: host name, lease holder id, OS machine id
        self.lease = None  # the engine process's lease (Scenario.lease)
        self.gaps = None  # its gap watch
        self.beat = None  # its heartbeat, which renews the lease (engine/__main__.make_beat)
        self.healed = False
        self.trace: list[str] = []
        self.violations: list[str] = []
        self.defects: set = set()  # audit 3 T-17 (#868): what the violations so far are symptoms of (`bad`)
        self.disturbed: list[tuple[datetime, datetime]] = []  # (from, to) the engine was not running (7b, 14)
        self.stats = {"passes": 0, "kills": 0, "pauses": 0, "boots": 0, "boot_failures": 0, "tick_errors": 0,
                      "watchdog_acts": 0, "mac_sleeps": 0, "lease_lost": 0}
        self.check = Checker(self)
        self.dog = Watchdog(self.sim, self.replica, now=self.clock,
                            book=book_reader(self.jpath, self.replica, now=self.clock),
                            net_off=lambda: main_run_net_off(self.replica, "net_watchdog", self.broker, self.clock()),
                            cancel_log=self.root / failsafe.CANCELS_FILE) if scenario.watchdog else None
        self.flatten_sent = False
        # The fill sessions whose decision the engine had a chance to take: it ran, without an error, between the
        # arrival of the previous evening's daily view and the session's close (before the open at any moment;
        # during the session over at least LATE_EVERY, the pace of the late decision's tries). An engine that was
        # down from before the view came until after the fill session closed has decided nothing for it, and no
        # later session makes that decision up: an outage of a whole session, not a defect of the engine.
        # A decision the engine did journal counts whenever it was taken (#591; `Checker.journal_tail`).
        self.decidable: set[str] = set()
        self._first_ok: dict[str, datetime] = {}
        self._run_seen: datetime | None = None  # the first pass that saw the run (see _could_decide)
        self._first_due: dict[str, datetime] = {}
        self.killed_at_start: str | None = None  # the engine's kill switch as this pass's tick found it
        if scenario.store:
            self.nights = nightstore.Nights(self, self.daily_all)
        named = {}
        self.profile_check = None
        if self.s.switches:
            self.profile_check = profiles.ProfileCheck(self)
            self.replica.profile_versions = [{"version": 1, "kind": self.s.kind,
                                               "settings": {} if self.s.kind == "default" else dict(self.s.switches),
                                              "created_at": self.clock()}]
            named = {"profile_id": 1, "profile_version": 1}
        self.replica.insert("command", {"kind": "new_run", "idempotency_key": "dst-run", "applied_at": None,
                                        "payload": {"amount_usd": AMOUNT, "level": self.s.level, **named}})

    def _slow(self, seconds: float) -> None:
        """E-2 (#1193): the venue's answer to a submit came `seconds` later: the world's clock moves inside the pass
        (the engine's, the venue's and Supabase's clock alike). Noted as a fault of the venue (the pass is not a
        clean one for invariant 11)."""
        before = self.clock()
        self.clock.set(before + timedelta(seconds=seconds))
        self.faulty._note("slow_venue", f"{seconds:g} s")
        # E-1 (#1196): the watchdog is its own process and polls every POLL_S while the engine's pass runs on; a
        # live engine in a send beats from inside it (`LiveDaily._send_beat`), so the watchdog must find it fresh
        if self.dog is None or self.healed or self.mac_asleep is not None or not self.alive():
            return
        k = int(before.timestamp() // WD_POLL_S) + 1
        while k * WD_POLL_S <= self.clock().timestamp():
            k += 1
            try:
                out = self.dog.step()
            except Exception as e:
                self.say(f"watchdog error {type(e).__name__}: {str(e)[:100]}")
                continue
            if out.get("state") == "engine_stale" and not self._other_faults_since(self.clock() - timedelta(
                    seconds=DEADMAN_STALE_S)):
                self.bad(f"the watchdog found the engine stale ({out.get('age_s')} s) in the middle of a send pass "
                         "although the engine was alive and nothing else failed: the send does not beat")
            if out.get("canceled") or out.get("closed") or out.get("stops"):
                self.stats["watchdog_acts"] += 1

    def _other_faults_since(self, t: datetime) -> bool:
        """E-1: a fault other than the slow venue (a store write that failed, the network) since `t`: a beat may
        have been lost, so a stale heartbeat is no defect then."""
        m = f"{t.astimezone(UTC):%Y%m%dT%H%M}"
        return any(x[0] >= m and x[1] != "slow_venue"
                   for x in (*self.broker.log, *self.remote.log, *self.data.log))

    # ------------------------------------------------------------ small things
    def say(self, what: str) -> None:
        self.trace.append(f"{self.clock().astimezone(NY):%m-%d %H:%M:%S} {what}")

    def bad(self, what: str, defects=()) -> None:
        """A violation. `defects` (audit 3 T-17, #868): what it is a symptom of; a violation whose every defect was
        reported already is the same defect seen again (a share count off at 7b, again at the next close, at
        quiescence and in the engine's own reconciliation): it goes to the trace, not to the violations."""
        defects = set(defects)
        if defects and defects <= self.defects:
            self.say(f"(the same defect again) {what}")
            return
        self.defects |= defects
        if what not in self.violations:
            self.violations.append(what)
            self.say(f"VIOLATION {what}")

    def _venue_write(self, phase: str, what: str) -> None:
        if phase == "before":
            self.check.on_venue_write(what)
        else:
            self.check.on_venue_answered(what)
        self.fuse(phase, what)

    def halt_feed(self):
        """#1201: the real HaltFeed (window, once a minute, parsing, unknown on failure) over a fake fetch."""
        from kaibot.ingest.trade_halts import HaltFeed

        self.halt_fetches: list[datetime] = getattr(self, "halt_fetches", [])
        return HaltFeed(fetch=self._halt_rss)

    def _halt_rss(self) -> bytes:
        """The trade-halt RSS as Nasdaq Trader would publish it now: every halt begun by now; its resumption trade
        time once trading has resumed."""
        from kaibot.ingest.trade_halts import ET, NS

        now = self.clock()
        self.halt_fetches.append(now)
        items = []
        for sym, a, b in self.halts:
            if a > now:
                continue
            ha, hb = a.astimezone(ET), b.astimezone(ET)
            res = (f"<ndaq:ResumptionDate>{hb:%m/%d/%Y}</ndaq:ResumptionDate>"
                   f"<ndaq:ResumptionTradeTime>{hb:%H:%M:%S}</ndaq:ResumptionTradeTime>") if b <= now else \
                "<ndaq:ResumptionDate /><ndaq:ResumptionTradeTime />"
            items.append(f"<item><title>{sym}</title><ndaq:HaltDate>{ha:%m/%d/%Y}</ndaq:HaltDate>"
                         f"<ndaq:HaltTime>{ha:%H:%M:%S}</ndaq:HaltTime><ndaq:IssueSymbol>{sym}</ndaq:IssueSymbol>"
                         f"<ndaq:ReasonCode>LUDP</ndaq:ReasonCode>{res}</item>")
        pub = now.astimezone(UTC).strftime("%a, %d %b %Y %H:%M:%S GMT")
        return (f'<?xml version="1.0" encoding="utf-8"?><rss version="2.0" xmlns:ndaq="{NS}"><channel>'
                f"<pubDate>{pub}</pubDate><ndaq:numItems>{len(items)}</ndaq:numItems>{''.join(items)}"
                "</channel></rss>").encode()

    def _calendar(self, day: str) -> dict | None:
        """The broker's calendar as the engine reads it (Alpaca: GET /v2/calendar): during a spell of the week's
        `calendar_down` every read is a 503, whatever day it asks for."""
        now = self.clock()
        for d, a, b in self.week.calendar_down:
            if et(d, a) <= now < et(d, b):
                if d not in self._calendar_went:
                    self._calendar_went.add(d)  # the last read that works: the spell starts right after it
                    self.say(f"the broker's calendar goes down until {b} ET")
                    break
                self.broker._note("calendar_down", str(day))
                raise BrokerError(503, '{"message":"faulty: calendar unavailable"}')
        return self.sim.calendar(day)

    def calendar_out(self, now: datetime) -> bool:
        """Is the broker's calendar down now (a spell of the week's `calendar_down` that has started)?"""
        return any(d in self._calendar_went and et(d, a) <= now < et(d, b) for d, a, b in self.week.calendar_down)

    def close_of(self, day: str) -> datetime:
        return et(str(day), self.week.close(str(day)))

    def load(self, k: date, now: datetime):
        """The daily store: the view of the evening of session k, once it has been refreshed."""
        if self.close_of(str(k)) > now:
            self.bad(f"the engine asked for the daily view of {k} before that session's close (at {now})")
        ready = self.s.ready.get(str(k))
        if ready is None or now < ready:
            raise ld.DataNotReady(f"the daily store has no SPY bar for {k}")
        if self.wide is None:
            return ld.as_of(self.daily_all, self.daily_all.index_of(k))
        # #849: the store's view, through the live loader's own boundary (store keys -> tickers, sectors, hold-backs)
        view = ld.as_of(self.store_all, self.store_all.index_of(k))
        ld.wide_boundary(view, self._ms, self._sectors, self._uni_sectors)
        self.check.view_side(k, view)
        return view

    # ------------------------------------------------------------ the engine process
    def boot(self) -> None:
        """A new engine process on the journal file and the replica as they are."""
        self.stats["boots"] += 1
        # the journal's identity (a uuid4, drawn once when the file is made) decides the run's id and so every
        # client order id: it comes from the seed, like everything else
        jid = uuid.UUID(int=int.from_bytes(hashlib.blake2b(f"kaibot-dst-{self.s.seed}".encode(),
                                                           digest_size=16).digest(), "big"))
        with mock.patch.object(uuid, "uuid4", lambda: jid):
            journal = FusedJournal(self.jpath, self.host_clock, self.fuse, failing=self._journal_failing)
        try:
            store = JournalStore(journal, self.remote, live=True, mono=self.mono)
            market = LiveMarket(self.data, list(self.stocks), {s: "XLK" for s in self.stocks}, "SPY",
                                self.root / "hist",
                                lambda: pd.Series(18.0, index=pd.date_range("2025-01-01", "2026-12-31")))
            # the live process builds `Engine(intraday=False)` (engine/book_loop.py, no intraday strategies); the
            # world's default stays the engine it was written for, which drives the same daily path
            # third audit, W-1 / W-5: and with the official-close source over its market data, as __main__.build
            # wires it: every session's provisional close is marked again from its daily bar, 30 minutes after the
            # close and once more at 20:15 New York (engine/official_close.py), kills and faults included
            # M38 Q1 (#1916): with a profile the level lists the rule, as config/profiles.yaml does, and the engine
            # builds its book itself (`rules=None`: the live path's own choice)
            on = [MD] if self.s.switches else []
            extra = {"intraday": False, "strategies": {lv: on for lv in load_profiles()},
                     "official_closes": DailyCloses(self.data)} if self.s.book_loop else {}
            # audit 4, T-7 (#1215): the venue's ex-date record as the ex-date source, as __main__.build wires
            # engine/dividends.ExDateDividends (the dividends are accrued at the ex-date, S78)
            chain: dict = {}
            load = self.load
            if self.nights is not None:  # audit 8, T8-1: what __main__.daily_path gives the live engine
                load = self.nights.loader()
                chain = {"ca": self.nights.guard(), "entry_checks": self.nights.entry_checks()}
            eng = Engine(self.broker, market, store, load_profiles(), set(), now=self.host_clock,
                         daily=lambda e: ld.for_engine(e, load, **chain, rules=None if self.s.switches else self.rules,
                                                       halts=self.halt_feed() if self.s.halt_feed else None),
                         recent_actions=self.recent_actions, ex_dividends=self.faulty.ex_dividends, **extra)
            eng.market.candidates_at = lambda m: pd.DataFrame()  # no intraday candidates: the daily path only
            eng.sleep = lambda s: None
            eng.monotonic = self.mono
            if self.s.pass_cap is not None:
                eng.daily.pass_cap = self.s.pass_cap
            if self.profile_check is not None:
                self.profile_check.on_boot(eng)
            rep = Replicator(journal, self.remote)
            rep.clock = self.mono
            if self.s.lease:
                self._start_live(eng)
            else:
                eng.startup()
        except BaseException:
            journal.close()
            raise
        # engine/__main__: long steps (the send, E-1 #1196) report progress through the beat
        eng.on_progress = (lambda st: self.beat(st)) if self.s.lease else \
            (lambda st, _e=eng: _e.store.heartbeat(_e.process, st))
        self.eng, self.rep = eng, rep
        self.check.attach(eng)
        self.say("engine up")

    # ------------------------------------------------------------ corporate actions (audit 2, 5.20)
    def _on_action(self, a: dict) -> None:
        """The venue applied a corporate action before the open: the daily store follows (split-adjusted from the
        venue's own bars), and the oracle's targets are in the new shares. The store never gets a spin-off's new
        symbol (a new ticker outside the universe, as at Alpaca): #780's rule is that its shares are a due sale of
        that session's window (the window's holdings include them and no decision wants them: invariant 12a), and
        the session's other orders go out in it too (invariant 11). Nor does it follow a ticker change (audit 3,
        E-2): it keys by the old ticker until a person edits the universe file, so the renamed holding has no
        column in any later view, and the next decision sells it (`not_in_daily_view`)."""
        if a["kind"] == "split":
            self.check.split(a["symbol"], float(a["ratio"]))
        if a["kind"] == "split":
            # soak 21 Dec (seed 282837909): the daily store is made from every minute, a halt's too (`whole` in
            # __init__); the feed's frames lack a halted stock's minutes, so a split of a stock halted that week
            # read a session's last bar past the frame's end (IndexError). The venue divides every bar of the split
            # stock by the ratio (faulty.py): the kept whole minutes follow it the same way
            f = self._whole.get(a["symbol"])
            if f is not None:
                r = float(a["ratio"])
                self._whole[a["symbol"]] = f.assign(**{c: f[c] / r for c in ("o", "h", "l", "c", "vw")}, v=f["v"] * r)
        if a["kind"] == "spin_off" and any(sym == a["symbol"] for sym, _, _ in self.halts):
            # soak 25 Dec 2026 (seed 284302649): the venue makes the new stock's minutes from the parent's feed, which
            # lacks the minutes of a halt of the parent. The new company is a stock of its own and trades on: without
            # its minutes the engine's sale of it rested and expired, and the checker called the held shares wrong
            self.history.frames[a["new_symbol"]] = spun_off_minutes(self._whole[a["symbol"]], float(a["ratio"]))
        if a["kind"] in ("split", "spin_off"):
            old, self.daily_all = self.daily_all, daily_from(self._whole, self.week, self.stocks, self._shapes)
            if a["kind"] == "split":  # triage 5 (soak run 49354192002): the real store keeps its bars RAW (as traded,
                # ingest/daily_bars.py) and adjusts only the signals at read time; so here only the sig_* series
                # follow the split, and the raw columns of the sessions before the ex-date stay as they were. A view
                # loaded after the split (a late decision, a restart) then sizes on the raw close / the split ratio
                # once, as live, not on an already adjusted close divided again (B resized from 12 to 2, not 5)
                new = self.daily_all
                before = (new.dates < np.datetime64(str(a["on"])[:10], "D"))[:, None]
                keep = {f: np.where(before, getattr(old, f), getattr(new, f))
                        for f in ("raw_o", "raw_c", "raw_h", "raw_l", "raw_v", "v_first", "v_last")}
                self.daily_all = replace(new, **keep)
            if self.wide is not None:
                self.store_all = store_view(self.daily_all, self.wide)

    def recent_actions(self, today: date, symbols) -> list:
        """Alpaca's corporate-actions record as the engine reads it (engine/corp_guard.RecentActions): what the
        venue applied in the ten days to `today`, for these symbols (audit 3, #822: its splits too, with their
        announced ratio, as RecentActions reads Alpaca's forward and reverse splits)."""
        from kaibot.engine.corp_guard import Link

        start = str(today - timedelta(days=10))
        want = {str(x).upper() for x in symbols}
        return [Link(a["kind"], a["symbol"], a["new_symbol"], a["on"], a["ratio"], a["ref"])
                for a in self.broker.actions if a["symbol"] in want and start <= a["on"] <= str(today)]

    def band_config(self) -> Path:
        """config/book_stop.yaml with `mode: band` and BAND_TABLE as the book's table, written under the root."""
        import yaml

        from kaibot.risk import book_stop as bstop

        table = self.root / "band_trend_momentum_balanced.json"
        table.write_text(json.dumps(BAND_TABLE))
        cfg = yaml.safe_load(bstop.DEFAULT_PATH.read_text())
        cfg["mode"] = "band"
        cfg["tables"] = {"trend_momentum": {"balanced": str(table)}}
        path = self.root / "book_stop.yaml"
        path.write_text(yaml.safe_dump(cfg))
        return path

    def _journal_failing(self, kind: str) -> bool:
        """Audit 3 T-11 (#867): does the host's disk fail this append now (`Scenario.host` "journal_fail")?"""
        now = self.clock()
        if any(a <= now < b for a, b in self.journal_fails):
            self.stats["journal_write_fails"] = self.stats.get("journal_write_fails", 0) + 1
            self.say(f"fault journal_fail {kind}")
            return True
        return False

    def mono(self) -> float:
        """The engine's monotonic clock: the wall clock less the time the Mac slept (macOS's monotonic clock does not
        run while the machine sleeps; engine/lease.py takes the larger of the two ages for that reason)."""
        t = self.clock().timestamp() - self.slept
        if self.mac_asleep is not None:
            t -= (self.clock() - self.mac_asleep.arm).total_seconds()
        return t

    def _start_live(self, eng) -> None:
        """engine/__main__.py's start: the last heartbeat read for the gap watch, the lease taken (a lease that cannot
        be checked: the start fails and the launcher tries again), the fence given its tenure, the engine started,
        one `engine_gap` event if it was down more than an hour without a clean stop."""
        from kaibot.engine import __main__ as main
        from kaibot.engine.gap import GapWatch
        from kaibot.engine.lease import EngineLease, machine_key

        gaps = GapWatch(eng.store, eng._rid, "dst", process=eng.process, now=self.host_clock)
        with contextlib.suppress(Exception):
            gaps.before_start(self.remote)
        host, holder, os_id = self.host  # the machine (M20 9.6: tests/dst/test_dst_two_hosts.py runs two)
        lease = EngineLease(eng.store, holder, host,
                            mono=self.mono, wall=lambda: self.host_clock().timestamp(), journal=eng.journal,
                            machine=machine_key(host, os_id))
        lease.acquire()  # LeaseUnavailable / LeaseHeld: the process exits, launchd starts it again
        eng.lease = lease
        main.fence_orders(eng, lease)
        eng.startup()
        with contextlib.suppress(Exception):
            gaps.after_start()
        self.lease, self.gaps = lease, gaps
        self._stop: dict = {"now": False}
        self.beat = main.make_beat(eng, lease, "dst", self._stop)

    def die(self, why: str) -> None:
        if self.eng is not None:
            with contextlib.suppress(Exception):
                self.eng.journal.close()
        self.eng = self.rep = None
        if self.s.lease:  # (tests/drills' DrillWorld keeps its own lease across a kill)
            self.lease = self.gaps = self.beat = None
        self.fuse.disarm()
        self.say(f"engine down: {why}")

    def one_pass(self) -> None:
        """One iteration of the engine's main loop (engine/__main__.main): commands, the tick, the heartbeat,
        the replicator. A Kill ends the process; anything else is what the loop itself survives."""
        now = self.clock()
        if self.asleep_until is not None:
            if now < self.asleep_until:
                return
            self.asleep_until = None
            self.say("engine awake")
        while self.outages and self.outages[0].arm <= now and not self.healed:
            o = self.outages.pop(0)
            if self.eng is None:
                continue
            if o.kill:
                self.fuse.arm(o)
                self._down_for = o.down
            else:
                self.stats["pauses"] += 1
                self.asleep_until = now + timedelta(minutes=o.down)
                self.disturbed.append((now, self.asleep_until))
                self.say(f"engine paused for {o.down} min")
                return
        if self.eng is None:
            self.disturbed.append((now, max(now, self.down_until or now)))
            if self.down_until is not None and now < self.down_until:
                return
            try:
                self.boot()
            except Kill as k:
                self._killed(str(k))
                return
            except JournalCorrupt as e:
                self.bad(f"the journal is damaged: {e}")
                return
            except Exception as e:  # the launcher starts the engine again
                self.stats["boot_failures"] += 1
                self.say(f"start failed ({type(e).__name__}: {str(e)[:100]}): the launcher tries again")
                return
        eng = self.eng
        self.stats["passes"] += 1
        faults = self._faults()
        try:
            status: dict = {"state": "starting"}
            try:
                if self.lease is not None:  # engine/__main__.main's loop: the gap watch, the lease, the commands
                    from kaibot.engine import __main__ as main

                    with contextlib.suppress(Exception):
                        self.gaps.tick()
                    if self.lease.lost:
                        raise LeaseLost("The engine lease is no longer ours (found by the order fence). Stopping.")
                    main.before_tick(eng, self.lease)
                else:
                    eng.apply_commands()
                self.killed_at_start = eng.kill
                if any(f[0] == "loop_error" and f[1] <= now < f[2] for f in self.s.host):
                    raise RuntimeError("planted: the loop fails in this minute")
                status = eng.tick()
                eng.on_tick_ok()
            except JournalCorrupt as e:
                self.bad(f"the journal is damaged: {e}")
                self.die("journal corrupt")
                return
            except LeaseLost:
                raise
            except Exception as e:
                self.stats["tick_errors"] += 1
                self.say(f"tick error {type(e).__name__}: {str(e)[:120]}")
                with contextlib.suppress(Exception):
                    eng.on_tick_error(e)
                status = {"state": "error", "error": f"{type(e).__name__}: {e}"[:300]}
                with contextlib.suppress(Exception):
                    eng.store.event("engine_error", {"error": status["error"]}, eng._rid())
            if status.get("state") != "error":
                self._could_decide(now)
                if self.nights is not None:
                    self.nights.saw(now)
            if self.beat is not None:
                self.beat(status)  # renews the lease, then the heartbeat row (engine/__main__.make_beat)
                if self._stop.get("lease_lost"):
                    raise LeaseLost("the lease belongs to another engine")
            else:
                eng.store.heartbeat(eng.process, status)
            self.rep.pump()
        except Kill as k:
            self._killed(str(k))
            return
        except LeaseLost as e:  # engine/__main__ stops (exit 3); launchd starts it again a minute later
            self.stats["lease_lost"] += 1
            self.down_until = self.clock() + timedelta(minutes=1)
            self.die(f"{type(e).__name__}: {str(e)[:100]}")
            return
        # a pass that ran without an error and without an injected fault (but the week's calendar outage)
        self.check.after_pass(clean=status.get("state") != "error" and self._faults() == faults)
        if self.profile_check is not None:
            self.profile_check.after_pass()

    def _faults(self) -> int:
        """How many faults have been injected so far (the week's calendar outage is not counted)."""
        return len(self.data.log) + len(self.remote.log) + sum(f[1] != "calendar_down" for f in self.broker.log)

    def _could_decide(self, now: datetime) -> None:
        # #577: a run the owner starts after a close is "scheduled" until the next open, and a scheduled run decides
        # nothing (engine/core._daily_after_close); its first decision is the late one at that open (M9 1.3). A pass
        # with no running run is therefore no chance to decide.
        # The run's status is the engine's own word, so it is checked against the world's: a run seen first before a
        # session's open must be running by that session (the first open tick starts it, core._start_day). Else an
        # engine that never starts its run would decide nothing and the oracle would expect nothing.
        run = self.eng.run if self.eng is not None else None
        if run and self._run_seen is None:
            self._run_seen = now
        if run and run.get("status") == "scheduled":
            for day in self.week.sessions:  # a session in progress that opened after the run was first seen
                if self._run_seen <= session_open(day) <= now < self.close_of(day):
                    first = self._first_due.setdefault(day, now)
                    if now - first >= ld.LATE_EVERY + timedelta(minutes=1):
                        self.bad(f"the run is still scheduled in the session of {day}, an open after it was started")
        if not run or run.get("status") not in ("running", "paused"):
            return
        if self.calendar_out(now):
            # a decision needs the broker's calendar (which session the view is for, which it fills): a pass while
            # the calendar cannot be read is no chance to take it (the engine has no local calendar of sessions,
            # only of closes: live_daily.LOCAL_EARLY_CLOSES)
            return
        for prev, fill in zip(self.week.evenings, self.week.sessions, strict=False):
            if fill in self.decidable or not (self.s.ready[prev] <= now < self.close_of(fill)):
                continue
            first = self._first_ok.setdefault(fill, now)
            if now < session_open(fill) or now - max(first, session_open(fill)) >= ld.LATE_EVERY + timedelta(minutes=1):
                self.decidable.add(fill)

    def _killed(self, what: str) -> None:
        self.stats["kills"] += 1
        self.down_until = self.clock() + timedelta(minutes=getattr(self, "_down_for", 0))
        self.disturbed.append((self.clock(), self.down_until))
        self.die(f"killed at {self.fuse.fired[-1] if self.fuse.fired else what}; back in "
                 f"{getattr(self, '_down_for', 0)} min")
        self.check.after_kill()

    # ------------------------------------------------------------ the owner and the watchdog
    def owner(self) -> None:
        if self.s.flatten is not None and not self.flatten_sent and self.clock() >= self.s.flatten:
            self.flatten_sent = True
            self.replica.insert("command", {"kind": "flatten_and_stop", "payload": {},
                                            "idempotency_key": "dst-flatten", "applied_at": None})
            self.say("owner: flatten and stop")

    def alive(self) -> bool:
        """The engine process runs its loop now: up, not paused, the Mac awake, and not reducing only after a
        degraded start (that engine writes no heartbeat: engine/__main__.make_beat)."""
        return self.eng is not None and self.asleep_until is None and self.mac_asleep is None \
            and not (self.lease is not None and self.lease.degraded)

    def beat_alive(self) -> None:
        """A live, unpaused loop beats every ten seconds whether a tick is due or not."""
        if self.alive():
            with contextlib.suppress(Exception):
                self.replica.heartbeat("engine", {"state": "alive", **self._beat_journal()})

    def _beat_journal(self) -> dict:
        """The real beat goes through `JournalStore.heartbeat`, which names the journal, its newest entry and that
        entry's checksum (#1419, #1442: what the next start's `verify_identity` compares). A beat without it would
        hide the journal from that check, so the world's beat carries it too."""
        j = getattr(getattr(self.eng, "store", None), "journal", None)
        if j is None:
            return {}
        seq, sm = j.tip()
        return {"journal": {"id": j.journal_id, "seq": seq, **({"sum": sm} if sm else {})}}

    def watchdog(self, beat: bool = True) -> None:
        """The real watchdog's poll. Audit 3 T-16 (#868): it acts on a heartbeat older than STALE_S, nine missed
        beats of a loop that beats every ten seconds. The world moves its clock in steps (from 09:25 to the session's
        first minute, from one evening mark to the next), and between two passes a live loop would have beaten all
        along: its beat is written before the poll, so only an engine that is down, paused or asleep goes stale
        (seed 796779796: a stop on a live engine whose last beat was the world's 09:25 pass, 360 s before). At the
        Mac's wake (`beat=False`) the watchdog's missed interval runs before the woken loop's first beat."""
        if self.dog is None or self.healed or self.mac_asleep is not None:  # it runs on the Mac too
            return
        if beat:
            self.beat_alive()
        self.poll()

    def poll(self) -> None:
        """One step of the real watchdog, on the heartbeat as it is."""
        try:
            out = self.dog.step()
        except Exception as e:
            self.say(f"watchdog error {type(e).__name__}: {str(e)[:100]}")
            return
        if self.profile_check is not None:
            self.profile_check.on_guard(out)
        if out.get("canceled") or out.get("closed") or out.get("stops"):
            self.stats["watchdog_acts"] += 1
            self.say(f"watchdog: {json.dumps({k: v for k, v in out.items() if v}, default=str)[:200]}")

    # ------------------------------------------------------------ time
    def heal(self) -> None:
        self.healed = True
        self.broker.heal()
        if self.faulty.cancel_of == "stop":  # the stock whose stop rests at the venue at the heal (#822's shape)
            stops = sorted(str(o["symbol"]) for o in self.sim.orders.values() if o["status"] in WORKING
                           and str(o.get("client_order_id") or "").startswith("kb") and o.get("type") != "market")
            self.faulty.cancel_of = stops[0] if stops else None
        if self.s.keep:
            self.faulty.keeping = True
            self.say(f"the world is healed but for {list(self.s.keep)}, kept until 30 minutes after the close")
        self.data.armed = self.remote.armed = False
        self.fuse.disarm()
        self.asleep_until = None
        if self.mac_asleep is not None:
            self._wake(self.clock())
        self.mac_sleeps.clear()
        if self.down_until is not None and self.down_until > self.clock():
            # an engine that was to stay down returns before the last window at the latest
            late = self.close_of(self.s.heal_day) - timedelta(minutes=40)
            self.down_until = min(self.down_until, late)
        self.say("the world is healed: no more faults")

    def at(self, t: datetime, run: bool = True) -> None:
        """Run the world at `t`. With the live process's loop, an awake Mac runs it at least every 50 minutes, also
        through nights and holidays: its gap watch (engine/gap.py) takes two passes more than an hour apart for a
        frozen process."""
        while self.s.lease and self.mac_asleep is None and self._last_pass is not None \
                and t - self._last_pass > timedelta(minutes=55):
            fill = max(self._last_pass + timedelta(minutes=50), self.clock() + timedelta(seconds=1))
            if fill >= t:
                break
            if self.mac_sleeps and self.mac_sleeps[0].arm <= fill and not self.healed:
                break  # the Mac goes to sleep at its own pass first
            self._at(fill)
        self._at(t, run)

    def _at(self, t: datetime, run: bool = True) -> None:
        if self.faulty.keeping and t >= self.close_of(self.s.heal_day) + timedelta(minutes=30):
            self.faulty.keeping = False  # the kept faults end (T-5): quiescence is judged on a healed world
            self.say("the kept faults end")
        if self.mac_asleep is not None and t >= self.mac_asleep.wake:
            self._wake(self.mac_asleep.wake)
        if t < self.clock():  # E-2 (#1193): a slow pass ran past `t`: the loop was busy then, no other pass ran
            return
        self.clock.set(t)
        self.owner()
        if self.mac_asleep is not None:
            return  # nothing runs on a sleeping Mac
        if self.nights is not None:
            self.nights.step(t)
        if run:
            if self._last_pass is not None and t - self._last_pass > timedelta(seconds=60):
                # triage 4 (seed 2797260709): the world skipped minutes (09:25 to the session's first minute) in
                # which a live loop beat every ten seconds; it beat just before this pass's tick, so a watchdog
                # poll inside the pass (`_slow`) reads that beat, not the last pass's (#868, as `watchdog` does)
                self.beat_alive()
            self._last_pass = t
            self.one_pass()
        else:
            self.beat_alive()
        if self.mac_sleeps and self.mac_sleeps[0].arm <= t and not self.healed:
            o = self.mac_sleeps.pop(0)
            self.mac_asleep = o
            self.disturbed.append((o.arm, o.wake))
            self.stats["mac_sleeps"] += 1
            self.say(f"the Mac sleeps until {o.wake.astimezone(NY):%m-%d %H:%M:%S} New York"
                     + (" (the engine is started again at the wake)" if o.restart else ""))

    def _wake(self, t: datetime) -> None:
        """The Mac wakes at `t`: the wall clock jumped, the monotonic clock did not. The watchdog's job runs first
        (launchd runs a missed interval at the wake), then the engine wakes or is started again."""
        o, self.mac_asleep = self.mac_asleep, None
        if t > self.clock():
            self.clock.set(t)
        self.slept += (t - o.arm).total_seconds()
        if self.nights is not None:
            self.nights.asleep.append((o.arm, t))
        self.say("the Mac wakes")
        self.watchdog(beat=False)  # launchd runs the watchdog's missed interval first, before the loop beats
        if o.restart and self.eng is not None:
            self.down_until = t
            self.die("started again after the Mac woke")

    def session(self, day: str, rng: random.Random) -> None:
        o = session_open(day)
        for hhmm in ("09:00", "09:25"):
            self.at(et(day, hhmm, 7))
        due = self._due(rng, self.week.minutes(day))
        for k in range(self.week.minutes(day)):
            self.broker.advance(pd.Timestamp(o + timedelta(minutes=k)))
            t = o + timedelta(minutes=k + 1, seconds=7)
            busy = self.eng is None or self.asleep_until is not None or bool(self.fuse.left) \
                or bool(self.eng.daily and self.eng.daily.om and self.eng.daily.om.live)
            self.at(t, run=k in due or busy or not self.s.sparse)
            self.watchdog()

    def _due(self, rng: random.Random, close: int = CLOSE) -> set[int]:
        send = close - (CLOSE - SEND)
        due, k = {0, 1, 2}, 2
        while k < send - 10:
            k += rng.choice((1, 2, 3, 5, 8, 13, 21, 34))
            due.add(k)
        return due | set(range(send - 10, close))

    def evening(self, day: str) -> None:
        marks = {5, 20, 45, 90, 180, 300}
        ready = self.s.ready.get(day)
        close = self.close_of(day)
        if ready is not None and ready < et(day, "23:00"):
            marks |= {int((ready - close).total_seconds() // 60) + m for m in (1, 2)}
        regular = et(day, REGULAR_CLOSE)
        if close < regular:  # an early close: the loop runs every minute of the regular window too, where a send
            # that took the session for a regular one would go out (#733)
            back = int((regular - close).total_seconds() // 60)
            marks |= set(range(back - 11, back + 1))
        times = {close + timedelta(minutes=m, seconds=7) for m in marks}
        times |= {o.arm for o in self.mac_sleeps if close <= o.arm < close + timedelta(hours=15)}
        for t in sorted(times):  # the Mac goes to sleep right after a pass at its moment
            self.at(t)

    def closed_day(self, day: str) -> None:
        """A weekday the market is closed (a holiday): the Mac runs the engine all the same. Before the open, at
        what would be the open, around noon, in what would be the send window and after the close: the engine must
        neither trade nor take that day for a session (no window, no decision for it, no fill)."""
        for hhmm in ("08:45", "09:31", "12:00", "15:51", "15:55", "16:05", "18:00"):
            self.at(et(day, hhmm, 7))
            self.watchdog()

    def _state_seam(self):
        """Invariant 10 (M10 1.21, #446): no buy reaches the venue while the engine's one trading state is not
        `active` (engine/state.py). Checked at the order seam (engine/order_path.py), so every path is covered; the
        check only reads (`Engine.trading_state`), and adds nothing to the trace unless it fails."""
        from kaibot.engine import order_path
        from kaibot.engine.state import allows

        saved = {n: getattr(order_path, n) for n in ("submit", "submit_bracket", "submit_oto_stop")}

        def wrap(name, f):
            def sent(broker, *a, **kw):
                side = getattr(a[0], "side", None) if name == "submit" else "buy"
                sym = getattr(a[0], "symbol", None) if name == "submit" else a[1]
                if self.eng is not None and side == "buy":
                    t = self.eng.trading_state()
                    if not allows(t.state, "submit", side):
                        self.bad(f"invariant 10: a buy of {sym} left while trading was {t.state.value} ({t.why})")
                return f(broker, *a, **kw)
            return sent

        for n, f in saved.items():
            setattr(order_path, n, wrap(n, f))
        return lambda: [setattr(order_path, n, f) for n, f in saved.items()]

    def _builder(self, rule, pol):
        """The rule's live builder at the run's level; for a Custom run (M38 Q1, `Scenario.custom`) its settings on
        top, against the ceiling set the engine's own paper check gives for the broker the engine holds."""
        lim = ld.live_limits(rule, pol, rule_book_limits(MD, self.s.level, research=True))
        if not self.s.custom:
            return ld.live_builder(rule, lim)
        from kaibot.engine.profile_limits import broker_is_paper
        from kaibot.risk.gate import book_ceilings, custom_book_limits

        self.paper = broker_is_paper(self.broker)
        ceil = book_ceilings("custom", self.paper)
        return ld.live_builder(rule, custom_book_limits(lim, dict(self.s.custom), ceil), ceil)

    def _check_custom(self) -> None:
        """M38 Q1 (#1916), invariant 17: a Custom run's book is exactly its settings, on paper only.
        17a the book is validated against `book_ceilings("custom", <the engine's own paper check of its broker>)`
            (CUSTOM_PAPER_CEILINGS on paper, else the hard set; never a third), and a relaxed book only on paper;
        17b every rule's limits are the level's book with the settings on top, field for field (a switched-off net
            is the custom ceiling's value; nothing else moved), and the relaxed fields are exactly the settings'.
        The rest of a Custom run is judged as every run: the ledger equals the venue (7b), sizes are recomputed from
        the bars and the book's own (custom) per-name cap (15a/b), Stop and sell flattens (14, 14b)."""
        from kaibot.engine.profile_limits import broker_is_paper
        from kaibot.risk.gate import CUSTOM_BOOK_KEYS, CUSTOM_PAPER_CEILINGS, book_ceilings, relaxed_fields

        paper = broker_is_paper(self.broker)
        want_ceil = book_ceilings("custom", paper)
        pol = load_profiles()[self.s.level]
        settings = dict(self.s.custom)
        for r in self.rules:
            b = r.builder
            if b.ceilings is not want_ceil:
                self.bad(f"invariant 17a: {r.name}'s book is checked against "
                         f"{'none' if b.ceilings is None else 'another set'}, not "
                         f"{'CUSTOM_PAPER_CEILINGS' if paper else 'BOOK_HARD_CEILINGS'}", defects={("17a", r.name)})
            if relaxed_fields(b.limits) and not paper:
                self.bad(f"invariant 17a: {r.name}'s relaxed book ran on a broker the engine cannot prove paper",
                         defects={("17a", "paper")})
            base = ld.live_limits(r.strategy, pol, rule_book_limits(MD, self.s.level, research=True))
            for f in fields(base):
                keys = [k for k, ts in CUSTOM_BOOK_KEYS.items() if f.name in ts and k in settings]
                want = getattr(base, f.name) if not keys else (
                    getattr(CUSTOM_PAPER_CEILINGS, f.name) if settings[keys[0]] is None else settings[keys[0]])
                if getattr(b.limits, f.name) != want:
                    self.bad(f"invariant 17b: {r.name}'s {f.name} is {getattr(b.limits, f.name)}, the settings say "
                             f"{want}", defects={("17b", r.name, f.name)})
        self.stats["custom_relaxed"] = relaxed_fields(self.rule.builder.limits)

    def run(self) -> Result:
        os.environ["KAIBOT_MULTIDAY"] = "on"
        rng = random.Random(f"kaibot-dst-ticks-{self.s.seed}")
        unseam = self._state_seam()
        band = contextlib.nullcontext()
        reg = contextlib.nullcontext()
        if self.s.switches:  # the registry's trend_momentum is this world's rule, wherever the engine looks it up
            from kaibot.strategies import registry

            reg = mock.patch.multiple(
                registry, RESEARCH_ONLY={**registry.RESEARCH_ONLY, MD: self.registered},
                MULTI_DAY=tuple(self.registered if x.name == MD else x for x in registry.MULTI_DAY))
        if self.s.book_stop == "band":
            from kaibot.engine import core

            band = mock.patch.object(core, "BOOK_STOP_PATH", self.band_config())  # where the engine reads its config
        index = self.nights.files.patched() if self.nights is not None else contextlib.nullcontext()
        try:
            index.__enter__()
            band.__enter__()
            reg.__enter__()
            self.evening(self.week.days[0])
            for day, nxt in zip(self.week.sessions, self.week.days[2:], strict=True):
                if day == self.s.heal_day:
                    if self.s.lease:
                        self.at(et(day, "08:00"), run=False)  # (the night's passes up to here)
                    else:
                        self.clock.set(et(day, "08:00"))
                    self.heal()
                self.session(day, rng)
                self.evening(day)
                if self.nights is not None:
                    self.nights.judge(day)
                for h in self.week.holidays:  # (not after the last session: the run ends on its evening, #863)
                    if day < h < nxt and day != self.week.days[3]:
                        self.closed_day(h)
            for m in range(1, 4):  # quiescence: the loop runs on, nothing new happens
                self.at(et(self.week.days[3], "21:10", 7) + timedelta(minutes=m))
            self.check.at_quiescence()
        finally:
            reg.__exit__(None, None, None)
            band.__exit__(None, None, None)
            index.__exit__(None, None, None)
            unseam()
            if self.eng is not None:
                with contextlib.suppress(Exception):
                    self.eng.journal.close()
            if self.own_root:
                shutil.rmtree(self.root, ignore_errors=True)
        if self.profile_check is not None:
            self.profile_check.at_end()
        elif self.s.custom:
            self._check_custom()
        faults = [*self.broker.log, *self.data.log, *self.remote.log]
        self.stats["faults"] = len(faults)
        self.stats["fault_kinds"] = sorted({f[1] for f in faults})
        # audit 2, 5.20: what the nightly coverage counts besides the faults
        self.stats["week"] = self.week.name
        if self.wide is not None:  # #849: what invariant 16 judged
            self.stats["wide"] = {"orders": self.check.wide_orders, "quote_requests": self.check.wide_quotes,
                                  "views": self.check.wide_views[-1:] and list(self.check.wide_views[-1])}
        if self.nights is not None:
            self.stats["nights"] = [kind for _, kind, _ in self.s.store]
        self.stats["book_stop"] = self.s.book_stop
        self.stats["kept"] = sorted({f"{f} {w.split(' ')[0]}" for _, f, w in self.broker.log if w.endswith(" kept")})
        self.stats["band_checks"] = self.check.band_checks
        self.stats["close_checks"] = sorted({c for got in self.check.close_judged.values() for c in got})
        self.stats["band_alerts"] = self.check.kinds.get("md_book_band_alert", 0)
        self.stats["corporate_actions"] = sorted({a["kind"] for a in self.broker.actions})
        # audit 6, T-3 (#1684): the host's faults the scenario named (tests/dst/reach.py)
        self.stats["dividends"] = self.check.kinds.get("dividend", 0)
        self.stats["host"] = sorted({f[0] for f in self.s.host} | ({"halt_feed"} if self.s.halt_feed else set()))
        return Result(self.s, self.violations, self.trace, self.stats)


# ---------------------------------------------------------------- the invariants
def _trade_day(body: dict) -> str:
    """T-3 (#1293): the New York day a journalled fill traded on: its venue time (`ts`), else its order's session."""
    ts = body.get("ts")
    if ts:
        with contextlib.suppress(ValueError):
            t = ts if isinstance(ts, datetime) else datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
            return f"{(t if t.tzinfo else t.replace(tzinfo=UTC)).astimezone(NY):%Y-%m-%d}"
    return str(body.get("session") or "")[:10]


def left_final_state(was: str | None, now: str, reason: str, *, lost: bool, venue: str | None) -> bool:
    """Whether an `om_state` from `was` to `now` leaves a final state (a violation). #944: a "lost" verdict is the
    manager's reading, not the venue's word: the next order of the decision is that same client id sent again
    (`OrderManager.lost_attempt`), so a record rejected as lost may become an intent again, with exactly that reason;
    and a rejected record the venue took after all becomes accepted, filled or partially filled. Seed 2797257242
    (10,000-seed run of 14 Dec): an order called lost and then found at the venue part filled and ended (a DAY
    order expired, or canceled) is adopted in that final state: allowed only for a lost verdict, adopted from the
    venue (`adopted:`), and when the venue's own record of that client id (`venue`) says exactly that state.
    Nothing else leaves a final state."""
    if was not in TERMINAL or now == was:
        return False
    if was == "rejected" and now == "intent" and lost and reason.startswith("resent: called lost"):
        return False
    if was == "rejected" and now in ("accepted", "filled", "partially_filled"):
        return False
    return not (was == "rejected" and now in ("expired", "canceled") and lost and reason.startswith("adopted:")
                and venue == now)


class Checker:
    """The nine invariants and the eleventh (the tenth, the trading state, is checked at the order seam:
    World._state_seam),
    checked incrementally: the journal's new entries after every pass, the venue's books
    against the engine's, and at the end the quiescence and liveness checks."""

    def __init__(self, world: World) -> None:
        self.w = world
        self.eng: Engine | None = None
        self.seq = 0  # the last journal entry checked
        self.intents: set[str] = set()
        self.booked: set[str] = set()
        self.state: dict[str, str] = {}  # coid -> its last journalled state
        self.lost_reason: dict[str, bool] = {}  # #944: coid -> its last state was rejected as lost
        self.lost_waits: dict[str, set[str]] = {}  # triage 4: session -> stocks a lost order the venue took held
        self.intent_of: dict[str, tuple[str, str, str]] = {}  # coid -> (symbol, side, session) of its intent
        # #944 and the double-buy fix (#959, soak seed 797035261): (session, symbol) of a buy called lost after its
        # own submit had no answer (`LOST_UNANSWERED`): by rule not sent again on its day, so 12d excuses it
        self.lost_buys: set[tuple[str, str]] = set()
        # final tests audit, finding 3: invariant 5 and the end state's share check judge the LATEST journalled
        # target of each sleeve (split-adjusted, `split`), not the largest ever: after a resize down, a buy up to an
        # older, larger target is beyond the target in force
        self.targets: dict[str, int] = {}  # symbol -> the latest journalled target (summed over the sleeves)
        self.sleeve_targets: dict[tuple[str, str], int] = {}  # (strategy, symbol) -> its latest journalled target
        self.target_session: dict[tuple[str, str], str] = {}  # (strategy, symbol) -> the session of that target
        self.sleeve_purpose: dict[tuple[str, str], str] = {}  # (strategy, symbol) -> that target's purpose (#1215)
        self.decided_send: dict[str, str] = {}  # strategy -> the session of its latest decision's send
        self.sleeve_max: dict[tuple[str, str], int] = {}  # (strategy, symbol) -> its largest journalled target
        self.max_targets: dict[str, int] = {}  # symbol -> the largest journalled targets (summed over the sleeves)
        # finding 3: per session, (strategy, symbol) -> the journalled send's shares (12d's quantity check)
        self.send_sleeves: dict[str, dict[tuple[str, str], int]] = {}
        self.sleeve_booked: dict[str, set[str]] = {}  # #864: execution -> the sleeves its fill entries booked it to
        self.sleeve_qty: dict[str, float] = {}  # #864: execution -> the shares its per-sleeve entries booked
        self.fills_cash = 0.0  # the cash the journalled fills (and dividends, #1215) moved
        # audit 4, T-7 (#1215): (run, ref) of the dividend entries folded (`Ledger._seen`: once per reference), and the
        # (symbol, ex-date) of every accrual the engine journalled (its receivable until the venue pays it)
        self.div_refs: set = set()
        self.accrued: set[tuple[str, str]] = set()
        self.fills_qty: dict[str, float] = {}
        # #1446 (triage 4): symbol -> the fills folded since the holding opened, (trade day, signed shares as
        # folded): a split folded after a trade on or after its ex-date splits only the shares held over it
        self.fills_traded: dict[str, list[tuple[str, float]]] = {}
        self.wide_orders = self.wide_quotes = 0  # #849, invariant 16: the orders and quote requests judged
        self.wide_views: list[tuple] = []  # (evening, tradable, members, keys traded under their tickers)
        self.split_refs: set = set()  # (run, ref) of the split entries folded (audit 3, T-17)
        self.cum: dict[str, float] = {}  # venue order id -> filled quantity last seen
        self.rid: int | None = None
        self.decided: set[str] = set()  # fill sessions with a journalled decision (a target list) of this run
        self.sends: set[str] = set()  # sessions with a journalled md_send of this run
        # invariant 12 (audit 2, 5.18): per session, the names the ledger held at the window's first pass, the
        # sales that reached the venue in the window (symbol, time), and the passes that were a chance to sell
        self.held_at: dict[str, set[str]] = {}
        self.sold: dict[str, list[tuple[str, datetime]]] = {}
        self.chances: dict[str, list[tuple[datetime, frozenset]]] = {}
        self.judged: set[str] = set()
        self.fenced: list[tuple[str, datetime]] = []  # buys the lease's fence refused for a failed renewal
        # invariant 12d (audit 3, T-5): per session, the journalled send's targets (symbol -> shares), the ledger's
        # shares at the window's first pass, the buys that reached the venue, the passes that were a chance to buy a
        # stock (when, the stocks that could not be bought then), and the (session, symbol) the engine withheld
        self.send_targets: dict[str, dict[str, int]] = {}
        self.held_qty: dict[str, dict[str, float]] = {}
        self.made_before: dict[str, set[str]] = {}  # session -> `sold_before` at any pass of its window
        self.bought: dict[str, list[tuple[str, datetime]]] = {}
        self.buy_chances: dict[str, list[tuple[datetime, frozenset]]] = {}
        # soak of 21 Dec 2026: every pass of a send window, and those a drawn host event stopped (`_host_off`)
        self.window_passes: dict[str, list[datetime]] = {}
        self.host_off_at: set[datetime] = set()
        self.withheld: set[tuple[str, str]] = set()
        # #1183 (audit 4 T-1): (session, symbol) -> the shares the journal booked on that session's own market buys.
        # 12d's "held" baseline is the book BEFORE the window's buys: a kill in the send minute lets the restarted
        # engine book the first execution of the day's own buy before the checker's first look at the window
        self.own_buys_booked: dict[tuple[str, str], float] = {}
        # T-13 ruling (#1219): symbol -> the ex-dates of this run's booked splits (a carry is dropped after a split)
        self.split_ex: dict[str, set[str]] = {}
        # T-3 (#1293): symbol -> the splits folded, in order: ex date, ratio, cash-in-lieu price (None: kept), and the
        # exact count after it; a fill folded later that traded before the ex date is in post-split terms
        self.split_recs: dict[str, list[dict]] = {}
        self.sized: list[tuple[str, int]] = []  # (session, buys) the size check judged (15, #862)
        self.ruled: list[tuple[str, tuple, bool]] = []  # #862: (fill session, names wanted, market on) 15e judged
        self.resized: list[tuple] = []  # #862: (session, symbol, held, target) resize trades 15f saw
        self.intent_at: list[tuple[str, str, datetime]] = []  # (symbol, side, when) of every journalled order intent
        self.kinds: dict[str, int] = {}  # journal entries by kind (the run's coverage, audit 2 5.20)
        self.band_checks = 0  # passes whose book check judged the book by its band (audit 2 5.20)
        self.closed: set[str] = set()  # sessions whose close plus 30 minutes was judged (7b, 14)
        self.flatten_sales: list[tuple[str, datetime]] = []  # 14b (#1214): (coid, when) of every flatten sale intent
        self.close_judged: dict[str, list[str]] = {}  # session -> the checks it got ("7b", "14"): the reach

    def attach(self, eng: Engine) -> None:
        self.eng = eng
        self.journal_tail()

    # --- 8, 2, 4, 5 (the journal's side)
    def journal_tail(self) -> None:
        w = self.w
        for seq, _ts, kind, b in self.eng.journal.entries(after=self.seq):
            if seq != self.seq + 1:
                w.bad(f"journal sequence numbers have a gap: {self.seq} is followed by {seq}")
            self.seq = seq
            self.kinds[kind] = self.kinds.get(kind, 0) + 1
            if kind in SAID and not (kind == "om_state" and self.state.get(b["coid"]) == str(b.get("state"))):
                w.say(f"journal {seq} {kind} " + " ".join(f"{k}={b[k]}" for k in SAID[kind] if b.get(k) is not None))
            if kind == "md_decision" and w.s.rule == "real" and b.get("run_id") == self.rid:
                self.rule_side(b)  # #862: the real rule's rhythm, filters and ranking (invariants 15d, 15e)
            if kind == "run":
                self.rid = b.get("run_id")
            elif kind == "md_decision" and b.get("target") is not None and b.get("run_id") == self.rid:
                self.decided.add(str(b["fill_session"]))
                # #591: a decision the engine journalled was a chance it took, however quickly (`_could_decide`
                # waits LATE_EVERY into the session; a late decision at 09:31 and a kill right after it is sent
                # late on the next session, M9 1.4, and that send is what the book must show at the end)
                w.decidable.add(str(b["fill_session"]))
            elif kind == "om_intent":
                if "-flatten-" in str(b["coid"]):  # 14b (#1214): `<base>-flatten-<n>`, one base per sleeve and session
                    self.flatten_sales.append((str(b["coid"]), w.clock()))
                self.intents.add(b["coid"])
                self.intent_of[b["coid"]] = (str(b.get("symbol")), str(b.get("side")), str(b.get("session")))
                self.state[b["coid"]] = "intent"
                self.intent_at.append((str(b.get("symbol")), str(b.get("side")),
                                       w.clock()))
            elif kind == "om_state":
                if str(b.get("state")) == "rejected" and "lease not proved" in str(b.get("reason") or ""):
                    self.fenced.append((str(b["coid"]), w.clock()))
                was, now = self.state.get(b["coid"]), str(b.get("state"))
                # #944: a "lost" verdict is the manager's reading, not the venue's word: the next order of the
                # decision is that same client id sent again (`OrderManager.lost_attempt`), so a record rejected as
                # lost may become an intent again, with exactly that reason. Nothing else leaves a final state
                venue = next((str(o.get("status")) for o in w.sim.orders.values()
                              if o.get("client_order_id") == b["coid"]), None) \
                    if was == "rejected" and now in ("expired", "canceled") else None  # the venue's own record
                if left_final_state(was, now, str(b.get("reason") or ""), lost=self.lost_reason.get(b["coid"], False),
                                    venue=venue):
                    w.bad(f"{b['coid']} left its final state {was} for {now}")
                self.state[b["coid"]] = now
                self.lost_reason[b["coid"]] = now == "rejected" and str(b.get("reason") or "").startswith("lost")
                sym_side = self.intent_of.get(b["coid"])
                if self.lost_reason[b["coid"]] and sym_side is not None and sym_side[1] == "buy" \
                        and "(its submit had no answer)" in str(b.get("reason") or ""):  # orders.LOST_UNANSWERED
                    self.lost_buys.add((sym_side[2], sym_side[0]))
            elif kind == "split":  # audit 2, 5.20: the venue's split, booked (the shares multiply, no cash)
                # audit 3, T-17 (#822): once per reference, as the ledger folds it (`Ledger._seen`): a repeated
                # entry of the same split is not a second split
                ref = str(b.get("ref") or f"{b['symbol']}:{b.get('ex_date')}:{b.get('ratio')}")
                row = b.get("row_ref")  # audit v1 #2: a split is booked once by its key or its row's id
                if (b.get("run_id"), ref) not in self.split_refs and (b.get("run_id"), row) not in self.split_refs:
                    self.split_refs.add((b.get("run_id"), ref))
                    if row:
                        self.split_refs.add((b.get("run_id"), row))
                    sym = b["symbol"]
                    if b.get("ex_date"):
                        self.split_ex.setdefault(str(sym), set()).add(str(b["ex_date"])[:10])
                    ref_s = str(b.get("ref") or "")
                    on = ref_s.split(":")[2] if ref_s.startswith("split:") and ref_s.count(":") >= 3 \
                        else str(b.get("ex_date") or "")[:10]
                    # #1446: a trade on or after the ex-date folded before the split is in post-split terms already
                    after = sum(q for d, q in self.fills_traded.get(str(sym), ()) if d and on and d >= on)
                    total = max((self.fills_qty.get(sym, 0.0) - after) * float(b["ratio"]) + after, 0.0)
                    whole_cash = b.get("whole") and not b.get("kept") and b.get("price") is not None
                    self.split_recs.setdefault(str(sym), []).append({
                        "on": str(b.get("ex_date") or "")[:10], "ratio": float(b["ratio"]),
                        "cil": float(b["price"]) if whole_cash else None, "exact": total})
                    if b.get("whole") and not b.get("kept") and b.get("price") is not None:
                        # audit v1 #1: the account's fraction sold at the price (cash in lieu); sleeves end whole
                        whole = math.floor(total + 1e-9)
                        self.fills_cash += (total - whole) * float(b["price"])
                        total = float(whole)
                    self.fills_qty[sym] = total
            elif kind == "dividend":  # #1215: cash to the sleeves holding the symbol (Ledger._dividend), once per ref
                ref = b.get("ref") or f"{b['symbol']}:{b.get('ex_date')}:{b.get('ratio')}:{b.get('per_share')}:" \
                                      f"{b.get('amount')}"
                held = self.fills_qty.get(str(b["symbol"]), 0.0)
                if (b.get("run_id"), ref) not in self.div_refs:
                    self.div_refs.add((b.get("run_id"), ref))
                    if isinstance(b.get("by"), dict):  # #1307: an amount, whoever holds the stock now (`_dividend_by`);
                        self.fills_cash += float(b["amount"])  # whether it is the right one, the venue's cash says (7)
                    elif held > 1e-9:
                        self.fills_cash += held * float(b["per_share"]) if b.get("per_share") is not None \
                            else float(b["amount"])
            elif kind == "div_accrual":  # #1215: the engine's receivable, until the venue pays it
                self.accrued.add((str(b["symbol"]), str(b["ex_date"])))
            elif kind == "split_credit":  # #1181: support's correction of a split the paper venue did not apply,
                # credited after the run sold the stock: the venue's new whole shares, no cash. Nightly soak of 13 Dec
                # 2026 (seed 626374707): never folded here, so the ledger's credited shares read as shares with no
                # fill. Once per split key, shared with `split` (the ledger's `_seen`: no SPLIT row books it again)
                ref = str(b.get("ref") or f"{b['symbol']}:{b.get('ex_date')}:{b.get('ratio')}")
                held = sum(float(v) for v in dict(b.get("sleeves") or {}).values() if float(v) > 0)
                if (b.get("run_id"), ref) not in self.split_refs and held > 0 and float(b["qty"]) > 0:
                    self.split_refs.add((b.get("run_id"), ref))
                    self.fills_qty[b["symbol"]] = self.fills_qty.get(b["symbol"], 0.0) + float(b["qty"])
            elif kind == "spinoff":  # the spun-off shares, adopted (no cash: the cost basis moves)
                self.fills_qty[b["new_symbol"]] = self.fills_qty.get(b["new_symbol"], 0.0) + float(b["qty"])
            elif kind == "symbol_change":  # audit 3, E-2: the same shares under the new ticker (no cash)
                self.fills_qty[b["new_symbol"]] = (self.fills_qty.get(b["new_symbol"], 0.0)
                                                   + self.fills_qty.pop(b["symbol"], 0.0))
            elif kind == "stock_merger":  # audit 3, E-9 (#856): the acquirer's whole shares, the fraction in cash
                self.fills_qty.pop(b["symbol"], None)
                self.fills_qty[b["new_symbol"]] = self.fills_qty.get(b["new_symbol"], 0.0) + float(b["qty"])
                self.fills_cash += float(b.get("cash") or 0.0)
            elif kind == "fill" and b.get("reason") == "cash_merger":  # the venue's cash for the merged shares
                self.fills_cash += float(b["qty"]) * float(b["px"]) - float(b.get("fees") or 0.0)
                self.fills_qty[b["symbol"]] = self.fills_qty.get(b["symbol"], 0.0) - float(b["qty"])
            elif kind == "fill":
                aid = str(b.get("activity"))
                if aid.startswith("owner:"):  # #529: the owner booked the order's fill from its view: it stands for
                    # the venue's executions of that order (their activities never came); same shares, or a violation
                    execs = [f for f in w.sim.fills if str((w.sim.orders.get(f["order_id"]) or {}).get(
                        "client_order_id") or "") == b.get("coid") and str(f["id"]) not in self.booked]
                    if execs and abs(sum(float(f["qty"]) for f in execs) - float(b["qty"])) < 1e-9:
                        self.booked.update(str(f["id"]) for f in execs)
                        aid = None
                    else:
                        w.bad(f"the owner booked {b['qty']} on {b.get('coid')}, the venue's unbooked executions of "
                              f"it are {[(f['id'], f['qty']) for f in execs]}")
                # #855/#864: a fail-safe sale of a stock held in two sleeves is one execution booked by one entry per
                # sleeve (each names all of them, `sleeves`); twice to one sleeve, or beyond its shares, is a double
                strategy = str(b.get("strategy"))
                if aid is not None and b.get("sleeves"):
                    got = self.sleeve_booked.setdefault(aid, set())
                    venue_qty = sum(float(f["qty"]) for f in w.sim.fills if str(f["id"]) == aid)
                    self.sleeve_qty[aid] = self.sleeve_qty.get(aid, 0.0) + float(b["qty"])
                    if strategy in got or self.sleeve_qty[aid] > venue_qty + 1e-9:
                        w.bad(f"execution {aid} was booked twice")
                    got.add(strategy)
                elif aid in self.booked:
                    w.bad(f"execution {aid} was booked twice")
                if aid is not None:
                    self.booked.add(aid)
                sign = 1.0 if b["side"] == "buy" else -1.0
                qty, px = float(b["qty"]), float(b["px"])
                # T-3 (#1293): an execution that traded before a split folded already counts in post-split terms
                # (the venue split it too): quantity x the ratios since, price / them, the cash unchanged; a whole
                # split paid in cash in lieu ends at the venue's whole count, the difference at its price
                recs = [r for r in self.split_recs.get(str(b["symbol"]), ())
                        if _trade_day(b) and _trade_day(b) < r["on"]]
                if recs:
                    k = math.prod(r["ratio"] for r in recs)
                    qty, px = qty * k, px / k
                    for r in recs[:-1]:
                        r["exact"] += sign * qty / math.prod(x["ratio"] for x in recs[recs.index(r) + 1:])
                    r = recs[-1]
                    old, r["exact"] = r["exact"], r["exact"] + sign * qty
                    if r["cil"] is not None:
                        d = (math.floor(r["exact"] + 1e-9) - math.floor(old + 1e-9)) - sign * qty
                        self.fills_qty[b["symbol"]] = self.fills_qty.get(b["symbol"], 0.0) + d
                        self.fills_cash -= d * r["cil"]
                own = str(b.get("coid") or "").split("-")
                if b["side"] == "buy" and len(own) >= 4 and own[-2] in MARKET_PURPOSES and own[-4] == b["symbol"]:
                    key = (f"{own[-3][:4]}-{own[-3][4:6]}-{own[-3][6:8]}", str(b["symbol"]))
                    self.own_buys_booked[key] = self.own_buys_booked.get(key, 0.0) + float(b["qty"])
                self.fills_cash += -sign * qty * px - float(b.get("fees") or 0.0)
                self.fills_qty[b["symbol"]] = self.fills_qty.get(b["symbol"], 0.0) + sign * qty
                self.fills_traded.setdefault(str(b["symbol"]), []).append((_trade_day(b), sign * qty))
                if abs(self.fills_qty[b["symbol"]]) <= 1e-9:
                    self.fills_traded.pop(str(b["symbol"]), None)
            elif kind == "md_send":
                if b.get("run_id") == self.rid:
                    self.sends.add(str(b.get("session")))
                    got = self.send_targets.setdefault(str(b.get("session")), {})
                    for sym, shares, *_ in b.get("targets") or []:
                        got[str(sym)] = max(got.get(str(sym), 0), int(shares))
                    sl = self.send_sleeves.setdefault(str(b.get("session")), {})
                    for sym, shares, *_ in b.get("targets") or []:
                        sl[(str(b.get("strategy")), str(sym))] = int(shares)
                # finding 3: a name a decision's send leaves out keeps its shares (no resize week)
                # T-12 ruling (#1218): a late send (`late_of`) of a decided fill session is that decision's send too
                if b.get("decided") and (str(b.get("session")) in self.decided
                                         or (b.get("late_of") and str(b.get("late_of")) in self.decided)):
                    st = str(b.get("strategy"))
                    self.decided_send[st] = max(self.decided_send.get(st, ""), str(b.get("session")))
                for sym, shares, *rest in b.get("targets") or []:  # (#864: per sleeve, summed per stock)
                    key = (str(b.get("strategy")), sym)
                    self.sleeve_purpose[key] = str(rest[0]) if rest else ""
                    self.sleeve_targets[key] = int(shares)  # finding 3: the latest, not the largest
                    self.sleeve_max[key] = max(self.sleeve_max.get(key, 0), int(shares))
                    self.max_targets[sym] = sum(v for (_, s), v in self.sleeve_max.items() if s == sym)
                    self.target_session[key] = str(b.get("session"))
                    self.targets[sym] = sum(v for (_, s), v in self.sleeve_targets.items() if s == sym)
                if w.s.book and b.get("run_id") == self.rid and not b.get("late_of") and b.get("decided"):
                    self.size_side(b)
                elif w.s.resize and b.get("run_id") == self.rid and not b.get("late_of") and b.get("decided"):
                    # audit 4, T-7 (#1215): the scripted plan's resize sessions get 15f's size check, the others its
                    # "no held name traded"
                    self.resize_side(b, str(b.get("session")) in w.s.resize)
            elif kind == "md_withheld" and b.get("run_id") == self.rid:
                self.withheld.add((str(b.get("session")), str(b.get("symbol"))))

    # --- 16 (#849): the full index trades only what the venue knows
    def venue_knows(self, symbol: str) -> bool:
        return symbol in set(self.w.wide.tickers)

    def ticker_side(self, symbol: str, side: str) -> None:
        """16a: every order the engine sends names a ticker the venue knows that week (no store key, no delisted
        name, no ticker that is not the company's of that week)."""
        self.wide_orders += 1
        if not self.venue_knows(symbol):
            self.w.bad(f"invariant 16a: a {side} order for {symbol!r} reached the venue, which knows no such asset",
                       defects={("16a", symbol)})

    def quote_side(self, symbols: list) -> None:
        """16b: every quote request names only tickers the venue knows (one bad name fails Alpaca's whole request)."""
        self.wide_quotes += 1
        bad = [x for x in symbols if not self.venue_knows(str(x))]
        if bad:
            self.w.bad(f"invariant 16b: a quote request names {bad[:5]}, which the venue does not know",
                       defects={("16b", x) for x in bad})

    def view_side(self, k, view) -> None:
        """16c: each evening's view, at the loader's boundary: every name it can trade is a ticker the venue knows,
        every current member has a sector, and every name the run holds is found in it (a held name the view
        lost is sold as `not_in_daily_view`, never sized)."""
        w = self.w
        tradable = [view.symbols[j] for j in view.stocks if view.ok[-1, j]]
        bad = [x for x in tradable if not self.venue_knows(x)]
        if bad:
            w.bad(f"invariant 16c: the view of {k} can trade {bad[:5]}, which the venue does not know",
                  defects={("16c", x) for x in bad})
        members = [view.symbols[j] for j in view.stocks if view.member[-1, j]]
        own = [x for x in members if not view.sector.get(x)]
        if own or view.notes["live_universe"].get("no_sector"):
            w.bad(f"invariant 16c: members of the view of {k} without a sector: {own[:5]}", defects={("16c", "sector")})
        held = {x for x, q in self.fills_qty.items() if q > 1e-9}
        lost = sorted(held - set(view.symbols))
        if lost:
            w.bad(f"invariant 16c: the view of {k} has no column for the held {lost}", defects={("16c", "held")})
        self.wide_views.append((str(k), len(tradable), len(members), len(view.notes.get("ticker_key") or {})))

    # --- 15 (audit 3, T-7, #862): the big book's sizes, recomputed from the view and the limits
    SIZE_TOL = 0.2  # the check's own ATR and equity may differ from the builder's by this much (not its sizes)
    BUFFER = 0.10  # #862: the pre-registration's resize buffer (choice 9: no resize within 10% of the size)
    RESIZE_TOL = 0.05  # #862: the same for a resize, which moves only outside a 10% buffer (so a tighter bound)

    def size_side(self, b: dict) -> None:
        """Invariant 15, the big book only: every new name's buy in a journalled send, checked against sizes this
        check computes itself, from the evening's daily view (the close and a 20-session ATR of its own: the mean
        true range), the run's equity from the fold of its journalled fills marked at that close, and the
        pre-registered sizing's parameters (the builder's limits: k, the per-name cap, the 3% cash reserve):

            ideal  = min(equity x k / ATR, equity x per-name cap / close), in whole shares (weight 1)
            15a    no buy above ideal x (1 + SIZE_TOL) + 1 share
            15b    no buy but the last below ideal x (1 - SIZE_TOL) - 1 share (the ranked fill buys in full until the
                   room runs out, and cuts only the name where it runs out), unless an outer guard cut it (`guarded`)
            15c    the buys cost no more than the cash, the plan's sales and less the reserve allow, to 1% of equity

        Never the engine's own numbers: the check reads the limits, the bars and the fills, not the plan's sizes."""
        from kaibot.engine.live_daily import CASH_RESERVE

        w = self.w
        view = self._sizing_view(b)
        if view is None:
            return
        col, close, atr, held, cash, eq, kk, lim = view
        guarded = set(b.get("guarded") or {})
        buys = [(s, int(q)) for s, q, purpose, *_ in b.get("targets") or [] if purpose == "buy" and int(q) > 0]
        sales = sum(held.get(s, 0.0) * close(s) for s, q, purpose, *_ in b.get("targets") or []
                    if purpose == "sell" and s in col)
        for n, (s, q) in enumerate(buys):
            ideal = math.floor(min(eq * kk / atr(s), eq * lim.max_name_pct / 100 / close(s)))
            if q > ideal * (1 + self.SIZE_TOL) + 1:
                w.bad(f"invariant 15a: the buy of {q} {s} on {b['session']} is above its size: {ideal} shares "
                      f"(equity {eq:.0f}, close {close(s):.2f}, ATR {atr(s):.2f})")
            if n < len(buys) - 1 and s not in guarded and q < ideal * (1 - self.SIZE_TOL) - 1:
                w.bad(f"invariant 15b: the buy of {q} {s} on {b['session']} is below its size: {ideal} shares "
                      f"(equity {eq:.0f}, close {close(s):.2f}, ATR {atr(s):.2f}), and it is not the last buy")
        spent = sum(q * close(s) for s, q in buys)
        room = cash + sales - CASH_RESERVE * eq
        if buys and spent > room + 0.01 * eq:  # audit 4, S-1: a send without buys spends nothing (an up-day's
            # send can leave the cash under the 3% reserve: the next sends judged against it buy nothing)
            w.bad(f"invariant 15c: the buys of {b['session']} cost {spent:.0f}, the cash, sales and reserve allow "
                  f"{room:.0f}")
        self.sized.append((str(b["session"]), len(buys)))
        if w.s.rule != "real":
            return
        # #862, invariant 15f: the real rule's resize weeks (the pre-registration's choice 8: the even Monday-based
        # weeks since 1970), and on them the 10% buffer around the size this check computes. Judged on the send of a
        # decision (a target list for that session): a held name it does not sell is kept, at its shares (no
        # target, or a `resize` target at them) or at its new size (a `resize` target)
        fill = date.fromisoformat(str(b["session"]))
        even = ((fill.toordinal() - date(1970, 1, 1).toordinal() + 3) // 7) % 2 == 0
        self.resize_side(b, even, view)

    def _sizing_view(self, b: dict):
        """What invariants 15 and 15f size with, from the world's own bars and the fold of the journalled fills, at
        the close of the evening that decided the send `b`: (columns, close(s), atr(s), held, cash, equity, k, the
        builder's limits), or None when the view has no such evening."""
        w = self.w
        data = w.daily_all
        try:
            k = data.index_of(date.fromisoformat(str(b["decided"])))
        except Exception:
            return None
        col = {s: j for j, s in enumerate(data.symbols)}
        lim = w.rule.builder.limits
        kk = min(float(w.rule.builder.k), lim.atr_risk_pct / 100)

        # triage 5: the split-adjusted series (the shares of now, as the fold's `held`); the raw ones where the
        # stock has not split, and as traded before an ex-date where it has (the store keeps its bars raw)
        def close(s):
            return float(data.sig_c[k, col[s]])

        def atr(s):
            j = col[s]
            h, lo, c = data.sig_h[k - 19:k + 1, j], data.sig_l[k - 19:k + 1, j], data.sig_c[k - 20:k, j]
            return float(np.mean(np.maximum(h - lo, np.maximum(abs(h - c), abs(lo - c)))))

        held = {s: q for s, q in self.fills_qty.items() if abs(q) > 1e-9}
        amount = float(self.eng.ledger.book(self.rid).amount) if self.eng is not None and self.rid else AMOUNT
        cash = amount + self.fills_cash
        eq = cash + sum(q * close(s) for s, q in held.items() if s in col)
        return col, close, atr, held, cash, eq, kk, lim

    def resize_side(self, b: dict, resize: bool, view=None) -> None:
        """Invariant 15f on the send `b` of a decision: `resize` (a resize week of the real rule, #862; a session the
        scripted plan resizes, `Scenario.resize`, #1215): a held name the send does not sell is kept at its shares
        within the 10% buffer of the size this check computes, else traded to that size (a `resize` target within
        RESIZE_TOL); not `resize`: no held name is traded."""
        w = self.w
        fill = date.fromisoformat(str(b["session"]))
        if str(fill) not in self.decided:
            return
        view = view or self._sizing_view(b)
        if view is None:
            return
        col, close, atr, held, cash, eq, kk, lim = view
        even = resize
        to = {s: int(q) for s, q, purpose, *_ in b.get("targets") or [] if purpose == "resize"}
        sold = {s for s, q, purpose, *_ in b.get("targets") or [] if purpose == "sell"}
        for s in sorted({*to, *(s for s in held if s not in sold)}):
            if s not in col:
                continue
            h = held.get(s, 0.0)
            q = to.get(s, int(round(h)))
            traded = abs(q - h) > 0.5
            if not even:
                if traded:
                    w.bad(f"invariant 15f: {s} is resized from {h:g} to {q} shares on {fill}, which is not in a resize "
                          "week")
                    self.resized.append((str(fill), s, h, q))
                continue
            ideal = math.floor(min(eq * kk / atr(s), eq * lim.max_name_pct / 100 / close(s)))
            if traded:
                self.resized.append((str(fill), s, h, q))
                if q > ideal * (1 + self.RESIZE_TOL) + 1 or (q < h and q < ideal * (1 - self.RESIZE_TOL) - 1):
                    w.bad(f"invariant 15f: {s} is resized from {h:g} to {q} shares on {fill}; its size is {ideal}")
            elif h > ideal * (1 + self.BUFFER + self.RESIZE_TOL) + 1:
                w.bad(f"invariant 15f: {s} is held at {h:g} shares on {fill}, a resize week, and kept: its size is "
                      f"{ideal}, outside the 10% buffer")

    # --- 15d, 15e (#862): the real rule's own decisions
    def rule_side(self, b: dict) -> None:
        """The real rule's decisions (`Scenario.rule == "real"`), judged from the world's daily bars with this check's
        own arithmetic, never the rule's code:

            15d   a target list only on the rule's decision day (the first session of its week that is a Wednesday
                  or later; the run's first session, `Real.opening`), and one on each of them
            15e   every name it wants passes the filters at that evening (close >= $5, 20-day dollar volume >= $50M,
                  close >= its 100-day average, no one-day move above 15% in its last 90 returns) and ranks in the
                  top 20% by the annualised 90-day regression slope x R-squared; nothing new is wanted while SPY is
                  not above its 200-day average; and, with SPY above it, every name that passes and ranks in the top
                  20% is wanted (a place of slack at the cut-off, for this check's own floating point)"""
        w = self.w
        session, fill = date.fromisoformat(str(b["session"])), date.fromisoformat(str(b["fill_session"]))
        tl = b.get("target")
        late = fill.weekday() >= 2 and not (session.weekday() >= 2
                                            and session.isocalendar()[:2] == fill.isocalendar()[:2])
        due = str(fill) == w.week.sessions[0] or late
        if tl is not None and not due:
            w.bad(f"invariant 15d: the rule decided for {fill}, which is not its decision day")
        elif tl is None and b.get("note") == "not a decision day" and due:
            w.bad(f"invariant 15d: the rule did not decide for {fill}, its decision day")
        if tl is None:
            return
        data = w.daily_all
        k = data.index_of(session)
        c, v = data.sig_c[:k + 1], data.raw_v[:k + 1]
        stocks = [j for j, s in enumerate(data.symbols) if s != "SPY"]
        with np.errstate(invalid="ignore", divide="ignore"):
            price_ok = (c[-1] >= 5.0) & ((c[-20:] * v[-20:]).mean(axis=0) >= 50e6)
            above = c[-1] >= c[-100:].mean(axis=0)
            calm = np.nanmax(np.abs(c[-90:] / c[-91:-1] - 1), axis=0) <= 0.15
        x = np.arange(90)
        score = {}
        for j in stocks:
            if not price_ok[j]:
                continue
            y = np.log(c[-90:, j])
            slope, icpt = np.polyfit(x, y, 1)
            r2 = 1 - ((y - (slope * x + icpt)) ** 2).sum() / ((y - y.mean()) ** 2).sum()
            score[data.symbols[j]] = (math.exp(slope * 250) - 1) * max(min(r2, 1.0), 0.0)
        order = sorted(score, key=lambda s: -score[s])
        place = {s: n + 1 for n, s in enumerate(order)}
        cut = math.ceil(0.2 * len(order))
        spy = c[:, data.spy]
        # M38 Q1 (#1916): with the owner's market filter off the rule buys whatever SPY does
        market = bool(spy[-1] > spy[-200:].mean()) or dict(w.s.switches).get("market_filter") is False
        held = {s for s, q in self.fills_qty.items() if q > 1e-9}
        # and with its trend sale off a stock it holds stays while it ranks; a new one still has to pass (seed 5)
        keeps = held if dict(w.s.switches).get("trend_exit") is False else set()
        wanted = [str(s) for s, _ in tl.get("weights") or []]
        col = {s: j for j, s in enumerate(data.symbols)}
        for s in wanted:
            j = col.get(s)
            if j is None:
                continue
            why = [n for n, ok in (("price or dollar volume", price_ok[j]), ("trend", above[j] or s in keeps),
                                    ("gap", calm[j] or s in keeps)) if not ok]
            if why:
                w.bad(f"invariant 15e: the decision for {fill} wants {s}, which fails its {' and '.join(why)} filter")
            elif place.get(s, len(order) + 1) > cut + 1:
                w.bad(f"invariant 15e: the decision for {fill} wants {s}, ranked {place.get(s)} of {len(order)} "
                      f"(the top 20% is {cut})")
            if not market and s not in held:
                w.bad(f"invariant 15e: the decision for {fill} buys {s} while SPY is not above its 200-day average")
        if market:
            for s in order[:max(cut - 1, 0)]:
                j = col[s]
                if above[j] and calm[j] and s not in wanted:
                    w.bad(f"invariant 15e: the decision for {fill} does not want {s}, ranked {place[s]} of "
                          f"{len(order)} and buyable")
        self.ruled.append((str(fill), tuple(wanted), market))

    def split(self, symbol: str, ratio: float) -> None:
        """Audit 2, 5.20: the venue split `symbol`: the targets journalled so far are in the old shares."""
        if symbol in self.targets:
            self.targets[symbol] = int(round(self.targets[symbol] * ratio))
        if symbol in self.max_targets:
            self.max_targets[symbol] = int(round(self.max_targets[symbol] * ratio))
        for key in [k for k in self.sleeve_max if k[1] == symbol]:
            self.sleeve_max[key] = int(round(self.sleeve_max[key] * ratio))
        for key in [k for k in self.sleeve_targets if k[1] == symbol]:
            self.sleeve_targets[key] = int(round(self.sleeve_targets[key] * ratio))

    # --- 12a: what reached the venue
    def on_venue_answered(self, what: str) -> None:
        """After a submit: a sale (a market purpose) reached the venue for 12a when the venue answered it, taking it
        or refusing it (a refusal is 12b's to judge); a buy the same for 12d. A submit answered 429 (the endpoint down
        for writes the same), or lost on the way, did not (soak of 30 Nov 2026, audit 3 T-5; #944: the engine now
        sends a lost sale again in its window, under its own client id, and a buy called lost is by rule not sent
        again: 12d excuses it, `lost_buys`). Before, every attempt counted, so a sale whose only try of the window
        never arrived passed 12a (seed 93). A pass where the order is unconfirmed is no chance (`sales_side`)."""
        if not what.startswith("venue.submit "):
            return
        _, sym, side, coid = what.split(" ", 3)
        if not coid.startswith("kb") or coid.split("-")[-2] not in MARKET_PURPOSES:
            return
        w = self.w
        minute = f"{w.clock().astimezone(UTC):%Y%m%dT%H%M}"
        last = w.broker.log[-1] if w.broker.log else None
        unanswered = last is not None and last[0] == minute and (
            last[1:] in (("rate_limit", "submit"), ("endpoint_down", "submit"), ("network_down", "submit"),
                         ("submit_timeout_lost", coid)))
        if not unanswered:  # the venue took it, or refused it (a fault's refusal or its own, e.g. a merged stock)
            # (12d, audit 3 T-5: a buy the same way: a 429'd or lost submit is no buy that reached the venue)
            (self.sold if side == "sell" else self.bought).setdefault(
                f"{w.clock().astimezone(NY):%Y-%m-%d}", []).append((sym, w.clock()))

    # --- 8 (intent before send), 9 (the window)
    def on_venue_write(self, what: str) -> None:
        w = self.w
        if not what.startswith("venue.submit "):
            return
        _, sym, side, coid = what.split(" ", 3)
        if w.wide is not None:  # #849: every order, the engine's and the watchdog's alike
            self.ticker_side(sym, side)
        if not coid.startswith("kb"):
            return
        if self.eng is not None:
            self.journal_tail()
        if coid not in self.intents:
            w.bad(f"{coid} was sent before its intent was journalled")
        parts = coid.split("-")
        purpose, day = parts[-2], parts[-3]
        now = w.clock().astimezone(NY)
        # the session's real close (the venue's, not what the engine thinks it is): 16:00, or 13:00 on an early
        # close; on a holiday there is no session at all
        today = f"{now:%Y-%m-%d}"
        close = w.close_of(today) if w.sim.calendar(today) is not None else None
        if purpose in MARKET_PURPOSES:
            # E-2 (#1193): its window ends at the close less three minutes (the last minutes are the venue's, to
            # fill it); an order after that, or after the close (Alpaca queues a DAY order for the next open), is out
            if day != f"{now:%Y%m%d}" or close is None or not (close - timedelta(minutes=10) <= w.clock()
                                                                 < close - timedelta(minutes=3)):
                w.bad(f"{coid} left outside its window, at {now:%Y-%m-%d %H:%M:%S} New York"
                      + ("" if close is None or close.astimezone(NY).hour == 16
                         else f" (the session closes at {close.astimezone(NY):%H:%M})"))
            if w.broker._skew is not None and w.broker.armed:
                w.bad(f"{coid} was sent while the host clock and the venue's disagreed")
        elif close is None or not (now.hour * 60 + now.minute >= 570 and w.clock() < close):
            w.bad(f"{coid} ({purpose}) was sent while the market was closed, at {now:%H:%M:%S}")

    # --- after every pass
    def after_pass(self, clean: bool = False) -> None:
        self.journal_tail()
        line = (self.eng.book_line or {}) if self.eng is not None else {}
        if (line.get("stop") or {}).get("mode") == "band":  # audit 2, 5.20: the book was judged by its band
            self.band_checks += 1
        self.venue_side()
        self.ledger_side()
        if clean:
            self.window_side()
        self.sales_side()
        self.close_side()

    # --- 7b and 14 (audit 3, T-6): books = venue at each close, and a flatten completes its session
    def close_side(self) -> None:
        """At the first pass of a session's evening at or after its close plus 30 minutes (judged once per session):

            7b  with no outage over the session (kill, pause, Mac sleep), no venue fault in its last hour and no
                account activity of the venue still held back (`fill_dropped`), the ledger's shares and cash moved
                equal the venue's and every execution of the run is booked
            14  after "Flatten and stop" pressed on that session at least five minutes before its close, with no
                outage from the press on, no venue fault that session (an order called lost earlier in the day keeps
                the flatten waiting while its day lasts, by design: #544) and no activity held back: the venue holds
                nothing and the run has ended

        Faults outside these spans are what the end state, after the healed last session, is for."""
        w, eng = self.w, self.eng
        now = w.clock()
        day = f"{now.astimezone(NY):%Y-%m-%d}"
        if day not in w.week.sessions or day in self.closed or eng is None or self.rid is None:
            return
        close = w.close_of(day)
        if now < close + timedelta(minutes=30):
            return
        self.closed.add(day)
        if w.asleep_until is not None or w.mac_asleep is not None or self._held_back(now):
            return
        got = self.close_judged.setdefault(day, [])
        flat = w.s.flatten
        if flat is not None and f"{flat.astimezone(NY):%Y-%m-%d}" == day and flat <= close - timedelta(minutes=5) \
                and self._undisturbed(flat, now, faults_from=session_open(day)):
            got.append("14")
            pos = {s: float(p["qty"]) for s, p in w.sim.pos.items() if abs(float(p.get("qty") or 0.0)) > 1e-9}
            self.flatten_side(flat, day)
            # soak of 21 Dec 2026 (seed 760424639): a stock halted from the press to the close had no chance to be
            # sold (the venue rests its sale): only its shares may stay, and the run open for them; nothing else
            waits = bool(pos) and set(pos) <= self.halted_through(flat, close)
            if waits:
                w.say(f"Flatten and stop waits for {sorted(pos)}, halted from the press to the close")
                pos = {}
            elif pos and self.disk_failed_through(flat, close):  # soak of 28 Dec 2026: no sale could be journalled
                w.say(f"Flatten and stop waits for {sorted(pos)}: the journal's disk failed from press to close")
                waits, pos = True, {}
            if pos or (eng.run is not None and not waits):
                w.bad(f"invariant 14: the owner pressed Flatten and stop at {flat.astimezone(NY):%H:%M} on {day}, and "
                      f"at {now.astimezone(NY):%H:%M} " + ("the venue still holds " + str(pos) if pos else "")
                      + (" and " if pos and eng.run is not None else "")
                      + ("the run has not ended" if eng.run is not None else ""))
        if not self._undisturbed(session_open(day), now, faults_from=close - timedelta(minutes=60)):
            return
        sim = w.sim
        got.append("7b")
        book = eng.ledger.book(self.rid)
        if book is None:
            return
        mine = {s: q for s, q in book.qty_by_symbol().items() if abs(q) > 1e-9}
        theirs = {s: float(p["qty"]) for s, p in sim.pos.items() if abs(float(p.get("qty") or 0.0)) > 1e-9}
        for s in getattr(w.faulty, "split_pending", {}) or {}:  # #868 follow-up: the venue's count waits for support
            mine.pop(s, None)
            theirs.pop(s, None)
        if not same_shares(mine, theirs):
            w.bad(f"invariant 7b: at {day}'s close plus 30 minutes the ledger's shares {mine} are not the venue's "
                  f"{theirs}", share_defects(mine, theirs))
        elif abs((book.cash - book.amount) - self.venue_cash_moved()) > 0.005:
            w.bad(f"invariant 7b: at {day}'s close plus 30 minutes the ledger's cash moved "
                  f"{book.cash - book.amount:.4f}, the venue's {self.venue_cash_said()}")
        executed = {str(f["id"]) for f in sim.fills
                    if str((sim.orders.get(f["order_id"]) or {}).get("client_order_id") or "").startswith("kb")}
        if executed - self.booked:
            w.bad(f"invariant 7b: at {day}'s close plus 30 minutes {len(executed - self.booked)} executions are not "
                  f"booked: {sorted(executed - self.booked)[:4]}", {("unbooked", x) for x in executed - self.booked})

    def flatten_side(self, flat: datetime, day: str) -> None:
        """14b (audit 4, T-6, #1214), judged with 14 (an undisturbed flatten, pressed at least five minutes before the
        close): every sleeve is sold in one sale (one `-flatten-1`, never a `-flatten-2`), and the venue holds none of
        the run's shares FLATTEN_MINUTES after the first flatten sale (its last flatten execution by then). A sale a
        share short is finished by the next pass that notices it, minutes or half an hour later: 14 alone (by the close
        plus 30 minutes) does not see it."""
        w = self.w
        sales = [(c, t) for c, t in self.flatten_sales if t >= flat]
        if not sales:
            return
        by: dict[str, list[str]] = {}
        for c, _ in sales:
            by.setdefault(c.rsplit("-flatten-", 1)[0], []).append(c)
        for base, cs in sorted(by.items()):
            if len(cs) > 1:
                w.bad(f"invariant 14b: Flatten and stop at {flat.astimezone(NY):%H:%M} on {day} sold {base} in "
                      f"{len(cs)} sales ({', '.join(c.rsplit('-', 2)[-2] + '-' + c.rsplit('-', 1)[-1] for c in cs)}), "
                      "not one", {("flatten", base)})
        first = min(t for _, t in sales)
        coids = {c for c, _ in sales}
        done = [datetime.fromisoformat(f["transaction_time"]) for f in w.sim.fills
                if str((w.sim.orders.get(f["order_id"]) or {}).get("client_order_id") or "") in coids]
        if done and max(done) > first + timedelta(minutes=FLATTEN_MINUTES):
            w.bad(f"invariant 14b: Flatten and stop's first sale went out at {first.astimezone(NY):%H:%M} on {day}, "
                  f"its last execution at {max(done).astimezone(NY):%H:%M}: more than {FLATTEN_MINUTES} minutes",
                  {("flatten_late", day)})

    def venue_cash_moved(self) -> float:
        """Audit 4, T-7 (#1215): the venue's cash moved since the run's start, plus the dividends the venue owes on
        the accruals the engine journalled (the ledger books a dividend at its ex-date, the venue's cash gets it one
        to three sessions later). A dividend the venue entitled and the engine never accrued is not counted: until
        its payment the ledger need not have it (it is booked when paid)."""
        return (self.w.sim.cash - VENUE_CASH) + self.w.faulty.receivable(self.accrued)

    def venue_cash_said(self) -> str:
        owed = self.w.faulty.receivable(self.accrued)
        moved = self.w.sim.cash - VENUE_CASH
        return f"{moved:.4f}" + (f" plus {owed:.2f} of dividends accrued and not yet paid" if owed else "")

    def _undisturbed(self, start: datetime, now: datetime, faults_from: datetime | None = None) -> bool:
        """No outage (`World.disturbed`: a kill until the engine is back, a pause, a Mac sleep, a pass the engine was
        not up for) overlaps [start, now] and the venue injected no fault from `faults_from` (or
        `start`) to now (the week's calendar outage is not a fault of the books)."""
        w = self.w
        for a, b in w.disturbed:
            if a <= now and b >= start - timedelta(minutes=1):
                return False
        lo = f"{(faults_from or start).astimezone(UTC):%Y%m%dT%H%M}"
        hi = f"{now.astimezone(UTC):%Y%m%dT%H%M}"
        return not any(lo <= m <= hi and f != "calendar_down" for m, f, _ in w.broker.log) \
            and not any(lo <= m <= hi and f == "network_down" for m, f, _ in (*w.data.log, *w.remote.log))

    def _held_back(self, now: datetime) -> bool:
        """Does the venue still hold back an account activity (a `fill_dropped` whose minutes are not over)?"""
        for m, f, what in self.w.broker.log:
            if f != "fill_dropped":
                continue
            at = datetime.strptime(m, "%Y%m%dT%H%M").replace(tzinfo=UTC)
            minutes = int(what.split(" for ")[1].split(" ")[0])
            if at + timedelta(minutes=minutes + 1) > now:
                return True
        return False

    # --- 12 (audit 2, 5.18): due sales go out in their window, and a refused one is sent again there
    def sales_side(self) -> None:
        """A sale is due in a fill session's window when the session's decision (the scenario's plan: the rule decides
        exactly that) no longer wants a name the ledger holds at the window's first pass. A pass in the window is a
        chance to sell a name when the engine ran it, the run is running and not flattening, the host's and the
        venue's clocks agree, the venue answered every call of that minute (but the positions read and refused
        sales, which 12 is about), and the name has no order the engine cannot confirm yet (it waits for it, M9
        1.11). At the window's end:

            12a  a due sale with two chances or more reached the venue in the window (one failing read endpoint
                 must not hold a due sale behind it: 5.10, #737); one the venue made in full on an earlier day,
                 its fill not booked when the window began, has nothing left to send (`sold_before`)
            12b  a sale the venue refused, with a chance after the refusal, reached it again in the window
                 (5.9, #736)
            12c  a buy the lease's fence refused because a renewal failed, with a chance after it in a minute the
                 renewals work again, was sent again in the window (5.8, #735)"""
        w, eng = self.w, self.eng
        now = w.clock()
        day = f"{now.astimezone(NY):%Y-%m-%d}"
        if day not in w.week.sessions or eng is None or self.rid is None:
            return
        close = w.close_of(day)
        start, end = close - timedelta(minutes=10), close - timedelta(minutes=3)
        if start <= now < end:
            self.window_passes.setdefault(day, []).append(now)
            if self._host_off(now):
                self.host_off_at.add(now)
            if day not in self.held_at:
                book = eng.ledger.book(self.rid)
                held = {s: q for s, q in (book.qty_by_symbol().items() if book else ()) if q > 1e-9}
                self.held_at[day] = set(held)
                # #1183: less what this window's own buys have already booked (a kill in the send minute books them
                # at the restart, before this first look): the baseline is the book the send was sized from
                self.held_qty[day] = {s: q - self.own_buys_booked.get((day, s), 0.0) for s, q in held.items()}
            blocked = self._buy_blocked(now, day)
            if blocked is not None:
                self.buy_chances.setdefault(day, []).append((now, blocked))
            made = self.made_before.setdefault(day, set())
            made |= self.sold_before(day)
            if self._chance(now):
                om = eng.daily.om if eng.daily is not None else None
                orders = list(om.orders.values()) if om is not None else []
                waiting = frozenset(r.symbol for r in orders if r.state in UNCONFIRMED and r.session == day)
                # audit 3 (#822, #831): a name whose shares an open stop still holds AT THE VENUE, a stop the engine
                # has asked to cancel (and the venue lost or delayed the request), cannot be sold: the venue refuses
                # a sale of held shares. It waits for that cancel, as for an unconfirmed order; the rest of the send
                # must go out (invariant 11). The venue's own state decides: a stop the venue has already cancelled
                # is no excuse, nor is one the engine never asked to cancel
                waiting |= frozenset(r.symbol for r in orders if r.state is St.PENDING_CANCEL and r.side == "sell"
                                     and r.purpose == "stop" and r.order_id is not None
                                     and (w.sim.orders.get(r.order_id) or {}).get("status") in WORKING)
                # #1181: the paper venue has not applied a split the ledger booked (support corrects it later): the
                # venue holds fewer shares than the ledger, so the full-position sale is held (`Difference.blocks`)
                # until support's correction; the next decision's send sells them
                waiting |= frozenset(getattr(w.faulty, "split_pending", {}) or {})
                # triage 4 (seed 2797267928): an order of ours the engine called lost (no answer to its submit) that
                # the venue did take and fill, its fill activity not come yet: the engine cannot confirm it, as an
                # unconfirmed order (M9 1.11), and a sale of the shares the venue already sold would be a wrong
                # order. It waits for the order's read (or its fill), which the late adoption books
                # soak of 21 Dec 2026 (seed 760524323): a halted stock's sale waits for the stock to trade again
                waiting |= self.halted(now)
                lost = self.lost_at_venue()
                waiting |= lost
                if lost:
                    self.lost_waits.setdefault(day, set()).update(lost)
                # audit 8, E10-1: sold at the venue on an earlier day, not booked; or booked since, in this window
                book = eng.ledger.book(self.rid)
                have = book.qty_by_symbol() if book is not None else {}
                waiting |= self.sold_before(day) | {s for s in made if have.get(s, 0.0) <= 1e-9}
                self.chances.setdefault(day, []).append((now, waiting))
            return
        if now >= end and day in self.held_at and day not in self.judged:
            self.judged.add(day)
            self._judge_sales(day, start, end)

    def lost_at_venue(self) -> frozenset:
        """Triage 4 (seed 2797267928): the stocks of our orders whose last journalled state is "rejected" as lost
        while the venue's own record has taken them (working, part filled or filled)."""
        w = self.w
        return frozenset(str(o.get("symbol")) for o in w.sim.orders.values()
                         if self.lost_reason.get(str(o.get("client_order_id") or ""), False)
                         and str(o.get("status")) in (*WORKING, "partially_filled", "filled"))

    def sold_before(self, day: str) -> frozenset:
        """Audit 8, E10-1 (QA on #2107): the stocks of which our own sales of EARLIER sessions have, by the venue's
        record, sold every share the ledger still holds, with those fills not booked (the order's lookup and its fill
        activity are down). That sale did reach the venue, on its own day: there is nothing left to sell, and the
        engine is right not to send it again. A sale that filled in part, or not at all, is still due and is judged."""
        w, om = self.w, self.eng.daily.om if self.eng.daily is not None else None
        book = self.eng.ledger.book(self.rid)
        if om is None or book is None:
            return frozenset()
        gone: dict[str, float] = {}
        for o in w.sim.orders.values():
            r = om.orders.get(str(o.get("client_order_id") or ""))
            if r is not None and r.side == "sell" and r.session and r.session < day:
                gone[r.symbol] = gone.get(r.symbol, 0.0) + float(o.get("filled_qty") or 0.0) - r.booked
        return frozenset(s for s, q in book.qty_by_symbol().items() if q > 1e-9 and gone.get(s, 0.0) >= q - 1e-9)

    def _chance(self, now: datetime) -> bool:
        w, eng = self.w, self.eng
        if w.flatten_sent or eng.run is None or eng.run.get("status") != "running":
            return False
        if w.broker._skew is not None and w.broker.armed:
            return False
        if self._host_off(now):
            return False  # audit 6 T-3 (#1684), soak 21 Dec: the Mac's clock is off or its journal's disk fails
        if self._net_down(now):
            return False  # final tests audit, finding 5: no call of the minute had an answer, made or not
        minute = f"{now.astimezone(UTC):%Y%m%dT%H%M}"
        # a minute in which the venue answered nothing but what 12 is about (the positions read down, a refused sale)
        return all(m != minute or f in SALE_NEUTRAL or (f == "endpoint_down" and what.split(" ")[0] == "positions")
                   or (what.endswith(" kept") and f in (*CANCEL_FAULTS, "endpoint_down"))  # T-5: a kept cancel
                   for m, f, what in w.broker.log)  # holds its own stock only; a kept read holds no sale (#737)

    def _host_off(self, now: datetime) -> bool:
        """Audit 6, T-3 (#1684), soak of 21 Dec 2026 (seeds 282637701, 282837713): a drawn host event that stops every
        order of the minute, by design. The Mac's clock is off (`clock_back`): the engine sends nothing while its
        clock and the venue's disagree (M9 1.10; invariant 11 excuses it the same way). The journal's disk fails
        (`journal_fail`): no order goes out before its intent is journalled (write-ahead), so the pass fails.
        M38 Q1 (#1916): the loop itself fails (`loop_error`), before its tick."""
        w = self.w
        return w.host_clock() != now or any(a <= now < b for a, b in w.journal_fails) or any(
            f[0] == "loop_error" and f[1] <= now < f[2] for f in w.s.host)

    def fell(self) -> set[str]:
        """M38 Q1 (#1916): in a world whose scenario moves prices (`Scenario.moves`), the stocks an unfilled buy is not
        carried for, by the rule's own "not buyable" (#363, `engine/daily.carry_targets`): on some evening from the
        first moved session on, the close is below its 100-day average or one of the last 90 days moved more than 15%.
        This check's own arithmetic on the world's bars. A stock never moved is never in here: in a world without
        moves an unfilled buy must still be carried."""
        data, days = self.w.daily_all, [m[1] for m in self.w.s.moves if m[0] != "SPY"]
        out: set[str] = set()
        if not days:
            return out
        for day in self.w.week.sessions:
            if day < min(days):
                continue
            k = data.index_of(date.fromisoformat(day))
            for sym in {m[0] for m in self.w.s.moves if m[1] <= day} - {"SPY"}:
                j = data.symbols.index(sym)
                c = data.sig_c[k - 99:k + 1, j]
                with np.errstate(invalid="ignore", divide="ignore"):
                    if c[-1] < c.mean() or np.nanmax(np.abs(c[-90:] / data.sig_c[k - 90:k, j] - 1)) > 0.15:
                        out.add(sym)
        return out

    def halted(self, now: datetime) -> frozenset:
        """Audit 6, T-3 (#1684), soak of 21 Dec 2026 (seed 760524323): the stocks halted in this minute. No order of a
        halted stock trades (the venue rests it, `DstVenue._work`), and the engine, reading the halt feed, holds it.
        Soak of 22 Dec 2026 (seed 516450405): a halt is the company's, so it covers the ticker a rename or a stock
        merger gave it too (the venue trades the new ticker on the same bars, and the halt took those bars away)."""
        return self._with_new_tickers({sym for sym, a, b in self.w.halts if a <= now < b})

    def _with_new_tickers(self, syms: set[str]) -> frozenset:
        out, more = set(syms), True
        while more:
            more = False
            for a in getattr(self.w.broker, "actions", ()):
                new = a.get("new_symbol")
                if a.get("kind") in ("symbol_change", "stock_merger") and a.get("symbol") in out and new \
                        and str(new) not in out:
                    out.add(str(new))
                    more = True
        return frozenset(out)

    def _net_down(self, now: datetime) -> bool:
        """Final tests audit, finding 5: is the host's network down in this minute (its drawn spell)?"""
        b = self.w.faulty
        return b.armed and faulty.network_down(b.dice, b.profile, now)

    def _down(self, now: datetime) -> set[str]:
        """The venue's read endpoints that are down in this minute: in a drawn spell (whether the engine called them
        or not: a spell lasts DOWN_MINUTES), or kept down by the liveness mode."""
        from kaibot.broker.faulty import _spell

        b = self.w.faulty
        out = {b.down} if b.keeping and b.down else set()
        if b.armed:
            out |= {c for c in DOWN_ENDPOINTS
                    if _spell(b.dice, b.profile.endpoint_down, "endpoint_down", c, now, DOWN_MINUTES)}
        return out

    def _buy_blocked(self, now: datetime, day: str) -> frozenset | None:
        """Invariant 12d (audit 3, T-5): is this pass a chance to send a due buy, and of which stocks not? None: no
        chance at all (the engine did not run it, the run is not running or is flattening, the clocks disagree,
        trading does not allow a buy, the lease's renewal failed this minute, or the venue failed a call of this
        minute other than the positions read, a refused sale or a lost or late cancel). Else the stocks that could not
        be bought: an order of the session nobody has confirmed, a stop of the engine still working at the venue
        (it holds the buy, #822), a lost or late cancel of that stock's order this minute, a market-data fault on it
        this minute or a block of the minute-bar checks on it (#473, by design for the rest of the day), or shares
        the venue holds that the ledger has not booked (the double-buy guard, #507)."""
        from kaibot.engine.state import allows

        w, eng = self.w, self.eng
        if w.flatten_sent or eng.run is None or eng.run.get("status") != "running":
            return None
        if w.killed_at_start:
            # M38 Q1 (#1916): the pass whose clean tick clears the kill switch ran its send under it (`on_tick_ok`
            # comes after the tick), so it had no chance to buy; the state read below is already the cleared one
            return None
        if w.broker._skew is not None and w.broker.armed:
            return None
        with contextlib.suppress(Exception):
            if eng.daily is not None and eng.daily.account.book_ended():
                return None
        try:
            if not allows(eng.trading_state().state, "submit", "buy"):
                return None
        except Exception:
            return None
        minute = f"{now.astimezone(UTC):%Y%m%dT%H%M}"
        if any(m == minute for m, f, _ in w.remote.log if f == "lease_renew_fail") or self._net_down(now):
            return None
        if self._host_off(now):
            return None  # soak 21 Dec 2026: the Mac's clock is off or its journal fails (`_host_off`)
        if self._down(now) - set(BUYS_WITHOUT):
            return None  # a read a buy needs is down this minute, called or not (its spell, or the kept one)
        out: set[str] = set(self.halted(now))  # soak 21 Dec 2026: a halted stock is not bought
        for m, f, what in w.broker.log:
            if m != minute or f in SALE_NEUTRAL or (f == "endpoint_down" and what.split(" ")[0] in BUYS_WITHOUT):
                continue
            if f in CANCEL_FAULTS:
                out.add(str((w.sim.orders.get(what.split(" ")[0]) or {}).get("symbol")))
                continue
            return None
        out |= {s for m, _f, s in w.data.log if m == minute}
        with contextlib.suppress(Exception):  # the minute-bar checks' block (M12 3.11, KAIBOT_DATA_CHECKS_BLOCK on):
            out |= {s for s in STOCKS if eng.market.data_block(s)}  # it holds a stock's buy by design (read only)
        om = eng.daily.om if eng.daily is not None else None
        orders = list(om.orders.values()) if om is not None else []
        out |= {r.symbol for r in orders if r.state in UNCONFIRMED and r.session == day}
        out |= {str(o.get("symbol")) for o in w.sim.orders.values() if o["status"] in WORKING
                and str(o.get("client_order_id") or "").startswith("kb") and o.get("type") != "market"}
        book = eng.ledger.book(self.rid)
        mine = book.qty_by_symbol() if book else {}
        out |= {s for s, p in w.sim.pos.items() if float(p.get("qty") or 0.0) > float(mine.get(s, 0.0)) + 1e-9}
        if om is not None:
            out |= {s for s in w.stocks if om.unbooked(s) > 1e-9}
        # #868 follow-up: the paper venue has not applied a split of the stock yet (support corrects it later): the
        # engine caps its sale at the venue's count and buys none of it, by design
        out |= set(getattr(w.faulty, "split_pending", {}) or {})
        return frozenset(out)

    def _judge_sales(self, day: str, start: datetime, end: datetime) -> None:
        w = self.w
        want = w.s.plan.get(day)
        sold = [(s, t) for s, t in self.sold.get(day, []) if start <= t < end + timedelta(minutes=3)]
        chances = self.chances.get(day, [])
        if want is not None and day in self.decided:
            for sym in sorted(self.held_at[day] - set(want)):
                n = sum(sym not in waiting for _, waiting in chances)
                if n >= 2 and not any(s == sym for s, _ in sold):
                    w.bad(f"invariant 12a: the due sale of {sym} on {day} did not reach the venue in its window, with "
                          f"{n} passes that could have sent it")
        for m, fault, what in w.broker.log:
            if fault not in ("sale_refused", "submit_refused"):
                continue
            coid = what.split(" ")[0]
            parts = coid.split("-")
            if len(parts) < 4 or parts[-3] != day.replace("-", "") or parts[-2] not in MARKET_PURPOSES:
                continue
            at = datetime.strptime(m, "%Y%m%dT%H%M").replace(tzinfo=UTC)
            sym = parts[-4]
            # audit 6, T-3 (#1684): a carried BUY has the purpose "carry" too: judged by its side, not its purpose
            if parts[-2] == "buy" or self._side_of(coid) == "buy" or not start <= at < end:
                continue
            later = [t for t, waiting in chances if t >= at + timedelta(minutes=1) and sym not in waiting]
            again = [t for s, t in sold if s == sym and t >= at + timedelta(minutes=1)]
            if later and not again:
                w.bad(f"invariant 12b: the sale {coid} the venue refused at {at.astimezone(NY):%H:%M} was not sent "
                      f"again on {day}, with {len(later)} passes of the window left")
        # 12d (audit 3, T-5): a buy the journalled send wants (more shares than the ledger held at the window's first
        # pass), with two chances or more for that stock and no `md_withheld` for it, reached the venue in the window
        stopped = self._failsafe_sold_since_decision(day, end)
        for sym, target in sorted(self.send_targets.get(day, {}).items()):
            if target <= self.held_qty.get(day, {}).get(sym, 0.0) + 1e-9 or (day, sym) in self.withheld:
                continue
            if sym in stopped:  # #822 class 4: a name a fail-safe sold is not bought back before the next decision
                continue
            if (day, sym) in self.lost_buys:  # #944: a buy called lost after no answer is not sent again (rule)
                continue
            n = sum(sym not in blocked for _, blocked in self.buy_chances.get(day, []))
            fenced = any(c.split("-")[-4] == sym for c, t in self.fenced if start <= t < end and len(c.split("-")) >= 4)
            if n >= 2 and not fenced and not any(s == sym and start <= t < end + timedelta(minutes=3)
                                                 for s, t in self.bought.get(day, [])):
                w.bad(f"invariant 12d: the due buy of {sym} on {day} ({target} shares, "
                      f"{self.held_qty.get(day, {}).get(sym, 0.0):g} held) did not reach the venue in its window, "
                      f"with {n} passes that could have sent it")
        self._judge_buy_sizes(day)
        renew_down = {m for m, f, _ in w.remote.log if f == "lease_renew_fail"}
        for coid, at in self.fenced:
            parts = coid.split("-")
            if len(parts) < 4 or parts[-3] != day.replace("-", "") or not start <= at < end:
                continue
            sym = parts[-4]
            later = [t for t, waiting in chances if t >= at + timedelta(minutes=1) and sym not in waiting
                     and f"{t.astimezone(UTC):%Y%m%dT%H%M}" not in renew_down]
            again = [t for s, side, t in self.intent_at if s == sym and side == "buy" and at < t < end]
            if later and not again:
                w.bad(f"invariant 12c: the buy {coid} the lease's fence refused at {at.astimezone(NY):%H:%M} (a failed "
                      f"renewal) was not sent again on {day}, with {len(later)} passes of the window left")

    def _judge_buy_sizes(self, day: str) -> None:
        """12d's quantity (final tests audit, finding 3): the buys of `day`'s window for a stock one sleeve's send wants
        more of never total more shares than that send's target less the shares the ledger held at the window's
        first pass. An order the venue ended counts with what it filled; a working or filled one with its quantity.
        A stock two sleeves send on the same day is left to invariant 5 (the ledger's shares are summed)."""
        w = self.w
        sleeves = self.send_sleeves.get(day, {})
        stamp = day.replace("-", "")
        for (_strategy, sym), target in sorted(sleeves.items()):
            if sum(1 for k in sleeves if k[1] == sym) > 1:
                continue
            held = self.held_qty.get(day, {}).get(sym, 0.0)
            due = target - held
            if due <= 1e-9:
                continue
            sent = 0.0
            for o in w.sim.orders.values():
                coid = str(o.get("client_order_id") or "")
                parts = coid.split("-")
                if not coid.startswith("kb") or o.get("side") != "buy" or len(parts) < 4 or parts[-4] != sym \
                        or parts[-3] != stamp or parts[-2] not in MARKET_PURPOSES:
                    continue
                sent += float(o["qty"]) if o["status"] in WORKING or o["status"] == "filled" \
                    else float(o.get("filled_qty") or 0.0)
            if sent > due + 1e-6:
                w.bad(f"invariant 12d: the due buy of {sym} on {day} is {due:g} shares ({target} wanted, {held:g} "
                      f"held), the venue was sent buys of {sent:g}", {("buy_size", day, sym)})

    def end_shares(self, mine: dict, wanted: tuple, excused: set[str], failsafe_sold: frozenset[str] = frozenset(),
                   venue: dict | None = None) -> None:
        """Final tests audit, finding 3: the end state in shares, not only names. Each held name the latest decision
        wants holds what the latest journalled send targets of its sleeves add up to (split-adjusted, `split`), when
        every sleeve's target is of its latest decision's send or later (a name a decision's send leaves out keeps
        the shares it has, by the pre-registered rule outside resize weeks).
        Fewer shares are excused only where the engine said why: a buy withheld (`md_withheld`) or called lost after
        no answer (`lost_buys`) since that send, or where a fail-safe (the watchdog's close, a `kbdm-`/`kbwd-` stop)
        sold some of the name since the latest decision (`failsafe_sold`: by the pre-registered rule it is not bought
        back before the next decision; a stop that sold part of the position leaves the rest held).
        A ledger count that is not the venue's (`venue`) is the share defect 7b and quiescence report: the end
        state's count off by it is that defect seen again (T-17), not a new one."""
        w = self.w
        for sym in sorted(set(wanted) & set(mine)):
            # a sleeve whose latest decision's send left the name out keeps what it holds (not a resize week)
            keys = [k for k in self.sleeve_targets if k[1] == sym
                    and self.target_session[k] >= self.decided_send.get(k[0], "")]
            if sym in excused or not keys or len(keys) < len([k for k in self.sleeve_targets if k[1] == sym]):
                continue
            want = sum(self.sleeve_targets[k] for k in keys)
            have = float(mine[sym])
            if abs(have - want) <= 1e-6:
                continue
            since = min(self.target_session[k] for k in keys)
            if have < want and any(s >= since and x == sym for s, x in self.withheld | self.lost_buys):
                continue
            if have < want and (sym in failsafe_sold or sym in self.fell()):
                continue
            # T-13 ruling (#1219): a part-filled plan is not carried after a split of the name booked after its latest
            # send target (its shares are on the old basis) until a later decision's send names it again
            if have < want and any(ex > since for ex in self.split_ex.get(sym, ())):
                continue
            # more shares than the target with no buy of the name since it was journalled: not a buy of the excess (a
            # decision taken while an earlier fill was not booked yet, its buy held back by the double-buy guard,
            # #507; the rule keeps a held name's shares outside resize weeks)
            # (#1215: not a resize: a resize down must sell the excess, whatever was bought before it)
            if have > want and not any(x == sym and side == "buy" and f"{t.astimezone(NY):%Y-%m-%d}" >= since
                                       for x, side, t in self.intent_at) \
                    and not any(self.sleeve_purpose.get(k) == "resize" for k in keys):
                continue
            off = share_defects({sym: have}, {sym: (venue or {}).get(sym, have)}) if venue is not None else set()
            w.bad(f"at the end the book holds {have:g} shares of {sym}; the latest journalled targets want {want}",
                  off or {("end_shares", sym)})

    def _failsafe_sold_since_decision(self, day: str, until: datetime) -> set[str]:
        """12d's side of #822 class 4 (`failsafe_sold`): the names a fail-safe sold at the venue (the watchdog's
        close, a `kbdm-`/`kbwd-` stop) from the fill session of the decision in force on `day` up to `until`."""
        w = self.w
        last = None
        for s in w.week.sessions:
            if s <= day and w.s.plan[s] is not None and s in w.decidable:
                last = s
        if last is None:
            return set()
        out = set()
        for f in w.sim.fills:
            coid = str((w.sim.orders.get(f["order_id"]) or {}).get("client_order_id") or "")
            if f["side"] != "sell" or (coid and not coid.startswith(("kbdm-", "kbwd-"))):
                continue
            t = datetime.fromisoformat(str(f["transaction_time"]))
            if f"{t.astimezone(NY):%Y-%m-%d}" >= last and t < until:
                out.add(str(f["symbol"]))
        return out

    # --- 11 (audit 2, 5.16): a decided send goes out in its fill session's own window
    def window_side(self) -> None:
        """A pass that ran without an error and without an injected fault inside the fill session's real send window
        (the venue's close minus 10 to minus 3 minutes: 12:50-12:57 ET on a 13:00 close), with the session's
        decision journalled: the send of that decision is journalled by the end of the pass. A send the engine puts
        in another window (the regular 15:50 on an early close, #733) is missed at the venue's close and only goes
        out late, a session later.
        Not checked once the owner pressed "Flatten and stop" or the book ended, nor while the venue's clock is
        skewed (no order goes out then, M9 1.10)."""
        w = self.w
        now = w.clock()
        day = f"{now.astimezone(NY):%Y-%m-%d}"
        if day not in w.week.sessions or day not in self.decided or day in self.sends or w.flatten_sent:
            return
        close = w.close_of(day)
        if not (close - timedelta(minutes=10) <= now < close - timedelta(minutes=3)):
            return
        if self.eng is None or self.eng.run is None or self.eng.run.get("status") != "running":
            return
        if w.broker._skew is not None and w.broker.armed:
            return  # the host's clock and the venue's disagree: no order is sent (M9 1.10), the send waits
        if w.host_clock() != now:
            return  # audit 6, T-3 (#1684, seed 179): the Mac's own clock is off (`clock_back`): the same, by the host
        with contextlib.suppress(Exception):
            if self.eng.daily is not None and self.eng.daily.account.book_ended():
                return
        self.sends.add(day)  # said once per session (the trace has the pass)
        c = close.astimezone(NY)
        w.bad(f"invariant 11: the decision for {day} was not sent in its window ({c - timedelta(minutes=10):%H:%M}-"
              f"{c - timedelta(minutes=3):%H:%M} ET; the session closes at {c:%H:%M}) although a pass ran there "
              "without an error")

    def after_kill(self) -> None:
        self.venue_side()

    def venue_side(self) -> None:
        """3, 4, 5, 6 on the venue's own books (the truth the engine cannot see all of)."""
        w, sim = self.w, self.w.sim
        alive: dict[str, int] = {}
        buying: dict[str, float] = {}
        for oid, o in sim.orders.items():
            done = float(o.get("filled_qty") or 0.0)
            if done < self.cum.get(oid, 0.0) - 1e-9:
                w.bad(f"venue order {oid}: filled quantity fell from {self.cum[oid]:g} to {done:g}")
            self.cum[oid] = done
            coid = str(o.get("client_order_id") or "")
            if o["status"] in WORKING and coid.startswith("kb") and o.get("type") == "market":
                base = coid.rsplit("-", 1)[0]
                alive[base] = alive.get(base, 0) + 1
                if o["side"] == "buy":
                    buying[o["symbol"]] = buying.get(o["symbol"], 0.0) + float(o["qty"]) - done
        for base, n in alive.items():
            if n > 1:
                w.bad(f"{n} working venue orders for one decision ({base})")
        for s in w.stocks:
            have = float((sim.pos.get(s) or {}).get("qty") or 0.0)
            if have < -1e-9:
                w.bad(f"the venue holds a short position in {s}: {have:g}")
            # finding 3: a working buy is judged by the latest target (a sale due after a resize down is not a buy
            # beyond it: the shares wait for it); shares held alone, as before, by the largest. Audit v1 #1: a fraction
            # of a share comes only from a split the venue kept it at (no buy is fractional); the engine sells it, so
            # it is not a buy beyond the target
            pend = (getattr(w.faulty, "split_pending", {}) or {}).get(s)
            if pend is not None:  # #1179/#1181: the paper venue's count waits for support: judged as the split's count
                have = have * float(pend[0])
            whole = math.floor(have + 1e-9)
            if buying.get(s, 0.0) > 1e-9 and whole + buying[s] > self.targets.get(s, 0) + 1e-9:
                w.bad(f"a buy beyond the target in {s}: {have:g} held and {buying[s]:g} working, the latest "
                      f"journalled target is {self.targets.get(s, 0)}")
            elif whole > self.max_targets.get(s, 0) + 1e-9:
                w.bad(f"a buy beyond the target in {s}: {have:g} held, the largest journalled target is "
                      f"{self.max_targets.get(s, 0)}")
        if sim.cash is not None and sim.cash < -0.005:
            w.bad(f"the venue's cash is negative: {sim.cash:.2f}")

    def ledger_side(self) -> None:
        """1, 2, 6: the engine's ledger against the fold of its own journalled fills, and against the venue."""
        w, eng = self.w, self.eng
        if eng is None or self.rid is None:
            return
        book = eng.ledger.book(self.rid)
        if book is None:
            return
        if abs(book.cash - (book.amount + self.fills_cash)) > 0.005:
            w.bad(f"the ledger's cash {book.cash:.4f} is not the run's amount plus its journalled fills "
                  f"{book.amount + self.fills_cash:.4f}")
        mine = {s: q for s, q in book.qty_by_symbol().items() if abs(q) > 1e-9}
        want = {s: q for s, q in self.fills_qty.items() if abs(q) > 1e-9}
        for k, sl in book.sleeves.items():  # R17-ENGINE-1: the order policy refuses such a count ("whole shares only")
            if sl.qty != round(sl.qty) and abs(sl.qty - round(sl.qty)) <= 1e-9:
                w.bad(f"the ledger holds {sl.qty!r} shares of {k}: a float beside a whole number")
        if not same_shares(mine, want):
            w.bad(f"the ledger's shares {mine} are not the fold of its journalled fills {want}")
        if book.cash < -0.005:
            w.bad(f"the ledger's cash is negative: {book.cash:.2f}")
        for s, q in mine.items():
            if q < -1e-9:
                w.bad(f"the ledger holds a short position in {s}: {q:g}")
        ghost = self.booked - {str(f["id"]) for f in w.sim.fills}
        if ghost:
            w.bad(f"booked executions the venue does not have: {sorted(ghost)}")

    # --- 7 and the liveness check
    def end_state_differs(self, held: tuple, wanted: tuple, flat: set[str]) -> None:
        """The book does not hold the latest decision's names: a violation, unless the difference is exactly names a
        fail-safe sold since that decision and the venue holds none of (audit 3, #822: `failsafe_sold`)."""
        w = self.w
        if held == tuple(sorted(s for s in wanted if s not in flat)):
            return
        # audit 6, T-3 (#1684): a buy the venue REFUSED (403) is not sent again that session, nor carried
        # (live_daily.send: "the venue said no to a BUY"); the rule's next decision may ask again. A name of `wanted`
        # whose buy the venue refused may therefore be missing, by design; the rest must still match
        refused = self.refused_buys() | self.fell()  # (M38 Q1: nor one of a stock that fell, by the rule)
        if refused and set(held) - refused == {s for s in wanted if s not in flat} - refused:
            return
        w.bad(f"at the end the book holds {held}; the latest decision wanted {tuple(sorted(wanted))}"
              + (" (the owner flattened)" if w.s.flatten is not None else "")
              + (f" (sold by a fail-safe, not bought back: {sorted(flat)})" if flat else ""))

    def held_by_action(self, kept: set[str]) -> list[str]:
        """Audit 6, T-3 (#1684): the new tickers of the latest decision's names that a ticker change or a stock merger
        replaced on or after that decision's fill session: no decision has judged them yet, so the book keeps them."""
        w = self.w
        last = None
        for day in w.week.sessions:
            if w.s.plan[day] is not None and day in w.decidable:
                last = day
        names = set(w.s.wanted(w.decidable))

        def listed(a: dict) -> bool:
            """Soak of 21 Dec 2026 (seeds 282937778, 966654722): the engine sells the new ticker at the first send
            after the action, a decision's or a carry's (`not_in_daily_view`). A ticker a journalled send on or after
            the action lists is to be sold (12a and the end state judge that sale); only one no send has listed is
            kept by design."""
            return any(str(a["new_symbol"]) in t for d, t in self.send_targets.items() if d >= str(a.get("on")))

        return sorted({str(a["new_symbol"]) for a in w.broker.actions
                       if a.get("kind") in ("symbol_change", "stock_merger") and a.get("symbol") in names
                       and a.get("new_symbol") and str(a["new_symbol"]) not in kept
                       and (last is None or str(a.get("on")) >= last) and not listed(a)})

    def halted_through(self, start: datetime, until: datetime) -> set[str]:
        """Soak of 21 Dec 2026 (seeds 282837662, 760424639): the stocks one halt covers from `start` to `until`: no
        minute between them in which an order of the stock could trade."""
        return set(self._with_new_tickers({sym for sym, a, b in self.w.halts if a <= start and b >= until}))

    def disk_failed_through(self, start: datetime, until: datetime) -> bool:
        """Soak of 28 Dec 2026 (seed 913389801): did the journal's disk fail (`journal_fail`) in every minute from
        `start` to `until`? No order goes out before its intent is journalled (write-ahead), so a "Flatten and stop"
        pressed at `start` had no pass that could sell by the close, and sells at the next open. One failure must
        cover the whole span: a minute with a working disk is a chance to sell, and is judged."""
        return any(a <= start and b >= until for a, b in self.w.journal_fails)

    def stuck_at_end(self, names, buys=frozenset()) -> set[str]:
        """Soak of 21 Dec 2026 (seeds 114316854, 760624355, 282737818): the names the last session's send window could
        not trade: fewer than two of its passes had neither a drawn host event (the Mac's clock off, the journal's
        disk failing: `_host_off`) nor a halt of the name. The run ends that evening, so such a name keeps the state
        it had before that window; 12a and 12d judged every window it did have. Nothing else is excused."""
        day = self.w.s.heal_day
        passes = [t for t in self.window_passes.get(day, []) if t not in self.host_off_at]
        out = {s for s in names if sum(1 for t in passes if s not in self.halted(t)) < 2}
        if len(passes) < len(self.window_passes.get(day, [])) and buys:
            # soak of 21 Dec 2026 (run 50838854175, seed 349854283): a drawn host event in the last window also fails
            # the passes it hits (three journal failures set the engine's error halt, which holds buys for five clean
            # passes, by design). A buy the checker's own 12d then saw fewer than two chances for had no send chance
            # left either; only a host event of that window, and only a buy (a sale is never held by that halt)
            out |= {s for s in buys if sum(s not in blocked for _, blocked in self.buy_chances.get(day, [])) < 2}
        return out

    def _side_of(self, coid: str) -> str | None:
        """The side of one of the engine's orders by its client order id (the order manager's record), or None."""
        om = getattr(getattr(self.eng, "daily", None), "om", None)
        r = om.orders.get(coid) if om is not None else None
        return r.side if r is not None else None

    def refused_buys(self) -> set[str]:
        """Audit 6, T-3 (#1684): the stocks whose buy (or carried buy) the venue refused (`submit_refused`)."""
        out = set()
        for _m, fault, what in self.w.broker.log:
            coid = what.split(" ")[0]
            if fault == "submit_refused" and self._side_of(coid) == "buy":
                out.add(coid.split("-")[-4])
        return out

    def failsafe_sold(self, wanted) -> dict[str, datetime]:
        """Audit 3 (#822): the names of `wanted` that a fail-safe sold at the venue on or after the latest
        decision's fill session: a sale with no client order id (the watchdog's
        `close_position`) or under a fail-safe stop's id (`kbdm-`, `kbwd-`). Name -> the time of its last such fill.
        Never the engine's own sales (`kb<run>-`)."""
        w = self.w
        last = None
        for day in w.week.sessions:
            if w.s.plan[day] is not None and day in w.decidable:
                last = day
        if last is None or w.s.flatten is not None:
            return {}
        out: dict[str, datetime] = {}
        for f in w.sim.fills:
            o = w.sim.orders.get(f["order_id"]) or {}
            coid = str(o.get("client_order_id") or "")
            if f["side"] != "sell" or f["symbol"] not in wanted:
                continue
            if coid and not coid.startswith(("kbdm-", "kbwd-")):
                continue
            t = datetime.fromisoformat(str(f["transaction_time"]))
            if f"{t.astimezone(NY):%Y-%m-%d}" >= last:
                out[f["symbol"]] = max(t, out.get(f["symbol"], t))
        return out

    def at_quiescence(self) -> None:
        w, eng, sim = self.w, self.eng, self.w.sim
        if eng is None:
            w.bad("the engine is not running at the end")
            return
        self.after_pass()
        if self.rid is None:
            w.bad("no paper run was ever started")
            return
        book = eng.ledger.book(self.rid)
        mine = {s: q for s, q in book.qty_by_symbol().items() if abs(q) > 1e-9}
        theirs = {s: float(p["qty"]) for s, p in sim.pos.items()}
        if not same_shares(mine, theirs):
            w.bad(f"at quiescence the ledger's shares {mine} are not the venue's {theirs}", share_defects(mine, theirs))
        if abs((book.cash - book.amount) - self.venue_cash_moved()) > 0.005:
            w.bad(f"at quiescence the ledger's cash moved {book.cash - book.amount:.4f}, the venue's "
                  f"{self.venue_cash_said()}")
        executed = {str(f["id"]) for f in sim.fills
                    if str((sim.orders.get(f["order_id"]) or {}).get("client_order_id") or "").startswith("kb")}
        if executed - self.booked:
            w.bad(f"at quiescence {len(executed - self.booked)} executions are not booked: "
                  f"{sorted(executed - self.booked)[:4]}", {("unbooked", x) for x in executed - self.booked})
        om = eng.daily.om if eng.daily is not None else None
        for r in (om.orders.values() if om is not None else ()):
            if r.state in UNCONFIRMED or r.state in (St.PENDING_CANCEL, St.PENDING_REPLACE):
                w.bad(f"at quiescence {r.coid} is still {r.state}")
        for o in sim.orders.values():
            if o["status"] in WORKING and str(o.get("client_order_id") or "").startswith("kb") \
                    and o.get("type") == "market":
                w.bad(f"at quiescence the venue still works {o['client_order_id']}")
        rec = eng.recon.check("dst")
        if rec.diffs:
            # the engine's own reading of a share count already reported is the same defect (audit 3 T-17, #868)
            diffs = rec.summary()["diffs"]
            same = {("shares", d["symbol"], round(float(d.get("ledger") or 0.0), 6),
                     round(float(d.get("broker") or 0.0), 6)) if d.get("kind") == "quantity" else ("recon", repr(d))
                    for d in diffs}
            w.bad(f"at quiescence the engine's reconciliation finds differences: {diffs}", same)
        w.rep.pump()
        if w.rep.pending():
            w.bad(f"at quiescence {w.rep.pending()} rows have not reached the replica ({w.rep.last_error})")
        for table in sorted(ID_TABLES | JSEQ_TABLES):
            local = eng.store.tables.get(table, [])
            remote = [r for r in w.replica.tables.get(table, [])  # the watchdog's own rows have no jseq
                      if table in ID_TABLES or r.get("jseq") is not None]
            if len(remote) != len(local):
                w.bad(f"at quiescence the replica's table {table} has {len(remote)} rows, the journal's "
                      f"{len(local)}")
            elif table in ID_TABLES:
                a = sorted(json.dumps(canon(r), sort_keys=True, default=str) for r in local)
                b = sorted(json.dumps({k: v for k, v in canon(r).items() if k != "jseq"}, sort_keys=True,
                                      default=str) for r in remote)
                if a != b:
                    w.bad(f"at quiescence the replica's table {table} differs from the journal's")
        self.official_closes(book)
        # audit 3 (#822, seed 796779455): a name a fail-safe sold at the venue since the latest decision (the
        # watchdog's close, an emergency stop) "is not bought back before the next decision" (trend_momentum
        # pre-registration, Amendment 11 item 2 and Amendment 13 item 3): the book must not hold it then, and the
        # engine must not have bought it again after that sale. Only a name the venue then holds none of is excused
        stopped = self.failsafe_sold((*w.s.wanted(w.decidable), *self.held_by_action(set())))
        for sym, at in sorted(stopped.items()):
            again = [t for s, side, t in self.intent_at if s == sym and side == "buy" and t > at]
            if again:
                w.bad(f"{sym}, sold by a fail-safe at {at.astimezone(NY):%m-%d %H:%M}, was bought again at "
                      f"{again[0].astimezone(NY):%m-%d %H:%M} before the next decision")
        flat = {s for s in stopped if float((w.sim.positions().get(s) or {}).get("qty") or 0) <= 1e-9}
        # audit 3, T-5: a stock whose cancels the liveness mode kept losing through the last window may still be held
        # behind its stop; it alone is excused from the end state (12a and 12d held every other stock to its window)
        kept = {str((sim.orders.get(what.split(" ")[0]) or {}).get("symbol")) for _, f, what in w.broker.log
                if f in CANCEL_FAULTS and what.endswith(" kept")}
        # #822 (seed 797355336): the new shares of a spin-off booked after the last session's close are sold at the
        # next session's closing auction (#780), which is outside the run: no window of the run could sell them
        late_spun = {c for cs in self.spun_after_close(w.week.sessions[-1]).values() for c in cs}
        held = tuple(s for s in sorted(mine) if s not in kept and s not in late_spun)
        # and with a kept read a buy waits for (BUYS_WITHOUT), the last window's buys wait by design: the book must
        # then hold nothing the latest decision dropped (its sales went out), and may lack what it would buy
        no_buys = any(f == "endpoint_down" and what.endswith(" kept") and what.split(" ")[0] not in BUYS_WITHOUT
                      for _, f, what in w.broker.log)
        # triage 4 (seed 2797267928): the kept read is the order read, and through the last window an order of ours
        # the engine called lost had been taken by the venue: the engine can resolve it only by that read (its fill
        # activity late), and the books differ until then, which holds buys by design (fail closed). As for a kept
        # read a buy waits for: the book must hold nothing the decision dropped, and may lack what it would buy
        no_buys = no_buys or (bool(self.lost_waits.get(w.s.heal_day))
                              and any(f == "endpoint_down" and what == "order kept" for _, f, what in w.broker.log))
        # soak of 24 Dec 2026 (seed 16091797): the evening before the last session is held until the owner's word, which
        # comes after the last send: a buy that session would carry waits by design (fail closed), as above
        no_buys = no_buys or (w.nights is not None and w.nights.unread_through(w.week.sessions[-1]))
        # audit 2, 5.20: a cash merger took a name off the market: no decision can hold it any more; audit 3, E-2:
        # nor a ticker the company no longer uses (the venue refuses its buy; the daily store still has its column)
        wanted = tuple(s for s in w.s.wanted(w.decidable) if s not in w.broker.merged and s not in w.broker.renamed
                       and s not in kept)
        # audit 6, T-3 (#1684, seed 195): a ticker change or a stock merger of a wanted name AFTER the latest
        # decision leaves the new ticker held by design: the next decision sells it (`not_in_daily_view`); with no
        # decision since, the book holds it at the end
        wanted = (*wanted, *(n for n in self.held_by_action(kept) if n not in wanted))
        if no_buys:
            wanted = tuple(s for s in wanted if s in held)
            if w.s.flatten is not None or len(self.chances.get(w.s.heal_day, [])) < 2:
                # a kept read the engine cannot start without (the start-up reconciliation reads the positions), or
                # one a flatten waits for: no last window to judge; 12a and 12d judged every window it did have
                w.say("the end state is not judged: a kept read held the last session's engine or flatten")
                return
        if w.s.book and w.s.flatten is None and wanted:
            # #862: the big book's cash binds, so the ranked fill buys the best-ranked names until the room runs out
            # (their sizes are invariant 15's): the book holds no name the latest decision dropped, and its best
            wanted = tuple(s for s in wanted if s in held) or wanted[:1]
        stuck = self.stuck_at_end({*held, *wanted}, set(wanted) - set(held)) if w.s.flatten is None else \
            self.halted_through(w.s.flatten, w.close_of(w.week.sessions[-1])) & set(held)
        no_disk = w.s.flatten is not None and self.disk_failed_through(w.s.flatten, w.close_of(w.week.sessions[-1]))
        if no_disk:
            stuck = set(held)  # soak of 28 Dec 2026: the flatten had no pass that could send a sale
        if stuck:
            w.say(f"the end state of {sorted(stuck)} is not judged: the last window could not trade them")
            held, wanted = tuple(s for s in held if s not in stuck), tuple(s for s in wanted if s not in stuck)
        if held != tuple(sorted(wanted)):
            self.end_state_differs(held, wanted, flat)
        if w.s.flatten is None and not w.s.book and not no_buys:  # (the big book's sizes are invariant 15's)
            theirs = {s: float((p or {}).get("qty") or 0.0) for s, p in w.sim.positions().items()}
            self.end_shares(mine, wanted, flat | kept | stuck, frozenset(stopped), theirs)
        if w.s.flatten is not None and eng.run is not None:
            # soak of 30 Nov 2026 (run 46421465873, seed 797043064): the same excuse as the end state's, and only it.
            # The kept stock's shares rest behind its stop, every cancel of which the liveness mode loses until 30
            # minutes after the last close: the venue refuses a sale of shares a working stop holds, so "Flatten and
            # stop" cannot finish in that session and sells it at the next open (after the run's last day). The run
            # may stay open for exactly that: anything else the venue still holds is a flatten that did not finish
            left = {s for s, p in sim.pos.items() if abs(float(p.get("qty") or 0.0)) > 1e-9}
            # soak of 21 Dec 2026 (seeds 282837662, 760424639): the same for a stock halted from the press through
            # the last session's close: no pass of the run could sell it. Only it; anything else left is a defect
            halted = self.halted_through(w.s.flatten, w.close_of(w.week.sessions[-1]))
            if left and left <= halted:
                w.say(f"the run has not ended: Flatten and stop waits for {sorted(left)}, halted from the press "
                      "through the last session's close")
            elif left and no_disk:
                w.say(f"the run has not ended: Flatten and stop waits for {sorted(left)}: the journal's disk failed "
                      "from the press through the last session's close")
            elif left and left <= kept:
                w.say(f"the run has not ended: Flatten and stop waits for {sorted(left)}, whose stop's cancels the "
                      "liveness mode lost through the last session")
            else:
                w.bad("the owner pressed Flatten and stop and the run has not ended")


    def official_closes(self, book) -> None:
        """Invariant 13 (third audit, W-1 / W-5), on the live process's engine (the official-close source wired) with
        its run still active. The run ends after 20:15 New York of its last session, so every session's close is
        official and read from the complete bar; each session's SPY return is the world's own daily close over the
        close before it; and the replica's rows say what the ledger says: the close's equity figures and the
        positions' marks, to the cent, after every kill on the way."""
        w, eng = self.w, self.eng
        if eng.official_closes is None or eng.run is None:
            return
        left = eng.closes_provisional(self.rid)
        if left:
            w.bad(f"at quiescence the closes of {left} are still provisional (no official close booked)")
        entries = eng._official_entries(self.rid)
        early = sorted(s for s, e in entries.items() if not e.get("final"))
        if early:
            w.bad(f"at quiescence the official closes of {early} were never read from the complete bar")
        mine = lambda rows: [r for r in rows if r.get("run_id") == self.rid]  # noqa: E731
        daily, spy = w.daily_all, w.daily_all.col("SPY")
        drows = mine(w.replica.tables.get("daily_result", []))
        # #879: measured from the run's previous booked close (a session the engine was down for is inside the next)
        since = official_close.booked_before({str(r["session"]) for r in drows} | {c.session for c in book.closes})
        for r in drows:
            s = str(r["session"])
            if s not in entries:
                continue
            i = daily.index_of(date.fromisoformat(s))
            j = daily.index_of(date.fromisoformat(since[s])) if since.get(s) is not None else i - 1
            want = float(daily.raw_c[i, spy]) / float(daily.raw_c[j, spy]) - 1
            if r.get("spy_ret") is None or abs(float(r["spy_ret"]) - want) > 1e-9:
                w.bad(f"at quiescence the replica's SPY return of {s} is {r.get('spy_ret')}, the daily closes "
                      f"give {want:.8f}")
        days = {str(r["session"]): r for r in mine(w.replica.tables.get("ledger_day", []))}
        rows = {(str(r["session"]), r["strategy"], r["symbol"]): r
                for r in mine(w.replica.tables.get("ledger_position", []))}
        for (s, _, sym), r in sorted(rows.items()):  # #1117: a row with no shares has no stop
            if abs(float(r.get("qty") or 0)) <= 1e-9 and (r.get("stop_px") is not None
                                                           or r.get("stop_state") == "resting"):
                w.bad(f"at quiescence the replica's ledger_position {sym} of {s} holds no shares but a stop "
                      f"({r.get('stop_state')} at {r.get('stop_px')})")
        for c in book.closes:
            r = days.get(c.session)
            for k, v in (("start_equity", c.start_equity), ("close_equity", c.close_equity),
                         ("close_equity_venue", c.close_equity_venue), ("invested", c.invested)):
                if r is not None and abs(float(r[k]) - v) > 0.0051:
                    w.bad(f"at quiescence the replica's ledger_day {c.session} has {k} {r[k]}, the ledger {v:.4f}")
            spun = self.spun_after_close(c.session)
            for p in c.positions if c.session in entries else ():
                row = rows.get((c.session, p["strategy"], p["symbol"]))
                if row is not None and abs(float(row["mark"]) - float(p["mark"])) > 0.00006 \
                        and not self.adjusted_close(row, p, rows, spun.get(p["symbol"], ())):
                    w.bad(f"at quiescence the replica marks {p['symbol']} of {c.session} at {row['mark']}, the "
                          f"ledger at {p['mark']:.4f}")


    def spun_after_close(self, session: str) -> dict[str, tuple[str, ...]]:
        """#822 (seed 797355336; Product's decision of 12 Dec 2026): the spin-offs the engine booked after this
        session's close (journalled after its `mark` entry), as of an ex-date on or before it: parent -> new symbols.
        The engine then wrote the session's `ledger_position` rows again from the ledger, as of the ex-date."""
        eng = self.eng
        if eng is None or self.rid is None:
            return {}
        closed = [seq for seq, _, _, body in eng.journal.entries(kinds=("mark",))
                  if int(body.get("run_id", -1)) == int(self.rid) and str(body.get("session")) == session]
        if not closed:
            return {}
        out: dict[str, tuple[str, ...]] = {}
        for seq, _, _, body in eng.journal.entries(kinds=("spinoff",)):
            if int(body.get("run_id", -1)) == int(self.rid) and seq > min(closed) \
                    and str(body.get("ex_date") or "") <= session:
                out[str(body["symbol"])] = (*out.get(str(body["symbol"]), ()), str(body["new_symbol"]))
        return out

    @staticmethod
    def adjusted_close(row: dict, p: dict, rows: dict, children: tuple[str, ...]) -> bool:
        """The parent's row of a session whose spin-off was booked after its close is marked at the
        corporate-action-adjusted official close: the official close less the distribution the new shares carry.
        The parent's mark is lower, and its value plus the new shares' (the same session's rows of the same rule)
        is the official close's value, to the cent."""
        if not children or float(row["mark"]) >= float(p["mark"]):
            return False
        kids = [rows.get((str(row["session"]), p["strategy"], c)) for c in children]
        if any(k is None for k in kids):
            return False
        value = float(row["qty"]) * float(row["mark"]) + sum(float(k["qty"]) * float(k["mark"]) for k in kids)
        return abs(value - float(p["qty"]) * float(p["mark"])) <= 0.0051 * (1 + len(kids)) * 2


# M38 Q1 (#1916): a Custom run on paper with every safety net the engine reads per run switched off (decision 31,
# section 3: "off ok"; today #1907's book limits: the most in one stock, in one sector, the cash kept aside, the
# overnight gap test and the run end). The nets #1908 makes switchable join here when they land
NETS_OFF = tuple(sorted((k, None) for k in ("max_name_pct", "max_sector_pct", "min_cash_pct", "max_gap_loss_pct",
                                            "run_end_pct")))
BOOK_NAMES = 80  # #862: the big book's size in the per-PR seeds, the soak and the regression lines (`book`)


def run_seed(seed: int, profile: FaultProfile = DEFAULT_FAULTS, root: Path | None = None, week: Week | None = None,
             book_loop: bool | None = None, liveness: bool = False, book: int = 0, wide: bool = False,
             rule: str | None = None, dividends: bool | None = None, custom: tuple = (),
             switches: tuple = (), store: bool = False) -> Result:
    """The run of a seed: in its own week on its own engine (`Scenario.from_seed`), unless `week` / `book_loop`;
    `liveness`: in the liveness mode (audit 3, T-5); `wide`: the big book on the full index (#849); `rule` (#862):
    "scripted" for the big book on `big_plan` (default: the real rule); `dividends` (#1215): see from_seed;
    `custom` (M38 Q1, #1916): the run is a Custom profile's with these settings (`NETS_OFF`: every net off)."""
    s = Scenario.from_seed(seed, profile, week=week, book_loop=book_loop, liveness=liveness, book=book, wide=wide,
                           rule=rule, dividends=dividends, store=store)
    if switches:  # M38 Q1 (#1916): the run of a Custom profile with these settings (profiles.saved), in a bad week
        s = profiles.bad_week(seed, replace(s, switches=tuple(switches)))
    return run_scenario(replace(s, custom=tuple(custom)) if custom else s, root)


def run_scenario(scenario: Scenario, root: Path | None = None) -> Result:
    was = os.environ.get("KAIBOT_MULTIDAY")
    level = logging.getLogger().level
    try:
        return World(scenario, root).run()
    finally:
        logging.getLogger().setLevel(level)
        if was is None:
            os.environ.pop("KAIBOT_MULTIDAY", None)
        else:
            os.environ["KAIBOT_MULTIDAY"] = was
