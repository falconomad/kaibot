"""M38 B1 (#1905, decision 31 G1, migration 0103): the four run profiles, their settings registry and the RPCs the
dashboard builds on (docs/api/profiles.md).

- the file: the level guard, every function SECURITY DEFINER with an empty search_path, no privilege for anon,
  RLS on every new table, nothing dropped;
- the whitelist per kind (default {}, guided {level}, flexible {level, market_filter}, custom: the registry), unknown
  keys and out-of-range values refused (never clamped), cross-field rules, the typed "turn off" confirmation;
- versions append, idempotency, the optimistic version check, a kind never changes, names unique;
- owner only (an invited member, another account, anon, a direct table read);
- kb_new_run(p_profile): the level comes from the profile; the command names the profile and its version;
- delete refused while a run (or a queued new run) uses the profile;
- a level change on a profile with an active run queues the existing set_level command (Guided end to end);
- kb_run_profile and the engine's point-in-time read kb_engine_run_profile (service role only).

The file checks need nothing; the SQL checks need KAIBOT_TEST_PG (CI and KAIBOT_TEST_PG_AUTO=1 build it)."""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
M103 = ROOT / "migrations" / "0103_run_profiles.sql"
PG = os.environ.get("KAIBOT_TEST_PG")
needs_pg = pytest.mark.skipif(not PG, reason="set KAIBOT_TEST_PG to a scratch Postgres with migration 0103 applied")
OWNER = "00000000-0000-0000-0000-000000000001"
OTHER = "00000000-0000-0000-0000-0000000000b2"
CUSTOM_KEYS = ["level", "universe", "universe_sectors", "universe_list_id", "universe_symbols", "universe_exclude",
               "rule", "max_names", "enter_top_pct", "exit_top_pct", "atr_risk_pct", "schedule", "market_filter",
               "trend_exit", "run_end_pct", "max_name_pct", "max_exposure_pct", "max_sector_pct", "min_cash_pct",
               "max_gap_loss_pct", "daily_loss_pct", "pass_cap", "net_failsafe_stops", "net_watchdog",
               "net_deadman", "net_auto_halts", "preopen_review", "test_on_past_prices"]
RPCS = {"kb_profile_capabilities": 0, "kb_profile_list": 0, "kb_profile_get": 1, "kb_profile_save": 7,
        "kb_profile_delete": 1, "kb_profile_events": 2, "kb_run_profile": 1}


def _sql() -> str:
    return "\n".join(ln for ln in M103.read_text().splitlines() if not ln.lstrip().startswith("--")).lower()


# ---------------------------------------------------------------- the file

def test_0103_every_function_is_definer_with_an_empty_search_path():
    s = _sql()
    bodies = re.split(r"create or replace function ", s)[1:]
    assert len(bodies) >= 15
    for body in bodies:
        head = body.split("as $$")[0]
        assert "security definer" in head and "set search_path = ''" in head, body[:80]


def test_0103_rights_owner_rpcs_to_authenticated_engine_read_to_service_role_only():
    s = _sql()
    for fn in RPCS:
        assert re.search(rf"revoke all on function public\.{fn}\([^)]*\) from public, anon", s), fn
        assert re.search(rf"grant execute on function public\.{fn}\([^)]*\) to authenticated;", s), fn
        body = s.split(f"create or replace function public.{fn}(")[1].split("$$;")[0]
        assert "kaibot.is_owner()" in body, fn
    assert "grant execute on function public.kb_new_run(numeric, text, text, bigint) to authenticated;" in s
    assert "grant execute on function public.kb_engine_run_profile(bigint, timestamptz) to service_role;" in s
    assert " to anon" not in s


def test_0103_new_tables_have_rls_and_no_privilege_and_nothing_is_dropped():
    s = _sql()
    tables = re.findall(r"create table if not exists (kaibot\.\w+)", s)
    assert set(tables) == {"kaibot.run_profile_kind", "kaibot.run_profile_field", "kaibot.run_profile",
                           "kaibot.run_profile_version", "kaibot.run_profile_event"}
    for t in tables:
        assert f"alter table {t} enable row level security;" in s, t
        assert re.search(rf"revoke all on (table )?{re.escape(t)} from public, anon, authenticated", s), t
    assert not re.search(r"\b(drop table|drop function|truncate|delete from)\b", s)
    assert "create policy" not in s


# ---------------------------------------------------------------- the database

def psql(sql: str, uid: str = OWNER, role: str | None = "authenticated", check: bool = True):
    pre = f"set test.uid = '{uid}';\n" + (f"set role {role};\n" if role else "")
    r = subprocess.run(["psql", *shlex.split(PG or ""), "-X", "-tA", "-q", "-v", "ON_ERROR_STOP=1",
                        "-v", "VERBOSITY=verbose"], input=pre + sql, capture_output=True, text=True, timeout=60)
    if check and r.returncode:
        raise AssertionError(r.stderr)
    return r


def j(call: str, uid: str = OWNER, role: str | None = "authenticated"):
    out = psql(f"select {call};", uid, role).stdout.strip().splitlines()
    return json.loads(out[-1]) if out and out[-1] else None


def err(call: str, uid: str = OWNER, role: str | None = "authenticated") -> str:
    r = psql(f"\\set VERBOSITY verbose\nselect {call};", uid, role, check=False)
    assert r.returncode, f"expected an error from {call}"
    return r.stderr


def lit(v) -> str:
    return "'" + json.dumps(v).replace("'", "''") + "'::jsonb"


IDEM = iter(range(10**6))


def save(kind: str, name: str, settings: dict | None = None, pid: int | None = None, base=None, confirm=None,
         idem: str | None = None, uid: str = OWNER):
    idem = idem or f"idem-{next(IDEM):06d}-{name}"[:60]
    return (f"public.kb_profile_save({pid if pid else 'null'}::bigint, '{kind}', '{name}', {lit(settings or {})}, "
            f"'{idem}', {base if base is not None else 'null'}::int, "
            f"{repr(confirm) if confirm is not None else 'null'}::text)"), uid


def do_save(*a, **k):
    call, uid = save(*a, **k)
    return j(call, uid)


def save_err(*a, **k) -> str:
    call, uid = save(*a, **k)
    return err(call, uid)


@pytest.fixture
def db():
    if not PG:
        pytest.skip("set KAIBOT_TEST_PG")
    psql(f"""set session_replication_role = replica;
      delete from kaibot.run_profile_event; delete from kaibot.command where payload ? 'profile_id'
        or idempotency_key like 'profile:%';
      update kaibot.run set profile_id = null where profile_id is not null;
      delete from kaibot.run_profile_version; delete from kaibot.run_profile;
      set session_replication_role = origin;
      insert into auth.users (id) values ('{OWNER}'), ('{OTHER}') on conflict do nothing;
      insert into kaibot.owner (user_id) values ('{OWNER}') on conflict do nothing;""", role=None)
    yield


def run_row(pid: int | None, version: int | None, status: str = "running") -> int:
    return int(psql(f"insert into kaibot.run (amount_usd, level, status, profile_id, profile_version) values "
                    f"(5000, 'balanced', '{status}', {pid or 'null'}, {version or 'null'}) returning id;",
                    role=None).stdout.strip())


def end_run(rid: int) -> None:
    psql(f"update kaibot.run set status = 'ended' where id = {rid};", role=None)


@needs_pg
def test_capabilities_say_exactly_which_settings_each_kind_exposes(db):
    cap = j("public.kb_profile_capabilities()")
    kinds = {k["kind"]: k for k in cap["kinds"]}
    assert [k["kind"] for k in cap["kinds"]] == ["default", "guided", "flexible", "custom"]
    assert kinds["default"]["editable"] == []
    assert kinds["guided"]["editable"] == ["level"]
    assert kinds["flexible"]["editable"] == ["level", "market_filter"]
    assert kinds["custom"]["editable"] == CUSTOM_KEYS
    fields = {f["key"]: f for f in cap["fields"]}
    assert list(fields) == CUSTOM_KEYS
    # what the engine reads today: 0103 the level; every later M38 migration flips its own (test_run_profile_live_sql)
    from test_run_profile_live_sql import LIVE

    assert [k for k, f in fields.items() if f["live"]] == LIVE
    assert fields["max_name_pct"]["default"] == {"conservative": 10, "balanced": 15, "aggressive": 20}
    assert fields["run_end_pct"]["default"] == {"conservative": 13, "balanced": 21, "aggressive": 27}
    # 0107 (Product, 22 Dec): on at the level's own daily stop, which the live book has
    assert fields["daily_loss_pct"]["default"] == {"conservative": 0.75, "balanced": 1.5, "aggressive": 3}
    assert fields["daily_loss_pct"]["off_ok"]
    assert fields["net_deadman"]["main_run_only"] and fields["net_watchdog"]["main_run_only"]
    assert all(f["warning"] for f in fields.values() if f["is_net"])
    assert {a["key"] for a in cap["always_on"]} >= {"paper_only", "one_engine", "stop_and_sell", "no_llm_sizing"}


@needs_pg
def test_kaibo_default_takes_no_setting_and_starts_balanced(db):
    p = do_save("default", "Kaibo")
    assert p["kind"] == "default" and p["version"] == 1 and p["settings"] == {} and p["nets_off"] == []
    assert p["effective"]["level"] == "balanced" and p["effective"]["max_name_pct"] == 15
    assert p["effective"]["market_filter"] is True and p["market_filter_off"] is False
    e = save_err("default", "Kaibo 2", {"level": "aggressive"})
    assert "22023" in e and "level" in e and "locked" in e


@pytest.mark.parametrize(("kind", "settings", "ok"), [
    ("guided", {"level": "aggressive"}, True),
    ("guided", {"market_filter": False}, False),
    ("flexible", {"level": "conservative", "market_filter": False}, True),
    ("flexible", {"max_name_pct": 5}, False),
    ("custom", {"max_name_pct": 5, "max_names": 10}, True),
])
@needs_pg
def test_the_whitelist_per_kind(db, kind, settings, ok):
    if ok:
        p = do_save(kind, f"p-{kind}", settings)
        assert p["settings"] == settings
        for k, v in settings.items():
            assert p["effective"][k] == v
    else:
        e = save_err(kind, f"p-{kind}", settings)
        assert "22023" in e and "locked" in e


@pytest.mark.parametrize(("settings", "hint"), [
    ({"color": "red"}, "color"),
    ({"max_names": 51}, "max_names"),
    ({"max_names": 0}, "max_names"),
    ({"max_names": 2.5}, "max_names"),
    ({"max_names": "5"}, "max_names"),
    ({"max_names": None}, "max_names"),
    ({"level": "wild"}, "level"),
    ({"market_filter": "no"}, "market_filter"),
    ({"net_deadman": None}, "net_deadman"),
    ({"atr_risk_pct": 1.5}, "atr_risk_pct"),
    ({"enter_top_pct": 30, "exit_top_pct": 20}, "exit_top_pct"),
    ({"universe": "sectors"}, "universe_sectors"),
    ({"universe": "sectors", "universe_sectors": ["XLK", "XXX"]}, "universe_sectors"),
    ({"universe": "picked", "universe_symbols": ["AAPL"]}, "universe"),  # not built (0107): refused, never ignored
    ({"universe": "list"}, "universe"),
    ({"universe_symbols": ["aapl"]}, "universe_symbols"),
    ({"universe_symbols": ["AAPL", "AAPL"]}, "universe_symbols"),
    ({"universe_list_id": 987654}, "universe_list_id"),
    ({"universe_exclude": "AAPL"}, "universe_exclude"),
])
@needs_pg
def test_a_bad_value_is_refused_never_clamped(db, settings, hint):
    e = save_err("custom", "bad", settings, confirm="turn off")
    assert "22023" in e and f"HINT:  {hint}" in e, e
    assert j("public.kb_profile_list()") == []


@needs_pg
def test_settings_must_be_an_object_and_names_are_checked(db):
    call, _ = save("custom", "x")
    assert "22023" in err(call.replace("'{}'::jsonb", "'[]'::jsonb"))
    assert "22023" in save_err("custom", "")
    assert "22023" in save_err("custom", "x" * 41)
    assert "22023" in save_err("sporty", "x")


@needs_pg
def test_a_net_off_needs_the_typed_confirmation_and_is_logged(db):
    off = {"net_failsafe_stops": False, "max_name_pct": None, "daily_loss_pct": None}
    e = save_err("custom", "bold", off)
    assert "KB428" in e and "net_failsafe_stops" in e and "max_name_pct" in e
    assert "KB428" in save_err("custom", "bold", off, confirm="yes")
    p = do_save("custom", "bold", off, confirm="  Turn Off ")
    assert p["nets_off"] == ["daily_loss_pct", "max_name_pct", "net_failsafe_stops"]
    ev = j(f"public.kb_profile_events({p['id']}, 50)")
    assert [e["type"] for e in ev][::-1] == ["profile_saved", *["safety_net_off"] * 3]
    offs = [e["detail"] for e in ev if e["type"] == "safety_net_off"]
    assert {"key": "net_failsafe_stops", "before": True, "after": False} in offs
    assert {"key": "max_name_pct", "before": 15, "after": None} in offs
    assert {"key": "daily_loss_pct", "before": 1.5, "after": None} in offs
    p2 = do_save("custom", "bold", {"max_name_pct": None}, pid=p["id"], confirm="turn off")
    assert p2["version"] == 2 and p2["nets_off"] == ["max_name_pct"]
    on = [e for e in j(f"public.kb_profile_events({p['id']}, 50)") if e["type"] == "safety_net_on"]
    assert sorted((e["detail"] for e in on), key=lambda d: d["key"]) == [
        {"key": "daily_loss_pct", "before": None, "after": 1.5},
        {"key": "net_failsafe_stops", "before": False, "after": True}]
    p3 = do_save("custom", "bold", {}, pid=p["id"])  # every net back on: no confirmation needed
    assert p3["version"] == 3 and p3["nets_off"] == []


@needs_pg
def test_versions_append_and_saves_are_idempotent(db):
    p = do_save("guided", "mine", {"level": "conservative"}, idem="first-click-1")
    again = do_save("guided", "mine", {"level": "conservative"}, idem="first-click-1")
    assert again["saved"] is False and again["id"] == p["id"] and again["version"] == 1
    assert len(j("public.kb_profile_list()")) == 1
    same = do_save("guided", "mine", {"level": "conservative"}, pid=p["id"])
    assert same["saved"] is False and same["version"] == 1
    v2 = do_save("guided", "mine", {"level": "aggressive"}, pid=p["id"], base=1)
    assert v2["saved"] is True and v2["version"] == 2
    e = save_err("guided", "mine", {"level": "balanced"}, pid=p["id"], base=1)
    assert "KB409" in e and "HINT:  2" in e
    renamed = do_save("guided", "ours", {"level": "aggressive"}, pid=p["id"])
    assert renamed["name"] == "ours" and renamed["version"] == 2 and renamed["saved"] is True
    d = j(f"public.kb_profile_get({p['id']})")
    assert [v["version"] for v in d["versions"]] == [2, 1]
    assert d["versions"][1]["settings"] == {"level": "conservative"}
    assert "append-only" in psql("update kaibot.run_profile_version set settings = '{}';", role=None,
                                 check=False).stderr
    assert "append-only" in psql("delete from kaibot.run_profile_event;", role=None, check=False).stderr


@needs_pg
def test_a_kind_never_changes_and_names_are_unique(db):
    p = do_save("guided", "one")
    assert "55000" in save_err("custom", "one", pid=p["id"])
    e = save_err("custom", "ONE")
    assert "23505" in e and "HINT:  name" in e
    assert "P0002" in save_err("guided", "zzz", pid=999999)


@needs_pg
def test_owner_only(db):
    p = do_save("guided", "mine")
    for fn, n in RPCS.items():
        args = ", ".join(["null"] * n)
        for uid in (OTHER, ""):
            assert "not authorised" in err(f"public.{fn}({args})", uid), fn
        assert "permission denied" in err(f"public.{fn}({args})", OWNER, "anon"), fn
    assert "not authorised" in err(f"public.kb_new_run(5000, null, 'abcdefgh-1', {p['id']})", OTHER)
    assert "permission denied" in err("public.kb_engine_run_profile(1, now())")
    for t in ("run_profile", "run_profile_version", "run_profile_field", "run_profile_event"):
        assert "permission denied" in psql(f"select count(*) from kaibot.{t};", check=False).stderr


@needs_pg
def test_new_run_takes_its_level_from_the_profile(db):
    g = do_save("guided", "bold", {"level": "aggressive"})
    q = j(f"public.kb_new_run(5000, null, 'newrun-001', {g['id']})")
    assert q == {"queued": True, "profile_id": g["id"], "profile_version": 1, "level": "aggressive"}
    pl = json.loads(psql("select payload from kaibot.command where idempotency_key = 'newrun-001';",
                         role=None).stdout.strip())
    assert pl == {"amount_usd": 5000, "level": "aggressive", "profile_id": g["id"], "profile_version": 1}
    assert j(f"public.kb_new_run(5000, null, 'newrun-001', {g['id']})")["queued"] is True  # same click: one row
    assert psql("select count(*) from kaibot.command where idempotency_key = 'newrun-001';",
                role=None).stdout.strip() == "1"
    started = [e for e in j(f"public.kb_profile_events({g['id']}, 50)") if e["type"] == "profile_started"]
    assert len(started) == 1 and started[0]["detail"]["level"] == "aggressive"
    e = err(f"public.kb_new_run(5000, 'balanced', 'newrun-002', {g['id']})")
    assert "22023" in e and "HINT:  level" in e
    d = do_save("default", "auto")
    assert j(f"public.kb_new_run(2000, 'balanced', 'newrun-003', {d['id']})")["level"] == "balanced"
    assert "amount" in err(f"public.kb_new_run(50, null, 'newrun-004', {d['id']})")
    assert "P0002" in err("public.kb_new_run(5000, null, 'newrun-005', 999999)")
    # the 3-argument form is still there for runs without a profile
    assert j("public.kb_new_run(5000, 'balanced', 'newrun-006')") == {"queued": True}


@needs_pg
def test_delete_is_refused_while_a_run_or_a_queued_new_run_uses_the_profile(db):
    p = do_save("guided", "busy")
    rid = run_row(p["id"], 1)
    assert "55000" in err(f"public.kb_profile_delete({p['id']})")
    end_run(rid)
    j(f"public.kb_new_run(5000, null, 'newrun-del1', {p['id']})")
    assert "55000" in err(f"public.kb_profile_delete({p['id']})")
    psql("update kaibot.command set applied_at = now() where idempotency_key = 'newrun-del1';", role=None)
    assert j(f"public.kb_profile_delete({p['id']})") == {"deleted": True, "id": p["id"]}
    assert j("public.kb_profile_list()") == []
    assert "P0002" in err(f"public.kb_profile_get({p['id']})")
    assert "P0002" in err(f"public.kb_new_run(5000, null, 'newrun-del2', {p['id']})")
    assert do_save("guided", "busy")["id"] != p["id"]  # the name is free again


@needs_pg
def test_a_level_change_on_a_running_profile_queues_set_level(db):
    # no new run waits (other tests leave theirs): see the next test for a change made while one does
    psql("update kaibot.command set applied_at = now() where applied_at is null;", role=None)
    p = do_save("guided", "live", {"level": "conservative"})
    rid = run_row(p["id"], 1)
    assert do_save("guided", "live", {"level": "conservative"}, pid=p["id"], idem="lvl-same-1")[
        "level_change_queued"] is False
    s = do_save("guided", "live", {"level": "aggressive"}, pid=p["id"], idem="lvl-click-1")
    assert s["level_change_queued"] is True and s["active_run_id"] == rid
    row = psql("select kind, payload from kaibot.command where idempotency_key = 'profile:lvl-click-1';",
               role=None).stdout.strip()
    assert row == f'set_level|{{"level": "aggressive", "expected_run": {rid}}}'  # #1999: named since 0111


@needs_pg
def test_a_level_change_while_a_new_run_waits_is_for_that_run(db):
    """Audit 8 round 4: the waiting command froze the level it was started with, and the engine keeps a later set_level
    behind it. The change was dropped (the book ran at the old level) or, for another profile, reached the wrong run."""
    def queued(idem):
        return psql(f"select payload from kaibot.command where idempotency_key = 'profile:{idem}';",
                    role=None).stdout.strip()

    def level(name, pid, lvl, idem):
        return do_save("guided", name, {"level": lvl}, pid=pid, idem=idem)["level_change_queued"]

    a, b = do_save("guided", "wait-a", {"level": "aggressive"}), do_save("guided", "wait-b", {"level": "aggressive"})
    rid = run_row(a["id"], 1)
    j(f"public.kb_new_run(5000, null, 'newrun-wait-b', {b['id']})")
    # no run of b yet: the change follows its waiting new run
    assert level("wait-b", b["id"], "conservative", "lvl-wait-b1") is True
    assert queued("lvl-wait-b1") == '{"level": "conservative"}'
    order = psql("select kind from kaibot.command where applied_at is null order by id desc limit 2;", role=None)
    assert order.stdout.split() == ["set_level", "new_run"]
    # a's run is about to end: its change must not reach b's, so it names a's run and the engine refuses it on another
    # (0111; without the name, 0103 queues nothing)
    assert level("wait-a", a["id"], "conservative", "lvl-wait-a1") is True
    assert queued("lvl-wait-a1") == f'{{"level": "conservative", "expected_run": {rid}}}'
    # a waiting new run without a profile is another run too
    psql("update kaibot.command set applied_at = now() where applied_at is null;", role=None)
    psql("insert into kaibot.command (idempotency_key, kind, payload) values ('newrun-wait-0', 'new_run', '{}');",
         role=None)
    assert level("wait-a", a["id"], "aggressive", "lvl-wait-a2") is True
    assert queued("lvl-wait-a2") == f'{{"level": "aggressive", "expected_run": {rid}}}'
    # nothing waits any more: the active run changes, as before
    psql("update kaibot.command set applied_at = now() where applied_at is null;", role=None)
    assert level("wait-a", a["id"], "conservative", "lvl-wait-a3") is True
    psql("update kaibot.command set applied_at = now() where applied_at is null;", role=None)
    end_run(rid)


@needs_pg
def test_a_level_change_while_a_new_run_waits_is_for_that_run(db):
    """Audit 8 round 4: the waiting command froze the level it was started with, and the engine keeps a later set_level
    behind it. The change was dropped (the book ran at the old level) or, for another profile, reached the wrong run."""
    def queued(idem):
        return psql(f"select payload from kaibot.command where idempotency_key = 'profile:{idem}';",
                    role=None).stdout.strip()

    def level(name, pid, lvl, idem):
        return do_save("guided", name, {"level": lvl}, pid=pid, idem=idem)["level_change_queued"]

    a, b = do_save("guided", "wait-a", {"level": "aggressive"}), do_save("guided", "wait-b", {"level": "aggressive"})
    rid = run_row(a["id"], 1)
    j(f"public.kb_new_run(5000, null, 'newrun-wait-b', {b['id']})")
    # no run of b yet: the change follows its waiting new run
    assert level("wait-b", b["id"], "conservative", "lvl-wait-b1") is True
    assert queued("lvl-wait-b1") == '{"level": "conservative"}'
    order = psql("select kind from kaibot.command where applied_at is null order by id desc limit 2;", role=None)
    assert order.stdout.split() == ["set_level", "new_run"]
    # a's run is about to end: its change must not reach b's
    assert level("wait-a", a["id"], "conservative", "lvl-wait-a1") is False
    assert queued("lvl-wait-a1") == ""
    # a waiting new run without a profile is another run too
    psql("update kaibot.command set applied_at = now() where applied_at is null;", role=None)
    psql("insert into kaibot.command (idempotency_key, kind, payload) values ('newrun-wait-0', 'new_run', '{}');",
         role=None)
    assert level("wait-a", a["id"], "aggressive", "lvl-wait-a2") is False
    # nothing waits any more: the active run changes, as before
    psql("update kaibot.command set applied_at = now() where applied_at is null;", role=None)
    assert level("wait-a", a["id"], "conservative", "lvl-wait-a3") is True
    psql("update kaibot.command set applied_at = now() where applied_at is null;", role=None)
    end_run(rid)


@needs_pg
def test_run_profile_and_the_engines_point_in_time_read(db):
    legacy = run_row(None, None, "ended")
    assert j(f"public.kb_run_profile({legacy})") == {"run_id": legacy, "profile": None}
    assert "P0002" in err("public.kb_run_profile(99999999)")
    p = do_save("flexible", "flex", {"market_filter": False})
    rid = run_row(p["id"], 1)
    rp = j(f"public.kb_run_profile({rid})")["profile"]
    assert rp["kind"] == "flexible" and rp["started_version"] == 1 and rp["pending"] is False
    assert rp["current"]["market_filter_off"] is True
    t1 = psql("select clock_timestamp();", role=None).stdout.strip()
    do_save("flexible", "flex", {"market_filter": True}, pid=p["id"])
    rp = j(f"public.kb_run_profile({rid})")["profile"]
    assert rp["current_version"] == 2 and rp["pending"] is True and rp["current"]["market_filter_off"] is False
    at1 = j(f"public.kb_engine_run_profile({rid}, '{t1}')", role="service_role")
    assert at1["version"] == 1 and at1["effective"]["market_filter"] is False and at1["kind"] == "flexible"
    now = j(f"public.kb_engine_run_profile({rid}, now() + interval '1 minute')", role="service_role")
    assert now["version"] == 2 and now["effective"]["market_filter"] is True
    assert j(f"public.kb_engine_run_profile({legacy}, now())", role="service_role") is None
    # audit 8, E8-1: never older than the version the run was started from, whenever that was saved
    assert j(f"public.kb_engine_run_profile({rid}, '2000-01-01')", role="service_role")["version"] == 1
    end_run(rid)
    fresh = run_row(p["id"], 2)
    do_save("flexible", "flex", {"level": "aggressive"}, pid=p["id"])  # after the start: from the next open on
    assert j(f"public.kb_engine_run_profile({fresh}, '{t1}')", role="service_role")["version"] == 2
    assert j(f"public.kb_engine_run_profile({fresh}, now() + interval '1 minute')", role="service_role")["version"] == 3


@needs_pg
def test_at_most_twenty_profiles(db):
    for i in range(20):
        do_save("default", f"n{i}")
    assert "54000" in save_err("default", "n20")


def test_deleting_an_account_keeps_its_profiles_history_and_makes_them_nobodys(db):
    """QA-Ops on #1920: deleting a user who owns a profile must not fail (test_invites_sql, test_auth_followups_sql
    delete users), and the append-only versions and events stay. `owner` becomes null: nobody's."""
    gone = "00000000-0000-0000-0000-0000000000c3"
    psql(f"""insert into auth.users (id) values ('{gone}') on conflict do nothing;
      insert into kaibot.run_profile (owner, kind, name) values ('{gone}', 'guided', 'gone-1');
      insert into kaibot.run_profile_version (profile_id, version, settings, idem)
        select id, 1, '{{"level": "aggressive"}}', 'gone-idem-1' from kaibot.run_profile where owner = '{gone}';
      insert into kaibot.run_profile_event (profile_id, version, type, detail)
        select id, 1, 'profile_saved', '{{}}' from kaibot.run_profile where owner = '{gone}';""", role=None)
    pid = int(psql("select id from kaibot.run_profile where name = 'gone-1';", role=None).stdout.strip())
    psql(f"delete from auth.users where id = '{gone}';", role=None)
    row = psql(f"select coalesce(owner::text, 'null'), (select count(*) from kaibot.run_profile_version "
               f"where profile_id = {pid}), (select count(*) from kaibot.run_profile_event where profile_id = {pid}) "
               f"from kaibot.run_profile where id = {pid};", role=None).stdout.strip()
    assert row == "null|1|1"
    assert all(p["id"] != pid for p in j("public.kb_profile_list()"))
    assert "P0002" in err(f"public.kb_profile_get({pid})")
    # the history is still append-only
    assert "append-only" in psql(f"delete from kaibot.run_profile_version where profile_id = {pid};",
                                 role=None, check=False).stderr
