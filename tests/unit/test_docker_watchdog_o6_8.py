"""Audit 6 O6-8 (#1556) and E36-5 (#1542): in Docker mode `run_engine.sh` started the watchdog container only when
none ran, so after a promotion the watchdog kept running the old image; and the container's log reached only
`docker logs`, never $LOG_DIR/watchdog.log, the file the service's Healthchecks pinger reads. Now every start
replaces the container (as Python mode replaces its process) and a follower copies its log into watchdog.log."""

from __future__ import annotations

import contextlib
import os
import shutil
import signal
import subprocess
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
TRIP = "2026-12-17 15:52:00,000 ERROR watchdog engine heartbeat 120 s old: entries canceled ['AAPL']"

# A docker stand-in: an old watchdog container exists; `logs -f <id>` prints the watchdog's trip line and then
# follows (sleeps); `logs --since` prints nothing (already copied). Every call is written to docker.calls.
FAKE = """#!/bin/bash
echo "$@" >> "{tmp}/docker.calls"
case "$1 $2" in
  "ps -aq"|"ps -q") echo wd0001 ;;
  "logs -f")
    if [ "$3" = --since ]; then sleep 30; else echo "{trip}"; sleep 30; fi ;;
esac
exit 0
"""


def alive(pid: int) -> bool:
    """True while `pid` runs. A killed follower is reparented, so it can stay a zombie until its new parent reaps it
    (on CI runners that parent is slow to): a zombie has stopped and counts as gone."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    stat = Path(f"/proc/{pid}/stat")
    with contextlib.suppress(OSError):
        return stat.read_text().rsplit(")", 1)[1].split()[0] != "Z"
    return True


def sh(args, cwd, env):
    e = {k: v for k, v in os.environ.items() if not k.startswith(("KAIBOT_", "HEALTHCHECKS_"))}
    e.update(env)
    return subprocess.run(args, cwd=cwd, env=e, capture_output=True, text=True, timeout=60)


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "kaibot"
    (r / "scripts").mkdir(parents=True)
    for n in ("release.sh", "run_engine.sh", "engine_guard.sh"):
        shutil.copy(SCRIPTS / n, r / "scripts" / n)
    (r / ".gitignore").write_text("data/\nlogs/\n")
    g = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@x", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@x"}
    for cmd in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-qm", "one"]):
        subprocess.run(["git", *cmd], cwd=r, env={**os.environ, **g}, check=True, capture_output=True)
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (bin_ / "docker").write_text(FAKE.format(tmp=tmp_path, trip=TRIP))
    (bin_ / "docker").chmod(0o755)
    env_file = tmp_path / "secret.env"
    env_file.write_text("ALPACA_API_KEY=a\nALPACA_SECRET=b\nFRED_API_KEY=c\nSUPABASE_SERVICE_KEY=d\n")
    env_file.chmod(0o600)
    logs = tmp_path / "logs"
    env = {"PATH": f"{bin_}:{os.environ['PATH']}", "KAIBOT_ENV_FILE": str(env_file), "KAIBOT_FOLLOW_MAIN": "1",
           "KAIBOT_LOG_DIR": str(logs), "KAIBOT_WD_LOG_GRACE_S": "5", **g}
    yield r, env, tmp_path
    pid_file = r / "data/live/watchdog_logs.pid"
    if pid_file.exists():
        with contextlib.suppress(ProcessLookupError, ValueError):
            os.kill(int(pid_file.read_text()), signal.SIGTERM)


def test_o6_8_every_docker_start_replaces_the_watchdog_container(repo):
    r, env, tmp = repo
    x = sh(["bash", "scripts/run_engine.sh", "--docker"], r, env)
    assert x.returncode == 0, x.stdout + x.stderr
    calls = (tmp / "docker.calls").read_text().splitlines()
    rm = next(i for i, c in enumerate(calls) if c.startswith("rm -f kaibot-watchdog"))
    run = next(i for i, c in enumerate(calls) if c.startswith("run -d --rm --name kaibot-watchdog"))
    engine = next(i for i, c in enumerate(calls) if c.startswith("run --rm --name kaibot-engine"))
    assert rm < run < engine, calls
    assert "--label org.kaibot.code=" in calls[run] and "Stopped the watchdog container" in x.stdout


def test_e36_5_the_watchdog_containers_log_reaches_watchdog_log(repo):
    r, env, tmp = repo
    x = sh(["bash", "scripts/run_engine.sh", "--docker"], r, env)
    assert x.returncode == 0, x.stdout + x.stderr
    log = tmp / "logs" / "watchdog.log"
    for _ in range(50):
        if log.exists() and TRIP in log.read_text():
            break
        time.sleep(0.2)
    assert TRIP in log.read_text()  # the pinger's pattern `watchdog_tripped` now sees it
    pid = int((r / "data/live/watchdog_logs.pid").read_text())
    assert alive(pid)  # the follower runs on after the start
    # a second start stops the first follower (no second copy of every line)
    x = sh(["bash", "scripts/run_engine.sh", "--docker"], r, env)
    assert x.returncode == 0, x.stdout + x.stderr
    for _ in range(75):
        if not alive(pid):
            break
        time.sleep(0.2)
    else:
        pytest.fail("the first start's log follower still runs")


def test_check_starts_no_watchdog_and_no_follower(repo):
    r, env, tmp = repo
    (tmp / "docker.calls").unlink(missing_ok=True)
    sh(["bash", "scripts/run_engine.sh", "--docker", "--check"], r, env)
    calls = (tmp / "docker.calls").read_text().splitlines() if (tmp / "docker.calls").exists() else []
    assert not [c for c in calls if "kaibot-watchdog" in c] and not (r / "data/live/watchdog_logs.pid").exists()
