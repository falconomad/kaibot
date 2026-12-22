"""#1984, migration 0110: a command may name the run it means (`expected_run`).

Until now Pause, Resume, Sell everything and the level change were applied to whatever run was current when the engine
took them, so a stale screen of run A could sell run B. Named and different: Resume, Sell everything and the level
change are refused, by the server with nothing queued and again by the engine. Null or unreadable is refused, never a
match. Not named: exactly as before. Pause is never refused for it: it pauses the current run and says so (buying on
after "I pressed Pause" is the worse mistake; a pause sells nothing and Resume undoes it)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from test_a6_command_order_restart import Killed, _kill_at_mark
from test_accept_reconcile_command import OTHER, OWNER, db, needs_pg, psql  # noqa: F401
from test_failsafe_drills import Account, daily_account
from test_m9_commands import _cmd, _events, _row
from test_m9_flatten_stop import _refuse_sales

ROOT = Path(__file__).resolve().parents[1]
M110 = ROOT / "migrations" / "0110_command_expected_run.sql"
M99 = ROOT / "migrations" / "0099_accept_foreign_fills_shown.sql"
SENT = {"resume": {}, "flatten_and_stop": {}, "set_level": {"level": "conservative"}}
UNREADABLE = [None, "", "abc", "12x", 1.5, -4, 0, True, [7], {"id": 7}, " 7", "7\n", "1" * 30]


def _state(a):
    return (a.eng.run and (a.eng.run["id"], a.eng.run["status"]), len(a.store.tables["segment"]), len(a.broker.orders),
            [(r["id"], r["status"]) for r in a.store.tables["run"]])


# ------------------------------------------------------------------ the engine


@pytest.mark.parametrize("kind", sorted(SENT))
def test_a_command_for_another_run_does_nothing_and_says_why(tmp_path, kind):
    a = Account(tmp_path)
    a.ticks(a.open1, 0, 5)
    before = _state(a)
    _cmd(a, kind, {**SENT[kind], "expected_run": a.rid + 1}, "k")
    a.eng.apply_commands()
    assert _state(a) == before
    p = _row(a, "k")["payload"]
    assert _row(a, "k")["applied_at"] and p["refused"] == "run_changed" and p["current_run"] == a.rid
    (e,) = _events(a, "command_rejected")
    assert e["code"] == "run_changed" and e["kind"] == kind and e["expected_run"] == a.rid + 1
    assert e["current_run"] == a.rid and _events(a, f"command_{kind}") == []
    a.eng.apply_commands()
    assert len(_events(a, "command_rejected")) == 1


@pytest.mark.parametrize("bad", UNREADABLE)
def test_a_sale_is_never_refused_because_the_id_cannot_be_read(tmp_path, bad):
    """Product, 22 Dec 2026: "Sell everything" is refused only when the current run is KNOWN to be another one. It is
    said that the run was not checked."""
    a = Account(tmp_path)
    _cmd(a, "flatten_and_stop", {"expected_run": bad}, "s")
    a.eng.apply_commands()
    p = _row(a, "s")["payload"]
    assert a.eng.run is None and "refused" not in p and _events(a, "command_rejected") == []
    assert p["run_checked"] is False and p["run_changed"] is False and p["current_run"] == a.rid
    assert _events(a, "command_flatten_and_stop")[0]["run_checked"] is False


def test_a_sale_goes_through_when_the_current_runs_own_id_cannot_be_read(tmp_path):
    a = Account(tmp_path)
    a.eng.run = {**a.eng.run, "id": "?"}
    assert a.eng._wrong_run("flatten_and_stop", {"expected_run": a.rid}) is None
    for kind in ("resume", "set_level"):
        assert a.eng._wrong_run(kind, {"expected_run": a.rid})[0] == "run_unreadable"


@pytest.mark.parametrize("kind", ["resume", "set_level"])
@pytest.mark.parametrize("bad", UNREADABLE)
def test_null_or_unreadable_is_refused_never_a_match(tmp_path, kind, bad):
    a = Account(tmp_path)
    before = _state(a)
    _cmd(a, kind, {**SENT[kind], "expected_run": bad}, "k")
    a.eng.apply_commands()
    assert _state(a) == before and _row(a, "k")["payload"]["refused"] == "run_unreadable"


@pytest.mark.parametrize("as_text", [False, True])
def test_the_run_it_means_is_current_so_it_is_applied(tmp_path, as_text):
    a = Account(tmp_path)
    rid = str(a.rid) if as_text else a.rid
    for i, (kind, pl) in enumerate([("pause", {}), *((k, SENT[k]) for k in ("resume", "set_level",
                                                                            "flatten_and_stop"))]):
        _cmd(a, kind, {**pl, "expected_run": rid}, f"run{i}")
    a.eng.apply_commands()
    assert _events(a, "command_rejected") == [] and a.eng.run is None
    for i in range(4):
        p = _row(a, f"run{i}")["payload"]
        assert p["current_run"] == a.rid and p["run_changed"] is False and "error" not in p
        assert p["run_checked"] is True


def test_without_the_key_nothing_is_different(tmp_path):
    a = Account(tmp_path)
    for kind, pl in (("pause", {}), *SENT.items()):
        _cmd(a, kind, dict(pl), kind)
    a.eng.apply_commands()
    for kind, pl in (("pause", {}), *SENT.items()):
        assert _row(a, kind)["payload"] == pl and _events(a, f"command_{kind}") == [pl]


@pytest.mark.parametrize("kind", ["flatten_and_stop", "resume", "set_level"])
def test_a_waiting_new_run_starts_first_and_the_command_for_the_old_one_is_refused(tmp_path, monkeypatch, kind):
    """The command was right when it was queued; behind it the old book is sold and the new run starts."""
    a = daily_account(tmp_path, monkeypatch)
    a.day1()
    a.ticks(a.open2, 0, 10)
    venue = _refuse_sales(a.broker, "B")
    _cmd(a, "new_run", {"amount_usd": 8000, "level": "aggressive"}, "nr")
    _cmd(a, kind, {**SENT[kind], "expected_run": a.rid}, "k")
    a.eng.apply_commands()
    assert _row(a, "nr")["applied_at"] is None and _row(a, "k")["applied_at"] is None  # both wait
    venue["down"] = False
    for i in range(10, 15):
        a.ticks(a.open2, i, i + 1)
        a.eng.apply_commands()
    new = a.eng.run
    assert new["id"] != a.rid and new["status"] in ("scheduled", "running") and new["level"] == "aggressive"
    p = _row(a, "k")["payload"]
    assert p["refused"] == "run_changed" and p["current_run"] == new["id"]


def test_a_pause_for_another_run_pauses_the_current_one_and_says_so(tmp_path):
    a = Account(tmp_path)
    for i, exp in enumerate((a.rid + 1, None, "abc")):
        a.eng._set_run_status("running")
        _cmd(a, "pause", {"expected_run": exp}, f"p{i}")
        a.eng.apply_commands()
        assert a.eng.run["status"] == "paused", exp
    p = _row(a, "p0")["payload"]
    assert p["run_changed"] is True and p["current_run"] == a.rid and "refused" not in p
    assert _events(a, "command_pause")[0]["run_changed"] is True and _events(a, "command_rejected") == []


def test_a_pause_with_no_run_at_all_says_that_nothing_was_paused(tmp_path):
    a = Account(tmp_path)
    a.eng._end_run("stopped", "stopped by user")
    _cmd(a, "pause", {"expected_run": a.rid}, "p")
    a.eng.apply_commands()
    p = _row(a, "p")["payload"]
    assert p["refused"] == "run_changed" and p["current_run"] is None and "nothing was paused" in p["error"]


def test_a_sale_finished_before_a_crash_is_done_not_refused(tmp_path, monkeypatch):
    """The run ended, the mark was lost: after the restart there is no run, and that is what was asked for."""
    a = Account(tmp_path)
    _cmd(a, "flatten_and_stop", {"expected_run": a.rid}, "s")
    _kill_at_mark(a, monkeypatch)
    with pytest.raises(Killed):
        a.eng.apply_commands()
    a.restart()
    assert a.eng.run is None
    a.eng.apply_commands()
    p = _row(a, "s")["payload"]
    assert _row(a, "s")["applied_at"] and _events(a, "command_rejected") == []
    assert (p["run_checked"], p["run_changed"], p["current_run"]) == (True, False, None) and "refused" not in p


@pytest.mark.parametrize("crash", [True, False])
def test_a_sale_with_no_run_left_is_not_refused_because_the_runs_row_cannot_be_read(tmp_path, monkeypatch, crash):
    """Never "nothing was done" on a failed read: the stocks were sold before the restart. Said as not checked."""
    a = Account(tmp_path)
    _cmd(a, "flatten_and_stop", {"expected_run": a.rid}, "s")
    if crash:
        _kill_at_mark(a, monkeypatch)
        with pytest.raises(Killed):
            a.eng.apply_commands()
        a.restart()
    else:
        a.eng._end_run("stopped", "stopped by user")
    real = a.eng.store.select

    def select(table, *args, **kw):
        if table == "run":
            raise ConnectionError("no answer")
        return real(table, *args, **kw)

    monkeypatch.setattr(a.eng.store, "select", select)
    a.eng.apply_commands()
    p = _row(a, "s")["payload"]
    assert _row(a, "s")["applied_at"] and "refused" not in p and "error" not in p
    assert (p["run_checked"], p["run_changed"]) == (False, False) and _events(a, "command_rejected") == []


def test_a_sale_without_a_run_whose_own_run_cannot_be_found_is_refused(tmp_path):
    a = Account(tmp_path)
    a.eng._end_run("stopped", "stopped by user")
    _cmd(a, "flatten_and_stop", {"expected_run": a.rid + 99}, "s")
    a.eng.apply_commands()
    assert _row(a, "s")["payload"]["refused"] == "run_changed"


def test_a_refused_command_lifts_the_block_it_had_put_on_buys(tmp_path):
    a = Account(tmp_path)
    c = _cmd(a, "flatten_and_stop", {"expected_run": a.rid + 1}, "s")
    a.eng._cmd_wait(str(c["id"]), "flatten_and_stop", "waiting")
    a.eng.apply_commands()
    assert a.eng._cmd_waiting == {}


# ------------------------------------------------------------------ the file


def _code(p):
    return re.sub(r"--[^\n]*", "", p.read_text())


def test_0110_changes_no_signature_and_no_table():
    sql = _code(M110).lower()
    assert re.findall(r"create or replace function ([\w.]+)\(", sql) == [
        "kaibot.command_run_id", "kaibot.current_run_id", "public.kb_command", "public.kb_command_result"]
    for word in ("alter table", "create table", "drop ", "truncate", "delete ", "update ", "to anon",
                 "to service_role"):
        assert word not in sql, word
    assert sql.count("security definer set search_path = ''") == 4 and "if lvl > 110 then" in sql


def test_accept_reconcile_is_0099s_text_unchanged():
    def part(p):
        s = _code(p)
        i = s.index("    reason := btrim(")
        return re.sub(r"\s+", " ", s[i:s.index("from jsonb_array_elements(shown) x));", i)])

    assert part(M110) == part(M99)


# ------------------------------------------------------------------ the server


def _run(status="running", kind="paper"):
    return int(psql(f"insert into kaibot.run (amount_usd, level, status, kind) values (5000, 'balanced', '{status}', "
                    f"'{kind}') returning id;", uid=None).stdout.split()[0])


@pytest.fixture
def runs(db):  # noqa: F811
    psql("update kaibot.run set status = 'ended' where status in ('scheduled', 'running', 'paused');", uid=None)
    old = _run("ended")
    yield old, _run()
    psql("update kaibot.run set status = 'ended' where status in ('scheduled', 'running', 'paused');", uid=None)


KEY = iter(range(10**6))


def send(kind, payload, key=None, uid=OWNER):
    """The answer, or (code, hint, detail) of the refusal."""
    key = key or f"expected-run-{next(KEY)}"
    body = json.dumps(payload).replace("'", "''")
    r = psql(f"\\set VERBOSITY verbose\nselect public.kb_command('{kind}', '{key}', '{body}'::jsonb);",
             uid, check=False)
    if r.returncode == 0:
        return json.loads(r.stdout.strip().splitlines()[-1])
    code = re.search(r"ERROR:\s+(\w{5}):", r.stderr)[1]
    hint = re.search(r"HINT:\s+(\w+)", r.stderr)
    det = re.search(r"DETAIL:\s+(\{.*\})", r.stderr)
    return code, hint and hint[1], det and json.loads(det[1])


def queued():
    return [json.loads(x) for x in psql("select payload::text from kaibot.command order by id;",
                                        uid=None).stdout.split("\n") if x.strip()]


def result(key, uid=OWNER):
    return json.loads(psql(f"select public.kb_command_result('{key}');", uid).stdout.strip().splitlines()[-1])


@needs_pg
@pytest.mark.parametrize("kind", sorted(SENT))
def test_sql_another_run_is_refused_and_nothing_is_queued(runs, kind):
    old, cur = runs
    n = len(queued())
    assert send(kind, {**SENT[kind], "expected_run": old}) == ("KB412", "run_changed",
                                                               {"expected_run": old, "current_run": cur})
    psql(f"update kaibot.run set status = 'stopped' where id = {cur};", uid=None)
    assert send(kind, {**SENT[kind], "expected_run": cur}) == ("KB412", "run_changed",
                                                               {"expected_run": cur, "current_run": None})
    assert len(queued()) == n


@needs_pg
@pytest.mark.parametrize("bad", UNREADABLE)
def test_sql_null_or_unreadable_is_refused_and_only_a_sale_is_queued(runs, bad):
    n = len(queued())
    for kind in ("resume", "set_level"):
        assert send(kind, {**SENT[kind], "expected_run": bad})[:2] == ("KB412", "run_unreadable"), kind
    assert len(queued()) == n
    assert send("flatten_and_stop", {"expected_run": bad}) == {
        "queued": True, "run_checked": False, "run_changed": False, "current_run": runs[1]}
    assert queued()[-1] == {"expected_run": None} and len(queued()) == n + 1


@needs_pg
def test_sql_the_current_run_is_queued_with_its_id(runs):
    _, cur = runs
    for exp in (cur, str(cur)):
        for kind, pl in (("pause", {}), *SENT.items()):
            assert send(kind, {**pl, "expected_run": exp, "extra": 1}) == {
                "queued": True, "run_checked": True, "run_changed": False, "current_run": cur}
            assert queued()[-1] == {**pl, "expected_run": cur}


@needs_pg
def test_sql_without_the_key_it_is_todays_answer_and_todays_row(runs):
    for kind, pl in (("pause", {}), *SENT.items()):
        assert send(kind, {**pl, "extra": 1}) == {"queued": True} and queued()[-1] == pl
    assert json.loads(psql("select public.kb_command('pause', 'no-payload-1');", OWNER).stdout.strip()) == {
        "queued": True}


@needs_pg
def test_sql_a_pause_is_always_queued_and_says_whether_the_run_changed(runs):
    old, cur = runs
    assert send("pause", {"expected_run": old}) == {"queued": True, "run_checked": True, "run_changed": True,
                                                    "current_run": cur}
    assert send("pause", {"expected_run": None}) == {"queued": True, "run_checked": False, "run_changed": False,
                                                     "current_run": cur}
    assert queued()[-2:] == [{"expected_run": old}, {"expected_run": None}]


@needs_pg
def test_sql_only_a_paper_run_is_the_current_one_and_the_newest(runs):
    _, cur = runs
    newer = _run("scheduled")
    assert send("resume", {"expected_run": cur})[1] == "run_changed"
    assert send("resume", {"expected_run": newer})["queued"] is True


@needs_pg
def test_sql_a_second_try_with_the_same_key_gets_the_first_answer(runs):
    """The first answer was lost and the sale has ended the run since: the retry is not a refusal."""
    _, cur = runs
    assert send("flatten_and_stop", {"expected_run": cur}, "retry-key-1")["queued"] is True
    psql(f"update kaibot.run set status = 'stopped' where id = {cur};", uid=None)
    n = len(queued())
    assert send("flatten_and_stop", {"expected_run": cur}, "retry-key-1")["queued"] is True and len(queued()) == n


@needs_pg
def test_sql_the_same_key_with_other_content_is_refused_and_says_what_is_stored(runs):
    """QA-Ops on #1987: the retry's own id was reported as checked while the stored command had none."""
    old, cur = runs
    sale = "flatten_and_stop"
    for i, (first, kind, again) in enumerate([
            ((sale, {}), sale, {"expected_run": cur}),
            ((sale, {"expected_run": None}), sale, {"expected_run": old}),
            ((sale, {"expected_run": None}), sale, {"expected_run": cur}),
            ((sale, {"expected_run": cur}), sale, {"expected_run": None}),
            (("pause", {"expected_run": old}), "pause", {"expected_run": cur}),
            (("pause", {"expected_run": cur}), sale, {"expected_run": cur}),
            (("pause", {}), sale, {}),
            (("pause", {"expected_run": cur}), sale, {}),
            (("set_level", {"level": "balanced", "expected_run": cur}), "set_level",
             {"level": "aggressive", "expected_run": cur}),
            (("set_level", {"level": "balanced"}), "set_level", {"level": "aggressive"})]):
        key = f"other-content-{i}"
        assert send(*first, key)["queued"] is True
        n, stored = len(queued()), queued()[-1]
        assert send(kind, again, key) == ("KB412", "key_used", {
            "kind": first[0], "expected_run": stored.get("expected_run"), "current_run": cur}), i
        assert len(queued()) == n and queued()[-1] == stored


@needs_pg
def test_sql_the_same_press_again_is_answered_from_the_stored_command(runs):
    old, cur = runs
    send("flatten_and_stop", {"expected_run": None}, "stored-key-1")
    unchecked = {"queued": True, "run_checked": False, "run_changed": False, "current_run": cur}
    assert send("flatten_and_stop", {"expected_run": "abc"}, "stored-key-1") == unchecked
    send("flatten_and_stop", {}, "stored-key-2")
    assert send("flatten_and_stop", {"expected_run": None}, "stored-key-2") == unchecked
    assert send("flatten_and_stop", {}, "stored-key-2") == {"queued": True}
    assert send("pause", {"expected_run": old}, "stored-key-3") == send("pause", {"expected_run": old}, "stored-key-3")
    psql("update kaibot.command set applied_at = now(), payload = payload || '{\"run_checked\": false, "
         f"\"run_changed\": false, \"current_run\": {old}}}'::jsonb where idempotency_key = 'stored-key-3';", uid=None)
    assert send("pause", {"expected_run": str(old)}, "stored-key-3") == {**unchecked, "current_run": old}


@needs_pg
def test_sql_the_page_can_read_what_became_of_its_command(runs):
    old, cur = runs
    assert result("never-sent-1")["state"] == "unknown"
    send("resume", {"expected_run": cur}, "result-key-1")
    assert result("result-key-1") == {"state": "waiting", "kind": "resume", "reason": None, "message": None,
                                      "expected_run": cur, "current_run": None, "run_changed": False,
                                      "run_checked": None}

    def becomes(extra):
        psql("update kaibot.command set applied_at = now(), payload = payload || '" + json.dumps(extra)
             + "'::jsonb where idempotency_key = 'result-key-1';", uid=None)
        return result("result-key-1")

    r = becomes({"current_run": cur, "run_changed": False, "run_checked": True})
    assert r["state"] == "done" and r["run_checked"] is True
    r = becomes({"refused": "run_changed", "error": "meant for another run", "current_run": old})
    assert (r["state"], r["reason"], r["message"], r["current_run"]) == ("refused", "run_changed",
                                                                         "meant for another run", old)
    psql("update kaibot.command set payload = '{\"error\": \"boom\"}' where idempotency_key = 'result-key-1';",
         uid=None)
    assert result("result-key-1")["state"] == "failed"


@needs_pg
def test_sql_a_repeat_of_a_command_the_engine_refused_says_so(runs):
    old, cur = runs
    send("resume", {"expected_run": cur}, "refused-key-1")
    psql("update kaibot.command set applied_at = now(), payload = payload || '{\"refused\": \"run_changed\", "
         f"\"current_run\": {old}}}'::jsonb where idempotency_key = 'refused-key-1';", uid=None)
    assert send("resume", {"expected_run": cur}, "refused-key-1") == (
        "KB412", "run_changed", {"expected_run": cur, "current_run": old})


@needs_pg
def test_sql_owner_only(runs):
    _, cur = runs
    assert send("resume", {"expected_run": cur}, uid=OTHER)[0] == "42501"
    r = psql("select public.kb_command_result('result-key-1');", OTHER, check=False)
    assert r.returncode and "not authorised" in r.stderr
    for role in ("anon", "service_role"):
        assert psql(f"select has_function_privilege('{role}', 'public.kb_command_result(text)', 'execute');",
                    uid=None).stdout.split()[0] == "f"
