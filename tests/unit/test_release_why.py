"""#1255 (audit 4 O-6): scripts/release_why.py says why main is not released, from GitHub's record (a fake here)."""

from __future__ import annotations

import importlib.util
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("release_why", ROOT / "scripts" / "release_why.py")
rw = importlib.util.module_from_spec(spec)
sys.modules["release_why"] = rw  # dataclasses look their module up
spec.loader.exec_module(rw)  # type: ignore[union-attr]

NOW = datetime(2026, 12, 14, 15, 30, tzinfo=UTC)
MAIN, OLD, TAGOBJ = "c" * 40, "6" * 40, "a" * 40
LOG = """2026-12-14T13:50:01.1Z ##[group]Run set -euo pipefail
2026-12-14T13:50:01.1Z   no() { echo "No release: $*" | tee -a "$GITHUB_STEP_SUMMARY"; exit 0; }
2026-12-14T13:50:03.2Z newest nightly soak: run 49135274574 on 9070f8f, failure, started 2026-12-14T02:41:00Z
2026-12-14T13:50:03.2Z No release: the newest nightly soak (run 49135274574 on 9070f8f) is failure, not green
"""


def fake(tags=("rel-20261211-1", "rel-20261209-1", "rel-20261210-2"), tag_at=OLD, runs=True, tag_job="skipped",
         log=LOG):
    def api(path: str, raw: bool = False):
        r = "repos/falconomad/kaibot/"
        assert path.startswith(r), path
        p = path[len(r):]
        if p == "commits/main":
            return {"sha": MAIN}
        if p == "git/matching-refs/tags/rel-":
            return [{"ref": f"refs/tags/{t}"} for t in tags]
        if p.startswith("git/ref/tags/"):
            return {"object": {"type": "tag", "sha": TAGOBJ}}
        if p == f"git/tags/{TAGOBJ}":
            return {"object": {"type": "commit", "sha": tag_at}}
        if p.startswith("actions/workflows/release.yml/runs"):
            assert "branch=main" in p and "status=completed" in p
            return {"workflow_runs": [{"id": 49213720821, "created_at": "2026-12-14T13:50:00Z"}] if runs else []}
        if p == "actions/runs/49213720821/jobs":
            return {"jobs": [{"name": "candidate", "id": 7, "conclusion": "success"},
                             {"name": "tag", "id": 8, "conclusion": tag_job}]}
        if p == "actions/jobs/7/logs":
            assert raw
            if log is None:
                raise RuntimeError("gone")
            return log
        raise AssertionError(p)
    return api


def why(**kw) -> str:
    return rw.explain(rw.gather(fake(**kw), NOW)).why


def test_the_release_runs_own_reason_and_not_the_scripts_echo():
    assert why() == ("release run 49213720821: the newest nightly soak (run 49135274574 on 9070f8f) is failure, "
                     "not green")


def test_the_newest_tag_by_date_then_number():
    f = rw.gather(fake(), NOW)
    assert (f.newest, f.newest_sha) == ("rel-20261211-1", OLD)
    assert rw.newest_tag(["rel-20261211-2", "rel-20261211-10", "v1", "rel-2026121-1"]) == "rel-20261211-10"


@pytest.mark.parametrize(("kw", "line"), [
    ({"tag_at": MAIN}, "main is rel-20261211-1: nothing waits"),
    ({"tags": ("rel-20261214-1",)},
     "rel-20261214-1 was made today; one release a day: main's newer commits wait for tomorrow's"),
    ({"runs": False}, "no completed release run on main yet"),
    ({"tag_job": "success"}, "release run 49213720821 made a release; main moved on after it"),
    ({"log": None}, "release run 49213720821 made no release and gave no reason (see its log)"),
    ({"log": "nothing useful"}, "release run 49213720821 made no release and gave no reason (see its log)"),
])
def test_each_case(kw, line):
    assert why(**kw) == line


def test_no_release_tag_at_all():
    w = rw.explain(rw.gather(fake(tags=()), NOW))
    assert (w.newest, w.newest_sha) == (None, None) and w.why.startswith("release run 49213720821: ")


def test_the_line_fits_a_commit_status():
    long = LOG.replace("is failure, not green", "x" * 300)
    assert len(why(log=long)) == 140 and why(log=long).endswith("…")


def test_main_prints_json_and_says_when_github_cannot_be_read(monkeypatch, capsys):
    monkeypatch.setattr(rw, "gh", fake())
    assert rw.main([]) == 0
    assert json.loads(capsys.readouterr().out)["main"] == MAIN

    def broken(path, raw=False):
        raise RuntimeError("HTTP 502")
    monkeypatch.setattr(rw, "gh", broken)
    assert rw.main(["--line"]) == 2
    assert "could not be read" in capsys.readouterr().err


def test_the_workflow_posts_only_through_gh_api_and_reads_only_the_script():
    doc = yaml.safe_load((ROOT / ".github" / "workflows" / "release-why.yml").read_text())
    assert set(doc[True] if True in doc else doc["on"]) == {"schedule", "workflow_dispatch"}
    why_job, post = doc["jobs"]["why"], doc["jobs"]["post"]
    assert why_job["permissions"] == {"contents": "read", "actions": "read"}
    assert why_job["steps"][0]["with"]["sparse-checkout"] == "scripts/release_why.py"
    assert post["permissions"] == {"statuses": "write"} and post["needs"] == "why"
    run = post["steps"][0]["run"]
    assert "context=release/why" in run and "state=success" in run and "statuses/$sha" in run
