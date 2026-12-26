"""Audit 3 O-16 (#892): what an anonymous caller can run after every migration, with Supabase's default rights.

Supabase's `postgres` role has default privileges that grant EXECUTE on every new function in `public` to `anon`
and `authenticated` (`pg_default_acl`), and Postgres itself grants EXECUTE on a new function to PUBLIC. pg_net's
schema `net` is usable by `anon` and `authenticated`. So each migration has to revoke by hand, and one forgotten
revoke opens a function to the internet. The shared scratch database (tests/pg_scratch.py) has none of those
defaults, so it cannot see that. This file builds its own database on the same cluster with them (as live on
28 Nov 2026: `pg_default_acl`, and USAGE on `net` plus EXECUTE on `net.http_post` for both roles), applies every
migration in order, and asks the catalogue.

- After every migration, the only function `anon` can reach in `public` and `kaibot` is `public.kb_invite_check`
  (the ticket's done-when, apart from `net`), and `anon` reaches no table there.
- Since migration 0059 (#892): `net` is closed to `anon` and `authenticated`, and a function a later migration adds
  is executable by neither by default (nor by PUBLIC), while `service_role` keeps reaching new functions in
  `public` and `kaibot`.

Needs KAIBOT_TEST_PG (CI and KAIBOT_TEST_PG_AUTO=1 build it); skipped otherwise.
"""

from __future__ import annotations

import os
import shlex
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PG = os.environ.get("KAIBOT_TEST_PG")
pytestmark = pytest.mark.skipif(not PG, reason="set KAIBOT_TEST_PG to a scratch Postgres")

# Supabase's defaults that matter here (supabase/postgres's init scripts; pg_net's grants as live)
SUPABASE_DEFAULTS = """
grant usage on schema public to anon, authenticated, service_role;
alter default privileges for role postgres in schema public grant all on tables to anon, authenticated, service_role;
alter default privileges for role postgres in schema public grant all on sequences to anon, authenticated, service_role;
alter default privileges for role postgres in schema public grant execute on functions to anon, authenticated,
  service_role;
grant usage on schema net to anon, authenticated;
grant execute on all functions in schema net to anon, authenticated;
"""

REACHABLE = """
select n.nspname || '.' || p.proname
  from pg_proc p join pg_namespace n on n.oid = p.pronamespace
 where n.nspname = any(string_to_array(:'schemas', ','))
   and has_schema_privilege(:'who', n.oid, 'usage')
   and has_function_privilege(:'who', p.oid, 'execute')
 order by 1;
"""


def _psql(db: str, sql: str, **vars_: str) -> str:
    args = ["psql", *shlex.split(PG or ""), "-d", db, "-X", "-q", "-At", "-v", "ON_ERROR_STOP=1"]
    for k, v in vars_.items():
        args += ["-v", f"{k}={v}"]
    r = subprocess.run(args, input=sql, capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stderr[-2000:]
    return r.stdout.strip()


@pytest.fixture(scope="module")
def db():
    from pg_scratch import EXTENSION, STUBS

    name = f"kb_rights_{os.getpid()}"
    _psql("postgres", f"drop database if exists {name}; create database {name};")
    try:
        _psql(name, STUBS)
        _psql(name, SUPABASE_DEFAULTS)
        for path in sorted((ROOT / "migrations").glob("[0-9][0-9][0-9][0-9]_*.sql")):
            _psql(name, EXTENSION.sub("", path.read_text()))
        yield name
    finally:
        _psql("postgres", f"drop database if exists {name};")


def reachable(db: str, who: str, schemas: str) -> list[str]:
    out = _psql(db, REACHABLE, who=who, schemas=schemas)
    return out.splitlines() if out else []


def test_anon_can_run_only_the_invite_check_in_public_and_kaibot(db):
    # and, since 0057 (#852), the outside heartbeat watcher's narrow read: it answers one liveness verdict, and only
    # for a monitor key whose sha256 is registered (tests/test_alarms_off_the_mac_sql.py)
    # and, since 0066 (#1145), the release gate's schema level: one integer, the highest applied migration number
    # and, since 0123, the agreement texts, for the holder of an open invite code, and the published
    # legal notice for the sign-in page (tests/test_agreements_sql.py)
    assert reachable(db, "anon", "public,kaibot") == ["public.kb_agreement_for_invite", "public.kb_invite_check",
                                                      "public.kb_legal", "public.kb_monitor_engine",
                                                      "public.kb_schema_level"]


def test_anon_reaches_no_table_or_view_in_public_or_kaibot(db):
    rows = _psql(db, """select c.oid::regclass::text from pg_class c join pg_namespace n on n.oid = c.relnamespace
       where n.nspname in ('public', 'kaibot') and c.relkind in ('r', 'v', 'm', 'p', 'f')
         and has_schema_privilege('anon', n.oid, 'usage')
         and (has_table_privilege('anon', c.oid, 'select') or has_table_privilege('anon', c.oid, 'insert')
              or has_table_privilege('anon', c.oid, 'update') or has_table_privilege('anon', c.oid, 'delete'))
       order by 1;""")
    assert rows == ""


def test_anon_and_authenticated_have_no_usage_on_kaibot_vault_or_cron(db):
    out = _psql(db, """select r || ':' || s from unnest(array['anon', 'authenticated']) r,
                       unnest(array['kaibot', 'vault', 'cron']) s where has_schema_privilege(r, s, 'usage');""")
    assert out == ""


def test_authenticated_runs_only_kb_functions_in_public(db):
    """The RPC surface: every function `authenticated` can run in public is a kb_* one (each starts with an owner,
    helper or invite check; second and third audits)."""
    names = reachable(db, "authenticated", "public")
    assert names and all(n.startswith("public.kb_") for n in names), [n for n in names if "kb_" not in n]


def test_net_is_closed_to_anon_and_authenticated(db):
    """Here `postgres` owns the stand-in `net`, so 0059's revoke takes. In production `net` is `supabase_admin`'s and
    0059 changed nothing (30 Nov 2026): the plan to close it is docs/ops/pg_net_close.md, and the next check is the
    guard that holds until then."""
    assert reachable(db, "anon", "net") == [] and reachable(db, "authenticated", "net") == []


def test_nothing_anon_or_authenticated_runs_calls_net(db):
    """docs/ops/pg_net_close.md: while production's `net` stays open to the API roles, they must not reach pg_net
    through a function they may run. No function anon or authenticated can execute in public or kaibot names
    `net.`, and every function that does is a postgres-owned security definer closed to both (the dead-man's)."""
    rows = _psql(db, r"""select p.oid::regprocedure::text || '|' || p.proowner::regrole::text || '|' || p.prosecdef
                           || '|' || (has_function_privilege('anon', p.oid, 'execute')
                                      or has_function_privilege('authenticated', p.oid, 'execute'))
                          from pg_proc p join pg_namespace n on n.oid = p.pronamespace
                         where n.nspname in ('public', 'kaibot') and p.prosrc ~* '\mnet\.http_'
                         order by 1;""").splitlines()
    callers = [r.split("|") for r in rows]
    assert {c[0].split("(")[0] for c in callers} >= {"kaibot.deadman_check", "kaibot.deadman_ping"}
    assert all(owner == "postgres" and definer == "true" and api == "false" for _, owner, definer, api in callers), \
        callers


def test_a_function_added_later_is_not_open_to_anon_by_default(db):
    """The default-rights test: a migration that forgets its revoke must not open a function to the internet."""
    _psql(db, "create or replace function public.kb_rights_probe() returns int language sql as $$ select 1 $$;")
    try:
        assert "public.kb_rights_probe" not in reachable(db, "anon", "public")
        assert "public.kb_rights_probe" not in reachable(db, "authenticated", "public")
    finally:
        _psql(db, "drop function public.kb_rights_probe();")


def test_service_role_still_reaches_a_function_added_later(db):
    """0059 closes new functions to PUBLIC; the engine's key keeps them in public and kaibot (it got them through
    PUBLIC before)."""
    _psql(db, "create or replace function public.kb_rights_probe2() returns int language sql as $$ select 1 $$;"
              "create or replace function kaibot.rights_probe3() returns int language sql as $$ select 1 $$;")
    try:
        assert _psql(db, "select has_function_privilege('service_role', 'public.kb_rights_probe2()', 'execute'), "
                         "has_function_privilege('service_role', 'kaibot.rights_probe3()', 'execute'), "
                         "has_function_privilege('anon', 'kaibot.rights_probe3()', 'execute');") == "t|t|f"
    finally:
        _psql(db, "drop function public.kb_rights_probe2(); drop function kaibot.rights_probe3();")
