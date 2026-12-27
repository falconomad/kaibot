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
from test_push_notifications_sql import OWNER, SEED, needs_pg, owner, psql  # noqa: F401  (the fixture that seeds the owner)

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


@needs_pg
@pytest.mark.parametrize("engine", ENGINES)
def test_an_accept_ends_once_the_difference_has_healed(engine):
    """-$40 accepted on 15 Dec, healed the same day, two clean closes (the engine writes nothing then), and a new -$40 on 17 Dec."""
    evs = rows("healed-night", engine, *BOOKS)
    assert [e["ts"][:10] for e in evs if e["type"] == "ledger_mismatch"] == ["2026-12-17"] and evs[-2]["type"] == "command_accept_reconcile"
    new = (CLOSE, f"At the close: cash differs by $40.00. {AGAIN}")
    assert said("safety", *each(evs)) == [DIFFER, new]
    # accepted at the Mac's command line: no event of it, and the check-in says only that the engine's own check agrees, as it does
    # after a difference that healed and came back: each close is said
    cli = rows("cli-night", engine, *BOOKS)
    assert [e["type"] for e in cli[-2:]] == ["ledger_mismatch"] * 2 and "command_accept_reconcile" not in {e["type"] for e in cli}
    assert said("safety", *each(cli)) == [DIFFER, new, new]


@needs_pg
@pytest.mark.parametrize("engine", ENGINES)
def test_an_accept_counts_while_every_close_since_finds_the_same(engine):
    # $2 more is missing since the second day: within the $5 that the engine lets pass; $3 beside accepted shares too
    evs = rows("drift-night", engine, *BOOKS)
    shut = [e for e in evs if e["type"] == "ledger_mismatch"]
    assert [e["payload"]["cash_diff"] for e in shut] == [-40.0, -42.0, -42.0, -42.0] and {e["payload"]["tolerance"] for e in shut} == {5.0}
    assert said("safety", *each(evs)) == [DIFFER]
    assert said("safety", *each(rows("small-gap", engine, *BOOKS))) == [DIFFER]

    def last(changed: list[dict], gap: str = "42.00") -> None:
        assert said("safety", *each(changed))[-1] == (CLOSE, f"At the close: cash differs by ${gap}. {AGAIN}")

    for gone in shut[:3]:  # that close was clean
        last([e for e in evs if e is not gone])
    # made by hand from the engine's rows: another amount at one close, within the tolerance there, or a sale of an emergency stop only
    for p in ({"cash_diff": -900.0}, {"cash_diff": -4.0}, {"cash_diff": None}, {"during": "flatten (stop)"}):
        last([{**e, "payload": {**e["payload"], **p}} if e is shut[2] else e for e in evs])
    for gap, says in ((-45.0, None), (-45.01, "45.01"), (-34.99, "34.99")):
        end = [*evs[:-1], {**shut[3], "payload": {**shut[3]["payload"], "cash_diff": gap}}]
        assert said("safety", *each(end)) == [DIFFER] if says is None else last(end, says) is None
    # the engine says that it ended (its journal's form, reconcile.py)
    off = {"when": "session_start", "offsets": [{"kind": "cash", "symbol": None, "offset": -40.0}]}
    morning = {"ts": "2026-12-18T14:31:07+00:00", "run_id": evs[0]["run_id"], "type": "reconcile_expired"}
    last([*evs[:-1], {**morning, "payload": off}, evs[-1]])
    last([*evs[:-1], {**morning, "payload": {}}, evs[-1]])
    ko = {**off, "offsets": [{"kind": "quantity", "symbol": "KO", "offset": 3.0}]}
    assert said("safety", *each([*evs[:-1], {**morning, "payload": ko}, evs[-1]])) == [DIFFER]
    # or names the difference as open again: said then, and at the close hours later
    last([*evs[:-1], {**morning, "type": "reconcile_blocked", "payload": blocked("", cash(-42))["payload"]}, evs[-1]])


@needs_pg
def test_the_closes_since_an_accept_know_holidays_and_early_closes():
    """Made by hand: over Christmas. Wed 23, the early close of Thu 24 at 13:00, the holiday, the weekend, Mon 28 Dec."""
    def says(accept: str, *closes: str) -> list:
        a = {"ts": accept, "run_id": None, "type": "command_accept_reconcile", "payload": {"reason": "seen", "shown": [{"kind": "cash", "symbol": None, "offset": -40.0}]}}
        return said("safety", *each([a, *(close(t, {}, -41.0) for t in (*closes, "2026-12-28 21:00:07+00"))]))[-1:]
    new = [(CLOSE, f"At the close: cash differs by $41.00. {AGAIN}")]
    assert says("2026-12-24 19:00:00+00") == []  # made after that early close
    assert says("2026-12-24 17:00:00+00") == new
    assert says("2026-12-24 17:00:00+00", "2026-12-24 18:00:07+00") == []
    assert says("2026-12-24 17:00:00+00", "2026-12-28 13:00:00+00") == []  # that close was booked before the next open
    assert says("2026-12-23 17:00:00+00", "2026-12-24 18:00:07+00") == new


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


HEALED = {"when": "session_start", "offsets": [{"kind": "cash", "symbol": None, "offset": -40.0}], "why": "healed or changed at the session start"}


def heal_story(engine: str, late: bool, ended: dict | None) -> list[dict]:
    """The engine's rows of 15 and 16 Dec: -$40 accepted, found at the close of the 15th and of the 16th. By hand: the same -$40 on the
    16th (the engine's row has -$42), `late`: the accept at 16:30, after the close, and the engine's word that it ended in between."""
    *first, acc, d15, d16 = [e for e in rows("drift-night", engine, *BOOKS) if e["ts"] < "2026-12-17"]
    assert {e["type"] for e in first} == {"reconcile_blocked"} and [e["type"] for e in (acc, d15, d16)] == ["command_accept_reconcile", "ledger_mismatch", "ledger_mismatch"]
    d16 = {**d16, "payload": {**d16["payload"], "cash_diff": -40.0}}
    seen = [*first, d15, {**acc, "ts": "2026-12-15T21:30:07+00:00"}] if late else [*first, acc, d15]
    return [*seen, *([{"ts": "2026-12-16T14:31:07+00:00", "run_id": acc["run_id"], "type": "reconcile_expired", "payload": ended}] if ended is not None else []), d16]


@needs_pg
@pytest.mark.parametrize("late", [False, True])
@pytest.mark.parametrize("engine", ENGINES)
def test_a_difference_that_healed_and_came_back_between_two_closes_is_said(engine, late):
    new = (CLOSE, f"At the close: cash differs by $40.00. {AGAIN}")
    before = said("safety", *each(heal_story(engine, late, None)))
    assert before[-1] != new or late and before.count(new) == 1  # it went on: silent on the 16th
    others = [{"kind": "quantity", "symbol": "KO", "offset": 3.0}]
    for form in (HEALED, {"when": "session_start", "diffs": HEALED["offsets"]}, {"shown": HEALED["offsets"]}):
        assert said("safety", *each(heal_story(engine, late, form))) == [*before, new], form
    for form in ({**HEALED, "offsets": others}, {"diffs": others}):  # another accept ended, this one counts
        assert said("safety", *each(heal_story(engine, late, form))) == before, form
    for form in ({}, {"offsets": "x"}, {"offsets": ["x"]}, {"offsets": [{"symbol": "KO"}]}, {"diffs": [{"kind": "cash", "symbol": 7}]}):  # it cannot be read: said
        assert said("safety", *each(heal_story(engine, late, form))) == [*before, new], form


@needs_pg
def test_kb_health_gives_the_pages_the_end_of_an_accept():
    e = heal_story("fix", False, HEALED)[-2]
    out = psql("begin;\n" + SEED + sql(e["ts"], e["type"], e["payload"]) + "\nselect public.kb_health()->'events';\nrollback;", OWNER).splitlines()[-1]
    assert [(x["type"], x["payload"]) for x in json.loads(out)] == [("reconcile_expired", HEALED)]
    assert psql("select has_function_privilege('anon', 'public.kb_health()', 'execute'), has_function_privilege('authenticated', 'public.kb_health()', 'execute')").splitlines()[-1] == "f|t"


def test_kb_health_is_0112s_with_four_more_events():
    def body(f: Path) -> str:
        s = f.read_text()
        end = "grant execute on function public.kb_health() to authenticated;"
        return s[s.index("create or replace function public.kb_health()"):s.index(end) + len(end)]
    old = body(ROOT / "migrations/0112_owner_alarms_push.sql")
    assert body(FILE) == old.replace("'daily_job_failed')", "'daily_job_failed', 'run_ended_unchecked', 'stop_not_judged', 'dividend_unpaid',\n          'reconcile_expired')") != old


# ---------------------------------------------------------------- a value that cannot be read

BAD = ("x", [], {}, True, "5", ["x"], {"a": 1})


def failed(*stories: list[str]) -> list[tuple[list[tuple[str, str]], list[str]]]:
    """Each story by itself (a savepoint): the safety notifications, and the errors `notify_tick` wrote to the outbox (it marks such a
    row as done: its push is lost)."""
    q = """select 'GOT ' || (jsonb_build_array((select coalesce(jsonb_agg(jsonb_build_array(m.title, m.body) order by m.id), '[]') from kaibot.notify_message m where m.category = 'safety'),
             (select coalesce(jsonb_agg(o.type || ': ' || o.error), '[]') from kaibot.notify_outbox o where o.error is not null))::text);"""
    out = psql("begin;\n" + SEED + "\n" + "\n".join("\n".join(["savepoint a;", *x, q, "rollback to a;"]) for x in stories) + "\nrollback;")
    got = [json.loads(x[4:]) for x in out.splitlines() if x.startswith("GOT ")]
    assert len(got) == len(stories)
    return [([tuple(m) for m in said_], errors) for said_, errors in got]


def put(o, path: tuple, v):
    """A copy of `o` with `v` at `path`."""
    if not path:
        return v
    if isinstance(o, list):
        return [put(x, path[1:], v) if i == path[0] else x for i, x in enumerate(o)]
    return {**o, path[0]: put(o.get(path[0]), path[1:], v)}


def paths(o, at: tuple = ()):
    yield at
    for k, x in (o.items() if isinstance(o, dict) else enumerate(o) if isinstance(o, list) else ()):
        yield from paths(x, (*at, k))


@needs_pg
def test_a_close_with_a_value_that_cannot_be_read_is_said():
    """By hand, in the engine's form: every value of the close, of the comparison before it and of the accept, one at a time."""
    at, near = "2026-12-17 21:00:07+00", "2026-12-17 20:46:07+00"
    split = {"kind": "split_not_applied_at_venue", "symbol": "KO", "ledger": 6.0, "broker": 4.0, "ratio": 1.5, "action": "x"}
    ko = {"KO": {"ledger": 6.0, "broker": 4.0}}
    acc = {"ts": "2026-12-17 16:01:07+00", "run_id": None, "type": "command_accept_reconcile", "payload": {"reason": "seen", "shown": [{"kind": "cash", "symbol": None, "offset": -40.0}, {"kind": "quantity", "symbol": "KO", "offset": -2.0}]}}
    stories = {"split": [blocked(near, split), close(at, ko)], "same": [blocked(near, qty("KO", 6, 4), cash(-50)), close(at, ko, -50.0)], "accepted": [acc, close(at, ko, -40.0)]}
    known = {"split": 1, "same": 1, "accepted": 0}  # what is said when everything can be read: nothing at the close
    whole = failed(*(each(x) for x in stories.values()))
    assert [(len(got), errors) for got, errors in whole] == [(n, []) for n in known.values()]
    cases = [(name, i, path, v) for name, evs in stories.items() for i, e in enumerate(evs) for path in paths(e["payload"]) for v in BAD]
    shown = failed(*(each([{**x, "payload": put(x["payload"], path, v)} if j == i else x for j, x in enumerate(stories[name])]) for name, i, path, v in cases))
    decides = {"cash_diff", "positions", "ledger", "broker", "ratio", "ledger_change", "broker_change", "KO", "shown", "offset", "diffs"}
    for (name, i, path, v), (got, errors) in zip(cases, shown, strict=True):
        assert not errors and all(re.search(r"\w", b) for _, b in got), (name, i, path, v, got, errors)
        # what explains the close, and what the close found: it is not the same any more, so the close speaks (a split is told by its ratio)
        if path and path[-1] in decides and not (name == "split" and i == 0 and path[-1] in ("ledger", "broker")) and (path[-1], v) != ("positions", {}):
            assert len(got) > known[name] and got[-1][0] == CLOSE, (name, i, path, v, got)


@needs_pg
def test_no_event_loses_its_notification_to_a_value_that_cannot_be_read():
    """Every value of every event that the notifier reads: no error, and what is said on its own is said still."""
    day, coid = "2026-12-30", "kb1-trend_momentum-KO-20261230-buy-1"
    evs = {
        "multi_day_decision": {"strategy": "trend_momentum", "session": "2026-12-29", "fill_session": day, "decides": True, "sell": {"V": "rank"}, "buy_candidates": ["KO"], "buy": ["KO"], "held": {"V": 1}},
        "multi_day_price_exit": {"strategy": "trend_momentum", "session": "2026-12-29", "fill_session": day, "sell": {"XOM": "stop"}, "sell_part": {"V": 1}},
        "multi_day_orders": {"strategy": "trend_momentum", "session": day, "sent": [{"symbol": "KO", "side": "buy", "qty": 2, "coid": coid, "state": "accepted", "reason": None}], "withheld": [["V", "held: x"]], "skipped": [["XOM", "x"]]},
        "multi_day_fill": {"strategy": "trend_momentum", "symbol": "KO", "side": "buy", "purpose": "target", "qty": 2, "px": 60.5, "coid": coid, "ts": "2026-12-30T20:55:07+00:00"},
        "multi_day_unfilled": {"strategy": "trend_momentum", "symbol": "KO", "side": "buy", "purpose": "target", "qty": 2, "status": "expired", "session": day, "coid": coid},
        "multi_day_error": {"step": "sale_unsent", "count": 1, "sales": [["trend_momentum", "KO"]], "error": "x", "action": "y"},
        "multi_day_sale_refused": {"sales": [["trend_momentum", "KO", coid, "no"]], "action": "look"},
        "watchdog_flatten": {"closed": ["KO"], "failed": {"V": "x"}}, "halt": {"kind": "manual", "reason": "x"},
        "multi_day_no_decision": {"strategy": "trend_momentum", "session": day, "reenable": "X=1"},
        "reconcile_blocked": blocked("", qty("KO", 2, 5), cash(-50))["payload"], "ledger_mismatch": close("", {"KO": {"ledger": 2.0, "broker": 5.0}}, -50.0, during="flatten (stop)")["payload"],
        "multi_day_decision_lost": {"fill_session": day, "why": "x"}, "daily_job_failed": {"failed": ["backup"], "why": ["x"]}, "mac_alarms_off": {"checks": ["engine"]},
    }
    alone = set(evs) - {"multi_day_decision", "multi_day_price_exit", "multi_day_orders", "multi_day_fill", "multi_day_unfilled", "multi_day_no_decision"}
    def event(typ: str, p, at: str | None = None) -> dict:
        early = typ in ("multi_day_decision", "multi_day_price_exit")
        return {"ts": at or ("2026-12-29 21:10:07+00" if early else "2026-12-30 21:01:07+00"), "run_id": None, "type": typ, "payload": p}
    cases = [(typ, path, v) for typ, p in evs.items() for path in paths(p) for v in (*BAD, "2026-13-45", "infinity")]
    for (typ, path, v), (got, errors) in zip(cases, failed(*(each([event(typ, put(evs[typ], path, v))]) for typ, path, v in cases)), strict=True):
        assert not errors, (typ, path, v, errors)
        assert len(got) >= (typ in alone) and all(re.search(r"\w", b) for _, b in got), (typ, path, v, got)
    # a value that is missing or null: the row of one order without a side does not cost the others theirs
    def without(p, path):
        q = json.loads(json.dumps(p))
        at = q
        for k in path[:-1]:
            at = at[k]
        at.pop(path[-1])
        return q
    gone = [(typ, path, q) for typ, p in evs.items() for path in paths(p) if path for q in (without(p, path), put(p, path, None))]
    for (typ, path, q), (_, errors) in zip(gone, failed(*(each([event(typ, q)]) for typ, _, q in gone)), strict=True):
        assert not errors, (typ, path, q, errors)
    # a trade whose shares or price cannot be read is said, and a day that cannot be read is the next session
    trade = event("multi_day_fill", {**evs["multi_day_fill"], "qty": "x"})
    assert failed(each([trade])) == [([("A trade was reported that cannot be read", "kaibo traded KO. How many shares or at what price is not known here. The summary of the day may leave it out.")], [])]
    plan = event("multi_day_decision", {**evs["multi_day_decision"], "fill_session": "x"}, "2026-12-31 21:10:07+00")
    assert said("plan", *each([plan]))[0][0].startswith("Plan for Mon 4 Jan")


# ---------------------------------------------------------------- the file



def test_the_file_replaces_no_right_and_deletes_nothing():
    s = FILE.read_text()
    code = re.sub(r"--[^\n]*", "", s)
    assert not re.search(r"\b(delete|drop|truncate)\b", code, re.I)
    assert "set local lock_timeout = '5s';" in code and "lvl > 128" in code and "0128 needs 0127" in code
    assert set(re.findall(r"create or replace function ([\w.]+)", code)) == set(re.findall(r"revoke all on function ([\w.]+)\(", code)) | REPLACED


REPLACED = {"kaibot.notify_handle", "kaibot.notify_safety_text", "kaibot.notify_books_cause"}  # their rights stay as they are


@needs_pg
def test_the_file_applies_again_on_todays_database_and_says_nothing_old():
    # the database of today: the events are there and were never queued; the file is applied over them
    e = rows("retired-later", "main", "multi_day_no_decision")[0]
    again = re.sub(r"(?m)^(begin|commit);$", "", FILE.read_text())
    quiet = "alter table kaibot.event disable trigger event_notify_outbox;", "alter table kaibot.event enable trigger event_notify_outbox;"
    assert said("safety", quiet[0], sql(e["ts"], e["type"], e["payload"]), quiet[1], again, after(e["ts"])) == []


# ---------------------------------------------------------------- R17-QA-3: two critical events that reached nobody

# written by Monday's engine in its own tests (apps/web/src/testkit.auditloop17.ts names them); the run's number and the times by hand
ALARMS = json.loads((ROOT / "apps/web/src/testkit.auditloop17.alarms.json").read_text())
GUESS = "The prices could not be used two evenings in a row. Look at {} yourself. kaibo sold nothing on a guess and tries again every evening."
LEFT = "Compare the shares and the cash in the Alpaca paper account with this run, and sell there what is left of it."
UNCHECKED = "The run ended before a merger or spin-off could be checked"


@needs_pg
@pytest.mark.parametrize("case", ["stop_split", "stop_unseen"])
def test_a_stop_that_could_not_be_judged_is_said_once(case):
    evs = ALARMS[case]
    [alarm] = [e for e in evs if e["type"] == "stop_not_judged"]
    want = [("P24: the stop loss or take profit could not be checked", GUESS.format("P24"))]
    assert said("safety", *each(evs)) == want
    assert said("safety", *each([*evs, alarm])) == want  # by hand: a crash before the decision was journalled writes it again
    # by hand: it healed and is back a week later, and another stock the evening after the first
    later = {**alarm, "ts": "2023-03-20T21:10:07+00:00", "payload": {**alarm["payload"], "session": "2023-03-20"}}
    other = {**alarm, "payload": {**alarm["payload"], "stocks": {"V": "no closing price", "KO": "no closing price"}}}
    got = said("safety", *each([alarm, other, later]))
    assert [t for t, _ in got] == [want[0][0], "KO, V: the stop loss or take profit could not be checked", want[0][0]] and got[1][1] == GUESS.format("KO, V")
    [m] = [m for m in told(*each([alarm])) if m["category"] == "safety"]
    assert re.fullmatch(r"/safety\?run=\d+", m["url"])


@needs_pg
@pytest.mark.parametrize(("case", "left"), [("unread", "Still in its books: 23 B. "), ("booking_failed", "Still in its books: 23 B. "), ("spin", "")])
def test_a_run_that_ended_unchecked_is_said_once_and_opens_on_its_run(case, left):
    evs = ALARMS[case]
    want = (UNCHECKED, f"Nothing was booked on a guess. {left}{LEFT}")
    assert [e["type"] for e in evs] == ["command_waiting", "run_ended_unchecked"]
    assert said("safety", *each(evs)) == said("safety", *each([*evs, evs[1]])) == [want]
    # the next run's end is its own
    two = [m for m in told(NEW_RUN, *each([evs[1], {**evs[1], "run_id": 8}], {8: ":r2"})) if m["category"] == "safety"]
    assert [(m["title"], m["body"]) for m in two] == [want] * 2 and len({m["url"] for m in two}) == 2 and all(m["url"].startswith("/safety?run=") for m in two)


@needs_pg
def test_an_unpaid_dividend_is_no_notification_and_the_pages_get_all_three():
    assert told(*each(ALARMS["dividend"])) == []
    evs = [ALARMS["stop_split"][1], ALARMS["unread"][1], ALARMS["dividend"][0]]
    out = psql("begin;\n" + SEED + "\n".join(sql(e["ts"], e["type"], e["payload"]) for e in evs)
               + "\nselect jsonb_agg(e->>'type') from jsonb_array_elements(public.kb_health()->'events') e;\nrollback;", OWNER)
    assert {e["type"] for e in evs} <= set(json.loads(out.splitlines()[-1]))


@needs_pg
def test_a_payload_of_the_two_that_cannot_be_read_speaks_too():
    evs = [e for c in ("stop_split", "unread") for e in ALARMS[c] if e["type"] in ("stop_not_judged", "run_ended_unchecked")]
    cases = [(e, path, v) for e in evs for path in paths(e["payload"]) for v in (*BAD, None, {"": 1}, {"KO": None})]
    for (e, path, v), (got, errors) in zip(cases, failed(*(each([{**e, "payload": put(e["payload"], path, v)}]) for e, path, v in cases)), strict=True):
        assert not errors and len(got) == 1 and "guess" in got[0][1] and "  " not in got[0][1], (e["type"], path, v, got, errors)
    many = {**evs[0], "payload": {**evs[0]["payload"], "stocks": {f"S{i}": "x" for i in range(9)}}}
    assert said("safety", *each([many]))[0][0] == "S0, S1, S2, S3, S4, …: the stop loss or take profit could not be checked"
