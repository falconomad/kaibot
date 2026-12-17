"""Audit 6 O-2 (#1550): the research runner runs only released, soaked code, never main's head.

A real origin with main and annotated rel-* tags; the runner's clone fetches them. `release_pull` puts the checkout
on `runner-release` at the newest tag whose provenance is confirmed (a stand-in for auto_release.provenance here: no
network), reads the queue from origin/main, and records the release. A merge to main after the release does not
reach the checkout. No verified release: no job runs, and the tick is an alarm. KAIBOT_RUNNER_CODE=main keeps the
old behaviour. NEEDS OWNER APPROVAL before merge (runner configuration)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from kaibot.engine.config import ROOT

sys.path.insert(0, str(ROOT / "scripts"))
import research_runner as rr  # noqa: E402

ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")} | {
    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@example.invalid", "GIT_CONFIG_NOSYSTEM": "1", "HOME": "/nonexistent-home"}


def git(*a, cwd):
    return subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True, check=True, env=ENV).stdout.strip()


def order(tag):
    import re
    m = re.match(r"^rel-(\d{8})-(\d+)$", tag)
    return (int(m[1]), int(m[2])) if m else None


@pytest.fixture
def repos(tmp_path):
    seed, bare, runner = tmp_path / "seed", tmp_path / "origin.git", tmp_path / "runner"
    git("init", "-q", "-b", "main", str(seed), cwd=tmp_path)
    (seed / "scripts").mkdir()
    (seed / "ops" / "runner").mkdir(parents=True)
    (seed / "scripts" / "job.py").write_text("print('released')\n")
    (seed / "ops" / "runner" / "queue.yaml").write_text("jobs: []\n")
    (seed / ".gitignore").write_text("data/\n")  # as the repository's
    git("add", "-A", cwd=seed)
    git("commit", "-q", "-m", "one", cwd=seed)
    git("tag", "-a", "rel-20261215-1", "-m", "made-by: release workflow run 1", cwd=seed)
    good = git("rev-parse", "HEAD", cwd=seed)
    (seed / "scripts" / "job.py").write_text("print('soak was red')\n")
    git("commit", "-q", "-am", "two", cwd=seed)
    git("tag", "-a", "rel-20261216-1", "-m", "a tag made by hand", cwd=seed)
    (seed / "scripts" / "job.py").write_text("print('merged 10 minutes ago')\n")
    (seed / "ops" / "runner" / "queue.yaml").write_text("jobs: [{id: new-job}]\n")
    git("commit", "-q", "-am", "three: unreleased", cwd=seed)
    git("clone", "-q", "--bare", str(seed), str(bare), cwd=tmp_path)
    git("clone", "-q", str(bare), str(runner), cwd=tmp_path)
    state = runner / "data" / "runner"
    state.mkdir(parents=True)
    return runner, state, good


def _run(args, **kw):
    kw["env"] = {**ENV, **{k: v for k, v in (kw.get("env") or {}).items() if k != "PYTHONPATH"}}
    return subprocess.run(args, **kw)


def verifier(calls):
    def verify(tag, message, commit, tagger):
        calls.append(tag)
        return None if "made-by: release workflow run" in message else "its record names no release-workflow run"
    return verify


def test_o6_2_the_checkout_is_the_newest_verified_release_not_mains_head(repos):
    runner, state, good = repos
    calls: list[str] = []
    line, ok = rr.release_pull(runner, state, _run, verifier(calls), order)
    assert ok, line
    assert line.startswith("code: release rel-20261215-1") and "queue: main" in line
    assert git("rev-parse", "--abbrev-ref", "HEAD", cwd=runner) == rr.RELEASE_BRANCH
    assert git("rev-parse", "HEAD", cwd=runner) == good
    assert (runner / "scripts" / "job.py").read_text() == "print('released')\n"  # never main's unreleased code
    assert (state / rr.QUEUE_MAIN).read_text() == "jobs: [{id: new-job}]\n"  # but main's queue
    assert json.loads((state / rr.RELEASE_STATE).read_text()) == {"tag": "rel-20261215-1", "commit": good}
    assert rr.release_base(state) == (rr.RELEASE_BRANCH, good)
    assert calls == ["rel-20261216-1", "rel-20261215-1"]  # newest first; the hand-made one refused
    seen = json.loads((state / rr.RELEASES_SEEN).read_text())
    assert seen["rel-20261215-1"] == good and seen["rel-20261216-1"].startswith("refused: ")
    line, ok = rr.release_pull(runner, state, _run, verifier(calls), order)
    assert ok and calls == ["rel-20261216-1", "rel-20261215-1"]  # GitHub is asked once per tag
    assert git("status", "--porcelain", cwd=runner) == ""


def test_o6_2_no_verified_release_runs_nothing_and_alarms(repos):
    runner, state, _ = repos
    line, ok = rr.release_pull(runner, state, _run, lambda *a: "its soak ran 0 seeds", order)
    assert not ok and "no verified release" in line
    assert git("rev-parse", "--abbrev-ref", "HEAD", cwd=runner) == "main"  # not moved
    assert rr.tick_problem({"_release": line}, None).startswith("runner has no verified release to run")


def test_o6_2_a_github_answer_that_says_tried_again_is_not_kept(repos):
    runner, state, _ = repos
    line, ok = rr.release_pull(runner, state, _run, lambda *a: "could not read release run 1 from GitHub (tried "
                                                               "again at the next run)", order)
    assert not ok
    f = state / rr.RELEASES_SEEN
    assert not f.exists() or json.loads(f.read_text()) == {}


def test_o6_2_a_checkout_on_a_results_branch_is_not_moved(repos):
    runner, state, _ = repos
    git("checkout", "-q", "-b", "runner/x", cwd=runner)
    line, ok = rr.release_pull(runner, state, _run, verifier([]), order)
    assert not ok and "not main or runner-release" in line


def test_o6_2_release_is_the_default_and_main_is_the_escape_hatch():
    assert rr.code_mode({}) == "release"
    assert rr.code_mode({"KAIBOT_RUNNER_CODE": "main"}) == "main"
    assert rr.code_mode({"KAIBOT_RUNNER_CODE": "anything"}) == "release"


def test_o6_2_without_a_release_record_the_base_is_main(tmp_path):
    assert rr.release_base(tmp_path) == ("main", "refs/remotes/origin/main")


def test_o6_2_the_tick_runs_no_job_without_a_verified_release(tmp_path, monkeypatch):
    monkeypatch.setenv(rr.ENGINE_CHECKOUT_ENV, str(tmp_path / "engine-elsewhere"))
    monkeypatch.setattr(rr, "ENGINE_SERVICE_PLIST", str(tmp_path / "no.plist"))
    monkeypatch.setattr(rr, "paused_reason", lambda *a, **k: None)
    monkeypatch.setattr(rr, "release_pull", lambda root, state, run: ("no verified release (test)", False))
    monkeypatch.delenv("KAIBOT_RUNNER_CODE", raising=False)
    q = tmp_path / "queue.yaml"
    q.write_text("jobs: [{id: j1, script: scripts/index_core.py, args: [--fixture], posts_to_issue: 600}]\n")
    started = []

    class Popen:
        def __init__(self, *a, **k):
            started.append(a)
            raise AssertionError("no job may start")

    res = rr.tick(root=Path(ROOT), state=tmp_path / "state", queue=q, pull=True, run=_run, popen=Popen,
                  python="/venv/python", engines=[tmp_path / "engine-elsewhere"])
    assert res.get("_release") == "no verified release (test)" and started == []
