"""#1999, migration 0111: a new main run names the run it replaces, and a profile's level change names its run.

Starting a new main run (also by promoting a side run) sells and ends whatever run is current, so a stale screen could
end a run nobody meant. The page may now name the run it replaces, or say "none". Another run is current: refused, by
the server with nothing queued and again by the engine. Unreadable: refused. Not named: as before."""

from __future__ import annotations

import json
import re

import pytest
from test_a6_command_order_restart import Killed, _kill_at_mark
from test_expected_run_command import UNREADABLE, _code, _state
from test_failsafe_drills import Account, daily_account
from test_m9_commands import _cmd, _events, _row
from test_m9_flatten_stop import _refuse_sales
from test_run_profiles_sql import OTHER, do_save, err, j, needs_pg, psql
from test_side_runs_sql import M103, M108, helper, live, past, record, start
from test_side_runs_sql import db as side_db  # noqa: F401

M111 = M108.with_name("0111_new_run_names_what_it_replaces.sql")
NEW = {"amount_usd": 8000, "level": "aggressive"}


# ------------------------------------------------------------------ the engine


def test_a_new_run_that_names_another_run_sells_and_ends_nothing(tmp_path):
    a = Account(tmp_path)
    a.ticks(a.open1, 0, 5)
    before = _state(a)
    for i, (exp, code) in enumerate([(a.rid + 1, "run_changed"), ("none", "run_changed"),
                                     *((b, "run_unreadable") for b in UNREADABLE)]):
        _cmd(a, "new_run", {**NEW, "expected_run": exp}, f"n{i}")
        a.eng.apply_commands()
        p = _row(a, f"n{i}")["payload"]
        assert _state(a) == before and p["refused"] == code and p["current_run"] == a.rid, exp
    assert _events(a, "command_rejected")[0]["code"] == "run_changed" and a.eng._cmd_waiting == {}


def test_a_new_run_that_names_the_current_run_replaces_it(tmp_path):
    a = Account(tmp_path)
    _cmd(a, "new_run", {**NEW, "expected_run": a.rid}, "n")
    a.eng.apply_commands()
    assert a.eng.run["id"] != a.rid and a.eng.run["level"] == "aggressive"
    p = _row(a, "n")["payload"]
    assert (p["current_run"], p["run_checked"], p["run_changed"]) == (a.rid, True, False) and "refused" not in p


def test_none_starts_a_run_when_there_is_none(tmp_path):
    a = Account(tmp_path)
    a.eng._end_run("stopped", "stopped by user")
    _cmd(a, "new_run", {**NEW, "expected_run": "none"}, "n")
    a.eng.apply_commands()
    p = _row(a, "n")["payload"]
    assert a.eng.run["level"] == "aggressive" and p["run_checked"] is True and p["current_run"] is None


def test_without_the_name_a_new_run_is_as_before(tmp_path):
    a = Account(tmp_path)
    _cmd(a, "new_run", dict(NEW), "n")
    a.eng.apply_commands()
    assert a.eng.run["id"] != a.rid and _row(a, "n")["payload"] == NEW and _events(a, "command_new_run")[-1] == NEW


def test_sell_everything_then_start_still_starts(tmp_path):
    """Both were queued on run A's page. A is over when the new run's turn comes: it is not another run, so go on."""
    a = Account(tmp_path)
    _cmd(a, "flatten_and_stop", {"expected_run": a.rid}, "s")
    _cmd(a, "new_run", {**NEW, "expected_run": a.rid}, "n")
    a.eng.apply_commands()
    assert a.eng.run["level"] == "aggressive" and _events(a, "command_rejected") == []
    assert _row(a, "n")["payload"]["run_changed"] is False


def test_a_new_run_is_refused_when_the_run_it_names_cannot_be_read_and_none_is_current(tmp_path, monkeypatch):
    a = Account(tmp_path)
    a.eng._end_run("stopped", "stopped by user")
    _cmd(a, "new_run", {**NEW, "expected_run": a.rid}, "n")
    real = a.eng.store.select

    def select(table, *args, **kw):
        if table == "run":
            raise ConnectionError("no answer")
        return real(table, *args, **kw)

    monkeypatch.setattr(a.eng.store, "select", select)
    a.eng.apply_commands()
    assert a.eng.run is None and _row(a, "n")["payload"]["refused"] == "run_unreadable"


def test_of_two_new_runs_for_the_same_old_one_the_second_is_refused(tmp_path):
    """Two pages, or two presses with two keys: the second would sell the run the first has just started."""
    a = Account(tmp_path)
    _cmd(a, "new_run", {**NEW, "expected_run": a.rid}, "n1")
    _cmd(a, "new_run", {"amount_usd": 5000, "level": "balanced", "expected_run": a.rid}, "n2")
    a.eng.apply_commands()
    assert a.eng.run["level"] == "aggressive" and _row(a, "n2")["payload"]["refused"] == "run_changed"
    assert _row(a, "n2")["payload"]["current_run"] == a.eng.run["id"]


def test_a_new_run_made_before_a_crash_is_not_refused_after_it(tmp_path, monkeypatch):
    a = Account(tmp_path)
    _cmd(a, "new_run", {**NEW, "expected_run": a.rid}, "n")
    _kill_at_mark(a, monkeypatch)
    with pytest.raises(Killed):
        a.eng.apply_commands()
    made = a.eng.run["id"]
    a.restart()
    a.eng.apply_commands()
    assert a.eng.run["id"] == made != a.rid and _row(a, "n")["applied_at"] and _events(a, "command_rejected") == []


@pytest.mark.parametrize("name", ["the run", "none"])
def test_a_crash_after_the_old_run_ended_still_starts_the_new_one(tmp_path, monkeypatch, name):
    a = Account(tmp_path)
    if name == "none":
        a.eng._end_run("stopped", "stopped by user")
    _cmd(a, "new_run", {**NEW, "expected_run": a.rid if name == "the run" else "none"}, "n")
    real = a.eng.store.insert

    def insert(table, *args, **kw):
        if table == "segment":  # the old run is over, the new run's row is there, its book is not
            monkeypatch.setattr(a.eng.store, "insert", real)
            raise Killed
        return real(table, *args, **kw)

    monkeypatch.setattr(a.eng.store, "insert", insert)
    with pytest.raises(Killed):
        a.eng.apply_commands()
    a.restart()
    a.eng.apply_commands()
    assert a.eng.run["id"] != a.rid and a.eng.run["level"] == "aggressive" and _row(a, "n")["applied_at"]
    assert _events(a, "command_rejected") == []


def test_it_waits_for_the_old_book_and_then_starts(tmp_path, monkeypatch):
    a = daily_account(tmp_path, monkeypatch)
    a.day1()
    a.ticks(a.open2, 0, 10)
    venue = _refuse_sales(a.broker, "B")
    _cmd(a, "new_run", {**NEW, "expected_run": a.rid}, "n")
    a.eng.apply_commands()
    assert _row(a, "n")["applied_at"] is None and a.eng.run["id"] == a.rid
    venue["down"] = False
    for i in range(10, 14):
        a.ticks(a.open2, i, i + 1)
        a.eng.apply_commands()
    assert a.eng.run["id"] != a.rid and _events(a, "command_rejected") == []


# ------------------------------------------------------------------ the file


def test_0111_adds_two_overloads_two_triggers_and_changes_no_table():
    sql = _code(M111).lower()
    assert re.findall(r"create or replace function ([\w.]+)\(", sql) == [
        "kaibot.new_run_check", "kaibot.new_run_stored", "kaibot.new_run_names",
        "kaibot.side_run_promotion_refused", "kaibot.side_run_place", "public.kb_new_run",
        "public.kb_side_run_promote", "public.kb_profile_save"]
    for word in ("alter table", "create table", "drop ", "truncate", "delete ", "to anon", "to service_role"):
        assert word not in sql, word
    assert "if lvl > 111 then" in sql
    assert re.findall(r"create or replace trigger (\w+) (.*?)\n", sql) == [
        ("command_promotion_refused", "after update of applied_at on kaibot.command"),
        ("side_run_place", "before insert on kaibot.side_run")]
    for fn in ("kb_new_run", "kb_side_run_promote"):  # no default on the new argument: today's calls stay unambiguous
        head = re.split(r"\)\s+returns", sql.split(f"create or replace function public.{fn}(")[1])[0]
        assert head.rstrip().endswith("p_replaces jsonb") and "default" not in head


def test_the_profile_save_is_0103s_apart_from_the_level_changes_run():
    def fn(p):
        s = _code(p)
        return s[s.index("create or replace function public.kb_profile_save("):].split("end $$;")[0]

    new, old = fn(M111), fn(M103)
    for a, b in (("  named jsonb := '{}'::jsonb;\n", ""),
                 (new[new.index("  if run_id is not null and waiting is"):new.index("  if for_run and")], ""),
                 ("jsonb_build_object('level', eff->>'level') || named)",
                  "jsonb_build_object('level', eff->>'level'))"),
                 ("\n    || case when queued then jsonb_build_object('level_command', 'profile:' || p_idem) "
                  "else '{}'::jsonb end", "")):
        assert new.count(a) == 1, a
        new = new.replace(a, b)
    assert re.sub(r"\s+", " ", new) == re.sub(r"\s+", " ", old)


# ------------------------------------------------------------------ the server


@pytest.fixture
def main(side_db):  # noqa: F811
    """(an ended run, the current main run, a saved profile)."""
    clear = ("delete from kaibot.command; update kaibot.run set status = 'ended' "
             "where status in ('scheduled', 'running', 'paused');")
    psql(clear, role=None)
    old = _run(status="ended")
    yield old, _run(), do_save("guided", "Bold", {"level": "aggressive"})
    psql(clear, role=None)


def _run(pid=None, status="running"):
    return int(psql(f"insert into kaibot.run (amount_usd, level, status, profile_id, profile_version) values "
                    f"(5000, 'balanced', '{status}', {pid or 'null'}, {1 if pid else 'null'}) returning id;",
                    role=None).stdout.split()[0])


def _lit(v):
    return "null::jsonb" if v is None else "'" + json.dumps(v).replace("'", "''") + "'::jsonb"


def new_run(replaces, profile=None, key="replace-key-1", level="'aggressive'"):
    return f"public.kb_new_run(8000, {level}, '{key}', {profile or 'null'}::bigint, {_lit(replaces)})"


def refused(call):
    e = err(call)
    assert "KB412" in e, e
    return re.search(r"HINT:\s+(\w+)", e)[1], json.loads(re.search(r"DETAIL:\s+(\{.*\})", e)[1])


def queued():
    return [json.loads(x) for x in psql("select payload::text from kaibot.command order by id;",
                                        role=None).stdout.splitlines() if x]


@needs_pg
def test_sql_another_run_or_an_unreadable_one_queues_nothing(main):
    old, cur, p = main
    started = "select count(*) from kaibot.run_profile_event where type = 'profile_started';"
    for profile in (None, p["id"]):
        assert refused(new_run(old, profile)) == ("run_changed", {"expected_run": old, "current_run": cur})
        assert refused(new_run("none", profile)) == ("run_changed", {"expected_run": "none", "current_run": cur})
        for bad in UNREADABLE:
            assert refused(new_run(bad, profile))[0] == "run_unreadable", bad
    assert queued() == [] and psql(started, role=None).stdout.strip() == "0"


@needs_pg
def test_sql_the_current_run_is_replaced_by_name(main):
    _, cur, p = main
    said = {"run_checked": True, "run_changed": False, "current_run": cur}
    assert j(new_run(cur)) == {"queued": True, **said}
    psql("update kaibot.command set applied_at = now();", role=None)
    assert j(new_run(str(cur), p["id"], "replace-key-2")) == {
        "queued": True, "profile_id": p["id"], "profile_version": 1, "level": "aggressive", **said}
    assert queued() == [{**NEW, "expected_run": cur},
                        {**NEW, "profile_id": p["id"], "profile_version": 1, "expected_run": cur}]


@needs_pg
def test_sql_none_is_for_a_page_that_shows_no_main_run(main):
    psql("update kaibot.run set status = 'stopped' where status = 'running';", role=None)
    assert j(new_run("none"))["current_run"] is None and queued()[-1]["expected_run"] == "none"


@needs_pg
@pytest.mark.parametrize("over", ["ended", "stopped"])
def test_sql_a_page_that_still_shows_a_run_that_is_over_may_start(main, over):
    """As the engine: no run is current, so nothing is sold that was not meant ("Sell everything", then a start)."""
    _, cur, _ = main
    psql(f"update kaibot.run set status = '{over}' where id = {cur};", role=None)
    assert refused(new_run(cur + 999)) == ("run_changed", {"expected_run": cur + 999, "current_run": None})
    assert j(new_run(cur)) == {"queued": True, "run_checked": True, "run_changed": False, "current_run": None}
    assert queued() == [{**NEW, "expected_run": cur}]


@needs_pg
def test_sql_a_named_start_or_promotion_is_refused_while_a_new_run_waits(main):
    _, cur, p = main
    live()
    s = j(start(p["id"]))
    j(new_run(cur))
    said = ("run_waiting", {"expected_run": cur, "current_run": cur})
    promote = f"public.kb_side_run_promote({s['id']}, 'promote-key-1', 'replace main run', {_lit(cur)})"
    assert refused(new_run(cur, key="replace-key-2")) == said == refused(promote)
    assert refused(new_run("none", key="replace-key-2"))[0] == "run_waiting"
    assert refused(new_run("abc", key="replace-key-2"))[0] == "run_unreadable"
    assert j("public.kb_side_run_list()")[0]["status"] == "active" and len(queued()) == 1
    assert j(new_run(cur))["queued"] is True and len(queued()) == 1  # the same press: its first answer
    assert j("public.kb_new_run(9000, 'balanced', 'today-key-1')") == {"queued": True}  # not named: as today
    psql("update kaibot.command set applied_at = now();", role=None)
    assert j(promote)["side_run"]["status"] == "promoted"


@needs_pg
def test_sql_the_calls_of_today_are_as_they_were(main):
    _, _, p = main
    assert j("public.kb_new_run(p_amount => 8000, p_level => 'aggressive', p_idem => 'today-key-1')") == {
        "queued": True}
    assert j(f"public.kb_new_run(p_amount => 8000, p_level => null, p_idem => 'today-key-2', p_profile => {p['id']})") \
        == {"queued": True, "profile_id": p["id"], "profile_version": 1, "level": "aggressive"}
    assert all("expected_run" not in x for x in queued()) and len(queued()) == 2


@needs_pg
def test_sql_the_same_press_again_and_an_engine_refusal(main):
    _, cur, _ = main
    j(new_run(cur))
    psql("update kaibot.run set status = 'ended' where status = 'running';", role=None)
    _run()
    assert j(new_run(cur))["queued"] is True and len(queued()) == 1
    psql("update kaibot.command set applied_at = now(), payload = payload || "
         "'{\"refused\": \"run_changed\", \"error\": \"why\", \"current_run\": 5}'::jsonb;", role=None)
    assert refused(new_run(cur)) == ("run_changed", {"expected_run": cur, "current_run": 5})
    r = j("public.kb_command_result('replace-key-1')")
    assert (r["state"], r["reason"], r["message"], r["kind"]) == ("refused", "run_changed", "why", "new_run")


@needs_pg
def test_sql_the_same_key_with_other_content_is_refused_and_says_what_is_stored(main):
    old, cur, p = main
    j(new_run(cur, p["id"]))
    stored = {"kind": "new_run", "expected_run": cur, "current_run": cur}
    for other in (new_run(old, p["id"]), new_run("none", p["id"]), new_run(None, p["id"]), new_run(cur),
                  new_run(cur, p["id"]).replace("8000", "9000"), new_run(cur, p["id"], level="'balanced'")):
        assert refused(other) == ("key_used", stored), other
    j("public.kb_new_run(8000, 'aggressive', 'replace-key-2')")  # not named: a retry must not say it was checked
    assert refused(new_run(cur, key="replace-key-2")) == ("key_used", {**stored, "expected_run": None})
    j("public.kb_command('pause', 'replace-key-3')")
    assert refused(new_run(cur, key="replace-key-3")) == ("key_used", {**stored, "kind": "pause", "expected_run": None})
    assert len(queued()) == 3


@needs_pg
def test_sql_the_same_press_again_is_answered_from_the_stored_command(main):
    _, cur, p = main
    first = j(new_run(cur, p["id"], level="null"))
    do_save("guided", "Bold", {"level": "balanced"}, pid=p["id"], base=1)  # the profile moved on; the command did not
    assert j(new_run(cur, p["id"], level="null")) == first == j(new_run(str(cur), p["id"]))
    assert first["profile_version"] == 1 and first["level"] == "aggressive"


@needs_pg
def test_sql_the_other_checks_still_hold_and_only_the_owner_may(main):
    _, cur, _ = main
    assert "amount must be" in err(new_run(cur).replace("8000", "5"))
    assert "unknown level" in err(new_run(cur, level="null"))
    assert "idempotency" in err(new_run(cur, key="short"))
    assert "P0002" in err(new_run(cur, 999999))
    assert "42501" in err(new_run(cur), OTHER) and queued() == []
    for fn in ("kb_new_run(numeric, text, text, bigint, jsonb)", "kb_side_run_promote(bigint, text, text, jsonb)"):
        for role in ("anon", "service_role"):
            assert psql(f"select has_function_privilege('{role}', 'public.{fn}', 'execute');",
                        role=None).stdout.strip() == "f"


@needs_pg
def test_sql_a_promotion_names_the_run_it_replaces(main):
    old, cur, p = main
    live()
    s = j(start(p["id"]))
    call = f"public.kb_side_run_promote({s['id']}, 'promote-key-1', 'replace main run', {{}})"
    assert refused(call.format(_lit(old))) == ("run_changed", {"expected_run": old, "current_run": cur})
    assert j("public.kb_side_run_list()")[0]["status"] == "active" and queued() == []
    assert "KB428" in err(call.format(_lit(cur)).replace("replace main run", "no"))
    got = j(call.format(_lit(cur)))
    assert got["side_run"]["status"] == "promoted" and got["current_run"] == cur and got["run_checked"] is True
    assert queued()[-1]["expected_run"] == cur and queued()[-1]["profile_id"] == p["id"]
    assert j(call.format(_lit(cur)))["side_run"]["status"] == "promoted" and len(queued()) == 1  # the same press


def _promoted(p, cur, key="promote-key-1"):
    live()
    s = j(start(p["id"]))
    days = past(s["id"])
    helper(record(s["id"], None, days[0]))
    before = _side(s["id"])
    j(f"public.kb_side_run_promote({s['id']}, '{key}', 'replace main run', {_lit(cur)})")
    return s["id"], days, before


def _side(sid):
    return json.loads(psql(f"select to_jsonb(s) from kaibot.side_run s where id = {sid};", role=None).stdout)


def _engine_marks(extra, key="promote-key-1"):
    """As the engine does: one update with the service role's rights (which pass the row rules, as at Supabase)."""
    psql("do $$ begin if not exists (select 1 from pg_roles where rolname = 'kb_test_engine') then "
         "create role kb_test_engine bypassrls in role service_role; end if; end $$;", role=None)
    psql(f"update kaibot.command set applied_at = now(), payload = payload || '{json.dumps(extra)}'::jsonb "
         f"where idempotency_key = '{key}';", role="kb_test_engine")


@needs_pg
@pytest.mark.parametrize("why", ["run_changed", "run_unreadable", "too_old"])
def test_sql_a_promotion_the_engine_refuses_gives_the_side_run_back(main, why):
    _, cur, p = main
    sid, days, before = _promoted(p, cur)
    runs = "select count(*) from kaibot.run where status in ('scheduled', 'running', 'paused');"
    assert _side(sid)["status"] == "promoted" and psql(runs, role=None).stdout.strip() == "1"
    _engine_marks({"refused": why, "error": "why", "current_run": cur + 1})
    now = _side(sid)
    assert "not made the main run" in now["note"] and now["note_at"]
    assert {**now, "note": None, "note_at": None} == {**before, "note": None, "note_at": None}  # its book, its days
    assert psql(runs, role=None).stdout.strip() == "1" and live()["runs"][0]["id"] == sid
    # the sessions missed meanwhile are recorded in order, from the last one
    assert helper(record(sid, days[0], days[1], start_eq=25100, close=25200))["recorded"] is True
    assert [x["session"] for x in j(f"public.kb_side_run_results({sid})")["days"]] == [str(d) for d in days[:2]]
    again = f"public.kb_side_run_promote({sid}, '{{}}', 'replace main run', {_lit(cur)})"
    assert refused(again.format("promote-key-1"))[0] == why  # the same press
    assert j(again.format("promote-key-2"))["side_run"]["status"] == "promoted"


@needs_pg
@pytest.mark.parametrize("extra,status", [({"run_checked": True}, "promoted"), ({"error": "boom"}, "active"),
                                          ({"refused": "other", "error": "x"}, "active")])
def test_sql_only_a_promotion_that_did_not_happen_gives_the_side_run_back(main, extra, status):
    """Done: it is the main run. Failed or refused for something else: active again since 0121 (R1-DATABASE-4; before,
    it stayed promoted and could not go on). A run made before the failure: tests/test_audit_loop_1_0121_sql.py."""
    _, cur, p = main
    sid, *_ = _promoted(p, cur)
    _engine_marks(extra)
    assert _side(sid)["status"] == status


@needs_pg
def test_sql_a_refused_start_touches_no_side_run(main):
    """A start of the same profile, not the promotion."""
    _, cur, p = main
    sid, *_ = _promoted(p, cur)
    _engine_marks({"run_checked": True})
    j(new_run(cur, p["id"]))
    _engine_marks({"refused": "run_changed"}, "replace-key-1")
    assert _side(sid)["status"] == "promoted"


@needs_pg
def test_sql_a_side_run_that_cannot_be_given_back_never_keeps_the_engine_from_marking(main):
    _, cur, _ = main
    j(new_run(cur))
    psql("update kaibot.command set payload = payload || '{\"side_run_id\": \"x\"}'::jsonb;", role=None)
    _engine_marks({"refused": "run_changed"}, "replace-key-1")
    assert j("public.kb_command_result('replace-key-1')")["state"] == "refused"


@needs_pg
def test_sql_the_side_runs_place_is_kept_while_its_promotion_waits(main):
    """Else it could come back as a second one of its profile, or as a sixth."""
    _, cur, p = main
    others = [do_save("guided", f"P{n}", {"level": "balanced"}) for n in range(5)]
    sid, *_ = _promoted(p, cur)
    e = err(start(p["id"], idem="side-again"))
    assert "55000" in e and "main run" in e
    for n in range(4):
        j(start(others[n]["id"], idem=f"side-other-{n}"))
    assert "54000" in err(start(others[4]["id"], idem="side-other-4"))
    _engine_marks({"run_checked": True})  # it is the main run now: the place is free
    j(start(others[4]["id"], idem="side-other-4"))
    assert _side(sid)["status"] == "promoted"


def _level(p, level, base=1):
    return do_save("guided", "Bold", {"level": level}, pid=p["id"], base=base)


@needs_pg
def test_sql_a_saved_level_names_the_profiles_run(main):
    _, _, p = main
    rid = _run(p["id"])
    s = _level(p, "conservative")
    assert s["level_change_queued"] is True and queued() == [{"level": "conservative", "expected_run": rid}]
    assert j(f"public.kb_command_result('{s['level_command']}')")["state"] == "waiting"
    again = do_save("guided", "Bold", {"level": "conservative"}, pid=p["id"], base=2)
    assert again["level_command"] == s["level_command"] and len(queued()) == 1  # 0121: the one that waits, nothing new


@needs_pg
def test_sql_a_save_while_a_new_run_of_the_same_profile_waits_is_for_that_new_run(main):
    """In the evening: start the profile again, then change its level. The change is queued behind the new run and must
    land on it, as today; named after the old run it would be refused."""
    _, _, p = main
    rid = _run(p["id"])
    j(new_run(rid, p["id"]))
    _level(p, "conservative")
    assert queued()[-1] == {"level": "conservative", "after_new_run": "replace-key-1"}  # 0121: named by its key


@needs_pg
def test_sql_a_save_while_another_new_run_waits_is_for_the_old_run_only(main):
    _, _, p = main
    rid = _run(p["id"])
    j(new_run(rid, p["id"]))
    j("public.kb_new_run(8000, 'aggressive', 'today-key-2')")  # the newest waiting run is not this profile's
    _level(p, "conservative")
    assert queued()[-1] == {"level": "conservative", "expected_run": rid}
