"""#1590 E16-8 (audit 6): a run's start (`segment.from_session`) and end (`run.ended_on`) dates are New York dates.
The engine clock is UTC: a run started or ended after 20:00 ET (19:00 in winter) was dated the next day. Written
before the fix."""

from __future__ import annotations

from datetime import UTC, datetime

from fakes import Clock
from test_engine import synth_frames
from test_ledger_engine import D1, build, calm, rows

# 2026-08-04 01:30 UTC is 2026-08-03 21:30 New York (EDT): still Monday evening, D1
EVENING = datetime(2026, 8, 4, 1, 30, tzinfo=UTC)


def test_e16_8_a_run_started_in_the_evening_starts_on_the_new_york_date(tmp_path):
    eng, broker, clock, store = build(tmp_path, calm(synth_frames()), D1, clock=Clock(EVENING))
    (seg,) = rows(store, "segment")
    assert seg["from_session"] == D1


def test_e16_8_a_run_ended_in_the_evening_ends_on_the_new_york_date(tmp_path):
    eng, broker, clock, store = build(tmp_path, calm(synth_frames()), D1, clock=Clock(EVENING))
    rid = eng.run["id"]
    eng._end_run("ended", "test")
    (run,) = [r for r in rows(store, "run") if r["id"] == rid]
    assert run["ended_on"] == D1
