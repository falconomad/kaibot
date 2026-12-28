"""Migration 0142 (audit loop, round 66, R66-PHONE-1): a plan notification held by quiet hours says what holds when they end.

And R67-WEB-1: "Orders done" of "Sell everything" waits for all of it.
The rows are those of 0124's tests: decided on Wed 30 Dec 2026 at 03:56 Berlin, quiet until 07:00."""

# ruff: noqa: E501  (the SQL and the expected texts read best whole)
from __future__ import annotations

import json
from pathlib import Path

import pytest
from test_audit_loop_23_0131_sql import DONE, NEW, NONE, SALE, ask
from test_audit_loop_30_0133_sql import custom, rules, words
from test_audit_loop_50_0137_sql import NOW as USUAL_WEAK
from test_audit_loop_50_0137_sql import weak
from test_notifications_run_0124_sql import AFTER, DAY, decided, ev, fill, of, sent, status, tick, told
from test_push_notifications_sql import RULE, needs_pg, owner  # noqa: F401  (the fixture that seeds the owner)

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
    gone = "update kaibot.notify_delivery set status = 'sent', attempts = 1;"
    assert plan(QUIET, decided(), tick(NIGHT), gone, since, tick(MORNING)) == [(USUAL, BUY)]


@needs_pg
def test_its_delivery_is_the_same_one_and_still_due():
    probe = ("do $$ begin if (select count(*) from kaibot.notify_delivery d join kaibot.notify_message m on m.id = d.message_id where m.category = 'plan' "
             f"and d.status = 'pending' and d.not_before = '{MORNING}') <> 1 or (select count(*) from kaibot.notify_delivery) <> 1 then raise exception 'deliveries'; end if; end $$;")
    assert plan(QUIET, decided(), tick(NIGHT), status(":r1", "paused"), tick(MORNING), probe) == [(USUAL, PAUSED)]


@needs_pg
def test_a_plan_that_cannot_be_worked_out_again_keeps_its_words():
    broken = "alter table kaibot.notify_send add constraint k66 check (strategy = 'none') not valid;"
    assert plan(QUIET, decided(), tick(NIGHT), status(":r1", "paused"), broken, tick(MORNING)) == [(USUAL, BUY)]


def flat(sym: str, ts: str = f"{DAY} 15:31:00+00") -> str:
    return ev(ts, "multi_day_fill", {"symbol": sym, "side": "sell", "qty": 2, "px": 10, "coid": f"kb1-{RULE}-{sym}-20261230-flatten-1", "purpose": "flatten"})


@needs_pg
@pytest.mark.parametrize("kind", ["flatten_and_stop", "new_run"])
def test_the_summary_of_sell_everything_waits_for_all_of_it(kind):
    soon, later = f"{DAY} 15:40:00+00", f"{DAY} 15:50:00+00"
    done = lambda *s: of(told(ask(kind), *s), "summary")  # noqa: E731
    assert done(flat("PFE"), tick(soon)) == []  # KO is halted: the engine names no order for it
    assert done(flat("PFE"), tick(soon), tick(AFTER)) == ["Orders done: 1 sold, not everything is sold yet"]
    assert done(flat("PFE"), tick(soon), flat("KO", f"{DAY} 15:45:00+00"), DONE, tick(later), tick(AFTER)) == ["Orders done: 2 sold, all filled"]


@needs_pg
def test_so_does_the_summary_of_a_run_that_reached_its_own_end_line():
    """R68-WEB-1: the engine sells there without a command; its book says whether anything is left."""
    end, kept = ev(f"{DAY} 15:30:00+00", "multi_day_book_ended", {"own_line": True}), lambda n: ev(f"{DAY} 15:32:00+00", "positions_rewritten", {"sleeves": n})
    day = lambda *s: of(told(*s, tick(f"{DAY} 15:40:00+00")), "summary")  # noqa: E731
    assert day(end, flat("PFE"), kept(1)) == []
    assert of(told(end, flat("PFE"), kept(1), tick(f"{DAY} 15:40:00+00"), tick(AFTER)), "summary") == ["Orders done: 1 sold, not everything is sold yet"]
    assert day(end, flat("PFE"), kept(1), kept(0)) == day(end, flat("PFE")) == day(flat("PFE"), kept(1)) == ["Orders done: 1 sold, all filled"]


@needs_pg
def test_the_summary_of_every_other_send_is_as_before():
    say = lambda *s: of(told(*s, tick(f"{DAY} 21:05:00+00")), "summary")  # noqa: E731
    assert say(flat("PFE")) == say(ask("flatten_and_stop") + DONE, flat("PFE")) == ["Orders done: 1 sold, all filled"]
    # asked after the usual sales went out: those are done
    assert say(sent(("PFE",), "sell"), fill("PFE", "sell"), ask("flatten_and_stop")) == ["Orders done: 1 sold, all filled"]


@needs_pg
def test_hold_half_says_that_every_stock_is_held_at_half_its_size():
    """R70-PHONE-1: "nothing to sell" and "may still adjust the sizes" stood on the evening before half of every stock was sold."""
    text = "The market is weak: your rule holds every stock at half its size and buys nothing new"
    half = custom(market_action="hold_half", market_filter=True)
    said = lambda *s: words(*s, f"select kaibot.notify_tick('{NIGHT}');")[0][2]  # noqa: E731
    assert said(half, weak()) == f"{text}. It may still adjust the sizes of its stocks at the close."
    assert said(half, weak(["PFE"])) == f"Sell 1 (PFE). {text}."
    assert rules(half, weak())["limits"] == [{"why": "rule", "symbols": [], "text": text}]
    assert said(half, weak(held={})) == said(custom(market_action="stop_buying"), weak(held={})) == USUAL_WEAK
    assert said(custom(market_action="stop_buying"), weak()).startswith(USUAL_WEAK)
    assert "is weak" not in said(half, decided())


def changed(at: str, **s) -> str:
    return f"insert into kaibot.run_profile_version (profile_id, version, settings, idem, created_at) values (:p1, 2, '{json.dumps(s)}'::jsonb, 'own-2', '{at}');"


@needs_pg
def test_a_rule_changed_since_that_days_open_is_not_the_one_it_was_decided_with():
    """R71-WEB-1: the engine decides with the version in force at 09:30 in New York; a later one is taken from the next session."""
    half, stop = {"market_action": "hold_half", "market_filter": True}, {"market_action": "stop_buying", "market_filter": True}
    says = lambda first, then, at: "half its size" in words(custom(**first), changed(at, **then), weak(), f"select kaibot.notify_tick('{NIGHT}');")[0][2]  # noqa: E731
    noon, before = "2026-12-29 17:00:00+00", "2026-12-29 14:00:00+00"
    assert [says(half, stop, noon), says(stop, half, noon)] == [True, False]
    assert [says(half, stop, before), says(stop, half, before)] == [False, True]


@needs_pg
def test_a_late_decision_says_it_on_the_page_too():
    """R71-PHONE-1: that order day has an empty plan with the note "no decision", written before the decision was made up."""
    none = ev(f"{DAY} 20:50:00+00", "multi_day_plan", {"session": DAY, "targets": [], "note": "no decision"})
    late = weak().replace("2026-12-30 02:56:12+00", "2026-12-31 14:31:00+00")
    for steps in ((late,), (none, late)):
        assert "half its size" in rules(custom(market_action="hold_half", market_filter=True), *steps)["limits"][0]["text"]
    assert rules(none, late)["limits"] == [{"why": "weak", "symbols": []}]


def test_the_file_changes_four_functions_and_no_rights():
    text = FILE.read_text().lower()
    assert "if lvl > 142 then" in text and "0142 needs 0141" in text and text.rstrip().endswith("commit;")
    assert not any(w in text for w in ("drop ", "truncate", "alter ", "grant ", "revoke "))
    assert text.count("create or replace function") == 4 and text.count("delete from") == 2
