"""#1972: the weekly Gate C tracking job waits for the day's prices, and "not there yet" is not "the store stopped".

On Monday 21 Dec 2026 it ran at 19:13 New York time: the paper record held Monday, the store did not yet. It spent a
hold-out read, ended failed and said the store had probably stopped, which was not true."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime

import numpy as np
import pandas as pd
import pytest
from test_research_runner import (  # noqa: F401  (its autouse fixtures too)
    FakePopen,
    _engine_elsewhere,
    _gh_on_path,
    _runner_token,
    rr,
)
from test_runner_weekly_874 import mini, tick_at, weekly
from test_tracking_full_index_s6_30_31 import tr

from kaibot.evaluation import tracking

MON = date(2026, 12, 21)
RAN = datetime(2026, 12, 22, 0, 13, tzinfo=UTC)  # Monday 19:13 ET, as it was
LATE = datetime(2026, 12, 22, 8, 30, tzinfo=UTC)  # Tuesday 03:30 ET: the engine's own deadline for Monday's prices
ID = "gate-c-tracking-2026-w52"


def marker(root, through):
    d = root / "data" / "daily"
    d.mkdir(parents=True, exist_ok=True)
    (d / "fetch_complete.json").write_text(json.dumps({"through": str(through)}))


# ---------------------------------------------------------------- when the prices are there


@pytest.mark.parametrize(("through", "now", "waits"), [
    ("2026-12-18", RAN, MON), (None, RAN, MON), ("not json", RAN, MON),
    ("2026-12-21", RAN, None),  # the refresh is done
    ("2026-12-18", LATE, None),  # late: no more waiting, the page must say so
    ("2026-12-18", datetime(2026, 12, 21, 20, 0, tzinfo=UTC), None),  # Monday's session still runs: Friday is there
    ("2026-12-18", datetime(2026, 12, 20, 15, 0, tzinfo=UTC), None)])
def test_the_prices_waited_for(tmp_path, through, now, waits):
    if through is not None:
        marker(tmp_path, through)
    if through == "not json":
        (tmp_path / "data" / "daily" / "fetch_complete.json").write_text("{")
    assert tracking.prices_awaited(tmp_path / "data" / "daily", now) == waits


# ---------------------------------------------------------------- the runner


def test_the_runner_defers_the_job_until_the_prices_are_there(tmp_path, monkeypatch):
    job = [weekly(day="monday")]
    root, _ = mini(tmp_path)
    marker(root, "2026-12-18")
    res, _, popen, _ = tick_at(tmp_path, monkeypatch, RAN, job)
    assert res == {ID: "deferred"} and popen.cmds == []
    assert "2026-12-21" in (tmp_path / "state" / "runner.log").read_text()
    marker(root, "2026-12-21")
    res, _, popen, _ = tick_at(tmp_path, monkeypatch, RAN, job)
    assert res == {ID: "ok"} and len(popen.cmds) == 1


def test_the_runner_never_waits_past_the_deadline(tmp_path, monkeypatch):
    root, _ = mini(tmp_path)
    marker(root, "2026-12-18")
    res, _, popen, _ = tick_at(tmp_path, monkeypatch, LATE, [weekly(day="monday")])
    assert res == {ID: "ok"} and len(popen.cmds) == 1  # it runs and says that the store stopped


def test_only_the_tracking_job_waits():
    specs = rr.load_allowed().specs
    assert [t for t, s in specs.items() if s.after_prices] == ["scripts/tracking_report.py"]


# ---------------------------------------------------------------- the script


def test_started_too_early_it_stops_before_the_hold_out_read(tmp_path, monkeypatch):
    days = [{"session": s, "start_equity": 1000.0, "close_equity": 1000.0} for s in ("2026-12-18", "2026-12-21")]
    monkeypatch.setattr(tr, "journal_record", lambda *a, **k: {
        "source": tmp_path / "live" / "journal.sqlite", "run": {"id": 1}, "days": days, "decisions": {},
        "problem": None})
    monkeypatch.setattr(tr.holdout, "enforce", lambda **k: pytest.fail("a hold-out read was spent"))
    monkeypatch.setattr(tr, "utc_now", lambda: RAN)
    marker(tmp_path, "2026-12-18")
    with pytest.raises(SystemExit) as e:
        tr.main(["--data", str(tmp_path / "data"), "--out", str(tmp_path / "out")])
    assert "not there yet" in str(e.value) and "2026-12-21" in str(e.value) and "No hold-out read" in str(e.value)
    assert "stopped" not in str(e.value) and not (tmp_path / "out").exists()


def _report(n_missing: int, at: datetime) -> dict:
    idx = pd.DatetimeIndex(pd.to_datetime(["2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18", "2026-12-21"]))
    live = pd.Series(np.zeros(5), index=idx)
    return tr.report({"id": 1, "label": "t", "level": "aggressive", "amount_usd": 95000, "started_on": "2026-12-15"},
                     live, live.iloc[:5 - n_missing], {}, {}, [], {}, "2026-12-21", [], at=at)


def test_a_page_without_the_last_day_says_not_there_yet_and_is_no_alarm():
    res = _report(1, RAN)
    assert "not there yet" in res["page"] and "Alarm" not in res["page"] and "stopped getting" not in res["page"]
    assert res["written_at"].startswith("2026-12-22T00:13")
    assert tracking.alarm(res, date(2026, 12, 22)) is None
    assert tracking.coverage_gap(res["pooled"], RAN) is None


def test_the_same_page_after_the_deadline_says_the_store_stopped():
    res = _report(1, LATE)
    assert "**Alarm: the replay covers 4 sessions but misses 1" in res["page"] and "stopped getting" in res["page"]
    assert tracking.alarm(res, date(2026, 12, 22)).startswith("tracking: the replay covers 4 sessions")


def test_a_store_that_stopped_earlier_is_named_and_the_day_not_due_is_not_counted():
    gap = tracking.coverage_gap({"sessions": 3, "missing_in_replay": ["2026-12-18", "2026-12-21"]}, RAN)
    assert "misses 1" in gap and "2026-12-18" in gap and "2026-12-21" not in gap


def test_the_page_of_21_december_is_no_alarm():
    """#1926's page has only a date (`written`), no time: read as the start of that UTC day."""
    page = {"written": "2026-12-22", "pooled": {"stop_rule_2_fired": False, "sessions": 22,
                                                "missing_in_replay": ["2026-12-21"]}}
    assert tracking.alarm(page, date(2026, 12, 23)) is None
    page["pooled"]["missing_in_replay"] = ["2026-12-17", "2026-12-18", "2026-12-21"]
    assert "misses 2" in tracking.alarm(page, date(2026, 12, 23))
