"""Audit 8, round 12: the heartbeat names each rule's rhythm, the session of its next decision's orders and whether it
has price exits, so that the dashboard need not guess a Custom rule's."""

from __future__ import annotations

from dataclasses import replace
from datetime import date

import pytest
from test_live_daily import Harness
from test_live_daily import data as _data
from test_price_exits import builder

from kaibot.engine import live_daily as ld
from kaibot.engine import session_hours
from kaibot.strategies import momentum as mom

data = _data
TREND, BAND = mom.VERSIONS["trend_momentum"], mom.VERSIONS["mom_12_1_band"]
W, M = "weekly", "monthly"


@pytest.mark.parametrize("s,rhythm,fill,want", [
    (TREND, W, date(2026, 12, 2), date(2026, 12, 9)),
    (replace(TREND, cadence=W, weekday=0), W, date(2026, 12, 7), date(2026, 12, 14)),
    (replace(TREND, cadence=W, weekday=0), W, date(2026, 11, 30), date(2026, 12, 7)),
    (replace(TREND, cadence=W, weekday=0), W, date(2027, 1, 11), date(2027, 1, 19)),  # Martin Luther King Jr. Day
    (replace(TREND, cadence=W, weekday=3), W, date(2026, 11, 19), date(2026, 11, 27)),  # Thanksgiving: the Friday
    (replace(TREND, cadence=W, weekday=4), W, date(2026, 12, 18), date(2027, 1, 8)),  # both Fridays are holidays
    (replace(TREND, cadence="two_weeks"), "two_weeks", date(2026, 12, 2), date(2026, 12, 16)),
    (BAND, M, date(2026, 12, 1), date(2027, 1, 4)),
    (replace(TREND, cadence=M), M, date(2026, 12, 1), date(2027, 1, 4)),
    (replace(BAND, cadence="quarterly"), "quarterly", date(2026, 10, 1), date(2027, 1, 4)),
    (replace(BAND, cadence="quarterly"), "quarterly", date(2027, 1, 4), date(2027, 4, 1)),
])
def test_the_rhythm_and_the_next_fill(s, rhythm, fill, want):
    assert (ld.rhythm(s), ld.next_fill(s, fill)) == (rhythm, want)


def test_what_is_not_known_is_none():
    class Odd:
        rule, cadence = "odd", "hourly"

        def decision_day(self, prev, fill):
            return False
    assert ld.rhythm(Odd()) is None and ld.next_fill(Odd(), date(2026, 12, 2)) is None
    assert ld.next_fill(BAND, date(2028, 12, 1)) is None  # past the local calendar


def test_the_heartbeat_has_them_works_them_out_once_and_never_fails_on_them(data, tmp_path, monkeypatch):
    s = replace(TREND, stop_loss=0.1)
    h = Harness(data, s, builder(s), tmp_path)
    row = lambda: h.live.status()["rules"][s.name]  # noqa: E731
    assert (row()["rhythm"], row()["price_exits"]) == (W, True) and "next_fill" not in row()  # nothing decided yet
    h.run()
    monkeypatch.setattr(session_hours, "LOCAL_CLOSE_YEARS", range(2016, 2029))
    fill = date.fromisoformat(row()["standing"]["fill_session"])
    assert row()["next_fill"] == str(ld.next_fill(s, fill)) > str(fill)
    monkeypatch.setattr(ld, "next_fill", lambda *a: 1 / 0)
    assert "next_fill" in row()  # not worked out again
    h.live._next_fill.clear()
    assert row()["standing"]["fill_session"] == str(fill) and "next_fill" not in row()
    h2 = tmp_path / "b"
    h2.mkdir()
    assert "price_exits" not in Harness(data, TREND, builder(TREND), h2).live.status()["rules"][s.name]
