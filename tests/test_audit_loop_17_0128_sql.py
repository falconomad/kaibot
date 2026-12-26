"""Migration 0128 (audit loop, round 17). R17-APP-2: a run on a retired rule says once that it buys nothing. R17-APP-4: the
comparison at the close says only what is new, and no safety notification is empty.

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
from test_audit_loop_16_0127_sql import after, cash, qty, sql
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


# ---------------------------------------------------------------- R17-APP-4

SPLIT = ("KO: a split is not applied in the paper account", "Only buys of KO wait. No other buy is stopped by this. Ask Alpaca support to apply the split of KO to the paper position.")
DIFFER = ("Books differ from the broker: new buys stopped", "entries blocked until the book matches the broker or the owner accepts the difference")
AGAIN = "kaibo compares again at the next start of a session."
CLOSE = "Books differ from the broker"
BOOKS = ("reconcile_blocked", "ledger_mismatch", "command_accept_reconcile")


@needs_pg
@pytest.mark.parametrize("engine", ENGINES)
def test_a_split_that_was_said_is_not_said_again_at_each_close(engine):
    evs = [e for e in rows("split-night", engine, *BOOKS) if e["ts"] > "2026-12-05"]
    assert [e["type"] for e in evs] == ["reconcile_blocked"] + ["ledger_mismatch"] * 3
    assert said("safety", *each(evs)) == [SPLIT]
    # the morning's comparison was never said (its row alone, not handed to the notifier): the first close says it, in the same words, once
    quiet = [sql(evs[0]["ts"], evs[0]["type"], evs[0]["payload"]), "update kaibot.notify_outbox set done_at = now();"]
    assert said("safety", *quiet, *each(evs[1:])) == [SPLIT]
    # made by hand from the engine's rows: a part of it is sold (the ratio stays), and at the last close V differs beside it
    sold = {**evs[2], "payload": {**evs[2]["payload"], "positions": {"KO": {"ledger": 6.0, "broker": 4.0}}}}
    both = {**evs[3], "payload": {**evs[3]["payload"], "positions": {**evs[3]["payload"]["positions"], "V": {"ledger": 1.0, "broker": 0.0}}}}
    assert said("safety", *each([evs[0], evs[1], sold, both])) == [SPLIT, (CLOSE, f"At the close: V: 1 in the books, 0 at the broker. {AGAIN}")]
    gone = {**evs[1], "payload": {**evs[1]["payload"], "cash_diff": -900.0}}
    assert said("safety", *each([evs[0], gone])) == [SPLIT, (CLOSE, f"At the close: cash differs by $900.00. {AGAIN}")]
    # another run's split explains nothing here
    other = [s.replace(":r1,", ":r2,") for s in each(evs[:1])]
    assert said("safety", NEW_RUN, *other, *each(evs[1:2])) == [SPLIT, (CLOSE, f"At the close: KO: 9 in the books, 6 at the broker. {AGAIN}")]


@needs_pg
@pytest.mark.parametrize("engine", ENGINES)
def test_what_the_owner_accepted_is_not_said_at_the_close_and_what_is_more_is(engine):
    for case in ("fee-night", "accepted-night"):
        evs = rows(case, engine, *BOOKS)
        assert evs[-1]["type"] == "ledger_mismatch" and evs[-2]["type"] == "command_accept_reconcile"
        assert said("safety", *each(evs)) == [DIFFER], case  # the morning's; nothing at the close
    evs = rows("fee-and-more", engine, *BOOKS)
    assert said("safety", *each(evs)) == [DIFFER, (CLOSE, f"At the close: cash differs by $100.00. {AGAIN}")]


def blocked(ts: str, *diffs: dict) -> dict:
    return {"ts": ts, "run_id": None, "type": "reconcile_blocked", "payload": {"when": "recheck", "ok": False, "diffs": list(diffs), "accepted": [], "action": DIFFER[1]}}


def close(ts: str, positions: dict, gap: float | None = 0.0, **more) -> dict:
    return {"ts": ts, "run_id": None, "type": "ledger_mismatch", "payload": {"ok": False, "positions": positions, "cash_diff": gap, "tolerance": 5.0, "ts": ts, **more}}


@needs_pg
def test_the_close_repeats_a_difference_only_when_it_is_another_one():
    """Made by hand in the engine's form (`Reconciliation.summary`, bookkeeping.py's comparison at the close)."""
    ko, at, near = {"KO": {"ledger": 2.0, "broker": 5.0}}, "2026-12-17 21:00:07+00", "2026-12-17 20:46:07+00"
    assert said("safety", *each([blocked(near, qty("KO", 2, 5)), close(at, ko)])) == [DIFFER]
    assert said("safety", *each([blocked(near, qty("KO", 2, 5), cash(-50)), close(at, ko, -50.0)])) == [DIFFER]
    # seen at noon, gone, and there again at the close; other shares; the first of its kind
    ko_text = (CLOSE, f"At the close: KO: 2 in the books, 5 at the broker. {AGAIN}")
    assert said("safety", *each([blocked("2026-12-17 17:01:07+00", qty("KO", 2, 5)), close(at, ko)])) == [DIFFER, ko_text]
    assert said("safety", *each([blocked(near, qty("KO", 2, 4)), close(at, ko)])) == [DIFFER, ko_text]
    assert said("safety", *each([close(at, ko)])) == [ko_text]
    many = {s: {"ledger": 1.0, "broker": 0.0} for s in ("AAPL", "KO", "NEE", "V", "XOM")}
    [(_, body)] = said("safety", *each([close(at, many, None)]))
    assert body.endswith(f"NEE: 1 in the books, 0 at the broker; 2 more. {AGAIN}")
    # an emergency stop's sale that found nothing to sell keeps its own words, also when the difference is known
    nothing = "nothing to sell at the broker: check the paper account"
    assert said("safety", *each([blocked(near, qty("KO", 2, 0)), close(at, {"KO": {"ledger": 2.0, "broker": 0.0}}, None, during="flatten (stop)", action=nothing)])) == [DIFFER, (CLOSE, nothing)]


@needs_pg
def test_no_safety_notification_is_ever_empty():
    """Every event the trigger queues for a safety notification, with a payload that says nothing or too little (by hand)."""
    code = re.sub(r"--[^\n]*", "", FILE.read_text())
    queued = set(re.findall(r"'(\w+)'", code[code.index("create or replace trigger event_notify_outbox"):]))
    types = sorted(queued - {"multi_day_decision", "multi_day_orders", "multi_day_fill", "multi_day_unfilled", "multi_day_no_decision", "reenable"})
    assert len(types) >= 16
    for typ in types:
        for p in ({}, {"failed": {}, "attempt": 1}, {"action": "", "reason": " ", "sales": []}, {"error": "<html></html>"}, {"positions": "x", "cash_diff": "x"}):
            got = said("safety", *each([{"ts": "2026-12-17 15:01:07+00", "run_id": None, "type": typ, "payload": p}]))
            assert got and all(re.search(r"\w", b) and re.match(r"\w", b.strip()) for _, b in got), (typ, p, got)


# ---------------------------------------------------------------- the file


def test_the_file_replaces_no_right_and_deletes_nothing():
    s = FILE.read_text()
    code = re.sub(r"--[^\n]*", "", s)
    assert not re.search(r"\b(delete|drop|truncate)\b", code, re.I)
    assert "set local lock_timeout = '5s';" in code and "lvl > 128" in code and "0128 needs 0127" in code
    assert set(re.findall(r"create or replace function ([\w.]+)", code)) == set(re.findall(r"revoke all on function ([\w.]+)\(", code)) | REPLACED


REPLACED = {"kaibot.notify_handle", "kaibot.notify_safety_text"}  # their rights stay as they are


@needs_pg
def test_the_file_applies_again_on_todays_database_and_says_nothing_old():
    # the database of today: the events are there and were never queued; the file is applied over them
    e = rows("retired-later", "main", "multi_day_no_decision")[0]
    again = re.sub(r"(?m)^(begin|commit);$", "", FILE.read_text())
    quiet = "alter table kaibot.event disable trigger event_notify_outbox;", "alter table kaibot.event enable trigger event_notify_outbox;"
    assert said("safety", quiet[0], sql(e["ts"], e["type"], e["payload"]), quiet[1], again, after(e["ts"])) == []
