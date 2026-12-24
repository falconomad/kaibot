"""Audit 8 T9-3: a soak that was broken off is said as that, and never reads as a failing seed; T9-4: a scheduled run
that is cut off at its time limit is told like a red one."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WF = ROOT / ".github/workflows"
needs_jq = pytest.mark.skipif(not shutil.which("jq"), reason="needs jq (the runner has it)")


def load(name):
    return yaml.safe_load((WF / name).read_text())["jobs"]


def shard(i, failed=0, drills=None):
    return {"commit": "c", "first_seed": i, "seeds": 300, "failed": failed, "failed_seeds": [7] * failed,
            "drills": drills if drills is not None else ({"refused start loop": "PASS"} if i == 1 else {})}


@needs_jq
@pytest.mark.parametrize("shards, ok, found", [
    ([shard(i) for i in (1, 2, 3, 4)], True, "false"),
    ([shard(1), shard(2)], False, "false"),  # 23 Dec: "594 seeds in 2 of 4 shards: 0 failed"
    ([], False, "false"),
    ([shard(1), shard(2, failed=1)], False, "true"),  # broken off, but a seed did fail
    ([shard(1, drills={"refused start loop": "FAIL x"}), *(shard(i) for i in (2, 3, 4))], False, "true")])
def test_only_a_failed_seed_or_drill_is_a_finding(tmp_path, shards, ok, found):
    (tmp_path / "shards").mkdir()
    for k, s in enumerate(shards):
        (tmp_path / "shards" / f"soak-{k}.json").write_text(json.dumps(s))
    step = next(s for s in load("dst.yml")["nightly-soak"]["steps"] if "added up" in s.get("name", ""))
    out = tmp_path / "out"
    r = subprocess.run(["bash", "-e", "-c", step["run"]], cwd=tmp_path, capture_output=True, text=True, env={
        "PATH": os.environ["PATH"], "SHARDS": "4", "GITHUB_SHA": "c", "GITHUB_OUTPUT": str(out)})
    assert (r.returncode == 0) is ok and f"found={found}" in out.read_text(), r.stdout + r.stderr
    assert "outputs.found == 'true'" in load("dst.yml")["soak-report"]["if"]


GH = """#!/bin/bash
echo "$@" >> "$LOG"
case "$1 $2" in
  "issue list") echo "$OPEN" ;;
  "issue view") echo "$SAID" ;;
  "api --paginate") printf '%b' "$JOBS" ;;
  "api repos"*event=schedule*) echo "2026-12-22T09:30:17Z 5 0000 success https://x/5" ;;
  "api repos"*) [ -z "$CONCLUSION" ] || echo "2026-12-23T02:15:00Z 7 abcdef1234567 $CONCLUSION https://x/7" ;;
esac
"""


@pytest.mark.parametrize("conclusion, jobs, open_, does, not_", [
    ("", "", "", "issue list", "issue c"),  # the scheduled one of the day before is the newest, and green
    ("failure", "soak-shards (1)\\tcancelled\\n", "", "issue create", "issue comment"),  # GitHub's own error
    ("cancelled", "nightly-soak\\tfailure\\nsoak-report\\tskipped\\n", "9", "issue comment 9", "issue create"),
    ("failure", "nightly-soak\\tfailure\\nsoak-report\\tsuccess\\n", "", "api", "issue c"),  # a real finding
    ("success", "", "9", "issue close 9", "issue create"), ("success", "", "", "issue list", "issue c")])
def test_a_broken_off_soak_is_said_once_and_closed_by_a_later_green_one(tmp_path, conclusion, jobs, open_, does, not_, said="https://x/3"):
    (tmp_path / "gh").write_text(GH)
    (tmp_path / "gh").chmod(0o755)
    job = load("soak-ended.yml")["report"]
    log = tmp_path / "log"
    r = subprocess.run(["bash", "-e", "-c", job["steps"][0]["run"]], cwd=tmp_path, capture_output=True, text=True, env={
        "PATH": f"{tmp_path}:{os.environ['PATH']}", "LOG": str(log), "OPEN": open_, "JOBS": jobs, "REPO": "o/r",
        "SAID": said, "CONCLUSION": conclusion})
    calls = log.read_text()
    assert r.returncode == 0 and does in calls and not_ not in calls, r.stderr + calls
    if "create" in does:
        text = (tmp_path / "issue.md").read_text()
        assert "no failing seed" in text and "soak-shards (1) cancelled" in text


def test_the_same_run_is_not_said_twice(tmp_path):
    test_a_broken_off_soak_is_said_once_and_closed_by_a_later_green_one(
        tmp_path, "cancelled", "nightly-soak\\tfailure\\n", "9", "issue view 9", "issue c", said="run: https://x/7")


@pytest.mark.parametrize("name, job", [("web-nightly.yml", "browser-checks"), ("alone.yml", "files"),
                                       ("guard.yml", "guard"), ("deployed-routes.yml", "ask")])
def test_t9_4_a_run_that_was_cut_off_is_told_too(name, job):
    rep = load(name)["report"]
    assert f"needs.{job}.result == 'cancelled'" in rep["if"] and f"needs.{job}.result == 'failure'" in rep["if"]
    assert "cut off" in rep["steps"][0]["run"]
