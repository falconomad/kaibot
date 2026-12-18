"""Audit 6, A6-4 (#1514, PR #1704): a shadow pre-open review that fails 3+ sessions in a row carries `alarm` on its
record (agents/preopen_shadow.py), and the engine's daily path now sends it: `live_daily._shadow_collect` writes
`preopen_shadow_failing` (warn, a health event listed by kb_health from 0088) beside the record's usual event.
An observer: nothing on the order path reads either."""

from __future__ import annotations

from datetime import date

from kaibot.agents import preopen_shadow as ps
from kaibot.engine import event_names as en
from kaibot.engine.live_daily import LiveDaily

R = "trend_momentum"


class Shadow:
    def __init__(self, recs: dict[str, dict]):
        self.recs = recs

    def finished(self):
        return [(R, s) for s in self.recs]

    def collect(self, rule, session: date):
        return self.recs[session.isoformat()]


class Journal:
    def __init__(self):
        self.rows = []

    def append(self, kind, rec):
        self.rows.append((kind, rec))


class Path:
    """The parts `_shadow_collect` reads."""

    def __init__(self, recs):
        self.shadow = Shadow(recs)
        self.journal = Journal()
        self.events: list[tuple[str, dict]] = []

    def _send_entry(self, rule, session, kind):
        return None

    def event(self, kind, body):
        self.events.append((kind, body))


def _rec(session: str, n: int, alarm: str | None = None) -> dict:
    r = {"strategy": R, "session": session, "status": "failed", "mode": "shadow", "acted": False,
         "error": "HTTP 400", "failures_in_a_row": n, "verdicts": []}
    if alarm:
        r["alarm"] = alarm
    return r


def test_a6_4_a_record_with_an_alarm_sends_preopen_shadow_failing():
    alarm = f"the shadow pre-open review of {R} has failed 3 sessions in a row; last: HTTP 400"
    p = Path({"2026-12-15": _rec("2026-12-15", 2), "2026-12-16": _rec("2026-12-16", 3, alarm)})
    LiveDaily._shadow_collect(p)
    kinds = [k for k, _ in p.events]
    assert kinds == [ps.EVENT, ps.EVENT, "preopen_shadow_failing"]
    body = p.events[-1][1]
    assert body == ps.alarm_event(_rec("2026-12-16", 3, alarm))
    assert body["failures_in_a_row"] == 3 and body["alarm"] == alarm
    assert len(p.journal.rows) == 2  # the alarm is an event only: the journal keeps the records, as before


def test_a6_4_no_alarm_no_event():
    p = Path({"2026-12-15": _rec("2026-12-15", 1)})
    LiveDaily._shadow_collect(p)
    assert [k for k, _ in p.events] == [ps.EVENT]


def test_a6_4_the_alarm_event_is_a_registered_warn_health_event():
    assert ps.ALARM_EVENT == "preopen_shadow_failing"
    assert en.severity("preopen_shadow_failing") == "warn"
    assert "preopen_shadow_failing" in en.HEALTH_NAMES
