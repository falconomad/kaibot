"""Migration 0065 (v1 platforms audit G4, #1148): bound the database size.

- `kaibot.trim_operational_logs()`, nightly (`kaibot_trim_logs`, 07:17 UTC): `cron.job_run_details` older than 7 days
  and `kaibot.deadman_pass` older than 30 days; no research or audit table.
- `kaibot.deadman_watch()` (0057's alert-only tick) sends /fail above `kaibot.db_size_limit_bytes()` (350 MB).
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

ROOT = Path(__file__).resolve().parents[1]
M51 = ROOT / "migrations" / "0051_deadman_alerts.sql"
M55 = ROOT / "migrations" / "0055_kb_health_unregistered_event_alert.sql"
M57 = ROOT / "migrations" / "0057_alarms_off_the_mac.sql"
M65 = ROOT / "migrations" / "0065_bound_database_size.sql"
HC = "https://hc-ping.com/0b1c2d3e-test"
SAT = datetime(2026, 9, 19, 2, 0, tzinfo=UTC)  # outside the acting job's hours
TUE_OPEN = datetime(2026, 9, 15, 15, 0, tzinfo=UTC)


def _sql(path: Path) -> str:
    return "\n".join(ln for ln in path.read_text().splitlines() if not ln.lstrip().startswith("--"))


def _body(path: Path, name: str) -> str:
    s = _sql(path)
    i = s.index(f"create or replace function {name}")
    return s[i:s.index("$$;", i)]


class Db(DeadmanDb):
    def beat_state(self, ts, state: str) -> None:
        self.sql(f"insert into kaibot.heartbeat values ('engine', '{ts.isoformat()}', "
                 f"'{json.dumps({'state': state})}') on conflict (process) do update set ts = excluded.ts, "
                 "detail = excluded.detail")

    def watch(self, now) -> str:
        return self.one(f"select kaibot.deadman_watch('{now.isoformat()}')")

    def pings(self) -> list[tuple[str, str]]:
        rows = [json.loads(r) for r in self.sql(
            "select row_to_json(c) from net.calls c where url like 'https://hc-ping.com/%' and not done order by id")]
        self.sql("update net.calls set done = true where url like 'https://hc-ping.com/%'")
        return [(c["url"].removeprefix(HC), (c["body"] or {}).get("msg", "")) for c in rows]


@pytest.fixture
def db(tmp_path):
    d = Db(tmp_path / "pg")
    d.sql("create table kaibot.event (id bigint generated always as identity primary key, ts timestamptz not null "
          "default now(), run_id bigint, type text not null, payload jsonb not null, prev_hash text, "
          "hash text not null)")
    # pg_cron's run log, as Supabase has it (the columns the trim reads)
    d.sql("create table cron.job_run_details (runid bigserial primary key, jobid bigint, status text, "
          "start_time timestamptz, end_time timestamptz)")
    for f in (M51, M55, M57, M65):
        d.file(f)
    d.run(7)
    d.sql(f"insert into vault.decrypted_secrets values ('kaibot_deadman_healthchecks_url', '{HC}')")
    yield d
    d.stop()


# ---------------------------------------------------------------- the file
def test_0065_trims_only_the_two_operational_logs():
    s = _sql(M65).lower()
    deletes = re.findall(r"delete from ([a-z_.]+)", s)
    assert deletes == ["cron.job_run_details", "kaibot.deadman_pass"]
    assert not re.search(r"\b(drop|truncate)\b", s)
    for f in ("deadman_check", "deadman_act", "deadman_tick", "engine_liveness", "kb_monitor_engine"):
        assert f"function kaibot.{f}(" not in s and f"function public.{f}(" not in s, f
    assert "hc-ping.com" not in s and " to anon" not in s and " to authenticated" not in s
    assert "select cron.schedule('kaibot_trim_logs', '17 7 * * *', 'select kaibot.trim_operational_logs()');" in s
    assert "interval '7 days'" in s and "interval '30 days'" in s


def test_0065s_watch_is_0057s_with_only_the_size_branch_added():
    old, new = _body(M57, "kaibot.deadman_watch"), _body(M65, "kaibot.deadman_watch")
    changed = {"  return l->>'verdict';",  # now also names the size
               "  if l->>'verdict' in ('alive', 'planned_stop') then"}  # now an elsif after the size branch
    assert {ln for ln in old.splitlines() if ln not in changed} <= set(new.splitlines())
    assert "  elsif l->>'verdict' in ('alive', 'planned_stop') then" in new.splitlines()
    added = [ln for ln in new.splitlines() if ln not in set(old.splitlines())]
    assert len(added) <= 12 and not any(re.search(r"deadman_check|deadman_act|net\.http", ln) for ln in added)


def test_jobs_and_grants(db):
    assert db.sql("select jobname || ' | ' || schedule || ' | ' || command from cron.job order by jobname") == [
        "kaibot_deadman | * 13-21 * * 1-5 | select kaibot.deadman_tick()",
        "kaibot_deadman_watch | * * * * * | select kaibot.deadman_watch()",
        "kaibot_trim_logs | 17 7 * * * | select kaibot.trim_operational_logs()"]
    for role in ("anon", "authenticated", "service_role"):
        assert db.one(f"select has_function_privilege('{role}', "
                      "'kaibot.trim_operational_logs(timestamptz)', 'execute')") == "f"
    for role in ("anon", "authenticated"):
        for f in ("kaibot.db_size()", "kaibot.deadman_watch(timestamptz)", "kaibot.db_size_limit_bytes()"):
            assert db.one(f"select has_function_privilege('{role}', '{f}', 'execute')") == "f", (role, f)


# ---------------------------------------------------------------- the trim
def test_the_trim_keeps_a_week_of_cron_runs_and_a_month_of_dead_man_passes(db):
    now = datetime(2026, 12, 12, 7, 17, tzinfo=UTC)
    for days in (1, 6, 8, 40):
        t = (now - timedelta(days=days)).isoformat()
        db.sql(f"insert into cron.job_run_details (jobid, status, start_time, end_time) values (1, 'succeeded', "
               f"'{t}', '{t}')")
    db.sql("insert into cron.job_run_details (jobid, status, start_time, end_time) values "
           f"(1, 'running', '{(now - timedelta(days=9)).isoformat()}', null)")  # never ended: not touched
    for days in (2, 29, 31, 90):
        t = now - timedelta(days=days)
        db.sql("insert into kaibot.deadman_pass (ts, session, req_positions, req_orders, state) values "
               f"('{t.isoformat()}', '{t.date()}', 1, 2, 'done')")
    events = db.one("select count(*) from kaibot.event")
    halts = db.one("select count(*) from kaibot.halt")
    assert db.one(f"select kaibot.trim_operational_logs('{now.isoformat()}')") == (
        "trimmed: 2 cron runs, 2 dead-man passes")
    assert db.sql("select extract(day from now_ - end_time)::int from cron.job_run_details, "
                  f"(select '{now.isoformat()}'::timestamptz as now_) n where end_time is not null "
                  "order by end_time desc") == ["1", "6"]
    assert db.one("select count(*) from cron.job_run_details where end_time is null") == "1"
    assert db.one("select count(*) from kaibot.deadman_pass") == "2"
    assert db.one("select count(*) from kaibot.event") == events and db.one("select count(*) from kaibot.halt") == halts
    assert db.one(f"select kaibot.trim_operational_logs('{now.isoformat()}')") == (
        "trimmed: 0 cron runs, 0 dead-man passes")


# ---------------------------------------------------------------- the size alarm
def test_below_the_limit_the_watch_tick_is_0057s(db):
    assert json.loads(db.one("select kaibot.db_size()"))["over"] is False
    assert json.loads(db.one("select kaibot.db_size()"))["limit"] == 350 * 1024 * 1024
    db.beat_state(SAT - timedelta(seconds=30), "market_closed")
    assert db.watch(SAT) == "alive"
    ((path, msg),) = db.pings()
    assert path == "" and "engine alive" in msg


def test_above_the_limit_the_watch_tick_sends_fail_with_the_size(db):
    db.sql("create or replace function kaibot.db_size_limit_bytes() returns bigint language sql immutable "
           "as $$ select 1::bigint $$")  # any real database is above 1 byte
    db.beat_state(SAT - timedelta(seconds=30), "market_closed")
    assert db.watch(SAT) == "alive; database size"
    ((path, msg),) = db.pings()
    assert path == "/fail" and "database is" in msg and "above the 0 MB alarm" in msg and "engine alive" in msg
    db.beat_state(TUE_OPEN - timedelta(minutes=30), "open")  # inside the acting hours the watch tick stays quiet
    assert db.watch(TUE_OPEN) == "the acting tick pings this minute" and db.pings() == []
    assert db.one("select count(*) from kaibot.halt") == "0"


def test_a_failing_size_read_never_stops_the_tick(db):
    db.sql("alter function kaibot.db_size() rename to db_size_gone")
    db.beat_state(SAT - timedelta(seconds=30), "market_closed")
    assert db.watch(SAT) == "alive"
    assert [p for p, _ in db.pings()] == [""]
