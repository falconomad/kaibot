"""Audit 8 O8-7 (#2039): a job whose database function does not exist yet waits; it is not done and has not failed.

On 22 Dec `side_runs` and `profile_trials` ran before their migrations: each day's job failed, was never run again, and
kept the runner's check red, where a real failure would have been hidden."""

from __future__ import annotations

import json

from test_research_runner import (  # noqa: F401  (autouse fixtures)
    FakePopen,
    _engine_elsewhere,
    _gh_on_path,
    _outside_the_quiet_window,
    _runner_token,
    job,
    rr,
    tick,
)
from test_runner_failing_1966 import SCRIPT, _mirror, comments, step  # noqa: F401

from kaibot.common.helper_session import TRY_AGAIN_RC

WAITS = ("side runs: the database has no such function yet (migration 0108); the job waits: helper 404: Could not find "
         "the function public.kb_helper_side_runs\n")
OLD = "kaibot.common.helper_session.HelperError: helper 404: Could not find the function public.kb_helper_side_runs\n"


def book(tmp_path):
    f = tmp_path / "state" / rr.FAILURES
    return json.loads(f.read_text()) if f.exists() else {}


def test_the_job_stays_queued_says_nothing_and_runs_once_its_function_is_there(tmp_path):
    assert rr.WAITS_RC == TRY_AGAIN_RC
    for _ in range(3):
        res, run, popen = tick(tmp_path, [job("side-1")], popen=FakePopen(WAITS, rr.WAITS_RC))
        assert res["side-1"] == "deferred" and len(popen.cmds) == 1
        assert rr.load_done(tmp_path / "state") == {} and comments(tmp_path) == {}
        assert not [c for c in run.calls if "comments" in " ".join(map(str, c))]
    (kind, _), _ = step(tmp_path, "side-1", WAITS, rr.WAITS_RC)
    assert kind == "success"
    res, *_ = tick(tmp_path, [job("side-1")])
    assert res["side-1"] == "ok" and rr.load_done(tmp_path / "state")["side-1"]["status"] == "ok"
    assert book(tmp_path) == {}


def test_a_wait_takes_the_place_of_the_alarm_for_the_same_missing_function_only(tmp_path):
    for i in (1, 2):
        (kind, _), _ = step(tmp_path, f"a{i}", OLD, 1)
    assert kind == "fail"  # the runner's state since 22 Dec
    (kind, _), _ = step(tmp_path, "a3", WAITS, rr.WAITS_RC)
    assert kind == "success"
    step(tmp_path, "b0")
    for i in (1, 2):
        step(tmp_path, f"b{i}", "no helper.env\n", 1)
    (kind, body), _ = step(tmp_path, "b3", WAITS, rr.WAITS_RC)
    assert kind == "fail" and "no helper.env" in body  # another reason is not forgotten


def test_a_wait_of_three_days_is_an_alarm(tmp_path, monkeypatch):
    for day, want in ((20, "success"), (22, "success"), (23, "fail"), (24, "fail")):
        monkeypatch.setattr(rr, "now", lambda d=day: f"2026-12-{d}T12:00:00Z")
        (kind, body), _ = step(tmp_path, "side-1", WAITS, rr.WAITS_RC)
        assert kind == want, (day, body)
    assert f"{SCRIPT} has waited since 2026-12-20T12:00:00Z" in body and "migration 0108" in body
    (kind, _), _ = step(tmp_path, "side-1", "boom\n", 1)  # a first real failure starts its own count
    assert kind == "success" and book(tmp_path)[SCRIPT]["fails"] == 1


def test_a_job_that_failed_once_and_then_only_waits_is_an_alarm_too(tmp_path, monkeypatch):
    """The one failure stayed and hid every wait after it: silence for good."""
    monkeypatch.setattr(rr, "now", lambda: "2026-12-19T12:00:00Z")
    (kind, _), _ = step(tmp_path, "side-0", "no helper.env\n", 1)
    assert kind == "success"
    for day, want in ((20, "success"), (22, "success"), (23, "fail"), (24, "fail")):
        monkeypatch.setattr(rr, "now", lambda d=day: f"2026-12-{d}T12:00:00Z")
        (kind, body), _ = step(tmp_path, "side-1", WAITS, rr.WAITS_RC)
        assert kind == want, (day, body)
    assert "no helper.env; it has waited since 2026-12-20T12:00:00Z" in body and "migration 0108" in body
    assert book(tmp_path)[SCRIPT]["fails"] == 1
    monkeypatch.setattr(rr, "now", lambda: "2026-12-25T12:00:00Z")
    (kind, _), _ = step(tmp_path, "side-1")
    assert kind == "success" and book(tmp_path) == {}


def test_a_mac_that_was_off_for_a_long_weekend_is_no_alarm_yet(tmp_path, monkeypatch):
    """#2039's three days were calendar time: two tries, Wednesday and Monday, rang."""
    for at, want in (("23T12", "success"), ("23T13", "success"), ("28T07", "success"), ("28T08", "success"),
                     ("29T07", "fail")):
        monkeypatch.setattr(rr, "now", lambda a=at: f"2026-12-{a}:00:00Z")
        (kind, body), _ = step(tmp_path, "side-1", WAITS, rr.WAITS_RC)
        assert kind == want, (at, body)
    assert "since 2026-12-23T12:00:00Z" in body


def test_a_wait_noted_before_the_days_were_kept_counts_its_first_day(tmp_path):
    old = {"waits": True, "since": "2026-12-20T12:00:00Z", "alarm": True}
    (tmp_path / rr.FAILURES).write_text(json.dumps({"x": old}))
    for day, alarm in ((24, False), (25, True)):
        rr.note_wait(tmp_path, "x", {"rc": rr.WAITS_RC, "tail": WAITS}, f"2026-12-{day}T12:00:00Z")
        assert json.loads((tmp_path / rr.FAILURES).read_text())["x"]["alarm"] is alarm


def test_a_waiting_job_takes_no_other_jobs_place(tmp_path):
    n = rr.load_allowed().max_jobs
    res, _, popen = tick(tmp_path, [job(f"w{i}") for i in range(n + 2)], popen=FakePopen(WAITS, rr.WAITS_RC))
    assert len(popen.cmds) == n + 2 and set(res.values()) == {"deferred"}


def test_the_day_after_0108_the_side_runs_job_runs_without_a_wait_for_its_weekday():
    jobs = {j["id"]: j for j in rr.load_queue()}
    assert jobs["side-runs-after-0108"]["script"] == "kaibot.evaluation.side_runs"
    assert jobs["profile-trials-after-0107"]["script"] == "kaibot.evaluation.profile_trials"
