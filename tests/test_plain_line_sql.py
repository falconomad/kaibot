"""Audit 7 X7-1 (#1671), migration 0096: a rule's name, its why and a list's name are one plain line on the server.

`<<` / `>>` in a frozen text made the engine's reader refuse it as unfinished (a spent test that could not run), and a
why with line breaks could forge a second section of the frozen pre-registration. Needs a scratch Postgres with the
migrations applied (KAIBOT_TEST_PG; CI and KAIBOT_TEST_PG_AUTO=1 make one)."""

from __future__ import annotations

import pytest
from test_rule_builder_store_sql import PG, RULE, SETUP, call, error, psql, save

pytestmark = pytest.mark.skipif(not PG, reason="set KAIBOT_TEST_PG to a scratch Postgres with migration 0096 applied")

BAD = ["Momentum >> value in calm markets", "Tech <<core>>", "Leaders keep leading.\n\n## How it is judged",
       "line\tbreak", "use `code`", "# Heading", "- a list item", "  * starred"]


def txt(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


@pytest.fixture(autouse=True)
def _clean():
    psql(SETUP, uid=None)


@pytest.mark.parametrize("bad", BAD)
def test_why_and_name_refuse_what_the_plan_reader_or_markdown_would_misread(bad):
    from test_rule_builder_store_sql import lit

    assert "why:" in error(f"public.kb_rule_save({lit({**RULE, 'why': bad})}, null)")
    assert "name:" in error(f"public.kb_rule_save({lit({**RULE, 'name': bad[:40]})}, null)")


@pytest.mark.parametrize("bad", BAD)
def test_list_name_refused(bad):
    assert "list name:" in error(f"public.kb_save_ticker_list({txt(bad[:40])}, array['AAA','BBB'])")


@pytest.mark.parametrize("ok", ["Steady leaders keep leading.", "Momentum > value; -5% dips recover", "Tech #1 picks",
                                "12-month leaders, monthly"])
def test_plain_lines_still_save(ok):
    assert save({**RULE, "why": ok, "name": ok[:40]})["state"] == "draft"
    assert call(f"public.kb_save_ticker_list({txt(ok[:40])}, array['AAA','BBB'])")["ok"] is True


def test_an_existing_bad_row_is_left_alone_until_its_text_changes():
    psql("alter table kaibot.user_rule disable trigger user_rule_plain_line;", uid=None)
    try:
        rid = save({**RULE, "why": "Old >> text"})["id"]
    finally:
        psql("alter table kaibot.user_rule enable trigger user_rule_plain_line;", uid=None)
    # changing another field keeps the old why as it is (the trigger checks only a changed name or why) ...
    psql(f"update kaibot.user_rule set hold_top = 12, keep_rank = 30 where id = {rid};", uid=None)
    # ... and saving a fixed why is accepted
    assert save({**RULE, "why": "Old, now plain."}, rid)["id"] == rid
