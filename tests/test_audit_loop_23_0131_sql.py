"""Migration 0131 (audit loop, round 23, R23-APP-1): the evening plan names no buy while everything is to be sold.

The finding's order: Sell everything (or New run) is pressed after the close, the command waits for the open, and the rule's
decision of that evening is written meanwhile. The rows are those of 0124's tests; the order day is Wed 30 Dec 2026."""

# ruff: noqa: E501  (the SQL and the expected texts read best whole)
from __future__ import annotations

from pathlib import Path

import pytest
from test_notifications_run_0124_sql import AFTER, DAY, NEW_RUN, REMIND, decided, ev, of, status, tick, told
from test_push_notifications_sql import needs_pg, owner, psql  # noqa: F401  (the fixture that seeds the owner)

FILE = Path(__file__).resolve().parents[1] / "migrations" / "0131_the_plan_knows_what_you_asked.sql"
NIGHT = f"{DAY} 03:00:00+00"
SALE = "You asked kaibo to sell everything. While that waits, this run buys nothing."
NEW = "You asked for a new run: kaibo is to sell everything first. While that waits, this run buys nothing."
NONE = "Plan for Wed 30 Dec: no buys as it stands"


def ask(kind: str) -> str:
    return f"insert into kaibot.command (idempotency_key, kind) values ('k23-{kind}', '{kind}');"


DONE = f"update kaibot.command set applied_at = '{DAY} 14:31:00+00' where idempotency_key like 'k23-%';"


def words(*steps: str, cat: str = "plan") -> list[tuple[str, str]]:
    return [(m["title"], m["body"]) for m in told(*steps) if m["category"] == cat]


@needs_pg
@pytest.mark.parametrize(("kind", "says"), [("flatten_and_stop", SALE), ("new_run", NEW)])
@pytest.mark.parametrize("plan", [{"buys": ("NEE", "XOM")}, {"buys": ("NEE",), "sells": ("PFE",)}, {"buys": (), "sells": ("PFE",)}, {"buys": ()}])
def test_the_plan_says_what_was_asked_and_names_no_buy(kind, says, plan):
    """Also with nothing to buy or sell: "keeps all 2 stocks" was as wrong."""
    assert words(ask(kind), decided(**plan), tick(NIGHT)) == [(NONE, says)]
    assert words(status(":r1", "paused"), ask(kind), decided(**plan), tick(NIGHT)) == [(NONE, says)]  # not "until you resume"


@needs_pg
def test_refused_or_withdrawn_the_orders_of_the_plan_are_said_before_they_go_out():
    """The words were not false: they say what was asked and what holds while it waits."""
    msgs = told(ask("new_run"), decided(sells=("PFE",)), tick(NIGHT), DONE, tick(REMIND))
    assert of(msgs, "plan", "reminder") == [NONE, "Orders go out in 10 minutes: 1 sell, up to 1 buy"]
    assert of(told(ask("new_run"), decided(), tick(NIGHT), tick(REMIND)), "plan", "reminder") == [NONE]


@needs_pg
def test_a_run_that_is_over_sends_nothing_of_it():
    for st in ("stopped", "ended"):
        assert words(decided(), status(":r1", st), tick(NIGHT)) == [("No orders on Wed 30 Dec: the run has ended", "What its rule decided for that day is not sent.")]
    # a new run's own plan is a plan as always, beside a command that is done
    msgs = told(ask("new_run"), decided(), tick(NIGHT), DONE, status(":r1", "ended"), NEW_RUN, decided(("NVDA",), run=":r2", ts=f"{DAY} 15:31:00+00"), tick(f"{DAY} 15:32:00+00"))
    assert [(m["run"], m["title"], m["body"]) for m in msgs if m["category"] == "plan"] == [(1, NONE, NEW), (2, "Plan for Wed 30 Dec, 21:50 (15:50 ET)", "Buy up to 1 (NVDA).")]


@needs_pg
def test_without_such_a_command_nothing_changes():
    for other in ("", ask("flatten_and_stop") + DONE, ask("pause"), ask("set_level")):
        assert words(other, decided(sells=("PFE",)), tick(NIGHT)) == [("Plan for Wed 30 Dec, 21:50 (15:50 ET)", "Sell 1 (PFE), buy up to 1 (NEE).")], other
    assert words(status(":r1", "paused"), decided(), tick(NIGHT))[0][1] == "Buy up to 1 (NEE). Buying is paused: no buy goes out until you resume."


@needs_pg
@pytest.mark.parametrize(("kind", "why"), [("flatten_and_stop", "flatten and stop pending"), ("new_run", "new run pending: the old book is being sold")])
def test_a_buy_held_back_by_it_says_so_in_plain_words(kind, why):
    """The engine's own words (engine/commands.py `_flat_for_command`), as Activity says them (lib/planwords.ts)."""
    held = ev(f"{DAY} 20:50:12+00", "multi_day_orders", {"session": DAY, "sent": [], "withheld": [], "skipped": [["NEE", f"entries blocked: {why}"]]})
    steps = (ask(kind), decided(), held, tick(f"{DAY} 20:51:00+00"), tick(AFTER))
    assert words(*steps, cat="order") == [("Buy of NEE not sent", "Held back before sending: the holdings were being sold.")]
    assert "No planned orders" not in str(told(*steps))


@needs_pg
def test_nobody_may_call_them():
    fns = "array['kaibot.notify_handle(bigint, timestamptz)', 'kaibot.notify_held_words(text, text)']"
    assert psql(f"select has_function_privilege(r, f, 'execute') from unnest(array['anon', 'authenticated']) r, unnest({fns}) f;").split() == ["f"] * 4


def test_the_file():
    s = FILE.read_text().lower()
    assert not [w for w in ("delete from", "drop ", "truncate") if w in s]
    assert "set local lock_timeout = '5s';" in s and "lvl > 131" in s and "0131 needs 0130" in s
