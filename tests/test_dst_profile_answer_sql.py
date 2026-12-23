"""M38 Q1 (#1916): the simulation's stand-in for `public.kb_engine_run_profile` (tests/dst/profiles.py `answer`) says
exactly what the database says, for every safety switch alone and all of them together, at each level; and the database
dead-man (`kaibot.main_run_net_off`, 0109) and the backup guard (`run_profile.main_run_net_off`) read each switch the
same way. The settings are saved as the dashboard saves them: `kb_profile_save` with the typed "turn off".

Why: #1935 passed every test on a stand-in and could not have started one profiled session in production. Needs a
scratch Postgres (KAIBOT_TEST_PG; CI and KAIBOT_TEST_PG_AUTO=1 build it)."""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "dst"))
from profiles import ALL_OFF, BOOK_OFF, DEFAULTS, IS_NET, SWITCHES, answer  # noqa: E402

PG = os.environ.get("KAIBOT_TEST_PG")
pytestmark = pytest.mark.skipif(not PG, reason="set KAIBOT_TEST_PG to a scratch Postgres with the migrations applied")
OWNER = "00000000-0000-0000-0000-000000000001"
CASES = {"nets on": {"max_exposure_pct": 60}, **{k: {k: v} for k, v in ALL_OFF.items()}, "all": ALL_OFF,
         "all, Steady": {**ALL_OFF, "level": "conservative"}, "the book": BOOK_OFF,
         "all, Hunter": {**SWITCHES, "level": "aggressive"}, "a looser cap": {"daily_loss_pct": 10}}


def psql(sql: str, role: str | None = None) -> str:
    pre = f"set test.uid = '{OWNER}';\n" + (f"set role {role};\n" if role else "")
    r = subprocess.run(["psql", *shlex.split(PG or ""), "-X", "-tA", "-q", "-v", "ON_ERROR_STOP=1"], input=pre + sql,
                       capture_output=True, text=True, timeout=60)
    if r.returncode:
        raise AssertionError(r.stderr)
    return r.stdout.strip()


@pytest.fixture
def clean():
    wipe = f"""set session_replication_role = replica;
      delete from kaibot.run_profile_trial; delete from kaibot.run_profile_event;
      delete from kaibot.command where payload ? 'profile_id' or idempotency_key like 'profile:%';
      delete from kaibot.run where label = 'dst-answer'; update kaibot.run set profile_id = null;
      delete from kaibot.run_profile_version; delete from kaibot.run_profile;
      set session_replication_role = origin;
      insert into auth.users (id) values ('{OWNER}') on conflict do nothing;
      insert into kaibot.owner (user_id) values ('{OWNER}') on conflict do nothing;"""
    psql(wipe)
    yield
    psql(wipe)


def save_and_run(settings: dict) -> tuple[int, int]:
    """(run id, profile id): the settings saved as the dashboard does, two days ago, and a running run of them."""
    body = json.dumps(settings).replace("'", "''")
    p = json.loads(psql(f"select public.kb_profile_save(null::bigint, 'custom', 'answer', '{body}'::jsonb, "
                        f"'answer-0001', null::int, 'turn off');", "authenticated"))
    psql("set session_replication_role = replica; update kaibot.run_profile_version set created_at = now() - "
         f"interval '2 days' where profile_id = {p['id']};")
    rid = int(psql("insert into kaibot.run (amount_usd, level, status, label, profile_id, profile_version) values "
                   f"(5000, 'balanced', 'running', 'dst-answer', {p['id']}, 1) returning id;"))
    return rid, p["id"]


@pytest.mark.parametrize("case", CASES)
def test_the_stand_in_answers_as_the_database(clean, case):
    settings = CASES[case]
    rid, pid = save_and_run(settings)
    now = datetime.now(UTC)
    real = json.loads(psql(f"select public.kb_engine_run_profile({rid}, now());", "service_role"))
    versions = [{"version": 1, "settings": settings, "created_at": now - timedelta(days=2)}]
    run = {"id": rid, "profile_id": pid, "profile_version": 1}
    ours = answer(run, versions, now)
    assert sorted(real.pop("nets_off")) == ours.pop("nets_off")  # (the order of the list is not part of the contract)
    assert real == ours
    # audit 8, E8-1: before it was saved the run's own version is in force all the same, here and there
    before = f"select public.kb_engine_run_profile({rid}, now() - interval '3 days');"
    assert json.loads(psql(before, "service_role"))["version"] == 1
    assert answer(run, versions, now - timedelta(days=3))["version"] == 1
    # a run that does not say what it was started from: none in force
    psql(f"set session_replication_role = replica; update kaibot.run set profile_version = null where id = {rid};")
    assert psql(before, "service_role") == ""
    assert answer({**run, "profile_version": None}, versions, now - timedelta(days=3)) is None


def test_the_stand_in_knows_every_setting_and_every_net():
    rows = json.loads(psql("select jsonb_object_agg(key, jsonb_build_array(default_value, by_level, is_net)) "
                           "from kaibot.run_profile_field;"))
    assert {k: v[0] for k, v in rows.items()} == DEFAULTS
    assert {k for k, v in rows.items() if v[2]} == IS_NET
    # a net added to the registry must be added to the all-off runs (or its reason written in profiles.py)
    assert IS_NET - set(ALL_OFF) == {"net_failsafe_stops"}


@pytest.mark.parametrize("case", CASES)
@pytest.mark.parametrize("key", ["net_deadman", "net_watchdog"])
def test_the_dead_man_and_the_guard_read_the_switch_as_the_engine_does(clean, case, key):
    from kaibot.broker.sim import SimBroker
    from kaibot.engine.run_profile import main_run_net_off

    settings = CASES[case]
    rid, pid = save_and_run(settings)
    want = settings.get(key) is False
    assert psql(f"select kaibot.main_run_net_off('{key}', now());") == ("t" if want else "f")

    class Real:  # the guard's store, answered by the database
        def active_run(self):
            return {"id": rid, "profile_id": pid}

        def rpc_public(self, fn, args):
            return json.loads(psql(f"select public.{fn}({args['p_run']}, '{args['p_as_of']}');", "service_role"))

        def select(self, table, params):
            return []

    assert main_run_net_off(Real(), key, SimBroker.__new__(SimBroker), datetime.now(UTC)) is want
