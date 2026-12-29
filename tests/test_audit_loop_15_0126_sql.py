"""Migration 0126 (audit loop, R15-APP-1, -4, -6): a broker that could not be read is not called a difference, and buys that a Custom
rule's own limit or a small pot left out are said: in the reminder, in the summary and in kb_multiday_plan. The events and
heartbeats are the engine's own (SimBroker, app_proofs of round 15), moved to Wed 30 Dec 2026."""

# ruff: noqa: E501  (the SQL and the expected texts read best whole)
from __future__ import annotations

import re
from pathlib import Path

import pytest
from test_notifications_run_0124_sql import (
    AFTER,
    DAY,
    NEW_RUN,
    REMIND,
    RULE,
    beat,
    decided,
    ev,
    fill,
    sent,
    status,
    tick,
    told,
)
from test_push_notifications_sql import needs_pg, owner, psql  # noqa: F401  (the fixture that seeds the owner)

FILE = Path(__file__).resolve().parents[1] / "migrations" / "0126_why_nothing_was_bought.sql"
UNREAD = {"kind": "unavailable", "symbol": None, "error": "TimeoutError: The read operation timed out", "offset": None}
DIFF = {"kind": "quantity", "symbol": "NEE", "ledger": 5, "broker": 4, "offset": -1}
SMALL = "Not bought: COST, LLY. One share costs more than the rule puts in a stock with this pot."
PAUSE = "Your rule had paused buying: its limit for a week's loss was reached."


def plan(targets=(), left=(), run=":r1", **p) -> str:
    sizing = {"sizing": {"left_out": {"unaffordable": list(left)}}} if left else {}
    return ev(f"{DAY} 20:50:07+00", "multi_day_plan", {"session": DAY, "decided": "2026-12-29", "note": None, "skipped": len(left), "targets": list(targets), **sizing, **p}, run)


def said(cat: str, *steps: str) -> list[tuple[str, str]]:
    return [(m["title"], m["body"]) for m in told(*steps) if m["category"] == cat]


@needs_pg
@pytest.mark.parametrize(("code", "more", "why"), [
    ("account_unread", {"entry_block_why": "account could not be read: TimeoutError: x"}, "The paper account could not be read"),
    ("session_start_incomplete", {"entry_block_why": "session start incomplete: tried again every minute"}, "The start of the day is not finished"),
    ("reconcile_difference", {"reconcile": {"ok": False, "diffs": [UNREAD]}}, "The books could not be compared with the broker"),
    ("reconcile_difference", {"reconcile": {"ok": False, "diffs": [UNREAD, DIFF]}}, "The books and the broker differ"),
    ("reconcile_difference", {"reconcile": {"ok": False, "diffs": [UNREAD], "more": 3}}, "The books and the broker differ"),
    ("reconcile_difference", {"reconcile": {"ok": False, "diffs": "x"}}, "The books and the broker differ"),
    ("account_restricted", {"entry_block_why": "the paper account is restricted: trading_blocked"}, "Alpaca restricts the paper account"),
    ("shorting_on", {"entry_block_why": "shorting is on at the paper account"}, "Shorting is on in the paper account"),
    ("rule_pause", {"entry_block_why": "week loss: 1% or more, no buys for the rest of the week"}, "Your rule paused buying: the pot fell 1% or more this week"),
    ("rule_pause", {"entry_block_why": "month loss: 2.5% or more, no buys for the rest of the month"}, "Your rule paused buying: the pot fell 2.5% or more this month"),
    ("rule_pause", {"entry_block_why": "losing sales: 3 in a row, no buys for 5 sessions"}, "Your rule paused buying: 3 losing sales in a row"),
    ("rule_pause", {"entry_block_why": "week loss"}, "Your rule paused buying"), ("rule_pause", {}, "Your rule paused buying")])
def test_the_reminder_names_what_holds_the_buys(code, more, why):
    # ("no buys" since 0127, R16-ENGINE-1: two stocks are held, and their sizes may still be adjusted)
    assert said("reminder", decided(), beat(code, **more), tick(REMIND)) == [
        ("Buying is stopped: no buys as it stands", f"Planned for 21:50 (15:50 ET): buy NEE. {why}. Nothing is bought unless that ends before then.")]


@needs_pg
def test_a_broker_that_could_not_be_read_is_not_a_difference():
    def blocked(*diffs) -> list[tuple[str, str]]:
        return said("safety", ev(f"{DAY} 14:31:00+00", "reconcile_blocked", {"when": "startup", "ok": False, "diffs": list(diffs), "accepted": [], "action": "new buys stopped until the books agree"}), tick(f"{DAY} 14:32:00+00"))
    assert blocked(UNREAD) == [("The broker could not be read: new buys wait", "kaibo could not compare its books with the broker. It tries again every 15 minutes while it runs. Sales still go out.")]
    for real in ((DIFF,), (UNREAD, DIFF), ()):
        assert blocked(*real) == [("Books differ from the broker: new buys stopped", "new buys stopped until the books agree")]


@needs_pg
def test_a_send_with_nothing_to_buy_says_why_once():
    small = [decided(("COST", "LLY")), tick(REMIND), plan(left=("COST", "LLY"))]
    assert said("summary", *small, tick(f"{DAY} 21:20:00+00")) == []
    assert said("summary", *small, tick(AFTER), tick(f"{DAY} 21:40:00+00"), tick("2026-12-31 21:40:00+00")) == [("No orders went out", f"Wed 30 Dec. {SMALL}")]
    assert said("summary", decided(), plan(paused="week_loss"), tick(AFTER)) == [("No orders went out", f"Wed 30 Dec. {PAUSE}")]
    assert said("summary", decided(), plan(left=("COST", "LLY"), paused="week_loss"), tick(AFTER)) == [("No orders went out", f"Wed 30 Dec. {PAUSE} {SMALL}")]


@needs_pg
@pytest.mark.parametrize("steps", [
    [decided()],  # no plan was reported: nothing is known
    [decided(), plan()],  # a plan that left nothing out
    [decided(), plan([["NEE", 0, 5, "buy", 5]], left=("COST",))],  # it had an order, and the send broke off: not explained by it
    [decided(()), plan(left=("COST",))],  # no buy was announced
    [decided(), plan(left=("COST",)), status(":r1", "ended")],
    [NEW_RUN, decided(), plan(left=("COST",), run=":r2")],  # another run's plan
    [decided(), plan(paused="holiday", sizing="x")],  # a shape that is not known
])
def test_it_never_guesses(steps):
    assert said("summary", *steps, tick(AFTER)) == []


@needs_pg
def test_the_summary_says_what_was_left_out_too():
    did = [decided(sells=("PFE",)), sent(("PFE",), "sell"), fill("PFE", "sell")]
    assert said("summary", *did, plan([["PFE", 2, 0, "sell", "rank"]]), tick(AFTER)) == [("Orders done: 1 sold, all filled", "Wed 30 Dec. Activity has each order.")]
    assert said("summary", *did, plan([["PFE", 2, 0, "sell", "rank"]], paused="week_loss"), tick(AFTER)) == [("Orders done: 1 sold, all filled", f"Wed 30 Dec. {PAUSE} Activity has each order.")]
    assert said("summary", *did, plan([["PFE", 2, 0, "sell", "rank"]], left=("COST", "PFE", "LLY")), tick(AFTER)) == [("Orders done: 1 sold, all filled", f"Wed 30 Dec. {SMALL} Activity has each order.")]
    assert said("summary", *did, plan([["PFE", 2, 0, "sell", "rank"]], paused="losing_sales"), tick(AFTER))[0][1] == "Wed 30 Dec. Your rule had paused buying: its limit of losing sales in a row was reached. Activity has each order."


@needs_pg
def test_the_plan_says_it_to_the_pages():
    from test_tape_multiday_fills_sql import _ev, tape

    dec = _ev("2026-12-30 02:56:12+00", {"strategy": RULE, "session": "2026-12-29", "decides": True, "fill_session": DAY, "sell": {}, "buy_candidates": ["COST"]}, typ="multi_day_decision")

    def got(p: dict) -> tuple:
        [r] = tape([dec, _ev(f"{DAY} 20:50:07+00", {"strategy": RULE, "session": DAY, "targets": [["KO", 3, 0, "sell", "rank"]], **p}, typ="multi_day_plan")], ["public.kb_multiday_plan(:r1)"])
        return r["rules"][0]["paused"], r["rules"][0]["unaffordable"]
    assert got({}) == (None, [])
    assert got({"paused": "month_loss", "sizing": {"left_out": {"unaffordable": ["COST", "KO"]}}}) == ("month_loss", ["COST"])  # KO has its own order
    assert got({"paused": {"why": "x"}, "sizing": {"left_out": {"unaffordable": "COST"}}}) == (None, [])


@needs_pg
def test_nobody_but_the_notifier_calls_the_helpers():
    for fn in ("notify_unread(jsonb)", "plan_pause(jsonb)", "plan_unaffordable(jsonb)", "plan_left_out(bigint, text, date)", "notify_due(timestamptz)", "notify_buying_stopped(timestamptz)"):
        for role in ("anon", "authenticated"):
            assert psql(f"select has_function_privilege('{role}', 'kaibot.{fn}', 'execute');") == "f", (fn, role)


def test_nothing_is_dropped_and_the_page_says_the_same_words():
    sql = FILE.read_text()
    assert not re.search(r"\b(drop|delete|truncate)\b", re.sub(r"--[^\n]*", "", sql), re.I)
    page = (FILE.parents[1] / "apps/web/src/lib/planwords.ts").read_text()
    for words in ("Your rule had paused buying: its limit ", "for a week's loss", "for a month's loss", "of losing sales in a row", "One share costs more than the rule puts in a stock with this pot."):
        assert words.replace("'", "''") in sql and words in page, words
