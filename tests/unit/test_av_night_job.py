"""Audit 3 O-9 (#891): the Alpha Vantage night batch runs under the service, with a ping, and installs nothing.

- `scripts/fetch_av_earnings.sh` creates no venv and runs no pip: it runs on the checkout's .venv as it is, and a
  missing .venv is exit 1 with the reason (never a pip install beside a running engine).
- `scripts/service_run.sh daily` runs it once a day (log logs/av_earnings.log): exit 0 is part of the job's
  `/log` ping, a non-zero exit is the job's `/fail` ("av_earnings"). It removes the old third agent
  (com.kaibot.av-earnings) on the way; `uninstall_service.sh` removes it too.

A temp checkout with a stand-in .venv python, launchctl and Healthchecks; no network, no key."""

from __future__ import annotations

import http.server
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FAKE_PY = f"""#!/bin/bash
# the checkout's .venv python: the batch is recorded; anything else (the service's alarms) runs on the real one
if [ "$1" = scripts/fetch_av_earnings.py ]; then echo "$*" >> "$AV_CALLS"; exit "${{FAKE_AV_EXIT:-0}}"; fi
exec {sys.executable} "$@"
"""


def _sh(args, cwd, env):
    e = {k: v for k, v in os.environ.items() if not k.startswith(("KAIBOT_", "HEALTHCHECKS_"))}
    e.update(env)
    return subprocess.run(args, cwd=cwd, env=e, capture_output=True, text=True, timeout=120)


@pytest.fixture
def mac(tmp_path):
    home = tmp_path / "home"
    repo = home / "Projects" / "kaibot"
    (repo / "scripts").mkdir(parents=True)
    for n in ("service_run.sh", "healthcheck.py", "backup_local.sh", "fetch_av_earnings.sh", "uninstall_service.sh"):
        shutil.copy(ROOT / "scripts" / n, repo / "scripts")
    (repo / "scripts" / "engine_guard.sh").write_text("#!/bin/bash\nexit 0\n")
    (repo / "scripts" / "engine_guard.sh").chmod(0o755)
    (repo / ".venv" / "bin").mkdir(parents=True)
    (repo / ".venv" / "bin" / "python").write_text(FAKE_PY)
    (repo / ".venv" / "bin" / "python").chmod(0o755)
    secrets = home / "Projects" / "kaibot-secrets"
    secrets.mkdir()
    (secrets / ".env").write_text("")
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (bin_ / "launchctl").write_text(f"#!/bin/bash\necho \"$*\" >> {tmp_path}/launchctl.calls\nexit 0\n")
    (bin_ / "launchctl").chmod(0o755)
    env = {"HOME": str(home), "KAIBOT_LOG_DIR": str(tmp_path / "svc"), "KAIBOT_BACKUP_DB": "0",
           "KAIBOT_DAILY_FETCH": "0", "KAIBOT_MIGRATIONS_WEEKDAY": "8", "SSL_CERT_FILE": "/dev/null",
           "AV_CALLS": str(tmp_path / "av.calls"), "PATH": f"{bin_}{os.pathsep}{os.environ['PATH']}"}
    return repo, env, tmp_path


@pytest.fixture
def pings():
    got: list[tuple[str, str]] = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            got.append((self.path, self.rfile.read(n).decode()))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"OK")

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/uuid", got
    srv.shutdown()


def test_the_script_installs_nothing():
    text = (ROOT / "scripts" / "fetch_av_earnings.sh").read_text()
    code = "\n".join(ln for ln in text.splitlines() if not ln.lstrip().startswith("#"))
    assert "pip install" not in code and "pip3" not in code and "-m venv" not in code
    assert "<plist" not in code  # no third launchd agent is written any more


def test_without_a_venv_it_fails_and_says_why(mac):
    repo, env, tmp = mac
    shutil.rmtree(repo / ".venv")
    x = _sh(["bash", "scripts/fetch_av_earnings.sh"], repo, env)
    assert x.returncode == 1 and "FAILED: no .venv" in x.stdout and not (repo / ".venv").exists()


def test_it_runs_on_the_venv_as_it_is(mac):
    repo, env, tmp = mac
    x = _sh(["bash", "scripts/fetch_av_earnings.sh"], repo, env)
    assert x.returncode == 0, x.stdout + x.stderr
    assert (tmp / "av.calls").read_text().split() == ["scripts/fetch_av_earnings.py", "--env",
                                                       str(Path(env["HOME"]) / "Projects/kaibot-secrets/.env")]


def test_the_daily_job_runs_it_once_a_day_with_the_jobs_ping_and_removes_the_old_agent(mac, pings):
    repo, env, tmp = mac
    url, got = pings
    agent = Path(env["HOME"]) / "Library" / "LaunchAgents" / "com.kaibot.av-earnings.plist"
    agent.parent.mkdir(parents=True)
    agent.write_text("<plist/>")
    x = _sh(["bash", "scripts/service_run.sh", "daily"], repo, {**env, "HEALTHCHECKS_PING_URL": url})
    assert x.returncode == 0 and "daily job: Alpha Vantage earnings" in x.stdout, x.stdout + x.stderr
    assert not agent.exists() and "bootout" in (tmp / "launchctl.calls").read_text()
    assert len((tmp / "av.calls").read_text().splitlines()) == 1
    assert "removed the old launchd agent" in (repo / "logs" / "av_earnings.log").read_text()
    assert [p for p, _ in got] == ["/uuid/log"]
    x = _sh(["bash", "scripts/service_run.sh", "daily"], repo, {**env, "HEALTHCHECKS_PING_URL": url})
    assert "Alpha Vantage" not in x.stdout and len((tmp / "av.calls").read_text().splitlines()) == 1  # once a day


def test_a_failed_batch_is_the_daily_jobs_fail_ping_and_is_tried_again(mac, pings):
    repo, env, tmp = mac
    url, got = pings
    x = _sh(["bash", "scripts/service_run.sh", "daily"], repo,
            {**env, "HEALTHCHECKS_PING_URL": url, "FAKE_AV_EXIT": "1"})
    assert x.returncode == 1 and "daily job FAILED: av_earnings" in x.stdout, x.stdout + x.stderr
    assert got[-1][0] == "/uuid/fail" and "av_earnings" in got[-1][1]
    x = _sh(["bash", "scripts/service_run.sh", "daily"], repo, {**env, "HEALTHCHECKS_PING_URL": url})
    assert "daily job: Alpha Vantage earnings" in x.stdout  # not marked done: the catch-up run tries again


def test_it_can_be_left_out_and_uninstall_removes_the_old_agent(mac):
    repo, env, tmp = mac
    x = _sh(["bash", "scripts/service_run.sh", "daily"], repo, {**env, "KAIBOT_AV_EARNINGS": "0"})
    assert "Alpha Vantage" not in x.stdout and not (tmp / "av.calls").exists()
    text = (ROOT / "scripts" / "uninstall_service.sh").read_text()
    assert "com.kaibot.av-earnings" in text
