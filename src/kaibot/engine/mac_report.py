"""Audit 8 O8-4 (#2042): what the Mac's service knows and the dashboard did not: whether its alarms are on, and how the
last nightly job ended.

Without HEALTHCHECKS_PING_URL every alarm of the Mac (a refused journal, a crash loop, a full disk, a failed backup) was
one line in a log on the Mac: on 22 Dec 2026 the off-box backup had failed for days and nobody was told. The service
(scripts/service_run.sh) now leaves two small files in data/live, and the main loop reports them:

- `mac_alarms.json`   {"at", "engine", "daily", "release"}: true where a ping address is set (never the address);
- `daily_job.json`    {"at", "failed": [steps], "why": [codes]}: the last nightly job.

In the heartbeat as `mac` (Safety shows a line from it, no migration needed), and as one health event per change:
`mac_alarms_off`, `daily_job_failed`. What was said is kept in `mac_said.json`, so a restart does not repeat it.
Alarms that stay off are said again REPEAT_DAYS New York days later: the phone's push (migration 0112) may be applied
after the first word, and a push every day for a state the owner knows would be too much.
A report only: it decides nothing, and an unreadable file is no report. No file (an engine started by hand, a server):
nothing is said."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ALARMS, DAILY, SAID = "mac_alarms.json", "daily_job.json", "mac_said.json"
CHECKS = ("engine", "daily", "release")
REPEAT_DAYS = 7
NY = ZoneInfo("America/New_York")
_WORD = re.compile(r"[a-z][a-z0-9_]{0,40}")


def _read(path: Path) -> dict:
    try:
        d = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def _words(v: object) -> list[str]:
    return [x for x in v if isinstance(x, str) and _WORD.fullmatch(x)][:10] if isinstance(v, list) else []


class MacReport:
    def __init__(self, data_dir: str | Path, event: Callable[[str, dict], object]) -> None:
        self.dir, self.event = Path(data_dir), event

    def read(self) -> dict:
        """{} when the service left nothing, else {"alarms_off": [...], "daily": {...}} (each only when known)."""
        out: dict = {}
        a = _read(self.dir / ALARMS)
        if all(isinstance(a.get(k), bool) for k in CHECKS):
            out["alarms_off"] = [k for k in CHECKS if not a[k]]
        d = _read(self.dir / DAILY)
        if isinstance(d.get("at"), str) and isinstance(d.get("failed"), list):
            out["daily"] = {"at": d["at"][:40], "failed": _words(d["failed"]), "why": _words(d.get("why"))}
        return out

    @staticmethod
    def _due(said: object, today: date) -> bool:
        """Never said, said a week ago, or a day nobody can read (a note of before; a clock that was wrong)."""
        try:
            return not 0 <= (today - date.fromisoformat(str(said))).days < REPEAT_DAYS
        except ValueError:
            return True

    def step(self, now: datetime | None = None) -> dict:
        """The report for this beat; writes an event for what is new. Never raises for a file."""
        told, today = self.read(), (now or datetime.now(UTC)).astimezone(NY).date()
        if not told:
            return told
        said = _read(self.dir / SAID)
        off = told.get("alarms_off")
        tell = bool(off) and (off != said.get("alarms_off") or self._due(said.get("alarms_day"), today))
        new = {"alarms_off": told.get("alarms_off", said.get("alarms_off")),
               "alarms_day": today.isoformat() if tell else said.get("alarms_day"),
               "daily": told["daily"]["at"] if "daily" in told else said.get("daily")}
        if new == said:
            return told
        tmp = self.dir / (SAID + ".tmp")
        try:  # first the note, then the event: a disk that cannot keep the note must not get an event every 10 s
            tmp.write_text(json.dumps(new))
            tmp.replace(self.dir / SAID)
        except OSError:
            return told
        if tell:
            self.event("mac_alarms_off", {"checks": off})
        if "daily" in told and told["daily"]["failed"] and new["daily"] != said.get("daily"):
            self.event("daily_job_failed", told["daily"])
        return told
