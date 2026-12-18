"""Decision 25 (accepted 12 Dec 2026): the rule builder's storage, migration 0073. Drafts of the five fields, the
read-back, freeze-and-request-test with the budget of 3 a month, the frozen pre-registration and its sha256, and the
owner-only rights. Needs a scratch Postgres with the migrations applied (KAIBOT_TEST_PG; CI makes one)."""

from __future__ import annotations

import hashlib
import json
import os
import shlex
import subprocess

import pytest

PG = os.environ.get("KAIBOT_TEST_PG")
pytestmark = pytest.mark.skipif(not PG, reason="set KAIBOT_TEST_PG to a scratch Postgres with migration 0073 applied")
OWNER, OTHER = "00000000-0000-0000-0000-000000000001", "00000000-0000-0000-0000-000000000002"
SETUP = f"""
alter table kaibot.rule_test_request disable trigger rule_test_request_guard;
alter table kaibot.user_rule disable trigger user_rule_guard;
delete from kaibot.rule_test_request; delete from kaibot.user_rule; delete from kaibot.ticker_list;
alter table kaibot.rule_test_request enable trigger rule_test_request_guard;
alter table kaibot.user_rule enable trigger user_rule_guard;
delete from kaibot.ticker_check where symbol in ('AAA', 'BBB', 'CCC', 'DDD', 'EEE', 'ZZZ');
delete from kaibot.config_universe where symbol in ('AAA', 'BBB', 'CCC', 'DDD', 'EEE', 'ZZZ');
insert into auth.users (id) values ('{OWNER}'), ('{OTHER}') on conflict do nothing;
insert into kaibot.owner (user_id) values ('{OWNER}') on conflict do nothing;
insert into kaibot.config_universe (symbol) values ('AAA'), ('BBB'), ('CCC'), ('DDD'), ('EEE');
insert into kaibot.ticker_list (owner, name, symbols) values
  ('{OWNER}', 'Five', array['AAA','BBB','CCC','DDD','EEE']),
  ('{OWNER}', 'Unchecked', array['AAA','BBB','CCC','DDD','ZZZ']),
  ('{OTHER}', 'Theirs', array['AAA','BBB','CCC','DDD','EEE']);
"""

RULE = {"name": "Calm momentum", "universe": {"kind": "sp500"}, "signals": ["mom_12_1", "calm"],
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


def call(sql: str, uid: str | None = OWNER):
    return json.loads(psql(f"select {sql};", uid).stdout.strip().splitlines()[-1])


def error(sql: str, uid: str | None = OWNER) -> str:
    r = psql(f"\\set VERBOSITY verbose\nselect {sql};", uid, check=False)
    assert r.returncode, "expected an error"
    return r.stderr


def save(rule: dict, rid: int | None = None) -> dict:
    return call(f"public.kb_rule_save({lit(rule)}, {rid if rid else 'null'})")


def freeze(r: dict) -> dict:
    return call(f"public.kb_rule_freeze({r['id']}, '{r['plan_sha256']}')")


def list_id(name: str) -> int:
    return int(psql(f"select id from kaibot.ticker_list where name = '{name}';", None).stdout.strip())


@pytest.fixture(autouse=True)
def clean():
    psql(SETUP, uid=None)


def test_owner_only_and_rights():
    for f in ("public.kb_rules()", "public.kb_rule_budget()", "public.kb_rule_result(1)",
              f"public.kb_rule_save({lit(RULE)}, null)", "public.kb_rule_freeze(1, 'x')", "public.kb_rule_retire(1)"):
        assert "not authorised" in error(f, OTHER)
        assert "not authorised" in error(f, None)
    out = psql("""select has_function_privilege('anon', 'public.kb_rule_freeze(bigint, text)', 'execute'),
                         has_function_privilege('authenticated', 'public.kb_rule_freeze(bigint, text)', 'execute'),
                         has_table_privilege('authenticated', 'kaibot.user_rule', 'select'),
                         has_table_privilege('anon', 'kaibot.rule_test_request', 'select'),
                         has_function_privilege('authenticated', 'kaibot.rule_plan(kaibot.user_rule)', 'execute');""",
               None).stdout.strip()
    assert out == "f|t|f|f|f"


def test_schema_has_no_size_stop_exit_or_price_column():
    cols = psql("""select string_agg(column_name, ',') from information_schema.columns where table_schema = 'kaibot'
                   and table_name in ('user_rule', 'rule_test_request');""", None).stdout
    for word in ("size", "stop", "exit", "price", "qty", "weight"):
        assert word not in cols


@pytest.mark.parametrize("bad", [
    {**RULE, "size": 5},
    {**RULE, "holds": {"top": 10, "keep_until_rank": 20, "stop_pct": 8}},
    {**RULE, "cadence": {"every": "week", "day": "wed", "exit_after_days": 20}},
    {**RULE, "universe": {"kind": "sp500", "max_price": 100}},
    {**RULE, "limit_px": 1},
])
def test_refuses_any_field_about_size_stop_exit_or_price(bad):
    assert "kaibo sets size, stops, exits and prices" in error(f"public.kb_rule_save({lit(bad)}, null)")


@pytest.mark.parametrize("patch, words", [
    ({"signals": []}, "signals:"),
    ({"signals": ["mom_12_1", "calm", "trend_90"]}, "signals:"),
    ({"signals": ["rsi_2"]}, "not on the menu"),
    ({"signals": ["calm", "calm"]}, "two different"),
    ({"holds": {"top": 10, "keep_until_rank": 9}}, "keep_until_rank must be at least top"),
    ({"holds": {"top": 4, "keep_until_rank": 9}}, "between 5 and 30"),
    ({"holds": {"top": 31, "keep_until_rank": 40}}, "between 5 and 30"),
    ({"holds": {"top": 10.5, "keep_until_rank": 20}}, "whole numbers"),
    ({"cadence": {"every": "week"}}, "needs a day"),
    ({"cadence": {"every": "week", "day": "sat"}}, "needs a day"),
    ({"cadence": {"every": "month", "day": "mon"}}, "no day"),
    ({"cadence": {"every": "day"}}, "week"),
    ({"filter": "vix"}, "filter:"),
    ({"universe": {"kind": "nasdaq"}}, "universe:"),
    ({"universe": {"kind": "list", "list_id": 999999}}, "does not exist"),
    ({"name": ""}, "name:"),
    ({"why": "x" * 281}, "280"),
    ({"colour": "red"}, "not a field"),
])
def test_validates_every_field(patch, words):
    assert words in error(f"public.kb_rule_save({lit({**RULE, **patch})}, null)")


def test_another_users_list_is_not_a_universe():
    assert "does not exist" in error(
        f"public.kb_rule_save({lit({**RULE, 'universe': {'kind': 'list', 'list_id': list_id('Theirs')}})}, null)")


def test_save_reads_back_in_five_lines_and_edits_a_draft_in_place():
    r = save(RULE)
    assert r["state"] == "draft" and r["new_rule"] is True and r["can_freeze"] is True
    assert [line["key"] for line in r["readback"]] == ["picks_from", "looks_for", "holds", "decides", "stays_out_when"]
    text = " ".join(line["text"] for line in r["readback"])
    assert "S&P 500" in text and "Wednesday" in text and "below rank 20" in text and "200-day average" in text
    assert r["plan_sha256"] == hashlib.sha256(r["plan_text"].encode()).hexdigest()
    r2 = save({**RULE, "cadence": {"every": "month"}, "filter": "none"}, r["id"])
    assert r2["id"] == r["id"] and r2["new_rule"] is False
    assert "once a month" in r2["readback"][3]["text"] and r2["readback"][4]["text"].startswith("never")
    assert r2["plan_sha256"] != r["plan_sha256"]


def test_freeze_writes_the_prereg_queues_one_test_and_spends_the_budget():
    assert call("public.kb_rule_budget()")["left"] == 3
    r = save(RULE)
    f = freeze(r)
    assert f["state"] == "queued" and f["idea_no"] == 1 and f["budget"]["used"] == 1 and f["budget"]["left"] == 2
    res = call(f"public.kb_rule_result({r['id']})")
    assert res["rule"]["state"] == "frozen" and res["rule"]["frozen_at"]
    assert res["rule"]["prereg_sha256"] == hashlib.sha256(res["prereg_text"].encode()).hexdigest()
    assert r["plan_text"] in res["prereg_text"] and "Pre-registration" in res["prereg_text"]
    assert res["request"]["state"] == "queued" and res["result"] is None and "not run yet" in res["result_note"]
    # drafts never count
    save({**RULE, "name": "only a draft"})
    assert call("public.kb_rule_budget()")["used"] == 1


def test_a_frozen_rule_is_never_edited_an_edit_makes_a_new_rule():
    r = save(RULE)
    freeze(r)
    assert "cannot be frozen again" in error(f"public.kb_rule_freeze({r['id']}, '{r['plan_sha256']}')")
    n = save({**RULE, "holds": {"top": 12, "keep_until_rank": 24}}, r["id"])
    assert n["id"] != r["id"] and n["parent_id"] == r["id"] and n["state"] == "draft" and n["new_rule"] is True
    assert call(f"public.kb_rule_result({r['id']})")["rule"]["fields"]["holds"]["top"] == 10
    # even the table refuses: the trigger, for any writer
    assert "cannot be edited" in psql(f"update kaibot.user_rule set hold_top = 12 where id = {r['id']};", None,
                                       check=False).stderr
    assert "cannot be deleted" in psql(f"delete from kaibot.user_rule where id = {r['id']};", None, check=False).stderr
    assert "never deleted" in psql("delete from kaibot.rule_test_request;", None, check=False).stderr


def test_budget_of_three_a_month_is_enforced_on_the_server():
    for i in range(3):
        freeze(save({**RULE, "name": f"r{i}"}))
    r = save({**RULE, "name": "fourth"})
    assert r["can_freeze"] is False and r["blocked_by"][0]["code"] == "budget_used_up"
    e = error(f"public.kb_rule_freeze({r['id']}, '{r['plan_sha256']}')")
    assert "KB429" in e and "no test left this month" in e and "next test available on" in e
    assert call(f"public.kb_rule_result({r['id']})")["rule"]["state"] == "draft"
    # a request of last month does not count this month
    psql("""alter table kaibot.rule_test_request disable trigger rule_test_request_guard;
            update kaibot.rule_test_request set month = (month - interval '1 month')::date;
            alter table kaibot.rule_test_request enable trigger rule_test_request_guard;""", None)
    f = freeze(r)
    assert f["budget"]["used"] == 1 and f["idea_no"] == 4


def test_freeze_refuses_a_stale_plan():
    r = save(RULE)
    save({**RULE, "holds": {"top": 8, "keep_until_rank": 16}}, r["id"])
    assert "KB409" in error(f"public.kb_rule_freeze({r['id']}, '{r['plan_sha256']}')")


def test_a_list_universe_needs_accepted_tickers_and_is_frozen_by_value():
    bad = save({**RULE, "universe": {"kind": "list", "list_id": list_id("Unchecked")}, "holds": {"top": 5,
                "keep_until_rank": 5}})
    assert bad["can_freeze"] is False
    assert {"code": "tickers_not_accepted", "symbols": ["ZZZ"]} in bad["blocked_by"]
    assert "tickers_not_accepted" in error(f"public.kb_rule_freeze({bad['id']}, '{bad['plan_sha256']}')")
    small = save({**RULE, "universe": {"kind": "list", "list_id": list_id("Five")}})
    assert small["blocked_by"][0]["code"] == "list_too_small"
    ok = save({**RULE, "universe": {"kind": "list", "list_id": list_id("Five")},
               "holds": {"top": 5, "keep_until_rank": 5}})
    assert '"Five" (5 stocks)' in ok["readback"][0]["text"]
    freeze(ok)
    psql("update kaibot.ticker_list set symbols = array['AAA'] where name = 'Five';", None)
    res = call(f"public.kb_rule_result({ok['id']})")
    assert res["rule"]["fields"]["universe"]["symbols"] == ["AAA", "BBB", "CCC", "DDD", "EEE"]
    assert "AAA BBB CCC DDD EEE" in res["prereg_text"]


def test_why_is_needed_to_freeze_not_to_save():
    r = save({k: v for k, v in RULE.items() if k != "why"})
    assert {"code": "why_missing"} in r["blocked_by"]


def test_retire_and_list():
    d = save(RULE)
    q = save({**RULE, "name": "queued"})
    freeze(q)
    assert "cannot be retired" in error(f"public.kb_rule_retire({q['id']})")
    assert call(f"public.kb_rule_retire({d['id']})")["state"] == "retired"
    out = call("public.kb_rules()")
    assert [x["id"] for x in out["rules"]] == [q["id"], d["id"]]
    assert out["budget"]["limit"] == 3 and out["max_rules"] == 50
    assert {s["key"] for s in out["menu"]["signals"]} == {"trend_90", "mom_12_1", "mom_6_1", "near_high",
                                                           "above_avg_100", "calm"}
    assert {x["name"] for x in out["lists"]} == {"Five", "Unchecked"}
    assert call("public.kb_rules()", OWNER)["rules"][0]["test"]["state"] == "queued"


def test_only_ones_own_rules():
    psql(f"""insert into kaibot.user_rule (owner, name, universe_kind, signals, hold_top, keep_rank, cadence,
               market_filter, readback) values ('{OTHER}', 'theirs', 'sp500', array['calm'], 5, 5, 'monthly',
               'none', '[]');""", None)
    rid = psql("select id from kaibot.user_rule where name = 'theirs';", None).stdout.strip()
    assert "no such rule" in error(f"public.kb_rule_result({rid})")
    assert "no such rule" in error(f"public.kb_rule_save({lit(RULE)}, {rid})")
    assert call("public.kb_rules()")["rules"] == []


# ---------------------------------------------------------------- audit 6 S6-36, S6-37 (#1597): migration 0089


def test_s6_36_the_50_rule_limit_counts_rules_that_are_not_retired():
    """Every row ever saved counted, retired ones too, and a frozen rule is never deleted: after 50 a user could
    save nothing again. Retired rules no longer count."""
    psql(f"select public.kb_rule_save({lit(RULE)}, null) from generate_series(1, 50);")
    assert "at most 50 rules that are not retired" in error(f"public.kb_rule_save({lit(RULE)}, null)")
    psql("update kaibot.user_rule set state = 'retired', retired_at = now() "
         "where id = (select min(id) from kaibot.user_rule);", None)
    assert save(RULE)["state"] == "draft"
    assert "at most 50 rules" in error(f"public.kb_rule_save({lit(RULE)}, null)")


def test_s6_37_a_freeze_holds_the_list_so_the_plan_and_the_symbols_read_the_same_list():
    """kb_rule_freeze read the list for the plan text, for the blockers and for universe_symbols, each at its own
    moment. It now reads it once, `for share`: a change to the list made during a freeze waits for it."""
    import time

    ok = save({**RULE, "universe": {"kind": "list", "list_id": list_id("Five")}, "holds": {"top": 5,
                                                                                       "keep_until_rank": 5}})
    a = subprocess.Popen(["psql", *shlex.split(PG), "-tA", "-q", "-v", "ON_ERROR_STOP=1"], stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    a.stdin.write(f"set test.uid = '{OWNER}';\nbegin;\n"
                  f"select public.kb_rule_freeze({ok['id']}, '{ok['plan_sha256']}') is not null;\n"
                  "select pg_sleep(3);\ncommit;\n")
    a.stdin.close()
    time.sleep(1.2)  # the freeze has run; its transaction is still open
    r = psql("set lock_timeout = '500ms';\nupdate kaibot.ticker_list set symbols = array['AAA'] where name = 'Five';",
             None, check=False)
    a.wait(30)
    assert a.returncode == 0, a.stderr.read()
    assert r.returncode and "lock timeout" in r.stderr, "the list changed under an open freeze"
    res = call(f"public.kb_rule_result({ok['id']})")
    assert res["rule"]["fields"]["universe"]["symbols"] == ["AAA", "BBB", "CCC", "DDD", "EEE"]
    assert "AAA BBB CCC DDD EEE" in res["prereg_text"]
