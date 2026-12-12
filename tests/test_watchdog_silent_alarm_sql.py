"""Migration 0064 (v1 platforms audit G2, #1147): an alarm for a silent watchdog.

The dead-man's acting tick (`kaibot.deadman_tick`, 13:00-21:59 UTC weekdays) sends /fail when the engine is alive in a
session and the `watchdog` heartbeat is older than 180 s or missing. Outside a session, or while the engine itself is
down, the answer is 0057's. Throwaway local Postgres (tests/pg_harness.py), never Supabase.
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
M64 = ROOT / "migrations" / "0064_watchdog_silent_alarm.sql"
HC = "https://hc-ping.com/0b1c2d3e-test"
TUE_OPEN = datetime(2026, 9, 15, 15, 0, tzinfo=UTC)  # Tuesday 11:00 ET: the market is open
TUE_PRE = datetime(2026, 9, 15, 13, 10, tzinfo=UTC)  # Tuesday 09:10 ET: acting hours, market closed
SAT = datetime(2026, 9, 19, 2, 0, tzinfo=UTC)


def _sql(path: Path) -> str:
    return "\n".join(ln for ln in path.read_text().splitlines() if not ln.lstrip().startswith("--"))


def _tick_body(path: Path) -> str:
    s = _sql(path)
    i = s.index("create or replace function kaibot.deadman_tick")
    return s[i:s.index("$$;", i)]


class Db(DeadmanDb):
    def beat_as(self, process: str, ts, state: str) -> None:
        self.sql(f"insert into kaibot.heartbeat values ('{process}', '{ts.isoformat()}', "
                 f"'{json.dumps({'state': state})}') on conflict (process) do update set ts = excluded.ts, "
                 "detail = excluded.detail")

    def tick(self, now) -> str:
        return self.one(f"select kaibot.deadman_tick('{now.isoformat()}')")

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
    for f in (M51, M55, M57, M64):
        d.file(f)
    d.run(7)
    d.sql(f"insert into vault.decrypted_secrets values ('kaibot_deadman_healthchecks_url', '{HC}')")
    yield d
    d.stop()


# ---------------------------------------------------------------- the file
def test_0064_is_additive_and_leaves_everything_but_the_tick_alone():
    s = _sql(M64).lower()
    for f in ("deadman_check", "deadman_act", "engine_liveness", "deadman_watch", "kb_monitor_engine"):
        assert f"function kaibot.{f}(" not in s and f"function public.{f}(" not in s, f
    assert not re.search(r"\b(drop|truncate|delete from|cron\.schedule|cron\.unschedule)\b", s)
    assert "hc-ping.com" not in s and " to anon" not in s and " to authenticated" not in s


def test_0064s_tick_is_0057s_with_only_the_watchdog_branch_added():
    old, new = _tick_body(M57), _tick_body(M64)
    old_lines, new_lines = old.splitlines(), set(new.splitlines())
    ret_end = "                      else '' end;"  # 0057's last return line now continues with the watchdog part
    assert {ln for ln in old_lines if ln != ret_end} <= new_lines
    added = [ln for ln in new.splitlines() if ln not in set(old_lines)]
    assert len(added) <= 16 and not any(re.search(r"deadman_check|deadman_act|net\.http", ln) for ln in added)


def test_grants(db):
    for role in ("anon", "authenticated"):
        for f in ("kaibot.watchdog_liveness(timestamptz)", "kaibot.deadman_tick(timestamptz)"):
            assert db.one(f"select has_function_privilege('{role}', '{f}', 'execute')") == "f", (role, f)


# ---------------------------------------------------------------- the rule
def test_watchdog_liveness_alive_stale_missing(db):
    q = "select kaibot.watchdog_liveness('{}')->>'verdict'"
    assert db.one(q.format(TUE_OPEN.isoformat())) == "missing"
    db.beat_as("watchdog", TUE_OPEN - timedelta(seconds=180), "watching")
    assert db.one(q.format(TUE_OPEN.isoformat())) == "alive"
    assert db.one(q.format((TUE_OPEN + timedelta(seconds=1)).isoformat())) == "stale"


def test_in_a_session_a_live_engine_and_watchdog_are_green(db):
    db.beat_as("engine", TUE_OPEN - timedelta(seconds=20), "open")
    db.beat_as("watchdog", TUE_OPEN - timedelta(seconds=10), "watching")
    assert db.tick(TUE_OPEN) == "engine alive"
    assert db.pings() == [("", "kaibot dead-man: engine alive")]


def test_drill_watchdog_killed_in_a_session_pings_fail_after_180_s(db):
    """The watchdog dies at 15:00 UTC; the engine keeps beating. Green for three minutes, then /fail every minute."""
    db.beat_as("watchdog", TUE_OPEN, "watching")
    said = []
    for m in range(0, 6):
        now = TUE_OPEN + timedelta(minutes=m)
        db.beat_as("engine", now - timedelta(seconds=5), "open")
        said.append(db.tick(now))
    pings = db.pings()
    assert [p for p, _ in pings] == ["", "", "", "", "/fail", "/fail"]
    assert said[-1] == "engine alive; watchdog stale"
    assert "watchdog silent" in pings[-1][1] and "while the engine is alive in a session" in pings[-1][1]
    assert db.one("select count(*) from kaibot.halt") == "0"  # alert only: the dead-man did not act
    assert db.one("select count(*) from net.calls where url like '%alpaca%' and method <> 'GET'") == "0"
    db.beat_as("watchdog", TUE_OPEN + timedelta(minutes=6), "watching")  # started again: green at the next tick
    db.beat_as("engine", TUE_OPEN + timedelta(minutes=6), "open")
    assert db.tick(TUE_OPEN + timedelta(minutes=6)) == "engine alive"
    assert db.pings() == [("", "kaibot dead-man: engine alive")]


def test_no_watchdog_row_in_a_session_is_fail(db):
    db.beat_as("engine", TUE_OPEN - timedelta(seconds=5), "open")
    assert db.tick(TUE_OPEN) == "engine alive; watchdog missing"
    ((path, msg),) = db.pings()
    assert path == "/fail" and "no heartbeat row" in msg


def test_outside_a_session_a_silent_watchdog_changes_nothing(db):
    db.beat_as("engine", TUE_PRE - timedelta(seconds=5), "market_closed")
    db.beat_as("watchdog", TUE_PRE - timedelta(hours=3), "waiting")
    assert db.tick(TUE_PRE) == "market closed"
    assert db.pings() == [("", "kaibot dead-man: market closed")]
    assert db.watch(SAT) in ("stale", "alive")  # the alert-only tick is 0057's: it never reads the watchdog
    assert all("watchdog" not in m for _, m in db.pings())


def test_a_stale_engine_keeps_its_own_alarm(db):
    db.beat_as("engine", TUE_PRE - timedelta(hours=5), "market_closed")
    assert db.tick(TUE_PRE) == "market closed; stale"
    ((path, msg),) = db.pings()
    assert path == "/fail" and "silent" in msg and "watchdog" not in msg


def test_a_failing_watchdog_read_never_stops_the_tick(db):
    db.sql("alter function kaibot.watchdog_liveness(timestamptz) rename to watchdog_liveness_gone")
    db.beat_as("engine", TUE_OPEN - timedelta(seconds=5), "open")
    assert db.tick(TUE_OPEN) == "engine alive"
    assert db.pings() == [("", "kaibot dead-man: engine alive")]  # 0057's answer
