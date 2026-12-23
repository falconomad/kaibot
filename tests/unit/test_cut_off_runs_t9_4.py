"""Audit 8, T9-4 (#2091): a scheduled run that ends without a verdict (its time limit, GitHub's error, a broken set-up)
is said, and is said as that, never as a finding. The report jobs' own scripts run here with a stand-in for `gh`.
The soak's and the newer report jobs: tests/unit/test_soak_ended_t9_3.py and their workflows (#2081)."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
import yaml

FLOWS = Path(__file__).resolve().parents[2] / ".github" / "workflows"
# workflow: report job, the job it reports on, the title of a finding, the title of a run without a verdict
JOBS = {
    "drills.yml": ("report", "drills", "Weekly fail-safe drills: a drill failed",
                   "Weekly fail-safe drills did not finish"),
    "replay.yml": ("report", "replay", "Nightly session replay found a difference",
                   "Nightly session replay did not finish"),
    "stateful.yml": ("weekly-report", "weekly-random-seeds", None, "Weekly random-seed run did not finish"),
}
GH = """#!/bin/bash
echo "$*" >> calls
case "$1 $2" in
  "issue list") echo "$OPEN" ;;
  "api --paginate") printf '%s\\n' "$UNFINISHED" ;;
esac
while [ $# -gt 0 ]; do [ "$1" != --body-file ] || cat "$2" >> bodies; shift; done
"""


def _job(flow: str, name: str) -> dict:
    return yaml.safe_load((FLOWS / flow).read_text())["jobs"][name]


def _play(tmp_path: Path, flow: str, job: str, open_issue: str = "", **env: str) -> tuple[str, str]:
    (tmp_path / "bin").mkdir()
    gh = tmp_path / "bin" / "gh"
    gh.write_text(GH)
    gh.chmod(0o755)
    step = _job(flow, job)["steps"][-1]
    base = {k: "x" for k in step["env"]}
    done = subprocess.run(["bash", "-e", "-c", step["run"]], cwd=tmp_path, capture_output=True, text=True, timeout=30,
                          env={**base, "PATH": f"{gh.parent}:{os.environ['PATH']}", "OPEN": open_issue,
                               "GITHUB_REPOSITORY": "o/r", "RUN_URL": "https://run", "UNFINISHED": "", **env})
    assert done.returncode == 0, done.stderr
    return tuple((tmp_path / f).read_text() if (tmp_path / f).exists() else "" for f in ("calls", "bodies"))


@pytest.mark.parametrize("flow", [*JOBS, "fuzz.yml"])
def test_the_report_job_starts_when_the_run_was_cut_off(flow):
    job, on, *_ = JOBS.get(flow, ("report", "target"))
    cond = _job(flow, job)["if"]
    for result in ("failure", "cancelled"):
        assert f"needs.{on}.result == '{result}'" in cond
    assert "outputs.outcome" not in cond, "a step that never ran, or was cut off, has no `failure` outcome"


@pytest.mark.parametrize("flow", JOBS)
@pytest.mark.parametrize(("result", "outcome"), [("cancelled", "cancelled"), ("cancelled", ""), ("failure", "skipped")])
def test_a_run_without_a_verdict_is_no_finding(tmp_path, flow, result, outcome):
    job, _on, found, unfinished = JOBS[flow]
    calls, body = _play(tmp_path, flow, job, RESULT=result, OUTCOME=outcome)
    assert f"--title {unfinished}" in calls
    assert found is None or found not in calls
    assert f"**{result}**" in body and "proves nothing" in body and "https://run" in body
    for word in ("have a failing drill", "found a difference", "failing seed", "hypothesis-seed"):
        assert word not in body


@pytest.mark.parametrize("flow", JOBS)
def test_a_finding_is_still_said_as_one(tmp_path, flow):
    job, _on, found, unfinished = JOBS[flow]
    calls, body = _play(tmp_path, flow, job, RESULT="failure", OUTCOME="failure")
    assert "issue create" in calls and unfinished not in calls and "proves nothing" not in body
    assert found is None or f"--title {found}" in calls


def test_a_second_cut_off_run_comments_on_the_open_issue(tmp_path):
    calls, _ = _play(tmp_path, "drills.yml", "report", open_issue="7", RESULT="cancelled", OUTCOME="")
    assert "issue comment 7" in calls and "issue create" not in calls


def test_fuzz_names_the_target_that_was_cut_off_beside_one_with_a_finding(tmp_path):
    (tmp_path / "findings").mkdir()
    (tmp_path / "findings" / "halt_feed.md").write_text("an input that breaks it\n")
    calls, body = _play(tmp_path, "fuzz.yml", "report",
                        UNFINISHED="target (halt_feed) failure\ntarget (journal_file) cancelled")
    assert "--title Nightly fuzzing found an input: halt_feed" in calls
    assert "--title Nightly fuzzing did not finish" in calls
    said = body.split("an input that breaks it")[1]
    assert "journal_file" in said and "halt_feed" not in said and "proves nothing" in said


def test_fuzz_with_only_findings_says_nothing_else(tmp_path):
    (tmp_path / "findings").mkdir()
    (tmp_path / "findings" / "halt_feed.md").write_text("x\n")
    calls, _ = _play(tmp_path, "fuzz.yml", "report", UNFINISHED="target (halt_feed) failure")
    assert "did not finish" not in calls
