"""Migration 0137 (audit loop, R50-WEB-1): a decision taken while the market is weak names no buy, and now says why: in the plan, the
reminder and the summary, and to the pages (`limits` of kb_multiday_plan; apps/web/src/auditloop50.dom.test.tsx reads them)."""

# ruff: noqa: E501  (the SQL and the expected texts read best whole)
from __future__ import annotations

import json
from pathlib import Path

import pytest
from test_audit_loop_15_0126_sql import plan
from test_audit_loop_30_0133_sql import rules, words
from test_notifications_run_0124_sql import AFTER, REMIND, RULE, decided, ev, fill, sent
from test_push_notifications_sql import needs_pg, owner, psql  # noqa: F401  (the fixture that seeds the owner)

FILE = Path(__file__).resolve().parents[1] / "migrations" / "0137_a_weak_market_is_said.sql"
WEAK = [{"why": "weak", "symbols": []}]
NOW, WAS = "The market is weak: the rule buys nothing new.", "The market was weak: the rule bought nothing new."
DAY = "2026-12-30"


def weak(sells=(), flag: object = True, held: dict | None = None) -> str:
    return ev("2026-12-30 02:56:12+00", "multi_day_decision", {"decides": True, "strategy": RULE, "session": "2026-12-29", "fill_session": DAY, "held": {"PFE": 1, "KO": 1} if held is None else held,
              "sell": dict.fromkeys(sells, "rank"), "buy_candidates": [], "buy": [], "risk_off": flag})


@needs_pg
def test_a_week_with_only_a_sale_says_why_nothing_is_bought_in_every_text():
    got = words(weak(["PFE"]), f"select kaibot.notify_tick('{REMIND}');", plan(), sent(["PFE"], "sell"), fill("PFE", "sell"), f"select kaibot.notify_tick('{AFTER}');")
    assert [k for k, _, _ in got] == ["plan", "reminder", "summary"]
    assert got[0][2] == f"Sell 1 (PFE). {NOW}"
    assert got[1][2].endswith(f"Sell PFE. {NOW}")
    assert WAS in got[2][2]


@needs_pg
def test_a_week_with_nothing_to_do_says_it_in_the_plan_and_sends_no_reminder():
    assert words(weak(), f"select kaibot.notify_tick('{REMIND}');") == [
        ("plan", "Plan for Wed 30 Dec: no buys as it stands", f"{NOW} It may still adjust the sizes of its stocks at the close.")]  # 0138 (R51-WEB-1)


@needs_pg
@pytest.mark.parametrize(("held", "says"), [({}, ""), ({"KO": 1}, " It may still adjust the size of its stock at the close.")])
def test_0138_the_sizes_are_named_only_with_stocks_held(held, says):
    assert words(weak(held=held), f"select kaibot.notify_tick('{REMIND}');")[0][2] == NOW + says


@needs_pg
def test_the_pages_get_it_before_and_after_the_orders():
    assert rules(weak(["PFE"]))["limits"] == WEAK
    assert rules(weak(["PFE"]), plan())["limits"] == WEAK                          # an engine that wrote no `sizing`
    assert rules(weak(["PFE"]), plan(sizing={"left_out": {}}))["limits"] == WEAK


@needs_pg
@pytest.mark.parametrize("flag", [False, None, "x", {"a": 1}])
def test_a_decision_without_it_is_told_of_as_before(flag):
    assert rules(weak(["PFE"], flag))["limits"] == []
    assert words(weak(["PFE"], flag), f"select kaibot.notify_tick('{REMIND}');")[0][2] == "Sell 1 (PFE)."
    assert rules(decided())["limits"] == []


@needs_pg
def test_the_file_runs_twice_and_leaves_the_rights_as_they_were():
    fns = ("plan_known(bigint)", "plan_limits(bigint, jsonb, boolean)", "limit_words(jsonb, boolean)")
    ask = "select jsonb_agg(array[has_function_privilege('anon', f, 'execute'), has_function_privilege('authenticated', f, 'execute'), has_function_privilege('service_role', f, 'execute')])::text from unnest(array[" + ", ".join(f"'kaibot.{f}'" for f in fns) + "]) f;"
    body = FILE.read_text().replace("\nbegin;\n", "\n", 1).replace("\ncommit;\n", "\n")
    assert json.loads(psql("begin;\n" + body + body + ask + "\nrollback;").splitlines()[-1]) == [[False, False, False]] * 3
