"""#888: the Mac's daily job compares the migration record with production once a week (scripts/service_run.sh).

Runs `service_run.sh daily` in a copy of the scripts it needs, with the backup already done today, the bar refresh
off, the weekday forced, and a stand-in `psql` on PATH. No database, no network, no alarm (no Healthchecks URL)."""

from __future__ import annotations

import datetime as dt
import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")

ROWS = [(str(20261101000000 + n), f"{n:04d}_m") for n in range(1, 56)]


def _repo(tmp_path: Path, rows: list[tuple[str, str]]) -> tuple[Path, dict[str, str]]:
    repo = tmp_path / "repo"
    (repo / "scripts").mkdir(parents=True)
    (repo / "docs" / "ops").mkdir(parents=True)
    for f in ("service_run.sh", "migration_record_check.py", "healthcheck.py"):
        shutil.copy2(ROOT / "scripts" / f, repo / "scripts" / f)
    shutil.copytree(ROOT / "migrations", repo / "migrations")
    shutil.copy2(ROOT / "docs" / "ops" / "migrations_pending.md", repo / "docs" / "ops" / "migrations_pending.md")
    (repo / "data" / "live").mkdir(parents=True)
    today = dt.datetime.now(dt.UTC).date()  # the script runs with TZ=UTC below: the same day as its `date`
    (repo / "data" / "live" / f"daily_job.{today:%Y-%m-%d}").touch()  # the backup ran today
    env_file = tmp_path / ".env"
    env_file.write_text("")
    env_file.chmod(0o600)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    psql = bindir / "psql"
    psql.write_text("#!/bin/sh\nprintf '%s\\n' \"$@\" > \"$PSQL_ARGV\"\ncat <<'EOF'\n"
                    + "".join(f"{v}\t{n}\n" for v, n in rows) + "EOF\n")
    psql.chmod(psql.stat().st_mode | stat.S_IXUSR)
    env = {"PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}", "HOME": str(tmp_path),
           "KAIBOT_ENV_FILE": str(env_file), "KAIBOT_LOG_DIR": str(tmp_path / "logs"), "KAIBOT_DAILY_FETCH": "0",
           "KAIBOT_MIGRATIONS_WEEKDAY": str(today.isoweekday()), "PSQL_ARGV": str(tmp_path / "argv"), "TZ": "UTC"}
    return repo, env


def _daily(repo: Path, env: dict[str, str]) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", "scripts/service_run.sh", "daily"], cwd=repo, env=env, capture_output=True,
                          text=True, timeout=120)


def test_a_full_history_passes_and_the_service_name_is_all_psql_gets(tmp_path):
    repo, env = _repo(tmp_path, ROWS)
    env["KAIBOT_MIGRATIONS_PGSERVICE"] = "kaibot-prod"
    r = _daily(repo, env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "daily job finished" in r.stdout
    assert "migration record: 0 differences" in (repo / "logs" / "migration_record.log").read_text()
    assert (tmp_path / "argv").read_text().splitlines()[0] == "service=kaibot-prod"


def test_a_history_that_stops_early_fails_the_daily_job(tmp_path):
    repo, env = _repo(tmp_path, ROWS[:47])  # production as the third audit found it
    env["KAIBOT_MIGRATIONS_PGSERVICE"] = "kaibot-prod"
    r = _daily(repo, env)
    assert r.returncode == 1 and "daily job FAILED: migration_record" in r.stdout
    log = (repo / "logs" / "migration_record.log").read_text()
    assert "history: 0048 has no row" in log and "migration record: 16 differences" in log


def test_no_service_set_up_fails_the_weekly_day_and_says_how(tmp_path):
    repo, env = _repo(tmp_path, ROWS)
    r = _daily(repo, env)
    assert r.returncode == 1 and "migration record check not set up (KAIBOT_MIGRATIONS_PGSERVICE" in r.stdout


def test_the_service_name_can_come_from_the_env_file(tmp_path):
    repo, env = _repo(tmp_path, ROWS)
    Path(env["KAIBOT_ENV_FILE"]).write_text("KAIBOT_MIGRATIONS_PGSERVICE=kaibot-prod\n")
    assert _daily(repo, env).returncode == 0


def test_other_days_do_not_run_it(tmp_path):
    repo, env = _repo(tmp_path, ROWS[:47])
    env["KAIBOT_MIGRATIONS_WEEKDAY"] = "8"  # no such day
    r = _daily(repo, env)
    assert r.returncode == 0 and not (repo / "logs" / "migration_record.log").exists()
