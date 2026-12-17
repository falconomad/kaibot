"""Migration 0093 (audit 6 B6-1, #1517; W6-3, #1577): the dead-man proves its paper keys once a day.

Before 0093 the Vault pair was used for the first time only once the engine was silent; a refused pair (401) left
the dead-man doing nothing while Healthchecks said "acting" and the Health page said "armed". Now the tick queues a
read-only GET /v2/account with the pair (once a day; every 30 minutes while it is not answered 200), a 401/403 is a
/fail every minute and one dead-man halt row per session, and `public.kb_deadman_state()` gives the Health page a
`ready` that needs proven keys, both schedules active and a recent successful run.
Throwaway local Postgres (tests/pg_harness.py), never Supabase.
"""

from __future__ import annotations

import json
import re
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "unit"))
from pg_harness import DeadmanDb  # noqa: E402
from test_order_manager import venue  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
M51 = ROOT / "migrations" / "0051_deadman_alerts.sql"
M55 = ROOT / "migrations" / "0055_kb_health_unregistered_event_alert.sql"
M57 = ROOT / "migrations" / "0057_alarms_off_the_mac.sql"
M64 = ROOT / "migrations" / "0064_watchdog_silent_alarm.sql"
M93 = ROOT / "migrations" / "0093_deadman_key_probe.sql"
HC = "https://hc-ping.com/0b1c2d3e-test"
TUE_OPEN = datetime(2026, 9, 15, 15, 0, tzinfo=UTC)  # Tuesday 11:00 ET: the market is open
TUE_POST = datetime(2026, 9, 15, 20, 10, tzinfo=UTC)  # Tuesday 16:10 ET: acting hours, market closed
OWNER = "00000000-0000-0000-0000-00000000000a"


def _sql(path: Path) -> str:
    return "\n".join(ln for ln in path.read_text().splitlines() if not ln.lstrip().startswith("--"))


def _tick_body(path: Path) -> str:
    s = _sql(path)
    i = s.index("create or replace function kaibot.deadman_tick")
    return s[i:s.index("$$;", i)]


class Db(DeadmanDb):
    def beat_as(self, process: str, ts, state: str = "open") -> None:
        self.sql(f"insert into kaibot.heartbeat values ('{process}', '{ts.isoformat()}', "
                 f"'{json.dumps({'state': state})}') on conflict (process) do update set ts = excluded.ts, "
                 "detail = excluded.detail")

    def alive(self, now) -> None:
        self.beat_as("engine", now - timedelta(seconds=5))
        self.beat_as("watchdog", now - timedelta(seconds=5), "watching")

    def tick(self, now) -> str:
        return self.one(f"select kaibot.deadman_tick('{now.isoformat()}')")

    def pings(self) -> list[tuple[str, str]]:
        rows = [json.loads(r) for r in self.sql(
            "select row_to_json(c) from net.calls c where url like 'https://hc-ping.com/%' and not done order by id")]
        self.sql("update net.calls set done = true where url like 'https://hc-ping.com/%'")
        return [(c["url"].removeprefix(HC), (c["body"] or {}).get("msg", "")) for c in rows]

    def account_reads(self) -> list[int]:
        return [int(x) for x in self.sql("select id from net.calls where url like '%/v2/account' and not done "
                                         "order by id")]

    def answer_account(self, status: int, body: str = '{"status": "ACTIVE", "cash": "1"}') -> int:
        """Alpaca's answer to every queued account read; returns how many there were."""
        ids = self.account_reads()
        for i in ids:
            self.sql(f"insert into net._http_response (id, status_code, content) values ({i}, {status}, "
                     f"'{body}'); update net.calls set done = true where id = {i}")
        return len(ids)

    def state(self, now) -> str:
        return self.one(f"select kaibot.deadman_key_state('{now.isoformat()}')->>'verdict'")


@pytest.fixture
def db(tmp_path):
    d = Db(tmp_path / "pg")
    d.sql("create table kaibot.event (id bigint generated always as identity primary key, ts timestamptz not null "
          "default now(), run_id bigint, type text not null, payload jsonb not null, prev_hash text, "
          "hash text not null)")
    for f in (M51, M55, M57, M64, M93):
        d.file(f)
    d.run(7)
    d.sql(f"insert into vault.decrypted_secrets values ('kaibot_deadman_healthchecks_url', '{HC}')")
    yield d
    d.stop()


# ---------------------------------------------------------------- the file
def test_b6_1_0093_is_additive_and_leaves_the_acting_code_alone():
    s = _sql(M93).lower()
    for f in ("deadman_check", "deadman_act", "engine_liveness", "deadman_watch", "watchdog_liveness"):
        assert f"function kaibot.{f}(" not in s, f
    assert "function public.kb_health(" not in s  # kb_health stays 0084's (other files add its event types)
    assert not re.search(r"\b(drop|truncate|delete from|cron\.schedule|cron\.unschedule)\b", s)
    assert "hc-ping.com" not in s and " to anon" not in s
    assert re.findall(r"net\.http_(\w+)", s) == ["get"]  # one read, never an order
    assert "base || '/v2/account'" in s and "paper-api.alpaca.markets" in s and "api.alpaca.markets'" not in \
        s.replace("paper-api.alpaca.markets'", "")


def test_b6_1_0093s_tick_is_0064s_with_only_the_key_branches_added():
    old, new = _tick_body(M64), _tick_body(M93)
    ret_end = "                      else '' end;"  # 0064's last return line now continues with the keys part
    assert {ln for ln in old.splitlines() if ln != ret_end} <= set(new.splitlines())
    added = [ln for ln in new.splitlines() if ln not in set(old.splitlines())]
    assert len(added) <= 40 and not any(re.search(r"kaibot\.deadman_act\(|net\.http", ln) for ln in added)


def test_b6_1_grants_and_the_probe_table_is_closed(db):
    for role in ("anon", "authenticated"):
        for f in ("kaibot.deadman_key_state(timestamptz)", "kaibot.deadman_key_probe_step(timestamptz)",
                  "kaibot.deadman_tick(timestamptz)"):
            assert db.one(f"select has_function_privilege('{role}', '{f}', 'execute')") == "f", (role, f)
    assert db.one("select has_function_privilege('anon', 'public.kb_deadman_state()', 'execute')") == "f"
    assert db.one("select has_function_privilege('authenticated', 'public.kb_deadman_state()', 'execute')") == "t"
    for role in ("anon", "authenticated", "service_role"):
        assert db.one(f"select has_table_privilege('{role}', 'kaibot.deadman_key_probe', 'select')") == "f", role
    cols = db.sql("select column_name from information_schema.columns where table_schema = 'kaibot' "
                  "and table_name = 'deadman_key_probe' order by ordinal_position")
    assert cols == ["id", "ts", "req", "state", "status_code", "account_status", "settled_at"]  # no key, no body


def test_b6_1_guard_refuses_over_an_older_tick(tmp_path):
    d = Db(tmp_path / "pg")
    try:
        d.sql("create table kaibot.event (id bigint generated always as identity primary key, ts timestamptz "
              "not null default now(), run_id bigint, type text not null, payload jsonb not null, prev_hash text, "
              "hash text not null)")
        for f in (M51, M55, M57):
            d.file(f)
        with pytest.raises(RuntimeError, match="0093: kaibot.deadman_tick is not 0064"):
            d.file(M93)
        assert d.one("select to_regclass('kaibot.deadman_key_probe') is null") == "t"
        for f in (M64, M93, M93):  # in order, and a re-run of 0093 is harmless
            d.file(f)
    finally:
        d.stop()


# ---------------------------------------------------------------- the finding's scenario
def test_b6_1_stale_keys_alarm_while_the_engine_is_alive(db):
    """The paper account was reset and Vault still holds the old pair. The engine is alive: before 0093 every minute
    was green. Now the first tick reads the account; a 401 is a /fail at the next minute and every minute after,
    with one dead-man halt row, until a probe is answered 200."""
    now = TUE_OPEN
    db.alive(now)
    assert db.tick(now) == "engine alive"
    assert len(db.account_reads()) == 1
    assert db.pings() == [("", "kaibot dead-man: engine alive")]  # pending: no alarm yet
    assert db.answer_account(401, '{"message": "unauthorized."}') == 1
    now += timedelta(minutes=1)
    db.alive(now)
    assert db.tick(now) == "engine alive; keys refused"
    ((path, msg),) = db.pings()
    assert path == "/fail" and "refused the dead-man's paper keys" in msg and "HTTP 401" in msg
    assert db.sql("select reason from kaibot.halt where kind = 'deadman'")[0].startswith(
        "the broker refused the dead-man's paper keys (HTTP 401")
    for _ in range(3):  # red every minute, one halt row per session
        now += timedelta(minutes=1)
        db.alive(now)
        assert db.tick(now).endswith("keys refused")
        assert [p for p, _ in db.pings()] == ["/fail"]
    assert db.one("select count(*) from kaibot.halt where kind = 'deadman'") == "1"
    assert db.account_reads() == []  # no retry within 30 minutes
    # the owner stores the right pair; the retry 30 minutes after the refused probe is answered 200: green again
    now = TUE_OPEN + timedelta(minutes=31)
    db.alive(now)
    db.tick(now)
    db.pings()
    assert db.answer_account(200) == 1
    now += timedelta(minutes=1)
    db.alive(now)
    assert db.tick(now) == "engine alive"
    assert db.pings() == [("", "kaibot dead-man: engine alive")]
    assert db.one("select state || ' ' || status_code || ' ' || account_status from kaibot.deadman_key_probe "
                  "order by id desc limit 1") == "ok 200 ACTIVE"


def test_b6_1_good_keys_are_probed_once_a_day(db):
    now = TUE_POST
    db.alive(now)
    db.tick(now)
    db.answer_account(200)
    for m in range(1, 30):
        db.alive(now + timedelta(minutes=m))
        assert db.tick(now + timedelta(minutes=m)) == "market closed"
    assert db.account_reads() == []
    assert db.state(now + timedelta(minutes=30)) == "ok"
    nxt = datetime(2026, 9, 16, 16, 30, tzinfo=UTC)  # 20 h 20 min later
    db.alive(nxt)
    db.tick(nxt)
    assert len(db.account_reads()) == 1
    db.answer_account(200)
    db.alive(nxt + timedelta(minutes=1))
    db.tick(nxt + timedelta(minutes=1))
    assert db.state(datetime(2026, 9, 20, 16, 29, tzinfo=UTC)) == "ok"  # 4 days covers a long weekend
    assert db.state(datetime(2026, 9, 20, 16, 31, tzinfo=UTC)) == "pending"  # too old to count, no probe since


def test_b6_1_a_probe_never_answered_for_two_hours_is_an_alarm(db):
    now = TUE_OPEN
    for m in range(0, 125):
        t = now + timedelta(minutes=m)
        db.alive(t)
        said = db.tick(t)
    assert said == "engine alive; keys unproven"
    path, msg = db.pings()[-1]
    assert path == "/fail" and "has not confirmed the dead-man's paper keys" in msg
    assert db.one("select count(*) from kaibot.deadman_key_probe") == "5"  # retried every 30 minutes
    assert db.one("select count(*) from kaibot.halt") == "0"  # an unanswered read is no proof of a bad key


def test_b6_1_a_server_error_is_not_a_refused_key(db):
    db.alive(TUE_OPEN)
    db.tick(TUE_OPEN)
    db.answer_account(503, '<html>busy</html>')
    db.alive(TUE_OPEN + timedelta(minutes=1))
    assert db.tick(TUE_OPEN + timedelta(minutes=1)) == "engine alive"
    assert db.one("select state from kaibot.deadman_key_probe") == "unanswered"


def test_b6_1_an_expired_pass_is_cannot_act_not_acting(db):
    """The engine is silent and the broker refuses the pair: the pass expires. The ping no longer says "acting", and
    one halt row says the dead-man could not act."""
    b, _ = venue()
    db.beat_as("engine", TUE_OPEN - timedelta(minutes=30))
    db.tick(TUE_OPEN)
    db.pings()
    for i in [int(x) for x in db.sql("select id from net.calls where url like '%alpaca%' and not done")]:
        db.sql(f"insert into net._http_response (id, status_code, content) values ({i}, 401, "
               "'{\"message\": \"unauthorized.\"}'); update net.calls set done = true where id = " + str(i))
    said = db.tick(TUE_OPEN + timedelta(minutes=1))
    assert said.startswith("pass expired: the broker did not answer") and said.endswith("keys refused")
    msgs = [m for _, m in db.pings()]
    assert all("acting" not in m for m in msgs) and "could not act" in msgs[0]
    reasons = db.sql("select reason from kaibot.halt where kind = 'deadman' order by id")
    assert any(r.startswith("engine silent but the dead-man could not act") for r in reasons)
    assert any(r.startswith("the broker refused the dead-man's paper keys") for r in reasons)
    assert db.one("select count(*) from net.calls where url like '%alpaca%' and method <> 'GET'") == "0"
    del b


def test_b6_1_no_keys_queues_no_probe_and_stays_the_no_keys_alarm(db):
    db.sql("delete from vault.decrypted_secrets where name = 'kaibot_alpaca_paper_secret'")
    db.alive(TUE_POST)
    assert db.tick(TUE_POST) == "market closed; no paper keys in Vault"
    assert db.account_reads() == []
    ((path, msg),) = db.pings()
    assert path == "/fail" and "no Alpaca paper keys in Vault" in msg


def test_b6_1_a_broken_probe_never_stops_the_dead_man(db):
    db.sql("alter table kaibot.deadman_key_probe rename to deadman_key_probe_gone")
    db.alive(TUE_OPEN)
    assert db.tick(TUE_OPEN) == "engine alive"
    assert db.pings() == [("", "kaibot dead-man: engine alive")]


# ---------------------------------------------------------------- W6-3: kb_deadman_state for the Health page
@pytest.fixture
def owner_db(db):
    db.sql("alter table cron.job add column if not exists active boolean default true; "
           "create table cron.job_run_details (runid bigserial primary key, jobid bigint, status text, "
           "return_message text, start_time timestamptz); "
           "create function kaibot.is_owner() returns boolean language sql stable as $f$ select true $f$;")
    return db


def _state(db) -> dict:
    return json.loads(db.one("select public.kb_deadman_state()"))


def _run(db, job: str, status: str, ago_min: int) -> None:
    db.sql(f"insert into cron.job_run_details (jobid, status, return_message, start_time) select jobid, '{status}', "
           f"'1 row', now() - interval '{ago_min} minutes' from cron.job where jobname = '{job}'")


def test_w6_3_ready_needs_proven_keys_active_schedules_and_a_recent_good_run(owner_db):
    db = owner_db
    assert sorted(db.sql("select jobname from cron.job")) == ["kaibot_deadman", "kaibot_deadman_watch"]
    s = _state(db)
    assert s["ready"] is False and s["expected_jobs"] == 2 and s["active_jobs"] == 2
    assert "its paper keys are not checked yet" in s["problems"] and "it has not run yet" in s["problems"]
    db.sql("insert into kaibot.deadman_key_probe (ts, state, status_code, settled_at) values (now(), 'ok', 200, now())")
    _run(db, "kaibot_deadman_watch", "succeeded", 1)
    s = _state(db)
    assert s["ready"] is True and s["problems"] == [] and s["keys"]["verdict"] == "ok"
    # each part alone turns it off, and says which
    db.sql("update cron.job set active = false where jobname = 'kaibot_deadman'")
    assert _state(db)["problems"] == ["its acting schedule is off or missing"]
    db.sql("update cron.job set active = true")
    _run(db, "kaibot_deadman", "failed", 0)
    assert _state(db)["problems"] == ["its last run failed"]
    _run(db, "kaibot_deadman", "succeeded", -1)
    assert _state(db)["ready"] is True
    db.sql("insert into kaibot.deadman_key_probe (ts, state, status_code, settled_at) "
           "values (now(), 'refused', 401, now())")
    assert _state(db)["problems"] == ["the broker refused its paper keys"]


def test_w6_3_an_old_last_run_is_not_ready(owner_db):
    db = owner_db
    db.sql("insert into kaibot.deadman_key_probe (ts, state, status_code, settled_at) values (now(), 'ok', 200, now())")
    _run(db, "kaibot_deadman_watch", "succeeded", 30)
    assert _state(db)["problems"] == ["it has not run in the last 10 minutes"]
