"""Migration 0139 (audit loop, round 52): a trim that was held back while its stock was halted is called a sale (R52-PHONE-1), and the sale
of a part of a holding that was not filled is not promised for the next session (R52-PHONE-2)."""

# ruff: noqa: E501  (the SQL and the expected texts read best whole)
from __future__ import annotations

import json
from pathlib import Path

import pytest
from test_audit_loop_15_0126_sql import plan
from test_audit_loop_30_0133_sql import custom
from test_notifications_run_0124_sql import DAY, RULE, SEED, decided, ev, fill, sent, told
from test_push_notifications_sql import OWNER, needs_pg, owner, psql  # noqa: F401  (the fixture that seeds the owner)

FILE = Path(__file__).resolve().parents[1] / "migrations" / "0139_a_held_trim_is_a_sale.sql"
HALTED = "held: the stock is halted (the sale goes out once it trades again; never forced)"
TRIM = ["KO", 9, 8, "resize", "resize"]
SOON, END = "2026-12-30 21:22:00+00", "2026-12-30 21:26:00+00"


def held(why: str, sym: str = "KO") -> str:
    return ev(f"{DAY} 20:50:12+00", "multi_day_orders", {"session": DAY, "sent": [], "withheld": [], "skipped": [[sym, why]]})


def told_of(*steps: str) -> list[tuple[str, str]]:
    return [(m["title"], m["body"]) for m in told(*steps, *(f"select kaibot.notify_tick('{t}');" for t in (SOON, END))) if m["category"] in ("order", "summary")]


@needs_pg
def test_a_trim_whose_halt_ends_in_the_window_is_one_sale_and_all_is_filled():
    got = told_of(decided(()), plan([TRIM]), held(HALTED), sent(["KO"], "sell"), fill("KO", "sell"))
    assert [t for t, _ in got] == ["Sold 2 KO at $10.00", "Orders done: 1 sold, all filled"]


@needs_pg
@pytest.mark.parametrize("why", [HALTED, "the send window ended"])
def test_a_trim_that_is_not_sent_is_a_sale(why):
    assert told_of(decided(()), plan([TRIM]), held(why))[0][0] == "Sale of KO not sent"


@needs_pg
def test_a_buy_and_a_larger_holding_stay_a_buy_and_without_a_plan_the_reason_decides():
    for target in (["NEE", 0, 5, "buy", "rank"], ["NEE", 5, 9, "resize", "resize"]):
        assert told_of(decided(), plan([target]), held("the send window ended", "NEE"))[0][0] == "Buy of NEE not sent"
    assert told_of(decided(()), held(HALTED))[0][0] == "Sale of KO not sent"
    assert told_of(decided(()), plan([["KO", "x", None], "y", 3]), held("the send window ended"))[0][0] == "Buy of KO not sent"  # a plan that cannot be read: as before


def unfilled(purpose: str, filled: int, status: str = "expired") -> str:
    return ev(f"{DAY} 21:00:30+00", "multi_day_unfilled", {"session": DAY, "symbol": "KO", "side": "sell", "qty": 30, "filled": filled, "left": 30 - filled, "status": status,
              "purpose": purpose, "coid": f"kb1-{RULE}-KO-20261230-{purpose}-1"})


@needs_pg
@pytest.mark.parametrize("purpose", ["half_stop", "half_profit", "third_profit"])
def test_the_unfilled_sale_of_a_part_promises_nothing(purpose):
    assert told_of(decided(()), unfilled(purpose, 0))[0][1] == "The order expired at the close. kaibo judges the stock again after the close."
    coid = {"coid": f"kb1-{RULE}-KO-20261230-{purpose}-1", "purpose": purpose, "symbol": "KO", "side": "sell", "qty": 10, "px": 10}
    body = told_of(decided(()), ev(f"{DAY} 20:51:00+00", "multi_day_fill", coid), unfilled(purpose, 10))[0][1]
    assert body.startswith("20 not filled: the order expired at the close. The rest stays in the holding.") and "next session" not in body


@needs_pg
def test_a_whole_sale_keeps_its_promise():
    assert told_of(decided(()), unfilled("sell", 0))[0][1] == "The order expired at the close. kaibo tries again at the next session."


@needs_pg
def test_the_file_runs_twice_and_leaves_the_rights_as_they_were():
    fns = ("notify_handle(bigint, timestamptz)", "notify_order_text(kaibot.notify_order, text)")
    ask = "select jsonb_agg(array[has_function_privilege('anon', f, 'execute'), has_function_privilege('authenticated', f, 'execute'), has_function_privilege('service_role', f, 'execute')])::text from unnest(array[" + ", ".join(f"'kaibot.{f}'" for f in fns) + "]) f;"
    body = FILE.read_text().replace("\nbegin;\n", "\n", 1).replace("\ncommit;\n", "\n")
    before, after = (json.loads(x) for x in psql("begin;\n" + ask + body + body + ask + "\nrollback;").splitlines() if x.startswith("[["))
    assert before == after and [r[:2] for r in after] == [[False, False]] * 2


def pause(why: str = "month loss: 2% or more, no buys for the rest of the month", ts: str = "2026-12-30 02:56:12+00", block: str = "rule_pause") -> str:
    detail = json.dumps({"state": "active", "entry_block": block, "entry_block_why": why})
    return f"insert into kaibot.heartbeat (process, ts, detail) values ('engine', '{ts}', '{detail}') on conflict (process) do update set ts = excluded.ts, detail = excluded.detail;"


EVENING = "2026-12-30 02:56:12+00"  # the decision's own time: Tue 29 Dec, 21:56 in New York


def decision(sells=()) -> str:
    return ev(EVENING, "multi_day_decision", {"decides": True, "strategy": RULE, "session": "2026-12-29", "fill_session": DAY, "held": {"PFE": 1, "KO": 1},
              "sell": dict.fromkeys(sells, "rank"), "buy_candidates": ["NEE"]})


def plan_of(*steps: str) -> tuple[str, str]:
    [m] = [m for m in told(*steps, "select kaibot.notify_tick('2026-12-30 02:58:00+00');") if m["category"] == "plan"]
    return m["title"], m["body"]


PAUSED = "Your rule paused buying: the pot fell 2% or more this month."


@needs_pg
def test_the_evening_plan_names_no_buy_that_the_rules_own_limit_paused():
    """R53-WEB-1. The decision is of Tue 29 Dec, evening (New York), its orders go out on Wed 30 Dec."""
    title, body = plan_of(pause(ts=EVENING), decision())
    assert title.endswith(": no buys as it stands") and body.startswith(PAUSED)
    title, body = plan_of(pause(ts=EVENING), decision(("KO",)))
    assert body == f"Sell 1 (KO). {PAUSED}"
    assert "3 losing sales in a row." in plan_of(pause("losing sales: 3 in a row, no buys for 5 sessions", EVENING), decision())[1]


@needs_pg
@pytest.mark.parametrize("step", ["other", "before", "after"])
def test_only_the_check_in_of_that_evening_and_only_this_pause_count(step):
    beat = {"other": pause(ts=EVENING, block="daily_stop"), "before": pause(ts="2026-12-29 20:00:00+00"), "after": pause(ts="2026-12-30 20:57:30+00")}[step]
    assert plan_of(beat, decision()) == plan_of(decision())
    assert "buy up to" in plan_of(decision())[1].lower()


@needs_pg
def test_a_part_sale_keeps_the_promise_while_everything_is_to_be_sold():
    coid = {"coid": f"kb1-{RULE}-KO-20261230-half_stop-1", "purpose": "half_stop", "symbol": "KO", "side": "sell", "qty": 10, "px": 10}
    steps = (decided(()), ev(f"{DAY} 20:51:00+00", "multi_day_fill", coid), unfilled("half_stop", 10))
    ask = "insert into kaibot.command (idempotency_key, kind) values ('al52', 'flatten_and_stop');"
    assert "The rest stays in the holding." in told_of(*steps)[0][1]
    assert "The rest is sold at the next session." in told_of(*steps, ask)[0][1]


SIZES = " It may still adjust the sizes of its stocks at the close."


@needs_pg
def test_sizes_may_still_change_during_the_rules_own_pause():
    assert plan_of(pause(), decision())[1] == PAUSED + SIZES


LATER = "insert into kaibot.run_profile_version (profile_id, version, settings, idem, created_at) values (:p1, 2, '{}'::jsonb, 'own-2', '2026-12-30 01:00:00+00');"
OWN = {"level": "conservative", "month_loss_pct": 2, "max_names": 8}


def later(at="2026-12-30 01:00:00+00", **s) -> str:
    return LATER.replace("{}", json.dumps({**OWN, **s})).replace("2026-12-30 01:00:00+00", at)


@needs_pg
def test_a_limit_changed_since_the_close_is_in_force_at_the_next_open():
    """R54-PHONE-1: the check-in still speaks by the version of the session that closed."""
    assert plan_of(custom(**OWN), pause(), decision())[1] == PAUSED + SIZES
    assert plan_of(custom(**OWN), later(max_names=9), pause(), decision())[1] == PAUSED + SIZES  # another setting
    at = f"{DAY} 20:40:00+00"  # 15:40 in New York: the check-in already speaks by the new version
    assert page(custom(**OWN), later(month_loss_pct=9), pause(ts=at), decision())["limits"][0]["text"] == PAUSED[:-1]
    for new in ({"month_loss_pct": 9}, {"month_loss_pct": None}, {"week_loss_pct": 9}, {"losing_sales_max": 9}):
        assert "buy up to 1 (NEE)" in plan_of(custom(**OWN), later(**new), pause(), decision())[1].lower().replace("nee", "NEE")


def page(*steps: str) -> dict:
    out = psql("begin;\n" + SEED + "\n".join(steps) + f"\nset local test.uid = '{OWNER}'; set local role authenticated;\nselect public.kb_multiday_plan(:r1)::text;\nrollback;").splitlines()[-1]
    return json.loads(out)["rules"][0]


FULL = [{"why": "rule", "symbols": [], "text": "All places for stocks are taken"}]
AFTER = "2026-12-30 03:30:00+00"  # after the decision, before the open


@needs_pg
def test_all_places_taken_is_said_in_the_evening_too():
    """R54-WEB-2: two stocks held, two places, nothing sold: the push says "Nothing to sell or buy"."""
    two = custom(**{**OWN, "max_names": 2})
    assert page(two, decision())["limits"] == FULL == page(two, later(AFTER, max_names=1), decision())["limits"]
    assert plan_of(two, decision())[0].startswith("Nothing to sell or buy")
    assert page(two, decision(("KO",)))["limits"] == [] == page(custom(**OWN), decision())["limits"]
    assert page(two, later(AFTER, max_names=3), decision())["limits"] == []  # raised after the decision: in force at the open


@needs_pg
def test_a_custom_rule_may_hold_more_than_thirty():
    held = {f"S{i}": 1 for i in range(30)}
    dec = decision().replace('{"PFE": 1, "KO": 1}', json.dumps(held))
    assert page(custom(**{**OWN, "max_names": 40}), dec)["limits"] == [] and page(dec)["limits"] == FULL == page(custom(**{**OWN, "max_names": 30}), dec)["limits"]
    assert "Buy up to 1 (NEE)" in plan_of(custom(**{**OWN, "max_names": 40}), dec)[1]


@needs_pg
def test_the_evening_plan_names_what_the_rules_own_stop_sells():
    stop = lambda **p: ev(EVENING, "multi_day_price_exit", {"strategy": RULE, "session": "2026-12-29", "fill_session": DAY, "sell": {"PFE": "stop_loss"}, **p})  # noqa: E731
    assert page(decision(("KO",)), stop())["sell"] == [{"symbol": "KO", "why": "rank"}, {"symbol": "PFE", "why": "stop_loss"}]
    for other in ({"fill_session": "2026-12-29"}, {"session": "2026-12-28"}, {"strategy": "other"}, {"sell": None}, {"sell": {}, "sell_part": {"PFE": "half_stop"}}):
        assert page(decision(("KO",)), stop(**other))["sell"] == [{"symbol": "KO", "why": "rank"}]
