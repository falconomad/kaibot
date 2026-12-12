"""Migration 0066 (#1145, final platforms audit G1): `public.kb_schema_level()` answers the highest migration number
in Supabase's history table, read-only, for anon (the auto-release job's publishable key) and service_role (the
engine's --check), not for authenticated. Throwaway local Postgres (KAIBOT_TEST_PG), never Supabase."""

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


def _psql(db: str, sql: str) -> str:
    args = ["psql", *shlex.split(PG or ""), "-d", db, "-X", "-q", "-At", "-v", "ON_ERROR_STOP=1"]
    r = subprocess.run(args, input=sql, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-2000:]
    return r.stdout.strip()


@pytest.fixture
def db():
    name = f"kb_schema_level_{os.getpid()}"
    _psql("postgres", f"drop database if exists {name}; create database {name};")
    try:
        _psql(name, """do $$ begin
          if not exists (select 1 from pg_roles where rolname = 'anon') then create role anon; end if;
          if not exists (select 1 from pg_roles where rolname = 'authenticated') then create role authenticated; end if;
          if not exists (select 1 from pg_roles where rolname = 'service_role') then create role service_role; end if;
        end $$; grant usage on schema public to anon, authenticated, service_role;""")
        _psql(name, M66.read_text())
        yield name
    finally:
        _psql("postgres", f"drop database if exists {name};")


def test_no_history_table_is_unknown(db):
    assert _psql(db, "select coalesce(public.kb_schema_level()::text, 'null');") == "null"


def test_the_highest_numbered_row_counts_in_both_forms(db):
    _psql(db, """create schema supabase_migrations;
      create table supabase_migrations.schema_migrations (version text primary key, name text);
      revoke all on schema supabase_migrations from public;""")
    assert _psql(db, "select coalesce(public.kb_schema_level()::text, 'null');") == "null"
    _psql(db, """insert into supabase_migrations.schema_migrations values
      ('20261101000000', 'init_schema'), ('0040', 'accept_unbooked'), ('20261205202705', '0063_upcoming_x'),
      ('20261205171702', '0061_mfa_aal2_owner_helper');""")
    assert _psql(db, "select public.kb_schema_level();") == "63"
    _psql(db, "insert into supabase_migrations.schema_migrations values ('0066', 'schema_level');")
    assert _psql(db, "select public.kb_schema_level();") == "66"
    # the API roles reach it through the definer function only
    assert _psql(db, "set role anon; select public.kb_schema_level();") == "66"
    assert _psql(db, "set role service_role; select public.kb_schema_level();") == "66"


def test_rights(db):
    q = "select has_function_privilege('{}', 'public.kb_schema_level()', 'execute');"
    assert [_psql(db, q.format(r)) for r in ("anon", "service_role", "authenticated")] == ["t", "t", "f"]
    assert _psql(db, "select prosecdef and provolatile = 's' from pg_proc where proname = 'kb_schema_level';") == "t"
