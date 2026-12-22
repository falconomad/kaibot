"""Migration 0101 (B7-5 backend half, #1622): a push notification when a rule's test finishes.

The web half (#1843) reads a waiting test again every minute. This half: when kb_helper_rule_test_finish ends a
request (`running` -> `done` or `could_not_run`), an AFTER UPDATE trigger on kaibot.rule_test_request writes one
'rule_test' notification for the owner through 0074's kaibot.notify_emit (owner's devices with the category on,
quiet hours respected). The trigger never fails or holds the finish: any error is a WARNING. Only the owner's own
rules notify (the owner's devices never hear about another account's rule).

The file checks run everywhere; the database checks need the scratch Postgres of tests/pg_scratch.py
(KAIBOT_TEST_PG; CI builds it)."""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MIG = next((ROOT / "migrations").glob("0101_*.sql"))
PG = os.environ.get("KAIBOT_TEST_PG")
needs_pg = pytest.mark.skipif(not PG, reason="set KAIBOT_TEST_PG to a scratch Postgres with migration 0101 applied")
OWNER, HELPER, OTHER = (f"00000000-0000-0000-0000-00000000000{i}" for i in (1, 2, 3))
RULE = {"name": "Calm momentum", "universe": {"kind": "sp500"}, "signals": ["mom_12_1", "calm"],
        "holds": {"top": 10, "keep_until_rank": 20}, "cadence": {"every": "week", "day": "wed"},
        "filter": "index_trend", "why": "Steady winners keep winning for a few months."}
CATS = ["plan", "reminder", "order", "summary", "safety", "rule_test"]


def _code() -> str:
    return "\n".join(ln for ln in MIG.read_text().splitlines() if not ln.lstrip().startswith("--")).lower()


# ---------------------------------------------------------------- the file


def test_0101_changes_only_what_it_says():
    s = _code()
    assert not re.search(r"\b(drop table|drop function|truncate|delete from|drop trigger)\b", s)
    # the two category checks are widened (dropped by their found name, added again with the new kind)
    assert s.count("drop constraint") == 2 and "notify_device_categories_known" in s
    assert "notify_message_category_known" in s
    # kb_helper_rule_test_finish and the notify functions of 0074/0098 are not re-created
    assert re.findall(r"create or replace function (\w+\.\w+)\(", s) == [
        "kaibot.notify_rule_test_text", "kaibot.notify_rule_test_finished"]
    assert "when (old.state = 'running' and new.state in ('done', 'could_not_run'))" in s


def test_the_trigger_swallows_every_error_and_waits_a_quarter_second_at_most():
    body = _code().split("create or replace function kaibot.notify_rule_test_finished", 1)[1].split("end $$;", 1)[0]
    assert "exception when others then" in body and "raise warning" in body
    assert "set_config('lock_timeout', '250ms', true)" in body
    assert "return null;" in body


def test_the_migration_record_lists_0101():
    doc = (ROOT / "docs" / "ops" / "migrations_pending.md").read_text()
    assert re.search(r"^- 0101: \*\*(pending|applied [^*]*2026[^*]*)\*\*", doc, re.M)
    assert "migrations/0101_rule_test_push.sql" in doc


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


CLEAN = """set session_replication_role = replica;
  delete from kaibot.notify_delivery; delete from kaibot.notify_message; delete from kaibot.notify_device;
  delete from kaibot.rule_test_request; delete from kaibot.user_rule; delete from kaibot.trial_registry;
  set session_replication_role = origin;"""


@pytest.fixture(autouse=True)
def _clean_after():
    yield
    if PG:  # 0074's tests count every device and message: leave none behind
        psql(CLEAN)


@pytest.fixture
def frozen():
    psql(f"""
      set session_replication_role = replica;
      delete from kaibot.notify_delivery; delete from kaibot.notify_message; delete from kaibot.notify_device;
      delete from kaibot.rule_test_request; delete from kaibot.user_rule; delete from kaibot.trial_registry;
      set session_replication_role = origin;
      insert into auth.users (id) values ('{OWNER}'), ('{HELPER}'), ('{OTHER}') on conflict do nothing;
      insert into kaibot.owner (user_id) values ('{OWNER}') on conflict do nothing;
      insert into kaibot.helper (user_id, name) values ('{HELPER}', 'mac helpers') on conflict do nothing;
      insert into kaibot.notify_device (user_id, channel, endpoint, p256dh, auth, device)
        values ('{OWNER}', 'webpush', 'https://web.push.apple.com/QWERTY', 'BPk', 'au', 'iPhone');""")
    r = call(f"public.kb_rule_save({lit(RULE)}, null)", OWNER)
    call(f"public.kb_rule_freeze({r['id']}, '{r['plan_sha256']}')", OWNER)
    return call("public.kb_helper_rule_test_next()", HELPER)["request"]


def result() -> dict:
    return {"verdict": "did_not_pass", "sentence": "x", "window": {"from": "2017-05-01", "to": "2024-12-31"},
            "holdout": {"kept_unseen_from": "2025-01-01", "final_check_used": False},
            "chart": [{"date": "2017-05-31", "rule": 100, "spy_same_exposure": 100}]}


def trial(req: dict, n: int = 1) -> dict:
    row = {"strategy": f"user_rule_{req['rule_id']}", "prereg_sha256": req["prereg_sha256"], "owner": req["owner"],
           "primary": False, "n_trials": n}
    return {"trial_id": f"user_rule_{req['rule_id']}_test_{req['id']}", "ts": "2026-12-16T22:00:00Z",
            "strategy": row["strategy"], "n_trials": n, "row": row}


def finish(req: dict, state: str = "done", res: dict | None = None, n: int = 1) -> str:
    return f"public.kb_helper_rule_test_finish({req['id']}, '{state}', {lit(res or result())}, {lit(trial(req, n))})"


def messages() -> list[dict]:
    out = psql("""select coalesce(jsonb_agg(jsonb_build_object('key', m.key, 'category', m.category, 'title', m.title,
                    'body', m.body, 'url', m.url, 'deliveries', (select count(*) from kaibot.notify_delivery d
                    where d.message_id = m.id)) order by m.id), '[]') from kaibot.notify_message m;""").stdout
    return json.loads(out.strip().splitlines()[-1])


@needs_pg
def test_a_finished_test_sends_one_notification_to_the_owners_device(frozen):
    assert messages() == []
    call(finish(frozen), HELPER)
    (m,) = messages()
    assert m["category"] == "rule_test" and m["deliveries"] == 1
    assert m["title"] == "Your rule's test is in"
    assert m["body"] == "“Calm momentum” did not pass its test. Open it to see why."
    assert m["url"] == f"/rule/rules/{frozen['rule_id']}"


@needs_pg
def test_a_test_that_could_not_run_says_what_was_missing(frozen):
    call(finish(frozen, "could_not_run", {"missing": "no daily bars for ZZZ"}, 0), HELPER)
    (m,) = messages()
    assert m["category"] == "rule_test" and m["title"] == "Your rule's test could not run"
    assert m["body"] == "“Calm momentum”: no daily bars for ZZZ."


@needs_pg
def test_the_texts_of_every_outcome():
    def text(kind, state, verdict, missing="x"):
        return psql(f"select title || ' | ' || body from kaibot.notify_rule_test_text('{kind}', '{state}', "
                    f"{'null' if verdict is None else repr(verdict)}, 'R', '{missing}');").stdout.strip()

    assert text("test", "done", "passed") == "Your rule's test is in | “R” passed its test. Open it to see the result."
    final = text("final_check", "done", "passed")
    assert final.startswith("Your rule's final check is in | “R” passed its final check")
    assert text("test", "could_not_run", None, "") == "Your rule's test could not run | “R”: the test could not run."


@needs_pg
def test_a_device_with_the_category_off_gets_nothing(frozen):
    psql("update kaibot.notify_device set categories = '{plan,order,summary,safety}';")
    call(finish(frozen), HELPER)
    (m,) = messages()
    assert m["deliveries"] == 0


@needs_pg
def test_another_accounts_rule_never_reaches_the_owners_phone(frozen):
    psql(f"""set session_replication_role = replica;
             update kaibot.rule_test_request set owner = '{OTHER}' where id = {frozen['id']};
             set session_replication_role = origin;""")
    psql(f"select {finish({**frozen, 'owner': OTHER})};", HELPER)
    assert messages() == []


@needs_pg
def test_a_broken_notification_never_fails_the_finish(frozen):
    out = psql(f"""begin;
      alter table kaibot.notify_message rename to notify_message_gone;
      select {finish(frozen)}->>'state';
      rollback;""", HELPER)
    assert out.stdout.strip().splitlines()[-1] == "done"
    assert "WARNING" in out.stderr and "not sent" in out.stderr


@needs_pg
def test_the_new_kind_is_on_by_default_and_a_device_may_choose_it():
    psql(CLEAN + f"""
             insert into auth.users (id) values ('{OWNER}') on conflict do nothing;
             insert into kaibot.owner (user_id) values ('{OWNER}') on conflict do nothing;
             insert into kaibot.notify_device (user_id, channel, endpoint, p256dh, auth)
               values ('{OWNER}', 'webpush', 'https://web.push.apple.com/D1', 'BPk', 'au');""")
    got = psql("select categories from kaibot.notify_device;").stdout.strip()
    assert got == "{" + ",".join(CATS) + "}"
    r = psql("update kaibot.notify_device set categories = '{rule_test,bogus}';", check=False)
    assert r.returncode and "notify_device_categories_known" in r.stderr
