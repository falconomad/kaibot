"""Audit 2, ticket 5.12 (#692): the engine starts the daily-bars fetch itself when its night job did not run.

The multi-day rules decide on the daily bar store, which `scripts/fetch_daily.sh` refreshes. Until now only the
service's night job (`com.kaibot.daily`, 03:15 and 07:45 on the Mac, Berlin time) ran it, so a Mac asleep through
both runs had no bars for the previous session, and the engine waited (`multi_day_waiting`, then
`multi_day_data_late` at the deadline) until somebody ran the script by hand: on 25 Nov 2026 the decision came at
16:05 ET, after its send window.

Now, at start-up and on waking (two loop passes more than an hour apart by the wall clock, what engine/gap.py
reports as a frozen process), the engine asks whether the
store is complete for the session whose bars are due (`entry_checks.expected_session`, the deadline the alarm uses)
while that session's decision can still be sent (before the fill session's send window opens, 15:50 ET or 10
minutes before an early close). If it is not, it starts the same script, `scripts/fetch_daily.sh`, as a background
process: its own process group, output appended to logs/fetch_daily.log like the night job's, killed after
FETCH_TIMEOUT_S. The engine's loop only polls it; nothing waits for it. The script holds a lock that the night job
holds too (scripts/fetch_lock.py, data/fetch_daily.lock), so two fetches never run at once: a second one says so and
ends at once. The fetch slows itself to 40 requests a minute while the engine runs (the script's own rule).

What the engine decides and sends does not change: the decision is taken as before, once the bars are in (an
earlier store is the only difference), and `multi_day_data_late` still raises the alarm at the deadline. Without
the script (the Docker image has no scripts/), with KAIBOT_ENGINE_FETCH=0, or without the multi-day path, nothing
is started. Events: `daily_fetch` (started, finished) and `daily_fetch_failed` (a non-zero exit or the timeout).

Audit 3 E-6 / D-15 (#854, M24 10D.3): the start and a wake were the only times the engine asked. A night job that
failed twice (21:15 and 01:45 ET) left an awake engine waiting for a person. Now, once the first check is made (the
start), the engine asks again on its own: when a new session's bars fall due (the deadline, 03:30 ET, the moment
`multi_day_data_late` fires) and every RECHECK_EVERY (30 minutes) after its last check, so a failed or killed fetch
is started again while the decision can still be sent; at most MAX_STARTS per session (the fetch skips what it has
stored, so a retry costs only what is missing). A check that finds the store complete starts nothing, as before.
The Docker image ships the fetch (decision 11: the same image anywhere): without scripts/fetch_daily.sh (and its
Mac .venv) the engine runs scripts/fetch_daily.py with its own interpreter under scripts/fetch_lock.py, then its
offline check, into the store the engine reads (KAIBOT_DAILY_DATA, else <repo>/data). The engine's fetch itself not
being made at start-up is said in the log (it was swallowed without a line).

#1069 (23/5 overnight trading, follow-up to #1068): the Mac's fetch_daily.sh checks every night that the daily bars
are still the regular session's (scripts/check_session_envelope.py, src/kaibot/ingest/session_envelope.py: each
bar's open, high, low and close inside the session's SIP minute range). The image's command now runs that same
script after a download and its offline check that both passed; its verdict never changes the command's exit code
(as in fetch_daily.sh). When a fetch the engine started ends well, the engine reads the report the check saved
(<data>/daily/check/envelope.json), if this run wrote it, and a FAIL becomes the critical event
`daily_bars_off_session` (an ERROR line, so the Healthchecks.io /fail ping of the Mac's night job has its twin):
Alpaca's daily bar may now take prints from outside the regular session. Nothing is blocked: the bars are what
Alpaca serves, and whether to keep them is the owner's call.

D8-3 (audit 8): while the store is held for a person's check (`ingest/data_alarms`, exit 4 of the fetch) no fetch is
started: it would end in exit 4 again, and six of them used up the session's starts by 06:00 ET, so that nothing
followed a later confirmation. Now a hold costs no start, each pass looks whether it is still open, and its confirmation
is a check of its own: the fetch that writes the fetch-complete marker starts within a minute, with a fresh count.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import shlex
import signal
import subprocess
import sys
import time as _time
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

log = logging.getLogger("kaibot.engine")
ET = ZoneInfo("America/New_York")
FETCH_TIMEOUT_S = 45 * 60  # a full refresh at 40 requests a minute takes about 17 minutes
# Second-key review: the coverage check reads the whole view (seconds); this close to the send window only SPY's bar is
# looked at, so a wake at 15:45 never holds the loop before the send
FULL_CHECK_BEFORE = timedelta(minutes=20)
ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts" / "fetch_daily.sh"
PY_SCRIPT = ROOT / "scripts" / "fetch_daily.py"  # #854: what the image ships (no .sh, no .venv there)
LOCK_SCRIPT = ROOT / "scripts" / "fetch_lock.py"
ENVELOPE_SCRIPT = ROOT / "scripts" / "check_session_envelope.py"  # #1069: the regular-session range check (#1068)
ENVELOPE_REPORT = Path("daily") / "check" / "envelope.json"  # where it saves its report, under the data folder
LOG = ROOT / "logs" / "fetch_daily.log"
RECHECK_EVERY = timedelta(minutes=30)  # #854: a check again this long after the last one (D-15's 30 minutes)
MAX_STARTS = 6  # #854: fetches the engine starts for one session's bars at most (each resumes the last)
ENGINE_PER_MIN = 40  # requests a minute while the engine runs (fetch_daily.sh's own rule)


def default_cmd(data: Path | None = None) -> list[str]:
    """The command that fetches: the Mac's scripts/fetch_daily.sh where it is; else (the Docker image, #854) the
    downloader itself with this interpreter, under the night job's lock, then the offline check, into `data` (the
    folder holding daily/, as the engine reads it), then (#1069), when both passed, the regular-session range check
    of #1068, whose verdict never changes the exit code."""
    if SCRIPT.exists():
        return ["/bin/bash", str(SCRIPT)]
    d = Path(data) if data is not None else ROOT / "data"
    py, dl = shlex.quote(sys.executable), shlex.quote(str(PY_SCRIPT))
    q = shlex.quote(str(d))
    former = d / "universe" / "former_members.csv"  # as fetch_daily.sh adds it (story S83), when it is there
    # as fetch_daily.sh: the former-members file when there is one, else the point-in-time members from the
    # membership itself (#847; #848: only such a full run marks the store complete for the live loader)
    extra = f" --symbols-file {shlex.quote(str(former))}" if former.exists() else " --pit-universe"
    both = f"{py} {dl} --data {q} --per-min {ENGINE_PER_MIN} --lock-held{extra} && {py} {dl} --data {q} --check"
    env = shlex.quote(str(ENVELOPE_SCRIPT))
    both = (f"{both}; rc=$?; if [ $rc = 0 ]; then echo 'Checking the session envelope of the last session bars'; "
            f"{py} {env} --data {q} --per-min {ENGINE_PER_MIN} || true; fi; exit $rc")
    return [sys.executable, str(LOCK_SCRIPT), str(d / "fetch_daily.lock"), "--", "/bin/sh", "-c", both]


class EngineFetch:
    """`wake(why)` asks for a check (at the start, on waking); `step()`, every loop pass, makes that check and
    starts the fetch when it is wanted, and polls a running one. `missing(k, now)`: why session k's daily view is
    not usable now (None: it is). `send_from(day)`: the ET time the send window of `day` opens. Never raises."""

    def __init__(self, missing: Callable[[date, datetime], str | None], prev_session: Callable[[date], date],
                 next_session: Callable[[date], date], send_from: Callable[[date], time],
                 event: Callable[[str, dict], None] = lambda kind, body: None,
                 now: Callable[[], datetime] = lambda: datetime.now(UTC), *,
                 cmd: Sequence[str] | None = None, cwd: Path = ROOT, log_path: Path | None = LOG,
                 timeout_s: float = FETCH_TIMEOUT_S, clock: Callable[[], float] = _time.monotonic,
                 popen: Callable[..., subprocess.Popen] = subprocess.Popen,
                 envelope: Path | None = None, held: Callable[[], str | None] = lambda: None) -> None:
        self.missing, self.prev_session, self.next_session, self.send_from = (missing, prev_session, next_session,
                                                                              send_from)
        self.event, self.now, self.clock = event, now, clock
        self.cmd = list(cmd) if cmd is not None else default_cmd()
        self.cwd, self.log_path, self.timeout_s, self.popen = Path(cwd), log_path, timeout_s, popen
        self.proc: subprocess.Popen | None = None
        self._started: float | None = None
        self._for: str | None = None  # the session the running fetch is for
        self._asked: str | None = None
        self._log = None
        self._last_step: datetime | None = None  # the wall clock at the last pass (a jump: the Mac slept)
        self._checked_at: datetime | None = None  # #854: the last check (None: none yet, nothing is asked alone)
        self._checked_for: date | None = None  # the session whose bars were due at that check
        self.starts: dict[str, int] = {}  # #854: session -> fetches started for its bars
        self.envelope = Path(envelope) if envelope is not None else None  # #1069: the range check's saved report
        self.held = held  # D8-3: why the store waits for a person (None: it does not)
        self._was_held = False
        self._envelope_before: int | None = None  # its mtime_ns when the fetch started (None: not there)

    def wake(self, why: str) -> None:
        self._asked = why

    def status(self) -> dict | None:
        if self.proc is None:
            return None
        return {"running": True, "session": self._for, "pid": self.proc.pid}

    def step(self) -> None:
        try:
            from kaibot.engine.gap import GAP_S

            now = self.now()
            if self._last_step is not None and (now - self._last_step).total_seconds() > GAP_S:
                self.wake("waking")  # the loop was frozen for over an hour: the Mac asleep, as engine/gap.py says
            self._last_step = now
            self._poll()
            if self._held():
                return
            if self._asked is None and self.proc is None and self._checked_at is not None:
                self._ask_again(now)
            if self._asked is not None and self.proc is None:
                why, self._asked = self._asked, None
                self._maybe_start(why)
        except Exception:  # a fetch must never cost the engine a pass
            log.exception("engine fetch step failed")

    def _held(self) -> bool:
        """D8-3: is the store held now? Its confirmation asks for a fetch and starts the session's count again."""
        why = self.held()
        if why and not self._was_held:
            log.warning("no fetch is started while the daily prices are held: %s", why)
        elif self._was_held and not why:
            self.starts.clear()
            self.wake("confirmed")
        self._was_held = bool(why)
        return self._was_held

    def _ask_again(self, now: datetime) -> None:
        """#854: a check of its own: a new session's bars have fallen due since the last check (the deadline), or
        RECHECK_EVERY has passed since it."""
        from kaibot.ingest.entry_checks import expected_session

        if expected_session(now, self.prev_session) != self._checked_for:
            self.wake("deadline")
        elif now - self._checked_at >= RECHECK_EVERY:
            self.wake("late")

    # ------------------------------------------------------------------
    def due(self, now: datetime) -> tuple[date, str] | None:
        """(session, why) when its bars are due, missing, and its decision can still be sent; else None."""
        from kaibot.ingest.entry_checks import expected_session

        k = expected_session(now, self.prev_session)
        fill = self.next_session(k)
        opens = datetime.combine(fill, self.send_from(fill), ET)
        if now >= opens:
            return None  # the window of the decision these bars are for has opened: a fetch now changes nothing
        why = self.missing(k, now, full=now < opens - FULL_CHECK_BEFORE)
        return (k, why) if why else None

    def _maybe_start(self, asked: str) -> None:
        from kaibot.ingest.entry_checks import expected_session

        now = self.now()
        self._checked_at, self._checked_for = now, expected_session(now, self.prev_session)
        due = self.due(now)
        if due is None:
            return
        k, why = due
        if self.starts.get(str(k), 0) >= MAX_STARTS:
            if self.starts[str(k)] == MAX_STARTS:  # said once
                self.starts[str(k)] += 1
                log.error("daily bars of %s still missing (%s) after %d fetches by the engine: none started again; "
                          "see logs/fetch_daily.log", k, why[:160], MAX_STARTS)
            return
        if self.cmd[0] == "/bin/bash" and not Path(self.cmd[-1]).exists():
            log.warning("daily bars of %s missing (%s) and no %s here: not fetched by the engine", k, why[:160],
                        self.cmd[-1])
            return
        if self.log_path is not None:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            self._log = open(self.log_path, "a")  # noqa: SIM115 - closed when the fetch ends
            self._log.write(f"== {now.astimezone(ET):%Y-%m-%d %H:%M:%S %Z} started by the engine ({asked})\n")
            self._log.flush()
        out = self._log if self._log is not None else subprocess.DEVNULL
        self._envelope_before = _mtime(self.envelope)
        self.proc = self.popen(self.cmd, cwd=str(self.cwd), stdin=subprocess.DEVNULL, stdout=out,
                               stderr=subprocess.STDOUT, start_new_session=True, env=dict(os.environ))
        self._started, self._for = self.clock(), str(k)
        self.starts[str(k)] = self.starts.get(str(k), 0) + 1
        body = {"state": "started", "session": str(k), "why": why[:200], "asked": asked, "pid": self.proc.pid,
                "attempt": self.starts[str(k)]}
        log.warning("daily bars of %s missing at %s (%s): the engine starts ./scripts/fetch_daily.sh (pid %s; "
                    "log logs/fetch_daily.log)", k, asked, why[:160], self.proc.pid)
        self.event("daily_fetch", body)

    def _poll(self) -> None:
        p = self.proc
        if p is None:
            return
        rc = p.poll()
        took = self.clock() - (self._started if self._started is not None else self.clock())
        if rc is None and took < self.timeout_s:
            return
        if rc is None:  # past the bound: the whole group (bash, the downloader, caffeinate)
            with contextlib.suppress(Exception):
                os.killpg(p.pid, signal.SIGTERM)
            with contextlib.suppress(Exception):
                rc = p.wait(timeout=10)
            if rc is None:
                with contextlib.suppress(Exception):
                    os.killpg(p.pid, signal.SIGKILL)
                    p.wait(timeout=5)
            rc = "timeout"
        body = {"session": self._for, "exit": rc, "took_s": int(took)}
        self.proc, self._started, self._for = None, None, None
        if self._log is not None:
            with contextlib.suppress(Exception):
                self._log.close()
            self._log = None
        if rc == 0:
            log.info("the engine's daily fetch finished (%s s)", body["took_s"])
            rep = self._envelope_report()
            if rep is not None:
                body["envelope"] = rep.get("verdict")
            self.event("daily_fetch", {"state": "finished", **body})
            if rep is not None and rep.get("verdict") == "FAIL":
                log.error("daily bars of %s outside the regular session: %s (see %s)", rep.get("session"),
                          str(rep.get("why"))[:200], self.envelope)
                self.event("daily_bars_off_session", {
                    "session": rep.get("session"), "why": str(rep.get("why"))[:300],
                    "compared": rep.get("compared"), "keys_outside": list(rep.get("keys_outside") or [])[:20],
                    "findings": list(rep.get("findings") or [])[:10],
                    "action": "check whether Alpaca's daily bars now include extended-hours or overnight prints "
                              "(docs/ops/daily_bars.md, #1068)"})
        else:
            held = self.held()
            log.error("the engine's daily fetch failed (exit %s after %s s): see logs/fetch_daily.log; %s", rc,
                      body["took_s"], held or "multi_day_data_late raises the alarm at the deadline; the engine tries "
                                              f"again in {RECHECK_EVERY.seconds // 60} minutes")
            if held:  # the event says why, and that a person is needed
                body["held"] = held[:200]
            self.event("daily_fetch_failed", body)


    def _envelope_report(self) -> dict | None:
        """#1069: the range check's report, when this fetch wrote it (its file changed since the start); else None."""
        if self.envelope is None:
            return None
        now = _mtime(self.envelope)
        if now is None or now == self._envelope_before:
            return None  # not run (the fetch or its check failed first, or no keys), or an older night's report
        try:
            rep = json.loads(self.envelope.read_text())
        except Exception:  # a report half-written or unreadable: said, never fatal
            log.warning("the session envelope report %s could not be read", self.envelope)
            return None
        return rep if isinstance(rep, dict) else None


def _mtime(p: Path | None) -> int | None:
    try:
        return p.stat().st_mtime_ns if p is not None else None
    except OSError:
        return None


def for_engine(eng) -> EngineFetch | None:
    """The engine's fetch, or None: no multi-day path, or KAIBOT_ENGINE_FETCH=0."""
    from kaibot.common import switches

    daily = getattr(eng, "daily", None)
    if daily is None or not switches.get("KAIBOT_ENGINE_FETCH"):
        return None
    load = daily.load

    def missing(k: date, now: datetime, full: bool = True) -> str | None:
        from kaibot.engine.live_daily import DataNotReady, StoreFailedCheck

        quick = getattr(load, "available", None)
        if quick is not None:
            why = quick(k, now)
            if why or not full:
                return why
        try:  # the view itself: a refresh that stopped part-way leaves SPY's bar but too few stocks
            load(k, now)
        except StoreFailedCheck:
            return None  # a bar fails the integrity check: a fetch does not cure that (docs/ops/daily_bars.md)
        except DataNotReady as e:
            return str(e)
        return None

    data = switches.get("KAIBOT_DAILY_DATA") or ROOT / "data"  # the store the engine reads (engine/__main__.py)
    return EngineFetch(missing, daily.prev_session, daily.next_session, daily.send_from,
                       event=lambda kind, body: eng.store.event(kind, body, eng._rid()), now=eng.now,
                       cmd=default_cmd(Path(data)), envelope=Path(data) / ENVELOPE_REPORT,
                       held=getattr(load, "held", None) or (lambda: None))
