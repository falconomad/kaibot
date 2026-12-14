"""Migration 0075 (#1258, audit 4 O-9): kaibot.change_log, the append-only change record of production.

The file checks run everywhere. The SQL checks need the scratch Postgres of tests/pg_scratch.py (KAIBOT_TEST_PG; CI
and KAIBOT_TEST_PG_AUTO=1 build one; skipped otherwise). Each SQL test runs in one transaction and rolls it back."""

# ruff: noqa: E501
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from test_tape_multiday_fills_sql import OWNER, PG, owner, psql  # noqa: F401  (owner: the autouse seed)

ROOT = Path(__file__).resolve().parents[1]
M75 = ROOT / "migrations" / "0075_change_log.sql"
needs_pg = pytest.mark.skipif(not PG, reason="set KAIBOT_TEST_PG to a scratch Postgres with migration 0075 applied")
OTHER_ID = "00000000-0000-0000-0000-0000000000a7"


def _code() -> str:
    return "\n".join(ln for ln in M75.read_text().splitlines() if not ln.lstrip().startswith("--")).lower()


def test_0075_is_additive():
    s = _code()
    assert not re.search(r"\b(drop table|drop function|truncate kaibot|alter function|delete from|update kaibot)\b", s)
    assert re.findall(r"create table if not exists (\w+\.\w+)", s) == ["kaibot.change_log"]
    # every drop is a `drop trigger if exists` of this file's own triggers
    assert set(re.findall(r"drop trigger if exists (\w+)", s)) == {
        "change_log_append_only", "change_log_no_truncate", "kaibot_change_log_code_new", "kaibot_change_log_code"}
    assert not any(re.match(r"^--\s*(NOT )?APPLIED\b", ln) for ln in M75.read_text().splitlines())


def test_0075_gives_no_api_role_a_write_path():
    s = _code()
    assert "revoke all on table kaibot.change_log from public, anon, authenticated, service_role;" in s
    for fn in ("kaibot.change_log_add(text, text, text, jsonb)", "kaibot.change_log_on_migration()",
               "kaibot.change_log_on_code()", "kaibot.change_log_on_account()", "kaibot.change_log_attach()",
               "kaibot.change_log_actor()"):
        assert f"revoke all on function {fn} from public, anon, authenticated, service_role;" in s, fn
    assert re.findall(r"grant (\w+) on (?:function )?([\w.]+)", s) == [("execute", "public.kb_change_log")]
    assert " to anon" not in s
    assert "if not kaibot.is_owner() then raise exception 'not authorised'" in s


def test_every_trigger_function_swallows_its_own_errors():
    """A change record must never stop a heartbeat, a sign-up or a migration."""
    s = _code()
    for fn in ("change_log_on_migration", "change_log_on_code", "change_log_on_account"):
        body = s[s.index(f"create or replace function kaibot.{fn}()"):]
        body = body[:body.index("end $$;")]
        assert "exception when others then\n  raise warning" in body, fn
        assert "security definer set search_path = ''" in body, fn


def test_the_account_row_names_the_id_never_the_email():
    s = _code()
    body = s[s.index("create or replace function kaibot.change_log_on_account()"):]
    assert "email" not in body[:body.index("end $$;")]


@needs_pg
def test_rows_from_the_heartbeat_once_per_code_change():
    out = psql("""begin;
      select kaibot.change_log_add('code', 'a known start', null, '{"code_sha": "baseline"}');
      insert into kaibot.heartbeat (process, ts, detail) values
        ('engine', now(), '{"code_sha": "rel-20261211-1@66ace2fe", "host": "mac"}')
        on conflict (process) do update set ts = excluded.ts, detail = excluded.detail;
      update kaibot.heartbeat set detail = '{"code_sha": "rel-20261211-1@66ace2fe", "status": "ok"}' where process = 'engine';
      update kaibot.heartbeat set detail = '{"status": "starting"}' where process = 'engine';
      update kaibot.heartbeat set detail = '{"code_sha": "rel-20261211-1@66ace2fe"}' where process = 'engine';
      update kaibot.heartbeat set detail = '{"code_sha": "rel-20261214-1@0123abcd"}' where process = 'engine';
      update kaibot.heartbeat set detail = '{"code_sha": "0123abcd99"}' where process = 'engine';
      insert into kaibot.heartbeat (process, ts, detail) values ('watchdog', now(), '{"code_sha": "abc1234"}')
        on conflict (process) do update set detail = excluded.detail;
      select coalesce(jsonb_agg(jsonb_build_object('what', what, 'link', link) order by id), '[]')::text
        from kaibot.change_log where kind = 'code' and what <> 'a known start' and at >= transaction_timestamp();
      rollback;""")
    rows = json.loads(out.splitlines()[-1])
    assert [r["what"] for r in rows] == [
        "engine runs rel-20261211-1@66ace2fe (was baseline)",  # a beat without code_sha and the same code again: no row
        "engine runs rel-20261214-1@0123abcd (was rel-20261211-1@66ace2fe)",
        "engine runs 0123abcd99 (was rel-20261214-1@0123abcd)",  # a hand start; the watchdog's beat writes nothing
    ]
    assert [r["link"] for r in rows] == ["https://github.com/falconomad/kaibot/tree/rel-20261211-1",
                                         "https://github.com/falconomad/kaibot/tree/rel-20261214-1",
                                         "https://github.com/falconomad/kaibot/commit/0123abcd99"]


@needs_pg
def test_accounts_notes_and_the_owner_read():
    out = psql(f"""begin;
      insert into auth.users (id) values ('{OTHER_ID}');
      delete from auth.users where id = '{OTHER_ID}';
      set local kaibot.actor = 'product';
      select kaibot.change_log_add('note', 'migration 0075 applied with psql', 'https://github.com/falconomad/kaibot/issues/1258');
      set local test.uid = '{OWNER}'; set local role authenticated;
      select public.kb_change_log(3)::text;
      rollback;""")
    rows = json.loads(out.splitlines()[-1])
    assert [r["what"] for r in rows] == ["migration 0075 applied with psql", f"account deleted {OTHER_ID}",
                                         f"account created {OTHER_ID}"]
    assert rows[0]["actor"] == "product" and rows[0]["kind"] == "note"
    assert rows[1]["kind"] == rows[2]["kind"] == "account"


@needs_pg
@pytest.mark.parametrize("stmt", [
    "update kaibot.change_log set what = 'x'",
    "delete from kaibot.change_log",
    "truncate kaibot.change_log",
])
def test_append_only_even_for_postgres(stmt):
    with pytest.raises(AssertionError, match="append-only"):
        psql(f"""begin;
          select kaibot.change_log_add('note', 'a row to change');
          {stmt};
          rollback;""")


@needs_pg
@pytest.mark.parametrize("role", ["anon", "authenticated", "service_role"])
def test_no_api_role_writes_or_reads_the_table(role):
    out = psql(f"""select has_table_privilege('{role}', 'kaibot.change_log', 'insert'),
                          has_table_privilege('{role}', 'kaibot.change_log', 'select'),
                          has_function_privilege('{role}', 'kaibot.change_log_add(text, text, text, jsonb)', 'execute'),
                          has_function_privilege('{role}', 'public.kb_change_log(integer)', 'execute');""")
    assert out == ("f|f|f|t" if role == "authenticated" else "f|f|f|f")


@needs_pg
def test_kb_change_log_is_owner_only():
    with pytest.raises(AssertionError, match="not authorised"):
        psql("""begin; set local test.uid = '00000000-0000-0000-0000-000000000002'; set local role authenticated;
                select public.kb_change_log(); rollback;""")


@needs_pg
def test_migrations_are_recorded_once_the_history_table_exists():
    out = psql("""begin;
      create schema if not exists supabase_migrations;
      create table if not exists supabase_migrations.schema_migrations (version text primary key, statements text[], name text);
      select kaibot.change_log_attach();
      select kaibot.change_log_attach();
      insert into supabase_migrations.schema_migrations (version, name) values ('20261214220000', '0075_change_log');
      select what from kaibot.change_log where kind = 'migration' order by id desc limit 1;
      rollback;""").splitlines()
    assert out[-3:] == ["attached", "already attached", "migration 0075_change_log applied"]


@needs_pg
def test_a_broken_record_never_stops_the_heartbeat():
    """The record refuses every insert (a trigger made inside the transaction): the beat is still written."""
    out = psql("""begin;
      create function pg_temp.refuse() returns trigger language plpgsql as $f$ begin raise exception 'boom'; end $f$;
      create trigger refuse_all before insert on kaibot.change_log for each row execute function pg_temp.refuse();
      insert into kaibot.heartbeat (process, ts, detail) values ('engine', now(), '{"code_sha": "deadbeef99"}')
        on conflict (process) do update set ts = excluded.ts, detail = excluded.detail;
      select detail->>'code_sha' from kaibot.heartbeat where process = 'engine';
      rollback;""")
    assert out.splitlines()[-1] == "deadbeef99"
