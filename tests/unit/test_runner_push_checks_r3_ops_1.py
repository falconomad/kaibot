"""R3-OPS-1 (audit loop, 25 Dec 2026): a red nightly run on main stopped every job of the research runner, silently.

GitHub hangs the scheduled and dispatched runs on main's newest commit, beside the checks of its push. The runner read
them all: one red nightly website check and nothing ran until the next merge, while the runner's check stayed green;
after more than 100 of them the answer did not fit on one page and nothing ran either. Now only the runs of the push
count, and jobs held for more than a day are an alarm. A red or missing check of the push still stops every job."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest
from test_research_runner import (  # noqa: F401  (its autouse fixtures too)
    _engine_elsewhere,
    _gh_on_path,
    _outside_the_quiet_window,
    _runner_token,
    job,
    rr,
    tick,
)
from test_runner_checks_837 import GREEN, REAL_COMMIT_CHECKS, SHA, Checks, GhRun, runs

OK = ("completed", "success")


def github(suites, extra=()):
    """An anonymous GitHub: `suites` = [(event, workflow, status, conclusion, [its checks])] on one commit."""
    asked = []

    def get(url):
        asked.append(url)
        path = url.removeprefix("https://api.github.com/repos/falconomad/kaibot/")
        if path.startswith("actions/runs?"):
            assert f"head_sha={SHA}" in path
            rows = [{"name": n, "event": e, "status": s, "conclusion": c, "check_suite_id": i, "head_sha": SHA}
                    for i, (e, n, s, c, _) in enumerate(suites) if f"event={e}&" in path]
            return json.dumps({"total_count": len(rows), "workflow_runs": rows})
        rows = suites[int(path.split("/")[1])][4]
        return json.dumps({"total_count": len(rows),
                           "check_runs": [{"name": n, "status": s, "conclusion": c} for n, s, c in rows]})

    get.asked = asked
    return get


def verdict(tmp_path, *suites):
    get = github(suites)
    return rr.checks_verdict(REAL_COMMIT_CHECKS("falconomad/kaibot", SHA, tmp_path, GhRun(signed_in=False), get=get))


CI = ("push", "ci", *OK, [("python", *OK), ("web", *OK), ("changes", "completed", "skipped")])


@pytest.mark.parametrize("event", ["schedule", "workflow_dispatch", "dynamic"])
def test_a_red_or_running_nightly_run_holds_nothing(tmp_path, event):
    red = (event, "web-nightly", "completed", "failure", [("browser-checks", "completed", "failure")])
    going = (event, "dst", "in_progress", None, [("nightly-soak", "in_progress", None)])
    assert verdict(tmp_path, CI, *[red, going] * 150) is None


@pytest.mark.parametrize(("suite", "kind", "said"), [
    (("push", "ci", "completed", "failure", [("python", *OK), ("web", "completed", "failure")]),
     "red", "web (failure)"),
    (("push", "dst", "completed", "cancelled", [("seeds", "completed", "cancelled")]), "red", "seeds (cancelled)"),
    (("push", "dst", "completed", "startup_failure", []), "red", "workflow dst (startup_failure)"),
    (("push", "dst", "in_progress", None, [("seeds", "in_progress", None)]), "waiting", "seeds"),
    # a job that waits for another one has no check yet: the run says that it is not over
    (("push", "dst", "in_progress", None, [("plan", *OK)]), "waiting", "workflow dst"),
])
def test_a_check_of_the_push_still_holds_every_job(tmp_path, suite, kind, said):
    first = [] if suite[1] == "ci" else [CI]
    got = verdict(tmp_path, *first, suite, ("schedule", "dst", *OK, [("seeds", *OK), ("web", *OK)]))
    assert got[0] == kind and said in got[1]


def test_a_commit_whose_push_checks_are_missing_waits(tmp_path):
    night = ("schedule", "nightly", *OK, [("python", *OK)])  # green, but not the push's
    assert verdict(tmp_path, night) == ("waiting", "no 'python' check on the commit yet")


def test_an_answer_about_another_commit_is_not_taken(tmp_path):
    def get(url):
        return json.dumps({"total_count": 1, "workflow_runs": [
            {"name": "ci", "event": "push", "status": "completed", "conclusion": "success", "check_suite_id": 1,
             "head_sha": "b" * 40}]})
    got = REAL_COMMIT_CHECKS("falconomad/kaibot", SHA, tmp_path, GhRun(signed_in=False), get=get)
    assert rr.checks_verdict(got)[0] == "unreadable"


RED = runs(("python", "completed", "success"), ("web", "completed", "failure"))


def at(monkeypatch, when):
    monkeypatch.setattr(rr, "wall_now", lambda: when)


def test_jobs_held_for_more_than_a_day_are_an_alarm_until_they_run(tmp_path, monkeypatch):
    t0 = datetime(2026, 12, 19, 10, tzinfo=UTC)
    problems = []
    for hours in (0, 23, 25, 49):
        at(monkeypatch, t0 + timedelta(hours=hours))
        res, _, popen = tick(tmp_path, [job("j1")], checks=Checks(RED))
        assert popen.cmds == []
        problems.append(rr.tick_problem(res, None))
    assert problems[:2] == [None, None]
    assert all("held for more than a day: no job has started since 2026-12-19T10:00:00+00:00" in p
               and "web (failure)" in p for p in problems[2:])
    res, *_ = tick(tmp_path, [job("j1")], checks=Checks(GREEN))
    assert res == {"j1": "ok"} and rr.tick_problem(res, None) is None
    at(monkeypatch, t0 + timedelta(days=4))  # another red commit later starts a new day
    res, *_ = tick(tmp_path, [job("j1"), job("j2")], checks=Checks(RED))
    assert "_checks" in res and rr.tick_problem(res, None) is None


def test_the_quiet_window_does_not_start_the_day_again_but_an_empty_queue_does(tmp_path, monkeypatch):
    t0 = datetime(2026, 12, 21, 10, tzinfo=UTC)
    at(monkeypatch, t0)
    tick(tmp_path, [job("j1")], checks=Checks(RED))
    with monkeypatch.context() as m:
        m.setattr(rr, "in_quiet", lambda now: (now, now))
        res, *_ = tick(tmp_path, [job("j1")], checks=Checks(RED))
        assert res == {"j1": "deferred"}
    at(monkeypatch, t0 + timedelta(hours=25))
    res, *_ = tick(tmp_path, [job("j1")], checks=Checks(RED))
    assert "_held" in res
    tick(tmp_path, [], checks=Checks(RED))
    res, *_ = tick(tmp_path, [job("j1")], checks=Checks(RED))
    assert "_held" not in res
