"""#1147 (v1 platforms audit G2): `service_run.sh engine` starts the watchdog again when it died while the engine runs.

Runs `service_run.sh engine` in a copy of the repo with stand-ins: run_engine.sh plays an engine for a few seconds
(and writes a dead watchdog pid, as after a crash), .venv/bin/python plays the watchdog (its command line names
kaibot.engine.watchdog), engine_guard.sh and healthcheck.py do nothing. No network, no broker, no engine.
"""

from __future__ import annotations

import contextlib
import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")

FAKE_PY = """#!/usr/bin/env bash
if [ "$1" = -m ] && [ "$2" = certifi ]; then exit 0; fi
if [ "$1" = -m ] && [ "$2" = kaibot.engine.watchdog ]; then
  echo "$$" >> "$STARTS"; exec -a "python -m kaibot.engine.watchdog" sleep 30
fi
exit 0
"""


def _repo(tmp_path: Path, engine_s: int, wd_pid: str) -> tuple[Path, dict[str, str]]:
    repo = tmp_path / "repo"
    (repo / "scripts").mkdir(parents=True)
    shutil.copy2(ROOT / "scripts" / "service_run.sh", repo / "scripts" / "service_run.sh")
    (repo / "scripts" / "engine_guard.sh").write_text("#!/usr/bin/env bash\nexit 0\n")
    (repo / "scripts" / "healthcheck.py").write_text("import sys\nsys.exit(0)\n")
    (repo / "scripts" / "run_engine.sh").write_text(
        f"#!/usr/bin/env bash\necho {wd_pid} > data/live/watchdog.pid\nsleep {engine_s}\nexit 0\n")
    (repo / ".venv" / "bin").mkdir(parents=True)
    (repo / ".venv" / "bin" / "python").write_text(FAKE_PY)
    for f in ("engine_guard.sh", "run_engine.sh"):
        (repo / "scripts" / f).chmod(0o755)
    (repo / ".venv" / "bin" / "python").chmod(0o755)
    (repo / "data" / "live").mkdir(parents=True)
    env_file = tmp_path / ".env"
    env_file.write_text("")
    env_file.chmod(0o600)
    env = {"PATH": os.environ["PATH"], "HOME": str(tmp_path), "KAIBOT_ENV_FILE": str(env_file),
           "KAIBOT_LOG_DIR": str(tmp_path / "logs"), "KAIBOT_SERVICE_MODE": "python", "KAIBOT_TICKER_CHECKS": "0",
           "KAIBOT_WD_KEEP_START_DELAY": "1", "KAIBOT_WD_KEEP_S": "1", "KAIBOT_SESSION_NOW": "6 1200",
           "STARTS": str(tmp_path / "starts")}
    return repo, env


def _dead_pid() -> str:
    p = subprocess.Popen(["true"])
    p.wait()
    return str(p.pid)


def _kill_started(tmp_path: Path) -> list[int]:
    f = tmp_path / "starts"
    pids = [int(x) for x in f.read_text().split()] if f.exists() else []
    for p in pids:
        with contextlib.suppress(ProcessLookupError):
            os.kill(p, 9)
    return pids


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False


def test_a_dead_watchdog_is_started_again_once_and_left_running_after_the_engine(tmp_path):
    repo, env = _repo(tmp_path, engine_s=6, wd_pid=_dead_pid())
    try:
        r = subprocess.run(["bash", "scripts/service_run.sh", "engine"], cwd=repo, env=env, capture_output=True,
                           text=True, timeout=60)
        assert r.returncode == 0, r.stdout + r.stderr
        time.sleep(1)
        starts = [int(x) for x in (tmp_path / "starts").read_text().split()]
        assert len(starts) == 1  # once: the started one is alive at every later look
        assert (repo / "data" / "live" / "watchdog.pid").read_text().strip() == str(starts[0])
        assert _alive(starts[0])  # the engine stopped; the watchdog it started keeps running, as run_engine.sh's
        log = (tmp_path / "logs" / "watchdog_keeper.log").read_text()
        assert "is gone while the engine runs: starting it again" in log and "watchdog started again" in log
    finally:
        _kill_started(tmp_path)


def test_a_live_watchdog_in_the_lock_is_not_doubled(tmp_path):
    other = subprocess.Popen(["bash", "-c", 'exec -a "python -m kaibot.engine.watchdog" sleep 30'])
    try:
        repo, env = _repo(tmp_path, engine_s=5, wd_pid=_dead_pid())
        (repo / "data" / "live" / "watchdog.lock").write_text(f'{{"pid": {other.pid}, "host": "x"}}')
        r = subprocess.run(["bash", "scripts/service_run.sh", "engine"], cwd=repo, env=env, capture_output=True,
                           text=True, timeout=60)
        assert r.returncode == 0, r.stdout + r.stderr
        assert not (tmp_path / "starts").exists()
        assert (repo / "data" / "live" / "watchdog.pid").read_text().strip() == str(other.pid)
    finally:
        other.kill()
        _kill_started(tmp_path)


def test_a_live_watchdog_in_the_pid_file_is_left_alone(tmp_path):
    other = subprocess.Popen(["bash", "-c", 'exec -a "python -m kaibot.engine.watchdog" sleep 30'])
    try:
        repo, env = _repo(tmp_path, engine_s=4, wd_pid=str(other.pid))
        r = subprocess.run(["bash", "scripts/service_run.sh", "engine"], cwd=repo, env=env, capture_output=True,
                           text=True, timeout=60)
        assert r.returncode == 0, r.stdout + r.stderr
        assert not (tmp_path / "starts").exists()
    finally:
        other.kill()
        _kill_started(tmp_path)


def test_the_keeper_never_starts_an_engine():
    s = (ROOT / "scripts" / "service_run.sh").read_text()
    body = s[s.index("watchdog_keep() {"):s.index("keep_awake() {")]
    assert "run_engine" not in body and "kaibot.engine " not in body and "-m kaibot.engine\n" not in body
    assert "kill " not in body.replace("kill -0", "")  # it signals nothing
