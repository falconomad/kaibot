"""Migration 0128 (audit loop, round 17). R17-APP-2: a run on a retired rule says once that it buys nothing.

The events and check-ins are the engine's own: written by the real engine with SimBroker, by main's engine ("main") and by the
one of this branch's partner ("fix"), and kept in apps/web/src/testkit.auditloop17.rows.json (the pages' tests read the same
file). Where a row is made by hand the test says so."""

# ruff: noqa: E501  (the SQL and the expected texts read best whole)
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from test_audit_loop_15_0126_sql import said
from test_audit_loop_16_0127_sql import after, sql
from test_notifications_run_0124_sql import NEW_RUN, told
from test_push_notifications_sql import SEED, needs_pg, owner, psql  # noqa: F401  (the fixture that seeds the owner)

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "migrations" / "0128_said_once_and_never_empty.sql"
ROWS = json.loads((ROOT / "apps/web/src/testkit.auditloop17.rows.json").read_text())
ENGINES = ("fix", "main")
RETIRED = ("This run buys nothing: its rule is retired", "A new run does not switch it back on. Only you can, at the Mac. Safety has the line to add.")


def rows(case: str, engine: str, *types: str) -> list[dict]:
    return sorted((e for e in ROWS[case][engine]["events"] if e["type"] in types), key=lambda e: e["ts"])


def each(evs: list[dict], runs: dict | None = None) -> list[str]:
    """Each event as the engine wrote it, and the notifier's minute after it. `runs`: the engine's run number -> the test's."""
    return [s for e in evs for s in (sql(e["ts"], e["type"], e["payload"]).replace(":r1,", f"{(runs or {}).get(e['run_id'], ':r1')},"), after(e["ts"]))]


def beat(detail: dict) -> str:
    body = json.dumps(detail).replace("'", "''")
    return f"update kaibot.heartbeat set detail = '{body}'::jsonb || jsonb_build_object('run_id', :r1) where process = 'engine';"


# ---------------------------------------------------------------- R17-APP-2


@needs_pg
@pytest.mark.parametrize("engine", ENGINES)
def test_a_run_on_a_retired_rule_says_once_that_it_buys_nothing(engine):
    evs = rows("retired-later", engine, "multi_day_no_decision")
    assert len(evs) >= 6 and len({e["run_id"] for e in evs}) == 2  # each morning of the new run, and the first of the next one
    first = evs[0]["run_id"]
    mine = [e for e in evs if e["run_id"] == first]
    assert said("safety", *each(mine)) == [RETIRED]
    assert said("safety", beat(ROWS["retired-later"][engine]["beat"]["detail"]), *each(mine)) == [RETIRED]
    # the next run on the same rule is told again: it is the owner's new start that buys nothing
    [a, b] = [m for m in told(NEW_RUN, *each(evs, {evs[-1]["run_id"]: ":r2"})) if m["category"] == "safety"]
    assert (a["title"], a["body"]) == (b["title"], b["body"]) == RETIRED and a["url"] == "/safety"


@needs_pg
def test_only_a_retired_rule_is_said_and_not_while_another_rule_of_the_run_trades():
    [e] = rows("retired-new", "fix", "multi_day_no_decision")[:1]
    # made by hand: the engine's other "no decision" events have no `reenable` (late data, no store, ...)
    for p in ({"strategy": "trend_momentum", "session": "2026-12-29", "why": "the daily store is late"}, {**e["payload"], "reenable": None}):
        assert said("safety", *each([{**e, "payload": p}])) == []
    # made by hand from the engine's check-in: a second rule of the same run that still trades
    d = ROWS["retired-new"]["fix"]["beat"]["detail"]
    two = {**d, "multi_day": {**d["multi_day"], "rules": {**d["multi_day"]["rules"], "index_core": {"exit": "target_list", "retired": False}}}}
    assert said("safety", beat(two), *each([e])) == []
    # another run's check-in says nothing of this run
    assert said("safety", beat(two).replace("|| jsonb_build_object('run_id', :r1)", ""), *each([e])) == [RETIRED]


# ---------------------------------------------------------------- the file


def test_the_file_replaces_no_right_and_deletes_nothing():
    s = FILE.read_text()
    code = re.sub(r"--[^\n]*", "", s)
    assert not re.search(r"\b(delete|drop|truncate)\b", code, re.I)
    assert "set local lock_timeout = '5s';" in code and "lvl > 128" in code and "0128 needs 0127" in code
    assert set(re.findall(r"create or replace function ([\w.]+)", code)) == set(re.findall(r"revoke all on function ([\w.]+)\(", code)) | REPLACED


REPLACED = {"kaibot.notify_handle"}  # their rights stay as they are


@needs_pg
def test_the_file_applies_again_on_todays_database_and_says_nothing_old():
    # the database of today: the events are there and were never queued; the file is applied over them
    e = rows("retired-later", "main", "multi_day_no_decision")[0]
    again = re.sub(r"(?m)^(begin|commit);$", "", FILE.read_text())
    quiet = "alter table kaibot.event disable trigger event_notify_outbox;", "alter table kaibot.event enable trigger event_notify_outbox;"
    assert said("safety", quiet[0], sql(e["ts"], e["type"], e["payload"]), quiet[1], again, after(e["ts"])) == []
