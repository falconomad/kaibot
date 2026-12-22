"""Migration 0102 (audit 6 B6-7, #1588): the push-notification path gets an alarm of its own.

Before 0102 a notification lost by `kaibot.notify_tick` (a handler error marks the outbox row done and only raises a
WARNING) or a delivery the sender never drained (notify-send down, its secrets missing) was seen by nothing. Now the
dead-man's check (Healthchecks) gets /fail while `kaibot.notify_outbox` has a row with an error in the last 24 h or
`kaibot.notify_delivery` has a delivery `pending` for more than 15 minutes: from the alert-only tick
(`kaibot.deadman_watch`, nights and weekends) and from the acting tick (`kaibot.deadman_tick`, 13:00-21:59 UTC on
weekdays), so it rings at any hour. The ping names the counts only, never a payload or an error text.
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
MIG = ROOT / "migrations"
M51 = MIG / "0051_deadman_alerts.sql"
M55 = MIG / "0055_kb_health_unregistered_event_alert.sql"
M57 = MIG / "0057_alarms_off_the_mac.sql"
M64 = MIG / "0064_watchdog_silent_alarm.sql"
M65 = MIG / "0065_bound_database_size.sql"
M93 = MIG / "0093_deadman_key_probe.sql"
M102 = next(MIG.glob("0102_*.sql"), MIG / "0102_notify_path_alarm.sql")
HC = "https://hc-ping.com/0b1c2d3e-test"
SAT = datetime(2026, 9, 19, 2, 0, tzinfo=UTC)  # outside the acting job's hours: deadman_watch pings
TUE_POST = datetime(2026, 9, 15, 20, 10, tzinfo=UTC)  # acting hours, market closed: deadman_tick pings
SECRET_PAYLOAD = "SECRET-PAYLOAD-TEXT"

# kaibot.notify_outbox and kaibot.notify_delivery as 0074 made them (the columns 0102 reads)
NOTIFY_TABLES = """
create table kaibot.notify_outbox (id bigint generated always as identity primary key, event_id bigint not null,
  type text not null, ts timestamptz not null, queued_at timestamptz not null default now(), done_at timestamptz,
  error text);
create table kaibot.notify_delivery (id bigint generated always as identity primary key, message_id bigint not null,
  device_id bigint not null, status text not null check (status in ('pending', 'sending', 'sent', 'failed', 'gone',
  'dry_run', 'expired')), not_before timestamptz not null default now(), attempts int not null default 0,
  claimed_at timestamptz, done_at timestamptz, http_status int, error text);
"""


def _sql(path: Path) -> str:
    return "\n".join(ln for ln in path.read_text().splitlines() if not ln.lstrip().startswith("--"))


def _body(path: Path, name: str) -> str:
    s = _sql(path)
    i = s.index(f"create or replace function {name}")
    return s[i:s.index("$$;", i)]


class Db(DeadmanDb):
    def alive(self, now) -> None:
        for p, st in (("engine", "open"), ("watchdog", "watching")):
            self.sql(f"insert into kaibot.heartbeat values ('{p}', '{(now - timedelta(seconds=5)).isoformat()}', "
                     f"'{json.dumps({'state': st})}') on conflict (process) do update set ts = excluded.ts, "
                     "detail = excluded.detail")

    def watch(self, now) -> str:
        return self.one(f"select kaibot.deadman_watch('{now.isoformat()}')")

    def tick(self, now) -> str:
        self.alive(now)
        out = self.one(f"select kaibot.deadman_tick('{now.isoformat()}')")
        # the keys answer 200, so the probe never colours the ping
        for i in self.sql("select id from net.calls where url like '%/v2/account' and not done"):
            self.sql(f"insert into net._http_response (id, status_code, content) values ({i}, 200, "
                     f"'{{\"status\": \"ACTIVE\"}}'); update net.calls set done = true where id = {i}")
        return out

    def pings(self) -> list[tuple[str, str]]:
        rows = [json.loads(r) for r in self.sql(
            "select row_to_json(c) from net.calls c where url like 'https://hc-ping.com/%' and not done order by id")]
        self.sql("update net.calls set done = true where url like 'https://hc-ping.com/%'")
        return [(c["url"].removeprefix(HC), (c["body"] or {}).get("msg", "")) for c in rows]

    def outbox_error(self, done_at) -> None:
        self.sql(f"insert into kaibot.notify_outbox (event_id, type, ts, done_at, error) values (1, 'halt', "
                 f"'{done_at.isoformat()}', '{done_at.isoformat()}', 'invalid input syntax for type numeric: "
                 f"\"{SECRET_PAYLOAD}\"')")

    def delivery(self, status: str, not_before) -> None:
        self.sql(f"insert into kaibot.notify_delivery (message_id, device_id, status, not_before, error) values "
                 f"(1, 1, '{status}', '{not_before.isoformat()}', '{SECRET_PAYLOAD}')")


def _new(tmp_path, with_0102: bool = True, notify_tables: bool = True) -> Db:
    d = Db(tmp_path / "pg")
    d.sql("create table kaibot.event (id bigint generated always as identity primary key, ts timestamptz not null "
          "default now(), run_id bigint, type text not null, payload jsonb not null, prev_hash text, "
          "hash text not null)")
    if notify_tables:
        d.sql(NOTIFY_TABLES)
    for f in (M51, M55, M57, M64, M65, M93, *((M102,) if with_0102 else ())):
        d.file(f)
    d.run(7)
    d.sql(f"insert into vault.decrypted_secrets values ('kaibot_deadman_healthchecks_url', '{HC}'), "
          "('kaibot_alpaca_paper_key_id', 'k'), ('kaibot_alpaca_paper_secret', 's') "
          "on conflict (name) do nothing")
    return d


@pytest.fixture
def db(tmp_path):
    d = _new(tmp_path)
    yield d
    d.stop()


# ---------------------------------------------------------------- the file
def test_b6_7_0102_starts_with_the_level_guard_and_is_additive():
    raw = M102.read_text()
    assert raw.index("if lvl > 102 then") < raw.index("create or replace function")
    s = _sql(M102).lower()
    assert not re.search(r"\b(drop|truncate|delete from|cron\.schedule|cron\.unschedule|insert into kaibot\.notify|"
                         r"update kaibot\.notify)\b", s)
    assert "hc-ping.com" not in s and " to anon" not in s and " to authenticated" not in s
    assert not re.findall(r"net\.http_(?!get\(url := base)", s.replace("kaibot.deadman_ping", ""))  # no new HTTP


def test_b6_7_the_ticks_are_the_old_ones_with_only_the_notify_check_added():
    for name, old in (("kaibot.deadman_watch", M65), ("kaibot.deadman_tick", M93)):
        before, after = _body(old, name), _body(M102, name)
        added = [ln for ln in after.splitlines() if ln not in set(before.splitlines())]
        removed = [ln for ln in before.splitlines() if ln not in set(after.splitlines())]
        assert len(added) <= 16, (name, added)
        assert len(removed) <= 3, (name, removed)
        assert not any(re.search(r"deadman_act\(|net\.http|deadman_check\(", ln) for ln in added), name


def test_b6_7_rights_the_check_is_for_the_ticks_only(db):
    for role in ("anon", "authenticated", "service_role"):
        assert db.one(f"select has_function_privilege('{role}', 'kaibot.notify_path_state(timestamptz)', "
                      "'execute')") == "f", role
    for role in ("anon", "authenticated"):
        for f in ("kaibot.deadman_watch(timestamptz)", "kaibot.deadman_tick(timestamptz)"):
            assert db.one(f"select has_function_privilege('{role}', '{f}', 'execute')") == "f", (role, f)


def test_b6_7_guard_refuses_over_older_ticks_and_a_rerun_is_harmless(tmp_path):
    d = Db(tmp_path / "pg")
    try:
        d.sql("create table kaibot.event (id bigint generated always as identity primary key, ts timestamptz "
              "not null default now(), run_id bigint, type text not null, payload jsonb not null, prev_hash text, "
              "hash text not null)")
        d.sql(NOTIFY_TABLES)
        for f in (M51, M55, M57, M64, M93):  # 0065's watch is missing
            d.file(f)
        with pytest.raises(RuntimeError, match="0102: kaibot.deadman_watch is not 0065"):
            d.file(M102)
        assert d.one("select to_regprocedure('kaibot.notify_path_state(timestamptz)') is null") == "t"
        for f in (M65, M102, M102):
            d.file(f)
    finally:
        d.stop()


# ---------------------------------------------------------------- the finding's scenario: the alert-only tick
def test_b6_7_an_outbox_error_in_the_last_day_is_a_fail(db):
    db.alive(SAT)
    db.outbox_error(SAT - timedelta(hours=3))
    db.watch(SAT)
    ((path, msg),) = db.pings()
    assert path == "/fail"
    assert "1 notification event failed in the last 24 h" in msg
    assert SECRET_PAYLOAD not in msg and "numeric" not in msg  # the count only, never the error text


def test_b6_7_a_delivery_pending_for_more_than_15_minutes_is_a_fail(db):
    db.alive(SAT)
    db.delivery("pending", SAT - timedelta(minutes=16))
    db.delivery("pending", SAT - timedelta(minutes=40))
    db.watch(SAT)
    ((path, msg),) = db.pings()
    assert path == "/fail" and "2 notification deliveries pending for more than 15 min" in msg
    assert SECRET_PAYLOAD not in msg


def test_b6_7_a_clean_outbox_is_no_fail(db):
    db.alive(SAT)
    db.outbox_error(SAT - timedelta(hours=25))  # older than a day
    db.sql(f"insert into kaibot.notify_outbox (event_id, type, ts, done_at) values (2, 'halt', '{SAT.isoformat()}', "
           f"'{SAT.isoformat()}')")  # handled without an error
    db.delivery("pending", SAT - timedelta(minutes=14))  # not yet 15 min
    db.delivery("pending", SAT + timedelta(hours=6))  # held for quiet hours
    for st in ("sent", "failed", "gone", "expired", "dry_run"):
        db.delivery(st, SAT - timedelta(hours=2))
    db.watch(SAT)
    ((path, msg),) = db.pings()
    assert path == "" and "notification" not in msg


def test_b6_7_a_clean_outbox_pings_success(db):
    db.alive(SAT)
    db.watch(SAT)
    ((path, msg),) = db.pings()
    assert path == "" and "alert-only tick" in msg


def test_b6_7_the_alarm_clears_when_the_sender_drains(db):
    db.alive(SAT)
    db.delivery("pending", SAT - timedelta(minutes=30))
    db.watch(SAT)
    assert [p for p, _ in db.pings()] == ["/fail"]
    db.sql("update kaibot.notify_delivery set status = 'sent'")
    db.alive(SAT + timedelta(minutes=1))
    db.watch(SAT + timedelta(minutes=1))
    assert [p for p, _ in db.pings()] == [""]


# ---------------------------------------------------------------- in acting hours: the acting tick
def test_b6_7_in_acting_hours_the_acting_tick_rings(db):
    assert db.tick(TUE_POST) == "market closed"
    assert [p for p, _ in db.pings()] == [""]  # clean: green
    db.outbox_error(TUE_POST)
    t = TUE_POST + timedelta(minutes=1)
    said = db.tick(t)
    assert said == "market closed; notifications"
    ((path, msg),) = db.pings()
    assert path == "/fail" and "1 notification event failed in the last 24 h" in msg and "(market closed)" in msg
    assert SECRET_PAYLOAD not in msg
    assert db.watch(t) == "the acting tick pings this minute" and db.pings() == []


def test_b6_7_the_check_never_stops_the_dead_man_and_fails_closed(tmp_path):
    """No notify tables (or any read error): the tick still runs and the ping says the check could not be read."""
    d = _new(tmp_path, notify_tables=False)
    try:
        d.alive(SAT)
        assert d.watch(SAT).startswith("alive")
        ((path, msg),) = d.pings()
        assert path == "/fail" and "notification check could not be read" in msg
        assert d.tick(TUE_POST).startswith("market closed")
        ((path, msg),) = d.pings()
        assert path == "/fail" and "notification check could not be read" in msg
    finally:
        d.stop()


def test_b6_7_before_0102_nothing_rang(tmp_path):
    """The finding: the same lost notification was green before 0102."""
    d = _new(tmp_path, with_0102=False)
    try:
        d.alive(SAT)
        d.outbox_error(SAT - timedelta(hours=1))
        d.delivery("pending", SAT - timedelta(hours=1))
        d.watch(SAT)
        assert [p for p, _ in d.pings()] == [""]
    finally:
        d.stop()
