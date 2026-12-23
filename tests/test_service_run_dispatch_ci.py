"""Audit 4 O-5 (#1254): the Mac's daily job has a clock; GitHub's schedules here start 10-17 hours late. Its first
run of the day dispatches the nightly soak (dst.yml), a later run at least an hour on dispatches the release gate
(release.yml); without a gh login it does nothing and says so; a failed dispatch is a warning, never a failure.
A stand-in `gh` on PATH records what would be sent: nothing reaches GitHub."""

from __future__ import annotations

import datetime as dt
import os
import shutil
import stat
import subprocess
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")


def _repo(tmp_path: Path, gh: str | None) -> tuple[Path, dict[str, str]]:
    repo = tmp_path / "repo"
    (repo / "scripts").mkdir(parents=True)
    for f in ("service_run.sh", "healthcheck.py"):
        shutil.copy2(ROOT / "scripts" / f, repo / "scripts" / f)
    (repo / "data" / "live").mkdir(parents=True)
    today = dt.datetime.now(dt.UTC).date()
    (repo / "data" / "live" / f"daily_job.{today:%Y-%m-%d}").touch()  # the backup ran today: refresh steps only
    env_file = tmp_path / ".env"
    env_file.write_text("")
    env_file.chmod(0o600)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    if gh is not None:
        p = bindir / "gh"
        p.write_text(gh)
        p.chmod(p.stat().st_mode | stat.S_IXUSR)
    env = {"PATH": f"{bindir}{os.pathsep}/usr/bin{os.pathsep}/bin", "HOME": str(tmp_path),
           "KAIBOT_ENV_FILE": str(env_file), "KAIBOT_LOG_DIR": str(tmp_path / "logs"), "KAIBOT_DAILY_FETCH": "0",
           "KAIBOT_AV_EARNINGS": "0", "KAIBOT_MIGRATIONS_WEEKDAY": "9", "GH_CALLS": str(tmp_path / "gh_calls"),
           "TZ": "UTC", "REPO_NOW": "falconomad/kaibot"}
    return repo, env


def _daily(repo: Path, env: dict[str, str]) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", "scripts/service_run.sh", "daily"], cwd=repo, env=env, capture_output=True,
                          text=True, timeout=120)


# `gh api repos/<name>`: GitHub's answer for the repository's number, under the name it has now ($REPO_NOW)
API = '[ "$1" = api ] && { [ -n "$REPO_NOW" ] && echo "$REPO_NOW"; exit 0; }\n'
GH_OK = '#!/bin/sh\n[ "$1" = auth ] && exit 0\n' + API + 'echo "$*" >> "$GH_CALLS"\nexit 0\n'
GH_DOWN = '#!/bin/sh\n[ "$1" = auth ] && exit 0\n' + API + 'echo "$*" >> "$GH_CALLS"\nexit 1\n'


def test_first_run_dispatches_the_soak_and_a_run_an_hour_later_the_release(tmp_path):
    repo, env = _repo(tmp_path, GH_OK)
    r = _daily(repo, env)
    assert r.returncode == 0, r.stdout + r.stderr
    calls = Path(env["GH_CALLS"]).read_text().splitlines()
    assert calls == ["workflow run dst.yml -R falconomad/kaibot --ref main"]
    r = _daily(repo, env)  # minutes later: the soak is still running, nothing more
    assert len(Path(env["GH_CALLS"]).read_text().splitlines()) == 1, r.stdout
    (mark,) = (repo / "data" / "live").glob("ci_soak.*")
    old = time.time() - 2 * 3600
    os.utime(mark, (old, old))
    r = _daily(repo, env)
    assert r.returncode == 0, r.stdout + r.stderr
    last = Path(env["GH_CALLS"]).read_text().splitlines()[-1]
    assert last == "workflow run release.yml -R falconomad/kaibot --ref main"
    assert "release gate dispatched" in r.stdout
    _daily(repo, env)  # once a day each
    assert len(Path(env["GH_CALLS"]).read_text().splitlines()) == 2


@pytest.mark.parametrize("name", ["falconomad/kaibo", "", "someone/kaibot"])
def test_after_the_rename_the_dispatch_goes_to_the_new_name_and_never_to_an_unconfirmed_one(tmp_path, name):
    repo, env = _repo(tmp_path, GH_OK)
    r = _daily(repo, {**env, "REPO_NOW": name})
    assert r.returncode == 0, r.stdout + r.stderr
    if name == "falconomad/kaibo":
        assert Path(env["GH_CALLS"]).read_text().splitlines() == ["workflow run dst.yml -R falconomad/kaibo --ref main"]
    else:
        assert not Path(env["GH_CALLS"]).exists() and "nothing dispatched" in r.stdout


def test_without_a_gh_login_nothing_is_sent_and_nothing_warns(tmp_path):
    repo, env = _repo(tmp_path, '#!/bin/sh\nexit 1\n')  # `gh auth status` fails
    r = _daily(repo, env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "CI dispatch skipped" in r.stdout and "WARNING" not in r.stdout.split("daily job finished")[-1]


def test_a_failed_dispatch_is_a_warning_not_a_failure(tmp_path):
    repo, env = _repo(tmp_path, GH_DOWN)
    r = _daily(repo, env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "WARNING: the nightly soak or release could not be started on GitHub" in r.stdout
    assert not list((repo / "data" / "live").glob("ci_soak.*"))  # tried again at the next run
