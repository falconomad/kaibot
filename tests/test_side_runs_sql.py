"""#1910 (M38 B6, migration 0108): side runs in the database.

Owner only for the dashboard's functions, helper only for the evening job's; a side run is never a row of kaibot.run
and queues no command (only promote does, through kb_new_run); inert until the evening job has asked for work; no
filter-off run or session before the trend_momentum~nofilter trial row; a session is recorded once, in order, never
revised. The file checks run everywhere; the database checks need KAIBOT_TEST_PG."""

from __future__ import annotations

import json
import re
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from test_run_profiles_sql import OTHER, OWNER, PG, do_save, err, j, lit, needs_pg, psql

from kaibot.ingest.nyse_sessions import last_session_closed_by, open_utc, sessions

M108 = Path(__file__).resolve().parents[1] / "migrations" / "0108_side_runs.sql"
M103 = M108.with_name("0103_run_profiles.sql")
HELPER = "00000000-0000-0000-0000-0000000000c3"
OWNER_FNS = ("start", "stop", "list", "results", "promote")
HELPER_FNS = ("runs", "run_record", "run_note")


def _code(p=M108) -> str:
    return "\n".join(ln for ln in p.read_text().splitlines() if not ln.lstrip().startswith("--"))


# ---------------------------------------------------------------- the file


def test_every_public_function_checks_its_caller_first_and_nothing_is_granted_to_anon_or_the_service_role():
    s = _code().lower()
    assert not re.search(r"\b(drop table|drop function|truncate|delete from)\b", s) and "create policy" not in s
    bodies = s.split("create or replace function public.")[1:]
    assert len(bodies) == 9
    for b in bodies:
        head, code = b.split("as $$", 1)
        assert "security definer set search_path = ''" in head, head[:60]
        who = "is_helper" if head.startswith("kb_helper_") else "is_owner"
        assert code.split("begin\n", 1)[1].lstrip().startswith(f"if not kaibot.{who}() then"), head[:60]
    assert " to anon" not in s
    assert {ln for ln in s.splitlines() if " to service_role" in ln} == {
        f"grant select on table kaibot.{t} to service_role;  -- read only, as every table (0090)"
        for t in ("side_run", "side_run_day", "side_run_ledger", "side_run_runner")}


def test_only_promote_touches_the_commands_and_only_through_kb_new_run():
    s = _code().lower()
    assert not re.search(r"insert into kaibot\.(command|run|position|event|heartbeat|lease|halt)\b", s)
    assert not re.search(r"update kaibot\.(?!side_run\b)", s)
    assert s.count("public.kb_new_run(") == 1
    assert "public.kb_new_run(" in s.split("function public.kb_side_run_promote(")[1].split("$$;")[0]


def test_capabilities_are_0103s_body_plus_one_key():
    def body(p):
        return _code(p).split("create or replace function public.kb_profile_capabilities()")[1].split("end $$;")[0]

    mine = [ln for ln in body(M108).splitlines() if "'side_runs'" not in ln]
    assert mine == body(M103).splitlines()


# ---------------------------------------------------------------- the database


@pytest.fixture
def db():
    if not PG:
        pytest.skip("set KAIBOT_TEST_PG")
    psql(f"""set session_replication_role = replica;
      delete from kaibot.side_run_ledger; delete from kaibot.side_run_day; delete from kaibot.side_run;
      delete from kaibot.side_run_runner; delete from kaibot.run_profile_event;
      delete from kaibot.command where payload ? 'profile_id' or idempotency_key like 'profile:%';
      update kaibot.run set profile_id = null where profile_id is not null;
      delete from kaibot.run_profile_version; delete from kaibot.run_profile;
      delete from kaibot.trial_registry where trial_id like 'side-test-%';
      set session_replication_role = origin;
      insert into auth.users (id) values ('{OWNER}'), ('{OTHER}'), ('{HELPER}') on conflict do nothing;
      insert into kaibot.owner (user_id) values ('{OWNER}') on conflict do nothing;
      insert into kaibot.helper (user_id, name) values ('{HELPER}', 'test') on conflict do nothing;""", role=None)
    yield


def helper(call):
    return j(call, HELPER)


def live():
    return helper("public.kb_helper_side_runs()")


def start(pid, amount=25000, idem="side-start-1"):
    return f"public.kb_side_run_start({pid}, {amount}, '{idem}')"


def trial(tid, ts="2026-12-23T10:00:00Z", spec="trend_momentum~nofilter", mode="pit", n=1):
    row = {"variant": "engine_simbroker", "universe_mode": mode, "params": {"spec": spec}}
    psql(f"insert into kaibot.trial_registry (trial_id, ts, strategy, n_trials, \"row\") values "
         f"('side-test-{tid}', '{ts}', 'trend_momentum', {n}, {lit(row)});", role=None)


def finished_session(now: datetime) -> date:
    """Audit 8, T8-10: the last session `kb_side_run_record` takes as finished (0108: 16:00 New York on every day).
    On an early close (24 Dec) the exchange's own answer names today from 13:00 on, three hours before the database
    does, and these tests failed there."""
    d = last_session_closed_by(now)
    at_four = datetime.combine(d, time(16), tzinfo=ZoneInfo("America/New_York"))
    return d if at_four <= now else last_session_closed_by(open_utc(d))


def test_the_finished_session_on_an_early_close_a_holiday_and_an_ordinary_day():
    def at(day, hhmm):
        return datetime.fromisoformat(f"{day}T{hhmm}:00").replace(tzinfo=ZoneInfo("America/New_York"))

    for now, want in ((at("2026-12-24", "12:00"), "2026-12-23"), (at("2026-12-24", "14:00"), "2026-12-23"),
                      (at("2026-12-24", "16:00"), "2026-12-24"), (at("2026-12-25", "12:00"), "2026-12-24"),
                      (at("2026-12-28", "15:59"), "2026-12-24"), (at("2026-12-28", "16:00"), "2026-12-28"),
                      (at("2027-01-02", "09:00"), "2026-12-31")):
        assert str(finished_session(now)) == want, now


def past(sid, n=4):
    """Back-dates a side run (and its profile's versions) by n sessions; the sessions it may record."""
    last = finished_session(datetime.now(UTC))
    days = sessions(last - timedelta(days=20), last)[-n:]
    at = (open_utc(days[0]) - timedelta(hours=1)).isoformat()
    psql(f"set session_replication_role = replica; update kaibot.side_run set created_at = '{at}' where id = {sid}; "
         f"update kaibot.run_profile_version set created_at = timestamptz '{at}' - interval '1 hour' "
         "where version = 1;",
         role=None)
    return days


def record(sid, prev, day, start_eq=25000, close=25100, version=1, end="null", ledger=None, state=None):
    d = {"session": str(day), "profile_version": version, "start_equity": start_eq, "close_equity": close, "cash": 100,
         "exposure": 0.9, "costs": 1.5, "positions": [{"symbol": "AAA", "qty": 10}]}
    lg = ledger if ledger is not None else [{"kind": "fill", "symbol": "AAA", "side": "buy", "qty": 10, "price": 99.5,
                                             "fees": 0, "amount_usd": -995, "reason": "buy"}]
    p = f"'{prev}'::date" if prev else "null::date"
    return (f"public.kb_helper_side_run_record({sid}, {p}, {lit(d)}, {lit(lg)}, {lit(state or {'v': 1})}, {end})")


@needs_pg
def test_inert_until_the_evening_job_has_run(db):
    p = do_save("guided", "Bold", {"level": "aggressive"})
    assert j("public.kb_profile_capabilities()")["side_runs"] is False
    e = err(start(p["id"]))
    assert "55000" in e and "not available yet" in e
    assert live()["runs"] == []
    assert j("public.kb_profile_capabilities()")["side_runs"] is True
    assert j(start(p["id"]))["status"] == "active"


@needs_pg
def test_a_side_run_is_labelled_and_is_no_run_and_no_command(db):
    p = do_save("guided", "Bold", {"level": "aggressive"})
    live()
    count = ("select (select count(*) from kaibot.run) || '/' || (select count(*) from kaibot.command) || '/' || "
             "(select count(*) from kaibot.event);")
    before = psql(count, role=None).stdout
    r = j(start(p["id"]))
    assert r["role"] == "side" and r["simulated"] is True and r["equity"] is None and r["last_session"] is None
    assert r["label"] == "Side run: simulated, not sent to Alpaca" and r["level"] == "aggressive"
    assert j(start(p["id"]))["id"] == r["id"]  # the same click
    days = past(r["id"])
    helper(record(r["id"], None, days[0]))
    j(f"public.kb_side_run_stop({r['id']})")
    assert psql(count, role=None).stdout == before


@needs_pg
def test_only_the_owner_and_only_the_helper(db):
    p = do_save("guided", "Bold", {"level": "aggressive"})
    live()
    r = j(start(p["id"]))
    for call in (start(p["id"], idem="other-start"), f"public.kb_side_run_stop({r['id']})", "public.kb_side_run_list()",
                 f"public.kb_side_run_results({r['id']})",
                 f"public.kb_side_run_promote({r['id']}, 'promote-xx', 'replace main run')"):
        for uid in (OTHER, HELPER):
            assert "42501" in err(call, uid), call
        assert "42501" in err(call, "", "anon") and "42501" in err(call, OWNER, "service_role")
    for call in ("public.kb_helper_side_runs()", record(r["id"], None, "2026-12-21"),
                 f"public.kb_helper_side_run_note({r['id']}, 'x')"):
        assert "42501" in err(call, OWNER) and "42501" in err(call, OTHER), call
    for t in ("side_run", "side_run_day", "side_run_ledger", "side_run_runner"):
        for role in ("anon", "authenticated", "service_role"):
            what = "insert, update, delete, truncate" + ("" if role == "service_role" else ", select")
            assert psql(f"select has_table_privilege('{role}', 'kaibot.{t}', '{what}');",
                        role=None).stdout.strip() == "f", (t, role)


@needs_pg
def test_another_owners_side_run_is_not_found(db):
    p = do_save("guided", "Bold", {"level": "aggressive"})
    live()
    r = j(start(p["id"]))
    psql(f"update kaibot.side_run set owner = '{OTHER}' where id = {r['id']};", role=None)
    assert "P0002" in err(f"public.kb_side_run_results({r['id']})") and j("public.kb_side_run_list()") == []


@needs_pg
def test_no_filter_off_run_before_the_fresh_trial_row(db):
    p = do_save("flexible", "No filter", {"market_filter": False})
    live()
    trial("old", ts="2026-12-01T10:00:00Z")
    trial("other", spec="trend_momentum")
    trial("fixture", mode="fixture")
    trial("zero", n=0)
    e = err(start(p["id"]))
    assert "55000" in e and "nofilter" in e and live()["nofilter_trial"] is False
    trial("fresh")
    assert live()["nofilter_trial"] is True and j(start(p["id"]))["market_filter_off"] is True


@needs_pg
def test_a_filter_switched_off_later_records_no_session_without_the_trial(db):
    p = do_save("flexible", "Later", {})
    live()
    r = j(start(p["id"]))
    days = past(r["id"])
    do_save("flexible", "Later", {"market_filter": False}, pid=p["id"], base=1)
    psql(f"set session_replication_role = replica; update kaibot.run_profile_version set created_at = "
         f"'{open_utc(days[1]) - timedelta(hours=1)}' where version = 2;", role=None)
    helper(record(r["id"], None, days[0]))
    e = err(record(r["id"], days[0], days[1], 25100, 25200, version=2), HELPER)
    assert "55000" in e and "nofilter" in e
    trial("fresh")
    assert helper(record(r["id"], days[0], days[1], 25100, 25200, version=2))["recorded"] is True


@needs_pg
def test_a_custom_run_without_the_filter_never_waits_for_the_trial(db):
    """The owner, 22 Dec 2026: no test on past prices blocks a Custom paper run, at the start or at a session."""
    p = do_save("custom", "Mine", {"market_filter": False})
    assert live()["nofilter_trial"] is False
    r = j(start(p["id"]))
    assert r["market_filter_off"] is True and r["not_tested"] is True
    days = past(r["id"])
    assert helper(record(r["id"], None, days[0]))["recorded"] is True


@needs_pg
def test_once_per_session_in_order_never_revised(db):
    p = do_save("guided", "Bold", {"level": "aggressive"})
    live()
    r = j(start(p["id"]))
    days = past(r["id"])
    sid = r["id"]
    assert helper(record(sid, None, days[0]))["recorded"] is True
    again = helper(record(sid, None, days[0], close=99999))
    assert again == {"recorded": False, "already": True, "session": str(days[0])}
    assert "out of order" in err(record(sid, None, days[1], 25100, 25200), HELPER)
    assert "out of order" in err(record(sid, days[1], days[2], 25100, 25200), HELPER)
    assert "does not continue" in err(record(sid, days[0], days[1], 26000, 25200), HELPER)
    assert "profile version" in err(record(sid, days[0], days[1], 25100, 25200, version=2), HELPER)
    future = (datetime.now(UTC) + timedelta(days=7)).date()
    assert "not a finished session" in err(record(sid, days[0], future, 25100, 25200), HELPER)
    assert helper(record(sid, days[0], days[1], 25100, 25200, state={"v": 1, "x": 2}))["recorded"] is True
    for sql in ("update kaibot.side_run_day set close_equity = 1", "delete from kaibot.side_run_ledger"):
        assert "append-only" in psql(sql + ";", role=None, check=False).stderr
    got = j(f"public.kb_side_run_results({sid})")
    assert [d["session"] for d in got["days"]] == [str(days[0]), str(days[1])]
    assert got["label"] == "Side run: simulated, not sent to Alpaca" and got["days"][0]["close_equity"] == 25100
    assert len(got["ledger"]) == 2 and got["positions"] == [{"symbol": "AAA", "qty": 10}]
    (li,) = j("public.kb_side_run_list()")
    assert li["equity"] == 25200 and li["last_session"] == str(days[1]) and li["total_change_pct"] == 0.8
    (h,) = live()["runs"]
    assert h["state"] == {"v": 1, "x": 2} and h["last_session"] == str(days[1])


@needs_pg
def test_a_session_before_the_start_is_refused(db):
    p = do_save("guided", "Bold", {"level": "aggressive"})
    live()
    r = j(start(p["id"]))
    day = finished_session(datetime.now(UTC))
    assert "not a finished session of this side run" in err(record(r["id"], None, day), HELPER)


@needs_pg
def test_the_run_end_ends_it_and_a_stopped_run_records_nothing(db):
    a, b = do_save("guided", "A", {"level": "aggressive"}), do_save("guided", "B", {"level": "balanced"})
    live()
    ra, rb = j(start(a["id"])), j(start(b["id"], idem="side-start-2"))
    days = past(ra["id"])
    past(rb["id"])
    helper(record(ra["id"], None, days[0], end="'run_end'"))
    j(f"public.kb_side_run_stop({rb['id']})")
    assert helper(record(rb["id"], None, days[0]))["recorded"] is False
    assert {x["id"]: x["status"] for x in j("public.kb_side_run_list()")} == {ra["id"]: "ended", rb["id"]: "stopped"}
    assert live()["runs"] == []


@needs_pg
def test_promote_is_the_existing_new_run_command_with_a_confirmation(db):
    p = do_save("guided", "Bold", {"level": "aggressive"})
    live()
    r = j(start(p["id"], 30000))
    q = f"public.kb_side_run_promote({r['id']}, 'promote-1', {{}})"
    e = err(q.format("null"))
    assert "KB428" in e and j("public.kb_side_run_list()")[0]["status"] == "active"
    got = j(q.format("'Replace main run'"))
    assert got["new_run"] == {"queued": True, "profile_id": p["id"], "profile_version": 1, "level": "aggressive"}
    assert got["side_run"]["status"] == "promoted"
    j(q.format("'replace main run'"))  # the same click
    cmds = psql("select kind || ' ' || payload::text from kaibot.command where payload ? 'profile_id';",
                role=None).stdout
    (line,) = cmds.strip().splitlines()
    kind, payload = line.split(" ", 1)
    assert kind == "new_run" and json.loads(payload)["amount_usd"] == 30000
    assert "55000" in err(f"public.kb_side_run_promote({r['id']}, 'promote-2', 'replace main run')")


@needs_pg
def test_limits_and_the_profile_in_use(db):
    ps = [do_save("guided", f"P{n}", {"level": "balanced"}) for n in range(6)]
    live()
    assert "22023" in err(start(ps[0]["id"], 999))
    for n in range(5):
        j(start(ps[n]["id"], idem=f"side-start-{n}"))
    assert "already has a side run" in err(start(ps[0]["id"], idem="side-again"))
    assert "54000" in err(start(ps[5]["id"], idem="side-start-6"))
    assert "stop it first" in err(f"public.kb_profile_delete({ps[0]['id']})")
    assert j(f"public.kb_profile_delete({ps[5]['id']})")["deleted"] is True


@needs_pg
def test_the_job_says_why_a_run_waits(db):
    p = do_save("guided", "Bold", {"level": "aggressive"})
    live()
    r = j(start(p["id"]))
    helper(f"public.kb_helper_side_run_note({r['id']}, 'prices not ready')")
    assert j("public.kb_side_run_list()")[0]["note"] == "prices not ready"


def _fixture_data():
    """The committed fixture's prices, dated to the last sessions."""
    import dataclasses

    import numpy as np

    from kaibot.engine import daily_report as dr
    from kaibot.engine.daily import DailyData

    m, _ = dr.load_fixture(dr.FIXTURE)
    d0 = DailyData.from_market(m)
    end = finished_session(datetime.now(UTC))
    alld = sessions(end - timedelta(days=900), end)[-len(d0.dates):]
    names = {f.name for f in dataclasses.fields(DailyData)}
    return DailyData(**{k: v for k, v in vars(d0).items() if k in names and k != "dates"},
                     dates=np.array(alld, dtype="datetime64[D]"))


class Session:
    """The helper's sign-in, on 0108's real functions."""

    def rpc(self, name, a):
        if name == "kb_helper_side_runs":
            return live()
        if name == "kb_helper_side_run_note":
            return helper(f"public.kb_helper_side_run_note({a['p_id']}, {lit(a['p_note']).replace('::jsonb', '')})")
        prev = f"'{a['p_prev']}'::date" if a["p_prev"] else "null::date"
        e = f"'{a['p_end']}'" if a["p_end"] else "null"
        return helper(f"public.kb_helper_side_run_record({a['p_id']}, {prev}, {lit(a['p_day'])}, "
                      f"{lit(a['p_ledger'])}, {lit(a['p_state'])}, {e})")


def evening_on(data, through):
    from kaibot.engine import live_daily as ld
    from kaibot.evaluation import side_runs as sr

    return sr.evening(Session(), through=through, loader=lambda d, now: ld.as_of(data, data.index_of(d)),
                      log=lambda s: None)


@needs_pg
def test_the_evening_job_against_the_real_functions(db, monkeypatch):
    """`side_runs.evening` through 0108's functions."""
    from kaibot.evaluation import side_runs as sr

    monkeypatch.setattr(sr, "around_close", lambda now: False)  # whatever the time of day the suite runs
    data = _fixture_data()
    p = do_save("guided", "Bold", {"level": "aggressive"})
    live()
    r = j(start(p["id"]))
    days = past(r["id"], 8)
    assert evening_on(data, days[2])["played"] == 3
    out = evening_on(data, days[-1])  # the book read back from the database
    assert out == {"played": 5, "waiting": {}, "failed": []}
    got = j(f"public.kb_side_run_results({r['id']})")
    assert [x["session"] for x in got["days"]] == [str(x) for x in days] and got["ledger"] and got["positions"]
    cash = 25000 + sum(x["amount_usd"] or 0 for x in got["ledger"])
    assert cash == pytest.approx(got["days"][-1]["cash"], abs=0.01)


@needs_pg
def test_a_refused_version_is_recorded_and_no_run_stops_the_others(db, monkeypatch):
    """Audit 8, round 7: a run whose new version is refused plays on with the version before it, under the number that
    0108 asks for, and the page says so. A run the database refuses to record waits alone."""
    from kaibot.evaluation import side_runs as sr

    monkeypatch.setattr(sr, "around_close", lambda now: False)
    data = _fixture_data()
    a, b = do_save("custom", "Mine", {"stop_loss_pct": 8}), do_save("guided", "Bold", {"level": "aggressive"})
    live()
    ra, rb = j(start(a["id"]))["id"], j(start(b["id"], idem="side-start-2"))["id"]
    days = past(ra, 8)
    past(rb, 8)
    assert evening_on(data, days[4])["failed"] == []
    held = j(f"public.kb_side_run_results({ra})")
    assert held["positions"]
    do_save("custom", "Mine", {"stop_loss_pct": 8, "rule": "mom_12_1_band"}, pid=a["id"], base=1)
    psql(f"set session_replication_role = replica; update kaibot.run_profile_version set created_at = "
         f"'{open_utc(days[5]) - timedelta(hours=1)}' where version = 2;", role=None)
    assert evening_on(data, days[6]) == {"played": 4, "waiting": {}, "failed": []}
    got = j(f"public.kb_side_run_results({ra})")
    n = len(held["days"])
    assert len(got["days"]) == n + 2 and [d["profile_version"] for d in got["days"][n:]] == [2, 2]
    assert {x["side"] for x in got["ledger"][len(held["ledger"]):] if x["kind"] == "fill"} <= {"sell"}
    notes = {x["id"]: x["note"] for x in j("public.kb_side_run_list()")}
    assert "version 1's stops, exits and limits hold" in notes[ra] and notes[rb] is None

    real = sr.play
    monkeypatch.setattr(sr, "play", lambda run, *x: (lambda res: {**res, "day": {**res["day"], "profile_version": 1}}
                                                     if run["id"] == ra else res)(real(run, *x)))
    out = evening_on(data, days[7])  # what the database refuses: that run waits, the other plays
    assert out["played"] == 1 and out["failed"] == [ra]
    notes = {x["id"]: x["note"] for x in j("public.kb_side_run_list()")}
    assert "could not be recorded" in notes[ra] and notes[rb] is None


@needs_pg
@pytest.mark.parametrize("gone", ["kind", "profile"])
def test_a_profile_nobody_can_read_is_refused_and_never_slips_past_the_filter_gate(db, gone):
    """QA-Ops on #1961: a NULL kind made the gate's condition NULL, and the gate was skipped."""
    p = do_save("flexible", "No filter", {"market_filter": False})
    live()
    trial("fresh")
    sid = j(start(p["id"]))["id"]
    days = past(sid)
    broken = {"kind": f"alter table kaibot.run_profile alter column kind drop not null; "
                      f"update kaibot.run_profile set kind = null where id = {p['id']};",
              "profile": f"delete from kaibot.run_profile where id = {p['id']};"}[gone]
    calls = [(HELPER, record(sid, None, days[0]))]
    if gone == "kind":  # a missing profile is refused by run_profile_owned already
        calls.append((OWNER, start(p["id"], idem="side-start-2")))
    for who, call in calls:
        r = psql(f"""begin; set local session_replication_role = replica;
          delete from kaibot.trial_registry where "row"->'params'->>'spec' = 'trend_momentum~nofilter';
          {broken} set local session_replication_role = origin; set local test.uid = '{who}';
          set local role authenticated; select {call};""", role=None, check=False)  # never committed
        assert r.returncode and "P0002" in r.stderr, r.stderr or r.stdout
