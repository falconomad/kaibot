"""Migration 0082 (#1392, decision 25): the rule test runner's two helper-only functions and kb_rule_result's note.

The file checks run everywhere; the database checks need the scratch Postgres of tests/pg_scratch.py
(KAIBOT_TEST_PG; CI builds it). The owner freezes a rule through 0073 (the budget is counted there), the helper
takes the request, ends it with its result and trial row, and the owner reads the result back."""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
M82 = ROOT / "migrations" / "0082_rule_test_runner.sql"
PG = os.environ.get("KAIBOT_TEST_PG")
needs_pg = pytest.mark.skipif(not PG, reason="set KAIBOT_TEST_PG to a scratch Postgres with migration 0082 applied")
OWNER, HELPER, OTHER = (f"00000000-0000-0000-0000-00000000000{i}" for i in (1, 2, 3))
RULE = {"name": "Calm momentum", "universe": {"kind": "sp500"}, "signals": ["mom_12_1", "calm"],
        "holds": {"top": 10, "keep_until_rank": 20}, "cadence": {"every": "week", "day": "wed"},
        "filter": "index_trend", "why": "Steady winners keep winning for a few months."}
FNS = ["public.kb_helper_rule_test_next", "public.kb_helper_rule_test_finish", "public.kb_rule_result"]


def _code() -> str:
    return "\n".join(ln for ln in M82.read_text().splitlines() if not ln.lstrip().startswith("--")).lower()


# ---------------------------------------------------------------- the file


def test_0082_is_additive_and_every_function_checks_its_caller_first():
    s = _code()
    assert not re.search(r"\b(drop|truncate|alter table|alter function|delete from)\b", s)
    assert re.findall(r"create or replace function (\w+\.\w+)\(", s) == FNS
    for body in s.split("create or replace function ")[1:]:
        head, code = body.split("as $$", 1)
        assert "security definer set search_path = ''" in head
        first = code.split("\nbegin\n", 1)[1].lstrip()
        who = "is_owner" if head.startswith("public.kb_rule_result") else "is_helper"
        assert first.startswith(f"if not kaibot.{who}() then raise exception 'not authorised'")
    assert " to anon" not in s and " to service_role" not in s
    assert "on conflict (trial_id) do nothing" in s  # insert only: 0015's triggers refuse every update
    assert "for update skip locked" in s  # two runners never take the same request
    # the runner never creates a request: the budget stays 0073's, counted at freeze
    assert "insert into kaibot.rule_test_request" not in s


def test_the_migration_record_lists_0082():
    # pending until Product applied it on 15 Dec 2026; the record then names the date and the history row
    doc = (ROOT / "docs" / "ops" / "migrations_pending.md").read_text()
    assert re.search(r"^- 0082: \*\*(pending|applied [^*]*2026[^*]*)\*\*", doc, re.M)
    assert "migrations/0082_rule_test_runner.sql" in doc


# ---------------------------------------------------------------- the database


def psql(sql: str, uid: str | None = None, check: bool = True):
    r = subprocess.run(["psql", *shlex.split(PG), "-tA", "-q", "-v", "ON_ERROR_STOP=1"],
                       input=f"set test.uid = '{uid or ''}';\n{sql}", capture_output=True, text=True)
    if check and r.returncode:
        raise AssertionError(r.stderr)
    return r


def lit(v: object) -> str:
    return "'" + json.dumps(v).replace("'", "''") + "'::jsonb"


def call(sql: str, uid: str | None):
    out = psql(f"select {sql};", uid).stdout.strip().splitlines()
    return json.loads(out[-1]) if out and out[-1] else None


def error(sql: str, uid: str | None) -> str:
    r = psql(f"select {sql};", uid, check=False)
    assert r.returncode, "expected an error"
    return r.stderr


@pytest.fixture
def frozen():
    psql(f"""
      set session_replication_role = replica;
      delete from kaibot.rule_test_request; delete from kaibot.user_rule; delete from kaibot.trial_registry;
      set session_replication_role = origin;
      insert into auth.users (id) values ('{OWNER}'), ('{HELPER}'), ('{OTHER}') on conflict do nothing;
      insert into kaibot.owner (user_id) values ('{OWNER}') on conflict do nothing;
      insert into kaibot.helper (user_id, name) values ('{HELPER}', 'mac helpers') on conflict do nothing;""")
    rid = []
    for k in range(2):
        r = call(f"public.kb_rule_save({lit({**RULE, 'name': f'Rule {k}'})}, null)", OWNER)
        call(f"public.kb_rule_freeze({r['id']}, '{r['plan_sha256']}')", OWNER)
        rid.append(r["id"])
    return rid


def result(to: str = "2024-12-31") -> dict:
    return {"verdict": "did_not_pass", "sentence": "x", "window": {"from": "2017-05-01", "to": to},
            "holdout": {"kept_unseen_from": "2025-01-01", "final_check_used": False},
            "chart": [{"date": "2017-05-31", "rule": 100, "spy_same_exposure": 100},
                      {"date": to, "rule": 101, "spy_same_exposure": 102}]}


def trial(req: dict, n: int = 1, **kw) -> dict:
    row = {"strategy": f"user_rule_{req['rule_id']}", "prereg_sha256": req["prereg_sha256"], "owner": req["owner"],
           "primary": False, "n_trials": n, **kw}
    return {"trial_id": f"user_rule_{req['rule_id']}_test_{req['id']}", "ts": "2026-12-16T22:00:00Z",
            "strategy": row["strategy"], "n_trials": n, "row": row}


def finish(req: dict, state: str = "done", res: dict | None = None, tr: dict | None = None, uid: str = HELPER):
    return f"public.kb_helper_rule_test_finish({req['id']}, '{state}', {lit(res or result())}, {lit(tr or trial(req))})"


@needs_pg
def test_only_the_helper_moves_a_test(frozen):
    for uid in (OWNER, OTHER, None):
        assert "not authorised" in error("public.kb_helper_rule_test_next()", uid)
        assert "not authorised" in error("public.kb_helper_rule_test_finish(1, 'done', '{}', '{}')", uid)
    out = psql("""select has_function_privilege('anon', 'public.kb_helper_rule_test_next()', 'execute'),
                         has_function_privilege('authenticated', 'public.kb_helper_rule_test_next()', 'execute'),
                         has_function_privilege('service_role',
                           'public.kb_helper_rule_test_finish(bigint, text, jsonb, jsonb)', 'execute');""").stdout
    assert out.strip() == "f|t|f"


@needs_pg
def test_next_takes_the_oldest_once_and_the_rule_is_testing(frozen):
    a = call("public.kb_helper_rule_test_next()", HELPER)
    assert a["rule"]["id"] == frozen[0] and a["request"]["rule_id"] == frozen[0]
    assert a["rule"]["state"] == "testing" and a["rule"]["prereg_sha256"] == a["request"]["prereg_sha256"]
    assert a["rule"]["prereg_text"].startswith("# Pre-registration: user rule")
    for k in ("size", "stop", "exit", "price"):
        assert not any(k in key for key in a["rule"])
    # the runner's two keys on what 0073 really froze: the text is the pre-registration, and the row compiles
    import sys

    sys.path.insert(0, str(ROOT / "src"))
    from kaibot.evaluation import prereg
    from kaibot.strategies import user_rule

    name = f"user_rule_{frozen[0]}"
    assert prereg.require_frozen(name, a["rule"]["prereg_text"], a["rule"]["prereg_sha256"])
    compiled = user_rule.compile_rule(a["rule"])
    assert compiled.name == name and compiled.signal_keys == ("mom_12_1", "calm") and compiled.weekday == 2
    assert (compiled.hold_top, compiled.keep_rank, compiled.market_filter) == (10, 20, True)
    b = call("public.kb_helper_rule_test_next()", HELPER)
    assert b["rule"]["id"] == frozen[1]
    assert call("public.kb_helper_rule_test_next()", HELPER) is None  # both running: the queue is empty
    seen = call(f"public.kb_rule_result({frozen[0]})", OWNER)
    assert seen["request"]["state"] == "running" and seen["result_note"] == "being tested now"


@needs_pg
def test_a_request_left_running_for_six_hours_is_taken_again(frozen):
    a = call("public.kb_helper_rule_test_next()", HELPER)
    rid = a["request"]["id"]
    psql(f"update kaibot.rule_test_request set started_at = now() - interval '7 hours' where id = {rid};")
    again = call("public.kb_helper_rule_test_next()", HELPER)  # the oldest first: the stale one
    assert again["request"]["id"] == a["request"]["id"] and again["request"]["taken_again"] is True
    nxt = call("public.kb_helper_rule_test_next()", HELPER)
    assert nxt["request"]["rule_id"] == frozen[1] and nxt["request"]["taken_again"] is False


@needs_pg
def test_finish_writes_the_result_and_the_trial_row_and_the_owner_reads_it(frozen):
    req = call("public.kb_helper_rule_test_next()", HELPER)["request"]
    out = call(finish(req), HELPER)
    assert out["state"] == "done" and out["trial_id"] == f"user_rule_{req['rule_id']}_test_{req['id']}"
    row = psql(f"select strategy, n_trials from kaibot.trial_registry where trial_id = '{out['trial_id']}';").stdout
    assert row.strip() == f"user_rule_{req['rule_id']}|1"
    seen = call(f"public.kb_rule_result({req['rule_id']})", OWNER)
    assert seen["rule"]["state"] == "tested" and seen["request"]["trial_id"] == out["trial_id"]
    assert seen["result"]["verdict"] == "did_not_pass" and seen["result_note"] is None
    assert "not running" in error(finish(req), HELPER)  # a finished test is never changed
    # the budget is 0073's and is not touched by the runner: two tests used
    assert call("public.kb_rule_budget()", OWNER)["used"] == 2


@needs_pg
def test_could_not_run_says_what_was_missing_and_still_counts(frozen):
    req = call("public.kb_helper_rule_test_next()", HELPER)["request"]
    assert "missing" in error(finish(req, "could_not_run", {"verdict": None}), HELPER)
    out = call(finish(req, "could_not_run", {"missing": "no daily bars for ZZZ"}, trial(req, 0)), HELPER)
    assert out["state"] == "could_not_run"
    assert call("public.kb_rule_budget()", OWNER)["used"] == 2
    assert call(f"public.kb_rule_result({req['rule_id']})", OWNER)["result"]["missing"] == "no daily bars for ZZZ"


@needs_pg
@pytest.mark.parametrize("res, words", [
    ({**result(), "verdict": "maybe"}, "verdict"),
    (result(to="2025-01-01"), "before the hold-out"),
    ({**result(), "holdout": {"kept_unseen_from": "2025-01-01", "final_check_used": True}}, "final check"),
    ({**result(), "chart": [{"date": "2025-02-03", "rule": 1, "spy_same_exposure": 1}]}, "inside the window"),
    ({k: v for k, v in result().items() if k != "window"}, "before the hold-out"),
])
def test_a_result_never_reaches_the_hold_out(frozen, res, words):
    req = call("public.kb_helper_rule_test_next()", HELPER)["request"]
    assert words in error(finish(req, res=res), HELPER)
    assert call(f"public.kb_rule_result({req['rule_id']})", OWNER)["result"] is None


@needs_pg
@pytest.mark.parametrize("patch, words", [
    ({"strategy": "trend_momentum"}, "is not user_rule"),
    ({"prereg_sha256": "0" * 64}, "pre-registration"),
    ({"owner": OTHER}, "this user"),
    ({"primary": True}, "primary"),
    ({"n_trials": 0}, "n_trials"),
])
def test_the_trial_row_must_be_this_rules_and_counted(frozen, patch, words):
    req = call("public.kb_helper_rule_test_next()", HELPER)["request"]
    tr = trial(req)
    tr["row"].update(patch)
    if "strategy" in patch:
        tr["strategy"] = patch["strategy"]
    if "n_trials" in patch:
        tr["n_trials"] = patch["n_trials"]
    assert words in error(finish(req, tr=tr), HELPER)
    assert psql("select count(*) from kaibot.trial_registry;").stdout.strip() == "0"


@needs_pg
def test_a_trial_id_of_another_rule_is_refused(frozen):
    psql("""insert into kaibot.trial_registry (trial_id, strategy, n_trials, "row")
            values ('taken', 'trend_momentum', 1, '{}');""")
    req = call("public.kb_helper_rule_test_next()", HELPER)["request"]
    tr = {**trial(req), "trial_id": "taken"}
    assert "belongs to another rule" in error(finish(req, tr=tr), HELPER)
