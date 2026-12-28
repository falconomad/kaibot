"""R4-ENGINE-4: before a run's first decision the heartbeat named no next order day, so a Custom run's page could not
say when its first order comes."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime

import pytest

from kaibot.engine import live_daily as ld
from kaibot.strategies import momentum as mom


def _live(now, *, run=1, ended=False):
    d = ld.LiveDaily.__new__(ld.LiveDaily)
    d.now = lambda: datetime.fromisoformat(now).replace(tzinfo=ld.NY)
    d.account = type("A", (), {"run_id": lambda s: run, "book_ended": lambda s: ended})()
    d._next_fill = {}
    return d


TUE = replace(mom.VERSIONS["trend_momentum"], cadence="weekly", weekday=1)
MONTHLY = replace(TUE, cadence="monthly")


@pytest.mark.parametrize("s,now,want", [
    (TUE, "2026-12-30T18:00", "2027-01-05"),  # a Wednesday evening
    (TUE, "2027-01-04T18:00", "2027-01-05"),  # the evening of the decision
    (TUE, "2027-01-05T08:00", "2027-01-05"),  # before the open of the order day itself
    (TUE, "2027-01-05T15:56", "2027-01-05"),  # the send is still open
    (TUE, "2027-01-05T15:57", "2027-01-12"),  # the send has passed
    (TUE, "2027-01-02T12:00", "2027-01-05"),  # a Saturday
    (replace(TUE, weekday=4), "2026-12-25T12:00", "2027-01-08"),  # on a holiday; the next Friday is one too
    (replace(TUE, weekday=3), "2026-12-24T12:56", "2026-12-24"),  # an early close: the send ends at 12:57
    (replace(TUE, weekday=3), "2026-12-24T12:57", "2026-12-31"),
    (MONTHLY, "2027-01-01T12:00", "2027-01-04"),  # on New Year's Day: the month's first session is still ahead
    (MONTHLY, "2027-01-03T12:00", "2027-01-04"),
])
def test_before_the_first_decision_the_heartbeat_names_its_first_order_day(s, now, want):
    assert _live(now)._rhythm_block(s, None)["next_fill"] == want


def test_no_order_day_without_a_run_after_its_end_or_outside_the_calendar():
    for d in (_live("2027-01-04T18:00", run=None), _live("2027-01-04T18:00", ended=True), _live("2031-01-04T18:00")):
        assert "next_fill" not in d._rhythm_block(TUE, None)


def test_it_is_worked_out_once_until_the_day_changes(monkeypatch):
    d, real, n = _live("2027-01-04T18:00"), ld.next_fill, []
    monkeypatch.setattr(ld, "next_fill", lambda s, f: n.append(f) or real(s, f))
    for _ in range(3):
        assert d._rhythm_block(TUE, None)["next_fill"] == "2027-01-05"
    assert n == [date(2027, 1, 4)]
    d.now = lambda: datetime(2027, 1, 5, 16, 30, tzinfo=ld.NY)
    assert d._rhythm_block(TUE, None)["next_fill"] == "2027-01-12"


@pytest.mark.parametrize("now,day,fill,looked,want", [
    ("2026-12-21T12:31", 3, "2026-12-16", "2026-12-18", "2026-12-24"),  # Wednesday to Thursday, on a Saturday
    ("2026-12-16T12:31", 4, "2026-12-01", "2026-12-15", "2026-12-18"),  # monthly to weekly
    ("2026-12-21T12:31", 2, "2026-12-16", "2026-12-18", "2026-12-23"),  # nothing changed
    ("2026-12-15T18:46", 2, "2026-12-16", "2026-12-15", "2026-12-23"),  # the evening of the decision
    ("2026-12-28T12:31", 2, "2026-12-16", "2026-12-18", "2026-12-23"),  # evenings missed: it stays overdue
])
def test_a_changed_rhythm_names_no_day_of_the_evenings_already_looked_at(now, day, fill, looked, want):
    """R57-PHONE-1: those evenings were judged by the rule of that day, so nothing of the new rhythm was due then."""
    d, s = _live(now), replace(TUE, weekday=day)
    assert d._rhythm_block(s, fill, looked)["next_fill"] == want
