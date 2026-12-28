"""Migration 0142 (audit loop, round 66, R66-PHONE-1): a plan notification held by quiet hours says what holds when they end.

The rows are those of 0124's tests: decided on Wed 30 Dec 2026 at 03:56 Berlin, quiet until 07:00."""

# ruff: noqa: E501  (the SQL and the expected texts read best whole)
from __future__ import annotations

from pathlib import Path

import pytest
from test_audit_loop_23_0131_sql import NEW, NONE, SALE, ask
from test_notifications_run_0124_sql import DAY, decided, status, tick, told
from test_push_notifications_sql import needs_pg, owner  # noqa: F401  (the fixture that seeds the owner)

FILE = Path(__file__).resolve().parents[1] / "migrations" / "0142_a_held_plan_says_what_holds.sql"
QUIET = "update kaibot.notify_device set quiet_from = '22:00', quiet_until = '07:00', tz = 'Europe/Berlin';"
NIGHT, DAWN, MORNING = f"{DAY} 03:00:00+00", f"{DAY} 05:59:00+00", f"{DAY} 06:00:00+00"
USUAL = "Plan for Wed 30 Dec, 21:50 (15:50 ET)"
BUY, PAUSED = "Buy up to 1 (NEE).", "Buy up to 1 (NEE). Buying is paused: no buy goes out until you resume."


def plan(*steps: str) -> list[tuple[str, str]]:
    msgs = told(*steps)
    assert not [m for m in msgs if m["key"].startswith("before:")]  # nothing is left of working it out again
    return [(m["title"], m["body"]) for m in msgs if m["category"] == "plan"]


@needs_pg
@pytest.mark.parametrize(("before", "since", "says"), [
    ("select 1;", "select 1;", (USUAL, BUY)),
    ("select 1;", status(":r1", "paused"), (USUAL, PAUSED)),
    (status(":r1", "paused"), status(":r1", "running"), (USUAL, BUY)),
    ("select 1;", ask("flatten_and_stop"), (NONE, SALE)),
    ("select 1;", ask("new_run"), (NONE, NEW)),
    ("select 1;", status(":r1", "ended"), ("No orders on Wed 30 Dec: the run has ended", "What its rule decided for that day is not sent."))])
def test_the_morning_says_what_holds_in_the_morning(before, since, says):
    assert plan(QUIET, before, decided(), tick(NIGHT), since, tick(MORNING)) == [says]
    assert plan(QUIET, before, decided(), tick(NIGHT), since, tick(MORNING), tick(f"{DAY} 06:01:00+00")) == [says]  # not fetched yet


@needs_pg
def test_what_was_sent_or_is_not_due_keeps_its_words():
    since = status(":r1", "paused")
    assert plan(decided(), tick(NIGHT), since, tick(MORNING)) == [(USUAL, BUY)]  # no quiet hours: it went out in the night
    assert plan(QUIET, decided(), tick(NIGHT), since, tick(DAWN)) == [(USUAL, BUY)]
    sent = "update kaibot.notify_delivery set status = 'sent', attempts = 1;"
    assert plan(QUIET, decided(), tick(NIGHT), sent, since, tick(MORNING)) == [(USUAL, BUY)]


@needs_pg
def test_its_delivery_is_the_same_one_and_still_due():
    probe = ("do $$ begin if (select count(*) from kaibot.notify_delivery d join kaibot.notify_message m on m.id = d.message_id where m.category = 'plan' "
             f"and d.status = 'pending' and d.not_before = '{MORNING}') <> 1 or (select count(*) from kaibot.notify_delivery) <> 1 then raise exception 'deliveries'; end if; end $$;")
    assert plan(QUIET, decided(), tick(NIGHT), status(":r1", "paused"), tick(MORNING), probe) == [(USUAL, PAUSED)]


@needs_pg
def test_a_plan_that_cannot_be_worked_out_again_keeps_its_words():
    broken = "alter table kaibot.notify_send add constraint k66 check (strategy = 'none') not valid;"
    assert plan(QUIET, decided(), tick(NIGHT), status(":r1", "paused"), broken, tick(MORNING)) == [(USUAL, BUY)]


def test_the_file_changes_one_function_and_no_rights():
    text = FILE.read_text().lower()
    assert "if lvl > 142 then" in text and "0142 needs 0141" in text and text.rstrip().endswith("commit;")
    assert not any(w in text for w in ("drop ", "truncate", "alter ", "grant ", "revoke "))
    assert text.count("create or replace function") == 1 and text.count("delete from") == 2
