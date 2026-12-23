"""Audit 8, D8-5 and D8-8: the evening's jobs (side runs, rule preview) wait for prices that come late and then play the
session once; a used-up opening is said on the run's page. The clock is a real night: the job's tick of the New York
day at 00:05 ET, the fetch that finishes hours later, a hold that a person confirms in the morning."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest
from test_side_runs import REAL_CHECK, Server, side_run
from test_side_runs import _any_time_of_day as _any_time_of_day
from test_side_runs import fx as fx

from kaibot.common.helper_session import TRY_AGAIN_RC
from kaibot.engine import live_daily as ld
from kaibot.evaluation import holdout
from kaibot.evaluation import rule_preview as rp
from kaibot.evaluation import side_runs as sr
from kaibot.ingest import daily_bars as db
from kaibot.ingest import data_alarms as da
from kaibot.ingest.alpaca_history import ET

OPEN = ("version: 1\nholdout_from: 2000-01-01\nresearch_window_end: 1999-12-31\nopenings:\n"
        "  - {{id: {o}, rule: side_runs, purpose: side_run, scripts: [{s}], max_runs: {n},\n"
        "     decided_by: test, decided_on: 2026-12-22, reason: test}}\n")


class Evening:
    def __init__(self, tmp_path, fx, reads=65):
        self.root, (self.data, self.i0) = tmp_path, fx
        self.srv = Server(side_run(self.data, self.i0))
        (tmp_path / "config").mkdir()
        (tmp_path / "config" / "holdout.yaml").write_text(OPEN.format(o=sr.OPENING, s=sr.SCRIPT, n=reads))
        self.said: list[str] = []

    def day(self, n):
        return self.data.day(self.i0 + n)

    def marker(self, n):
        db.write_complete(self.root / "data" / "daily", self.day(n), datetime.now(UTC), 10)

    def at(self, n, h, m=5):
        """h:m ET on the calendar day after session n."""
        return datetime.combine(self.day(n) + timedelta(days=1), datetime.min.time().replace(hour=h, minute=m), ET)

    def tick(self, now):
        return sr.evening(self.srv, root=self.root, now=now, log=self.said.append,
                          loader=lambda d, _: ld.as_of(self.data, self.data.index_of(d)))

    @property
    def reads(self):
        return len(holdout.read_log(self.root / "data"))

    @property
    def played(self):
        return [d["day"]["session"] for d in self.srv.days.get(1, [])]


@pytest.fixture
def ev(tmp_path, fx, monkeypatch):
    monkeypatch.setattr(holdout, "check", REAL_CHECK)
    return Evening(tmp_path, fx)


def test_prices_that_come_later_are_played_once_and_cost_one_read(ev):
    ev.marker(-1)
    for h in (0, 1, 2, 3):
        out = ev.tick(ev.at(0, h))
        assert out["awaits"] == str(ev.day(0)) and out["played"] == 0
    assert ev.srv.notes == {} and ev.reads == 0  # the ordinary wait: no note, no hold-out read
    out = ev.tick(ev.at(0, 3, 31))
    assert out["awaits"] and out["failed"] == [] and "not in yet" in ev.srv.notes[1]
    ev.marker(0)
    out = ev.tick(ev.at(0, 9))
    assert out["awaits"] is None and out["played"] == 1
    assert ev.tick(ev.at(0, 9, 20))["played"] == 0
    assert ev.played == [str(ev.day(0))] and ev.reads == 1


def test_a_held_store_waits_says_so_on_the_page_and_plays_after_the_confirmation(ev):
    ev.marker(-1)
    root = ev.root / "data" / "daily"
    da.hold_on_alarm(root, {"verdict": "ALARM", "values": 506, "keys": ["AAPL"]}, ev.at(0, 0))
    assert ev.tick(ev.at(0, 0))["awaits"] == str(ev.day(0))
    assert ev.srv.notes[1].startswith(da.HELD) and "--confirm-revisions" in ev.srv.notes[1] and ev.reads == 0
    da.confirm_hold(root, ev.at(0, 8))
    ev.marker(0)
    assert ev.tick(ev.at(0, 9))["played"] == 1


def test_an_ordinary_night_does_not_wait(ev):
    ev.marker(0)
    out = ev.tick(ev.at(0, 0))
    assert out["awaits"] is None and out["played"] == 1 and ev.srv.notes == {}
    # started late in the day, before the next session's bars can exist: nothing to wait for
    assert ev.tick(ev.at(0, 17, 30))["awaits"] is None


def test_nothing_to_wait_for_without_a_run_that_is_behind(ev):
    ev.marker(-1)
    ev.srv.runs.clear()
    assert ev.tick(ev.at(0, 0))["awaits"] is None


def test_a_used_up_opening_is_said_on_the_page_and_before_it_happens(tmp_path, fx, monkeypatch):
    monkeypatch.setattr(holdout, "check", REAL_CHECK)
    e = Evening(tmp_path, fx, reads=1)
    e.marker(0)
    assert e.tick(e.at(0, 0))["played"] == 1 and any("0 more evenings" in s for s in e.said)
    e.marker(1)
    with pytest.raises(holdout.HoldoutUsedUp):
        e.tick(e.at(1, 0))
    assert e.srv.notes[1] == sr.USED_UP and e.played == [str(e.day(0))]


def test_the_committed_opening_does_not_warn_from_its_first_evening(ev):
    ev.marker(0)
    ev.tick(ev.at(0, 0))
    assert not any("WARNING" in s for s in ev.said)


@pytest.mark.parametrize("held", [False, True])
def test_the_jobs_end_with_the_code_that_keeps_them_queued(tmp_path, monkeypatch, capsys, held):
    root = tmp_path / "data" / "daily"
    db.write_complete(root, date(2026, 12, 1), datetime.now(UTC), 10)
    if held:
        db.write_complete(root, date(2099, 1, 1), datetime.now(UTC), 10)
        da.hold_on_alarm(root, {"verdict": "ALARM", "values": 506, "keys": ["AAPL"]}, datetime.now(UTC))
    monkeypatch.setattr(rp, "ROOT", tmp_path)
    monkeypatch.setattr(rp, "publish", lambda *a, **k: pytest.fail("published"))
    assert rp.main([], helper_factory=lambda: None) == TRY_AGAIN_RC
    assert ("--confirm-revisions" if held else "not in yet") in capsys.readouterr().out
    monkeypatch.setattr(sr, "evening", lambda *a, **k: {"played": 0, "waiting": {}, "failed": [], "awaits": "x"})
    assert sr.main([], helper_factory=lambda: None) == TRY_AGAIN_RC
