"""Migration 0069 (#1253, audit 4 O-4): `public.kb_schema_level()` answers the highest number N with a history row
for every number from 0022 to N, so a missing migration cannot hide behind a later one (production on 12 Dec 2026:
0060 and 0065 missing, 0066 answered 66). Throwaway local Postgres (KAIBOT_TEST_PG), never Supabase."""

from __future__ import annotations

import os
import shlex
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PG = os.environ.get("KAIBOT_TEST_PG")
pytestmark = pytest.mark.skipif(not PG, reason="set KAIBOT_TEST_PG to a scratch Postgres")
M66 = ROOT / "migrations" / "0066_schema_level.sql"
M69 = ROOT / "migrations" / "0069_schema_level_no_gap.sql"


def _psql(db: str, sql: str) -> str:
    args = ["psql", *shlex.split(PG or ""), "-d", db, "-X", "-q", "-At", "-v", "ON_ERROR_STOP=1"]
    r = subprocess.run(args, input=sql, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-2000:]
    return r.stdout.strip()


@pytest.fixture
def db():
    name = f"kb_schema_nogap_{os.getpid()}"
    _psql("postgres", f"drop database if exists {name}; create database {name};")
    try:
        _psql(name, """do $$ begin
          if not exists (select 1 from pg_roles where rolname = 'anon') then create role anon; end if;
          if not exists (select 1 from pg_roles where rolname = 'authenticated') then create role authenticated; end if;
          if not exists (select 1 from pg_roles where rolname = 'service_role') then create role service_role; end if;
        end $$; grant usage on schema public to anon, authenticated, service_role;""")
        _psql(name, M66.read_text())
        _psql(name, M69.read_text())
        yield name
    finally:
        _psql("postgres", f"drop database if exists {name};")


def _level(db: str) -> str:
    return _psql(db, "select coalesce(public.kb_schema_level()::text, 'null');")


def _history(db: str) -> None:
    _psql(db, """create schema supabase_migrations;
      create table supabase_migrations.schema_migrations (version text primary key, name text);""")


def _rows(db: str, numbers) -> None:
    values = ", ".join(f"('2026{n:010d}', '{n:04d}_m')" for n in numbers)
    _psql(db, f"insert into supabase_migrations.schema_migrations values {values};")


def test_unknown_without_the_table_or_a_numbered_row(db):
    assert _level(db) == "null"
    _history(db)
    assert _level(db) == "null"
    _psql(db, "insert into supabase_migrations.schema_migrations values ('20261101000000', 'kaibot_v2_init');")
    assert _level(db) == "null"


def test_production_of_12_dec_answers_59_not_66(db):
    """0001-0008 and 0014-0021 are unnumbered rows; 0060 and 0065 are missing."""
    _history(db)
    _psql(db, "insert into supabase_migrations.schema_migrations values ('20261101000000', 'kaibot_v2_init'),"
              " ('0040', 'accept_unbooked');")
    _rows(db, [*range(9, 14), *(n for n in range(22, 67) if n not in (40, 60, 65))])
    assert _level(db) == "59"
    _rows(db, [60])
    assert _level(db) == "64"
    _rows(db, [65])
    assert _level(db) == "66"
    _rows(db, [68])  # 0067 not applied yet: 0068 does not count
    assert _level(db) == "66"


def test_a_missing_0022_stops_at_21(db):
    _history(db)
    _rows(db, [9, 23, 24])
    assert _level(db) == "21"


def test_only_rows_below_0022_answer_their_highest(db):
    _history(db)
    _rows(db, [9, 12])
    assert _level(db) == "12"


def test_rights_stay_as_0066_set_them(db):
    q = "select has_function_privilege('{}', 'public.kb_schema_level()', 'execute');"
    assert [_psql(db, q.format(r)) for r in ("anon", "service_role", "authenticated")] == ["t", "t", "f"]
    assert _psql(db, "select prosecdef and provolatile = 's' from pg_proc where proname = 'kb_schema_level';") == "t"
    _history(db)
    _rows(db, range(22, 30))
    assert _psql(db, "set role anon; select public.kb_schema_level();") == "29"
