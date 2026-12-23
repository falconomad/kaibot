"""Audit 4 O-1 (#1252): a hand-made `rel-*` tag with a plausible message is not a release. auto_release.py's
provenance() asks GitHub (REST) whether the runs the tag names are a green release.yml run on main that made a tag
and a green nightly soak of exactly the tag's commit; `release.sh --verify-origin` does the same for a pin by hand.
GitHub is stood in for by a dict here and by a local HTTP server for the script (GITHUB_API_URL)."""

from __future__ import annotations

import base64
import http.server
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
_spec = importlib.util.spec_from_file_location("kaibot_auto_release_prov", SCRIPTS / "auto_release.py")
ar = importlib.util.module_from_spec(_spec)
sys.modules["kaibot_auto_release_prov"] = ar
_spec.loader.exec_module(ar)

SHA = "a" * 40
BOT = "<41898282+github-actions[bot]@users.noreply.github.com>"


def msg(sha=SHA, soak=500, made=600, seeds=1302):
    return (f"kaibot release rel-20261213-1\n\ncommit: {sha}\nsoak-run: {soak} (u)\nsoak-seeds: {seeds} (0 failed)\n"
            "checks: every required check passed\nrequired-migration: 0066\n"
            f"made-by: release workflow run {made} (u)\n")


OLD_YML = {"content": base64.b64encode(b"name: release\n# before #1554: no release-tag note\n").decode()}


def github(sha=SHA, **over):
    """A release run from before #1554 (its release.yml writes no `release-tag` note): the one tag of its day."""
    runs = {
        "actions/runs/600": {"path": ".github/workflows/release.yml", "head_branch": "main", "event": "schedule",
                             "status": "completed", "conclusion": "success", "created_at": "2026-12-13T13:47:00Z",
                             "head_sha": "f" * 40},
        f"contents/.github/workflows/release.yml?ref={'f' * 40}": OLD_YML,
        "git/matching-refs/tags/rel-20261213-": [{"ref": "refs/tags/rel-20261213-1"}],
        "git/matching-refs/tags/rel-20261214-": [{"ref": "refs/tags/rel-20261214-1"}],
        "actions/runs/600/jobs": {"jobs": [{"name": "candidate", "status": "completed", "conclusion": "success"},
                                           {"name": "tag", "id": 9600, "status": "completed",
                                            "conclusion": "success"}]},
        "actions/runs/500": {"path": ".github/workflows/dst.yml", "head_branch": "main", "event": "workflow_dispatch",
                             "status": "completed", "conclusion": "success", "head_sha": sha,
                             "created_at": "2026-12-13T02:41:00Z"},
    }
    for k, v in over.items():
        path = {"release": "actions/runs/600", "jobs": "actions/runs/600/jobs", "soak": "actions/runs/500"}.get(k, k)
        runs[path] = v if v is None or isinstance(v, list) or path not in runs else {**runs[path], **v}
    return runs


def check(message=None, tagger=BOT, tag="rel-20261213-1", **over):
    api = github(**over)
    return ar.provenance(tag, message or msg(), SHA, tagger, lambda p: api.get(p))


def test_a_workflow_made_tag_passes():
    assert check() is None
    assert check(tag="rel-20261214-1") is None  # the run started the evening before midnight UTC


def test_the_audits_hand_made_tag_fails():
    """`git tag -a` with soak-run: 1 and soak-seeds: 1 (0 failed), as the audit ran it."""
    hand = f"commit: {SHA}\nsoak-run: 1\nsoak-seeds: 1 (0 failed)\n"
    assert "no release-workflow run" in check(hand, tagger="<someone@example.org>")
    assert "fewer than 1000" in check(msg(seeds=1), tagger="<someone@example.org>")
    assert "tagger is not GitHub Actions" in check(tagger="<someone@example.org>")


@pytest.mark.parametrize(("over", "why"), [
    ({"release": {"path": ".github/workflows/ci.yml"}}, "not a release.yml run on main"),
    ({"release": {"head_branch": "side"}}, "not a release.yml run on main"),
    ({"release": {"event": "pull_request"}}, "not a release.yml run on main"),
    ({"release": {"conclusion": "failure"}}, "not green"),
    ({"release": {"created_at": "2026-12-01T13:47:00Z"}}, "not on the tag's date"),
    ({"jobs": {"jobs": [{"name": "tag", "status": "completed", "conclusion": "skipped"}]}}, "made no release"),
    ({"soak": {"head_sha": "b" * 40}}, "the tag points at"),
    ({"soak": {"conclusion": "failure"}}, "not green"),
    ({"soak": {"path": ".github/workflows/fuzz.yml"}}, "not a nightly soak on main"),
    ({"soak": {"created_at": "2026-12-13T20:00:00Z"}}, "started after release run"),
    ({"release": None}, "could not read release run"),
    ({"soak": None}, "could not read soak run"),
])
def test_each_rule_refuses(over, why):
    got = check(**over)
    assert got and why in got, got


def test_the_job_always_asks_github():
    """Job.plan passes the REST reader; only a direct unit call of candidates() can leave it out."""
    text = (SCRIPTS / "auto_release.py").read_text()
    assert "candidates(self.repo, pin, schema, self.now, origin=github_json)" in text


# ---------------------------------------------------------------- release.sh --verify-origin, end to end
class Api(http.server.BaseHTTPRequestHandler):
    runs: dict = {}

    def do_GET(self):  # noqa: N802
        repo = {"id": 1452606242, "full_name": "falconomad/kaibot"}  # the repository itself, by its number
        body = repo if self.path == "/repos/falconomad/kaibot" else \
            Api.runs.get(self.path.split("/repos/falconomad/kaibot/", 1)[-1])
        self.send_response(200 if body is not None else 404)
        self.end_headers()
        self.wfile.write(json.dumps(body if body is not None else {"message": "Not Found"}).encode())

    def log_message(self, *a):
        pass


@pytest.fixture
def repo(tmp_path):
    srv = http.server.HTTPServer(("127.0.0.1", 0), Api)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    r = tmp_path / "kaibot"
    (r / "scripts").mkdir(parents=True)
    for n in ("release.sh", "auto_release.py"):
        shutil.copy(SCRIPTS / n, r / "scripts" / n)
    (r / "src/kaibot/ingest").mkdir(parents=True)
    shutil.copy(ROOT / "src/kaibot/ingest/nyse_sessions.py", r / "src/kaibot/ingest/nyse_sessions.py")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("KAIBOT_", "GITHUB_"))}
    env.update({"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@x", "GIT_COMMITTER_NAME": "t",
                "GIT_COMMITTER_EMAIL": "t@x", "GITHUB_API_URL": f"http://127.0.0.1:{srv.server_port}"})
    run = lambda *a, **kw: subprocess.run(a, cwd=r, env={**env, **kw}, capture_output=True, text=True, timeout=60)  # noqa: E731
    run("git", "init", "-q", "-b", "main")
    run("git", "add", "-A")
    run("git", "commit", "-qm", "c0")
    sha = run("git", "rev-parse", "HEAD").stdout.strip()
    yield r, run, sha
    srv.shutdown()


def test_release_sh_verify_origin_refuses_a_hand_made_tag_that_verify_accepts(repo):
    r, run, sha = repo
    Api.runs = github(sha)
    run("git", "tag", "-a", "rel-20991231-1", "-m", f"commit: {sha}\nsoak-run: 1\nsoak-seeds: 1 (0 failed)\n")
    assert run("bash", "scripts/release.sh", "--verify", "rel-20991231-1").returncode == 0  # the message alone
    x = run("bash", "scripts/release.sh", "--verify-origin", "rel-20991231-1")
    assert x.returncode == 1 and "refused" in x.stdout, x.stdout + x.stderr


def test_release_sh_verify_origin_accepts_what_the_workflow_made(repo):
    r, run, sha = repo
    Api.runs = github(sha)
    run("git", "tag", "-a", "rel-20261213-1", "-m", msg(sha), GIT_COMMITTER_NAME="github-actions[bot]",
        GIT_COMMITTER_EMAIL="41898282+github-actions[bot]@users.noreply.github.com")
    x = run("bash", "scripts/release.sh", "--verify-origin", "rel-20261213-1")
    assert x.returncode == 0, x.stdout + x.stderr
    Api.runs = github(sha, soak={"head_sha": "c" * 40})  # a soak of another commit
    x = run("bash", "scripts/release.sh", "--verify-origin", "rel-20261213-1")
    assert x.returncode == 1 and "the tag points at" in x.stdout, x.stdout + x.stderr
