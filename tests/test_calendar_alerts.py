"""M9 ticket 1.17 (#442): two calendars are extended by hand every autumn. The engine says so 30 days before
either runs out: the macro-event calendar's `covers_until` (after it every session halts new entries) and the last
row of the dead-man's holiday table `kaibot.market_calendar_exception` (after it the dead-man knows no holiday
and no early close)."""

from __future__ import annotations

import logging
from datetime import date, timedelta

import pytest
from test_failsafe_drills import DAY1, Account

from kaibot.engine.core import CALENDAR_ALERT_DAYS
from kaibot.engine.store import StoreError

TODAY = date.fromisoformat(DAY1)


def _alerts(a) -> list[dict]:
    return [e["payload"] for e in a.store.tables["event"] if e["type"] == "calendar_expiring"]


def _holidays(a, *days: date) -> None:
    for d in days:
        a.store.insert("market_calendar_exception", {"day": d.isoformat(), "close_et": None, "note": "holiday"})


def _session_start(tmp_path, covers: date | None, holidays: tuple[date, ...] = ()) -> Account:
    a = Account(tmp_path)
    a.eng.calendar_until = covers
    _holidays(a, *holidays)
    a.ticks(a.open1, 0, 3)
    return a


def test_the_window_is_thirty_days():
    assert CALENDAR_ALERT_DAYS == 30


@pytest.mark.parametrize("days_left, alert", [(31, False), (30, True), (29, True), (1, True), (0, True)])
def test_the_macro_calendar_is_announced_thirty_days_before_it_ends(tmp_path, caplog, days_left, alert):
    with caplog.at_level(logging.ERROR):
        a = _session_start(tmp_path, TODAY + timedelta(days=days_left))
    got = _alerts(a)
    assert bool(got) is alert
    if alert:
        (e,) = got  # once per session, not once per tick
        assert e["calendar"] == "macro_calendar" and e["days_left"] == days_left
        assert e["until"] == str(TODAY + timedelta(days=days_left)) and "macro_calendar.yaml" in e["action"]
        assert "calendar expiring" in caplog.text
        assert a.eng.kill is None and a.eng.entry_block() is None, "an alert only: nothing is halted"


def test_a_date_shifted_year_end_raises_the_alert_through_december(tmp_path):
    """What happens on the Mac if nobody extends the file: covers_until 31 Dec, alerts from 1 Dec."""
    a = Account(tmp_path)
    a.eng.calendar_until = date(2026, 12, 31)
    seen = {}
    for today in (date(2026, 11, 30), date(2026, 12, 1), date(2026, 12, 31), date(2027, 1, 4)):
        before = len(_alerts(a))
        a.eng._calendar_alerts(today)
        seen[str(today)] = [e["days_left"] for e in _alerts(a)[before:]]
    assert seen == {"2026-11-30": [], "2026-12-01": [30], "2026-12-31": [0], "2027-01-04": [-4]}


def test_the_dead_mans_holiday_table_is_announced_thirty_days_before_its_last_row(tmp_path):
    last = TODAY + timedelta(days=20)
    a = _session_start(tmp_path, None, holidays=(TODAY - timedelta(days=200), last, TODAY + timedelta(days=5)))
    (e,) = _alerts(a)
    assert e["calendar"] == "deadman_holidays" and e["until"] == str(last) and e["days_left"] == 20
    assert "market_calendar_exception" in e["action"]


def test_a_holiday_table_that_reaches_far_enough_is_silent_and_both_can_alert_together(tmp_path):
    a = _session_start(tmp_path, TODAY + timedelta(days=400), holidays=(TODAY + timedelta(days=31),))
    assert _alerts(a) == []
    b = _session_start(tmp_path / "b", TODAY + timedelta(days=3), holidays=(TODAY + timedelta(days=4),))
    assert sorted(e["calendar"] for e in _alerts(b)) == ["deadman_holidays", "macro_calendar"]


def test_a_holiday_table_that_cannot_be_read_stops_nothing_and_is_tried_again_next_session(tmp_path, caplog):
    a = Account(tmp_path)
    real = a.store.select

    def select(table, params):
        if table == "market_calendar_exception":
            raise StoreError("GET market_calendar_exception: timed out")
        return real(table, params)

    a.store.select = select
    with caplog.at_level(logging.WARNING):
        a.ticks(a.open1, 0, 3)
    assert _alerts(a) == [] and a.eng.kill is None and a.eng.day is not None
    assert "holiday table" in caplog.text
    a.store.select = real
    _holidays(a, TODAY + timedelta(days=2))
    a.eng._calendar_alerts(TODAY + timedelta(days=1))
    assert [e["days_left"] for e in _alerts(a)] == [1]


def test_an_empty_or_missing_table_is_not_an_expiry(tmp_path):
    a = _session_start(tmp_path, None)
    assert _alerts(a) == []


# ---------------------------------------------------------------- audit 3, #847 (E-8): the S&P 500 change log


class _Checks:  # the daily-data checks as the multi-day path holds them (ingest/entry_checks.DailyEntryChecks)
    def __init__(self, changes, blocking=frozenset({"universe_stale"})):
        from kaibot.ingest.entry_checks import UNIVERSE_MAX_AGE_DAYS

        self.changes, self.blocking, self.max_universe_age_days = changes, blocking, UNIVERSE_MAX_AGE_DAYS


def _with_log(tmp_path, newest: str, blocking=frozenset({"universe_stale"})) -> Account:
    tmp_path.mkdir(parents=True, exist_ok=True)
    f = tmp_path / "changes.csv"
    f.write_text(f"date,added,removed,source\n2016-01-04,A,,x\n{newest},B,C,x\n")
    a = Account(tmp_path)
    a.eng.daily = type("Daily", (), {"entry_checks": _Checks(f, blocking)})()
    return a


def _log_alerts(a, today: date) -> list[dict]:
    before = len(_alerts(a))
    a.eng._calendar_alerts(today)
    return [e for e in _alerts(a)[before:] if e["calendar"] == "sp500_change_log"]


def test_with_the_clock_at_4_feb_2027_the_engine_writes_an_expiry_warning_for_the_change_log(tmp_path):
    """E-8's acceptance: the committed log's newest row is 4 Nov 2026; with nothing entered, on 4 Feb 2027 (92 days)
    the block is three days away (from 7 Feb, 95 days), and every session start says so. With the 21 Dec rebalance
    entered, 4 Feb is that row's 45th day: the first warning."""
    (e,) = _log_alerts(_with_log(tmp_path, "2026-11-04"), date(2027, 2, 4))
    assert e["until"] == "2027-02-06" and e["days_left"] == 2
    assert "supplement.csv" in e["action"]
    assert "from 2027-02-07 the daily-data check universe_stale blocks" in e["action"]
    (e,) = _log_alerts(_with_log(tmp_path / "b", "2026-12-21"), date(2027, 2, 4))
    assert e["until"] == "2027-03-25" and e["days_left"] == 49


@pytest.mark.parametrize("age, alert", [(44, False), (45, True), (94, True), (95, True)])
def test_the_change_log_is_announced_from_its_45th_day(tmp_path, age, alert):
    """Product (#847): warn at 45 days, block buys at 95; the warning goes on once the block is on (day 95)."""
    newest = date(2026, 11, 4)
    a = _with_log(tmp_path, newest.isoformat())
    got = _log_alerts(a, newest + timedelta(days=age))
    assert bool(got) is alert
    if alert:
        assert got[0]["days_left"] == 94 - age and a.eng.kill is None, "an alert only: nothing is halted here"


def test_no_change_log_alert_when_its_check_does_not_block(tmp_path):
    a = _with_log(tmp_path, "2026-11-04", blocking=frozenset({"benchmark_bar_missing"}))
    assert _log_alerts(a, date(2027, 2, 4)) == []
    b = Account(tmp_path / "b")  # no multi-day path: nothing to announce
    assert _log_alerts(b, date(2027, 2, 4)) == []


def test_an_unreadable_change_log_stops_nothing(tmp_path, caplog):
    a = _with_log(tmp_path, "2026-11-04")
    a.eng.daily.entry_checks.changes = tmp_path / "missing.csv"
    with caplog.at_level(logging.WARNING):
        assert _log_alerts(a, date(2027, 2, 4)) == []
    assert "change log could not be read" in caplog.text
