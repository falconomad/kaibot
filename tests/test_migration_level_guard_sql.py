"""Audit 6 B6-3 (#1519): an applied migration file refuses to run again over a database that already has a later one.

Before: 30 functions are defined in more than one file, and re-running an older file (a "repair" from the apply
table, a restore topped up with a file) silently put back the older body: re-running 0057 removed the watchdog and
database-size alarms from the dead-man, 0074 put back the `kb_notify_claim` the API refuses, 0011 put back a
`config_check` without the exclusion cap. No statement failed and the history table did not change.

Now every file starts (inside its own transaction when it has one) with a guard that reads `kb_schema_level()`
(0066/0069) and raises when the level is above the file's number. A fresh database (no history table: the level is
null, or the function does not exist yet) applies every file as before, so the scratch build is unchanged.

The file checks need nothing; the SQL checks need KAIBOT_TEST_PG (CI and KAIBOT_TEST_PG_AUTO=1 build it)."""

from __future__ import annotations

import os
import re
import shlex
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS = ROOT / "migrations"
PG = os.environ.get("KAIBOT_TEST_PG")
FILES = sorted(MIGRATIONS.glob("[0-9][0-9][0-9][0-9]_*.sql"))
GUARD = re.compile(r"do \$kb_level\$\ndeclare lvl integer;\nbegin\n"
                   r"  if to_regprocedure\('public\.kb_schema_level\(\)'\) is not null then\n"
                   r"    execute 'select public\.kb_schema_level\(\)' into lvl;\n"
                   r"    if lvl > (\d+) then\n"
                   r"      raise exception '(\d{4}) is older than this database \(schema level %\): "
                   r"an applied migration is never run again \(#1519\)', lvl;\n"
                   r"    end if;\n  end if;\nend\n\$kb_level\$;\n")


def _statements_before(text: str, pos: int) -> list[str]:
    """The SQL lines before `pos` that are not comments or blank."""
    return [ln.strip() for ln in text[:pos].splitlines() if ln.strip() and not ln.lstrip().startswith("--")]


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name[:4])
def test_b6_3_every_migration_starts_with_its_own_level_guard(path):
    text = path.read_text()
    m = GUARD.search(text)
    assert m, (f"{path.name} has no schema-level guard (#1519): copy the `do $kb_level$` block of any other migration "
               "to the top of the file (inside its `begin;` when it has one) and put this file's number in it")
    num = int(path.name[:4])
    assert int(m[1]) == num and m[2] == path.name[:4], f"{path.name}: the guard names another number"
    before = _statements_before(text, m.start())
    assert before in ([], ["begin;"]), f"{path.name}: the guard must be the first statement, found {before[:2]}"


def test_b6_3_the_record_no_longer_says_steps_can_be_run_again():
    text = (ROOT / "docs" / "ops" / "migrations_pending.md").read_text()
    assert "Each step is idempotent" not in text
    assert "never run again" in text


# ------------------------------------------------------------------ against a scratch Postgres

def _psql(db: str, sql: str, check: bool = True) -> subprocess.CompletedProcess:
    args = ["psql", *shlex.split(PG or ""), "-d", db, "-X", "-q", "-At", "-v", "ON_ERROR_STOP=1"]
    r = subprocess.run(args, input=sql, capture_output=True, text=True, timeout=300)
    if check:
        assert r.returncode == 0, r.stderr[-2000:]
    return r


@pytest.fixture
def db():
    if not PG:
        pytest.skip("set KAIBOT_TEST_PG to a scratch Postgres")
    name = f"kb_level_guard_{os.getpid()}"
    _psql("postgres", f"drop database if exists {name};")
    _psql("postgres", f"create database {name} template kb_all;")
    try:
        yield name
    finally:
        _psql("postgres", f"drop database if exists {name};")


def _history(db: str, top: int) -> None:
    """Production's history as Supabase keeps it: one row per migration up to `top`."""
    rows = ", ".join(f"('2026121{n % 10}{n:06d}', '{n:04d}_m')" for n in range(1, top + 1))
    _psql(db, "create schema if not exists supabase_migrations; create table if not exists "
              "supabase_migrations.schema_migrations (version text primary key, name text); "
              f"insert into supabase_migrations.schema_migrations values {rows};")


def _apply(db: str, name: str) -> subprocess.CompletedProcess:
    path = next(MIGRATIONS.glob(f"{name}_*.sql"))
    text = re.sub(r"^\s*create extension if not exists pg_(cron|net)\s*;\s*$", "", path.read_text(), flags=re.I | re.M)
    return _psql(db, text, check=False)


def _src(db: str, fn: str) -> str:
    return _psql(db, f"select string_agg(prosrc, '') from pg_proc where proname = '{fn}';").stdout


def test_b6_3_rerunning_0057_over_a_newer_database_refuses_and_changes_nothing(db):
    top = int(FILES[-1].name[:4])
    _history(db, top)
    tick, watch = _src(db, "deadman_tick"), _src(db, "deadman_watch")
    assert "watchdog_liveness" in tick and "db_size" in watch
    r = _apply(db, "0057")
    assert r.returncode != 0 and "0057 is older than this database" in r.stderr
    assert f"schema level {top}" in r.stderr
    assert _src(db, "deadman_tick") == tick and _src(db, "deadman_watch") == watch


@pytest.mark.parametrize("name, fn, needle", [("0074", "kb_notify_claim", "where true"),
                                              ("0051", "deadman_tick", "engine_liveness"),
                                              ("0011", "kb_apply_config", "config_custom_check")])
def test_b6_3_the_audits_other_reruns_refuse_too(db, name, fn, needle):
    _history(db, int(FILES[-1].name[:4]))
    before = _src(db, fn)
    assert needle in before
    r = _apply(db, name)
    assert r.returncode != 0 and f"{name} is older than this database" in r.stderr
    assert _src(db, fn) == before


def test_b6_3_a_file_at_or_above_the_level_still_applies(db):
    """The newest file over a database at its own level (the history row can be written before the file's text
    runs) and a file applied out of order below a gap both go through, as before."""
    top = FILES[-1].name[:4]
    _history(db, int(top))
    r = _apply(db, top)
    # the level guard lets it through; a file with its own run-once check (0094's "not 0080's body") may still
    # refuse a second run over itself, which is that file's own check, not the level guard's
    assert "is older than this database" not in r.stderr, r.stderr
    assert r.returncode == 0 or "already" in r.stderr, r.stderr
    _psql(db, "delete from supabase_migrations.schema_migrations where name = '0075_m';")  # a gap at 0075
    assert _psql(db, "select public.kb_schema_level();").stdout.strip() == "74"
    assert _apply(db, "0075").returncode == 0


def test_b6_3_without_a_history_table_every_file_applies(db):
    """The scratch build itself (kb_all) applied every file with the guard in place; one more time here."""
    assert _psql(db, "select coalesce(public.kb_schema_level()::text, 'null');").stdout.strip() == "null"
    assert _apply(db, "0057").returncode == 0
