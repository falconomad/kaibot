"""Product, 22 Dec 2026 (after #1935's wrong-schema bug): every Postgres function the code calls exists, in the
schema the calling client asks PostgREST for. Unit tests use fakes (`tests/fakes.py`, hand-written `_Store`s) that
answer any function name in any schema, so a mismatch passes every one of them and fails only in production
(PGRST202: every profiled session start failed before f5b43bb8).

1. The inventory (no database): each literal call in src/, scripts/ and apps/web/src resolves to a
   `create ... function <schema>.<name>(` in migrations/, in the schema its client uses:
   - `Store.rpc` and its lease calls: `Accept-Profile: kaibot` (engine/store.py), so `kaibot.<name>`;
   - `Store.rpc_public`, `Store.schema_level`: `public.<name>`;
   - `HelperSession.rpc` (only `kb_helper_*`), the web app's PostgrestClient (`schema: "public"`) and a script's
     own `/rest/v1/rpc/<name>` request: PostgREST's default schema, `public.<name>`.
   A function name held in a module constant (`*_FN`, `FUNCTION`, `HELPER_TRIALS`) is resolved by the same rule.
2. End to end (scratch Postgres, KAIBOT_TEST_PG): the real `Store` class builds the request (path, profile headers,
   body), and a stand-in for PostgREST's RPC lookup resolves it exactly as PostgREST does (the function in the
   request's schema, called with named arguments, as the service role). The engine's own `run_profile.read` then
   reads a profile through it, and a call in the wrong schema is refused with PGRST202 as in production.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PG = os.environ.get("KAIBOT_TEST_PG")
needs_pg = pytest.mark.skipif(not PG, reason="set KAIBOT_TEST_PG to a scratch Postgres with the migrations applied")

CONST = re.compile(r"^\s*([A-Z_]*(?:_FN|FUNCTION|HELPER_TRIALS))\s*=\s*\"([a-z_0-9]+)\"", re.M)
CALLS = (  # (pattern, schema or None for "by name": kb_helper_* public, else kaibot)
    (re.compile(r"\.rpc_public\(\s*\"([a-z_0-9]+)\""), "public"),
    (re.compile(r"_lease_rpc\(\s*\"([a-z_0-9]+)\""), "kaibot"),
    (re.compile(r"\.rpc\(\s*\"([a-z_0-9]+)\""), None),
    (re.compile(r"/rest/v1/rpc/([a-z_0-9]+)"), "public"),
    (re.compile(r"[\"']rpc/(kb_schema_level)[\"']"), "public"),
)
WEB_CALL = re.compile(r"\.rpc(?:<[^>]*>)?\(\s*[\"']([a-z_0-9]+)[\"']")


def defined() -> set[tuple[str, str]]:
    out = set()
    for f in sorted((ROOT / "migrations").glob("*.sql")):
        for schema, name in re.findall(r"create\s+(?:or\s+replace\s+)?function\s+(\w+)\.(\w+)\s*\(",
                                       f.read_text(), re.I):
            out.add((schema.lower(), name.lower()))
    return out


def by_name(name: str) -> str:
    return "public" if name.startswith("kb_helper_") else "kaibot"


def calls() -> set[tuple[str, str, str]]:
    """(schema, function, where) of every literal RPC call."""
    out = set()
    py = [*sorted((ROOT / "src").rglob("*.py")), *sorted((ROOT / "scripts").glob("*.py"))]
    for f in py:
        text, where = f.read_text(), str(f.relative_to(ROOT))
        for rx, schema in CALLS:
            for name in rx.findall(text):
                out.add((schema or by_name(name), name, where))
        for _, name in CONST.findall(text):
            out.add((by_name(name), name, where))
    for f in sorted((ROOT / "apps/web/src").rglob("*.ts*")):
        if ".test." in f.name or "testkit" in f.name:
            continue
        for name in WEB_CALL.findall(f.read_text()):
            out.add(("public", name, str(f.relative_to(ROOT))))
    return out


def test_the_inventory_finds_the_calls_it_is_about():
    got = {(s, n) for s, n, _ in calls()}
    assert ("public", "kb_engine_run_profile") in got  # the one #1935 had in the wrong schema
    assert ("kaibot", "engine_lease_acquire") in got  # the lease, on the store's own schema
    assert any(s == "public" and n.startswith("kb_helper_") for s, n in got)
    assert len(got) >= 20
    have = defined()  # #1935's bug is one this test sees: the function is public's, not the store's own schema's
    assert ("public", "kb_engine_run_profile") in have and ("kaibot", "kb_engine_run_profile") not in have


def test_every_rpc_the_code_calls_exists_in_the_schema_its_client_asks_for():
    have = defined()
    missing = sorted(f"{w}: {s}.{n}" + (f" (it is in {other})" if (other := next(
        (sc for sc, nm in have if nm == n), None)) else " (in no schema)")
        for s, n, w in calls() if (s, n) not in have)
    assert not missing, "PostgREST would answer PGRST202 for:\n" + "\n".join(missing)


# ---------------------------------------------------------------- end to end, scratch Postgres


def psql(sql: str, role: str | None = None, check: bool = True):
    pre = "set test.uid = '00000000-0000-0000-0000-000000000001';\n" + (f"set role {role};\n" if role else "")
    r = subprocess.run(["psql", *shlex.split(PG or ""), "-X", "-tA", "-q", "-v", "ON_ERROR_STOP=1"],
                       input=pre + sql, capture_output=True, text=True, timeout=60)
    if check and r.returncode:
        raise AssertionError(r.stderr)
    return r


def literal(v) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int | float):
        return repr(v)
    if isinstance(v, str):
        return "'" + v.replace("'", "''") + "'"
    return "'" + json.dumps(v).replace("'", "''") + "'::jsonb"


def postgrest_rpc(store, path: str, body: dict):
    """What PostgREST does with POST /rpc/<fn>: the function in the request's schema (Content-Profile) whose
    argument names are the body's keys, called as the request's role (the service key: service_role)."""
    from kaibot.engine.store import StoreError

    fn = path.removeprefix("rpc/")
    schema = store.h.get("Content-Profile") or "public"
    if not re.fullmatch(r"[a-z_0-9]+", fn) or not re.fullmatch(r"[a-z_]+", schema):
        raise StoreError(f"bad request {schema}.{fn}")
    names = sorted(body)
    found = psql(f"select count(*) from pg_proc p join pg_namespace n on n.oid = p.pronamespace "
                 f"where n.nspname = '{schema}' and p.proname = '{fn}' and "
                 f"coalesce(p.proargnames[1:p.pronargs], '{{}}'::text[]) @> array{names!r}::text[] "
                 f"and p.pronargs = {len(names)};").stdout.strip()
    if found != "1":
        raise StoreError(f'404 {{"code":"PGRST202","message":"Could not find the function {schema}.{fn}"}}')
    args = ", ".join(f"{k} => {literal(v)}" for k, v in body.items())
    out = psql(f"select to_jsonb({schema}.{fn}({args}));", role="service_role").stdout.strip()
    return json.loads(out) if out else None


@pytest.fixture
def real_store(monkeypatch):
    if not PG:
        pytest.skip("set KAIBOT_TEST_PG")
    from kaibot.engine.store import Store

    monkeypatch.setattr(Store, "_call", lambda self, method, path, params=None, body=None, **kw:
                        postgrest_rpc(self, path, body or {}) if method == "POST" and path.startswith("rpc/")
                        else pytest.fail(f"only RPCs here, not {method} {path}"))
    return Store("https://scratch.invalid", "service-key-not-used")


@needs_pg
def test_the_engine_reads_a_runs_profile_through_the_real_store(real_store):
    from kaibot.engine import run_profile

    owner = "00000000-0000-0000-0000-000000000001"
    pid = int(psql(f"""insert into auth.users (id) values ('{owner}') on conflict do nothing;
        insert into kaibot.run_profile (owner, kind, name) values ('{owner}', 'flexible', 'rpc-e2e-{os.getpid()}')
          returning id;""").stdout.strip().splitlines()[-1])
    psql(f"""insert into kaibot.run_profile_version (profile_id, version, settings, idem, created_at)
        values ({pid}, 1, '{{"market_filter": false}}'::jsonb, 'rpc-e2e-{pid}', now() - interval '1 day');""")
    rid = int(psql(f"insert into kaibot.run (amount_usd, level, status, profile_id, profile_version) values "
                   f"(5000, 'balanced', 'ended', {pid}, 1) returning id;").stdout.strip())
    p = run_profile.read(real_store, {"id": rid, "profile_id": pid}, datetime.now(UTC))
    assert p is not None and (p.profile_id, p.version, p.kind) == (pid, 1, "flexible")
    assert p.effective.get("market_filter") is False


@needs_pg
def test_a_call_in_the_wrong_schema_is_refused_as_in_production(real_store):
    from kaibot.engine.store import StoreError

    with pytest.raises(StoreError, match="PGRST202"):  # #1935's bug: the store's own schema is kaibot
        real_store.rpc("kb_engine_run_profile", {"p_run": 1, "p_as_of": "2026-12-22T14:30:00+00:00"})
    assert real_store.rpc_public("kb_engine_run_profile",
                                 {"p_run": -1, "p_as_of": "2026-12-22T14:30:00+00:00"}) is None
