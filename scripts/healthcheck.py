#!/usr/bin/env python3
"""Free alarms for the always-on engine (issue #121, audit H3): pings a Healthchecks.io check.

Healthchecks.io (free plan) e-mails or pushes when the pings stop or a `/fail` ping arrives. This script is a
separate process next to the engine. It never imports the engine and never sits on the order path: it only reads
the engine's log file and makes short HTTP calls (10 s timeout, in a background thread).

    healthcheck.py start|success|fail|log [message]   one ping (fail/log carry the message); exit 0 also when it was
        not sent. With --confirm: exit 3 unless Healthchecks.io took it (#2051: no URL, no answer, an unknown check)
    healthcheck.py watch --log FILE [--log FILE2] --pid PID
        start ping, then every 5 minutes a success ping while process PID is alive and the engine is not stalled;
        a /fail ping (with the log line) on every event the engine's registry marks critical (#833: a halt, a sale
        the broker refused all through the send window, books that differ from the broker, ...), and on a lease
        loss, a refused start or refused session, an incomplete flatten or a watchdog trip; a /fail when the engine
        stops ticking mid-session;
        a /fail when the disk holding --disk (default: the repo) has less than 10 GB free, and no success ping
        while it stays that low (so the check stays red), repeated at most every 30 minutes.
    healthcheck.py disk [--disk PATH] [--min-gb 10]
        one disk check: a /fail ping and exit 1 when free space is under the limit; else nothing sent, exit 0
        (never a success ping: that would mark a stopped engine as up).

The URL comes from HEALTHCHECKS_PING_URL in the environment, or from that one line of the secrets file given with
--env-file (no other line is read). Unset: one log line, then nothing. The URL is never printed.
    --check daily|release   (audit 6 O-10, #1558; O-3, #1551) ping a check of that job's own instead of the engine's:
        HEALTHCHECKS_DAILY_URL (the nightly job and its backup) or HEALTHCHECKS_RELEASE_URL (the auto-release job,
        its roll-back included). A /fail there stays red until that job's own next success; on the engine's check the
        watcher's next success ping (every 5 minutes) turned it green again. Unset: the engine's check, as before,
        and a `success` goes there as a `log`: a job that ended well says nothing about the engine (R3-OPS-2).
Stdlib only, Python 3.9+ (macOS /usr/bin/python3 is enough in Docker mode). Runbook: docs/ops/always_on.md.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import sys
import threading
import time
import urllib.request

ENV_KEY = "HEALTHCHECKS_PING_URL"
# O-10 (#1558): a job's own check, so the engine watcher's success pings never turn the job's /fail green
CHECK_KEYS = {"engine": ENV_KEY, "daily": "HEALTHCHECKS_DAILY_URL", "release": "HEALTHCHECKS_RELEASE_URL"}
TIMEOUT_S = 10
EVERY_S = 300  # success ping while alive
STALL_S = 600  # no tick for this long, mid-session: stalled
REPEAT_S = 1800  # the same kind of alarm at most once per 30 minutes
SUFFIX = {"success": "", "start": "/start", "fail": "/fail", "log": "/log"}
DISK_MIN_GB = 10  # audit 2 7.4 (#714): a full disk stops journal writes, and the engine then refuses to start
DISK_EVERY_S = 60  # how often `watch` looks at the disk
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# #833 (audit 3, O-18): every event the registry (src/kaibot/engine/event_names.py) marks `critical` is an alarm, and
# this one rule is all of it. The store that writes such an event logs `critical event <name>: <text> | <detail>`
# first (event_names.note, alert_line), in engine.log or watchdog.log; the name is the alarm's kind. A new critical
# event needs no line in this file (tests/test_critical_event_alarms.py holds the two ends together). Until #833 a
# critical event paged only if someone had also added a pattern below for a log line near it: a sale the broker
# refused to the end of the send window had none.
CRITICAL = re.compile(r"critical event ([a-z0-9_]+)")
# Log lines that mean "a person should look" and are not a critical event of the registry (the lease, a refused
# session, the watchdog's trip, the warnings of M9), or that are logged before the event is written (a halt, an
# unclean account: the same kind as the event's alarm, so the two lines of one occurrence are one ping). Texts come
# from kaibot.engine (core, lease, __main__, watchdog); each must still be a line of that source
# (tests/test_critical_event_alarms.py: the watchdog's flatten line had changed under its pattern).
ALERTS = [
    ("halt", re.compile(r"entries halted: ")),  # every fail-closed halt, drift included ("entries halted: drift")
    ("lease_lost", re.compile(r"The engine lease is no longer ours|engine stopped: lease lost")),
    ("lease_refused", re.compile(r"Another Kaibot engine holds the lease|The engine lease could not be checked")),
    ("session_refused", re.compile(r"session refused: ")),
    ("flatten_incomplete", re.compile(r"flatten \(.*\) incomplete")),
    ("account_not_clean", re.compile(r"account not clean: ")),
    ("watchdog_tripped", re.compile(r"engine heartbeat .* old: entries canceled")),
    ("watchdog_flatten", re.compile(r"close minus 5 min with the engine down")),  # "15:55 ..." until #154
    # QA-Ops (#523): M9's alerts are ERROR lines and health events; without these they reach only someone who opens
    # the Health page. Each is logged once per occurrence (a poison cause at most hourly, a skew when it starts, a
    # calendar once per session), and the same kind pings at most once per 30 minutes.
    ("replica_poison", re.compile(r"replica poison: ")),
    ("replica_backlog", re.compile(r"replica backlog: ")),
    ("clock_skew", re.compile(r"clock skew: ")),  # not "clock skew over: ..."
    ("calendar_expiring", re.compile(r"calendar expiring: ")),
    # QA-Ops (24-25 Nov 2026 incident): the engine was down or frozen (the Mac asleep) for more than an hour
    ("engine_gap", re.compile(r"engine gap: ")),
    # audit 2, 5.13 (#693): the engine wrote an event name its registry lacks (logged once per name and process)
    ("unregistered_event", re.compile(r"is not registered in engine/event_names\.py")),
]
TICK = re.compile(r" tick \{")
MINUTE = re.compile(r"'minute': (-?\d+)")
LOOP_ERROR = re.compile(r"loop error \(will retry\)")  # kaibot.engine.__main__: a pass that raised
NOT_DELIVERED = 3  # the exit code of `--confirm` when the ping did not arrive (1: disk low, 2: usage)


def log(msg: str) -> None:
    print(time.strftime("%Y-%m-%d %H:%M:%S") + " healthcheck " + msg, file=sys.stderr, flush=True)


def url_from(env: dict, env_file: str | None, key: str = ENV_KEY) -> str:
    url = (env.get(key) or "").strip()
    if not url and env_file and os.path.isfile(env_file):
        with open(env_file, encoding="utf-8") as f:
            for line in f:
                if line.startswith(key + "="):
                    url = line.split("=", 1)[1].split(" #", 1)[0].strip().strip("'\"")
                    break
    return url.rstrip("/")


def check_url(env: dict, env_file: str | None, check: str = "engine") -> str:
    """The URL of `check`'s own Healthchecks check, else the engine's (the behaviour before #1558)."""
    return url_from(env, env_file, CHECK_KEYS[check]) or url_from(env, env_file)


class Pinger:
    """Sends pings without blocking the caller. No URL: logs once and does nothing."""

    def __init__(self, url: str, opener=urllib.request.urlopen, check: str = "engine"):
        self.url, self.opener = url, opener
        self.threads: list[threading.Thread] = []
        self.answer: bytes | None = None  # what the service said to the last ping that got an answer
        if not url:
            own = CHECK_KEYS[check]  # O8-10 (#2043): the job's own setting is named too, not only the engine's
            what = (f"{ENV_KEY} is not set: alarms are off" if own == ENV_KEY else
                    f"neither {own} nor {ENV_KEY} is set: the {check} job's alarms are off")
            log(f"{what} (docs/ops/always_on.md, step 1)")

    def send(self, kind: str, body: str = "") -> None:
        if not self.url:
            return
        t = threading.Thread(target=self._post, args=(kind, body), daemon=True)
        t.start()
        self.threads.append(t)
        self.threads = [x for x in self.threads if x.is_alive()]

    def _post(self, kind: str, body: str) -> None:
        req = urllib.request.Request(self.url + SUFFIX[kind], data=body[:2000].encode("utf-8", "replace"),
                                     method="POST", headers={"User-Agent": "kaibot-healthcheck"})
        try:
            with self.opener(req, timeout=TIMEOUT_S) as r:
                self.answer = r.read()
        except Exception as e:  # an alarm channel must never take anything down
            log(f"{kind} ping failed: {type(e).__name__}")

    def wait(self, timeout: float = TIMEOUT_S + 1) -> None:
        for t in list(self.threads):
            t.join(timeout)


def disk_free(path: str) -> int | None:
    """Free bytes on the volume holding `path` (for an unprivileged user); None when it cannot be read."""
    try:
        return shutil.disk_usage(path).free
    except OSError:
        return None


def disk_problem(free: int | None, min_gb: float = DISK_MIN_GB, path: str = "") -> str | None:
    """The alarm text when `free` bytes is under `min_gb` GB (10^9 bytes, as macOS counts), else None. Unreadable
    is not an alarm: the alarm channel must not cry wolf on a transient error."""
    if free is None or free >= min_gb * 1e9:
        return None
    return f"disk low: {free / 1e9:.1f} GB free{' on ' + path if path else ''} (limit {min_gb:g} GB)"


def mid_session(minute: int) -> bool:
    """Before audit 6 O6-7 (#1555): a tick in minutes 0-199 or 210-379 had to be followed by another; silence after
    any other minute counted as the close. That left the send window (minutes 380-387, 15:50-15:57 ET) and minutes
    200-209 blind. Kept only as the fallback for a day the calendar cannot be read (see close_minute)."""
    return 0 <= minute < 200 or 210 <= minute < 380


try:
    from zoneinfo import ZoneInfo

    ET = ZoneInfo("America/New_York")
except Exception:  # no tz database: the session-time rules below are off, the fixed minutes stay
    ET = None
_CAL: list = []  # [nyse_sessions module or None], loaded once


def calendar():
    """The local NYSE calendar (src/kaibot/ingest/nyse_sessions.py, or the copy beside this file that
    install_auto_release.sh makes), or None. Stdlib only; on Python 3.9/3.10 (macOS /usr/bin/python3) the module's
    `from datetime import UTC` is given datetime.timezone.utc first. Never raises."""
    if _CAL:
        return _CAL[0]
    mod = None
    try:
        import datetime as _dt
        import importlib.util

        if not hasattr(_dt, "UTC"):
            _dt.UTC = _dt.timezone.utc  # type: ignore[attr-defined]  # noqa: UP017 (3.9 has no UTC)
        here = os.path.dirname(os.path.abspath(__file__))
        for path in (os.path.join(here, "nyse_sessions.py"),
                     os.path.join(REPO, "src", "kaibot", "ingest", "nyse_sessions.py")):
            if os.path.isfile(path):
                spec = importlib.util.spec_from_file_location("kaibot_hc_nyse_sessions", path)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)  # type: ignore[union-attr]
                break
    except Exception as e:  # an alarm channel must never take anything down
        log(f"NYSE calendar not readable ({type(e).__name__}): the stall alarm uses fixed session minutes")
        mod = None
    _CAL.append(mod)
    return mod


FULL_DAY_MIN, EARLY_DAY_MIN = 390, 210  # regular session minutes: 09:30-16:00, 09:30-13:00 (early close)
LAST_TICKS = 2  # the engine's last logged ticks of a session are minutes close-2 and close-1 (then market_closed)
MIN_SILENCE_S = 300  # silence shorter than this is never a stall (a slow send-window tick, a long step)


def session_of(ts: float, cal=None):
    """(session day, close minute, the close as epoch seconds) for the New York date of `ts`, or None when the
    calendar cannot be read. A date the calendar has no session for, but on which the engine ticks, is taken as a
    full day (the engine knows better than this copy)."""
    cal = cal if cal is not None else calendar()
    if cal is None or ET is None:
        return None
    from datetime import datetime, timedelta

    et = datetime.fromtimestamp(ts, ET)
    day = et.date()
    minutes = EARLY_DAY_MIN if cal.early_close(day) else FULL_DAY_MIN
    open_ = datetime(day.year, day.month, day.day, 9, 30, tzinfo=ET)
    return day, minutes, (open_ + timedelta(minutes=minutes)).timestamp()


def in_session(ts: float, cal=None) -> bool:
    """`ts` is inside a regular session (NYSE calendar; without it, a weekday 09:30-16:00 New York)."""
    cal = cal if cal is not None else calendar()
    if ET is None:
        return False
    from datetime import datetime

    et = datetime.fromtimestamp(ts, ET)
    if cal is not None and not cal.is_session(et.date()):
        return False
    if cal is None and et.weekday() >= 5:
        return False
    close = (13, 0) if cal is not None and cal.early_close(et.date()) else (16, 0)
    return (9, 30) <= (et.hour, et.minute) < close


class Monitor:
    """Turns engine log lines and the passing of time into pings. Pure apart from `ping` and `now`."""

    def __init__(self, ping, now=time.time, every_s=EVERY_S, stall_s=STALL_S, repeat_s=REPEAT_S,
                 disk=None, disk_min_gb: float = DISK_MIN_GB, disk_every_s: float = DISK_EVERY_S, cal=None):
        self.ping, self.now = ping, now
        self.every_s, self.stall_s, self.repeat_s = every_s, stall_s, repeat_s
        self.disk, self.disk_min_gb, self.disk_every_s = disk, disk_min_gb, disk_every_s  # disk(): free bytes
        self.disk_low: str | None = None
        self.disk_checked: float | None = None
        self.last_success = now()  # the start ping counts: a crash loop must not flip the check up every minute
        self.last_tick: tuple[float, int] | None = None
        self.sent: dict[str, float] = {}
        self.stalled = False
        self.cal = cal  # the NYSE calendar (tests pass a stand-in); None: calendar() loads the local copy
        self.started = now()
        self.loop_error = False  # the engine's last loop pass raised (`loop error (will retry)`); a tick clears it

    def line(self, text: str) -> None:
        text = text.rstrip("\n")
        if TICK.search(text):
            m = MINUTE.search(text)
            self.last_tick = (self.now(), int(m.group(1)) if m else -1)
            self.loop_error = False
            return
        if LOOP_ERROR.search(text):
            self.loop_error = True
            return
        crit = CRITICAL.search(text)
        if crit:  # #833: any critical event of the registry; the event's name is the kind (one ping per 30 minutes)
            self.alarm(crit.group(1), text)
            return
        for kind, pat in ALERTS:
            if pat.search(text):
                self.alarm(kind, text)
                return

    def alarm(self, kind: str, text: str) -> None:
        t = self.now()
        if kind in self.sent and t - self.sent[kind] < self.repeat_s:
            return
        self.sent[kind] = t
        self.ping("fail", f"kaibot {kind}: {text}"[:1000])

    def is_stalled(self) -> bool:
        """Audit 6 O6-7 / E36-9 (#1555): silence after a tick is a stall unless that tick was one of the session's
        last (minute close-2 or later, by the NYSE calendar: 390 minutes, 210 on an early close). The send window
        (minutes 380-387) and minutes 200-209 of a full day are judged like any other: silence of STALL_S, or from
        the close minus 1 minute on, whichever is first, but never less than MIN_SILENCE_S. A tick with no minute,
        or before the open, is not judged (as before)."""
        if self.last_tick is None:
            return False
        t0, minute = self.last_tick
        age = self.now() - t0
        if minute < 0 or age >= 6 * 3600:
            return False
        sess = session_of(t0, self.cal)
        if sess is None:  # no calendar: the fixed minutes of before #1555, the send window included now
            return (mid_session(minute) or 380 <= minute < FULL_DAY_MIN - LAST_TICKS) and age >= self.stall_s
        _day, close_min, close_ts = sess
        if minute >= close_min - LAST_TICKS:
            return False
        due = max(t0 + MIN_SILENCE_S, min(t0 + self.stall_s, close_ts - 60))
        return self.now() >= due

    def quiet_in_session(self) -> bool:
        """No tick for STALL_S (counted from this watcher's start when none came yet) while a session is open, or
        the engine's last word is a loop error: no success ping then (audit 6 O6-7 / E36-9, #1555). A success ping
        is proof of a working engine, not of a live process."""
        if self.loop_error:
            return True
        t = self.now()
        last = self.last_tick[0] if self.last_tick else self.started
        return t - last >= self.stall_s and in_session(t, self.cal)

    def check_disk(self) -> None:
        t = self.now()
        if self.disk is None or (self.disk_checked is not None and t - self.disk_checked < self.disk_every_s):
            return
        self.disk_checked = t
        self.disk_low = disk_problem(self.disk(), self.disk_min_gb)
        if self.disk_low:
            self.alarm("disk_low", self.disk_low)

    def periodic(self, alive: bool) -> None:
        if not alive:
            return
        self.check_disk()
        if self.disk_low:  # no success ping while the disk is low: the check stays red until there is room
            return
        if self.is_stalled():
            if not self.stalled:
                self.stalled = True
                age = int((self.now() - self.last_tick[0]) / 60)
                self.ping("fail", f"kaibot stalled: no engine tick for {age} minutes during the session")
            return
        self.stalled = False
        if self.quiet_in_session():  # alive is not working: the check goes red by itself when this lasts
            return
        t = self.now()
        if t - self.last_success >= self.every_s:
            self.last_success = t
            self.ping("success", "")


def pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


class Tail:
    """Follows a file from its current end; survives truncation (copy-truncate rotation) and replacement."""

    def __init__(self, path: str):
        self.path, self.f, self.ino = path, None, None
        self._open(at_end=True)

    def _open(self, at_end: bool) -> None:
        try:
            self.f = open(self.path, encoding="utf-8", errors="replace")  # noqa: SIM115
            self.ino = os.fstat(self.f.fileno()).st_ino
            if at_end:
                self.f.seek(0, os.SEEK_END)
        except OSError:
            self.f = None

    def lines(self) -> list[str]:
        if self.f is None:
            self._open(at_end=False)
            if self.f is None:
                return []
        try:
            st = os.stat(self.path)
            if st.st_ino != self.ino:
                self.f.close()
                self._open(at_end=False)
            elif st.st_size < self.f.tell():
                self.f.seek(0)
        except OSError:
            return []
        return self.f.readlines() if self.f else []


def watch(pinger: Pinger, logs: list[str], pid: int, poll_s: float = 1.0, disk_path: str = REPO,
          disk_min_gb: float = DISK_MIN_GB) -> None:
    mon = Monitor(pinger.send, disk=lambda: disk_free(disk_path), disk_min_gb=disk_min_gb)
    tails = [Tail(p) for p in logs]
    pinger.send("start", "kaibot engine starting")
    while True:
        alive = pid_alive(pid)
        for t in tails:
            for ln in t.lines():
                mon.line(ln)
        if not alive:
            break
        mon.periodic(True)
        time.sleep(poll_s)
    pinger.wait()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("action", choices=["start", "success", "fail", "log", "watch", "disk"])
    ap.add_argument("message", nargs="?", default="")
    ap.add_argument("--env-file", default=os.environ.get("KAIBOT_ENV_FILE"))
    ap.add_argument("--log", action="append", default=[])
    ap.add_argument("--pid", type=int)
    ap.add_argument("--disk", default=REPO, help="a path on the volume to watch (default: the repo)")
    ap.add_argument("--min-gb", type=float, default=DISK_MIN_GB)
    ap.add_argument("--check", choices=sorted(CHECK_KEYS), default="engine",
                    help="whose Healthchecks check: the engine's (default), the nightly job's or auto-release's")
    ap.add_argument("--confirm", action="store_true", help=f"one ping: exit {NOT_DELIVERED} unless it was delivered")
    a = ap.parse_args(argv)
    pinger = Pinger(check_url(dict(os.environ), a.env_file, a.check), urllib.request.urlopen, a.check)
    if a.action == "watch":
        if not a.pid or not a.log:
            ap.error("watch needs --pid and --log")
        if pinger.url:
            watch(pinger, a.log, a.pid, disk_path=a.disk, disk_min_gb=a.min_gb)
        return 0
    if a.action == "disk":
        why = disk_problem(disk_free(a.disk), a.min_gb, a.disk)
        if why:
            log(why)
            pinger.send("fail", f"kaibot disk_low: {why}")
            pinger.wait()
        return 1 if why else 0
    if a.action == "success" and not url_from(dict(os.environ), a.env_file, CHECK_KEYS[a.check]):
        a.action = "log"  # this job has no check of its own: only the engine's watcher may turn the engine's green
    pinger.send(a.action, a.message)
    pinger.wait()
    # a ping for an unknown check, or one too many, is answered 200 too: "OK (not found)", "OK (rate limited)"
    if a.confirm and (pinger.answer or b"").strip() != b"OK":
        return NOT_DELIVERED
    return 0


if __name__ == "__main__":
    sys.exit(main())
