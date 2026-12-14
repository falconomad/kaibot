"""#1241 (audit 4 R-1) and #1251 (R-12): stop rule 2 judged on the whole paper record, the gap split by likely
cause, and a drift alarm (stop rule fired, or a page older than 8 days) on the research runner's Healthchecks ping.

On main @ f3c6770 the page restarted its 20-session count at every universe change, so with segments of 10 and 3
sessions the rule could not fire before about 25 Jan 2027, while the measured gap was 43 to 71 bp a session."""

from __future__ import annotations

import json
import sys
from datetime import date

import numpy as np
import pandas as pd

from kaibot.engine.config import ROOT
from kaibot.evaluation import tracking

sys.path.insert(0, str(ROOT / "scripts"))
import research_runner as rr  # noqa: E402
import tracking_report as trp  # noqa: E402

IDX = pd.bdate_range("2026-11-16", periods=32)
BREAKS = [IDX[10], IDX[13]]  # segments of 10, 3 and 19 sessions, as the record's universe changes


def series(gap_bp: float):
    rep = pd.Series(np.random.default_rng(1).normal(0, 0.01, IDX.size), index=IDX)
    return rep + gap_bp / 1e4 * np.where(np.arange(IDX.size) % 2, 1, -1), rep


def test_the_pooled_record_fires_where_no_segment_can():
    live, rep = series(45.0)
    for a, b in tracking.segments(live.index, BREAKS):
        t = tracking.tracking(live[a:b], rep)
        assert not t["judged"] and not t["stop_rule_2_fired"]  # no segment reaches 20 sessions
    whole = tracking.tracking(live, rep)
    assert whole["judged"] and whole["longest_breach"] == 13 and whole["stop_rule_2_fired"]
    calm, rep = series(3.0)
    assert not tracking.tracking(calm, rep)["stop_rule_2_fired"]


def test_each_session_gets_one_likely_cause():
    dates = ["2026-11-17", "2026-11-18", "2026-11-19", "2026-11-25", "2026-11-26", "2026-12-02", "2026-12-03"]
    decisions = {"2026-11-17": {"fill_session": "2026-11-18"},
                 "2026-11-24": {"fill_session": "2026-11-25", "late": True},
                 "2026-12-01": {"fill_session": "2026-12-02"}}
    targets = [{"session": "2026-11-17", "same": True, "ranked_live": 97, "ranked_replay": 97},
               {"session": "2026-11-24", "same": False, "ranked_live": 97, "ranked_replay": 97},
               {"session": "2026-12-01", "same": False, "ranked_live": 97, "ranked_replay": 97}]
    c = tracking.session_causes(dates, targets, decisions, unfilled=["2026-11-18"])
    assert c == {"2026-11-17": "before the first decision", "2026-11-18": "unfilled orders",
                 "2026-11-19": "unfilled orders", "2026-11-25": "data timing", "2026-11-26": "data timing",
                 "2026-12-02": "different target lists", "2026-12-03": "different target lists"}
    targets[2] |= {"same": True}
    assert tracking.session_causes(["2026-12-03"], targets, decisions)["2026-12-03"].startswith("same targets")
    split = tracking.cause_split({"dates": dates, "daily_bp": [1, -2, 3, 4, -5, 6, 7]}, c)
    assert [x["cause"] for x in split] == ["before the first decision", "unfilled orders", "data timing",
                                           "different target lists"]
    assert split[1] == {"cause": "unfilled orders", "sessions": 2, "abs_bp": 5.0, "share": round(5 / 28, 3)}


def test_the_report_judges_the_pooled_record_and_prints_the_causes():
    live, rep = series(45.0)
    res = trp.report({"id": 1, "level": "aggressive", "amount_usd": 95000, "started_on": "2026-11-16"}, live, rep,
                     {}, {}, BREAKS, {}, "2026-12-31", [], written="2027-01-04")
    assert res["pooled"]["stop_rule_2_fired"] and res["written"] == "2027-01-04"
    assert "## Stop rule 2 on the whole record (every segment pooled, #1241)" in res["page"]
    assert "stop rule 2: **fired**" in res["page"] and "| before the first decision | 32 |" in res["page"]
    assert res["page"].index("whole record") < res["page"].index("universe every point-in-time member")


def test_the_alarm_fires_on_a_fired_rule_or_a_stale_page():
    wed = date(2026, 12, 16)  # a Wednesday: 12 days after the 4 Dec page
    assert tracking.alarm({"as_of": "2026-12-04"}, wed).startswith("the tracking page is 12 days old")
    assert "regeneration was missed (no regeneration by the runner on record)" in tracking.alarm(
        {"as_of": "2026-12-04"}, wed)
    assert tracking.alarm({"as_of": "2026-12-04", "written": "2026-12-14"}, wed) is None
    assert "fired" in tracking.alarm({"written": "2026-12-12", "pooled": {"stop_rule_2_fired": True,
                                                                          "longest_breach": 10}}, wed)
    assert tracking.alarm(None, wed) == "no tracking page"


def test_a_stale_page_is_an_alarm_only_on_a_weekday_after_a_missed_regeneration():
    page = {"as_of": "2026-12-11", "written": "2026-12-14"}  # the w51 run of Mon 14 Dec
    # the next Monday's run is due on 21 Dec: before it runs that morning the page is 7 days old, no alarm
    assert tracking.alarm(page, date(2026, 12, 21)) is None
    assert tracking.alarm(page, date(2026, 12, 22)) is None  # 8 days: not older than 8
    # w52 missed on Mon 21 and Tue 22 Dec (the Mac was off): Wednesday is the alarm
    assert "9 days old" in tracking.alarm(page, date(2026, 12, 23), regenerated=date(2026, 12, 14))
    # a weekend never alarms: no run is due and the Mac is off
    assert tracking.alarm(page, date(2026, 12, 26)) is None and tracking.alarm(page, date(2026, 12, 27)) is None
    assert "14 days old" in tracking.alarm(page, date(2026, 12, 28), regenerated=date(2026, 12, 14))
    # the runner did regenerate it (w52 ran on 21 Dec) but its results pull request is not merged: not this alarm
    assert tracking.alarm(page, date(2026, 12, 23), regenerated=date(2026, 12, 21)) is None
    # a page without `written` (written before #1241) is aged from its last session, as_of
    assert tracking.alarm({"as_of": "2026-12-11"}, date(2026, 12, 21), regenerated=date(2026, 12, 14)) is None


def test_the_runner_reads_the_newest_successful_weekly_run_from_done_json():
    done = {"gate-c-tracking-2026-w50": {"status": "ok", "finished": "2026-12-07T13:40:00Z"},
            "gate-c-tracking-2026-w51": {"status": "ok", "finished": "2026-12-15T03:10:00Z"},  # 14 Dec in New York
            "gate-c-tracking-2026-w52": {"status": "failed", "finished": "2026-12-21T12:00:00Z"},
            "gate-c-tracking-other": {"status": "ok", "finished": "2026-12-30T12:00:00Z"},
            "listings-watch-report-2026-w52": {"status": "ok", "finished": "2026-12-21T12:00:00Z"}}
    assert rr.last_regeneration(done) == date(2026, 12, 14)
    assert rr.last_regeneration({}) is None
    assert rr.last_regeneration({"gate-c-tracking-2026-w51": {"status": "ok", "finished": "?"}}) is None


def test_the_runner_pings_fail_with_the_drift_alarm(tmp_path):
    page = tmp_path / rr.TRACKING_PAGE
    page.parent.mkdir(parents=True)
    page.write_text(json.dumps({"as_of": "2026-12-04"}))
    state = tmp_path / "state"
    state.mkdir()
    wed = date(2026, 12, 16)
    res = rr.add_tracking_alarm({"j1": "ok"}, tmp_path, state, today=wed)
    assert res["_tracking"].startswith("the tracking page is 12 days old")
    assert rr.tick_problem(res, 50 * 2**30).startswith("runner drift alarm: the tracking page is 12 days old")
    assert "_tracking" not in rr.add_tracking_alarm({"_locked": "busy"}, tmp_path, state, today=wed)
    # the runner's own record of this week's run silences it until the results pull request is merged
    (state / "done.json").write_text(json.dumps({"gate-c-tracking-2026-w51": {"status": "ok",
                                                                              "finished": "2026-12-14T09:00:00Z"}}))
    assert "_tracking" not in rr.add_tracking_alarm({}, tmp_path, state, today=wed)
    (state / "done.json").write_text("{}")
    assert "_tracking" not in rr.add_tracking_alarm({}, tmp_path, state, today=date(2026, 12, 19))  # Saturday
    page.write_text(json.dumps({"as_of": "2026-12-11", "written": "2026-12-14"}))
    assert "_tracking" not in rr.add_tracking_alarm({}, tmp_path, state, today=wed)
    assert rr.add_tracking_alarm({}, tmp_path / "elsewhere", state) == {}  # no tracking folder: nothing to say
