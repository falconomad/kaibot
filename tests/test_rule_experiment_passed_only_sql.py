"""#1474 (decision 25 section 2 point 6 and section 4; the owner, 14 Dec 2026): only a rule that PASSED its own test
may start as a paper experiment. Migration 0083: `public.kb_rule_start_experiment` reads the stored test result on
the server and refuses every other rule with KB412; a guard on `kaibot.rule_experiment` refuses such a row even when
it is written directly. Needs a scratch Postgres with the migrations applied (KAIBOT_TEST_PG; CI makes one)."""

from __future__ import annotations

import json
import os

import pytest
from test_rule_builder_store_sql import OTHER, RULE, SETUP, call, error, freeze, psql, save

PG = os.environ.get("KAIBOT_TEST_PG")
pytestmark = pytest.mark.skipif(not PG, reason="set KAIBOT_TEST_PG to a scratch Postgres with migration 0083 applied")
FN = "public.kb_rule_start_experiment"
SIG = "public.kb_rule_start_experiment(bigint, date, integer, text)"
RESET = """
alter table kaibot.rule_experiment disable trigger rule_experiment_guard;
delete from kaibot.rule_experiment;
alter table kaibot.rule_experiment enable trigger rule_experiment_guard;
"""


@pytest.fixture(autouse=True)
def clean():
    psql(RESET + SETUP, uid=None)
    yield
    psql(RESET, uid=None)  # 0073's tests delete rules: leave no experiment row pointing at one


def ends(days: int = 60) -> str:
    return f"((now() at time zone 'America/New_York')::date + {days})"


def start(rid: int, idem: str = "idem-0001", days: int = 60, confirm: int = 4, uid: str | None = None) -> str:
    return f"{FN}({rid}, {ends(days)}, {confirm}, '{idem}')"


def frozen(name: str = "r") -> dict:
    r = save({**RULE, "name": name})
    freeze(r)
    return r


def finish(rid: int, state: str, verdict: str | None) -> None:
    """What the test runner (0082) leaves behind, written as the database owner (guards allow these moves)."""
    # 0087 (#1565): a "passed" counts only under verdict rules 2
    result = ({"verdict": verdict, "verdict_rules": 2} if verdict else {"missing": "no prices"})
    psql(f"""update kaibot.rule_test_request set state = 'running', started_at = now() where rule_id = {rid};
             update kaibot.user_rule set state = 'testing' where id = {rid};
             update kaibot.rule_test_request set state = '{state}', finished_at = now(), trial_id = 't{rid}',
                    result = '{json.dumps(result)}'::jsonb where rule_id = {rid};
             update kaibot.user_rule set state = 'tested' where id = {rid};""", None)


def passed(name: str = "p") -> dict:
    r = frozen(name)
    finish(r["id"], "done", "passed")
    return r


def refusal(rid: int, **kw) -> str:
    e = error(start(rid, **kw))
    assert "KB412" in e, e
    assert "only a rule that passed its own test" in e
    return e


# ---------------------------------------------------------------- rights


def test_owner_only_and_rights():
    r = passed()
    assert "42501" in error(start(r["id"]), uid=OTHER)
    assert "42501" in error(start(r["id"]), uid=None)
    out = psql(f"""select has_function_privilege('anon', '{SIG}', 'execute'),
                          has_function_privilege('authenticated', '{SIG}', 'execute'),
                          has_table_privilege('authenticated', 'kaibot.rule_experiment', 'select'),
                          has_table_privilege('authenticated', 'kaibot.rule_experiment', 'insert');""", None)
    assert out.stdout.strip() == "f|t|f|f"


def test_an_unknown_rule_is_not_found():
    passed()
    assert "P0002" in error(start(987654321))


# ---------------------------------------------------------------- every state that is not "passed" is refused


def test_a_draft_is_refused():
    r = save({**RULE, "name": "d"})
    assert "draft" in refusal(r["id"])


def test_a_frozen_rule_waiting_for_its_test_is_refused():
    r = frozen()
    assert "queued" in refusal(r["id"])


def test_a_rule_in_its_test_is_refused():
    r = frozen()
    psql(f"""update kaibot.rule_test_request set state = 'running', started_at = now() where rule_id = {r['id']};
             update kaibot.user_rule set state = 'testing' where id = {r['id']};""", None)
    assert "testing" in refusal(r["id"])


def test_a_rule_that_did_not_pass_is_refused():
    r = frozen()
    finish(r["id"], "done", "did_not_pass")
    assert "did_not_pass" in refusal(r["id"])


def test_a_rule_whose_test_could_not_run_is_refused():
    r = frozen()
    finish(r["id"], "could_not_run", None)
    assert "could_not_run" in refusal(r["id"])


def test_a_tested_rule_with_no_result_is_refused():
    """A row that says tested but holds no result (written by hand): the server reads the result, not the state."""
    r = frozen()
    psql(f"""update kaibot.rule_test_request set state = 'done', finished_at = now() where rule_id = {r['id']};
             update kaibot.user_rule set state = 'tested' where id = {r['id']};""", None)
    assert "no_result" in refusal(r["id"])
    psql(f"update kaibot.user_rule set state = 'tested' where id = {frozen('q')['id']};", None)  # request still queued
    assert "queued" in refusal(r["id"] + 1)


def test_a_retired_rule_is_refused_even_if_it_passed():
    r = passed()
    psql(f"update kaibot.user_rule set state = 'retired', retired_at = now() where id = {r['id']};", None)
    assert "retired" in refusal(r["id"])


def test_a_flag_from_the_client_cannot_make_a_rule_pass():
    """The function has no argument that says 'passed': its four arguments are the rule, the end date, the weeks to
    confirm first and the idempotency key."""
    args = psql("""select pg_get_function_identity_arguments('public.kb_rule_start_experiment'::regproc);""", None)
    assert args.stdout.strip() == "p_id bigint, p_ends_on date, p_confirm_first integer, p_idem text"


# ---------------------------------------------------------------- a passed rule is accepted


def test_a_passed_rule_starts_once_and_the_same_key_answers_the_same():
    r = passed()
    a = call(start(r["id"]))
    assert a["experiment"]["rule_id"] == r["id"] and a["experiment"]["state"] == "requested"
    assert a["experiment"]["confirm_first"] == 4 and a["experiment"]["paper_only"] is True
    assert call(start(r["id"])) == a  # the same key: the same answer, no second row
    assert psql("select count(*) from kaibot.rule_experiment;", None).stdout.strip() == "1"
    assert "55000" in error(start(r["id"], idem="idem-0002"))  # a second experiment of the same rule


def test_no_field_for_price_size_stop_or_exit():
    cols = psql("""select string_agg(column_name, ',') from information_schema.columns where table_schema = 'kaibot'
                   and table_name = 'rule_experiment' and column_name ~ '(size|stop|exit|price|qty|weight)';""", None)
    assert cols.stdout.strip() == ""


@pytest.mark.parametrize("kw", [{"days": 0}, {"days": -3}, {"days": 400}, {"confirm": 0}, {"confirm": 99},
                                {"idem": "x"}, {"idem": "bad key!"}])
def test_the_arguments_are_checked(kw):
    r = passed()
    assert "22023" in error(start(r["id"], **kw))


# ---------------------------------------------------------------- the table refuses a row the function would refuse


def test_a_direct_insert_for_a_rule_that_did_not_pass_is_refused():
    r = frozen()
    finish(r["id"], "done", "did_not_pass")
    out = psql(f"""insert into kaibot.rule_experiment (rule_id, owner, ends_on, confirm_first, idem)
                   select id, owner, current_date + 30, 4, 'direct-01' from kaibot.user_rule where id = {r['id']};""",
               None, check=False)
    assert out.returncode and "only a rule that passed its own test" in out.stderr, out.stderr


def test_a_direct_insert_for_a_passed_rule_is_accepted_by_the_guard():
    r = passed()
    psql(f"""insert into kaibot.rule_experiment (rule_id, owner, ends_on, confirm_first, idem)
             select id, owner, current_date + 30, 4, 'direct-02' from kaibot.user_rule where id = {r['id']};""", None)
    assert psql("select count(*) from kaibot.rule_experiment;", None).stdout.strip() == "1"
