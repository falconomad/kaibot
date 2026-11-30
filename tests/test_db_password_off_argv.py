"""#842 (audit 3 O-13): the database password never goes on a command line.

A process list shows each command line, a connection string and its password included, to every process of the
same user while it runs (the research runner reads it on every tick). So no script or runbook may hand psql a
connection string; they name a libpq service whose password is in ~/.pgpass (docs/ops/secrets.md)."""

from __future__ import annotations

import os
import re
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SH = ROOT / "scripts" / "shadow_results.sh"
# psql given a URL or a variable that holds one, or a password option, as an argument
ARGV_SECRET = re.compile(r"""\bpsql\b[^|;&#]*?(["']?\$\{?(DATABASE_URL|PG_?URL)\b|postgres(ql)?://|password=)""", re.I)


def _pages() -> list[Path]:
    return [*(ROOT / "scripts").glob("*.sh"), *(ROOT / "scripts").glob("*.py"), *(ROOT / "docs").rglob("*.md"),
            *(ROOT / "ops").rglob("*.yaml")]


def test_no_script_or_runbook_puts_a_connection_string_on_psqls_command_line():
    bad = []
    for page in _pages():
        for i, line in enumerate(page.read_text(errors="replace").splitlines(), 1):
            if ARGV_SECRET.search(line) and "Not `psql" not in line and "Until #842" not in line:
                bad.append(f"{page.relative_to(ROOT)}:{i}: {line.strip()[:120]}")
    assert bad == [], "use PGSERVICE=<service> (docs/ops/secrets.md, 'The database password'):\n" + "\n".join(bad)


def _fake_psql(tmp_path: Path) -> dict[str, str]:
    bindir = tmp_path / "bin"
    bindir.mkdir()
    psql = bindir / "psql"
    psql.write_text(f"""#!/bin/sh
printf '%s\\n' "$@" > "{tmp_path}/argv"
env > "{tmp_path}/env"
echo ' q1 '
""")
    psql.chmod(psql.stat().st_mode | stat.S_IXUSR)
    return {"PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}", "HOME": str(tmp_path)}


def test_shadow_results_runs_psql_through_the_service_with_nothing_secret_in_argv(tmp_path):
    env = {**_fake_psql(tmp_path), "PGSERVICE": "kaibot-prod",
           "DATABASE_URL": "postgresql://postgres:s3cret-pw@db.example:5432/postgres", "PGPASSWORD": "s3cret-pw"}
    r = subprocess.run(["bash", str(SH)], env=env, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stdout + r.stderr
    argv = (tmp_path / "argv").read_text()
    assert "s3cret-pw" not in argv and "://" not in argv and "-f\nscripts/shadow_results.sql" in argv
    child_env = (tmp_path / "env").read_text()
    assert "PGSERVICE=kaibot-prod" in child_env
    assert "s3cret-pw" not in child_env  # DATABASE_URL and PGPASSWORD are dropped; ~/.pgpass holds the password
    assert "default_transaction_read_only=on" in child_env


def test_shadow_results_without_a_service_says_how_and_never_uses_database_url(tmp_path):
    env = {**_fake_psql(tmp_path), "DATABASE_URL": "postgresql://postgres:pw@db.example/postgres"}
    r = subprocess.run(["bash", str(SH)], env=env, capture_output=True, text=True, timeout=30)
    assert r.returncode == 2 and "Set PGSERVICE" in r.stdout and "DATABASE_URL is not used any more" in r.stdout
    assert not (tmp_path / "argv").exists()


@pytest.mark.parametrize("svc", ["postgresql://postgres:pw@h/db", "host=h password=pw", "a b"])
def test_shadow_results_refuses_a_connection_string_as_the_service(tmp_path, svc):
    r = subprocess.run(["bash", str(SH)], env={**_fake_psql(tmp_path), "PGSERVICE": svc}, capture_output=True,
                       text=True, timeout=30)
    assert r.returncode == 2 and "not a connection string" in r.stdout and not (tmp_path / "argv").exists()
