"""Migration 0057 (third audit 10D.1, #852; O-17 and O-18, second halves): alarms that do not need the Mac.

- `kaibot.engine_liveness()`: "alive" means a fresh heartbeat AND not `error` for 180 s; a stale heartbeat after a
  recorded planned stop is `planned_stop` (no page); otherwise stale or missing is down.
- `kaibot.deadman_watch()`, the alert-only tick every minute at all hours: keeps the error mark, pings the dead-man's
  own Healthchecks check outside the acting job's hours (13:00-21:59 UTC weekdays), never acts.
- `kaibot.deadman_tick()` (0055's): where it pinged success, a down verdict is now `/fail`.
- `public.kb_monitor_engine(key)`: the outside watcher's narrow read, for a registered key only (anon may call it).
- `public.kb_planned_stop(action, until, note)`: service_role only.

The ticket's checks, as drills: an unplanned 25-minute stop on a Saturday pings /fail and a planned one does not
(`test_drill_saturday_*`); an engine failing every pass for five minutes makes the dead-man send /fail
(`test_drill_failing_every_pass_*`). Throwaway local Postgres (tests/pg_harness.py), never Supabase.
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
HC = "https://hc-ping.com/0b1c2d3e-test"
SAT = datetime(2026, 9, 19, 2, 0, tzinfo=UTC)  # Saturday 02:00 UTC: outside the acting job's hours
TUE_OPEN = datetime(2026, 9, 15, 15, 0, tzinfo=UTC)  # Tuesday 11:00 ET: the market is open
TUE_PRE = datetime(2026, 9, 15, 13, 10, tzinfo=UTC)  # Tuesday 09:10 ET: acting hours, market closed
KEY = "k" * 40


def _sql(path: Path) -> str:
    return "\n".join(ln for ln in path.read_text().splitlines() if not ln.lstrip().startswith("--"))


class Db(DeadmanDb):
    def beat_state(self, ts, state: str) -> None:
        self.sql(f"insert into kaibot.heartbeat values ('engine', '{ts.isoformat()}', "
                 f"'{json.dumps({'state': state})}') on conflict (process) do update set ts = excluded.ts, "
                 "detail = excluded.detail")

    def watch(self, now) -> str:
        return self.one(f"select kaibot.deadman_watch('{now.isoformat()}')")

    def tick(self, now) -> str:
        return self.one(f"select kaibot.deadman_tick('{now.isoformat()}')")

    def live(self, now) -> dict:
        return json.loads(self.one(f"select kaibot.engine_liveness('{now.isoformat()}')"))

    def planned(self, ts, until=None) -> None:
        u = "null" if until is None else f"'{until.isoformat()}'"
        self.sql(f"insert into kaibot.planned_stop (ts, until, note) values ('{ts.isoformat()}', {u}, 'test')")

    def pings(self) -> list[tuple[str, str]]:
        rows = [json.loads(r) for r in self.sql(
            "select row_to_json(c) from net.calls c where url like 'https://hc-ping.com/%' and not done order by id")]
        self.sql("update net.calls set done = true where url like 'https://hc-ping.com/%'")
        return [(c["url"].removeprefix(HC), (c["body"] or {}).get("msg", "")) for c in rows]

    def as_role(self, role: str, q: str) -> list[str]:
        return self.sql(f"set role {role};\n{q}")


@pytest.fixture
def db(tmp_path):
    d = Db(tmp_path / "pg")
    d.sql("create table kaibot.event (id bigint generated always as identity primary key, ts timestamptz not null "
          "default now(), run_id bigint, type text not null, payload jsonb not null, prev_hash text, "
          "hash text not null)")
    d.file(M51)
    d.file(M55)
    d.file(M57)
    d.run(7)
    d.sql(f"insert into vault.decrypted_secrets values ('kaibot_deadman_healthchecks_url', '{HC}')")
    yield d
    d.stop()


# ---------------------------------------------------------------- the file
def test_0057_is_additive_and_leaves_the_acting_path_alone():
    s = _sql(M57).lower()
    assert "function kaibot.deadman_check" not in s and "function kaibot.deadman_act" not in s
    assert not re.search(r"\b(drop|truncate|delete from)\b", s)
    assert "cron.schedule('kaibot_deadman'," not in s  # the acting job keeps 0019's schedule
    assert "select cron.schedule('kaibot_deadman_watch', '* * * * *', 'select kaibot.deadman_watch()');" in s
    assert "hc-ping.com" not in s  # the URL lives in Vault only
    assert s.count(" to anon") == 1  # only the watcher's narrow read


def test_0057s_tick_is_0055s_with_only_the_liveness_branch_added():
    def body(path):
        s = _sql(path)
        i = s.index("create or replace function kaibot.deadman_tick")
        return s[i:s.index("$$;", i)]

    old, new = body(M55), body(M57)
    added = [ln for ln in new.splitlines() if ln not in set(old.splitlines())]
    ret = "  return said || case when keys < 2 and said <> 'no keys' then '; no paper keys in Vault' else '' end;"
    kept = set(new.splitlines()) | {ret}  # 0057 only appends the down verdict to the return value
    assert set(old.splitlines()) <= kept  # every other line of 0055's tick is kept
    assert len(added) <= 20 and not any(re.search(r"deadman_check|deadman_act|net\.http", ln) for ln in added)


def test_the_jobs_and_the_grants(db):
    assert db.sql("select jobname || ' | ' || schedule || ' | ' || command from cron.job order by jobname") == [
        "kaibot_deadman | * 13-21 * * 1-5 | select kaibot.deadman_tick()",
        "kaibot_deadman_watch | * * * * * | select kaibot.deadman_watch()"]
    priv = "select has_function_privilege('{r}', '{f}', 'execute')"
    assert db.one(priv.format(r="anon", f="public.kb_monitor_engine(text)")) == "t"
    for role in ("anon", "authenticated"):
        for f in ("public.kb_planned_stop(text, timestamptz, text)", "kaibot.engine_liveness(timestamptz)",
                  "kaibot.deadman_watch(timestamptz)", "kaibot.monitor_key_add(text)"):
            assert db.one(priv.format(r=role, f=f)) == "f", (role, f)
        for t in ("kaibot.monitor_key", "kaibot.planned_stop"):
            assert db.one(f"select has_table_privilege('{role}', '{t}', 'select')") == "f"
    assert db.one(priv.format(r="service_role", f="public.kb_planned_stop(text, timestamptz, text)")) == "t"
    assert db.one(priv.format(r="service_role", f="kaibot.monitor_key_add(text)")) == "f"


# ---------------------------------------------------------------- the liveness rule
def test_liveness_alive_stale_missing(db):
    assert db.live(SAT)["verdict"] == "missing"
    db.beat_state(SAT - timedelta(seconds=30), "market_closed")
    assert db.live(SAT)["verdict"] == "alive"
    assert db.live(SAT + timedelta(minutes=4))["verdict"] == "stale"


def test_an_error_state_is_down_only_after_180_s(db):
    t = SAT
    db.beat_state(t, "error")
    assert db.watch(t) == "alive"  # first seen now: not yet down
    db.beat_state(t + timedelta(minutes=2), "error")
    assert db.watch(t + timedelta(minutes=2)) == "alive"
    db.beat_state(t + timedelta(minutes=3), "error")
    assert db.watch(t + timedelta(minutes=3)) == "error"
    db.beat_state(t + timedelta(minutes=4), "market_closed")  # a clean pass: alive again, the mark is cleared
    assert db.watch(t + timedelta(minutes=4)) == "alive"
    assert db.one("select since is null from kaibot.deadman_mark where name = 'engine_error'") == "t"


def test_a_planned_stop_is_not_down_until_it_runs_out_and_a_later_start_ends_it(db):
    db.beat_state(SAT, "stopped")
    db.planned(SAT - timedelta(seconds=40), until=SAT + timedelta(hours=2))
    assert db.live(SAT + timedelta(minutes=30))["verdict"] == "planned_stop"
    assert db.live(SAT + timedelta(hours=3))["verdict"] == "stale"  # ran out
    db.beat_state(SAT + timedelta(hours=1), "market_closed")  # started again, then died: the old stop is not used
    assert db.live(SAT + timedelta(hours=1, minutes=30))["verdict"] == "stale"


def test_planned_stop_clear(db):
    db.beat_state(SAT, "stopped")
    db.sql("select public.kb_planned_stop('stop', null, 'hold')")
    db.sql(f"update kaibot.planned_stop set ts = '{SAT.isoformat()}'")
    assert db.live(datetime.now(UTC) + timedelta(days=1))["verdict"] == "planned_stop"
    assert json.loads(db.one("select public.kb_planned_stop('clear')"))["cleared"] == 1
    assert db.live(datetime.now(UTC) + timedelta(days=1))["verdict"] == "stale"
    with pytest.raises(RuntimeError, match="stop or clear"):
        db.sql("select public.kb_planned_stop('nonsense')")


# ---------------------------------------------------------------- the alert-only tick
def test_drill_saturday_unplanned_stop_of_25_minutes_pings_fail(db):
    db.beat_state(SAT, "market_closed")
    for m in range(0, 26):
        db.watch(SAT + timedelta(minutes=m))
    pings = db.pings()
    assert all(p == "" for p, _ in pings[:3])  # fresh for the first 3 minutes
    assert pings[-1][0] == "/fail" and "silent" in pings[-1][1]
    assert sum(p == "/fail" for p, _ in pings) >= 20


def test_drill_saturday_planned_stop_of_25_minutes_does_not_page(db):
    db.planned(SAT - timedelta(seconds=30), until=SAT + timedelta(hours=40))
    db.beat_state(SAT, "stopped")
    for m in range(0, 26):
        db.watch(SAT + timedelta(minutes=m))
    pings = db.pings()
    assert pings and all(p == "" for p, _ in pings)
    assert "stopped as planned" in pings[-1][1]


def test_the_watch_tick_is_quiet_in_the_acting_hours_and_never_acts(db):
    db.beat_state(TUE_OPEN - timedelta(minutes=30), "open")
    assert db.watch(TUE_OPEN) == "the acting tick pings this minute"
    assert db.pings() == []
    assert db.one("select count(*) from kaibot.halt") == "0"
    assert db.one("select count(*) from net.calls where url like '%alpaca%'") == "0"


def test_without_the_url_nothing_is_sent(db):
    db.sql("delete from vault.decrypted_secrets where name = 'kaibot_deadman_healthchecks_url'")
    db.beat_state(SAT - timedelta(hours=1), "market_closed")
    assert db.watch(SAT) == "stale" and db.pings() == []


# ---------------------------------------------------------------- the acting tick's alerts
def test_drill_failing_every_pass_for_five_minutes_makes_the_dead_man_send_fail(db):
    for m in range(0, 6):
        now = TUE_OPEN + timedelta(minutes=m)
        db.beat_state(now - timedelta(seconds=5), "error")
        db.watch(now)  # keeps the mark (quiet: acting hours)
        said = db.tick(now)
    assert said.startswith("engine alive")
    pings = db.pings()
    assert pings[0] == ("", "kaibot dead-man: engine alive")
    assert pings[-1][0] == "/fail" and "failing every pass" in pings[-1][1]
    assert db.one("select count(*) from kaibot.halt") == "0"  # alert only: the dead-man did not act


def test_a_stale_engine_before_the_open_is_no_longer_green(db):
    db.beat_state(TUE_PRE - timedelta(hours=5), "market_closed")
    assert db.tick(TUE_PRE) == "market closed; stale"
    ((path, msg),) = db.pings()
    assert path == "/fail" and "market closed" in msg and "silent" in msg


def test_a_failing_liveness_read_never_stops_the_tick(db):
    db.sql("alter table kaibot.planned_stop rename to planned_stop_gone")
    db.beat_state(TUE_PRE - timedelta(hours=5), "market_closed")
    assert db.tick(TUE_PRE) == "market closed"
    assert db.pings() == [("", "kaibot dead-man: market closed")]  # 0055's answer


# ---------------------------------------------------------------- the watcher's narrow read
def test_the_monitor_read_answers_only_a_registered_key(db):
    db.beat_state(datetime.now(UTC), "market_closed")
    q = f"select public.kb_monitor_engine('{KEY}')"
    assert json.loads(db.as_role("anon", q)[0]) == {"ok": False, "error": "unknown key"}
    sha = db.one(f"select encode(sha256(convert_to('{KEY}', 'UTF8')), 'hex')")
    assert db.one(f"select kaibot.monitor_key_add('{sha.upper()}')") == "monitor keys: 1"
    got = json.loads(db.as_role("anon", q)[0])
    assert got["ok"] is True and got["verdict"] == "alive" and set(got) == {
        "ok", "verdict", "age_s", "state", "error_since", "msg"}
    assert json.loads(db.as_role("anon", "select public.kb_monitor_engine('short')")[0])["ok"] is False
    with pytest.raises(RuntimeError, match="permission denied"):
        db.as_role("anon", "select * from kaibot.monitor_key")
    with pytest.raises(RuntimeError, match="permission denied"):
        db.as_role("anon", "select public.kb_planned_stop('clear')")
