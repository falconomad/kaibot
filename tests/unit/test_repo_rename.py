"""The repository's rename from falconomad/kaibot to falconomad/kaibo (docs/ops/one_kaibo_folder.md): the code works
before and after it without another release, sends a POST only to the name the repository has now, and takes a name
only with the repository's own number. And the folders after the move are found."""

from __future__ import annotations

import http.server
import json
import re
import subprocess
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import auto_release as ar  # noqa: E402
import github_repo as gr  # noqa: E402
import research_runner as rr  # noqa: E402

from kaibot.evaluation.results import portable  # noqa: E402

OLD, NEW = "falconomad/kaibot", "falconomad/kaibo"
ME = 1452606242


def repo(name, number=ME):
    return {"id": number, "full_name": name}


# what GitHub answers for each name, and the name to use (None: nothing is trusted)
CASES = {
    "before the rename": ({OLD: repo(OLD)}, OLD),
    "after it, the old name redirects": ({OLD: repo(NEW), NEW: repo(NEW)}, NEW),
    "after it, the old name is gone": ({NEW: repo(NEW)}, NEW),
    "another repository took the old name": ({OLD: repo(OLD, 7), NEW: repo(NEW)}, NEW),
    "another repository has the new name, before the rename": ({NEW: repo(NEW, 7), OLD: repo(OLD)}, OLD),
    "only other repositories answer": ({OLD: repo(OLD, 7), NEW: repo(NEW, 8)}, None),
    "a third name": ({OLD: repo("falconomad/other")}, None),
    "GitHub is silent": ({}, None),
}


class Api(http.server.BaseHTTPRequestHandler):
    answers: dict = {}
    asked: list = []

    def do_GET(self):  # noqa: N802
        Api.asked.append(self.path)
        name, _, rest = self.path.removeprefix("/repos/").partition("/actions/")
        body = Api.answers.get(name)
        if body and rest:
            body = {"run": rest, "of": name}
        self.send_response(200 if body else 404)
        self.end_headers()
        self.wfile.write(json.dumps(body or {"message": "Not Found"}).encode())

    def log_message(self, *a):
        pass


@pytest.mark.parametrize("case", CASES)
def test_the_release_job_reads_only_this_repository(monkeypatch, case):
    Api.answers, want = CASES[case]
    Api.asked = []
    srv = http.server.HTTPServer(("127.0.0.1", 0), Api)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("GITHUB_API_URL", f"http://127.0.0.1:{srv.server_port}")
    monkeypatch.setattr(ar, "_REPO_NOW", {})
    try:
        assert ar.github_repo() == want
        got = ar.github_json("actions/runs/5")
    finally:
        srv.shutdown()
    assert got == ({"run": "runs/5", "of": want} if want else None)  # None: "could not read", the tag is skipped
    if not want:
        assert not [p for p in Api.asked if "/actions/" in p]


def gh(answers):
    def run(cmd, **kw):
        body = answers.get(cmd[-1].removeprefix("repos/"))
        return subprocess.CompletedProcess(cmd, 0 if body else 1, json.dumps(body or {"message": "Not Found"}), "")
    return run


@pytest.mark.parametrize("case", CASES)
def test_the_name_to_post_to(tmp_path, monkeypatch, case):
    answers, want = CASES[case]
    monkeypatch.setattr(rr, "_REPO_NOW", {})
    assert gr.current(gh(answers)) == want
    got = rr.post_repo(OLD, tmp_path, gh(answers), {})
    # GitHub silent: the configured name, as before (the POST fails too and the result stays here). A stranger: nothing
    assert got == (OLD if case == "GitHub is silent" else want)


def test_the_runner_posts_to_the_new_name_and_never_to_a_stranger(tmp_path, monkeypatch):
    sent = []

    def run_with(answers):
        def run(cmd, **kw):
            if cmd[:2] == ["gh", "auth"]:
                return subprocess.CompletedProcess(cmd, 0, "", "")
            if "POST" in cmd:
                sent.append(cmd[4])
                return subprocess.CompletedProcess(cmd, 0, "{}", "")
            return gh(answers)(cmd)
        return run

    monkeypatch.setattr(rr, "gh_credentials", lambda state, env=None: ("token", {}, ""))
    monkeypatch.setattr(rr.shutil, "which", lambda name: "/usr/bin/gh")
    monkeypatch.setattr(rr, "_REPO_NOW", {})
    assert rr.post(OLD, 12, "x", tmp_path, run_with(CASES["after it, the old name redirects"][0]))
    monkeypatch.setattr(rr, "_REPO_NOW", {})
    assert not rr.post(OLD, 12, "x", tmp_path, run_with(CASES["only other repositories answer"][0]))
    assert sent == [f"repos/{NEW}/issues/12/comments"]


def test_the_two_names_and_the_number_are_the_same_everywhere():
    assert (ar.GITHUB_REPO_ID, ar.GITHUB_REPOS) == (gr.REPO_ID, gr.NAMES) == (ME, (OLD, NEW))
    assert rr.load_allowed().repo in gr.NAMES
    assert f"select(.id == {ME})" in (ROOT / "scripts/service_run.sh").read_text()


def test_no_script_or_workflow_posts_to_a_fixed_name():
    for f in [*(ROOT / "scripts").glob("*.*"), *(ROOT / ".github/workflows").glob("*.yml")]:
        for ln in f.read_text().splitlines():
            if re.search(r"POST|PATCH|PUT|workflow run", ln) and not ln.lstrip().startswith("#"):
                assert not re.search(r"falconomad/kaibot?\b", ln), f"{f.name}: {ln.strip()}"


def test_the_folders_after_the_move_are_found(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    old, new = tmp_path / "Projects/kaibot", tmp_path / "Library/Kaibo/engine"
    old.mkdir(parents=True)
    assert rr.engine_checkouts({}) == [old.resolve()]
    new.mkdir(parents=True)
    assert rr.engine_checkouts({}) == [new.resolve()]
    assert rr.engine_journal({}) == new / "data/live/journal.sqlite"
    # the release job keeps apart from both places the runner's checkout may have
    monkeypatch.delenv("KAIBOT_RUNNER_CHECKOUT", raising=False)
    for r in ("Library/Kaibo/runner", "Projects/kaibot-runner"):
        assert "must stay separate" in ar.separation(tmp_path / r)
    # a report from before the move, exported after it
    data = tmp_path / "Library/Kaibo/runner/data"
    data.mkdir(parents=True)
    assert portable(f"{tmp_path}/Projects/kaibot/data/trials.jsonl", data=data) == "data/trials.jsonl"
    assert portable(f"{tmp_path}/Projects/kaibot-secrets/x", data=data) == "~/Projects/kaibot-secrets/x"
