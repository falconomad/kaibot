"""M22 ticket 10B.4 (#837; audit 3 O-1, second half): the research runner runs only a commit whose checks passed.

Before its first job a tick reads the GitHub check runs of the checked-out commit. A red check: nothing runs. A check
still running, or no `python` check yet: nothing runs this tick, the next one looks again. Checks that cannot be
read: nothing runs and the tick is an alarm. Jobs that did not run stay queued. No network: the reads are fakes."""

from __future__ import annotations

import json
import subprocess
import urllib.error

from test_research_runner import (  # noqa: F401  (its autouse fixtures too)
    FakeRun,
    _engine_elsewhere,
    _gh_on_path,
    _outside_the_quiet_window,
    _runner_token,
    job,
    rr,
    tick,
)

REAL_COMMIT_CHECKS = rr.commit_checks  # tests/conftest.py makes every tick's checks green; these tests choose
SHA = "a" * 40  # FakeRun's HEAD


def runs(*items):
    return [{"name": n, "status": s, "conclusion": c} for n, s, c in items]


GREEN = runs(("python", "completed", "success"), ("image", "completed", "success"),
             ("nightly-soak", "completed", "skipped"), ("label", "completed", "neutral"))


class Checks:
    """The `checks` a tick is given: answers in turn, and records each question."""

    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    def __call__(self, repo, sha, state, run):
        self.asked.append((repo, sha))
        return self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]


def test_a_red_check_runs_nothing_and_the_job_runs_once_the_commit_is_green(tmp_path):
    red = runs(("python", "completed", "success"), ("python-tests (2/2)", "completed", "failure"))
    checks = Checks(red, GREEN)
    res, _, popen = tick(tmp_path, [job("j1"), job("j2")], checks=checks)
    assert popen.cmds == [] and res["j1"] == "held" and "j2" not in res
    assert "python-tests (2/2) (failure)" in res["_checks"]
    assert checks.asked == [("falconomad/kaibot", SHA)]  # once per tick, for the commit checked out
    done = tmp_path / "state" / "done.json"
    assert not done.exists() or "j1" not in json.loads(done.read_text())  # still queued
    log = (tmp_path / "state" / "runner.log").read_text()
    assert f"no job runs on {SHA[:12]}: red check(s) on the commit" in log
    assert rr.tick_problem(res, None) is None  # main's own red is CI's alarm, not the runner's

    res, _, popen = tick(tmp_path, [job("j1"), job("j2")], checks=checks)
    assert res == {"j1": "ok", "j2": "ok"} and len(popen.cmds) == 2


def test_a_check_still_running_or_no_python_check_yet_waits_for_the_next_tick(tmp_path):
    for answer, said in ((runs(("python", "in_progress", "None")), "check(s) still running: python"),
                         (runs(("label", "completed", "success")), "no 'python' check on the commit yet"),
                         ([], "no 'python' check on the commit yet")):
        res, _, popen = tick(tmp_path, [job("j1")], checks=Checks(answer))
        assert popen.cmds == [] and res == {"j1": "held", "_checks": said}
        assert rr.tick_problem(res, None) is None


def test_checks_that_cannot_be_read_run_nothing_and_are_an_alarm(tmp_path):
    res, _, popen = tick(tmp_path, [job("j1")], checks=Checks("URLError: <urlopen error timed out>"))
    assert popen.cmds == [] and res["j1"] == "held"
    assert res["_unchecked"].startswith("cannot read the commit's checks: URLError")
    assert rr.tick_problem(res, None).startswith("runner ran nothing: cannot read the commit's checks")


def test_a_tick_with_nothing_to_run_does_not_ask(tmp_path):
    checks = Checks(GREEN)
    (tmp_path / "state").mkdir()
    (tmp_path / "state" / "done.json").write_text(json.dumps({"j1": {"status": "ok"}}))
    res, _, popen = tick(tmp_path, [job("j1")], checks=checks)
    assert res == {} and checks.asked == [] and popen.cmds == []


def test_skipped_and_neutral_checks_pass_every_other_conclusion_is_red():
    assert rr.checks_verdict(GREEN) is None
    for bad in ("failure", "cancelled", "timed_out", "action_required", "startup_failure", "stale", "None"):
        kind, why = rr.checks_verdict(runs(("python", "completed", "success"), ("x", "completed", bad)))
        assert kind == "red" and f"x ({bad})" in why
    assert rr.checks_verdict("boom")[0] == "unreadable"


# ---------------------------------------------------------------- reading the checks


def _page(items, total=None):
    return json.dumps({"total_count": len(items) if total is None else total,
                       "check_runs": [{"name": n, "status": s, "conclusion": None if c == "None" else c}
                                      for n, s, c in items]})


PUSH = json.dumps({"total_count": 1, "workflow_runs": [  # R3-OPS-1: the push's own runs are asked for first
    {"name": "ci", "event": "push", "status": "completed", "conclusion": "success", "check_suite_id": 7,
     "head_sha": SHA}]})
RUNS = f"repos/falconomad/kaibot/actions/runs?event=push&head_sha={SHA}&per_page=100"
SUITE = "repos/falconomad/kaibot/check-suites/7/check-runs?per_page=100"


class GhRun:
    """subprocess.run for `gh auth status` (signed in or not) and `gh api <endpoint>`."""

    def __init__(self, signed_in=True, out="", rc=0):
        self.signed_in, self.out, self.rc, self.calls = signed_in, out, rc, []

    def __call__(self, cmd, **kw):
        self.calls.append((list(cmd), kw.get("env")))
        if cmd[1] == "auth":
            return subprocess.CompletedProcess(cmd, 0 if self.signed_in else 1, "", "")
        out = PUSH if "/actions/runs?" in cmd[2] else self.out
        return subprocess.CompletedProcess(cmd, self.rc, out, "HTTP 502" if self.rc else "")


def test_with_gh_signed_in_the_checks_are_read_with_the_runners_own_token(tmp_path):
    run = GhRun(out=_page([("python", "completed", "success"), ("seeds", "in_progress", "None")]))
    got = REAL_COMMIT_CHECKS("falconomad/kaibot", SHA, tmp_path, run, get=lambda url: 1 / 0)
    assert got == runs(("python", "completed", "success"), ("seeds", "in_progress", "None"))
    asked = [c for c in run.calls if c[0][1] == "api"]
    assert [cmd for cmd, _ in asked] == [["gh", "api", RUNS], ["gh", "api", SUITE]]
    for _, env in asked:
        assert env["GH_TOKEN"].startswith("github_pat_") and env["GH_CONFIG_DIR"] == str(tmp_path / "gh")


def test_without_gh_the_checks_are_read_anonymously(tmp_path):
    urls = []

    def get(url):
        urls.append(url)
        return PUSH if "/actions/runs?" in url else _page([("python", "completed", "success")])

    got = REAL_COMMIT_CHECKS("falconomad/kaibot", SHA, tmp_path, GhRun(signed_in=False), get=get)
    assert got == runs(("python", "completed", "success"))
    assert urls == [f"https://api.github.com/{RUNS}", f"https://api.github.com/{SUITE}"]


def test_every_odd_answer_is_a_reason_never_an_empty_list(tmp_path):
    def fails(url):
        raise urllib.error.URLError("timed out")

    anon = GhRun(signed_in=False)
    for got in (REAL_COMMIT_CHECKS("falconomad/kaibot", "unknown", tmp_path, anon, get=lambda u: _page([])),
                REAL_COMMIT_CHECKS("falconomad/kaibot", SHA, tmp_path, anon, get=fails),
                REAL_COMMIT_CHECKS("falconomad/kaibot", SHA, tmp_path, anon, get=lambda u: "<html>"),
                REAL_COMMIT_CHECKS("falconomad/kaibot", SHA, tmp_path, anon, get=lambda u: "{}"),
                REAL_COMMIT_CHECKS("falconomad/kaibot", SHA, tmp_path, anon,
                                   get=lambda u: PUSH if "/actions/runs?" in u else
                                   _page([("python", "completed", "success")], total=101)),
                REAL_COMMIT_CHECKS("falconomad/kaibot", SHA, tmp_path, anon,
                                   get=lambda u: PUSH if "/actions/runs?" in u else "{}"),
                REAL_COMMIT_CHECKS("falconomad/kaibot", SHA, tmp_path, anon,
                                   get=lambda u: PUSH.replace('"total_count": 1', '"total_count": 101')),
                REAL_COMMIT_CHECKS("falconomad/kaibot", SHA, tmp_path, GhRun(rc=1))):
        assert isinstance(got, str) and got, got
        assert rr.checks_verdict(got)[0] == "unreadable"
