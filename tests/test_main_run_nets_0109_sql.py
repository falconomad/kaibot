"""M38 B4 part 2 (#1908, migration 0109): the off-box dead-man follows the main run's own switch.

On the throwaway dead-man database (tests/pg_harness.py: the profile read is a stand-in there) and, for the switch
itself, on the full scratch database with 0103's real functions (KAIBOT_TEST_PG). Never Supabase."""

from __future__ import annotations

import json
import re
from datetime import timedelta

import pandas as pd
import pytest
from test_deadman_key_probe_sql import ROOT, _tick_body
from test_deadman_key_probe_sql import db as probe_db  # noqa: F401  (the fixture: 0051 .. 0093 applied)
from test_notify_path_alarm_sql import M65, M102, NOTIFY_TABLES
from test_run_profiles_sql import OWNER, PG, do_save, psql

R = 7  # the harness's run


def at(hhmm: str):
    return pd.Timestamp(f"2026-11-25 {hhmm}", tz="America/New_York").to_pydatetime()


M109 = ROOT / "migrations" / "0109_main_run_nets.sql"


def _body(path, name):
    s = path.read_text()
    i = s.index(f"create or replace function kaibot.{name}(")
    return s[i:s.index("\n$$;", i)]


@pytest.fixture
def db(probe_db):  # noqa: F811
    d = probe_db
    d.sql("""alter table kaibot.event alter column hash set default '';
      create table kaibot.run_profile_field (key text primary key, live boolean not null default false);
      insert into kaibot.run_profile_field (key) values ('net_watchdog'), ('net_deadman'), ('net_failsafe_stops');
      create table kaibot.run_profile (id bigint primary key, archived_at timestamptz);
      insert into kaibot.run_profile (id) values (1);
      alter table kaibot.run add column if not exists profile_id bigint;
      update kaibot.run set profile_id = 1;
      create table prof (j jsonb);
      create function public.kb_engine_run_profile(p_run bigint, p_as_of timestamptz) returns jsonb language sql stable
        as $$ select j || jsonb_build_object('asked', p_as_of) from public.prof $$;""")
    d.sql(NOTIFY_TABLES)
    d.file(M65)
    d.file(M102)
    d.file(M109)
    return d


def _profile(db, kind="custom", nets=("net_deadman",), version=1):
    db.sql("delete from prof")
    db.sql(f"insert into prof values ('{json.dumps({'kind': kind, 'version': version, 'nets_off': list(nets)})}')")


def _broker_calls(db):
    return db.sql("select method || ' ' || url from net.calls where url like 'https://paper-api%' "
                  "and url not like '%/v2/account' order by id")


def test_the_functions_are_todays_with_one_added_block_each():
    old = _body(ROOT / "migrations/0080_deadman_split_ghost_hold.sql", "deadman_check")
    new = _body(M109, "deadman_check")
    a = new.index("  -- 0109 (#1908)")
    b = new.index("  end if;\n", a) + len("  end if;\n")
    assert new[:a] + new[b:] == old
    old, new = _body(M102, "deadman_tick"), _body(M109, "deadman_tick")
    a = new.index("  elsif said = 'net off'")
    assert new[:a] + new[new.index("  elsif unanswered then", a):] == old
    text = re.sub(r"--.*", "", M109.read_text()).lower()
    assert not re.search(r"\b(drop|delete from|truncate|alter table|cron\.schedule)\b", text)
    assert _tick_body(M109)


def test_a_lost_push_still_turns_the_check_red_in_trading_hours(db):
    """Audit 8 O8-1 (#2038): 0109 was built from 0093's tick and took 0102's push-notification alarm out."""
    assert db.one("select prosrc like '%notify_path_state%' from pg_proc where oid = "
                  "'kaibot.deadman_tick(timestamptz)'::regprocedure") == "t"
    _profile(db, nets=())
    t = at("11:00")
    db.alive(t)
    db.tick(t)
    db.answer_account(200)
    db.pings()
    db.sql(f"insert into kaibot.notify_delivery (message_id, device_id, status, not_before) values (1, 1, 'pending', "
           f"'{(t - timedelta(minutes=16)).isoformat()}')")
    db.alive(at("11:01"))
    assert db.tick(at("11:01")) == "engine alive; notifications"
    ((path, msg),) = db.pings()
    assert path == "/fail" and "1 notification delivery pending for more than 15 min" in msg


def test_the_guard_refuses_over_a_tick_without_0102s_alarm(db):
    db.file(ROOT / "migrations/0093_deadman_key_probe.sql")
    with pytest.raises(RuntimeError, match="deadman_tick is not 0102"):
        db.file(M109)
    assert db.one("select prosrc like '%net off%' from pg_proc where oid = "
                  "'kaibot.deadman_tick(timestamptz)'::regprocedure") == "f"


def test_switched_off_the_dead_man_touches_nothing_and_says_the_engine_is_silent(db):
    _profile(db)
    db.beat(at("10:00"))
    for t in ("10:30", "10:31", "15:57"):
        assert db.tick(at(t)).startswith("net off")
        db.answer_account(200)
        ((path, msg),) = db.pings()
        assert path == "/fail" and "switched off" in msg and "nothing was done" in msg
    assert _broker_calls(db) == []
    assert db.one("select count(*) from kaibot.halt where kind = 'deadman' and reason like 'engine silent%'") == "0"


def test_a_read_made_before_the_switch_is_dropped(db):
    _profile(db, nets=())
    db.beat(at("10:00"))
    assert db.tick(at("10:30")).startswith("reading the account")
    _profile(db)
    assert db.tick(at("10:31")).startswith("net off")
    assert db.one("select state from kaibot.deadman_pass order by id desc limit 1") == "expired"


ON = {  # every answer that is not a clear "off": the dead-man acts
    "guided": {"kind": "guided", "version": 1, "nets_off": ["net_deadman"]},
    "on": {"kind": "custom", "version": 1, "nets_off": []},
    "another net": {"kind": "custom", "version": 1, "nets_off": ["net_watchdog"]},
    "no version": {"kind": "custom", "nets_off": ["net_deadman"]},
    "null version": {"kind": "custom", "version": None, "nets_off": ["net_deadman"]},
    "version a string": {"kind": "custom", "version": "1", "nets_off": ["net_deadman"]},
    "json null": None, "empty": {}, "a string": "custom", "a list": ["custom"],
    "no kind": {"version": 1, "nets_off": ["net_deadman"]}, "null kind": {"kind": None, "nets_off": ["net_deadman"]},
    "kind is a list": {"kind": ["custom"], "nets_off": ["net_deadman"]},
    "no nets_off": {"kind": "custom", "version": 1},
    "null nets_off": {"kind": "custom", "version": 1, "nets_off": None},
    "nets_off an object": {"kind": "custom", "version": 1, "nets_off": {"net_deadman": False}},
    "nets_off a string": {"kind": "custom", "version": 1, "nets_off": "net_deadman"},
    "nets_off a number": {"kind": "custom", "version": 1, "nets_off": 1},
    "nets_off a flag": {"kind": "custom", "version": 1, "nets_off": True},
    "nested": {"kind": "custom", "version": 1, "nets_off": [["net_deadman"], {"net_deadman": True}, None]}}


def _acts(db):
    assert db.one(f"select kaibot.main_run_net_off('net_deadman', '{at('10:30').isoformat()}')") == "f"
    db.beat(at("10:00"))
    assert db.tick(at("10:30")).startswith("reading the account")
    assert len(_broker_calls(db)) == 3


@pytest.mark.parametrize("case", ON)
def test_an_answer_that_is_not_a_clear_off_keeps_the_net_on(db, case):
    db.sql("delete from prof")
    db.sql(f"insert into prof values ('{json.dumps(ON[case])}')")
    db.sql("create or replace function public.kb_engine_run_profile(p_run bigint, p_as_of timestamptz) returns jsonb "
           "language sql stable as $$ select j from public.prof $$")
    _acts(db)


@pytest.mark.parametrize("case", ["no answer", "raises", "no function", "no run", "deleted", "unknown profile"])
def test_no_answer_at_all_keeps_the_net_on(db, case):
    _profile(db)
    db.sql({"no answer": "delete from prof",
            "raises": "create or replace function public.kb_engine_run_profile(p_run bigint, p_as_of timestamptz) "
                      "returns jsonb language plpgsql as $$ begin raise exception 'down'; end $$",
            "no function": "drop function public.kb_engine_run_profile(bigint, timestamptz)",
            "no run": "update kaibot.run set status = 'stopped'",
            "deleted": "update kaibot.run_profile set archived_at = now()",
            "unknown profile": "update kaibot.run set profile_id = 999"}[case])
    _acts(db)


@pytest.mark.parametrize("payload", [{"profile": {"version": 1}, "profile_refused": True}, {"profile_refused": True},
                                     {"profile": {"version": None}, "profile_refused": True},
                                     {"profile": {"version": 1}, "profile_refused": "maybe"},
                                     {"profile": {"version": "1"}, "profile_refused": True},
                                     {"profile": {"version": 1}, "profile_refused": None},
                                     {"profile": {"version": 1}, "profile_refused": 0},
                                     {"profile": [1], "profile_refused": True}, "odd", ["odd"], 1])
def test_a_refused_session_keeps_the_net_on(db, payload):
    _profile(db)
    db.sql(f"insert into kaibot.event (run_id, type, payload) values ({R}, 'session_start', '{json.dumps(payload)}')")
    _acts(db)


@pytest.mark.parametrize("payload", [{}, {"profile": {"version": 1}}, {"profile_refused": False},
                                     {"profile": {"version": 0}, "profile_refused": True}])
def test_a_clear_off_is_off(db, payload):
    _profile(db)
    db.sql(f"insert into kaibot.event (run_id, type, payload) values ({R}, 'session_start', '{json.dumps(payload)}')")
    db.beat(at("10:00"))
    assert db.tick(at("10:30")).startswith("net off") and _broker_calls(db) == []


def test_a_drill_by_hand_still_acts_and_a_beating_engine_is_alive(db):
    _profile(db)
    db.beat(at("10:00"))
    assert db.check(at("10:30"), force=True).endswith("reading the account")
    db.beat(at("10:31"))
    assert db.tick(at("10:31")).startswith("engine alive")


def test_it_may_be_applied_again_and_marks_the_two_live(db):
    db.file(M109)
    assert db.sql("select key from kaibot.run_profile_field where live order by key") == ["net_deadman", "net_watchdog"]


@pytest.mark.skipif(not PG, reason="set KAIBOT_TEST_PG")
def test_the_switch_on_the_real_profile_tables():
    psql(f"""insert into auth.users (id) values ('{OWNER}') on conflict do nothing;
      insert into kaibot.owner (user_id) values ('{OWNER}') on conflict do nothing;
      update kaibot.run set status = 'stopped' where status in ('scheduled', 'running', 'paused');""", role=None)
    p = do_save("custom", "nets-0109", {"net_watchdog": False}, confirm="turn off")
    do_save("custom", "nets-0109", {"net_deadman": False}, pid=p["id"], confirm="turn off")
    rid = psql(f"insert into kaibot.run (amount_usd, status, profile_id, profile_version) values (10000, 'running', "
               f"{p['id']}, 1) returning id;", role=None).stdout.strip()
    ask = "select kaibot.main_run_net_off('{}', {});"
    try:
        assert psql(ask.format("net_deadman", "now() + interval '1 day'"), role=None).stdout.strip() == "t"
        assert psql(ask.format("net_watchdog", "now() + interval '1 day'"), role=None).stdout.strip() == "f"
        # saved after that day's open: not in force, the version the run was started from is (audit 8, E8-1)
        assert psql(ask.format("net_deadman", "now() - interval '2 days'"), role=None).stdout.strip() == "f"
        assert psql(ask.format("net_watchdog", "now() - interval '2 days'"), role=None).stdout.strip() == "t"
        psql(f"update kaibot.run_profile set archived_at = now() where id = {p['id']};", role=None)
        assert psql(ask.format("net_deadman", "now() + interval '1 day'"), role=None).stdout.strip() == "f"
    finally:
        psql(f"update kaibot.run set status = 'stopped' where id = {rid};", role=None)
    assert psql(ask.format("net_deadman", "now() + interval '1 day'"), role=None).stdout.strip() == "f"
    assert "42501" in psql(ask.format("net_deadman", "now()"), check=False).stderr


