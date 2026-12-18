"""Migration 0087 (#1565 audit 6 S6-1, #1596 S6-14, #1571 S6-7, #1583 W6-21, #1582 W6-20): the server holds the
rule test's verdict rules 2. A "passed" needs the point-in-time S&P 500, verdict rules 2 and every mark S1 to S5;
a hand-picked list never passes and never runs as an experiment; a "passed" of the earlier rules no longer starts
one; a request counts its attempts; the Rules list carries each test's verdict and experiment request, which the
owner can cancel; the helper reads the trial registry's database copy. File checks run everywhere; the database
checks need the scratch Postgres of tests/pg_scratch.py (KAIBOT_TEST_PG; CI builds it)."""

from __future__ import annotations

import re

from test_rule_test_runner_sql import (
    HELPER,
    OTHER,
    OWNER,
    ROOT,
    RULE,
    call,
    error,
    finish,
    frozen,  # noqa: F401 - the fixture
    lit,
    needs_pg,
    psql,
    result,
    trial,
)

M87 = ROOT / "migrations" / "0087_rule_test_full_gate.sql"
MARKS = ("s1_after_costs", "s2_doubled_costs", "s3_chance", "s4_luck", "s5_point_in_time")


def _code() -> str:
    return "\n".join(ln for ln in M87.read_text().splitlines() if not ln.lstrip().startswith("--")).lower()


def passed(**kw) -> dict:
    return {**result(), "verdict": "passed", "verdict_rules": 2, "can_pass": True, "cannot_pass_because": [],
            "marks": dict.fromkeys(MARKS, True), **kw}


# ---------------------------------------------------------------- the file


def test_0087_drops_and_deletes_nothing_and_checks_every_caller_first():
    s = _code()
    assert not re.search(r"\b(drop table|drop column|truncate|delete from|alter function)\b", s)
    assert re.findall(r"alter table (\S+)", s) == ["kaibot.rule_test_request"]  # one added column
    for body in s.split("create or replace function public.")[1:]:
        head, code = body.split("as $$", 1)
        assert "security definer set search_path = ''" in head
        who = "is_helper" if head.startswith("kb_helper_") else "is_owner"
        first = code.split("\nbegin\n", 1)[1].lstrip()
        assert first.startswith(f"if not kaibot.{who}() then raise exception 'not authorised'"), head[:40]
    assert " to anon" not in s and " to service_role" not in s
    assert "insert into kaibot.rule_test_request" not in s  # the budget stays 0073's


def test_the_migration_record_lists_0087():
    doc = (ROOT / "docs" / "ops" / "migrations_pending.md").read_text()
    assert re.search(r"^- 0087: \*\*(pending|applied [^*]*2026[^*]*)\*\*", doc, re.M)
    assert "migrations/0087_rule_test_full_gate.sql" in doc


# ---------------------------------------------------------------- the database


def as_list(rid: int) -> None:
    """Make a frozen S&P 500 rule a hand-picked list's (as the database owner, past 0073's frozen-rule guard)."""
    psql(f"""set session_replication_role = replica;
             update kaibot.user_rule set universe_kind = 'list', universe_list_id = 1, universe_list_name = 'picked',
               universe_symbols = array['AAA','BBB','CCC','DDD','EEE','FFF','GGG','HHH','III','JJJ']
              where id = {rid};
             set session_replication_role = origin;""")


def taken(rid: int | None = None) -> dict:
    return call("public.kb_helper_rule_test_next()", HELPER)["request"]


@needs_pg
def test_s6_1_a_passed_of_the_earlier_rules_or_without_every_mark_is_refused(frozen):  # noqa: F811
    req = taken()
    for bad in (result() | {"verdict": "passed"}, passed(verdict_rules=1), passed(can_pass=False),
                passed(cannot_pass_because=[{"code": "requires_fill", "words": "x"}]),
                passed(marks={**dict.fromkeys(MARKS, True), "s3_chance": None})):
        assert "verdict rules 2" in error(finish(req, res=bad), HELPER)
    out = call(finish(req, res=passed()), HELPER)
    assert out["state"] == "done"
    rule = call("public.kb_rules()", OWNER)["rules"]
    mine = next(r for r in rule if r["id"] == req["rule_id"])
    # W6-21: the list carries the verdict, so it never says "the result is not available yet"
    assert mine["test"]["verdict"] == "passed" and mine["test"]["verdict_rules"] == 2
    assert mine["test"]["may_experiment"] is True and mine["test"]["why_not_experiment"] is None
    assert mine["experiment"] is None


@needs_pg
def test_s6_1_a_hand_picked_list_can_not_pass_on_the_server(frozen):  # noqa: F811
    req = taken()
    as_list(req["rule_id"])
    assert "exploratory only" in error(finish(req, res=passed()), HELPER)
    call(finish(req, res={**result(), "exploratory_only": True}), HELPER)
    mine = next(r for r in call("public.kb_rules()", OWNER)["rules"] if r["id"] == req["rule_id"])
    assert mine["test"]["verdict"] == "did_not_pass" and mine["test"]["exploratory_only"] is True


@needs_pg
def test_s6_1_an_earlier_passed_or_a_list_never_starts_an_experiment(frozen):  # noqa: F811
    a, b = taken(), taken()
    # rows as 0082 left them (written as the database owner): a "passed" with no verdict rules, and a list's
    psql(f"""update kaibot.rule_test_request set state = 'done', finished_at = now(), trial_id = 't{a['id']}',
               result = {lit(result() | {"verdict": "passed"})} where id = {a['id']};
             update kaibot.user_rule set state = 'tested' where id = {a['rule_id']};
             update kaibot.rule_test_request set state = 'done', finished_at = now(), trial_id = 't{b['id']}',
               result = {lit(passed())} where id = {b['id']};
             update kaibot.user_rule set state = 'tested' where id = {b['rule_id']};""")
    as_list(b["rule_id"])
    assert psql(f"select kaibot.rule_passed_refusal({a['rule_id']}), kaibot.rule_passed_refusal({b['rule_id']});"
                ).stdout.strip() == "earlier_rules|hand_picked"
    end = "((now() at time zone 'America/New_York')::date + 30)"
    for rid in (a["rule_id"], b["rule_id"]):
        assert "only a rule that passed its own test" in error(
            f"public.kb_rule_start_experiment({rid}, {end}, 4, 'idem-{rid:04d}')", OWNER)


@needs_pg
def test_s6_14_each_take_counts_an_attempt(frozen):  # noqa: F811
    a = taken()
    assert a["attempt"] == 1 and a["taken_again"] is False
    psql(f"update kaibot.rule_test_request set started_at = now() - interval '7 hours' where id = {a['id']};")
    again = taken()
    assert again["id"] == a["id"] and again["attempt"] == 2 and again["taken_again"] is True


@needs_pg
def test_w6_20_the_experiment_request_is_visible_and_can_be_cancelled(frozen):  # noqa: F811
    req = taken()
    call(finish(req, res=passed()), HELPER)
    end = "((now() at time zone 'America/New_York')::date + 30)"
    call(f"public.kb_rule_start_experiment({req['rule_id']}, {end}, 4, 'idem-0001')", OWNER)
    mine = next(r for r in call("public.kb_rules()", OWNER)["rules"] if r["id"] == req["rule_id"])
    assert mine["experiment"]["state"] == "requested" and mine["experiment"]["runs_on_paper"] is False
    assert "nothing in the engine runs" in mine["experiment"]["note"]
    assert "not authorised" in error(f"public.kb_rule_cancel_experiment({req['rule_id']})", OTHER)
    out = call(f"public.kb_rule_cancel_experiment({req['rule_id']})", OWNER)
    assert out["experiment"]["state"] == "stopped" and out["rule"]["experiment"]["state"] == "stopped"
    assert call(f"public.kb_rule_cancel_experiment({req['rule_id']})", OWNER)["experiment"]["state"] == "stopped"


@needs_pg
def test_s6_7_the_helper_reads_the_registrys_database_copy_and_no_one_else(frozen):  # noqa: F811
    req = taken()
    call(finish(req, tr=trial(req)), HELPER)
    rows = call("public.kb_helper_trial_rows('trial_registry', 0, 1000)", HELPER)
    assert any(r["trial_id"] == f"user_rule_{req['rule_id']}_test_{req['id']}" and r["row"]["owner"] == OWNER
               for r in rows)
    assert isinstance(call("public.kb_helper_trial_rows('trial', 0, 10)", HELPER), list)
    assert "p_table" in error("public.kb_helper_trial_rows('user_rule', 0, 10)", HELPER)
    for uid in (OWNER, OTHER, None):
        assert "not authorised" in error("public.kb_helper_trial_rows('trial_registry', 0, 10)", uid)
    out = psql("""select has_function_privilege('anon', 'public.kb_helper_trial_rows(text, integer, integer)',
                         'execute');""").stdout.strip()
    assert out == "f"
    assert RULE  # the frozen rules are 0082's fixture's
