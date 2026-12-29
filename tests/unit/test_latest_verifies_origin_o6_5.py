"""Audit 6 O6-5 (#1553): a hand-made tag `rel-20991231-1` with `soak-seeds: 1 (0 failed)` passed `release.sh --latest`,
an unpinned engine start (`release.sh --apply`, auto_pin) and `build_image.sh --latest`: only the auto-release job
asked GitHub whether the release workflow made a tag. Now all three ask (release.sh --verify-origin, the same
provenance() as the job) and fail closed when GitHub cannot be read. GitHub is a local stand-in (GITHUB_API_URL)."""

from __future__ import annotations

import base64
import http.server
import json
import os
import shutil
import socket
import subprocess
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
BOT = {"GIT_COMMITTER_NAME": "github-actions[bot]",
       "GIT_COMMITTER_EMAIL": "41898282+github-actions[bot]@users.noreply.github.com"}
OUTSIDE = {"KAIBOT_FAKE_ET": "6 1200"}  # a Saturday noon in New York


def msg(sha):
    return (f"kaibot release rel-20261213-1\n\ncommit: {sha}\nsoak-run: 500 (u)\nsoak-seeds: 1302 (0 failed)\n"
            "checks: every required check passed\nrequired-migration: 0066\nmade-by: release workflow run 600 (u)\n")


def github(sha):
    return {
        "actions/runs/600": {"path": ".github/workflows/release.yml", "head_branch": "main", "event": "schedule",
                             "status": "completed", "conclusion": "success", "created_at": "2026-12-13T13:47:00Z",
                             "head_sha": "f" * 40},
        "actions/runs/600/jobs": {"jobs": [{"name": "tag", "id": 9600, "status": "completed",
                                            "conclusion": "success"}]},
        # #1554: a run from before the `release-tag` note, and the one rel-20261213-* tag
        "contents/.github/workflows/release.yml": {"content": base64.b64encode(b"name: release\n").decode()},
        "git/matching-refs/tags/rel-20261213-": [{"ref": "refs/tags/rel-20261213-1"}],
        "actions/runs/500": {"path": ".github/workflows/dst.yml", "head_branch": "main", "event": "schedule",
                             "status": "completed", "conclusion": "success", "head_sha": sha,
                             "created_at": "2026-12-13T02:41:00Z"},
    }


class Api(http.server.BaseHTTPRequestHandler):
    runs: dict = {}
    asked: list = []

    def do_GET(self):  # noqa: N802
        Api.asked.append(self.path)
        repo = {"id": 1452606242, "full_name": "falconomad/kaibot"}  # the repository itself, by its number
        body = repo if self.path == "/repos/falconomad/kaibot" else \
            Api.runs.get(self.path.split("/repos/falconomad/kaibot/", 1)[-1].split("?")[0])
        self.send_response(200 if body is not None else 404)
        self.end_headers()
        self.wfile.write(json.dumps(body if body is not None else {"message": "Not Found"}).encode())

    def log_message(self, *a):
        pass


def closed_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


@pytest.fixture
def repo(tmp_path):
    srv = http.server.HTTPServer(("127.0.0.1", 0), Api)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    r = tmp_path / "kaibot"
    (r / "scripts").mkdir(parents=True)
    for n in ("release.sh", "auto_release.py", "build_image.sh"):
        shutil.copy(SCRIPTS / n, r / "scripts" / n)
    (r / "src/kaibot/ingest").mkdir(parents=True)
    shutil.copy(ROOT / "src/kaibot/ingest/nyse_sessions.py", r / "src/kaibot/ingest/nyse_sessions.py")
    (r / ".gitignore").write_text("data/\n")
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (bin_ / "docker").write_text(f'#!/bin/sh\necho "$@" >> {tmp_path}/docker.calls\ncat >/dev/null\nexit 0\n')
    (bin_ / "docker").chmod(0o755)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("KAIBOT_", "GITHUB_"))}
    env.update({"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@x", "GIT_COMMITTER_NAME": "t",
                "GIT_COMMITTER_EMAIL": "t@x", "GITHUB_API_URL": f"http://127.0.0.1:{srv.server_port}",
                "PATH": f"{bin_}:{env['PATH']}", "KAIBOT_ENV_FILE": str(tmp_path / "none.env"), **OUTSIDE})

    def run(*a, **kw):
        return subprocess.run(a, cwd=r, env={**env, **kw}, capture_output=True, text=True, timeout=120)

    run("git", "init", "-q", "-b", "main")
    run("git", "add", "-A")
    run("git", "commit", "-qm", "c0")
    sha = run("git", "rev-parse", "HEAD").stdout.strip()
    Api.runs = github(sha)
    run("git", "tag", "-a", "rel-20261213-1", "-m", msg(sha), **BOT)  # what the release workflow makes
    # the audit's hand-made tag: a plausible record, newest by name
    run("git", "tag", "-a", "rel-20991231-1", "-m", f"commit: {sha}\nsoak-run: 1\nsoak-seeds: 1 (0 failed)\n")
    assert run("bash", "scripts/release.sh", "--verify", "rel-20991231-1").returncode == 0  # the message alone
    yield r, run
    srv.shutdown()


def test_o6_5_latest_skips_the_hand_made_tag(repo):
    r, run = repo
    x = run("bash", "scripts/release.sh", "--latest")
    assert x.returncode == 0, x.stdout + x.stderr
    assert "Newest release: rel-20261213-1" in x.stdout and "skipped rel-20991231-1" in x.stderr
    assert (r / "data/RELEASE").read_text().strip() == "rel-20261213-1"


def test_o6_5_an_unpinned_start_pins_only_what_github_confirms(repo):
    r, run = repo
    x = run("bash", "scripts/release.sh", "--apply", KAIBOT_FOLLOW_MAIN="0")
    assert x.returncode == 0, x.stdout + x.stderr
    assert "pinned the newest verified release rel-20261213-1" in x.stderr
    assert (r / "data/RELEASE").read_text().strip() == "rel-20261213-1"


def test_o6_5_github_unreachable_fails_closed(repo):
    r, run = repo
    down = f"http://127.0.0.1:{closed_port()}"
    x = run("bash", "scripts/release.sh", "--latest", GITHUB_API_URL=down)
    assert x.returncode == 1 and "could not confirm" in x.stderr and not (r / "data/RELEASE").exists(), x.stderr
    x = run("bash", "scripts/release.sh", "--apply", KAIBOT_FOLLOW_MAIN="0", GITHUB_API_URL=down)
    assert x.returncode == 1 and "REFUSED" in x.stderr and not (r / "data/RELEASE").exists()
    x = run("bash", "scripts/build_image.sh", "--latest", GITHUB_API_URL=down)
    assert x.returncode == 1 and not (r.parent / "docker.calls").exists(), x.stderr


def test_o6_5_build_image_builds_only_what_github_confirms(repo):
    r, run = repo
    x = run("bash", "scripts/build_image.sh", "--latest")
    assert x.returncode == 0, x.stdout + x.stderr
    assert "-t kaibot-engine:rel-20261213-1" in (r.parent / "docker.calls").read_text()
    (r.parent / "docker.calls").unlink()
    x = run("bash", "scripts/build_image.sh", "rel-20991231-1")
    assert x.returncode == 1 and "Refused" in x.stderr and "No image was built" in x.stderr, x.stderr
    assert not (r.parent / "docker.calls").exists()


def test_show_and_status_still_ask_nothing(repo):
    """#832: --show and --status only read the disk; GitHub unreachable changes nothing there."""
    r, run = repo
    down = f"http://127.0.0.1:{closed_port()}"
    x = run("bash", "scripts/release.sh", "--show", GITHUB_API_URL=down)
    assert x.returncode == 0 and "newest rel:  rel-20991231-1 (on disk" in x.stdout


# ---------------------------------------------------------------- a tag named by hand (owner's audit, Dec 2026)
HAND, MADE = "rel-20991231-1", "rel-20261213-1"


def pinned(r):
    f = r / "data/RELEASE"
    return f.read_text().strip() if f.exists() else ""


def test_a_named_tag_is_pinned_only_when_github_confirms_it(repo):
    r, run = repo
    x = run("bash", "scripts/release.sh", HAND)
    assert x.returncode == 1 and pinned(r) == "" and not (r / "data/promotion/promoted").exists(), x.stdout
    assert "Refused" in x.stdout and "Nothing was changed" in x.stdout
    x = run("bash", "scripts/release.sh", MADE)
    assert x.returncode == 0 and pinned(r) == MADE and "WARNING" not in x.stdout + x.stderr


def test_a_named_tag_is_refused_when_github_cannot_be_asked(repo):
    r, run = repo
    x = run("bash", "scripts/release.sh", MADE, GITHUB_API_URL=f"http://127.0.0.1:{closed_port()}")
    assert x.returncode == 3 and pinned(r) == "" and "Nothing was changed" in x.stdout and "--force" in x.stdout
    assert "could not" in x.stdout.splitlines()[-1]  # the reason last: the auto-release job repeats that line


def test_a_refusal_ends_with_its_reason(repo):
    x = repo[1]("bash", "scripts/release.sh", HAND)
    assert x.returncode == 1 and x.stdout.splitlines()[-1].startswith("Refused: GitHub does not confirm")


def test_force_still_pins_it_and_says_so_loudly(repo):
    r, run = repo
    x = run("bash", "scripts/release.sh", HAND, "--force")
    assert x.returncode == 0 and pinned(r) == HAND
    assert x.stderr.count("WARNING: NOT CONFIRMED") >= 2
    assert "(forced) (not confirmed by GitHub)" in (r / "data/release_history.log").read_text()


def test_force_does_not_pin_a_tag_off_main(repo):
    r, run = repo
    run("git", "checkout", "-q", "-b", "side")
    run("git", "commit", "-q", "--allow-empty", "-m", "side")
    sha = run("git", "rev-parse", "HEAD").stdout.strip()
    run("git", "tag", "-a", "rel-20991230-1", "-m", msg(sha))
    run("git", "checkout", "-q", "main")
    x = run("bash", "scripts/release.sh", "rel-20991230-1", "--force")
    assert x.returncode == 1 and "not on main" in x.stdout and pinned(r) == ""


def test_going_back_to_a_release_pinned_here_before_works_without_github(repo):
    """The auto-release job goes back to the previous release by its name: GitHub being down must not keep a bad one."""
    r, run = repo
    down = f"http://127.0.0.1:{closed_port()}"
    assert run("bash", "scripts/release.sh", MADE).returncode == 0
    (r / "data/RELEASE").write_text("something-newer\n")
    x = run("bash", "scripts/release.sh", MADE, GITHUB_API_URL=down)
    assert x.returncode == 0 and pinned(r) == MADE and "pinned here before" in x.stderr
    # the same name on another commit is not the release that was pinned here
    run("git", "commit", "-q", "--allow-empty", "-m", "c1")
    sha = run("git", "rev-parse", "HEAD").stdout.strip()
    run("git", "tag", "-f", "-a", MADE, "-m", msg(sha))
    x = run("bash", "scripts/release.sh", MADE, GITHUB_API_URL=down)
    assert x.returncode == 1 and "Refused" in x.stdout


def test_only_the_history_says_that_a_tag_was_pinned_before(repo):
    """data/RELEASE edited by hand is no proof."""
    r, run = repo
    (r / "data").mkdir(exist_ok=True)
    (r / "data/RELEASE").write_text(HAND + "\n")
    assert run("bash", "scripts/release.sh", HAND).returncode == 1


def test_going_back_does_not_ask_github_at_all(repo):
    """The roll-back of a bad release must not wait for GitHub's time-outs."""
    r, run = repo
    assert run("bash", "scripts/release.sh", MADE).returncode == 0
    n = len(Api.asked)
    x = run("bash", "scripts/release.sh", MADE)
    assert x.returncode == 0 and len(Api.asked) == n and "pinned here before" in x.stderr


def test_a_forced_tag_counts_as_pinned_before_only_while_github_cannot_be_read(repo):
    r, run = repo
    down = f"http://127.0.0.1:{closed_port()}"
    # names the real release run, on another day: only GitHub can say no
    fake = "rel-20991230-1"
    run("git", "tag", "-a", fake, "-m", msg(run("git", "rev-parse", "HEAD").stdout.strip()), **BOT)
    assert run("bash", "scripts/release.sh", fake, "--force").returncode == 0
    (r / "data/RELEASE").write_text("something-newer\n")
    x = run("bash", "scripts/release.sh", fake)  # GitHub answers: no
    assert x.returncode == 1 and pinned(r) == "something-newer"
    x = run("bash", "scripts/release.sh", fake, GITHUB_API_URL=down)
    assert x.returncode == 0 and pinned(r) == fake and "--force" in x.stderr
    assert (r / "data/release_history.log").read_text().count("(not confirmed by GitHub)") == 2
    assert run("bash", "scripts/release.sh", fake).returncode == 1  # that pin did not make it a confirmed one
