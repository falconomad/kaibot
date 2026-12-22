"""Watchdog (story S16; overnight-safe since S80, #120): a separate process with its own Alpaca client that fails
the account closed when the engine stops beating. See docs/decisions/08_tech_design_v2.md section 3 and
docs/ops/failsafe.md.

While the market is open, every 15 s:
- engine heartbeat older than 90 s -> cancel every open Kaibot ENTRY order not yet completely filled (a buy whose
  client_order_id starts with "kb": intraday "kb-<run>-..." and the order manager's "kb<run>-<strategy>-..."),
  record a halt and an event (the alarm). Protective stops and sales are left alone: they take risk off.
- the same, at most once a minute while stale: verify that every multi-day sleeve has its protective GTC stop at the
  broker and re-create a missing one (whole shares, at the sleeve's last stop, else 10% below the last price;
  engine/failsafe.py). The book (which sleeve holds what) comes from the engine's local journal, read-only, else
  from the ledger rows in Supabase, else from the multi-day stops' own client ids.
  Audit 6, E36-2 (#1539): only for a sleeve whose rule's pre-registration has a stop (failsafe.wants_stop); the
  live momentum rules have none, so they get none (the engine cancels any such stop at its next sync).
- still stale at 15:55 ET (5 minutes before the close) -> sell the INTRADAY shares only: every position no
  multi-day sleeve explains is closed; multi-day shares stay, with their stops (decision 15 section 4). With no
  multi-day shares at all this is exactly the old flatten of every position. The day counts as flattened only when
  every close was accepted; otherwise the next poll tries again, until the dead-man time (15:56 ET,
  DEADMAN_BEFORE_CLOSE) when the off-box dead-man takes over (S74c, #147).
- early-close days (S74d, #154): "the close" is the broker calendar's close for the day (13:00 ET), or the
  clock's next_close if that is earlier or the calendar cannot be read. So the flatten starts at 12:55 and is
  retried until 12:56, when the dead-man for early closes (migration 0017, 0019) takes over.
- the first flatten pass of the day always tries every position, as before S74d. A retry starts no close within
  CLOSE_BUDGET_S of the dead-man time, and only when the dead-man will act: the engine heartbeat will be older
  than DEADMAN_STALE_S (3 min) at the dead-man time. If it will not be (the engine stopped less than 3 min before
  15:56), the dead-man does nothing, so retries run without the cutoff until the dead-man time, as before.
  Symbols a retry does not start count as failed. A watchdog that first sees the stale engine after the dead-man
  time still gets its single late pass.
- a failed open-orders read (entry cancels) is logged and recorded, and the poll's flatten still runs.
- audit 6, E36-7 (#1544): with the intraday path off (config/profiles.yaml) or the book unknown, that pass sells
  nothing: the shares no multi-day sleeve explains are listed in its alarm (`unexplained`), never sold.
It never buys. The only orders it sends are protective stop sells and the sales of intraday shares.

A heartbeat that cannot be READ (Supabase unreachable from this machine) is not yet a dead engine (M9 1.6, audit
M4: three minutes without Supabase cancelled a healthy engine's working buys). The watchdog then asks this machine
(`LocalEngine`): the engine's process, from the pid file it writes at start, and the last write to its journal,
which is on the same disk and gets the minute row of every tick of a session. A process that is gone is dead at
once; otherwise the engine counts as alive only while its last journal write is younger than LOCAL_ALIVE_S. Alive:
nothing is cancelled, sold or halted this poll (`heartbeat_unreadable_engine_alive`). Anything else (no journal, a
silent journal, no local evidence wired) is stale as before: failing closed costs at most a flat afternoon for
the intraday sleeves, and the multi-day sleeves keep their stops either way. A heartbeat that was read and is
stale, or no heartbeat row at all, is acted on whatever the journal says. The one exception (QA-Ops, #485): for
STALE_S after the first good read that ends an unreadable spell, a stale row is judged by this machine too (the
engine's next beat may not have landed yet).

Before each entry cancel the watchdog appends the order's ids to a local file (CANCELS_FILE, next to the journal;
the journal itself it never writes). The engine's carry-over reads it: a buy the watchdog cancelled is sent again
at the next session like one that never reached the venue (engine/daily.ended_buys). After each position close it
appends the venue's order id to CLOSES_FILE (audit 2, 5.13, #693): the engine books that sale against the shares it
sold, also shares whose buy the ledger books only later (#529's watchdog half).

Limits: it runs on the same machine as the engine, so it does not survive the laptop sleeping or losing power.
For that, the broker-held GTC stops protect open positions, and the off-box dead-man (Supabase pg_cron; migration
0019 replaces the flatten of 0006/0017 with the same plan as this file) acts if the heartbeat is stale.

python -m kaibot.engine.watchdog            (started by scripts/run_engine.sh next to the engine)
"""

from __future__ import annotations

import json
import logging
import os
import signal
import socket
import subprocess
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from datetime import time as dtime
from pathlib import Path
from zoneinfo import ZoneInfo

from kaibot.broker.protocol import Broker, OrderRequest
from kaibot.engine import failsafe

log = logging.getLogger("kaibot.watchdog")

STALE_S = 90
FLATTEN_BEFORE_CLOSE = timedelta(minutes=5)
DEADMAN_BEFORE_CLOSE = timedelta(minutes=4)  # the pg_cron dead-man: 15:56 ET (0006), 12:56 on early closes (0017)
# The dead-man acts only if the engine heartbeat is older than this at its run (mirrors `interval '3 minutes'` in
# deadman_flatten(), migrations 0006 and 0017). Keep the two in step.
DEADMAN_STALE_S = 180
# Retry cutoff: a retry starts no close within CLOSE_BUDGET_S of the dead-man time. 25 s is one order-path
# deadline plus the cancel wait (broker.alpaca ORDER_DEADLINE_S + CANCEL_WAIT_S), a slow close, NOT a bound: a
# close_position makes up to CANCEL_POLLS + 1 open-orders reads, one cancel per leg and the DELETE, each with its
# own 20 s deadline, so a slow-but-answering venue can take minutes. The overrun is at most that one close.
CLOSE_BUDGET_S = 25.0
NY = ZoneInfo("America/New_York")
POLL_S = 15
ENTRY_PREFIX = "kb"  # S80: intraday "kb-<run>-..." and the order manager's "kb<run>-<strategy>-..."
OPEN_ENTRY_STATES = failsafe.OPEN_STATES
PROTECT_EVERY_S = 60.0  # S80: the stop check runs at most once a minute while the engine is stale
# #585: a fail-safe order's client id is kbdm-<strategy>-<symbol>-<session yyyymmdd>-dmstop.g<n> (stop) or
# kbdm-intraday-<symbol>-<session yyyymmdd>-x.g<n> (sale): the SAME id the database dead-man (migration 0044) sends
# for the same decision and session, so whichever fail-safe comes second is refused by the venue (decision on #585's
# open question). A re-send uses the same id; <n> rises only when the venue's own record of the order under that id
# says it has ended. A filled sale is never such evidence (a second sale could sell short).
# A stop's order counts as ended unless its status is live (QA on #615): `replaced` and any status not listed here
# move to the next generation once the replacement chain (`replaced_by`) has been followed to its current order
# and that order is not live either. A missing stop is the worse failure; a second one on a late read is bounded by
# the venue's share reservation.
LIVE_STOP = frozenset({"new", "accepted", "pending_new", "partially_filled", "held", "accepted_for_bidding",
                       "pending_replace", "pending_cancel", "calculated", "stopped", "suspended"})
MAX_HOPS = 20  # replacements followed per lookup
FINAL_SALE = frozenset({"canceled", "expired", "rejected", "done_for_day"})
MAX_GENERATIONS = 50
FAILSAFE_PREFIX = "kbdm"  # #585: shared with the dead-man; older kbwd- stops are still read and adopted
STOP_PURPOSE = "dmstop"
SENT_COVERS_S = 180.0  # a stop this watchdog sent counts as resting for this long (the venue may list it late)
# M9 1.6: with the heartbeat unreadable, the engine is alive while its journal's last write is younger than this.
# A session's tick writes the minute row once a minute, so a healthy engine's last write is up to a minute plus one
# tick old: one tick period on top of STALE_S. A dead or hung engine is acted on at most this long after its last
# write (a gone process: at once).
LOCAL_ALIVE_S = 150
CANCELS_FILE, CLOSES_FILE, PID_FILE = failsafe.CANCELS_FILE, failsafe.CLOSES_FILE, failsafe.PID_FILE


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:  # it exists and is not ours to signal
        return True
    return True


WATCHDOG_LOCK = "watchdog.lock"  # #613: {"pid", "host"} of the one watchdog running for this data folder
LOCK_WAIT_S = 20.0  # a watchdog being stopped (run_engine.sh restarts it) gets this long to let go before we refuse
LOCK_SETTLE_S = 1.0  # two watchdogs started at the same moment: the last writer keeps the lock, the other one stops


def _command_of(pid: int) -> str | None:
    """The command line of `pid` ('' when there is no such process), or None when this machine cannot say."""
    try:
        return Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace").strip()
    except FileNotFoundError:
        if Path("/proc/self").exists():  # Linux: no entry means no process
            return ""
    except OSError:
        pass
    try:  # macOS: no /proc
        r = subprocess.run(["ps", "-p", str(pid), "-o", "command="], capture_output=True, text=True, timeout=5)
    except Exception:
        return None
    return r.stdout.strip() if r.returncode == 0 else ""


def _is_watchdog(pid: int) -> bool:
    """A live kaibot watchdog: the process exists and runs `kaibot.engine.watchdog`. A pid reused by anything else
    (after a reboot, say) is not one, and neither is a process this machine cannot identify: then this watchdog
    starts, because a missing watchdog is the worse failure."""
    if pid <= 0 or not _pid_alive(pid):
        return False
    cmd = _command_of(pid)
    return bool(cmd) and "kaibot.engine.watchdog" in cmd


class WatchdogLock:
    """#613: one watchdog per data folder. A pid file (`watchdog.lock`, {"pid", "host"}) plus a liveness check:
    another watchdog is in the way only while its file is of this host and names a live kaibot watchdog process. A
    file of another host (the Docker container's) cannot be checked and is left alone. `claim()` writes ours, waits
    `settle_s` and reads it again (two started at once: the last writer keeps it); `in_the_way()` is asked on every
    poll, so a watchdog that lost the file to a live one stops."""

    def __init__(self, data_dir: str | Path, host: str | None = None, pid: int | None = None,
                 is_watchdog: Callable[[int], bool] = _is_watchdog, settle_s: float = LOCK_SETTLE_S,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        self.path = Path(data_dir) / WATCHDOG_LOCK
        self.host = host if host is not None else socket.gethostname()
        self.pid = pid if pid is not None else os.getpid()
        self.is_watchdog, self.settle_s, self.sleep = is_watchdog, settle_s, sleep

    def _read(self) -> tuple[int, str] | None:
        try:
            b = json.loads(self.path.read_text())
            return int(b["pid"]), str(b.get("host"))
        except Exception:  # no file, unreadable: nobody holds it
            return None

    def _write(self) -> None:
        tmp = self.path.with_name(f"{WATCHDOG_LOCK}.{self.pid}.tmp")
        tmp.write_text(json.dumps({"pid": self.pid, "host": self.host, "started": datetime.now(UTC).isoformat()}))
        tmp.replace(self.path)

    def in_the_way(self) -> int | None:
        """The pid of another live watchdog of this host holding the file, else None."""
        held = self._read()
        if held is None:
            return None
        pid, host = held
        if host != self.host or pid == self.pid:
            return None
        return pid if self.is_watchdog(pid) else None

    def claim(self, wait_s: float = LOCK_WAIT_S) -> int | None:
        """None: this watchdog holds the file and may run. Else the pid of the live watchdog in the way, after
        `wait_s` for it to go (run_engine.sh stops the previous one just before it starts the next)."""
        waited = 0.0
        while (other := self.in_the_way()) is not None:
            if waited >= wait_s:
                return other
            self.sleep(1.0)
            waited += 1.0
        try:
            self._write()
        except OSError:  # a data folder it cannot write: run unguarded rather than not at all
            log.exception("watchdog lock not written: running without it")
            return None
        self.sleep(self.settle_s)
        return self.in_the_way()

    def keep(self) -> int | None:
        """Every poll: the pid of a live watchdog that took the file (this one must stop), else None; a file that
        went missing or names a dead process is written again."""
        other = self.in_the_way()
        if other is None:
            held = self._read()
            if held is None or (held[1] == self.host and held[0] != self.pid):
                try:
                    self._write()
                except OSError:
                    log.exception("watchdog lock not written")
        return other

    def release(self) -> None:
        held = self._read()
        if held is not None and held == (self.pid, self.host):
            self.path.unlink(missing_ok=True)


class LocalEngine:
    """What this machine knows about the engine without Supabase (M9 1.6): its process and its journal's last write.
    `verdict()` is (alive, why). Alive needs a journal write younger than `alive_s`; a pid file written on this
    host that names a process that is gone is dead whatever the journal says. A process that exists proves
    nothing (it may hang), and a pid from another host (Docker: the engine's container) is not checked."""

    def __init__(self, data_dir: str | Path, now: Callable[[], datetime] = lambda: datetime.now(UTC),
                 alive_s: float = LOCAL_ALIVE_S, host: str | None = None,
                 pid_alive: Callable[[int], bool] = _pid_alive) -> None:
        self.dir, self.now, self.alive_s = Path(data_dir), now, alive_s
        self.host = host if host is not None else socket.gethostname()
        self.pid_alive = pid_alive
        self.journal = failsafe.ReadOnlyJournal(self.dir / "journal.sqlite")

    def process_gone(self) -> int | None:
        """The engine's pid when its pid file is of this host and that process no longer exists; else None."""
        try:
            b = json.loads((self.dir / PID_FILE).read_text())
            pid = int(b["pid"])
            if str(b.get("host")) != self.host or pid <= 0:
                return None
            return None if self.pid_alive(pid) else pid
        except Exception:  # no file, unreadable, not ours: no evidence either way
            return None

    def verdict(self) -> tuple[bool, str]:
        gone = self.process_gone()
        if gone is not None:
            return False, f"the engine process {gone} is gone"
        last = self.journal.last_ts()
        if last is None:
            return False, "no journal write to be read"
        age = (self.now() - last).total_seconds()
        if age < -self.alive_s:  # a write from the future proves nothing (a clock that was set back)
            return False, f"the journal's last write is {-age:.0f} s in the future"
        if age <= self.alive_s:
            return True, f"the journal was written {max(age, 0.0):.0f} s ago"
        return False, f"the journal's last write is {age:.0f} s old"


class Watchdog:
    def __init__(self, broker: Broker, store, engine_process: str = "engine", stale_s: float = STALE_S,
                 now=lambda: datetime.now(UTC), book=None, local: LocalEngine | None = None,
                 cancel_log: str | Path | None = None, intraday: bool | None = None,
                 net_off: Callable[[], bool] | None = None):
        """`book`: a callable returning the book (failsafe.BookView: which sleeve holds which shares, at which stop),
        or None. main() reads the engine's local journal, else the ledger rows in Supabase.
        `local` (M9 1.6): this machine's own evidence of the engine, asked only when the heartbeat could not be
        read; None: an unreadable heartbeat is stale. `cancel_log`: the local file every entry cancel is written
        to first (CANCELS_FILE); None: not written.
        `intraday` (audit 6, E36-7): whether the intraday path is on (config/profiles.yaml `intraday.enabled`); None:
        read from the file now (unreadable: off). Off, the close-minus-5 pass sells nothing: it lists the shares no
        multi-day sleeve explains in its alarm instead (they can only be multi-day shares the book does not show,
        or the owner's).
        `net_off` (M38 B4, #1908): the main run's Custom profile has this guard switched off
        (run_profile.main_run_net_off); asked only when the engine is silent. True: nothing at the broker is touched
        and one `halt_skipped` says that the engine is silent. None: the guard is always on."""
        self.net_off = net_off or (lambda: False)
        self._net_off_said = False
        if intraday is None:
            try:
                from kaibot.risk.profiles import intraday_enabled

                intraday = intraday_enabled()
            except Exception:
                log.exception("intraday switch unreadable: the flatten sells nothing (fail toward keeping shares)")
                intraday = False
        self.intraday = bool(intraday)
        self.broker, self.store, self.engine_process = broker, store, engine_process
        self.stale_s, self.now = stale_s, now
        self.book = book
        self.local, self.cancel_log = local, Path(cancel_log) if cancel_log is not None else None
        self.unreadable = False  # the last heartbeat read failed (as opposed to: read, and stale or missing)
        # QA-Ops (#485): the end of an unreadable spell. The first good read after it usually shows the engine's
        # last beat from BEFORE the outage (this watchdog polls every 15 s, the engine beats about every 10 s), so
        # for `stale_s` from that read a stale row is judged by this machine too. After that, and whenever no
        # unreadable spell came before, a heartbeat that was read and is stale is acted on whatever the journal says.
        self._was_unreadable = False
        self._readable_at: datetime | None = None
        self._row = False  # the last read returned a heartbeat row
        self._alive_said = False
        self._protected_at: datetime | None = None
        self._sent: dict[tuple[str, str], tuple[datetime, int]] = {}  # stops sent: (strategy, symbol) -> (when, qty)
        self._listed: set[str] = set()
        self._split_names: set[str] = set()  # seed 772049902: the venue's recent SPLIT rows (read at the flatten)
        self._gen: dict[tuple, int] = {}  # #585: (purpose, strategy, symbol, session) -> the generation in use
        self._alarms: tuple = ()
        self.tripped = False
        self.flattened_on = None
        self._flatten_tries: tuple = (None, 0)  # (day, flatten attempts that day)
        self._calendar_close: tuple = (None, None)  # (ET day, the broker calendar's close as UTC, or None)
        self._calendar_failed: tuple = (None, False)  # (ET day, the read failed that day)
        self._clock_local = False  # E36-4: the last poll's clock came from the local calendar

    def heartbeat_age(self) -> float:
        self.unreadable, self._row = False, False
        try:
            rows = self.store.select("heartbeat", {"process": f"eq.{self.engine_process}", "limit": "1"})
        except Exception:
            self.unreadable, self._was_unreadable, self._readable_at = True, True, None
            log.exception("heartbeat read failed: the engine counts as down unless this machine shows it alive")
            return float("inf")
        if self._was_unreadable and self._readable_at is None:
            self._readable_at = self.now()
        if not rows or not rows[0].get("ts"):
            return float("inf")
        self._row = True
        ts = rows[0]["ts"]
        ts = ts if isinstance(ts, datetime) else datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        return max(0.0, (self.now() - ts).total_seconds())

    def _alive_locally(self) -> str | None:
        """M9 1.6: why the engine counts as alive although its heartbeat could not be read (or, QA-Ops #485, was
        read stale within `stale_s` of the end of an unreadable spell); None: it does not."""
        if self.local is None or not (self.unreadable or self._recovering()):
            return None
        try:
            alive, why = self.local.verdict()
        except Exception:
            log.exception("local engine check failed: treating the engine as down")
            return None
        if not alive:
            log.error("heartbeat unreadable and %s: treating the engine as down", why)
            return None
        return why

    def _recovering(self) -> bool:
        """A heartbeat row was read, right after reads that failed: the engine may not have beaten yet."""
        return (self._row and self._was_unreadable and self._readable_at is not None
                and 0 <= (self.now() - self._readable_at).total_seconds() <= self.stale_s)

    def _note_cancel(self, o: dict, age: float) -> None:
        """Append the order to the local cancel record, durably, BEFORE the venue is asked (a record without a
        cancel is harmless: only a cancelled order is ever looked up in it). Never stops the cancel."""
        if self.cancel_log is None:
            return
        try:
            line = json.dumps({"ts": self.now().isoformat(), "by": "watchdog", "order_id": o.get("id"),
                               "client_order_id": o.get("client_order_id"), "symbol": o.get("symbol"),
                               "heartbeat_age_s": None if age == float("inf") else round(age, 1)})
            with open(self.cancel_log, "a", encoding="utf-8") as f:
                f.write(line + "\n")
                f.flush()
                _sync_file(f.fileno())
        except Exception:
            log.exception("cancel record not written for %s (the carry-over will not send it again)",
                          o.get("symbol"))

    def _note_close(self, symbol: str, o: dict | None, coid: str | None = None) -> None:
        """Audit 2, 5.13 (#693): append the close's venue order id to the local close record (CLOSES_FILE, next to
        the cancel record), so the engine books its fill against the shares it sold, also when the ledger has them
        only later (a buy whose activity came late, #529). Written after the call: `close_position` carries no
        client id, so only its answer names the order. A lost answer, or a record not written, leaves the fill on
        an unknown order (the owner accepts it, as before). Never stops the flatten.
        Audit 3 E-7 (#855): a partial sale (`coid`: its shared fail-safe id, kbdm-intraday-...-x.g<n>) is recorded
        too; the engine also books such a sale by that id alone (the dead-man's, or one whose answer was lost)."""
        if self.cancel_log is None or not isinstance(o, dict) or not o.get("id"):
            return
        try:
            line = json.dumps({"ts": self.now().isoformat(), "by": "watchdog", "order_id": str(o["id"]),
                               "symbol": symbol, "qty": o.get("qty"),
                               **({"client_order_id": coid} if coid else {})})
            with open(self.cancel_log.parent / CLOSES_FILE, "a", encoding="utf-8") as f:
                f.write(line + "\n")
                f.flush()
                _sync_file(f.fileno())
        except Exception:
            log.exception("close record not written for %s (its fill waits for the owner)", symbol)

    def _entry_orders(self, orders: list[dict]) -> list[dict]:
        return [o for o in orders if failsafe.is_entry(o)]

    def _read_book(self) -> failsafe.BookView | None:
        if self.book is None:
            return None
        try:
            return self.book()
        except Exception:
            log.exception("book unreadable: multi-day shares are taken from the resting multi-day stops")
            return None

    def _venue_splits(self) -> set[str]:
        """Seed 772049902: the symbols the venue posted a SPLIT activity for in the last failsafe.SPLIT_HOLD_DAYS
        days (the paper venue posts the row also when it leaves the split unapplied). Unreadable: none (the book's
        own booked splits still count); the flatten runs."""
        try:
            after = self.now() - timedelta(days=failsafe.SPLIT_HOLD_DAYS)
            return {str(a.get("symbol")) for a in self.broker.activities(after=after, types=("SPLIT",))
                    if a.get("symbol")}
        except Exception as e:
            log.warning("split activities not read (%s: %s): only the book's splits hold a symbol at the flatten",
                        type(e).__name__, str(e)[:120])
            return set()

    def _plan(self, flatten: bool, orders: list[dict] | None = None) -> failsafe.Plan:
        positions = self.broker.positions()
        if orders is None:
            try:
                orders = self.broker.open_orders()
            except Exception:  # the flatten must still run: multi-day shares then come from the book alone
                log.exception("open-orders read failed: multi-day shares from the book only")
                orders = []
        self._listed = {str(o.get("client_order_id") or "") for o in orders}  # #585: what this plan counted
        # seed 772049902: the venue's recent SPLIT rows, read by the flatten just before (`_venue_splits`)
        p = failsafe.plan(positions, orders, self._read_book(), flatten=flatten,
                          split_names=self._split_names if flatten else (), sell_unexplained=self.intraday)
        now = self.now()
        kept = []
        for st in p.stops:  # a stop this watchdog sent a moment ago may not be listed yet: never send it twice
            sent = self._sent.get((st.strategy, st.symbol))
            if sent is not None and (now - sent[0]).total_seconds() < SENT_COVERS_S and sent[1] >= st.qty:
                continue
            kept.append(st)
        p.stops = kept
        return p

    def protect(self, out: dict, orders: list[dict] | None) -> None:
        """S80 (#120): every multi-day sleeve keeps a protective stop at the broker while the engine is silent."""
        now = self.now()
        if self._protected_at is not None and (now - self._protected_at).total_seconds() < PROTECT_EVERY_S:
            return
        self._protected_at = now
        try:
            p = self._plan(False, orders)
        except Exception as e:
            log.exception("stop check failed: positions or orders unreadable")
            out["protect_failed"] = f"{type(e).__name__}: {e}"[:200]
            return
        made, failed, present = [], {}, []
        for st in p.stops:
            try:
                coid, there = self._keyed(st.strategy, st.symbol, STOP_PURPOSE, None, self._listed)
                if there is not None:  # #585: our stop of this generation already works (an answer we lost)
                    self._sent[(st.strategy, st.symbol)] = (now, st.qty)
                    present.append({"strategy": st.strategy, "symbol": st.symbol, "client_order_id": coid,
                                    "status": there.get("status")})
                    continue
                # #179's lesson: a stop that filled since the read leaves no shares; a sell stop then would open a
                # short. So the position is read again right before each new stop, and it must still hold them.
                held = float((self.broker.positions().get(st.symbol) or {}).get("qty") or 0)
                if held < st.qty:
                    failed[st.symbol] = f"position now {held:g} shares: no new stop"
                    continue
                self.broker.submit(OrderRequest(st.symbol, "sell", st.qty, "stop", "gtc", coid,
                                                stop_price=st.stop))
                self._sent[(st.strategy, st.symbol)] = (now, st.qty)
                made.append({"strategy": st.strategy, "symbol": st.symbol, "qty": st.qty, "stop": st.stop,
                             "why": st.why, "client_order_id": coid})
            except Exception as e:
                log.exception("protective stop for %s failed", st.symbol)
                failed[st.symbol] = f"{type(e).__name__}: {e}"[:200]
        out["stops"], out["multi_day"] = made, p.multi_day
        if present:
            out["stops_present"] = present
        alarms = tuple(p.alarms) + tuple(f"{s}: stop not accepted ({w})" for s, w in failed.items())
        if made or failed or alarms != self._alarms:
            log.error("engine silent: protective stops re-created %s, failed %s, alarms %s", made, failed, alarms)
            self._event("watchdog_protect", {"stops": made, "failed": failed, "multi_day": p.multi_day,
                                             "unprotected": p.unprotected, "alarms": list(alarms)})
        self._alarms = alarms

    def _clock(self) -> tuple[dict, dict]:
        """The broker's clock, and what the watchdog's heartbeat says about it. Audit 6, E36-4 (#1541): a clock that
        cannot be read is answered by the local NYSE calendar (engine/live_daily.local_hours, as the engine's own
        fallback, audit 4 E-3), so a burst of 401s or timeouts on /v2/clock no longer ends every poll before the
        heartbeat check, the entry cancels, the stop check and the close-minus-5 pass. Outside the local calendar's
        years the broker's error is raised, after one heartbeat that names it."""
        try:
            return self.broker.clock(), {}
        except Exception as e:
            err = f"{type(e).__name__}: {e}"[:160]
            try:
                from kaibot.engine.live_daily import local_hours, local_session

                now = self.now()
                today = now.astimezone(NY).date()
                if local_session(today) is None:
                    raise RuntimeError("no local calendar for today")
                cur = local_hours(today)
            except Exception:
                self._beat({"state": "clock_unreadable", "clock_error": err})
                raise e from None
            is_open = cur is not None and cur[0] <= now < cur[0] + timedelta(minutes=cur[1])
            if not self._clock_local:
                log.error("broker clock unreadable (%s): the watchdog goes on with the local NYSE calendar "
                          "(market %s)", err, "open" if is_open else "closed")
            self._clock_local = True
            clk = {"is_open": is_open, "next_open": None, "source": "local",
                   "next_close": (cur[0] + timedelta(minutes=cur[1])).isoformat() if is_open else None}
            return clk, {"clock": "local", "clock_error": err}

    def step(self) -> dict:
        clk, said = self._clock()
        if not said:
            self._clock_local = False
        if not clk.get("is_open"):
            self.tripped = self._net_off_said = False
            self._beat({"state": "waiting", "next_open": clk.get("next_open"), **said})  # visibly alive before the open
            return {"state": "market_closed", **({"clock": "local"} if said else {})}
        age = self.heartbeat_age()
        self._beat({"engine_heartbeat_age_s": None if age == float("inf") else round(age, 1), **said})
        if age <= self.stale_s:
            if self.tripped or self._net_off_said:
                self._event("watchdog_recovered", {"heartbeat_age_s": round(age, 1)})
            self.tripped = self._net_off_said = False
            self._alive_said = False
            self._was_unreadable, self._readable_at = False, None  # a fresh beat was read: the spell is over
            return {"state": "ok", "age_s": age}
        why = self._alive_locally()
        if why is not None:  # M9 1.6: Supabase is unreachable, the engine is not dead: nothing is cancelled or sold
            if not self._alive_said:
                log.warning("heartbeat unreadable, but %s: the engine is alive, nothing is cancelled", why)
            self._alive_said = True
            return {"state": "heartbeat_unreadable_engine_alive", "why": why}
        self._alive_said = False
        if self.net_off():
            if not self._net_off_said:
                self._net_off_said = True
                why = f"engine heartbeat {age:.0f} s old; the run's profile has the backup guard off: nothing done"
                log.error("%s", why)
                self._event("halt_skipped", {"kind": "watchdog", "reason": why, "net_off": "net_watchdog"})
            return {"state": "engine_stale_net_off", "age_s": age}
        out = {"state": "engine_stale", "age_s": age, "canceled": [], "closed": []}
        orders = None
        try:
            orders = self.broker.open_orders()
            entries = self._entry_orders(orders)
        except Exception as e:  # S74d (#154): the flatten below must still run
            log.exception("open-orders read failed: no entry cancels this poll")
            entries, out["entry_read_failed"] = [], f"{type(e).__name__}: {e}"[:200]
        for o in entries:
            self._note_cancel(o, age)
            try:
                self.broker.cancel_order(o["id"])
                out["canceled"].append(o["symbol"])
            except Exception:
                log.exception("cancel failed for %s", o.get("symbol"))
        if not self.tripped:
            self.tripped = True
            log.error("engine heartbeat %.0f s old: entries canceled %s", age, out["canceled"])
            self._halt("watchdog", f"engine heartbeat {age:.0f} s old; entry orders canceled, protective stops "
                                   "checked; multi-day positions are kept")
        now, today = self.now(), self.now().date()
        close = self.session_close(clk, now)
        deadman = close - DEADMAN_BEFORE_CLOSE
        tries = self._flatten_tries[1] if self._flatten_tries[0] == today else 0
        if (now >= close - FLATTEN_BEFORE_CLOSE and self.flattened_on != today
                and (now < deadman or not tries)):  # after the dead-man time: one try at most
            self._flatten_tries = (today, tries + 1)
            # S74d (#154) review: the first pass tries everything; a retry stops short of the dead-man time only
            # if the dead-man will act (an unreadable heartbeat counts as "may not": no cutoff, as before)
            cutoff = (tries > 0 and now < deadman and age != float("inf")
                      and age + (deadman - now).total_seconds() > DEADMAN_STALE_S)
            self._flatten(today, tries + 1, out, deadman if cutoff else None)
        if orders is not None:  # S80: after the flatten, which is the time-critical step of its window
            canceled = {o["id"] for o in entries}
            self.protect(out, [o for o in orders if o.get("id") not in canceled])
        return out

    def session_close(self, clk: dict, now: datetime) -> datetime:
        """Today's close (UTC): the earlier of the clock's next_close and the broker calendar's close (S74d,
        #154). The clock's next_close is already calendar-aware; the calendar is a cross-check, read once a day and
        only on this failure path. It is never read (or a failed read retried) from the clock's close minus
        FLATTEN_BEFORE_CLOSE on, so it cannot eat the flatten window; until then a failed read is retried."""
        close = datetime.fromisoformat(str(clk["next_close"]).replace("Z", "+00:00"))
        day = now.astimezone(NY).date()
        if self._calendar_close[0] != day:
            if now >= close - FLATTEN_BEFORE_CLOSE:
                if self._calendar_failed != (day, True):
                    log.warning("calendar not read inside the flatten window: using the clock's next_close")
                self._calendar_failed = (day, True)
                return close
            try:
                row = self.broker.calendar(day.isoformat())
                cal = None
                if row and row.get("close"):
                    hh, mm = str(row["close"]).split(":")[:2]
                    cal = datetime.combine(day, dtime(int(hh), int(mm)), NY).astimezone(UTC)
                self._calendar_close = (day, cal)
            except Exception:
                log.exception("calendar read failed: using the clock's next_close")
                self._calendar_failed = (day, True)
                return close
        cal = self._calendar_close[1]
        return min(close, cal) if cal is not None else close

    def _flatten(self, today, attempt: int, out: dict, deadman: datetime | None = None) -> None:
        """Sell the intraday shares (S80, #120): every position no multi-day sleeve explains is closed, and a symbol
        both hold sells only its intraday shares; multi-day shares keep their stops. With no multi-day shares this
        is the old flatten of every position. Done for the day only if every close was accepted (S74c, #147). With
        `deadman` (retries only, when the dead-man will act) a close is started only while CLOSE_BUDGET_S still
        fits before it (S74d, #154)."""
        failed: dict[str, str] = {}
        out.setdefault("kept", {})
        try:
            self._split_names = self._venue_splits()
            p = self._plan(True)
            held = dict(getattr(p, "split_held", None) or {})
            if not p.multi_day and not p.unexplained and self.intraday:
                # nothing held overnight: exactly the old flatten (seed 772049902: but a reverse split's ghost is held)
                # E36-7: only with the intraday path on and the book known (else `unexplained` lists what is kept)
                p.close = [s for s in self.broker.positions() if s not in held]
            if p.unexplained:
                out["unexplained"] = dict(p.unexplained)
                log.error("close minus 5 min: NOT sold, shares no multi-day sleeve explains (%s): %s",
                          "book unknown" if self.intraday else "intraday path off or book unknown", p.unexplained)
            if held:
                out["split_held"] = held
                log.error("close minus 5 min: not sold, a recent reverse split and the venue's count is not the "
                          "book's: %s", held)
            jobs = [(s, None, []) for s in p.close] + list(p.sell)
            out["kept"] = p.multi_day
        except Exception as e:
            log.exception("positions read failed")
            jobs, failed["positions"] = [], f"{type(e).__name__}: {e}"[:200]
        for sym, qty, cancel in jobs:
            if deadman is not None and self.now() + timedelta(seconds=CLOSE_BUDGET_S) > deadman:
                failed[sym] = "not started: the dead-man time is too close"
                continue
            try:
                if qty is None:
                    self._note_close(sym, self.broker.close_position(sym))
                else:  # free the intraday shares (their legs), keep the multi-day stop, sell the rest
                    coid, there = self._keyed("intraday", sym, "x", FINAL_SALE)
                    if there is None:  # #585: our sale of this generation still working is left to work
                        for oid in cancel:
                            self.broker.cancel(oid)
                        self._note_close(sym, self.broker.submit(OrderRequest(sym, "sell", qty, "market", "day",
                                                                              coid)), coid)
                out["closed"].append(sym)
            except Exception as e:
                log.exception("close failed for %s", sym)
                failed[sym] = f"{type(e).__name__}: {e}"[:200]
        out["flatten_failed"] = failed
        if failed:
            log.error("close minus 5 min with the engine down, flatten attempt %d incomplete: closed %s, failed %s; "
                      "retrying until the dead-man time", attempt, out["closed"], list(failed))
        else:
            self.flattened_on = today
            log.error("close minus 5 min with the engine down: closed %s, kept (multi-day) %s", out["closed"],
                      out["kept"])
        self._event("watchdog_flatten", {"closed": out["closed"], "failed": failed, "complete": not failed,
                                         "attempt": attempt, "kept": out["kept"],
                                         **({"split_held": out["split_held"]} if out.get("split_held") else {}),
                                         **({"unexplained": out["unexplained"]} if out.get("unexplained") else {})})

    def _keyed(self, strategy: str, symbol: str, purpose: str, final: frozenset[str] | None,
               listed: set[str] = frozenset()) -> tuple[str, dict | None]:
        """#585: the client id to send under, and the order that already holds it if it still works (then nothing
        is sent). The venue is asked by client id before every send. A sale (`final` given) moves to the next
        generation only on a status in `final` (a filled sale never). A stop (`final` None) follows the engine's
        replacements (`replaced_by`; the engine replaces an adopted fail-safe stop under `<id>.r<k>`) to the current
        order, and moves on unless that order is live. A generation the plan already counted (`listed`: the id or
        one of its replacements is in this read) moves on too: what the plan asks for is more than that covers. A
        failed lookup raises: nothing is sent this poll."""
        now = self.now()
        key = (purpose, strategy, symbol, now.astimezone(NY).date())
        g = self._gen.get(key, 0)
        lookup = getattr(self.broker, "order_by_client_id", None)
        for _ in range(MAX_GENERATIONS):
            coid = failsafe_coid(strategy, symbol, now, purpose, g)
            o = lookup(coid) if lookup is not None else None
            if o is None:
                self._gen[key] = g
                return coid, None
            if coid in listed or any(c.startswith(coid + ".r") for c in listed):
                g += 1
                continue
            if final is not None:
                if str(o.get("status")) not in final:
                    self._gen[key] = g
                    return coid, o
            else:
                cur = self._current(o)
                if str(cur.get("status")) in LIVE_STOP and str(cur.get("client_order_id") or "") not in listed:
                    self._gen[key] = g
                    return coid, cur
            g += 1
        raise RuntimeError(f"{MAX_GENERATIONS} generations of {purpose} for {symbol} today: none sent")

    def _current(self, o: dict) -> dict:
        """QA on #615: the order a stop's id now lives on, through its replacements (`replaced_by`). A failed read
        raises (nothing is sent this poll); a chain longer than MAX_HOPS ends where it was reached."""
        for _ in range(MAX_HOPS):
            nxt = o.get("replaced_by") if str(o.get("status")) == "replaced" else None
            if not nxt:
                return o
            o = self.broker.order(str(nxt))
        return o

    def _beat(self, detail: dict) -> None:
        try:
            self.store.heartbeat("watchdog", {"state": "watching", **detail})  # detail may override the state
        except Exception:
            log.exception("watchdog heartbeat failed")

    def _event(self, kind: str, detail: dict) -> None:
        try:
            self.store.event(kind, detail)
        except Exception:
            log.exception("event write failed")

    def _halt(self, kind: str, reason: str) -> None:
        try:
            self.store.insert("halt", {"run_id": None, "kind": kind, "reason": reason}, returning=False)
        except Exception:
            log.exception("halt write failed")
        self._event("halt", {"kind": kind, "reason": reason})


def _sync_file(fd: int) -> None:
    """Audit 3 E-7 (#855): force the close record to the disk. On macOS `fsync` leaves it in the drive's cache;
    F_FULLFSYNC (as the journal's `fullfsync`) does not. Elsewhere, or if the drive refuses it: `fsync`."""
    import fcntl

    full = getattr(fcntl, "F_FULLFSYNC", None)
    if full is not None:
        try:
            fcntl.fcntl(fd, full)
            return
        except OSError:
            pass
    os.fsync(fd)


def failsafe_coid(strategy: str, symbol: str, now: datetime, purpose: str = STOP_PURPOSE, gen: int = 0) -> str:
    """kbdm-<strategy>-<symbol>-<session yyyymmdd>-<purpose>.g<gen> (#585): one id per decision and session, and the
    same id the dead-man's 0044 builds, so a re-send by either fail-safe is refused by the venue instead of placing
    a second order; never taken for an entry (not a buy), and the strategy stays readable for the next check
    (failsafe.is_multi_day). Who sent it is in the journal (`watchdog_protect`, `watchdog_flatten`) or the
    dead-man's `deadman_pass` result, not in the id."""
    t = now.astimezone(NY).strftime("%Y%m%d")
    return f"{FAILSAFE_PREFIX}-{failsafe.clean(strategy)[:40]}-{failsafe.clean(symbol)[:12]}-{t}-{purpose}.g{gen}"


def book_reader(journal_path, store, now=lambda: datetime.now(UTC)):
    """The book for the fail-safes: the engine's local journal (read-only), with today's daily-path buys the engine
    may have died before booking (follow-up of #333), else the ledger rows in Supabase."""
    ro = failsafe.ReadOnlyJournal(journal_path)

    def read() -> failsafe.BookView:
        try:
            return failsafe.book_from_journal(ro, today=now().astimezone(NY).date())
        except Exception:
            log.exception("local journal unreadable: reading the ledger rows in Supabase")
        return failsafe.book_from_store(store)

    return read


def main() -> None:
    from kaibot.broker.alpaca import AlpacaPaper
    from kaibot.engine.config import Settings
    from kaibot.engine.journal import journal_path
    from kaibot.engine.run_profile import main_run_net_off
    from kaibot.engine.store import Store

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s watchdog %(message)s")
    # #588: a bad behaviour switch must not stop the watchdog; E36-12 (#1592): nor a missing FRED key it never reads
    settings = Settings.from_env(strict_switches=False, need_fred=False)
    lock = WatchdogLock(settings.data_dir)
    other = lock.claim()
    if other is not None:  # #613: never two watchdogs for one data folder
        log.error("another kaibot watchdog (pid %d) already watches %s: not starting a second one", other,
                  settings.data_dir)
        raise SystemExit(3)
    store = Store(settings.supabase_url, settings.supabase_service_key, writer="watchdog")  # E36-8: its own chain
    broker = AlpacaPaper(settings.alpaca_key, settings.alpaca_secret)
    quick = store.quick()  # the switch is asked while the engine is silent: one short try, else the guard acts
    wd = Watchdog(broker, store, settings.engine_name,
                  net_off=lambda: main_run_net_off(quick, "net_watchdog", broker, datetime.now(UTC)),
                  book=book_reader(journal_path(settings.data_dir), store), local=LocalEngine(settings.data_dir),
                  cancel_log=Path(settings.data_dir) / CANCELS_FILE)
    stop = {"now": False}
    signal.signal(signal.SIGINT, lambda *_: stop.update(now=True))
    signal.signal(signal.SIGTERM, lambda *_: stop.update(now=True))
    log.info("watchdog up: watching heartbeat of %r", settings.engine_name)
    while not stop["now"]:
        other = lock.keep()
        if other is not None:
            log.error("another kaibot watchdog (pid %d) took over %s: this one stops", other, settings.data_dir)
            break
        try:
            st = wd.step()
            if st["state"] not in ("ok", "market_closed", "heartbeat_unreadable_engine_alive"):
                log.info("%s", st)
        except Exception:
            log.exception("watchdog step failed (will retry)")
        for _ in range(POLL_S):
            if stop["now"]:
                break
            time.sleep(1)
    lock.release()


if __name__ == "__main__":
    main()
