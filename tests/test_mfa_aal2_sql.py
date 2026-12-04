"""Migration 0061 (#998, follow-up to #997 / #892): the database asks for the second factor on the owner's and the
helpers' paths. An account with a verified TOTP factor must come with an `aal2` token; an account without one (a
helper, or the owner before enrolling) works as before; the engine's `service_role` is not touched at all.

In the SQL checks the token's claims are `request.jwt.claims`, as PostgREST and Realtime set them, and the factors
are rows of `auth.mfa_factors` (tests/pg_scratch.py stands in for both). The file checks run everywhere; the SQL
checks need the scratch Postgres of tests/pg_scratch.py (KAIBOT_TEST_PG)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from test_helper_role_sql import HELPER, OTHER, OWNER, needs_pg, psql, refused

ROOT = Path(__file__).resolve().parents[1]
M61 = ROOT / "migrations" / "0061_mfa_aal2_owner_helper.sql"
GATES = ("kaibot.is_owner", "kaibot.is_helper", "kaibot.owner_run", "kaibot.mfa_ok", "kaibot.can_invite",
         "kb_price_stream_reader", "kb_price_stream_sender")


def _sql() -> str:
    return "\n".join(ln for ln in M61.read_text().splitlines() if not ln.lstrip().startswith("--")).lower()


def _body(s: str, fn: str) -> str:
    start = s.index(f"create or replace function {fn}(")
    return s[start:s.index("$$;", s.index("$$", start) + 2)]


def claims(aal: str | None = None, role: str = "authenticated") -> str:
    c = {"role": role} | ({"aal": aal} if aal else {})
    return f"set request.jwt.claims = '{json.dumps(c)}';\n"


# ---------------------------------------------------------------- the file


def test_0061_puts_mfa_ok_in_the_three_gates_and_drops_nothing():
    s = _sql()
    assert not re.search(r"\b(drop|truncate|delete from|alter table|disable)\b", s)
    ok = _body(s, "kaibot.mfa_ok")
    assert "security definer set search_path = ''" in ok
    assert "coalesce((select auth.jwt()) ->> 'aal', 'aal1') = 'aal2'" in ok
    assert "from auth.mfa_factors f" in ok and "f.status = 'verified'" in ok and "(select auth.uid())" in ok
    for fn in ("kaibot.is_owner", "kaibot.is_helper", "kaibot.owner_run"):
        assert "kaibot.mfa_ok()" in _body(s, fn), fn
        assert f"revoke all on function {fn}(" in s, fn
    # is_owner and is_helper keep their old tests, word for word
    owner = _body(s, "kaibot.is_owner")
    assert "select exists (select 1 from kaibot.owner where user_id = (select auth.uid()))" in owner
    helper = _body(s, "kaibot.is_helper")
    assert "exists (select 1 from kaibot.helper h where h.user_id = (select auth.uid()))" in helper
    assert "not exists (select 1 from kaibot.owner o where o.user_id = (select auth.uid()))" in helper
    assert "revoke all on function kaibot.mfa_ok() from public, anon, authenticated;" in s
    assert "revoke all on function public.kb_mfa_ok() from public, anon;" in s
    assert re.findall(r"grant execute on function ([\w.]+)\(\) to (\w+);", s) == [("public.kb_mfa_ok", "authenticated")]
    assert "as restrictive for all to authenticated" in s and "service_role" not in s


def test_0061_header_claims_no_status():
    head = [ln for ln in M61.read_text().splitlines() if ln.startswith("--")]
    assert not any(re.match(r"^--\s*(NOT )?APPLIED\b", ln) for ln in head)


# ---------------------------------------------------------------- the database


@pytest.fixture
def factors():
    """The owner, a helper and another member; no factor yet. Each test adds the factors it needs."""
    psql(f"""insert into auth.users (id) values ('{OWNER}'), ('{HELPER}'), ('{OTHER}') on conflict do nothing;
      insert into kaibot.owner (user_id) values ('{OWNER}') on conflict do nothing;
      insert into kaibot.helper (user_id, name) values ('{HELPER}', 'mac helpers') on conflict do nothing;
      delete from auth.mfa_factors; delete from realtime.messages;""", role=None)
    yield
    psql("delete from auth.mfa_factors; delete from realtime.messages;", role=None)


def factor(uid: str, status: str = "verified") -> None:
    psql(f"insert into auth.mfa_factors (user_id, status) values ('{uid}', '{status}');", role=None)


def owner_check(aal: str | None, uid: str = OWNER) -> str:
    return psql(claims(aal) + "select public.kb_price_stream_reader();", uid=uid)


@needs_pg
def test_without_a_verified_factor_nothing_changes(factors):
    """The owner before enrolling, and with an unfinished enrolment: aal1 is enough, as before."""
    assert owner_check(None) == owner_check("aal1") == owner_check("aal2") == "t"
    factor(OWNER, "unverified")
    assert owner_check("aal1") == "t"
    refused(claims("aal1") + "select public.kb_get_config(-1);", "no such run", uid=OWNER)
    assert psql(claims("aal1") + "select public.kb_mfa_ok();", uid=OWNER) == "t"
    for uid in (OTHER, ""):  # still nobody else
        assert owner_check("aal2", uid) == "f"


@needs_pg
def test_the_owner_with_a_verified_factor_needs_aal2(factors):
    factor(OWNER)
    assert owner_check(None) == owner_check("aal1") == "f"
    assert owner_check("aal2") == "t"
    assert psql(claims("aal1") + "select public.kb_mfa_ok();", uid=OWNER) == "f"
    # owner_run (every config RPC goes through it): refused before the run is even looked up
    refused(claims("aal1") + "select public.kb_get_config(-1);", "not authorised", uid=OWNER)
    refused(claims("aal2") + "select public.kb_get_config(-1);", "no such run", uid=OWNER)
    # an RPC gated on is_owner directly, and can_invite (built on is_owner)
    refused(claims("aal1") + "select public.kb_command('pause', null, '{}');", "not authorised", uid=OWNER)
    me = "select kaibot.can_invite();"
    assert psql(claims("aal1") + me, uid=OWNER, role=None) == "f"
    assert psql(claims("aal2") + me, uid=OWNER, role=None) == "t"
    # another account's factor does not concern the owner, and the owner's does not concern anyone else
    psql("delete from auth.mfa_factors;", role=None)
    factor(OTHER)
    assert owner_check("aal1") == "t"


@needs_pg
def test_the_helper_works_without_a_factor_and_needs_aal2_with_one(factors):
    who = "select public.kb_helper_whoami();"
    assert json.loads(psql(claims("aal1") + who, uid=HELPER)) == {"helper": True}
    factor(HELPER)
    assert json.loads(psql(claims("aal1") + who, uid=HELPER)) == {"helper": False}
    refused(claims("aal1") + "select public.kb_helper_heartbeat('price_stream', '{}');", "not authorised",
            uid=HELPER)
    assert json.loads(psql(claims("aal2") + who, uid=HELPER)) == {"helper": True}


@needs_pg
def test_the_price_channel_needs_aal2_for_an_enrolled_account(factors):
    """realtime.messages is the one table the dashboard reads directly: 0032's and 0038's policies (through
    is_owner / is_helper) and the new restrictive one both apply."""
    send = claims("{aal}") + ("insert into realtime.messages (topic, extension, event, payload) values "
                              "('kb:prices', 'broadcast', 'prices', '{}');")
    psql(send.replace("{aal}", "aal1"), uid=HELPER, topic="kb:prices")  # no factor: as before
    probe = "select count(*) from realtime.messages where topic = realtime.topic();"
    assert psql(claims("aal1") + probe, uid=OWNER, topic="kb:prices") == "1"
    factor(OWNER)
    factor(HELPER)
    assert psql(claims("aal1") + probe, uid=OWNER, topic="kb:prices") == "0"
    assert psql(claims("aal2") + probe, uid=OWNER, topic="kb:prices") == "1"
    refused(send.replace("{aal}", "aal1"), "row-level security", uid=HELPER, topic="kb:prices")
    psql(send.replace("{aal}", "aal2"), uid=HELPER, topic="kb:prices")
    assert psql("select count(*) from realtime.messages;", role=None) == "2"


@needs_pg
def test_the_restrictive_policy_is_on_the_tables_authenticated_can_reach():
    rows = psql("select schemaname || '.' || tablename || ':' || permissive || ':' || array_to_string(roles, ',') "
                "|| ':' || cmd from pg_policies where policyname = 'kb mfa required' order by 1;", role=None)
    assert rows.splitlines() == ["realtime.messages:RESTRICTIVE:authenticated:ALL"]
    # every table authenticated can touch in these schemas has RLS on and the policy (none is missed)
    missed = psql("""select n.nspname || '.' || c.relname from pg_class c join pg_namespace n on n.oid = c.relnamespace
      where n.nspname in ('public', 'kaibot', 'realtime') and c.relkind in ('r', 'p')
        and (select bool_or(has_table_privilege('authenticated', c.oid, x))
               from unnest(array['select', 'insert', 'update', 'delete']) x)
        and not exists (select 1 from pg_policies p where p.schemaname = n.nspname and p.tablename = c.relname
                        and p.policyname = 'kb mfa required');""", role=None)
    assert missed == ""


@needs_pg
def test_the_grants_are_as_before_and_anon_gets_nothing():
    priv = "select has_function_privilege('{r}', '{f}', 'execute');"
    for f in ("kaibot.mfa_ok()", "kaibot.is_owner()", "kaibot.is_helper()", "kaibot.owner_run(bigint)"):
        for r in ("anon", "authenticated", "service_role"):
            if f == "kaibot.mfa_ok()" and r == "service_role":
                continue  # 0059's default privileges give service_role EXECUTE on new kaibot functions; harmless
            assert psql(priv.format(r=r, f=f), role=None) == "f", (r, f)
    assert psql(priv.format(r="anon", f="public.kb_mfa_ok()"), role=None) == "f"
    assert psql(priv.format(r="authenticated", f="public.kb_mfa_ok()"), role=None) == "t"
    refused("select public.kb_mfa_ok();", "permission denied", role="anon")


# ---------------------------------------------------------------- the engine is not touched


@needs_pg
def test_no_engine_function_goes_through_a_gate():
    """Every function service_role may call and the dashboard may not (the engine's and the runner's) reads no
    owner/helper/mfa gate, so 0061 cannot change what they answer."""
    rows = psql("""select n.nspname || '.' || p.proname || '|' || p.prosrc from pg_proc p
      join pg_namespace n on n.oid = p.pronamespace
     where n.nspname in ('public', 'kaibot') and has_function_privilege('service_role', p.oid, 'execute')
       and not has_function_privilege('authenticated', p.oid, 'execute')
       and p.proname not in ('mfa_ok');""", role=None)
    names = []
    for row in rows.split("\n"):
        if "|" in row and re.match(r"^(public|kaibot)\.\w+\|", row):
            names.append(row.split("|", 1)[0])
    assert {"kaibot.engine_lease_acquire", "kaibot.engine_lease_renew", "public.kb_planned_stop"} <= set(names)
    for name in names:
        src = psql(f"select string_agg(prosrc, ' ') from pg_proc p join pg_namespace n on n.oid = p.pronamespace "
                   f"where n.nspname || '.' || p.proname = '{name}';", role=None)
        assert not any(g in src for g in GATES), name


@needs_pg
def test_the_engine_as_service_role_works_while_the_owner_is_enrolled(factors):
    """With the owner's verified factor present and a service-role token (no aal claim, no user), the engine's
    calls behave as before: the lease, its heartbeat and its tables."""
    factor(OWNER)
    # Supabase's service_role has BYPASSRLS; the scratch one does not, so the engine here is a role with service_role's
    # grants and that attribute
    psql("""do $$ begin if not exists (select 1 from pg_roles where rolname = 'kb_test_engine') then
      create role kb_test_engine bypassrls in role service_role; end if;
      exception when duplicate_object or unique_violation then null; end $$;""", role=None)
    eng = claims(role="service_role")
    holder = "test-0061"
    try:
        lease = psql(eng + f"select kaibot.engine_lease_acquire('{holder}', 'host', 60, 'mac', true);",
                     role="kb_test_engine")
        assert lease and lease != "f"
        psql(eng + "insert into kaibot.heartbeat (process, ts, detail) values ('engine', now(), '{}') "
             "on conflict (process) do update set ts = excluded.ts;", role="kb_test_engine")
        assert psql(eng + "select count(*) from kaibot.heartbeat where process = 'engine';",
                    role="kb_test_engine") == "1"
        assert psql(eng + "select kaibot.mfa_ok();", role=None) == "t"  # no user, so no factor
        assert psql(eng + "select count(*) from kaibot.run;", role="kb_test_engine").isdigit()
    finally:
        psql(f"delete from kaibot.engine_lease where holder = '{holder}';", role=None)
