"""The engine on Alpaca paper (or `SimBroker`), one paper run at a time. It knows no rule by name.

Since M10 1.19 (#444) this file is the multi-day book's engine and nothing else: the state of a run, its ledger and
reconciliation, the commands, the fail-closed halts, the book's run end and the full flatten. Its minute is the
book's own small loop (engine/book_loop.py):

    clock -> sync -> send -> reconcile -> risk checks -> ledger

The intraday path (bracket entries of rules that are flat by the close, their stops and exits, the agent room,
the shadow rules, the minute scan of the intraday universe) lives in engine/intraday_legacy.py as `IntradayEngine`, a
subclass that adds its steps around the same ones. `Engine(..., intraday=False)` is this class: what the live
process builds while `config/profiles.yaml` has `intraday.enabled: false`, and it never imports that module.
Every other `Engine(...)` call (tests, replays, SimBroker research) builds `IntradayEngine`, the engine as it
always was.

Since #694 (audit 2, 5.14) `Engine`'s methods are split by concern into mixins, each in its own module and moved
there unchanged: engine/book_risk.py (`BookRisk`: the book's P&L, its run-end and band checks) and
engine/flatten.py (`Flatten`: the full flatten and the multi-day sleeves' sales), engine/commands.py
(`Commands`: the owner's commands and the run's status), engine/bookkeeping.py (`Bookkeeping`: the ledger, the
session's close and the reconciliation with the broker) and engine/corporate.py (`CorporateActions`: splits,
spin-offs, cash mergers, dividends and the venue's fees). What they share
(the logger, the limits, `Pos`, `Day`, the time helpers) is in engine/core_common.py; core.py imports it back.

Books (S77): every order call is journaled before it is sent and every fill, dividend, split and session close
goes to the ledger (engine/ledger.py), a fold over the local journal (engine/journal.py). Start equity is
yesterday's mark-to-market close; a restart with the market closed finalises the last session.

Safety:
- On startup, positions the engine doesn't know about block all entries (account not clean). Multi-day sleeves (the
  ledger's, S80 #120) are known positions and keep their protective stops over the close. They need the daily
  path: with sleeves in the ledger and no daily path (KAIBOT_MULTIDAY off) the engine does not start (#445 step 2).
- The run's pot (onboarding amount) caps sizing and buying power, whatever the paper account holds.
- Fail closed (S16/S18): unknown open orders or positions, position drift against the broker, three loop errors
  in a row, an event calendar that has run out, or three daily stops in ten sessions all stop new entries.
  Nothing here ever adds risk: protection stays at the broker and sales keep going out.
"""

from __future__ import annotations

import contextlib
import copy
import hashlib
import json
import math
import subprocess
import time
from collections.abc import Mapping, Sequence, Set
from dataclasses import asdict
from datetime import UTC, date, datetime, timedelta

from kaibot.broker.protocol import Broker, BrokerError
from kaibot.engine import book_loop
from kaibot.engine.book_risk import BookRisk
from kaibot.engine.bookkeeping import Bookkeeping
from kaibot.engine.clock import session_minutes
from kaibot.engine.commands import (  # noqa: F401  (run_refusal: `core.run_refusal`)
    Commands,
    run_refusal,
    sent_at,
)
from kaibot.engine.config import ROOT
from kaibot.engine.core_common import (  # noqa: F401  (#694: moved there; imported back for `core.<name>`)
    BREACH_CONFIRM_S,
    CALENDAR_ALERT_DAYS,
    CANCEL_UNCONFIRMED,
    CASH_TOLERANCE_PCT,
    CASH_TOLERANCE_USD,
    CLEAN_TICKS_TO_CLEAR,
    CLOCK_AGREE_S,
    CLOCK_CORRECT_MAX_S,
    CLOCK_SKEW_MAX_S,
    CLOSE_MAX_S,
    COMMAND_KINDS,
    CONFIG_UNREADABLE,
    FIRST_ENTRY_M,
    FLATTEN_BUDGET_S,
    FLATTEN_TRIES,
    INTRADAY_ONLY,
    LEVEL_NAMES,
    MAX_ERROR_STREAK,
    MD_AGREE_PCT,
    MD_BAR_DEAD_MIN,
    MD_BAR_MAX_AGE_MIN,
    MD_BROKER_MAX_AGE_S,
    MD_FAR_PCT,
    MD_UNCONFIRMED_ALARM_MIN,
    PAUSE_AFTER_LOSSES,
    PAUSE_MINUTES,
    RECHECK_MINUTES,
    RULES_RETRY_S,
    RUN_AMOUNT_MAX_USD,
    RUN_AMOUNT_MIN_USD,
    STOPS_TO_PAUSE,
    STOPS_WINDOW_DAYS,
    DailyPathMissing,
    Day,
    ExDateSourceMissing,
    FlattenIncomplete,
    Pos,
    Positions,
    _brief,
    _clock_ts,
    _close_ts,
    _et,
    _et_date,
    _holding,
    _iso,
    _num,
    _parse_ts,
    _posted_since,
    _refused,
    log,
    new_idempotency_key,
)
from kaibot.engine.corporate import CorporateActions
from kaibot.engine.dividends import receivable, receivable_date
from kaibot.engine.events import from_fomc_dates, in_blackout
from kaibot.engine.execution import flatten_at_close
from kaibot.engine.flatten import Flatten
from kaibot.engine.journal import Journal, JournalCorrupt, canon
from kaibot.engine.ledger import (
    LEDGER_KINDS,
    Ledger,
)
from kaibot.engine.reconcile import (
    SPLIT_UNAPPLIED,
    SPLIT_UNAPPLIED_ACTION,
    Difference,
    Reconciler,
    Reconciliation,
    accept_covers,
    accepted_at,
    apply_unbooked,
    last_accept,
    split_not_applied,
    splits_booked,
    unbooked_plan,
)
from kaibot.engine.userconfig import ConfigError, Rules, defaults, tighten
from kaibot.evaluation import gate_report
from kaibot.risk import book_stop as bstop
from kaibot.risk.gate import (
    RiskPolicy,
    intraday_equity,
    run_drawdown_reached,
)
from kaibot.strategies import registry
from kaibot.strategies.base import Holding, Strategy, new_scan, note_scan

__all__ = ["Engine", "FlattenIncomplete", "new_scan", "note_scan"]  # the scan counters live in strategies/base.py

# #461 (decision 17 section 7 step 3): the multi-day book's stop switch and band tables (risk/book_stop.py), read
# once per engine at its first book check, so an edit takes effect at the next restart. Missing or invalid: mode fixed.
BOOK_STOP_PATH = bstop.DEFAULT_PATH
BOOK_STOP_ROOT = ROOT

def _fingerprint() -> str:
    try:
        return gate_report.fingerprint(ROOT, gate_report.Bar.load(ROOT).cfg["fingerprint"])
    except Exception:
        log.exception("strategy fingerprint unavailable")
        return "unknown"


def code_sha() -> str:
    from kaibot.common import switches  # M10 1.23 (#448): as loaded at start

    sha = switches.get("KAIBOT_CODE_SHA")
    if sha:
        return sha
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"], text=True, stderr=subprocess.DEVNULL
        ).strip()
    except (OSError, subprocess.SubprocessError, ValueError) as e:  # #694: no git, not a checkout, undecodable
        log.info("code version: git rev-parse failed (%s): reported as unknown", type(e).__name__)
        return "unknown"


# #694: the methods of each mixin are in its own module (see the module's docstring)

# Audit 4, E-3: an `engine_errors` kill whose every error was a failed call to the venue (`read_failure`) clears after
# this many clean ticks inside the send window, not CLEAN_TICKS_TO_CLEAR: five minutes of waiting there cost most of
# the seven-minute window. Outside the window the five-tick rule is unchanged
READ_ERRORS_CLEAN_TICKS = 1
# #1532 (audit 6, E16-3): a session start that failed part-way, or an account check whose read failed, is tried
# again at most this often
START_RETRY_S = 60.0


def read_failure(err: BaseException) -> bool:
    """Audit 4, E-3: a tick error that is a failed call to the venue (BrokerError: no answer, 401, 5xx) or the
    network (OSError: a timeout, a refused connection). An order's own submit never raises out of a tick (the order
    manager books its answer), so such an error is a read, or a cancel the next tick asks for again."""
    return isinstance(err, BrokerError | OSError)


# M38 B4 (#1908): the fail-closed halts a Custom run on paper may switch off (`net_auto_halts`): the kill switch's
# trip after repeated loop errors and the stale event calendar. Never: reconciliation drift, the LLM budget (money),
# the account check, the lease, the clock-skew hold (integrity, always on in every profile; decision 31 section 3).
CUSTOM_LABEL = "Custom paper run: not tested"
AUTO_HALT_KINDS = frozenset({"engine_errors", "calendar_stale"})

class Engine(BookRisk, Flatten, Commands, Bookkeeping, CorporateActions):
    intraday = False  # M10 1.19: True on engine/intraday_legacy.IntradayEngine only
    CONTAIN_DRIFT_READ = True  # audit 2 5.10: a failed positions read of the drift check holds buys, not the minute

    def __new__(cls, *args, intraday: bool | None = None, **kw):
        """M10 1.19 (#444): `Engine(..., intraday=False)` is the multi-day book's engine, this class: what the
        live process builds while `intraday.enabled` is off in config/profiles.yaml. Every other call builds
        engine/intraday_legacy.IntradayEngine, imported here and only then: an engine as it always was, for tests,
        replays and SimBroker research (a research run hands its rule to an engine whose levels list none)."""
        if cls is Engine and intraday is not False:
            from kaibot.engine.intraday_legacy import IntradayEngine

            cls = IntradayEngine
        return super().__new__(cls)

    def __init__(
        self,
        broker: Broker,
        market,
        store,
        policies: dict[str, RiskPolicy],
        fomc: set,
        process: str = "engine",
        now=lambda: datetime.now(UTC),
        calendar_until: date | None = None,
        events: dict | None = None,
        strategies: dict[str, list[str]] | None = None,
        room=None,
        pack_fn=None,
        rules_extra=None,
        journal: Journal | None = None,
        corporate_actions=None,
        ex_dividends=None,
        daily=None,
        recent_actions=None,
        market_alarm=None,
        intraday: bool | None = None,
        official_closes=None,
        store_actions=None,
    ):
        self.broker, self.market, self.store = broker, market, store
        # Third audit, W-1 / W-5: the source of a session's official closes (engine/official_close.Closes; the live
        # process wires the SIP daily bars). With it the close booked at the end of a session is provisional and is
        # marked again once the daily bars are in (`_official_closes`). None (tests, replays, SimBroker research):
        # the close stays what the session's last minute bars gave, exactly as before.
        self.official_closes = official_closes
        self._official_next: datetime | None = None  # no read of the official closes before then (a retry's wait)
        self._official_error: str | None = None
        self._official_synced: int | None = None  # the run whose rows were checked against its entries
        if not self.intraday:  # the book's engine: a level that lists an intraday rule would never run it
            listed = sorted({n for names in (strategies or {}).values() for n in names
                             if n not in registry.RESEARCH_ONLY})
            if listed or not strategies:
                raise ValueError("an engine without the intraday path (intraday=False) needs a level map that "
                                 f"lists multi-day rules only; got {listed or 'no map'}")
        # S103 (#377): (session, now) -> the alarm's flags, written as a `market_alarm` event at session start. A
        # notice only: nothing in the engine reads it back, so it cannot change an order (None = not written).
        self.market_alarm = market_alarm
        self._off_kept: tuple | None = None  # `_last_in_force` for a refused `_off_profile`
        self._off_profile: tuple | None = None  # M38 (#1907): (key, profile, relaxed, refused), `_profile_off_session`
        self._halts_skipped: set[tuple[str, str]] = set()  # M38 B4 (#1908): (session, kind) said as `halt_skipped`
        self.policies, self.fomc, self.process, self.now = policies, fomc, process, now
        self.calendar_until = calendar_until  # last date the event calendar covers; None = not checked
        self.clock_skew: dict | None = None  # M9 1.10: set while the host clock and the broker's disagree
        # #994: set while the engine keeps time by the broker's clock ({"seconds": host minus broker, ...}): this
        # machine's clock moved and the monotonic clock confirms the broker's (`_broker_clock`)
        self.clock_offset: dict | None = None
        self._venue_mono: float | None = None  # #994: the broker's time less the monotonic clock, at the last read
        # audit 4, E-3: set while the broker's clock is unreadable and the local calendar answers it (`_local_clock`)
        self.clock_local: dict | None = None
        # audit 4, E-3: the failures of the current error streak, and of the `engine_errors` kill, were all reads
        # of the venue (`read_failure`): such a kill clears after READ_ERRORS_CLEAN_TICKS clean ticks
        self._streak_reads = self._kill_reads = False
        self.events = events if events is not None else from_fomc_dates(fomc)  # {day: [(event, minute)]}
        self.strategies = strategies or {}  # {level: [live strategies]}; missing level -> registry.DEFAULT_LIVE
        for names in self.strategies.values():  # #161: a multi-day rule never loads on the live path
            registry.refuse_multi_day(names)
        # S76: which registered shadow strategies run (None = all of them; the research command picks one)
        self.shadow_only: tuple[str, ...] | None = None
        # S34: the agent room (None = rules-only). It can only veto or halve a candidate the rules approved.
        self.roomflow = self._roomflow(room, pack_fn)
        self.rules_extra = rules_extra  # extra rules-only veto (S37 pump risk): (engine, symbol, m) -> str | None
        self.kill = None  # set by a fail-closed halt; blocks entries until the next session (#446: the switch's hold)
        # Issue #81: the cross-machine lease (engine/lease.py), set by __main__. None = not enforced (tests,
        # replays). When set, entries need a lease that is provably ours right now.
        self.lease = None
        self.error_streak = 0
        self.clean_ticks = 0  # M9 1.7: ticks in a row that did not raise while the `engine_errors` kill is set
        self._drift_seen: dict = {}
        # R17-QA-4: what the drift halt in force stands on: symbol -> the journal's last accept when it drifted
        self._drift_named: dict[str, int] = {}
        self._drift_hid: dict[str, tuple[str, dict | None]] = {}  # other halts asked for while it was in force
        self._positions_unread: str | None = None  # audit 2 5.10: why the drift check's last read failed
        self._md_blind: str | None = None  # audit A3 D2: holdings without a fresh price hold new buys (why)
        self._md_blind_said: tuple | None = None
        self.run: dict | None = None
        self.day: Day | None = None
        self.pos = Positions()
        self.experiments: list[dict] = []  # #133: set at each session start (_experiments)
        # S77: the local journal (the store's own when it journals, else an in-memory one) and the ledger folded
        # from it: positions per (strategy, symbol), cash, the mark-to-market close of every session.
        self.journal = journal or getattr(store, "journal", None) or Journal()
        self.ledger = Ledger.fold(self.journal.entries(kinds=LEDGER_KINDS))
        # S77: corporate actions for a session: research passes the daily store's table (day -> [Action]); None
        # reads the broker's non-trade activities (Alpaca: dividends DIV*, splits SPLIT) when a position is held
        self.corporate_actions = corporate_actions
        # S78 (#118): live, dividends are accrued at the ex-date (engine/dividends.ExDateDividends: (day, symbols)
        # -> ex-dividends) and Alpaca's later payment is matched to the accrual; None: booked when paid
        self.ex_dividends = ex_dividends
        # #266: (day, symbols) -> recent spin-offs and symbol changes (engine/corp_guard.RecentActions), the sourced
        # record by which the multi-day path adopts what Alpaca did to a held position; None: nothing adopted
        self.recent_actions = recent_actions
        # #1204 (audit 4, E-12): the daily store's action table (engine/live_daily.StoreActions), the second source
        # of the symbol changes, mergers and spin-offs a paper venue may never apply; None: Alpaca's record only
        self.store_actions = store_actions
        self._ca_unapplied: dict[str, str] = {}  # #1204: symbol -> the action the venue has not applied (no buys)
        # S78: the ledger against the broker (engine/reconcile.py); accepted offsets fold from the journal
        self.recon = Reconciler(lambda: self._recon_inputs(), self.journal)
        self._recon_ts: datetime | None = None  # #439: when the last check ran (heartbeat `reconcile.ts`)
        self._recon_refused: dict | None = None  # the last refused accept_reconcile command, until it is moot
        self._finalize_checked: date | None = None
        self.account_clean = True
        self.code = code_sha()
        self.fingerprint = _fingerprint()  # S38: strategy-code hash; trades count toward the gate only on frozen code
        self.peak: float | None = None
        self.on_progress = lambda status: None
        self.monotonic = time.monotonic  # S74: the flatten's time budget (a fake clock in tests)
        self._rules_tried = -math.inf  # M10 1.25 (#536): the last read of an unreadable session config
        self.sleep = time.sleep  # QA-Ops (#282): the short wait for a cancel inside a flatten (a no-op in tests)
        self._flatten_slow: set[str] = set()  # S74: symbols the last flatten could not close; tried last next time
        # M9 1.2: a `flatten_and_stop` / `new_run` command waiting for a flat book: id -> why no position is opened
        self._cmd_waiting: dict[str, str] = {}
        self._cmd_unsaved: set[str] = set()  # waiting commands whose `command_waiting` entry is not written yet
        self._cmd_kind: dict[str, str] = {}  # E26-3: id -> kind of a waiting command (from its `command_waiting`)
        self._cmd_note: dict[str, str] = {}  # id -> the last logged reason it waits (logged once per change)
        self._cmd_aged: dict[str, tuple[str, ...]] = {}  # QA-Ops on #544: id -> the aged unbooked orders last raised
        self._closed_seen: datetime | None = None  # when the broker's clock last said "closed" (_market_open_now)
        # M9 1.1: the book's run end. A reading above the peak waiting for its second (run, when, equity); the last
        # journalled reason the check was skipped; the splits booked today (day, symbols)
        self._peak_try: tuple[int, datetime, float] | None = None
        self._book_skip: tuple | None = None
        self._splits_booked: tuple[str, set[str]] = ("", set())
        # QA-Ops (#527): holdings measured at their last close mark: since when (run, symbol -> first check), and
        # the ones already named in an event today (run, day, symbols)
        self._unconf_since: tuple[int | None, dict[str, datetime]] = (None, {})
        self._unconf_alarmed: tuple[int | None, str, set[str]] = (None, "", set())
        # S80 (#120): sales of multi-day sleeves sent by a full flatten: venue order id -> {run_id, keys, reason}
        self._md_exits: dict[str, dict] = {}
        # M9 1.13 (#438): venue order ids of orders this engine placed outside the order manager (intraday entries,
        # their legs and exits; full-flatten sales), kept in the journal so their fills are never taken for fills on
        # unknown orders (`foreign_fill`) once the position is gone, also after a restart. Folded at the first use.
        self._own_ids: set[str] | None = None
        self._bpos: dict = {}  # the broker's positions as last read (drift check): a price for multi-day sleeves
        self._bpos_ts: datetime | None = None
        # #206: the live daily path (engine/live_daily.LiveDaily: multi-day rules through engine/daily.py's decision
        # core), built by `daily(self)`. None (the default, and always with KAIBOT_MULTIDAY off): the engine is the
        # intraday engine it was, line for line.
        if daily is not None and not registry.multi_day_enabled():
            raise registry.RefusedStrategy(f"the live daily path needs {registry.MULTIDAY_FLAG}=on")
        self.daily = daily(self) if daily is not None else None
        self._closed_cache: tuple | None = None
        self._breach: tuple[int, datetime] | None = None  # #211: (run, first check) of an unconfirmed book breach
        self._breach_rid: int | None = None  # the run whose journalled breach `_breach` was read for
        self.book_line: dict | None = None  # #229: the multi-day book's peak and stop line (heartbeat)
        self._book_peak_ts: str | None = None
        self._book_start: tuple[int, str] | None = None  # #461: (run, ts of its first journalled peak)
        # #461: (config, (rule, level) -> table or why not, why the file was not usable), read at the first check
        self._bstop: tuple[bstop.BookStopConfig, dict, str | None] | None = None
        self._band_alerted: tuple[int, str] | None = None  # #461: (run, day) of the last band alert

    # ================= lifecycle =================
    def startup(self) -> None:
        self.run = self.store.active_run()
        self._restore_positions()
        self._attach_ledger()
        self._require_daily_path()  # M10 1.20 step 2 (#445): sleeves without the daily path: no start
        self.recover()  # M10 1.20 step 3 (#445): the one start-up recovery routine
        self.check_account()
        self._startup_reconcile("startup")
        self.store.event(
            "engine_start",
            {"code_sha": self.code, "fingerprint": self.fingerprint, "run_id": self.run and self.run["id"],
             "positions": list(self.pos)},
            self._rid(),
        )
        self._clear_superseded_halt()

    def _clear_superseded_halt(self) -> None:
        """#1190 (audit 4, W4-04): an `engine_errors` kill lives in the process's memory, and a new process starts
        without it. Its halt row stays; without a `halt_cleared` of its kind after it, every reader of the event log
        sees the halt open. One `halt_cleared` (reason restart) for the run's last `engine_errors` halt that no such
        event followed. Only `engine_errors`: the one kill a restart drops by design (any other kill is decided
        again by the new process, as before). Never raises: a start is never stopped by this record."""
        rid = self._rid()
        if rid is None:
            return
        try:
            halts = self.store.select("halt", {"run_id": f"eq.{rid}", "kind": "eq.engine_errors"})
            if not halts:
                return
            last = max(halts, key=_row_order)
            done = [e for e in self.store.select("event", {"run_id": f"eq.{rid}", "type": "eq.halt_cleared"})
                    if (e.get("payload") or {}).get("kind") == "engine_errors"]
            if any(_row_order(e) > _row_order(last) for e in done):
                return
            self.store.event("halt_cleared", {"kind": "engine_errors", "reason": "restart",
                                              "day": last.get("session"),
                                              "why": "engine restart: the new process does not hold this halt"},
                             rid)
            log.warning("halt engine_errors of %s cleared by the restart", last.get("session"))
        except Exception:
            log.exception("halt_cleared at start not written")

    def recover(self) -> None:
        """M10 1.20 step 3 (#445): the engine's one start-up recovery routine. It runs once, from `startup`, after
        the ledger is attached and the daily-path check has passed, and before the account guard and the
        reconciliation. Its parts run in this order, each exactly as it ran from `startup` before:

        1. `_rebuild_md_exits` (#252): the flatten sales journalled as sent and not yet booked, so they are booked
           when they fill; an intent without its `md_exit` is looked up at the venue by its client id.
        2. `_restore_cmd_waiting` (M9 1.2, #525): a flatten command that was waiting still blocks entries.
        3. `_recover_intraday` (M10 1.19): the intraday path's orphaned entries (nothing without that path).
        4. The daily path's start-up (#206): its order manager recovers its orders from the venue, the sleeves'
           stops are adopted and the fills since the last start are booked (`LiveDaily.startup`; a failure is an
           event, never a stop: `_daily_step`).

        A failure of parts 1 and 2 stops the start, as before; parts 3 and 4 log and go on, as before.
        `tests/unit/test_one_recovery.py` checks that nothing else calls them."""
        self._rebuild_md_exits()
        self._restore_cmd_waiting()
        if self.intraday:  # M10 1.19: the intraday path's orphaned entries
            self._recover_intraday()
        self._daily_step("startup", lambda: self.daily.startup())

    def _require_daily_path(self) -> None:
        """M10 1.20 step 2 (#445): fail closed when the run's multi-day sleeves exist and the daily path does not.
        Only reads the ledger: nothing is sent, journalled or written before it."""
        refusal = self.daily_path_refusal(self._rid())
        if refusal is not None:
            raise refusal

    def daily_path_refusal(self, run_id) -> DailyPathMissing | None:
        """The refusal `startup` would raise for run `run_id` (exit code 5), or None when it would start. Reads only
        the ledger folded from the journal, so `--check` asks it too, before any start (#643 follow-up)."""
        if self.daily is not None:
            return None
        held = self._md_sleeves(run_id)
        if not held:
            return None
        return DailyPathMissing(run_id, sorted({sym for _, sym in held}), registry.multi_day_enabled())

    def check_account(self) -> None:
        """Positions or open orders the engine doesn't know about block all entries (fail closed).

        An open order counts as known if it is on a symbol the engine holds (its bracket legs and exits). An
        unknown one is e.g. a bracket accepted just before a crash, before its row was written: adopting it
        blindly could double the position, so we stop instead and say so. (One whose client_order_id is exactly
        ours for an approved signal has already been adopted by `_adopt_orphans` at startup.)"""
        # #1532 (audit 6, E16-3): a failed read fails closed (buys held, `account_unread`) and never raises; it is
        # read again at most once a minute (`retry_account_check`). Before, it failed the session start
        self._account_tried = self.now()
        try:
            broker_pos = self.broker.positions()
            venue_orders = self.broker.open_orders()
        except JournalCorrupt:
            raise
        except Exception as e:  # noqa: BLE001
            why = f"{type(e).__name__}: {e}"[:160]
            self.account_clean = False
            if getattr(self, "_account_unread", None) != why:
                log.warning("account check: the broker could not be read (%s): buys held", why)
                with contextlib.suppress(Exception):
                    self.store.event("engine_error", {
                        "step": "account_check", "error": why,
                        "action": "buys held until the paper account is read again (every minute)"},
                        self._rid())
            self._account_unread = why
            return
        self._account_unread = None
        known = set(self.pos) | {sym for _, sym in self._md_sleeves()}  # S80: the ledger's multi-day sleeves too
        own: set[str] = set()
        if self.daily is not None:  # #206: a closing-auction order of the daily path is the engine's own
            known |= self.daily.working_symbols()
            # soak of 30 Nov 2026 (seed 797022191): so is any order its order manager placed or adopted (a stop
            # being cancelled in a stock a cash merger removed), by venue id: it is never an unknown order
            own = set(getattr(self.daily, "own_order_ids", set)())
        foreign = sorted(set(broker_pos) - known)
        orders = sorted({o["symbol"] for o in venue_orders
                         if o["symbol"] not in known and str(o.get("id") or "") not in own})
        self.account_clean = not foreign and not orders
        if not self.account_clean:
            msg = {"foreign_positions": foreign, "unknown_open_orders": orders,
                   "action": "entries blocked until the paper account is clean"}
            log.warning("account not clean: %s", msg)
            self.store.event("account_not_clean", msg, self._rid())

    def retry_account_check(self, now: datetime) -> None:
        """#1532: an account check whose read failed is read again, at most once a minute."""
        if not getattr(self, "_account_unread", None):
            return
        last = getattr(self, "_account_tried", None)
        if last is not None and timedelta(0) <= now - last < timedelta(seconds=START_RETRY_S):
            return
        self.check_account()

    def _own(self) -> set[str]:
        """M9 1.13: the remembered ids, folded from the journal the first time they are asked for."""
        ids = getattr(self, "_own_ids", None)
        if ids is None:
            ids = self._own_ids = {str(i) for *_, b in self.journal.entries(kinds=("own_order_ids", "md_exit"))
                                   for i in (b.get("ids") or [b.get("order_id")]) if i}
        return ids

    def _remember_ids(self, *ids) -> None:
        """M9 1.13: these venue order ids are the engine's own (journalled once each)."""
        own = self._own()
        new = sorted({str(i) for i in ids if i} - own)
        if new:
            self.journal.append("own_order_ids", {"ids": new})
            own.update(new)

    def own_order_ids(self) -> set[str]:
        """Every venue order id the engine knows as its own outside the order manager: the open intraday positions'
        orders and legs (remembered here, so a leg cancelled or replaced later stays known), the full-flatten sales
        and everything remembered before."""
        self._remember_ids(*(getattr(p, a, None) for p in self.pos.values()
                             for a in ("order_id", "stop_order_id", "target_order_id", "exit_order_id")),
                           *self._md_exits)
        return self._own()

    def _recon_inputs(self) -> dict:
        """What `reconcile.compare` needs: the ledger's shares per settled symbol against the broker's, and the cash
        change since the run began against the ledger's, net of dividends accrued and not yet paid. A symbol with
        an entry or exit under way is left to the per-minute drift check until it settles."""
        b = self.ledger.book(self._rid()) if self.run else None
        if b is None:
            return {"ledger_qty": {}, "broker_positions": {}}
        unsettled = {p.symbol for p in self.pos.values() if p.status != "open" or p.exit_order_id}
        acct = self.broker.account()
        bpos = {s: p for s, p in self.broker.positions().items() if s not in unsettled}
        cash = acct.get("cash")
        # M9 1.13 (#438, audit D2): the order manager's view, so the fill checks run live (a fill on an order the
        # engine does not know, an order with more filled shares than booked). None without a daily path.
        om = self.daily.recon_view() if self.daily is not None else None
        return {"ledger_qty": {s: q for s, q in b.qty_by_symbol().items() if q and s not in unsettled},
                "om": om, "broker_positions": bpos, "ledger_cash": b.cash, "ledger_cash0": b.amount,
                "broker_cash": float(cash) if cash is not None and b.broker_cash0 is not None else None,
                "broker_cash0": b.broker_cash0,
                "receivable": receivable(self.journal.entries(kinds=("run", "div_accrual", "div_paid")),
                                         # #1593: an overdue one is out; R8-ENGINE-1: not where none is ever paid
                                         as_of=receivable_date(self.broker, self.now().astimezone(_et()).date()),
                                         run_id=b.run_id),  # E46-2 (#1546): this run's
                "equity": b.amount, "now": self.now(),
                # #868 follow-up: a paper venue that kept the pre-split count is named as such (reconcile.py)
                "splits": splits_booked(self.journal, b.run_id)}

    def _startup_reconcile(self, when: str = "startup") -> None:
        """S78 (#118, audit D8; QA-Ops review B1): the ledger against the broker, shares and cash, at start-up and
        at every session start. Its own flag (`recon`), not `account_clean` (which the session start recomputes):
        entries stay blocked until a check succeeds or the owner accepts the difference with a reason (command
        `accept_reconcile`, or `python -m kaibot.engine.reconcile --accept`). A failed read counts as a difference
        (fail closed). Exits, stops and flattens never look at it."""
        try:
            self.recon.check(when)
        except Exception as e:
            log.exception("reconciliation read failed")
            self.recon.last = Reconciliation([Difference("unavailable", None, {"error": f"{type(e).__name__}: "
                                                                                       f"{e}"[:160]})])
            self.recon.checked = True
        self._recon_ts = self.now()
        self._say_accept_expired()
        self._split_stop_hold()
        if self.recon.last.diffs:
            aged = sorted(str(d.detail.get("coid")) for d in self.recon.last.diffs
                          if d.kind == "unbooked" and d.detail.get("aged"))
            action = "entries blocked until the book matches the broker or the owner accepts the difference"
            unread = self._unread_in_diffs()
            if unread:  # audit 8, E9-1: what differs may be yesterday's own fill: accepting it settles nothing
                action = (f"entries blocked: an order of an earlier day in {', '.join(unread)} is still unread, and "
                          "the difference may be its fill. It is read again by itself; do not accept the difference "
                          "before that (accepted, the buys of the stock still wait for the order)")
            if aged:  # #529: an activity that has not come by the day after: the owner books it or accepts it
                action += "; a fill no activity reported after its day: book it or accept it on the Engine page"
            unapplied = [{"symbol": d.symbol, "ratio": d.detail.get("ratio"), "ledger": d.detail.get("ledger"),
                          "broker": d.detail.get("broker")} for d in self.recon.last.diffs if d.kind == SPLIT_UNAPPLIED]
            if unapplied:  # #868 follow-up: Alpaca's paper venue kept the pre-split count; support corrects it
                only = len(unapplied) == len(self.recon.last.diffs)
                action = ("" if only else action + "; ") + "; ".join(
                    f"{u['symbol']}: the ledger booked a {u['ratio']:g}-for-1 split ({u['ledger']:g} shares), the "
                    f"paper venue still shows the pre-split {u['broker']:g}" for u in unapplied) + ": " + \
                    SPLIT_UNAPPLIED_ACTION
                said = getattr(self, "_split_unapplied_said", set())
                keys = {(u["symbol"], u["ratio"], u["ledger"], u["broker"]) for u in unapplied}
                self._split_unapplied_said = said | keys
                if only and keys <= said:  # said once (critical): the rechecks until support corrects it are logged
                    log.warning("split still not applied at the venue: %s", unapplied)
                    return
            self.store.event("reconcile_blocked", {"when": when, **self.recon.last.summary(), "action": action,
                                                   **({"unbooked_aged": aged} if aged else {}),
                                                   **({"unread_orders": unread} if unread else {}),
                                                   **({"split_not_applied_at_venue": unapplied} if unapplied else {})},
                             self._rid())

    def _say_accept_expired(self) -> None:
        """R17-APP-1: one `reconcile_expired` event per expiry of accepted differences (#179), so the pages and the
        push stop counting an accept the engine no longer counts. The body is the journal's own; the expiry itself is
        the journal's and happens once, also over a restart. Reporting only and never raises: what could not be
        written is tried again at the next check."""
        said = self.recon.expired
        try:
            while said:
                self.store.event("reconcile_expired", dict(said[0]), self._rid())
                said.pop(0)
        except Exception:
            log.exception("the end of an accepted difference could not be written as an event")

    def _unread_in_diffs(self) -> list[str]:
        """E9-1: the stocks of the last check's share differences that have an unread order of an earlier session.
        Never raises: the alarm goes out whatever this finds."""
        try:
            ask = getattr(self.daily, "unread_symbols", None)
            mine = ask() if ask is not None else set()
            return sorted({str(d.symbol) for d in self.recon.last.diffs if d.symbol and d.offset is not None} & mine)
        except Exception:
            log.exception("the unread orders could not be listed for the reconciliation's alarm")
            return []

    def _accept_reconcile(self, pl: dict) -> None:
        """#439 (M9 1.14): the owner's `accept_reconcile` command. The dashboard sends what its screen showed
        (`shown`); the reconciler accepts only that, read again at the venue. A refusal is an event and stays in
        the heartbeat (`reconcile.refused`) until an acceptance or a clean check, so the owner sees why buys are
        still stopped."""
        try:
            self._accept_rows(pl)
        except Exception as e:
            if self.recon.last.diffs:  # nothing open (healed, or a second command after an acceptance): no event
                self._recon_refused = {"ts": self.now().isoformat(), "why": str(e)[:200]}
                self.store.event("reconcile_blocked", {"when": "accept_refused", **self.recon.last.summary(),
                                                       "refused": str(e)[:200],
                                                       "action": "entries stay blocked: look at the difference again"},
                                 self._rid())
            raise
        self._recon_refused = None
        self._startup_reconcile("accepted")
        self._drift_after_accept()

    def _accept_rows(self, pl: dict) -> None:
        """#529: `shown` rows of kind "unbooked" (an order whose filled shares no activity booked, after its day)
        carry the owner's choice, "book" or "accept" (reconcile.unbooked_plan): all of them are read again at the
        venue before anything is booked or waived. Such a command carries only those rows: a booking changes the
        books' shares and cash, so the other differences on the same screen heal or change with it, and are
        accepted afterwards, as before (#439), for what is left."""
        reason, shown = str(pl.get("reason") or ""), pl.get("shown")
        rows = list(shown) if isinstance(shown, list) else None
        un = [x for x in rows or () if isinstance(x, Mapping) and x.get("kind") == "unbooked"]
        if not un:
            self.recon.resolve(reason, by="owner (command)", shown=shown)
            return
        if not reason.strip():
            raise ValueError("a resolution needs a reason")
        if len(un) != len(rows):
            raise ValueError("nothing accepted: decide the unbooked fills first, then accept what is left")
        om = getattr(self.daily, "om", None) if self.daily is not None else None
        plan = unbooked_plan(om, self.recon.last.diffs, un, self.now())
        done = apply_unbooked(om, plan, by="owner (command)", reason=reason)
        self.journal.append("reconcile_resolved", {"reason": reason.strip(), "by": "owner (command)", "offsets": [],
                                                   "foreign": [], "unbooked": done})
        log.warning("unbooked fills resolved by the owner: %s", done)

    def _recon_status(self) -> dict:
        """The heartbeat's `reconcile` block (#439): the last check's differences, as the dashboard shows them."""
        st = self.recon.status()
        if st["ok"]:
            self._recon_refused = None
        elif self._recon_refused:
            st["refused"] = self._recon_refused
        if self._recon_ts is not None:
            st["ts"] = self._recon_ts.isoformat()
        return st

    def _recheck_reconcile(self, m: int | None = None, force: bool = False) -> None:
        """While entries are blocked by a difference: check again every RECHECK_MINUTES (a late activity heals)."""
        if self.recon.last.diffs and (force or (m is not None and m % RECHECK_MINUTES == 0)):
            self._startup_reconcile("recheck")

    def fresh_reconcile(self, symbols: Sequence[str]) -> dict[str, str]:
        """Audit 8, T8-2 (#1853): the ledger against the venue again, right before a send that would buy beside an
        order of an earlier session nobody has read (`LiveDaily._check_unread`): a clean check of this minute stands,
        an older one or one with a difference is made again. symbol -> why its buy waits (empty: none does)."""
        ts = self._recon_ts
        if self.recon.last.diffs or ts is None or not timedelta(0) <= self.now() - ts < timedelta(minutes=1):
            self._startup_reconcile("before_send")
        every = "ledger and broker differ (reconciliation)" if self.recon.blocks_every_buy() else None
        return {s: why for s in symbols if (why := every or self.recon.allows(s, "buy"))}

    def _retry_failed_reconcile(self) -> None:
        """#1420 (seed 765383800): a reconciliation whose read failed (`unavailable`) is tried again every
        RECHECK_MINUTES also where the open market's per-minute recheck does not run: after the close, and in the
        stopped engine's idle pass (Flatten and stop ended the run). Before, a start-up check that failed on a
        kept account outage was never retried: its failure stayed for good, and the reconciliation's read of the
        account's fills (`recon_view`, which books a fail-safe's sale) never ran again. Only failed reads: a real
        difference keeps its open-market cadence. Never raises."""
        try:
            if not any(d.kind == "unavailable" for d in self.recon.last.diffs):
                return
            if self._recon_ts is not None and self.now() - self._recon_ts < timedelta(minutes=RECHECK_MINUTES):
                return
            self._startup_reconcile("recheck")
        except Exception:
            log.exception("the reconciliation retry failed")

    def _reconciled(self) -> bool:
        return not self.recon.last.diffs

    # ================= fail-closed halts =================
    def _halt_entries(self, kind: str, reason: str, detail: dict | None = None) -> None:
        # QA-Ops (#483): `engine_errors` is the one kill that clean ticks clear (`on_tick_ok`), so it must not hide
        # another halt raised while it is set (drift, broker rejects, the LLM budget): that halt takes over, with
        # its own row and event, and stays until the next session as it always did.
        if self.kill and not (self.kill == "engine_errors" and kind != "engine_errors"):
            if self.kill == "drift" and kind != "drift":  # R17-QA-4: it holds on its own once the drift halt ends
                self._drift_hid = {**getattr(self, "_drift_hid", {}), kind: (reason, detail)}
            return
        if kind in AUTO_HALT_KINDS and "net_auto_halts" in self.profile_nets_off():
            # M38 B4 (#1908): a Custom run on paper switched the automatic halts off. Nothing is halted, so no halt
            # row and no `halt` event: one `halt_skipped` per session and kind (QA-Ops on #1940)
            key = (str(self.day.day if self.day else self.now().astimezone(_et()).date()), kind)
            if key not in self._halts_skipped:
                self._halts_skipped.add(key)
                log.warning("halt %s not applied: the run's profile has the automatic halts off (%s)", kind, reason)
                self.store.event("halt_skipped", {"kind": kind, "reason": reason, "net_off": "net_auto_halts",
                                                  "session": key[0], **(detail or {})}, self._rid())
            return
        if kind == "drift":  # an `engine_errors` kill it takes over from is not forgotten either
            self._drift_hid = {self.kill: ("loop errors before the drift halt", None)} if self.kill else {}
        self.kill = kind
        log.error("entries halted: %s (%s)", kind, reason)
        self.store.insert(
            "halt",
            {"run_id": self._rid(), "kind": kind, "reason": reason,
             "session": str(self.day.day) if self.day else None},
            returning=False,
        )
        self.store.event("halt", {"kind": kind, "reason": reason, **(detail or {})}, self._rid())

    def on_tick_error(self, err: Exception) -> None:
        """Called by the main loop when an iteration raises. Repeated failures trip the kill switch.

        Audit 4, E-3: a clock read the local calendar answered never gets here (the tick went on). The streak also
        notes whether every failure in it was a failed call to the venue (`read_failure`); the halt says so
        (`read_failures_only`), and such a kill clears after READ_ERRORS_CLEAN_TICKS clean tick instead of
        CLEAN_TICKS_TO_CLEAR when that tick is inside the send window (`_in_send_window`), so a burst of failed reads
        at 15:49 no longer holds the buys through the window. Outside it the five-tick rule holds as before."""
        read = read_failure(err)
        self._streak_reads = read if self.error_streak == 0 else (self._streak_reads and read)
        self.error_streak += 1
        self.clean_ticks = 0
        if self.kill == "engine_errors":
            self._kill_reads = self._kill_reads and read
        if self.error_streak >= MAX_ERROR_STREAK:
            was = self.kill
            self._halt_entries("engine_errors", f"{self.error_streak} loop errors in a row: {str(err)[:120]}",
                               {"read_failures_only": self._streak_reads})
            if self.kill == "engine_errors" and was != "engine_errors":
                self._kill_reads = self._streak_reads

    def on_tick_ok(self) -> None:
        """Called by the main loop after a tick that did not raise (one a minute). M9 1.7 (audit M5): the
        `engine_errors` kill is cleared after CLEAN_TICKS_TO_CLEAR such ticks in a row, so a minute of API trouble
        in the morning no longer blocks the 15:50 buys. Its halt row stays for the record; a `halt_cleared` event
        says why. A failed pass in between starts the count again. No other kill is ever cleared here."""
        self.error_streak = 0
        if self.kill != "engine_errors":
            hid = getattr(self, "_drift_hid", {}) if self.kill == "drift" else {}
            self.clean_ticks = self.clean_ticks + 1 if "engine_errors" in hid else 0
            if self.clean_ticks >= CLEAN_TICKS_TO_CLEAR:  # R17-QA-4: over by itself while the drift halt held
                hid.pop("engine_errors")
            return
        self.clean_ticks += 1
        need = READ_ERRORS_CLEAN_TICKS if self._kill_reads and self._in_send_window() else CLEAN_TICKS_TO_CLEAR
        if self.clean_ticks < need:
            return
        self.kill, self.clean_ticks, self._kill_reads = None, 0, False
        log.warning("halt engine_errors cleared after %d clean ticks in a row", need)
        self.store.event("halt_cleared", {"kind": "engine_errors", "clean_ticks": need,
                                          "day": str(self.day.day) if self.day else None,
                                          "why": f"{need} clean tick{'s' if need > 1 else ''} in a row" + (
                                              " (the errors were failed calls to the broker)"
                                              if need == READ_ERRORS_CLEAN_TICKS else "")}, self._rid())

    def _in_send_window(self) -> bool:
        """Audit 4, E-3: is now inside the daily path's send window (15:50-15:57 ET, early closes too)? False without
        the daily path or when it cannot say. Never raises."""
        try:
            return self.daily is not None and bool(self.daily.in_window(self.now()))
        except Exception:  # noqa: BLE001 - a question for the recovery rule only: unknown is "no" (the 5-tick rule)
            return False

    def lease_ok(self) -> bool:
        """Issue #81: no lease object means the lease is not enforced; otherwise it must be verified and fresh."""
        return self.lease is None or bool(self.lease.ok)

    def _check_drift(self) -> None:
        """S18: the engine's book must match the broker's. Any difference stops new entries.

        Audit 2, 5.10 (the 1.5 residual): a read of the broker's positions that fails no longer fails the minute
        (which kept the whole send, sales included, behind this step while the endpoint was down). It is contained
        here: the `positions` hold stops new buys until a read works again (fail closed for buys), sales and stops
        go on, and the minute completes. One `engine_error` event per spell; the hold is let go at the next read.
        The retired intraday path (`CONTAIN_DRIFT_READ` False) still fails its minute, as before."""
        try:
            broker_pos = self.broker.positions()
        except Exception as e:  # noqa: BLE001 - contained: buys held (below), the tick goes on
            if not self.CONTAIN_DRIFT_READ:  # the retired intraday path (engine/intraday_legacy.py): as before
                raise
            why = f"broker positions unreadable ({type(e).__name__}: {str(e)[:120]}): no new buys"
            if self._positions_unread is None:
                log.error("drift check: %s", why)
                self.store.event("engine_error", {"step": "drift_check", "error": why[:300]}, self._rid())
            self._positions_unread = why
            return
        if self._positions_unread is not None:
            log.warning("drift check: the broker's positions read again: buys allowed")
            self._positions_unread = None
        self._bpos = broker_pos
        self._bpos_ts = self.now()  # #384: the time of the read, for the minute row's `mark_ts` of a broker price
        diffs, explained, unsettled = _share_diffs(self, broker_pos)
        # A bracket leg can fill between our order sync and this read; that heals on the next minute's sync.
        # Only a difference seen on two consecutive minutes is drift.
        persistent = {s: v for s, v in diffs.items() if self._drift_seen.get(s) == v}
        self._drift_seen = diffs
        # #868 follow-up: a paper venue that kept the pre-split count of a split the ledger booked is not someone
        # else's trade. It is the reconciliation's `split_not_applied_at_venue` difference, which stops buys in that
        # stock and caps its sales: no halt of every buy for it. A check runs now if the last one has not named it
        split = {s for s, v in persistent.items() if v.get("kind") == SPLIT_UNAPPLIED}
        if split:
            named = {d.symbol for d in self.recon.last.diffs if d.kind == SPLIT_UNAPPLIED}
            if split - named:
                self._startup_reconcile("recheck")
                named = {d.symbol for d in self.recon.last.diffs if d.kind == SPLIT_UNAPPLIED}
            persistent = {s: v for s, v in persistent.items() if s not in named}
        if persistent:
            was = getattr(self, "_drift_named", {}) if getattr(self, "kill", None) == "drift" else {}
            last = last_accept(getattr(self, "journal", None))
            self._drift_named = {**was, **dict.fromkeys(persistent, last)}
            self._halt_entries("drift", "positions differ from the broker", {"diffs": persistent})
        elif explained and self.kill == "drift":
            self._end_accepted_drift(diffs, explained, unsettled)

    def _end_accepted_drift(self, diffs: Mapping, explained: Set, unsettled: Set) -> None:
        """R17-QA-4: the page promises that buys start again when the owner accepts a difference (#439), so the drift
        halt raised before that accept ends with it, as after a late corporate action (`_late_actions`). Only when:

        - a stock the halt stands on has the share difference that was accepted AFTER it drifted, and every other
          stock it stands on agrees again, or was accepted the same way (none of them has an order under way);
        - no stock differs now but for an accept in force (or a paper split the reconciliation names, which holds the
          buys of its own stock);
        - the account is clean and the last reconciliation holds no more than single stocks.

        A halt raised after the accept (the difference changed) stays for the session, as ever."""
        named = getattr(self, "_drift_named", {})
        split = {d.symbol for d in self.recon.last.diffs if d.kind == SPLIT_UNAPPLIED}
        if any(s not in split or v.get("kind") != SPLIT_UNAPPLIED for s, v in diffs.items()):
            return
        if not set(named) & explained or set(named) & (unsettled | set(diffs)):
            return
        when = accepted_at(self.journal)
        if any(when.get(("quantity", s), 0) <= named[s] for s in set(named) & explained):
            return
        if not self.account_clean or not self.recon.checked or self.recon.blocks_every_buy():
            return
        self._lift_drift("the owner accepted the share difference", sorted(set(named) & explained))

    def _lift_drift(self, why: str, accepted: Sequence[str] = ()) -> None:
        """The drift halt ends before the next session start: one `halt_cleared` event. Another halt that was asked
        for while it was in force (`_halt_entries` kept the first one only) now holds on its own."""
        named = getattr(self, "_drift_named", {})
        self._drift_seen, self._drift_named = {}, {}
        self.kill = None
        log.warning("halt drift cleared: %s%s", why, f" ({', '.join(accepted)})" if accepted else "")
        try:
            self.store.event("halt_cleared", {"kind": "drift", "day": str(self.day.day) if self.day else None,
                                              "why": why, **({"accepted": list(accepted)} if accepted else {})},
                             self._rid())
        finally:  # whatever became of that write
            self._hidden_halts_back(named)

    def _hidden_halts_back(self, named: Mapping) -> None:
        """The halts the drift halt hid hold again, each forgotten only once it is set: a store write that fails on the
        way (raised again at the end) loses none. One that could not even be set keeps the drift halt in its place."""
        failed = None
        for kind, (reason, detail) in list(getattr(self, "_drift_hid", {}).items()):
            if kind == "engine_errors":  # errors of any kind may have come since: all the clean ticks
                self._kill_reads = False
            try:
                self._halt_entries(kind, reason, detail)
            except Exception as e:  # noqa: BLE001 - raised again below, after the other halts
                failed = failed or e
                if self.kill is None:
                    continue
            self._drift_hid.pop(kind, None)
        if self.kill is None and getattr(self, "_drift_hid", {}):
            self.kill, self._drift_named = "drift", dict(named)
        if failed is not None:
            raise failed

    def _drift_after_accept(self) -> None:
        """R17-QA-4: the owner's command was applied: the drift halt it answers ends now, not a minute later (the
        send runs before the drift check). Never raises: the minute's own drift check does it otherwise."""
        if self.kill != "drift":
            return
        try:
            diffs, explained, unsettled = _share_diffs(self, self.broker.positions())
            self._end_accepted_drift(diffs, explained, unsettled)
        except Exception as e:
            self._journal_intact(cause=e)
            log.exception("the drift halt could not be looked at after the accept: the next drift check does it")

    def _split_stop_hold(self) -> None:
        """#868 follow-up: the daily path's protective stops cover at most the venue's shares of a stock whose split
        the paper venue has not applied (`ProtectiveStops.venue_hold`), and the ledger's again once it has. A failed
        read changes nothing."""
        stops = getattr(self.daily, "stops", None) if self.daily is not None else None
        if stops is None or not hasattr(stops, "venue_hold"):
            return
        if any(d.kind == "unavailable" for d in self.recon.last.diffs):
            return
        stops.venue_hold = {d.symbol: int(math.floor(float(d.detail["broker"]) + 1e-9))
                            for d in self.recon.last.diffs if d.kind == SPLIT_UNAPPLIED and d.symbol}

    # ================= ledger (S77) =================
    def _book(self, kind: str, body: dict) -> None:
        """Journal first, then fold: the ledger is always what the journal says."""
        body = canon(body)
        self.journal.append(kind, body)
        self.ledger.apply(kind, body)

    # ================= the live daily path (#206) =================
    def _daily_step(self, step: str, call) -> None:
        """One step of the daily path (engine/live_daily.py), only when it is wired. A failure is logged and an
        event, never a stop of the intraday engine: the daily path then sends nothing (fail closed), and what it has
        journalled is picked up at the next call."""
        if self.daily is None:
            return
        if step == "send" and self.clock_skew is not None:
            return  # M9 1.10: the send window is read off the host clock, which disagrees with the broker's
        try:
            call()
        except Exception as e:
            self._journal_intact(cause=e)  # #551: a damaged journal stops the tick here, at once
            why = f"{type(e).__name__}: {e}"[:200]
            seen = getattr(self, "_daily_errors", None)
            if seen is None:
                seen = self._daily_errors = {}
            if seen.get(step) == why:  # QA-Ops: the same failure again (every tick): logged, one event only
                log.warning("daily path: %s still failing: %s", step, why)
                return
            seen[step] = why
            log.exception("daily path: %s failed", step)
            self.store.event("multi_day_error", {"step": step, "error": why}, self._rid())
        else:
            self._journal_intact()  # #551: damage the daily path read and caught itself stops the tick too
            errs = getattr(self, "_daily_errors", None)
            if errs:
                errs.pop(step, None)  # recovered: the next failure is an event again

    def _md_symbols(self) -> set[str]:
        """#206: symbols the multi-day book holds or has a working order of the daily path in (empty without the
        daily path: the intraday path is unchanged)."""
        if self.daily is None:
            return set()
        return {sym for _, sym in self._md_sleeves()} | self.daily.working_symbols()

    def _beat_status(self, st: dict, light: bool = False) -> dict:
        """R16-APP-1: the status of a beat written inside a tick (during a send, between the sales of a
        sell-everything): `st` with what the tick's own beat carries, `halted` and `account_clean` as `_status` says
        them and `_daily_status`'s blocks (`reconcile`, `experiments`, `multi_day`). The pages read those as "not
        known" when a beat lacks them. A report only: no broker call. The light beat never raises (on any failure it
        goes out as `st`, as it did before); in the send's beat a failure of `_daily_status` is passed on exactly as
        before R16, so the pass ends as it always did. `light`: see `_daily_status`.
        `halted` is said only of today's session once it is started here (`self.day`): before that (a restart and a
        sell-everything before the first tick, or yesterday's day before today's start) the day's stop is not
        restored yet, and "not halted" could be untrue, so the key is left out."""
        out = st
        try:
            d, out = self.day, {**st, "account_clean": self.account_clean}
            # `started`: a day whose restore failed (#1532) has not read its halt row yet
            if d is not None and getattr(d, "started", True) and d.day == self.now().astimezone(_et()).date():
                out["halted"] = bool(d.halted)
        except Exception:
            log.exception("the beat's status is unavailable: the beat goes out without it")
            out = st
        if not light:  # the send beat: exactly as before R16, a failure of it ends the pass as it did
            return self._daily_status(out, light=False)
        try:
            return self._daily_status(out, light=True)
        except Exception:
            log.exception("the beat's status is unavailable: the beat goes out without it")
            return st

    def _daily_status(self, st: dict, light: bool = False) -> dict:
        """#206: the heartbeat's `multi_day` block (`LiveDaily.status`), e.g. "no decision today: daily store not
        refreshed". Absent without the daily path. #211: with KAIBOT_MULTIDAY=on every heartbeat (closed, idle,
        preparing, after the close) also carries `experiments`, so the dashboard's label and limits never vanish.
        #439: every heartbeat also carries `reconcile` (the last ledger/broker check) once a check has run.
        `light` (R16-APP-1, the beat before each sale of a sell-everything, which has a time budget): only what the
        engine holds in memory. No read of the store (`closes_provisional`), no label is built and the book line is
        not computed (that can journal a peak): what the last tick left is reported, the next tick's beat does the
        rest. `LiveDaily.status` is not asked either (with the daily-data checks on it reads the daily store, and a
        new block is a journal line and an event): `multi_day` is the block of the last full beat of this run and
        day, a copy, with `as_of` (when that beat built it); left out when there is none yet."""
        if self.recon.checked:
            st["reconcile"] = self._recon_status()
        if self.official_closes is not None and not light:  # W-5: absent unless a booked close waits for its bars
            try:
                prov = self.closes_provisional()
            except Exception:  # a note in the heartbeat: it must never cost the heartbeat
                log.exception("provisional closes unreadable (heartbeat)")
                prov = []
            if prov:
                st["closes_provisional"] = prov
        if registry.multi_day_enabled() and "experiments" not in st:
            if not self.experiments and not light:  # e.g. a start with the market closed: no session start yet
                self.experiments = self._experiments()
            if self.experiments:
                st["experiments"] = self.experiments
        if self.daily is not None:
            try:
                now, seen = self.now(), getattr(self, "_md_seen", None)
                today = now.astimezone(_et()).date()
                if not light:
                    st["multi_day"] = self.daily.status(today)
                    self._md_seen = (self._rid(), today, now.isoformat(), st["multi_day"])
                    if self.book_line is None or self.book_line.get("run_id") != self._rid():
                        self._book_line_marked()  # a start with the market closed: the line at the close marks
                elif seen is None or seen[:2] != (self._rid(), today):
                    return st
                else:
                    st["multi_day"] = {**copy.deepcopy({k: v for k, v in seen[3].items() if k != "book_line"}),
                                       "as_of": seen[2]}
                if self.book_line is not None and self.book_line.get("run_id") == self._rid():
                    st["multi_day"]["book_line"] = dict(self.book_line)  # #229
            except Exception:
                log.exception("daily path status unavailable")
        return st

    def _daily_after_close(self, now: datetime) -> None:
        """After a session's close: the rules decide for the next session (once the daily store holds the close)."""
        if self.run is None or self.run.get("status") not in ("running", "paused"):
            return
        key = (now.astimezone(_et()).date(), now.astimezone(_et()).hour)
        if self._closed_cache is None or self._closed_cache[0] != key:
            self._closed_cache = (key, self._last_closed_session(now))
        closed = self._closed_cache[1]
        if closed is not None:
            self._profile_off_session(now)  # M38 (#1907): only when no session of this run was started here
            self.daily.after_close(closed)

    def _book_stop(self) -> tuple[bstop.BookStopConfig, dict, str | None]:
        """#461: config/book_stop.yaml, read once (fail closed: a missing or invalid file is mode fixed)."""
        if self._bstop is None:
            try:
                cfg, why = bstop.load_or_fixed(BOOK_STOP_PATH)
            except Exception as e:  # QA-Ops on #652: never "no stop", even if the loader itself regresses
                cfg, why = bstop.FIXED, f"book_stop.yaml loader failed, the fixed line: {type(e).__name__}: {e}"
            if why is not None:
                log.error("the multi-day book's stop: %s", why)
            self._bstop = (cfg, {}, why)
        return self._bstop

    def _band_table(self, rules: Sequence[str], level: str) -> tuple[bstop.BandTable | None, str | None]:
        """#461: the committed band table of the book (one rule) at the run's level, read once; or None and why not.
        Never raises: a missing or unreadable file means the fixed line."""
        cfg, tables, _ = self._book_stop()
        if len(rules) != 1:
            return None, f"mode band, but the book has {len(rules)} rules and a table is per rule: the fixed line"
        key = (rules[0], level)
        if key not in tables:
            try:
                t = bstop.table_for(cfg, *key, root=BOOK_STOP_ROOT)
                tables[key] = t if t is not None else (
                    f"mode band, but no band table is committed for {key[0]} at {key[1]}: the fixed line")
            except Exception as e:
                tables[key] = f"mode band, but the band table of {key[0]} at {key[1]} is unusable ({e}): the fixed line"
                log.error("the multi-day book's stop: %s", tables[key])
        t = tables[key]
        return (t, None) if isinstance(t, bstop.BandTable) else (None, t)

    def entry_block(self) -> str | None:
        """S80: why no new position may be opened now (None: it may), for the multi-day target path as for the
        intraday entries: no running run, the account not clean, a fail-closed halt, the lease, the daily stop,
        an invalid owner config. Sales and protective stops are never blocked. The words of `entry_reason`."""
        r = Engine.entry_reason(self)  # also for a duck-typed engine (unit tests)
        return r[1] if r is not None else None

    def entry_reason(self) -> tuple[str, str] | None:
        """#446: `entry_block` as (code, words): the code is short and stable (engine/state.py `BLOCK_CODES`, for the
        heartbeat and the dashboard), the words are `entry_block`'s, unchanged. No broker call; with
        KAIBOT_DAILY_CHECKS_BLOCK on, the daily-data check journals a new block once a day (`LiveDaily.data_block`).
        Step 4: every block is a hold on the trading switch (`_hold_entry_blocks`), and this reads the first one held
        (engine/state.py `ENTRY_SOURCES`): the one place `entry_block` comes from."""
        from kaibot.engine.state import ENTRY_SOURCES, HALT

        Engine._hold_entry_blocks(self)  # also for a duck-typed engine (unit tests)
        got = Engine.trading.fget(self).first(ENTRY_SOURCES)
        if got is None:
            return None
        source, code, why = got
        if source == HALT:
            return "halted", f"halted: {why}"
        return code or source, why

    def _hold_entry_blocks(self) -> None:
        """#446 step 4: take or let go of each entry block's hold on the trading switch, reading each condition as
        `entry_block` always read it, in its order, stopping at the first that blocks (so the daily-data check is
        asked only when nothing before it blocks, as before). The holds after that one are let go (not known now).
        The fail-closed halt is its trigger's own hold (`kill`); it is only read here. Also the first `halted`
        trigger: the lost lease (`_hold_lease_lost`). Every entry hold is `reducing_only`: sales and protective
        stops are never blocked by them."""
        from kaibot.engine.state import ENTRY_SOURCES, HALT, TradingState

        sw = Engine.trading.fget(self)
        Engine._hold_lease_lost(self, sw)
        r = TradingState.REDUCING_ONLY
        d = self.day

        def run():
            if self.run is None or self.run.get("status") != "running":
                if (self.run or {}).get("status") == "paused":
                    return "paused", "the run is paused"  # R8-APP-1: the owner reads these words
                return "no_run" if self.run is None else "run_not_running", "no running run"
            return None

        def command():  # M9 1.2: "Flatten and stop" (or a new run) is selling the book
            return ("command_selling", next(iter(self._cmd_waiting.values()))) if self._cmd_waiting else None

        def account():
            unread = getattr(self, "_account_unread", None)
            if unread:  # #1532: the check's read failed (fail closed)
                return "account_unread", f"account could not be read: {unread}"
            if d is not None and not getattr(d, "started", True):  # #1532: the session start failed part-way
                return "session_start_incomplete", "session start incomplete: tried again every minute"
            return None if self.account_clean else ("account_not_clean", "account not clean")

        def reconcile():
            # QA-Ops (#522): a fill difference alone (a fill on an unknown order, a fill not booked yet) stops buys in
            # its own stock (`Reconciler.allows`, asked per order by the daily path), not the whole rebalance
            if not self._reconciled() and self.recon.blocks_every_buy():
                return "reconcile_difference", "ledger and broker differ (reconciliation)"
            return None

        def halt():  # the fail-closed halt: `kill` is the switch's own `halt` hold (step 2)
            kind = self.kill
            if kind and sw.held(HALT) != kind:  # a duck-typed engine's plain `kill` (unit tests)
                sw.hold(HALT, r, kind)
            elif not kind:
                sw.release(HALT)  # nothing to let go on an Engine: its `kill` is the hold
            return ("halted", kind) if kind else None

        def lease():
            return None if self.lease_ok() else ("lease_unverified", "lease unverified")

        def clock():  # M9 1.10
            return ("clock_skew", self._clock_block()) if self.clock_skew is not None else None

        def daily_stop():
            return ("daily_stop", "daily stop") if d is not None and d.halted else None

        def config():
            return ("config_refused", f"config refused: {d.refused}") if d is not None and d.refused else None

        def data_check():
            # M12 3.11 (#473): the daily-data market checks (SPY's bar late, the universe log stale, ...): None unless
            # KAIBOT_DAILY_CHECKS_BLOCK is on (the daily path's `entry_checks`); the text starts "data check <code>"
            fn = getattr(getattr(self, "daily", None), "data_block", None)
            if fn is not None and getattr(self.daily, "entry_checks", None) is not None:
                try:
                    why = fn()
                except Exception as e:  # noqa: BLE001 - fail closed (LiveDaily.data_block never raises; belt and braces)
                    return "data_check", f"data check checks_failed: {type(e).__name__}"
                if why:
                    return "data_check", why
            return None

        def positions():  # audit 2 5.10: the drift check could not read the broker's positions; audit A3 D2: or no
            # fresh price for a real part of the book (`_md_blind_check`): the daily loss stop does not see it
            why = getattr(self, "_positions_unread", None) or getattr(self, "_md_blind", None)
            return ("positions_unread", why) if why else None

        checks = {"run": run, "command": command, "account": account, "reconcile": reconcile, HALT: halt,
                  "lease": lease, "clock": clock, "daily_stop": daily_stop, "config": config, "data_check": data_check,
                  "positions": positions}
        for i, source in enumerate(ENTRY_SOURCES):
            hit = checks[source]()
            if hit is None:
                if source != HALT:
                    sw.release(source)
                continue
            if source != HALT:
                sw.hold(source, r, hit[1], code=hit[0])
            for later in ENTRY_SOURCES[i + 1:]:
                if later != HALT:
                    sw.release(later)
            return

    def _hold_lease_lost(self, sw) -> None:
        """#446 step 4, the first `halted` trigger: held while the engine lease is lost and the engine's broker is
        fenced by that lease (engine/fence.FencedBroker). Then the fence already refuses every order call, cancels
        included (`EngineLease.fence` raises LeaseLost), and the main loop stops: the gate refuses the same calls
        before the fence, a cancel still reaches the fence and is refused there. Let go when the lease is not lost."""
        from kaibot.engine.state import LEASE_LOST, TradingState

        lease = getattr(self, "lease", None)
        broker = getattr(self, "broker", None)
        if lease is not None and getattr(lease, "lost", False) is True and getattr(broker, "lease", None) is lease:
            sw.hold(LEASE_LOST, TradingState.HALTED, "the engine lease is no longer ours: no order is sent")
        else:
            sw.release(LEASE_LOST)

    @property
    def trading(self):
        """M10 1.21 (#446) step 2: the trading switch the triggers set (engine/state.py `TradingSwitch`)."""
        from kaibot.engine.state import TradingSwitch

        sw = self.__dict__.get("_trading_switch")
        if sw is None:  # also for an Engine made without __init__ (some unit tests)
            sw = self.__dict__["_trading_switch"] = TradingSwitch()
        return sw

    @property
    def kill(self) -> str | None:
        """The fail-closed halt's kind (None: none): the trading switch's `halt` hold (#446 step 2). Setting it holds
        the engine `reducing_only` (sales and stops still go, as before); setting None releases the hold."""
        return self.trading.held("halt")

    @kill.setter
    def kill(self, kind: str | None) -> None:
        from kaibot.engine.state import TradingState

        if kind:
            self.trading.hold("halt", TradingState.REDUCING_ONLY, kind)
        else:
            self.trading.release("halt")

    def trading_state(self):
        """M10 1.21 (#446): the one trading state. The strictest of the trading switch's holds (step 2) and the state
        derived from `entry_block` (step 1): a `halted` hold wins, then any entry block (`reducing_only`), else the
        switch's own state. Reads only. The order path's gate asks it before every order call (step 3)."""
        from kaibot.engine.state import TradingState, from_entry_block

        # step 4: entry_block first (it takes and lets go of the holds, the lost lease's too), then the switch
        derived = from_entry_block(self.entry_block())
        held = self.trading.state()
        if held.state is TradingState.HALTED:
            return held
        return derived if derived.state is not TradingState.ACTIVE else held

    def trading_detail(self) -> dict:
        """#446 (E1 of docs/design/ui_after_engine_v3.md; #604, #626's follow-up): what the heartbeat's detail
        carries about trading, on every beat. `trading_state`: active, reducing_only or halted. `entry_block`: why
        no new position may be opened now as a short code (engine/state.py `BLOCK_CODES`), or None, with its words
        in `entry_block_why`. Only when nothing in the engine blocks: a hold of every buy that the daily path keeps
        itself (`LiveDaily.reported_hold`, engine/state.py `REPORTED_HOLDS`; the state stays active), else
        `market_filter_off` when a multi-day rule of this run last read the market filter as off (it then buys
        nothing new and holds carried buys back; the daily path's `market_filter_off`). Reads only; a part that cannot
        be read is left out, never guessed."""
        out: dict = {}
        try:
            out["trading_state"] = self.trading_state().state.value
            r = self.entry_reason()
            if r is None and (held := getattr(self.daily, "reported_hold", None)) is not None:
                r = held()  # R15-APP-3, R15-APP-4: said here only, never by `entry_reason`
            if r is None and self.daily is not None:
                off = getattr(self.daily, "market_filter_off", None)
                hit = off() if off is not None else None
                if hit:
                    r = ("market_filter_off", "market filter off: " + "; ".join(
                        f"{rule} (read at the close before {session})" for rule, session in hit)
                         + ": no new buys")
            out["entry_block"], out["entry_block_why"] = (r[0], r[1]) if r is not None else (None, None)
        except Exception:
            log.exception("trading state unreadable (heartbeat)")
        p = Engine._profile_state(self)[0]
        if p is not None:  # M38 (#1906): the run's profile in force, and the market filter that holds
            ruling = Engine._profile_ruling(self)[0]
            out["profile"] = {**p.head(), "market_filter": "off" if ruling and ruling.filter_off() else "on"}
        return out



    def _restore_session(self, d: Day) -> None:
        """S40: a restart mid-session rebuilds today's risk state from the store instead of starting from zero:
        entries placed, realized P&L, the loss streak / pause and a daily stop already hit all survive."""
        trades = self.store.select("trade", {"run_id": f"eq.{d.run_id}", "order": "id.desc", "limit": "200"})
        closed = []
        for t in trades:
            if _et_date(t.get("entry_ts")) == d.day:
                d.entries += 1
            if _et_date(t.get("exit_ts")) == d.day and t.get("pnl_usd") is not None:
                closed.append(t)
        for t in sorted(closed, key=lambda t: _iso(t["exit_ts"])):
            f, pnl = t.get("features") or {}, float(t["pnl_usd"])
            d.realized_venue += float(f.get("pnl_venue", pnl))
            d.realized_shadow += float(f.get("pnl_shadow", pnl))
            d.realized_reported += pnl
            d.trades_closed += 1
            d.losses_in_row = d.losses_in_row + 1 if pnl < 0 else 0
            pl, pm = self._pause_rule()
            if d.losses_in_row >= pl:
                exit_m = int((_parse_ts(t["exit_ts"]) - d.open_utc).total_seconds() // 60)
                d.pause_until, d.losses_in_row = exit_m + pm, 0
        halts = self.store.select("halt", {"run_id": f"eq.{d.run_id}", "kind": "eq.daily_stop",
                                           "session": f"eq.{d.day}"})
        d.halted = bool(halts)
        if d.entries or closed or d.halted:
            self.store.event("session_restored", {"day": str(d.day), "entries": d.entries, "closed": len(closed),
                                                  "realized": round(d.realized_reported, 2), "halted": d.halted},
                             d.run_id)

    def _payload_refused(self, key: str, why: str) -> None:
        """QA-Ops on #545: a broker payload a path of this engine did not book (broker/payloads.py): an ERROR log
        line and one `multi_day_error` event (step `broker_payload`, a Health type) per key and reason."""
        said = self.__dict__.setdefault("_payload_said", {})
        if said.get(key) == why:
            return
        said[key] = why
        log.error("broker payload refused: %s", why)
        with contextlib.suppress(Exception):  # an alarm never stops the path
            self.store.event("multi_day_error", {"step": "broker_payload", "error": why[:200],
                                                 "action": "not booked; read again, the reconciliation shows "
                                                           "any difference"}, self._rid())

    def _rid(self) -> int | None:
        return self.run["id"] if self.run else None

    def _policy_hash(self, level: str) -> str:
        return hashlib.sha256(json.dumps(asdict(self.policies[level]), sort_keys=True).encode()).hexdigest()[:12]

    def _next_session_date(self) -> date:
        clk = self.broker.clock()
        return datetime.fromisoformat(clk["next_open"]).date()

    def level(self) -> str:
        return (self.run or {}).get("level") or "balanced"

    def policy(self) -> RiskPolicy:
        d = self.day
        if d is not None and d.rules is not None:
            return d.rules.policy  # M5: the level tightened by the owner's config, fixed at the session open
        return self.policies[self.level()]


    def _applied_config(self, run_id: int, open_utc: datetime) -> dict | None:
        """The owner's latest applied config created before this session's open (None = the level's defaults)."""
        rows = [c for c in self.store.select("config", {"run_id": f"eq.{run_id}", "status": "eq.applied"})
                if _parse_ts(c["created_at"]) < open_utc]
        return max(rows, key=lambda c: int(c["version"])) if rows else None

    def _load_rules(self, d: Day) -> None:
        """M5 S43: the owner's latest applied config created before this session's open, tightened onto the level.
        Invalid -> entries refused for the session (fail closed); management, stops and the flatten still run."""
        d.rules = defaults(self.policies[self.level()], self.level_strategies())
        try:
            c = self._applied_config(d.run_id, d.open_utc)
        except Exception as e:
            self._refuse_session(f"{CONFIG_UNREADABLE}: {type(e).__name__}")  # asked again: `retry_rules`
            return
        self._apply_rules(d, c)

    def _load_profile(self, d: Day) -> None:
        """M38 (#1907, decision 31): the run's profile version in force at this session's open (point-in-time; a
        version saved later applies from the next session). Unreadable: raises, so the session start is tried
        again every minute with buys held (never a guess). A Custom book past the hard ceilings is checked here:
        on a broker not provably paper (`profile_limits.broker_is_paper`) the session is refused (entries off, the
        level's own book manages what is held); invalid numbers are refused likewise, and so is any safety net
        switched off on such a broker (B4, #1908). A refused version stops buying only: the stops, exits, stocks and
        limits stay those of the last version that was in force (`_last_in_force`)."""
        from kaibot.engine import run_profile

        d.profile, d.profile_relaxed, d.profile_refused, d.profile_kept = None, (), False, None
        p = run_profile.read(self.store, self.run, d.open_utc)
        relaxed, why = self._judge_profile(p)
        kept = self._last_in_force() if why is not None else None
        d.profile, d.profile_relaxed, d.profile_refused, d.profile_read = p, relaxed, why is not None, True
        d.profile_kept = kept
        if why is not None:
            self._refuse_session(f"profile {p.profile_id} v{p.version}{why}" + (
                f"; no buys, and version {kept[0].version}'s stops, exits and limits hold" if kept else ""))

    def _last_in_force(self) -> tuple | None:
        """(the last version this run really ran with, its relaxed fields), read again as of that session's open, for
        a run whose newer version is refused (audit 8, round 7): a held stock never loses the stop it was bought
        with. None: no session of this run ran with a profile yet, or that version may not run here either (the
        level's own rules then). Raises when it cannot be read, as the profile itself: tried again, never a guess."""
        from kaibot.engine import run_profile

        rows = self.store.select("event", {"run_id": f"eq.{self._rid()}", "type": "eq.session_start",
                                           "order": "id.desc", "limit": "1000"})
        for r in sorted(rows, key=lambda r: int(r.get("id") or 0), reverse=True):
            b = r.get("payload") or {}
            n = (b.get("profile") or {}).get("version")
            if n is None or b.get("profile_refused", False) is not False:
                continue
            p = run_profile.read(self.store, self.run, self._session_hours(date.fromisoformat(b["day"]), "profile")[0])
            if p is None or p.version != n:
                raise run_profile.ProfileUnreadable(f"version {n} ran on {b['day']}, the answer is another one")
            relaxed, why = self._judge_profile(p)
            return (p, relaxed) if why is None else None
        return None

    def _judge_profile(self, p) -> tuple[tuple, str | None]:
        """(the book fields the profile relaxes past the hard ceilings, why it may not run on this broker or None)."""
        from kaibot.engine import profile_rules
        from kaibot.engine.profile_limits import broker_is_paper, nets_refusal, relaxed_refusal
        from kaibot.risk.gate import relaxed_fields

        if p is None:
            return (), None
        if p.custom:  # B4 (#1908): any net off, by the server's list or by the settings themselves, on paper only
            why = nets_refusal(frozenset(p.nets_in_force()), self.broker)
            if why is not None:
                return (), f": {why}"
        names = tuple(s.name for s in self.live_strategies() if s.holding is Holding.MULTI_DAY)
        try:
            rules = profile_rules.profile_rules(p, names, self.policy(), self.level(), paper=True)
            _, cap = profile_rules.daily_loss(p)  # off is a net: `nets_refusal` above
        except ValueError as e:
            return (), f" rejected: {e}"
        relaxed = tuple(dict.fromkeys(f for r in rules for f in relaxed_fields(r.builder.limits)))
        if cap is not None and cap > self.policies[self.level()].max_daily_loss_pct:
            relaxed = (*relaxed, "max_daily_loss_pct")
            if not broker_is_paper(self.broker):
                return relaxed, ": a daily loss cap above the level's needs the paper broker: the session is refused"
        hit = [w for w in (relaxed_refusal(r.builder.limits, self.broker) for r in rules) if w is not None]
        if hit:
            return relaxed, f": {hit[0]}"
        # B5 (#1909): each rule manages its own stocks, so a run changes its rule only with an empty book
        other = self._held_rules() - {r.name for r in rules}
        if p.custom and rules and other:
            return relaxed, (f": the run still holds {', '.join(sorted(other))}'s stocks: start a new run to change "
                             "the rule")
        return relaxed, None

    def _held_rules(self) -> set[str]:
        return {k[0] for k in self._md_sleeves((self.run or {}).get("id"))}

    def session_profile(self) -> tuple:
        """M38 B5 (#1909): (the run's profile in force or None, the broker is proven paper), for
        `profile_rules.profile_rules` and `profile_view`. A refused profile: the version in force before it, else
        None (the level's own rules)."""
        from kaibot.engine.profile_limits import broker_is_paper

        p = self._profile_ruling()[0]
        return (None, False) if p is None else (p, broker_is_paper(self.broker))

    def session_rule_names(self, names: Sequence[str]) -> tuple[str, ...]:
        """M38 B5 (#1909): the session's multi-day rules: the level's `names`, or the one a Custom profile names.
        When the profile was refused, the rule of the version before it, else the rule whose stocks the run holds: it
        still sells them."""
        from kaibot.engine import profile_rules

        p, _, refused = self._profile_state()
        if p is None or not names:
            return tuple(names)
        if refused:
            if (kept := self._profile_ruling()[0]) is not None:
                return profile_rules.rule_names(kept, names)
            held = sorted(self._held_rules() & set(profile_rules.RULES)) if p.custom else []
            return tuple(held) or tuple(names)
        return profile_rules.rule_names(p, names)

    def daily_loss_cap(self) -> float | None:
        """The day's loss, in percent, at which buying stops for the day (nothing of the book is sold): the session
        policy's, or a Custom profile's own number, or None when that profile switched it off (#1909; paper only).
        An owner config that tightened the level's still holds when it is smaller than the profile's number."""
        from kaibot.engine import profile_rules

        base = self.policy().max_daily_loss_pct
        p, paper = self.session_profile()
        is_set, own = profile_rules.daily_loss(p)
        lvl = self.policies[self.level()].max_daily_loss_pct
        if not is_set or (not paper and (own is None or own > lvl)):  # looser than the level's: asked at every check
            return base
        if own is None:
            return None
        return own if base >= lvl else min(own, base)

    def _profile_off_session(self, now: datetime) -> None:
        """The run's profile for the evening's decision when no session of this run was started by this process (a
        restart after the close, a new run started in the evening): the version of the session that closed (its
        open, as at a session start), or for a run that has not traded yet its version now. Read once. Raises when
        it cannot be read: the step is contained and tried again, nothing is decided on a guess."""
        from kaibot.engine import run_profile

        run, d = self.run, self.day
        if not run or run.get("profile_id") is None or (
                d is not None and d.run_id == run["id"] and d.profile_read):
            return
        closed = self._closed_cache[1] if self._closed_cache else None
        key = (run["id"], closed if run.get("started_on") else None)
        if self._off_profile is not None and self._off_profile[0] == key:
            return
        as_of = self._session_hours(closed, "profile")[0] if key[1] is not None else now
        p = run_profile.read(self.store, run, as_of)
        relaxed, why = self._judge_profile(p)
        if why is not None:
            log.error("profile %s v%s%s: no buys", p.profile_id, p.version, why)
        kept = self._last_in_force() if why is not None else None
        self._off_profile, self._off_kept = (key, p, relaxed, why is not None), kept

    def _profile_state(self) -> tuple:
        """(profile, relaxed fields, refused) in force for this run: today's session's, else `_profile_off_session`'s;
        (None, (), False) for a run without one. Never another run's. Also for a duck-typed engine (unit tests)."""
        d, run = getattr(self, "day", None), getattr(self, "run", None)
        ours = d is not None and (not run or getattr(d, "run_id", None) == run.get("id"))
        if ours and getattr(d, "profile", None) is not None:
            return d.profile, d.profile_relaxed, d.profile_refused
        off = getattr(self, "_off_profile", None)
        if off is not None and run and run.get("profile_id") is not None and off[0][0] == run.get("id") \
                and not (ours and getattr(d, "profile_read", False)):
            return off[1:]
        return None, (), False

    def _profile_ruling(self) -> tuple:
        """(the version whose stops, exits, stocks and limits hold, its relaxed fields): the one in force, or while it
        is refused the last one that was (`_last_in_force`). (None, ()): the level's own rules."""
        p, relaxed, refused = self._profile_state()
        if p is None or not refused:
            return p, relaxed
        d = getattr(self, "day", None)
        ours = d is not None and getattr(d, "profile", None) is p
        return (getattr(d, "profile_kept", None) if ours else getattr(self, "_off_kept", None)) or (None, ())

    def profile_book(self) -> tuple[tuple | None, dict | None, bool]:
        """M38 (#1907): (cache key, Custom's book settings, use the paper ceilings) for `live_daily.rules_for`.
        No profile, not Custom, nothing set, or the profile refused and none before it: (None, None, False), today's
        book exactly."""
        from kaibot.engine.profile_limits import broker_is_paper

        p, relaxed = self._profile_ruling()
        book = p.book_settings() if p is not None else None
        if not book:
            return None, None, False
        paper = bool(relaxed) and broker_is_paper(self.broker)
        return (p.profile_id, p.version, paper), book, paper

    def profile_nets_off(self) -> frozenset[str]:
        """M38 B4 (#1908): the net switches the run's Custom profile has off (run_profile.NET_SWITCHES), read at the
        open; empty without a profile, before the first session start, for every other kind, when the profile was
        refused, and whenever the broker is not proven paper (asked each time)."""
        p, _, refused = Engine._profile_state(self)
        off = p.engine_nets_off() if p is not None else frozenset()
        if not off or refused:
            return frozenset()
        from kaibot.engine import profile_limits

        return off if profile_limits.broker_is_paper(self.broker) else frozenset()

    def profile_market_filter(self) -> bool | None:
        """M38 B2 (#1906): False when the run's profile (Flexible or Custom) has the market filter off; None: the
        rule's own setting (no profile, another kind, or the filter on). Read at the open only."""
        p = self._profile_ruling()[0]
        return False if p is not None and p.filter_off() else None

    def _profile_prev_nets(self) -> set[str]:
        """The nets the run's previous session_start named off (none before its first profiled session)."""
        rows = self.store.select("event", {"run_id": f"eq.{self._rid()}", "type": "eq.session_start",
                                           "order": "id.desc", "limit": "1"})
        if not rows:
            return set()
        last = max(rows, key=lambda r: int(r.get("id") or 0))
        return set((last.get("payload") or {}).get("nets_off") or [])

    def _profile_start(self, d: Day) -> dict:
        """session_start's profile part (decision 31 guardrail 5): the profile and its version, every book field
        relaxed past the hard ceilings, every net the engine runs without (`nets_off`), and against the run's
        previous session the nets newly off (`nets_off_new`) and on again (`nets_on_again`). The save itself is
        logged by the server (`kaibot.run_profile_event`: profile_saved, safety_net_off, safety_net_on); this says
        when the engine applied it. Nets saved off that the engine does not read yet: `nets_off_not_read`. While the
        version is refused (`profile_refused`) the settings are those of the version whose exits hold
        (`profile_kept`)."""
        from kaibot.engine import run_profile

        p, prev = d.profile, self._profile_prev_nets()
        # refused: the engine runs with every switch on; what the version before it has off besides (the trend exit, a
        # limit) stays off with its other settings
        ruling = d.profile_kept[0] if d.profile_kept else None if d.profile_refused else p
        switches_ = run_profile.NET_SWITCHES | run_profile.MAIN_RUN_NETS if d.profile_refused else ()
        off = [k for k in (ruling.nets_in_force() if ruling else ()) if k not in switches_]
        out = {"profile": p.head(), "market_filter": "off" if ruling and ruling.filter_off() else "on",
               "relaxed": list(d.profile_kept[1] if d.profile_kept else d.profile_relaxed), "nets_off": off,
               "nets_off_new": sorted(set(off) - prev), "nets_on_again": sorted(prev - set(off))}
        if ruling and ruling.custom:
            out["custom"] = {k: v for k, v in ruling.settings.items() if k in run_profile.RULE_KEYS or k == "max_names"}
        if p.not_read():
            out["nets_off_not_read"] = list(p.not_read())
        if d.profile_refused:
            out["profile_refused"] = True
            if d.profile_kept:
                out["profile_kept"] = d.profile_kept[0].version
        return out

    def _apply_rules(self, d: Day, c: dict | None, late: bool = False) -> None:
        """The session's rules from the applied config `c` (None: the level's defaults). Invalid: refused."""
        lv_pol, lv_strats = self.policies[self.level()], self.level_strategies()
        d.rules = defaults(lv_pol, lv_strats)
        if c is None:
            self.market.min_adv = d.rules.min_adv_usd
            return
        uni, themes = self._universe_and_themes()
        try:
            d.rules = tighten(lv_pol, lv_strats, c.get("body") or {}, version=int(c["version"]),
                              universe=uni, themes=themes)
        except (ConfigError, ValueError) as e:
            d.rules = Rules(int(c["version"]), lv_pol, tuple(lv_strats))  # keep the version for the record
            self._refuse_session(f"config v{c['version']} rejected: {e}")
            return
        self.market.min_adv = d.rules.min_adv_usd
        self.store.event("config_applied", {"day": str(d.day), "version": d.rules.version,
                                            "config_sha": d.rules.config_sha, **({"late": True} if late else {})},
                         self._rid())

    def retry_rules(self, force: bool = False) -> str | None:
        """M10 1.25 (#536, test-eng): a session whose owner config could not be READ at its start (Supabase was
        unreachable, for example during a degraded start) reads it again, at most every `RULES_RETRY_S` (`force`:
        now). The caller asks only while the lease is ours. It is the same config the open would have read (the
        latest applied one created before this session's open: point-in-time, never a newer one), so from the next
        tick the session runs as if it had been read at the open, and every other check (the entry hours, the
        near-close send window, the risk gate, the lease) still applies. Custom tickers ('Only these') were not
        loaded at the open: they are not traded this session (said in the event). A config that is read and
        invalid is refused as at the open (its own `halt` row); one that is still unreadable stays refused, with no
        new row. Returns the session's config refusal still in force, or None when there is none."""
        d = self.day
        if d is None or not (d.refused or "").startswith(CONFIG_UNREADABLE):
            return None if d is None else d.refused  # none, or a config that was read and rejected: final today
        now = self.monotonic()
        if not force and now - self._rules_tried < RULES_RETRY_S:
            return d.refused
        self._rules_tried = now
        try:
            c = self._applied_config(d.run_id, d.open_utc)
        except Exception as e:
            log.warning("owner config still unreadable (%s): entries stay off this session", type(e).__name__)
            return d.refused
        was, d.refused = d.refused, None
        self._apply_rules(d, c, late=True)
        if d.refused:
            return d.refused
        detail = {"kind": "config", "day": str(d.day), "was": was, "version": d.rules.version}
        custom = sorted(d.rules.custom_universe())
        if custom:  # not loaded at the open (the refused session loaded none): never scanned or traded today
            detail["custom_not_loaded"] = custom
        self.store.event("halt_cleared", detail, self._rid())
        log.info("owner config v%s read again: the session's config refusal is lifted%s", d.rules.version,
                 f" (custom tickers {', '.join(custom)} were not loaded at the open: not traded today)"
                 if custom else "")
        return None

    def _custom_before_open(self, open_utc: datetime) -> dict[str, str]:
        """S68: the custom tickers of the config that will apply at `open_utc` (Only mode; none otherwise), so their
        history is loaded ahead of the open.
        Anything unreadable or invalid means none (the session open decides again and fails closed)."""
        try:
            c = self._applied_config(self.run["id"], open_utc)
            if c is None:
                return {}
            uni, themes = self._universe_and_themes()
            lv = self.level()
            return tighten(self.policies[lv], self.level_strategies(), c.get("body") or {},
                           version=int(c["version"]), universe=uni, themes=themes).custom_universe()
        except Exception:  # noqa: BLE001 - #694: open-ended (store, owner config); the session starts without them
            log.exception("custom tickers: the owner's list could not be read before the open (none backfilled)")
            return {}


    def _refuse_session(self, reason: str) -> None:
        """Entries off for this session only; stops, management and the 15:55 flatten keep running."""
        d = self.day
        d.refused = reason[:300]
        log.error("session refused: %s", reason)
        self.store.event("engine_error", {"kind": "config", "reason": d.refused}, self._rid())
        self.store.insert("halt", {"run_id": self._rid(), "kind": "config", "reason": d.refused,
                                   "session": str(d.day)}, returning=False)

    def _universe_and_themes(self) -> tuple[frozenset[str], dict[str, list[str]]]:
        if not hasattr(self, "_uni_cache"):
            import yaml

            u = yaml.safe_load((ROOT / "config" / "universe_seed.yaml").read_text())
            self._uni_cache = (frozenset(x for v in u["sectors"].values() for x in v),
                               {k: list(v["symbols"]) for k, v in (u.get("themes") or {}).items()})
        return self._uni_cache

    def _pause_rule(self) -> tuple[int, int]:
        r = self.day.rules if self.day else None
        return (r.pause_losses, r.pause_minutes) if r else (PAUSE_AFTER_LOSSES, PAUSE_MINUTES)

    # ================= the engine's clock (#994) =================
    @property
    def now(self):
        """The engine's clock, `() -> datetime`: this machine's (the `now` it was given) less the offset to the
        broker's while `clock_offset` is set (#994). Every window (the send, the entry hours, the flatten, the
        official close) and every time the engine journals is read off it. Set it with a host clock."""
        return self._engine_now

    @now.setter
    def now(self, clock) -> None:
        self._host_now = clock

    def _engine_now(self) -> datetime:
        t = self._host_now()
        c = self.__dict__.get("clock_offset")
        return t if c is None else t - timedelta(seconds=c["seconds"])

    # ================= per tick =================
    def _broker_clock(self) -> dict:
        """M9 1.10 (#435, audit M9): the broker's clock, read at every tick, and its timestamp compared with the
        host's. Every window (the near-close send, the entry hours, the flatten) is computed from the host clock; a
        Mac a few minutes slow would send the day's market orders after the close. The broker stamps its answer
        while the call is under way, so the timestamp may lie anywhere between the host's time before and after
        the call; beyond that, more than CLOCK_SKEW_MAX_S apart is a skew: `clock_skew` is set, no new order is
        sent (`entry_block`, `_may_enter`, the daily path's send) and one `clock_skew` event is written; it clears,
        with a second event, at the first tick the clocks agree. An answer without a readable timestamp counts as
        a skew (fail closed). Exits, protective stops, cancels and the flatten are not held.

        #994 (audit 3 T-11, #867): a Mac clock stepped back and left slow is not a broker fault. The
        broker's time less the monotonic clock is kept at every read (`_venue_mono`); the monotonic clock does not
        step with the wall clock. When the clocks disagree by more than CLOCK_SKEW_MAX_S but the broker's time has
        kept pace with the monotonic clock since the last read (within CLOCK_SKEW_MAX_S), it is this machine's clock
        that moved: `clock_offset` is set and the engine keeps time by the broker's clock (`now`), when this machine's
        clock is slow, by up to CLOCK_CORRECT_MAX_S. A fast one stays a skew: macOS's monotonic clock stops while the
        Mac sleeps, so a wall clock ahead of it may be a sleep, and a broker clock behind by as much would pass for a
        fast Mac. Without such a read before it (a start with the clock already off, a sleep in between, a broker
        clock that jumped) it stays a skew, as before; a skew keeps the engine's time where the last read put it.
        One `clock_skew` event ({state: ok, corrected_s}) says the correction began; the next one says when the
        clocks agree again or a skew starts."""
        host = self._host_now
        t0, m0 = host(), self.monotonic()
        try:
            clk = self.broker.clock()
        except Exception as e:  # audit 4, E-3: answered by the local calendar for this tick, when it can
            local = self._local_clock(e)
            if local is None:
                raise
            return local
        if self.__dict__.get("clock_local") is not None:
            log.warning("broker clock readable again after %s: the engine keeps time by it",
                        self.clock_local.get("since"))
            self.clock_local = None
        t1, m1 = host(), self.monotonic()
        ts = _clock_ts(clk.get("timestamp"))
        offset = had = self.clock_offset  # a skew keeps the engine's time where it was (no order goes out then)
        if ts is None:
            skew = {"state": "unreadable", "broker": str(clk.get("timestamp"))[:40], "host": t1.isoformat(),
                    "limit_s": CLOCK_SKEW_MAX_S}
        else:
            off = (t0 - ts).total_seconds() if ts < t0 else (t1 - ts).total_seconds() if ts > t1 else 0.0
            # how far the broker's time moved from the monotonic clock since the last read (0 inside the call)
            v, base = ts.timestamp(), self._venue_mono
            paced = None if base is None else (v - (base + m0) if v < base + m0 else v - (base + m1)
                                               if v > base + m1 else 0.0)
            skew = offset = None
            # only a slow clock: a wall clock that ran ahead of the monotonic one may be a sleep (macOS's monotonic
            # clock stops then), and a sleep with a broker clock as far behind would pass for a fast Mac
            paced_ok = (paced is not None and abs(paced) <= CLOCK_SKEW_MAX_S
                        and -CLOCK_CORRECT_MAX_S <= off < 0)
            # a correction under way goes on down to a second apart (no event at every tick of a clock near 5 s)
            if paced_ok and abs(off) > (CLOCK_AGREE_S if had is not None else CLOCK_SKEW_MAX_S):
                offset = {"seconds": round(off, 3), "broker": ts.isoformat(), "host": t1.isoformat(),
                          "limit_s": CLOCK_SKEW_MAX_S, "max_s": CLOCK_CORRECT_MAX_S}
            elif abs(off) > CLOCK_SKEW_MAX_S:
                offset = had
                skew = {"state": "skewed", "seconds": round(off, 1), "broker": ts.isoformat(), "host": t1.isoformat(),
                        "limit_s": CLOCK_SKEW_MAX_S,  # seconds: host minus broker (negative: the host clock is slow)
                        "monotonic": ("no earlier read to compare with" if paced is None else
                                      f"the broker's clock moved {paced:+.1f} s against it"
                                      if abs(paced) > CLOCK_SKEW_MAX_S else
                                      "agrees, but only a slow clock is corrected" if off > 0 else
                                      f"agrees, but the clocks are beyond the {CLOCK_CORRECT_MAX_S:.0f} s correction")}
            if skew is None:  # a read the engine keeps time by: the next one is compared with it
                self._venue_mono = v - (m0 + m1) / 2
        was, self.clock_skew, self.clock_offset = self.clock_skew, skew, offset
        if skew is not None and (was is None or was["state"] != skew["state"]):
            log.error("clock skew: the host clock and the broker's disagree (%s): no new orders until they agree; "
                      "set this machine's clock (System Settings, Date & Time, set automatically)", skew)
            self.store.event("clock_skew", {**skew, "action": "no new orders until the clocks agree; exits, stops "
                                                              "and the flatten go on"}, self._rid())
        elif skew is None and offset is not None and (had is None or was is not None):
            log.error("clock skew: this machine's clock is %.0f s %s the broker's and the monotonic clock confirms "
                      "the broker's: the engine keeps time by the broker's clock; set this machine's clock (System "
                      "Settings, Date & Time, set automatically)", abs(offset["seconds"]),
                      "behind" if offset["seconds"] < 0 else "ahead of")
            self.store.event("clock_skew", {"state": "ok", "corrected_s": offset["seconds"], **offset,
                                            "action": "the engine keeps time by the broker's clock (the monotonic "
                                                      "clock confirms it): orders go out in their windows; set this "
                                                      "machine's clock"}, self._rid())
        elif skew is None and offset is None and (was is not None or had is not None):
            log.warning("clock skew over: the host clock and the broker's agree again")
            self.store.event("clock_skew", {"state": "ok", "host": t1.isoformat(), "limit_s": CLOCK_SKEW_MAX_S},
                             self._rid())
        return clk

    def _local_clock(self, err: Exception) -> dict | None:
        """Audit 4, E-3: the broker's clock could not be read (a 20 s deadline, a burst of 401s from the venue's
        front end). Before, the tick raised: no sync, no send and no sale that minute, and three such minutes set
        the `engine_errors` halt, which five clean ticks cleared: most of the seven-minute send window.

        Now the tick goes on with the clock answered by the engine's local NYSE calendar, the table the engine
        already uses when the broker's calendar is unreadable (#746: live_daily.local_session / local_hours, the
        local early closes): open or closed now, the next open and close, in Alpaca's shape, with no timestamp
        (`source: local`). The engine's own time stays as the last good read left it (`clock_offset`; a skew set
        by an earlier read stays: no new order while it lasts, `_clock_block`), so the windows are read off the
        same clock as before. Sales go out as always; buys under the rules they always had (data, lease, the
        pre-send gate). The tick is marked: `clock_local` (the heartbeat says "clock from local table") and one
        `calendar_local` event per session (step `clock`). A tick that went on this way did not fail, so the
        error streak behind `engine_errors` never counts it.

        None (the caller raises the broker's error, as before) when the open orders cannot be read either (not the clock
        alone: the whole venue or the network is down), outside the local calendar's years, or when no session
        follows within ten days."""
        from kaibot.engine.live_daily import local_hours, local_session

        # Only while the rest of the venue answers: one read of the open orders. When that fails too (the host's network
        # is down, the venue is out), the tick raises the clock's error as before and counts toward `engine_errors`
        # (the outage drills: a full outage halts exactly as it always did)
        try:
            self.broker.open_orders()
        except Exception:
            return None
        now = self.now()
        ny = _et()
        today = now.astimezone(ny).date()
        if local_session(today) is None:
            return None
        cur = local_hours(today)
        is_open = cur is not None and cur[0] <= now < cur[0] + timedelta(minutes=cur[1])
        nxt, d = (cur if cur is not None and now < cur[0] else None), today
        while nxt is None and d < today + timedelta(days=10):
            d += timedelta(days=1)
            nxt = local_hours(d)
        if nxt is None:
            return None
        close = cur if is_open else nxt
        why = f"{type(err).__name__}: {err}"[:160]
        if self.__dict__.get("clock_local") is None:
            log.error("broker clock unreadable (%s): the tick goes on with the clock from the local NYSE calendar "
                      "(market %s)", why, "open" if is_open else "closed")
            self.clock_local = {"since": now.isoformat(), "error": why}
        self.clock_local["error"] = why
        self.calendar_local(today, why, step="clock")  # one `calendar_local` event per session; never raises
        return {"timestamp": None, "is_open": bool(is_open), "source": "local",
                "next_open": nxt[0].astimezone(ny).isoformat(),
                "next_close": (close[0] + timedelta(minutes=close[1])).astimezone(ny).isoformat()}

    def _clock_block(self) -> str | None:
        s = self.clock_skew
        if s is None:
            return None
        if s["state"] == "unreadable":
            return "clock skew: the broker's clock gave no timestamp to compare with"
        return (f"clock skew: this machine's clock is {abs(s['seconds']):.0f} s "
                f"{'behind' if s['seconds'] < 0 else 'ahead of'} the broker's")


    def tick(self) -> dict:
        """One pass (`_tick`). #551: a damaged journal entry read anywhere in it stops it with JournalCorrupt, also
        when a broad handler on the way caught the error: the main loop then writes `engine_error`, stops and exits
        with code 4 (docs/ops/ledger.md, "Checksums"). The book's loop and the intraday path (engine/intraday_legacy.py,
        which overrides `_tick`) both run under this check."""
        self._journal_intact()
        try:
            st = self._tick()
        except Exception as e:
            self._journal_intact(cause=e)
            raise
        self._journal_intact()
        return st

    def _journal_intact(self, cause: BaseException | None = None) -> None:
        """#551: raise the damage the journal found (Journal.damage), if any."""
        damage = getattr(self.journal, "damage", None)
        if damage is not None:
            raise JournalCorrupt(str(damage)) from (cause or damage)

    def _tick(self) -> dict:
        """One pass of the multi-day book's loop (M10 1.19, #444): engine/book_loop.py."""
        return book_loop.tick(self)

    def _tick_closed(self, clk: dict, now: datetime) -> dict:
        """A tick with the market closed: the day is finalised, the rules decide for the next session, the next
        session is prepared. The same for the book's loop and for the intraday path."""
        self._md_exits_closed()  # M9 1.9: a flatten sale that filled before the close is booked after it too
        self._daily_step("sync", lambda: self.daily.sync())  # #206: the closing auction's fills, before the close
        self._retry_failed_reconcile()  # #1420: a failed check is retried after the close too
        if self.day and not self.day.finalized:
            self._sync_orders()
            self._finalize_day()
        elif self.day is None:
            self._finalize_missed(now)  # S77 (audit D8): a restart after the close still closes the day
        self._missing_close_rows()  # R10-ENGINE-2: a close in the journal whose rows were never written
        self._official_closes(now)  # W-1 / W-5: the provisional close marked again at the official closes
        self._close_ended_runs(now)  # R3-ENGINE-1: the last session of a run that ended before its close
        self._late_actions_closed(now)  # #822: a late split or spin-off is booked after the close too
        self._daily_step("after_close", lambda: self._daily_after_close(now))  # #206: decide for the next session
        if getattr(self.daily, "review", None) is not None:  # #131: off by default (review None)
            self._daily_step("preopen", lambda: self.daily.preopen())  # the pre-open review, from 08:30 ET
        self._maybe_prepare(clk, now)
        return self._daily_status({"state": "market_closed", "next_open": clk.get("next_open"),
                                   "account_clean": self.account_clean})

    # ---- M10 1.19 (#444): the intraday path (engine/intraday_legacy.IntradayEngine) adds its steps around the book's;
    # #694: its hooks are defined there only, and called here only when `self.intraday`. These two run on both.
    def _roomflow(self, room, pack_fn):
        """The agent room reviews intraday candidates only: without the intraday path there is none."""
        if room is not None:
            log.warning("the agent room is not built: no intraday rule is enabled (config/profiles.yaml "
                        "`intraday.enabled`)")
        return None

    def _restore_positions(self) -> None:
        """Without the intraday path the engine holds no `Pos`: its book is the ledger's multi-day sleeves. An open
        intraday trade left in the store (the intraday path was switched off while it held something) is not
        managed here: its shares are at the venue and not in the multi-day book, so the account guard below finds
        them, says so (`account_not_clean`) and blocks every buy until the account is clean (fail closed)."""
        self.pos = Positions()
        if not self.run:
            return
        left = sorted({str(t.get("symbol")) for t in self.store.open_trades(self.run["id"])})
        if left:
            log.error("open intraday trades in the store (%s) and no intraday rule is enabled: they are not "
                      "managed by this engine. Close them at the broker, or start with `intraday.enabled: true` "
                      "(config/profiles.yaml) until they are flat", ", ".join(left))

    def _md_send_steps(self, d: Day, sync: bool = False) -> None:
        """The daily path's steps of a minute: its order sync (`sync`: when they run first in the tick), the pre-open
        review and the send. Each is contained (`_daily_step`): a failure never stops the tick."""
        if sync:
            self._daily_step("sync", lambda: self.daily.sync())  # #206: the daily path's orders and fills
        if getattr(self.daily, "review", None) is not None:  # #131: off by default (review None)
            self._daily_step("preopen", lambda: self.daily.preopen())  # 09:30: the review before the send window
        if self._cmd_waiting:
            # Triage 6 (soak 49376274106): a pending "Flatten and stop" (or new run) is selling the book. The send
            # stands down: its target pass would cancel the flatten's sale as an order against a carry target, every
            # pass to the window's end (8 sales for one sleeve; with the window to the close, carried overnight).
            # No reconcile cancels, no top-ups, no carry targets; the sync above still books the fills.
            self._order_refusals()
            return
        self._daily_step("send", lambda: self.daily.send(d.day))  # #206, #333: near-close orders, 15:50-15:57 ET
        self._order_refusals()

    def _order_refusals(self) -> None:
        """Audit 4, E-4: an order the venue refused for its own fault (400, 404, 405, 422: an asset not found or not
        active, a bad quantity; `OrderManager.refusals`) is final, never "lost": one ERROR line and one
        `multi_day_error` event (step `order_refused`, critical: the alarm) per order and process. A refused SALE is
        tried again under a new id at every pass (a flatten: every minute), so it is said once per stock and session
        (R24-ENGINE-1: 360 pushes in one day). Never raises."""
        om = getattr(self.daily, "om", None) if self.daily is not None else None
        got = getattr(om, "refusals", None)
        if not got:
            return
        said = self.__dict__.setdefault("_refusals_said", set())
        for coid, why in sorted(got.items()):
            r = om.orders.get(coid)
            sale = r is not None and r.side == "sell"
            key = (r.symbol, r.session) if sale else coid
            if key in said:
                continue
            said.add(key)
            log.error("order refused by the venue for its own fault: %s %s", coid, why)
            with contextlib.suppress(Exception):  # an alarm never stops the path
                self.store.event("multi_day_error", {
                    "step": "order_refused", "coid": coid, "error": why[:200],
                    **({"symbol": r.symbol, "side": r.side} if r is not None else {}),
                    "action": "the venue refused this sale itself (not a lost order): it is tried again while it is "
                              "due, and this is said once a day; check the symbol at the broker" if sale else
                              "the venue refused this order itself (not a lost order): it is not sent again "
                              "today; check the symbol at the broker"}, self._rid())

    def data_block(self, symbol: str, index: bool = True) -> str | None:
        """M12 3.11 (#473): why the minute-bar data checks block a new position in `symbol` now (None: they do
        not). Always None unless KAIBOT_DATA_CHECKS_BLOCK is on (`LiveMarket.data_block`); a market without the
        checks (a replay's) never blocks. Never blocks a sale, a stop or a flatten: only entries ask."""
        fn = getattr(self.market, "data_block", None)
        if fn is None:
            return None
        try:
            why = fn(symbol, index=index)
        except Exception as e:  # noqa: BLE001 - fail closed: an entry is not opened on data nobody could check
            return f"data checks failed ({type(e).__name__})"
        return why if isinstance(why, str) and why else None

    def _data_status(self, st: dict, fresh: bool) -> dict:
        """QA-Ops (#484): a failed market-data read is no loop error any more, so the heartbeat says it itself
        (`market_data`), every minute it lasts."""
        cl = self.__dict__.get("clock_local")
        if cl is not None:  # audit 4, E-3: this tick's clock came from the local calendar
            st = {**st, "clock": f"clock from local table (broker clock unreadable: {cl['error']})"[:200]}
        return st if fresh else {**st, "market_data": f"read failed: {getattr(self, '_market_error', None)}"[:160]}

    def _market_update(self, now: datetime) -> bool:
        """M9 1.5 (audit M3): the minute's market-data read, which no longer stops the tick. A failed read leaves
        the bars as they were: the multi-day steps, the order sync, the drift check, the risk halts and the time
        flatten go on, and no intraday entry is scanned that minute (the caller). One `engine_error` event per
        distinct failure (step `market_update`), not one a minute. Returns whether the read worked."""
        try:
            self.market.update(now)
        except Exception as e:
            why = f"{type(e).__name__}: {e}"[:200]
            if getattr(self, "_market_error", None) == why:
                log.warning("market data: the minute read is still failing: %s", why)
                return False
            self._market_error = why
            log.exception("market data: the minute read failed (the tick goes on without new bars)")
            try:
                self.store.event("engine_error", {"step": "market_update", "error": why}, self._rid())
            except Exception:  # the event must never be what stops the tick
                log.exception("market data: the engine_error event was not written")
            return False
        self._market_error = None
        return True

    def _calendar_alerts(self, today: date) -> None:
        """M9 1.17 (#442): the two calendars someone extends by hand every autumn, announced CALENDAR_ALERT_DAYS
        before they run out, at every session start until they are extended (one `calendar_expiring` event and an
        ERROR log line each, once per session):

        - `macro_calendar`: `covers_until` of config/macro_calendar.yaml. After it every session halts new entries
          (`calendar_stale`), multi-day buys included.
        - `deadman_holidays`: the last row of `kaibot.market_calendar_exception` (migration 0017), read from
          Supabase. After it the off-box dead-man knows no holiday and no early close.
        - `sp500_change_log` (audit 3, #847, E-8): the S&P 500 change log the daily-data check `universe_stale`
          reads, when that check blocks buys here. Its `until` is the last day it passes (newest row + 94 days: it
          blocks from 95); announced from the log's 45th day (`entry_checks.UNIVERSE_WARN_DAYS`), not 30 days
          before (Product, #847).

        An alert only: nothing is halted or blocked here. A table that cannot be read, or has no row, is not an
        expiry: it is logged and read again at the next session start; the session starts either way."""
        ends: dict[str, tuple[date | None, str]] = {
            "macro_calendar": (self.calendar_until, "extend config/macro_calendar.yaml (next year's FOMC and CPI "
                               "dates) and move covers_until: after it every session halts new entries")}
        try:
            rows = self.store.select("market_calendar_exception", {"select": "day"})  # a few dozen rows
            days = [date.fromisoformat(str(r["day"])[:10]) for r in rows or [] if r.get("day")]
            ends["deadman_holidays"] = (max(days) if days else None, "add next year's holidays and early closes to "
                                        "kaibot.market_calendar_exception (docs/ops/failsafe.md): after its last "
                                        "row the dead-man knows no holiday and no early close")
        except Exception as e:
            log.warning("calendar check: the dead-man's holiday table could not be read (%s); read again at the "
                        "next session start", f"{type(e).__name__}: {e}"[:160])
        windows = {"sp500_change_log": self._change_log_alert(ends)}
        seen = getattr(self, "_calendar_alerted", None)
        if seen is None:
            seen = self._calendar_alerted = set()
        for name, (until, action) in ends.items():
            if until is None or (until - today).days > windows.get(name, CALENDAR_ALERT_DAYS) or (name, today) in seen:
                continue
            seen.add((name, today))
            left = (until - today).days
            log.error("calendar expiring: %s ends %s (%s): %s", name, until,
                      f"in {left} days" if left >= 0 else f"{-left} days ago", action)
            try:
                self.store.event("calendar_expiring", {"calendar": name, "until": str(until), "days_left": left,
                                                       "action": action}, self._rid())
            except Exception:  # the alert must never be what stops the session start
                log.exception("calendar_expiring event not written")

    def _change_log_alert(self, ends: dict) -> int:
        """#847: add the S&P 500 change log to `ends` when the multi-day path's daily-data checks block on
        `universe_stale`; returns its alert window in days. A log that cannot be read is logged and left out (the
        check itself fails closed when a buy asks)."""
        from kaibot.ingest import entry_checks as ec

        window = ec.UNIVERSE_MAX_AGE_DAYS - ec.UNIVERSE_WARN_DAYS
        chk = getattr(getattr(self, "daily", None), "entry_checks", None)
        if chk is None or "universe_stale" not in getattr(chk, "blocking", ()):
            return window
        limit = int(getattr(chk, "max_universe_age_days", ec.UNIVERSE_MAX_AGE_DAYS))
        try:
            got = ec.change_log_expiry(chk.changes, limit)
        except Exception as e:  # noqa: BLE001 - an alert must never stop the session start
            log.warning("calendar check: the S&P 500 change log could not be read (%s)",
                        f"{type(e).__name__}: {e}"[:160])
            return window
        if got is not None:
            ends["sp500_change_log"] = (got[0] - timedelta(days=1), (
                f"enter the S&P 500 index changes since {got[1]} in src/kaibot/ingest/sp500/supplement.csv, or a row "
                "with nothing added or removed if a check found none (docs/ops/pit_universe.md): from "
                f"{got[0]} the daily-data check universe_stale blocks every buy"))
        return limit - ec.UNIVERSE_WARN_DAYS

    def _maybe_prepare(self, clk: dict, now: datetime) -> None:
        """Load history ahead of the open (the first load takes a few minutes; later ones are incremental)."""
        if self.run is None:
            return
        nxt = datetime.fromisoformat(clk["next_open"])
        if timedelta(0) < nxt - now <= timedelta(minutes=45) and self.market.day != nxt.date():
            open_utc, _ = self._session_hours(nxt.date(), "prepare")
            self.market.set_custom(self._custom_before_open(open_utc))  # S68: backfill custom tickers before the open
            self.market.prepare_day(
                nxt.date(),
                open_utc,
                progress=lambda n, tot: self.on_progress(self._daily_status(
                    {"state": "preparing", "note": f"loading price history {n}/{tot}"}
                )),
            )

    def calendar_local(self, day: date, why: str, step: str = "sessions") -> None:
        """#746: a read of the broker's calendar failed and the local NYSE calendar answered for `day`
        (live_daily.local_session / local_hours). One `calendar_local` event per session (the ET date of now) and
        process, whichever read it was; the log says it at every new day asked. Never raises."""
        today = self.now().astimezone(_et()).date()
        said = getattr(self, "_calendar_local_said", None)
        if said is None:
            said = self._calendar_local_said = set()
        if (today, day) not in said:
            said.add((today, day))
            log.warning("broker calendar unreadable for %s (%s): the local NYSE calendar answers (%s)", day, why, step)
        if today in said:
            return
        said.add(today)
        try:
            self.store.event("calendar_local", {"day": str(today), "asked": str(day), "step": step, "error": why,
                                                "action": "the session's days and hours come from the engine's "
                                                          "local NYSE calendar until the broker's reads again"},
                             self._rid())
        except Exception:
            log.exception("calendar_local event not written")

    def _session_hours(self, day: date, step: str) -> tuple[datetime, int]:
        """(open UTC, regular minutes) of `day` from the broker's calendar; #746: when that read raises, from the
        local NYSE calendar (journalled once, `calendar_local`). A day the local calendar has no session for, or
        outside its years, raises the broker's error as before. A broker answer (a row, or none) is never
        overruled."""
        try:
            cal = self.broker.calendar(str(day))
        except Exception as e:
            from kaibot.engine.live_daily import local_hours

            hours = local_hours(day)
            if hours is None:
                raise
            self.calendar_local(day, f"{type(e).__name__}: {e}"[:160], step)
            return hours
        return session_minutes(cal, day)

    def _start_day(self, now: datetime) -> None:
        today = now.astimezone(_et()).date()
        open_utc, n_min = self._session_hours(today, "session_start")
        if self.run["status"] == "scheduled":
            self._set_run_status("running")
        if not self.run.get("started_on"):  # audit 6, E26-11: also for a run paused or resumed before its first
            self.store.update("run", {"id": self.run["id"]}, {"started_on": str(today)})  # session
            self.run = {**self.run, "started_on": str(today)}
        segs = self.store.select(
            "segment",
            {
                "run_id": f"eq.{self.run['id']}",
                "from_session": f"lte.{today}",
                "order": "from_session.desc,id.desc",
                "limit": "1",
            },
        )
        if segs and segs[0]["level"] != self.run.get("level"):
            self.store.update("run", {"id": self.run["id"]}, {"level": segs[0]["level"]})
            self.run["level"] = segs[0]["level"]
        start_eq = self._start_equity()  # S77: yesterday's mark-to-market close (audit B1 item 5)
        base = intraday_equity(start_eq, self._book_pnl_at_start())  # #206: without the multi-day book's P&L
        self.peak = max(float(self.run.get("peak_equity") or base), base)
        # #1532 (audit 6, E16-3): a start of today that failed part-way is run again from the top on a fresh Day
        # (`_restore_session` adds onto it). What the failed attempt booked once is kept: a dividend booked then is
        # not booked again (the ledger dedupes it), so its share of today's equity moves over
        prev = self.day if self.day is not None and self.day.day == today and not self.day.started else None
        self.day = Day(self.run["id"], today, open_utc, n_min, start_eq, started=False)
        if prev is not None:
            self.day.adjust = prev.adjust
        elif (b := self.ledger.book(self.run["id"])) is not None:
            # R10-ENGINE-1: dividends booked since the last close (before a restart, or in the evening) are in the
            # book's P&L and not in the start equity: without them here the run would show a loss that is none
            self.day.adjust = b.day_dividends
        self._start_tried = self.now()
        try:
            self._start_steps(today, open_utc, n_min, start_eq)
        except JournalCorrupt:
            raise
        except Exception as e:  # noqa: BLE001 - said, buys held (`entry_reason`), tried again next minute
            why = f"{type(e).__name__}: {e}"[:200]
            log.exception("session start of %s failed part-way: tried again next minute", today)
            if getattr(self, "_start_error_said", None) != (today, why):
                self._start_error_said = (today, why)
                with contextlib.suppress(Exception):
                    self.store.event("engine_error", {
                        "step": "session_start", "day": str(today), "error": why,
                        "action": "buys wait until the session start completes; sales go on; tried again "
                                  "every minute"}, self._rid())
            return
        self.day.started = True
        self._missing_close_rows()  # R10-ENGINE-2: an earlier close's, after a start in an open session

    def retry_start_day(self, now: datetime) -> None:
        """#1532 (audit 6, E16-3): today's session start failed part-way: run it again, at most once a minute."""
        last = getattr(self, "_start_tried", None)
        if last is not None and timedelta(0) <= now - last < timedelta(seconds=START_RETRY_S):
            return
        self._start_day(now)

    def _start_steps(self, today: date, open_utc: datetime, n_min: int, start_eq: float) -> None:
        """The session start's steps after its Day is built (`_start_day`). Raises: the start is then tried again."""
        self._load_rules(self.day)
        self._load_profile(self.day)  # M38 (#1907): after the owner config (a refusal of either holds the entries)
        self._restore_session(self.day)
        self._corporate_actions(today)
        self._account_fees(today)  # #238: before the account check and the reconciliation below
        # S68: custom tickers are loaded only in 'Only these' mode (decision 12); All / Prefer = the catalogue alone
        custom = self.day.rules.custom_universe() if self.day.rules and not self.day.refused else {}
        if self.market.set_custom(custom):  # S68: the custom list changed since the history was loaded
            self.market.day = None
        if self.market.day != today:
            self.on_progress(self._daily_status({"state": "preparing",
                                                 "note": "loading price history (a few minutes the first time)"}))
            self.market.prepare_day(
                today,
                open_utc,
                progress=lambda n, tot: self.on_progress(self._daily_status(
                    {"state": "preparing", "note": f"loading price history {n}/{tot}"}
                )),
            )
        if self.intraday:  # M10 1.19: the owner's custom tickers (intraday rules only)
            self._vet_custom(self.day)
        for p in self.pos.values():  # intraday positions opened on an earlier session are closed at the first tick
            p.carried = (flatten_at_close(_holding(p.strategy)) and bool(p.entry_ts)
                         and datetime.fromisoformat(p.entry_ts).astimezone(_et()).date() < today)
        if getattr(self, "_halt_reset_day", None) != today:  # #1532: once a day; a retry keeps a halt raised since
            if self.kill:
                self.store.event("halt_cleared", {"kind": self.kill, "day": str(today)}, self._rid())
            self.kill, self.error_streak, self.clean_ticks = None, 0, 0
            self._halt_reset_day = today
        self._check_recent_stops(today)
        if self.calendar_until is not None and today > self.calendar_until:
            self.store.event("calendar_stale", {"day": str(today), "covers_until": str(self.calendar_until),
                                                "action": "update config/macro_calendar.yaml"}, self._rid())
            self._halt_entries("calendar_stale", f"event calendar ends {self.calendar_until}")
        self._calendar_alerts(today)  # M9 1.17: said 30 days before, not found out on 1 January
        # #333: the daily path's near-close orders can fill while the engine is down (a restart inside 15:50-16:00):
        # their fills are booked before the account check and the reconciliation compare the ledger with the venue
        self._daily_step("sync", lambda: self.daily.sync(force=True))
        self.check_account()
        self._startup_reconcile("session_start")  # S78: run again, never reset
        # #133 (decision 15 section 11): a multi-day rule with a Gate B verdict (an experiment that failed it) is
        # named in the journal and the heartbeat so the dashboard labels it. Absent for intraday-only sessions.
        self.experiments = self._experiments()
        start = {"day": str(today), "start_equity": start_eq, "level": self.level(), "minutes": n_min}
        if self.experiments:
            start["experiments"] = self.experiments
        if self.day.profile is not None:  # M38 (#1907, decision 31 guardrail 5): the profile and every net off
            start.update(self._profile_start(self.day))
        self.store.event("session_start", start, self._rid())
        if hasattr(self.daily, "say_retired"):
            self._daily_step("retired", lambda: self.daily.say_retired(today))
        self._log_market_alarm(today)

    def _log_market_alarm(self, today: date) -> None:
        """S103 (#377): one `market_alarm` event per session start; any failure is a `market_alarm_error` event."""
        if self.market_alarm is None:
            return
        try:
            self.store.event("market_alarm", self.market_alarm(today, self.now()), self._rid())
        except Exception as e:  # noqa: BLE001 - a notice must never stop a session
            log.warning("market alarm failed: %s", type(e).__name__)
            try:
                self.store.event("market_alarm_error", {"day": str(today), "error": f"{type(e).__name__}: {e}"[:200]},
                                 self._rid())
            except Exception:  # noqa: BLE001
                log.exception("market alarm error event failed")

    def _start_equity(self) -> float:
        b = self.ledger.book(self.run["id"])
        if b is not None and not b.closes and b.first is not None:
            # R11-ENGINE-1: a restart before the first close: as the run began, for what was booked since is counted on
            # top of it (`equity_now`), as after a close
            return b.first[0]
        se = self.ledger.start_equity(self.run["id"])
        return se if se is not None else float(self.run["amount_usd"]) + self.store.run_realized(self.run["id"])

    def _md_positions_after_fills(self, today: date) -> None:
        """#333 (QA-Ops second key): the near-close orders fill from 15:50 ET, before the fail-safes' flatten window
        (watchdog 15:55, dead-man 15:56-16:00). The dead-man (migration 0019/0022) counts as multi-day only the
        shares in the last session's `ledger_position` rows; without today's rows a buy that filled at 15:5x would
        be taken for intraday shares and sold if the engine then went silent. So once daily-path fills are booked,
        today's rows are written from the ledger as it stands, plus the shares today's daily buys may still add
        (`_md_rows`; the close overwrites them). Never raises."""
        if not getattr(self, "_md_filled", False) or self.daily is None or self.run is None:
            return
        self._md_filled = False
        try:
            self._md_rows(today, "daily-path fills booked")
        except Exception as e:  # the next booked fill writes them again; the close writes them in any case
            self._md_filled = True
            log.exception("ledger_position rows after the daily fills not written")
            self.store.event("multi_day_error", {"step": "positions_after_fills",
                                                 "error": f"{type(e).__name__}: {e}"[:200]}, self._rid())

    def _md_positions_planned(self, today: date, strategy: str, planned: Mapping[str, int]) -> None:
        """Follow-up of #333 (the window QA-Ops left open on #337): called by the daily path just before its buys go
        out. Today's rows are written with each planned buy at its target shares, so a fill that lands after the
        engine died (nobody books it) is multi-day shares to the dead-man too. Raises (the caller reports it)."""
        if self.daily is None or self.run is None:
            return
        # QA-Ops on #342: the plan is kept for the session, so a rewrite after another sleeve's fill (`_md_rows`
        # without a plan) never drops a planned buy the target loop sends on a later tick (the send hook runs once
        # per rule and session). The close forgets it (`_close_ledger`). R47-WEB-1: of this run only (a new run may
        # start in the same session)
        of, kept = getattr(self, "_md_plan", (None, {}))
        plan = dict(kept) if of == (today, self._rid()) else {}
        for sym, q in planned.items():
            plan[(strategy, sym)] = max(plan.get((strategy, sym), 0.0), float(q))
        self._md_plan = ((today, self._rid()), plan)
        self._md_rows(today, "daily-path buys about to be sent", plan)

    def _md_pending(self, today: date) -> dict[tuple[str, str], float]:
        """Shares today's daily-path buys may still add to their sleeves: an open order's unfilled rest, a finished
        order's fills the ledger has not booked yet (`OrderManager.settling`)."""
        om = getattr(self.daily, "om", None)
        out: dict[tuple[str, str], float] = {}
        for r in list(om.orders.values()) if om is not None else []:
            if r.session != str(today) or r.side != "buy" or r.purpose == "stop":
                continue
            left = (r.qty - r.booked) if r.open else (r.cum - r.booked)
            if left > 1e-9:
                out[(r.strategy, r.symbol)] = out.get((r.strategy, r.symbol), 0.0) + left
        return out

    def _md_still_planned(self, today: date, planned: Mapping[tuple[str, str], float] | None) -> Mapping | None:
        """R47-WEB-1: while the whole book is being sold ("Sell everything", a new run, the book's own end line) no
        buy goes out any more, so a planned buy counts no longer: it brought a stock back that had just been sold, as
        a holding opened today. What the venue may still fill or has filled unbooked is in `_md_pending`. Kept: a buy
        of today called lost, a guess the venue may still fill (as `commands._om_unsettled`)."""
        if not planned or not (self._cmd_waiting or self.daily.account.book_ended()):
            return planned
        om = getattr(self.daily, "om", None)
        lost = {(r.strategy, r.symbol) for r in (om.orders.values() if om is not None else ())
                if r.session == str(today) and r.side == "buy" and str(r.state) == "rejected"
                and str(r.reason or "").startswith("lost")}
        return {k: q for k, q in planned.items() if k in lost}

    def _md_rows(self, today: date, why: str, planned: Mapping[tuple[str, str], float] | None = None) -> None:
        """Today's ledger_position rows for the fail-safes, mid-session: each sleeve at its booked shares plus what
        today's daily buys may still add, at least a planned buy's target; a planned buy of a stock not held yet
        gets its own unpriced row. A row of today for a sleeve with no such shares is zeroed. The fail-safes never
        keep more than the broker holds, and the close overwrites every row of the day."""
        b = self.ledger.book(self._rid())
        if b is None:
            return
        if planned is None:  # QA-Ops on #342: the session's planned buys (`_md_positions_planned`) still count
            of, kept = getattr(self, "_md_plan", (None, {}))
            planned = kept if of == (today, self._rid()) else None
        planned = self._md_still_planned(today, planned)
        want = {k: sl.qty for k, sl in b.sleeves.items() if sl.qty > 1e-9}
        for k, q in self._md_pending(today).items():
            want[k] = want.get(k, 0.0) + q
        for k, q in (planned or {}).items():
            want[k] = max(want.get(k, 0.0), float(q))
        self._write_positions(b, today, why=why, qty=want)
        for r in self.store.select("ledger_position", {"run_id": f"eq.{b.run_id}", "session": f"eq.{today}"}):
            if (r["strategy"], r["symbol"]) not in want and float(r.get("qty") or 0) != 0:  # sold since
                self._position_row({**r, "qty": 0.0, "priced": False})  # #1117: and its stop cleared

    def _check_recent_stops(self, today: date) -> None:
        """Three daily stops within STOPS_WINDOW_DAYS pause the run until the owner resumes it.

        R1-ENGINE-1: the stops a pause already named were answered by the Resume after it: they alone never pause the
        run again, at a restart, a later session start or on another machine (the `halt` rows are copied there). One
        new daily stop with three or more still inside the window does. New: of a later session than the last pause,
        or of its session and written after it."""
        rows = self.store.select("halt", {"run_id": f"eq.{self.run['id']}", "kind": "in.(daily_stop,three_stops)"})
        if self.daily_loss_cap() is None:  # #1909: switched off, so stops of earlier days do not pause the run
            return
        lo = today - timedelta(days=STOPS_WINDOW_DAYS)
        first: dict[str, tuple] = {}
        paused = ("",)
        for i, r in enumerate(rows):
            if not r.get("session"):
                continue
            ts = sent_at(r.get("ts"))
            at = (str(r["session"]), ts.timestamp() if ts else 0.0, i)
            if r["kind"] == "three_stops":
                paused = max(paused, at)
            else:
                first[at[0]] = min(first.get(at[0], at), at)
        recent = sorted(s for s in first if lo <= date.fromisoformat(s))
        if len(recent) < STOPS_TO_PAUSE or not any(first[s] > paused for s in recent):
            return
        reason = f"{len(recent)} daily stops since {lo}: paused until you resume"
        # the pause before its record: a crash in between leaves the run paused, never a record that reads as a pause
        # the owner has ended; the next start (the same reason) then writes the record
        if self.run["status"] == "running" or (self.run["status"] == "paused"
                                               and self.run.get("end_reason") == reason):
            self._set_run_status("paused", reason)
            self.store.insert("halt", {"run_id": self._rid(), "kind": "three_stops", "reason": reason,
                                       "session": str(today)}, returning=False)
            self.store.event("run_paused", {"reason": reason, "sessions": recent}, self._rid())

    def equity_now(self, now: datetime | None = None) -> tuple[float, float]:
        """(the equity, its unrealised part) at `now`, the tick's one time for every price's age."""
        d, now = self.day, now or self.now()
        unreal = 0.0
        for p in self.pos.values():
            if p.status == "open" and p.fill is not None:
                base = self._basis(p)
                last = self.market.last_close(p.symbol) or base
                unreal += (last - base) * p.qty
        for (_, sym), sl in self._md_sleeves().items():  # S80: multi-day sleeves, from the last close mark (the gap
            base = sl.mark if sl.mark is not None else sl.avg_cost  # since that close counts: audit B1 item 4)
            # A3 D2: a bar over 15 minutes old gives way to the broker's price
            last = self._md_live(sym, self._close_base(sl), now)[0]
            unreal += (last - base) * sl.qty
        # audit 6, E46-1 and R11-ENGINE-1: what the multi-day fills and corporate actions since the last close changed
        # at its marks, and the venue's own fees since then, from the ledger (not the Day)
        rid = self._rid() or d.run_id
        b = self.ledger.book(rid) if rid is not None else None
        md = self._md_day(b)[2] + (b.day_fees if b is not None else 0.0)
        return d.start_equity + d.realized_reported + unreal + d.adjust + md, unreal

    def _risk_halts(self, m: int, eq: float, now: datetime | None = None) -> None:
        if self.run is None:
            # S74b (#137): the run has ended (run drawdown) and its flatten is out; until the closes are booked the
            # engine only manages them. Nothing to halt any more: a second pass wrote the halt again and raised.
            return
        d, pol = self.day, self.policy()
        self._md_blind_check(eq, now)  # A3 D2: holdings nobody can price now hold new buys
        cap = self.daily_loss_cap()  # the level's, or a Custom profile's own (#1909)
        b = self.ledger.book(self._rid())
        # R22-ENGINE-1: a start equity that a split booked late made too low is put right; one it made too high is left
        # (new buys stop sooner, and the day's sizes come from that same close)
        start = d.start_equity + max(b.late_split_value() if b is not None else 0.0, 0.0)
        if cap is not None and not d.halted and eq <= start * (1 - cap / 100):
            # S80 (#120): the day's change in mark-to-market equity, overnight gaps included. Entries are blocked;
            # intraday sleeves are flattened as before, multi-day sleeves keep their protective stops.
            self.flatten_all("daily_stop")
            d.halted = True
            kept = sorted({k[1] for k in self._md_sleeves()})
            self.store.insert(
                "halt",
                {"run_id": self._rid(), "kind": "daily_stop",
                 "reason": f"day P&L reached -{cap}%"
                           + (f"; entries blocked, multi-day positions keep their stops: {', '.join(kept)}"
                              if kept else ""),
                 "session": str(d.day)},
                returning=False,
            )
        # #206: with the live daily path the multi-day book has its own run end (`_book_end_check`), and the run's
        # intraday end (unchanged: RiskPolicy.run_drawdown_end_pct, the same formula) is measured without the book's
        # P&L. Without the daily path the book's P&L is 0 and this is exactly the check it always was.
        book_pnl = self._book_pnl(now=now)  # at the time `eq` was read
        checked, unconfirmed = self._book_pnl_checked()  # M9 1.1: the book's end on confirmed prices only
        self._book_end_check(checked, unconfirmed=unconfirmed)
        eq_i = intraday_equity(eq, book_pnl)
        if not math.isfinite(eq_i):
            # audit 6, R6-5: a NaN never reaches the peak (max() would keep it NaN for good, and every check after it
            # would read "not ended"); this check is skipped, said once per day, and the next finite reading counts
            key = str(self.now().astimezone(_et()).date())
            if getattr(self, "_eq_nan_said", None) != key:
                self._eq_nan_said = key
                log.error("run end: the run's equity is not a number (equity %s, book P&L %s): check skipped",
                          eq, book_pnl)
                self.store.event("engine_error", {"step": "run_end_check",
                                                  "error": f"the run's equity is not a number (equity {eq}, book "
                                                           f"P&L {book_pnl}): the run-end check is skipped"},
                                 self._rid())
            return
        self.peak = max(self.peak or eq_i, eq_i)
        if self.peak and run_drawdown_reached(self.peak, eq_i, pol.run_drawdown_end_pct):
            self.flatten_all("run_drawdown")
            self.store.insert(
                "halt",
                {
                    "run_id": self._rid(),
                    "kind": "run_drawdown",
                    "reason": f"drawdown reached {pol.run_drawdown_end_pct}% from peak",
                },
                returning=False,
            )
            self._end_run("ended", f"drawdown {pol.run_drawdown_end_pct}% from peak")

    def _may_enter(self, m: int) -> bool:
        d = self.day
        if self.run is None or self.run["status"] != "running" or not self.account_clean or self.kill:
            return False
        if self._cmd_waiting:  # M9 1.2: nothing is opened while a flatten command waits
            return False
        if not self._reconciled():  # S78: an open ledger/broker difference blocks entries (exits go on)
            return False
        if not self.lease_ok():  # fail closed: the lease could not be renewed, so we may not be the only engine
            return False
        if self.clock_skew is not None:  # M9 1.10: the entry hours are read off a clock that disagrees
            return False
        if d.halted or d.flattened or d.refused or m < d.pause_until:
            return False
        r = d.rules
        first, last = (max(FIRST_ENTRY_M, r.first_entry_m), min(d.last_entry_m, r.last_entry_m)) if r else (
            FIRST_ENTRY_M, d.last_entry_m)
        if not (first <= m + 1 <= last):
            return False
        return in_blackout(self.events, d.day, m, r.event_window_min if r else None) is None

    def _runs(self, strategy: str) -> bool:
        r = self.day.rules if self.day else None
        if r is not None:
            return strategy in r.strategies
        return strategy in self.level_strategies()

    # ================= strategies (S76) =================
    def level_strategies(self) -> list[str]:
        """The live strategies the run's level lists (config/profiles.yaml); the owner's config can only remove."""
        return list(self.strategies.get(self.level(), registry.DEFAULT_LIVE))

    def _experiments(self) -> list[dict]:
        """The label rows of the session's multi-day rules that carry a Gate B verdict (risk/profiles.experiments).
        Never raises: a label that cannot be built is logged and left out (it never stops trading or a stop)."""
        r = self.day.rules if self.day else None
        names = r.strategies if r is not None else self.level_strategies()
        if not registry.multi_day_names(names):
            return []
        try:
            from kaibot.risk.profiles import experiments

            p, _, refused = self._profile_state()
            rows = experiments(self.session_rule_names(names) if p is not None else names, self.level())
            if p is None or refused or not p.custom:
                return rows
            # decision 31 guardrail 6 (#1909): a Custom run is the owner's own; never a paper experiment, never a pass
            return [{**x, "experiment": False, "label": CUSTOM_LABEL, "ends_on": None} for x in rows]
        except Exception:
            log.exception("experiment label unavailable")
            return []

    def live_strategies(self) -> tuple[Strategy, ...]:
        """The registered live strategies this session runs, in registry order."""
        r = self.day.rules if self.day else None
        strats = registry.live(r.strategies if r is not None else self.level_strategies())
        held = [s.name for s in strats if s.holding is Holding.MULTI_DAY]
        if held and self.corporate_actions is None and self.ex_dividends is None:
            # S78 (#118): a rule held over an ex-date earns the dividend at the ex-date, so it needs the ex-date
            # source (engine/dividends.ExDateDividends, wired by __main__). Without one: fail closed.
            raise ExDateSourceMissing(
                f"{', '.join(held)} hold(s) across sessions: dividends must be accrued at the ex-date, and this "
                "engine has no ex-date source (ex_dividends)")
        return strats

    # ================= order sync =================
    def _sync_orders(self) -> None:
        self.own_order_ids()  # M9 1.13: each tick, before a leg's id can be dropped (cancel, replace)
        if self._md_exits:
            self._sync_md_exits()
        if self.intraday:  # M10 1.19: the intraday path's entries, legs and exits
            self._sync_positions()

    def _status(self, m: int) -> dict:
        d = self.day
        st = {
            "state": "trading" if self._may_enter(max(m, 0)) else "managing",
            "minute": m,
            "run_id": self._rid(),
            "level": self.level(),
            "positions": {f"{s}|{p.strategy}" if len(self.pos.on(s)) > 1 else s: p.status
                          for s, p in self.pos.items()},
            "entries_today": d.entries if d else 0,
            "halted": bool(d and d.halted),
            "account_clean": self.account_clean,
            "code_sha": self.code,
            "scan": dict(d.scan) if d else None,
        }
        if self.experiments:
            st["experiments"] = self.experiments  # #133: the dashboard's experiment label (heartbeat detail)
        dc = getattr(self.market, "data_block_status", None)
        dcs = dc() if dc is not None else None
        if isinstance(dcs, dict):  # M12 3.11: only with KAIBOT_DATA_CHECKS_BLOCK on (absent otherwise: no change)
            st["data_checks"] = dcs
        if d is not None and not getattr(d, "started", True) and not d.halted:
            del st["halted"]  # R17: a start that failed part-way has not read its halt row yet (as `_beat_status`)
        self._daily_status(st)
        if self.run is None and d is not None and d.run_id:
            st["run_ended"] = d.run_id  # S74b (#137): today's run has ended; the engine only winds it down
        return st


def _share_diffs(eng, broker_pos: Mapping[str, dict]) -> tuple[dict, set[str], set[str]]:
    """The drift check's comparison: (symbol -> the shares that differ between the engine and the broker, the symbols
    whose difference the owner accepted, the symbols not compared now).

    R17-QA-4: an accepted share difference is no drift while its accept is in force, by the reconciliation's own rule
    (`reconcile.accept_covers`: this stock, exactly this amount, until the accept ends at a start or a session start,
    #179). Any other amount, another stock and a paper split not applied stay differences."""
    diffs, explained = {}, set()
    # S77: per symbol, the sum over the rules holding it; a symbol with an entry or an exit under way is
    # compared once that has settled (as a single position was before)
    unsettled = {p.symbol for p in eng.pos.values() if p.status != "open" or p.exit_order_id}
    unsettled |= {k[1] for x in eng._md_exits.values() for k, _ in x["keys"]}
    if eng.daily is not None:  # #206: a symbol with a daily-path order is compared once it has settled
        unsettled |= eng.daily.working_symbols()
    mine: dict[str, float] = {}
    for s, p in eng.pos.items():
        if s not in unsettled:
            mine[s] = mine.get(s, 0) + p.qty
    for (_, s), sl in eng._md_sleeves().items():  # S80: multi-day sleeves are the engine's too
        if s not in unsettled:
            mine[s] = mine.get(s, 0) + sl.qty
    # soak of 8 Dec 2026 (seed 797728575): the daily path's own finished order whose fill the venue reported and
    # whose account activity has not come yet (a lagging or dropped activity) is the engine's too: its shares
    # count on the engine's side. Before, the venue's shares looked like someone else's trade, the second minute
    # halted entries for drift for the rest of the session, and a buy the fence had refused for a failed renewal
    # was never sent again in its window (invariant 12c). A difference beyond those shares is still drift
    if eng.daily is not None:
        for s, q in eng.daily.unbooked_shares().items():
            if s not in unsettled:
                mine[s] = mine.get(s, 0) + q
    for s, qty in mine.items():
        q = broker_pos.get(s)
        bq = float(q["qty"]) if q else 0
        if abs(bq - qty) > 1e-9:
            diffs[s] = {"engine": qty, "broker": bq}
            r = _split_ratios(eng).get(s)
            if r is not None and split_not_applied(qty, bq, r):  # #868 follow-up: not a trade, a paper split
                diffs[s] = {**diffs[s], "kind": SPLIT_UNAPPLIED, "ratio": r}
    for s in set(broker_pos) - set(eng.pos) - set(mine) - unsettled:
        diffs[s] = {"engine": 0, "broker": int(float(broker_pos[s]["qty"]))}
    if diffs:
        recon = getattr(eng, "recon", None)
        took = recon.accepted if recon is not None else {}
        explained = {s for s, v in diffs.items() if v.get("kind") != SPLIT_UNAPPLIED and accept_covers(
            took, s, float((broker_pos.get(s) or {}).get("qty") or 0) - mine.get(s, 0))}
    return {s: v for s, v in diffs.items() if s not in explained}, explained, unsettled


def _split_ratios(eng) -> dict[str, float]:
    """#868 follow-up: symbol -> the ratio of the latest split the ledger booked in the engine's run (a label for the
    drift check; empty when it cannot be read)."""
    try:
        return splits_booked(eng.journal, eng._rid()) if getattr(eng, "run", None) else {}
    except Exception:  # noqa: BLE001 - a label only: the drift check goes on without it
        log.exception("split ratios unreadable")
        return {}


def _row_order(r: Mapping) -> tuple:
    """#1190: the order of a halt row and an event row of one run: by time when both carry one (the journal sets it
    at the write), else by id (one counter per journal)."""
    ts = r.get("ts")
    if isinstance(ts, str):
        try:
            ts = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        except ValueError:
            ts = None
    if isinstance(ts, datetime):
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=UTC)
        return (1, ts.timestamp(), int(r.get("id") or 0))
    return (0, 0.0, int(r.get("id") or 0))
