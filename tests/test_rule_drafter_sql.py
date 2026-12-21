"""R9 "Describe an idea" (#1457; decision 25 section 2 point 7): migration 0085, the rule drafter's server half.

The drafter's answer is checked against 0073's rules before anyone sees it (no price, size, stop or exit can get
through), every call is reserved and settled in the engine's LLM ledger (so it counts in the caps of 0025/0026),
nothing creates a trial or spends a test, and a linked draft's use is written into the test plan and the frozen
pre-registration. Needs a scratch Postgres with the migrations applied (KAIBOT_TEST_PG; CI makes one)."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import subprocess
from pathlib import Path

import pytest

PG = os.environ.get("KAIBOT_TEST_PG")
pytestmark = pytest.mark.skipif(not PG, reason="set KAIBOT_TEST_PG to a scratch Postgres with migration 0085 applied")
ROOT = Path(__file__).resolve().parents[1]
OWNER, OTHER = "00000000-0000-0000-0000-000000000001", "00000000-0000-0000-0000-000000000002"
MODEL = "claude-haiku-5-5"
RESET = """
alter table kaibot.rule_test_request disable trigger rule_test_request_guard;
alter table kaibot.user_rule disable trigger user_rule_guard;
alter table kaibot.rule_draft disable trigger rule_draft_guard;
delete from kaibot.rule_test_request; delete from kaibot.user_rule; delete from kaibot.rule_draft;
delete from kaibot.ticker_list;
alter table kaibot.rule_test_request enable trigger rule_test_request_guard;
alter table kaibot.user_rule enable trigger user_rule_guard;
alter table kaibot.rule_draft enable trigger rule_draft_guard;
delete from kaibot.llm_call; delete from kaibot.budget_day; delete from kaibot.summary_call;
"""
SETUP = RESET + f"""
insert into auth.users (id) values ('{OWNER}'), ('{OTHER}') on conflict do nothing;
insert into kaibot.owner (user_id) values ('{OWNER}') on conflict do nothing;
insert into kaibot.ticker_list (owner, name, symbols) values
  ('{OWNER}', 'Mine', array['AAA','BBB','CCC','DDD','EEE']),
  ('{OTHER}', 'Theirs', array['AAA','BBB','CCC','DDD','EEE']);
"""

DRAFT = {"name": "Calm momentum", "universe": {"kind": "sp500"}, "signals": ["mom_12_1", "calm"],
         "holds": {"top": 10, "keep_until_rank": 20}, "cadence": {"every": "week", "day": "wed"},
         "filter": "index_trend", "why": "Steady winners keep winning for a few months."}


def psql(sql: str, uid: str | None = OWNER, check: bool = True):
    pre = f"set test.uid = '{uid or ''}';\n"
    r = subprocess.run(["psql", *shlex.split(PG), "-tA", "-q", "-v", "ON_ERROR_STOP=1"], input=pre + sql,
                       capture_output=True, text=True)
    if check and r.returncode:
        raise AssertionError(r.stderr)
    return r


def lit(v: object) -> str:
    return "'" + json.dumps(v).replace("'", "''") + "'::jsonb"


def q(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def call(sql: str, uid: str | None = OWNER):
    return json.loads(psql(f"select {sql};", uid).stdout.strip().splitlines()[-1])


def one(sql: str) -> str:
    return psql(sql, None).stdout.strip()


def error(sql: str, uid: str | None = OWNER) -> str:
    r = psql(f"\\set VERBOSITY verbose\nselect {sql};", uid, check=False)
    assert r.returncode, "expected an error"
    return r.stderr


def reserve(text: str = "Buy the steadiest risers in the S&P 500 once a week", uid: str | None = OWNER) -> dict:
    return call(f"public.kb_rule_draft_reserve({q(text)}, '{MODEL}', 4000, 600)", uid)


def settle(draft_id: int, answer: object, tin: int = 1200, tout: int = 150, err: str | None = None) -> dict:
    e = "null" if err is None else q(err)
    a = "null" if answer is None else lit(answer)
    return call(f"public.kb_rule_draft_settle({draft_id}, {a}, {tin}, {tout}, {e})")


def draft(answer: object) -> dict:
    return settle(reserve()["draft_id"], answer)


def list_id(name: str) -> int:
    return int(one(f"select id from kaibot.ticker_list where name = '{name}';"))


@pytest.fixture(autouse=True)
def clean():
    psql(SETUP, uid=None)
    yield
    psql(RESET, uid=None)  # leave no drafter rows behind for the other SQL tests of this worker


def test_owner_only_and_rights():
    for f in (f"public.kb_rule_draft_reserve('idea', '{MODEL}', 10, 300)", "public.kb_rule_draft_settle(1, '{}', 1, 1)",
              "public.kb_rule_draft_link(1, 1)"):
        assert "42501" in error(f, OTHER)
        assert "42501" in error(f, None)
    res, stl, lnk = ("'public.kb_rule_draft_reserve(text, text, integer, integer)'",
                     "'public.kb_rule_draft_settle(bigint, jsonb, integer, integer, text)'",
                     "'public.kb_rule_draft_link(bigint, bigint)'")
    out = one(f"""select has_function_privilege('anon', {res}, 'execute'),
                 has_function_privilege('anon', {stl}, 'execute'),
                 has_function_privilege('anon', {lnk}, 'execute'),
                 has_function_privilege('authenticated', {res}, 'execute'),
                 has_function_privilege('authenticated', {lnk}, 'execute'),
                 has_table_privilege('authenticated', 'kaibot.rule_draft', 'select'),
                 has_function_privilege('authenticated', 'kaibot.rule_draft_check(uuid, jsonb)', 'execute'),
                 (select relrowsecurity from pg_class where oid = 'kaibot.rule_draft'::regclass);""")
    assert out == "f|f|f|t|t|f|f|t"


def test_schema_has_no_size_stop_exit_or_price_column():
    cols = one("""select string_agg(column_name, ',') from information_schema.columns where table_schema = 'kaibot'
                  and table_name = 'rule_draft';""")
    for word in ("size", "stop", "exit", "price", "qty", "weight"):
        assert word not in cols


@pytest.mark.parametrize("text, words", [("", "1 to 500"), ("   ", "1 to 500"), ("x" * 501, "1 to 500")])
def test_text_is_1_to_500_characters(text, words):
    e = error(f"public.kb_rule_draft_reserve({q(text)}, '{MODEL}', 4000, 600)")
    assert "22023" in e and words in e
    assert reserve("x" * 500)["draft_id"]


@pytest.mark.parametrize("args", ["'claude-sonnet-5-5', 4000, 600", f"'{MODEL}', 30000, 600",
                                  f"'{MODEL}', 4000, 5000", f"'{MODEL}', null, 600"])
def test_only_the_cheap_model_and_bounded_calls(args):
    assert "22023" in error(f"public.kb_rule_draft_reserve('an idea', {args})")


def test_reserve_writes_the_ledger_and_the_log_and_hands_over_the_menu_and_own_lists():
    r = reserve()
    assert set(r) == {"draft_id", "reserved_usd", "max_tokens", "menu", "lists"}
    assert [x["name"] for x in r["lists"]] == ["Mine"]  # never another user's list
    assert {s["key"] for s in r["menu"]["signals"]} >= {"mom_12_1", "calm"}
    # worst case: (4000 + 51 characters) / 3 tokens at $0.10, 600 at $0.50, plus 10%
    assert float(r["reserved_usd"]) == pytest.approx(round(((1351 * 0.10 + 600 * 0.50) / 1e6) * 1.1 + 1e-5, 5))
    row = one(f"""select c.purpose || '|' || c.model || '|' || (c.settled_at is null) || '|' || d.state
                  from kaibot.rule_draft d join kaibot.llm_call c on c.id = d.llm_call_id
                  where d.id = {r['draft_id']};""")
    assert row == f"rule_draft|{MODEL}|true|asked"


def test_a_good_answer_comes_back_as_a_draft_and_the_real_cost_is_settled():
    count = "select (select count(*) from kaibot.trial) || '|' || (select count(*) from kaibot.trial_registry)"
    trials = one(count)
    a = draft({"draft": DRAFT, "missing": None})
    assert set(a) == {"draft", "suggested", "refused", "logged_id"}
    assert a["draft"] == DRAFT and a["refused"] is None
    assert a["suggested"] == ["name", "universe", "signals", "holds", "cadence", "filter", "why"]
    cost = round((1200 * 0.10 + 150 * 0.50) / 1e6, 6)
    row = one(f"""select d.state || '|' || d.actual_usd || '|' || c.actual_usd || '|' || (c.settled_at is not null)
                  || '|' || (select spent_usd from kaibot.budget_day
                             where day = (now() at time zone 'America/New_York')::date)
                  from kaibot.rule_draft d join kaibot.llm_call c on c.id = d.llm_call_id
                  where d.id = {a['logged_id']};""")
    state, d_cost, c_cost, settled, spent = row.split("|")
    assert state == "answered" and settled == "true"
    assert float(d_cost) == pytest.approx(cost) and float(c_cost) == pytest.approx(cost, abs=1e-5)
    assert float(spent) == pytest.approx(cost, abs=1e-4)  # budget_day keeps 4 decimals
    # a draft creates no trial, no test request and no rule
    assert one(count) == trials
    assert one("select (select count(*) from kaibot.rule_test_request) + (select count(*) from kaibot.user_rule)") \
        == "0"


def test_a_full_draft_is_saved_by_kb_rule_save_as_it_is():
    a = draft({"draft": {**DRAFT, "universe": {"kind": "list", "list_id": list_id("Mine")},
                         "cadence": {"every": "month"}}})
    saved = call(f"public.kb_rule_save({lit(a['draft'])}, null)")
    assert saved["state"] == "draft" and saved["fields"]["cadence"] == {"every": "month"}


@pytest.mark.parametrize("answer", [
    {"draft": {**DRAFT, "size": 5}},
    {"draft": {**DRAFT, "holds": {"top": 10, "keep_until_rank": 20, "stop_pct": 8}}},
    {"draft": {**DRAFT, "cadence": {"every": "week", "day": "wed", "exit_after_days": 20}}},
    {"draft": {**DRAFT, "universe": {"kind": "sp500", "max_price": 100}}},
    {"draft": DRAFT, "take_profit": 0.1},
    {"draft": DRAFT, "notes": {"limit_px": 1}},
    {"draft": {**DRAFT, "target_weight": 0.05}},
])
def test_any_price_size_stop_or_exit_key_fills_nothing(answer):
    a = draft(answer)
    assert a["draft"] is None and a["refused"] is None and a["suggested"] == []
    row = one(f"select state || '|' || error from kaibot.rule_draft where id = {a['logged_id']};")
    assert row.startswith("invalid|") and "kaibo sets size, stops, exits and prices" in row


@pytest.mark.parametrize("answer", [
    {"draft": {**DRAFT, "colour": "red"}},  # not a field of the card
    {"draft": DRAFT, "confidence": 0.9},     # not a key of the answer
    {"draft": "buy momentum"},
    {"draft": None, "missing": None},
    {"draft": {"name": "x" * 41}},           # nothing fits
    [DRAFT],
    None,
])
def test_an_answer_outside_the_card_fills_nothing(answer):
    a = draft(answer)
    assert a["draft"] is None and a["refused"] is None
    assert one(f"select state from kaibot.rule_draft where id = {a['logged_id']};") == "invalid"


@pytest.mark.parametrize("patch, left_out", [
    ({"holds": {"top": 50, "keep_until_rank": 60}}, "holds"),
    ({"holds": {"top": 10, "keep_until_rank": 9}}, "holds"),
    ({"holds": {"top": 10.5, "keep_until_rank": 20}}, "holds"),
    ({"signals": ["rsi_2"]}, "signals"),
    ({"signals": ["calm", "calm"]}, "signals"),
    ({"signals": ["calm", "mom_12_1", "trend_90"]}, "signals"),
    ({"cadence": {"every": "week"}}, "cadence"),
    ({"cadence": {"every": "month", "day": "mon"}}, "cadence"),
    ({"cadence": {"every": "day"}}, "cadence"),
    ({"filter": "vix"}, "filter"),
    ({"universe": {"kind": "nasdaq"}}, "universe"),
    ({"universe": {"kind": "list", "list_id": 999999}}, "universe"),
    ({"name": ""}, "name"),
    ({"why": "x" * 281}, "why"),
])
def test_a_field_that_does_not_fit_is_left_out_never_repaired(patch, left_out):
    a = draft({"draft": {**DRAFT, **patch}})
    assert left_out not in a["draft"] and left_out not in a["suggested"]
    assert {k: v for k, v in DRAFT.items() if k != left_out} == a["draft"]
    dropped = json.loads(one(f"select dropped from kaibot.rule_draft where id = {a['logged_id']};"))
    assert [d["key"] for d in dropped] == [left_out]


def test_another_users_list_is_left_out():
    a = draft({"draft": {**DRAFT, "universe": {"kind": "list", "list_id": list_id("Theirs")}}})
    assert "universe" not in a["draft"]


def test_partial_draft_marks_only_what_it_filled_and_cleans_text():
    a = draft({"draft": {"signals": ["trend_90"], "why": "Steady\n risers‮ keep  rising", "name": None}})
    assert a["draft"] == {"signals": ["trend_90"], "why": "Steady risers keep rising"}
    assert a["suggested"] == ["signals", "why"]


@pytest.mark.parametrize("missing, sentence", [
    ("options data", "That needs something kaibo does not have: options data."),
    ("a stop-loss of your own; kaibo sets stops from your level.",
     "That needs something kaibo does not have: a stop-loss of your own; kaibo sets stops from your level."),
    ("That needs something kaibo does not have: intraday prices",
     "That needs something kaibo does not have: intraday prices."),
])
def test_missing_becomes_the_one_sentence(missing, sentence):
    a = draft({"draft": None, "missing": missing})
    assert a == {"draft": None, "suggested": [], "refused": sentence, "logged_id": a["logged_id"]}
    assert one(f"select state from kaibot.rule_draft where id = {a['logged_id']};") == "refused"


def test_a_failed_call_is_settled_and_logged():
    r = reserve()
    a = settle(r["draft_id"], None, 800, 0, "TimeoutError: no answer in 20 s")
    assert a["draft"] is None and a["failed"] is True
    assert one(f"""select d.state || '|' || (c.settled_at is not null) || '|' || c.error from kaibot.rule_draft d
                   join kaibot.llm_call c on c.id = d.llm_call_id where d.id = {r['draft_id']};""") \
        == "failed|true|TimeoutError: no answer in 20 s"


def test_settle_once_only_and_only_your_own():
    r = reserve()
    settle(r["draft_id"], {"draft": DRAFT})
    assert "55000" in error(f"public.kb_rule_draft_settle({r['draft_id']}, {lit({'draft': DRAFT})}, 1, 1)")
    assert "P0002" in error(f"public.kb_rule_draft_settle({r['draft_id'] + 1000}, {lit({'draft': DRAFT})}, 1, 1)")
    assert "22023" in error(f"public.kb_rule_draft_settle({reserve()['draft_id']}, {lit({'draft': DRAFT})}, -1, 1)")


def test_the_log_is_never_deleted_and_an_answer_never_changes():
    a = draft({"draft": DRAFT})
    r = psql(f"delete from kaibot.rule_draft where id = {a['logged_id']};", None, check=False)
    assert "never deleted" in r.stderr
    r = psql(f"update kaibot.rule_draft set refused = 'x' where id = {a['logged_id']};", None, check=False)
    assert "cannot be changed" in r.stderr
    r = psql(f"update kaibot.rule_draft set text = 'other' where id = {reserve()['draft_id']};", None, check=False)
    assert "cannot be changed" in r.stderr


# ---------- the caps (0025, 0026 and the drafter's own) ----------
def test_twenty_drafts_a_day():
    for _ in range(20):
        reserve()
    e = error(f"public.kb_rule_draft_reserve('one more', '{MODEL}', 4000, 600)")
    assert "KB429" in e and "20 drafts" in e


def test_the_drafters_own_dollar_allowance():
    psql(f"""insert into kaibot.llm_call (model, purpose, reserved_usd, actual_usd, settled_at)
             values ('{MODEL}', 'rule_draft', 0.0499, 0.0499, now());""", None)
    e = error(f"public.kb_rule_draft_reserve('an idea', '{MODEL}', 4000, 600)")
    assert "KB429" in e and "$0.05" in e


def test_the_shared_daily_cap_and_no_state_written_on_refusal():
    psql("""insert into kaibot.budget_day (day, spent_usd)
            values ((now() at time zone 'America/New_York')::date, 0.9999);""", None)
    e = error(f"public.kb_rule_draft_reserve('an idea', '{MODEL}', 4000, 600)")
    assert "KB429" in e and "$1" in e
    assert one("select state from kaibot.budget_day where day = (now() at time zone 'America/New_York')::date;") == "ok"
    assert one("select count(*) from kaibot.rule_draft") == "0"


def test_open_engine_reservations_count_too():
    psql("insert into kaibot.llm_call (model, purpose, reserved_usd) values ('claude-sonnet-5-5', 'room', 0.99999);",
         None)
    assert "KB429" in error(f"public.kb_rule_draft_reserve('an idea', '{MODEL}', 4000, 600)")


def test_the_lifetime_cap_counts_summaries_and_earlier_months():
    psql("""insert into kaibot.budget_day (day, spent_usd) values ('2026-01-15', 125), ('2026-02-16', 24.98);
            insert into kaibot.summary_call (day, symbol, model, reserved_usd, actual_usd)
              values ('2026-01-15', 'AAA', 'm', 0.02, 0.02);""", None)
    e = error(f"public.kb_rule_draft_reserve('an idea', '{MODEL}', 4000, 600)")
    assert "KB429" in e and "month" in e  # min($25, $150 - 149.98 - 0.02) leaves nothing this month
    psql("delete from kaibot.summary_call;", None)  # without the summaries' 2 cents it fits again
    assert reserve()["draft_id"]


# ---------- the link: the drafter's use goes into the test plan and the pre-registration ----------
def rule_plan_0073(rule_id: int) -> str:
    """0073's kaibot.rule_plan, created as a temporary function, on the same row: the plan of an undrafted rule must
    not change by a byte (so no draft's plan_sha256 changes when 0085 is applied)."""
    src = (ROOT / "migrations" / "0073_rule_builder_store.sql").read_text()
    body = re.search(r"create or replace function kaibot\.rule_plan\(r kaibot\.user_rule\).*?end \$\$;", src, re.S)
    assert body
    fn = body.group(0).replace("kaibot.rule_plan(", "pg_temp.rule_plan_0073(", 1)
    return psql(f"{fn}\nselect pg_temp.rule_plan_0073(r) from kaibot.user_rule r where id = {rule_id};", None).stdout


def test_an_undrafted_rules_plan_is_unchanged_byte_for_byte():
    saved = call(f"public.kb_rule_save({lit(DRAFT)}, null)")
    now = psql(f"select kaibot.rule_plan(r) from kaibot.user_rule r where id = {saved['id']};", None).stdout
    assert now == rule_plan_0073(saved["id"])
    assert "How it was written" not in saved["plan_text"]


def test_link_writes_the_drafter_into_the_plan_and_the_pre_registration():
    a = settle(reserve("Buy \"steady\" risers, check weekly")["draft_id"], {"draft": DRAFT})
    saved = call(f"public.kb_rule_save({lit(a['draft'])}, null)")
    linked = call(f"public.kb_rule_draft_link({saved['id']}, {a['logged_id']})")
    plan = linked["plan_text"]
    assert f"log #{a['logged_id']}" in plan and "Drafted with the rule drafter" in plan
    assert "The owner's words:** \"Buy 'steady' risers, check weekly\"" in plan
    assert "it never sets price, size of a position, stop or exit" in plan  # A6-9 (0093)
    assert plan.index("## Hypothesis") < plan.index("## How it was written") < plan.index("## What is fixed")
    sha = hashlib.sha256(plan.encode()).hexdigest()
    assert linked["plan_sha256"] == sha == linked["rule"]["plan_sha256"] != saved["plan_sha256"]
    assert linked["rule"]["state"] == "draft" and linked["draft_log_id"] == a["logged_id"]
    # linking again is a no-op; the old hash no longer freezes, the new one does
    assert call(f"public.kb_rule_draft_link({saved['id']}, {a['logged_id']})")["plan_sha256"] == sha
    assert "KB409" in error(f"public.kb_rule_freeze({saved['id']}, '{saved['plan_sha256']}')")
    frozen = call(f"public.kb_rule_freeze({saved['id']}, '{sha}')")
    pre = call(f"public.kb_rule_result({saved['id']})")["prereg_text"]
    assert frozen["rule"]["state"] == "frozen" and pre.endswith(plan) and "Drafted with the rule drafter" in pre
    # editing a drafted draft keeps the link (the drafter was still used)
    again = settle(reserve()["draft_id"], {"draft": DRAFT})
    s2 = call(f"public.kb_rule_save({lit(again['draft'])}, null)")
    call(f"public.kb_rule_draft_link({s2['id']}, {again['logged_id']})")
    s2b = call(f"public.kb_rule_save({lit({**DRAFT, 'why': 'Changed my mind.'})}, {s2['id']})")
    assert "Drafted with the rule drafter" in s2b["plan_text"]


def test_link_only_to_a_draft_rule_and_an_answered_draft():
    a = draft({"draft": DRAFT})
    saved = call(f"public.kb_rule_save({lit(DRAFT)}, null)")
    refused = draft({"draft": None, "missing": "options data"})
    assert "55000" in error(f"public.kb_rule_draft_link({saved['id']}, {refused['logged_id']})")
    assert "P0002" in error(f"public.kb_rule_draft_link({saved['id'] + 1000}, {a['logged_id']})")
    assert "P0002" in error(f"public.kb_rule_draft_link({saved['id']}, {a['logged_id'] + 1000})")
    call(f"public.kb_rule_freeze({saved['id']}, '{saved['plan_sha256']}')")
    assert "55000" in error(f"public.kb_rule_draft_link({saved['id']}, {a['logged_id']})")
    # and not around the function either: the column is fixed once the rule is frozen
    r = psql(f"update kaibot.user_rule set draft_log_id = {a['logged_id']} where id = {saved['id']};", None,
             check=False)
    assert "cannot be edited" in r.stderr


def test_the_column_names_only_an_answered_draft_of_the_same_owner():
    a = draft({"draft": DRAFT})
    saved = call(f"public.kb_rule_save({lit(DRAFT)}, null)")
    psql(f"update kaibot.user_rule set owner = '{OTHER}' where id = {saved['id']};", None)
    r = psql(f"update kaibot.user_rule set draft_log_id = {a['logged_id']} where id = {saved['id']};", None,
             check=False)
    assert "not an answered draft of this owner" in r.stderr
