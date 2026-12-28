"""Migration 0143 (audit loop, round 72): a decision made up a day late is told with the limits and the pause of the day its orders go out."""

# ruff: noqa: E501  (the SQL and the expected texts read best whole)
from __future__ import annotations

from pathlib import Path

import pytest
from test_audit_loop_30_0133_sql import COST, book, custom, put, rules, tick, words
from test_audit_loop_52_0139_sql import OWN, PAUSED, later, pause
from test_notifications_run_0124_sql import DAY, ev
from test_push_notifications_sql import RULE, needs_pg, owner  # noqa: F401  (the fixture that seeds the owner)

FILE = Path(__file__).resolve().parents[1] / "migrations" / "0143_a_late_plan_knows_its_day.sql"
MISSED, NEXT = "2027-01-20", "2027-01-21"
HELD = "COST is not bought while stocks are 54% of the pot and the limit is 30%."
BUYS = "Buy up to 1 (COST)."


def late(at: str = f"{NEXT}T14:31:00+00:00") -> list[str]:
    """The decision for Wed 20 Jan (level Steady, stocks over its limit), made up on Thu 21 Jan at 09:31 in New York."""
    [dec] = put("level", upto="2027-01-19T22", since="2027-01-19T21")
    assert dec.count("2027-01-19T21:00:07+00:00") >= 1
    return [*book("level"), dec.replace("2027-01-19T21:00:07+00:00", at)]


def raised(day: str, level: str = "aggressive") -> str:
    return f"insert into kaibot.segment (run_id, level, from_session, policy_hash) values (:r1, '{level}', '{day}', 'x');"


def nothing(note: str = "'no decision'") -> str:
    return ev(f"{MISSED} 20:50:07+00", "multi_day_plan", {"strategy": RULE, "session": MISSED, "targets": [], "note": note.strip("'")})


def body(*steps: str) -> str:
    [m] = [w for w in words(*steps, tick(NEXT, "09:32")) if w[0] == "plan"]
    return m[2]


@needs_pg
def test_the_level_of_the_day_the_orders_go_out_counts():
    """R72-WEB-1. The missed day's own level says nothing about it."""
    assert HELD in body(*late())
    assert BUYS in body(*late(), raised(NEXT)) and HELD not in body(*late(), raised(NEXT))
    assert HELD in body(*late(), raised("2027-01-22"))  # in force one day later still
    lowered = [raised(MISSED), raised(NEXT, "conservative")]
    assert HELD in body(*late(), *lowered)
    assert rules(*late(), raised(NEXT))["limits"] == [] and rules(*late())["limits"][0]["why"] == "stocks"


@needs_pg
@pytest.mark.parametrize(("at", "held"), [(f"{MISSED}T20:56:00+00:00", True), (f"{MISSED}T20:57:00+00:00", False), (f"{NEXT}T20:46:00+00:00", False)])
def test_a_decision_in_time_for_its_day_keeps_that_days_limits(at, held):
    """The send window of a day ends three minutes before its close."""
    got = rules(*late(at), raised(NEXT))
    assert bool(got["limits"]) is held


@needs_pg
def test_the_week_of_the_sizes_stays_that_of_the_decision():
    """Made up after a weekend, its orders go out in the other week."""
    [dec] = put("level", upto="2027-01-19T22", since="2027-01-19T21")
    pairs = {}
    for fill, at in (("2027-01-15", "2027-01-19T14:31:00+00:00"), ("2027-01-22", "2027-01-25T14:31:00+00:00")):
        x = dec.replace("2027-01-19T21:00:07+00:00", at).replace('"fill_session": "2027-01-20"', f'"fill_session": "{fill}"')
        pairs[fill] = rules(*book("level"), x)["limits"][0].get("resize", False)
    assert pairs == {"2027-01-15": True, "2027-01-22": False}


def missed(at: str = "2026-12-31 14:31:00+00") -> str:
    return ev(at, "multi_day_decision", {"decides": True, "strategy": RULE, "session": "2026-12-29", "fill_session": DAY, "held": {"PFE": 1, "KO": 1}, "sell": {}, "buy_candidates": ["NEE"]})


def said(*steps: str) -> str:
    [m] = [w for w in words(*steps, "select kaibot.notify_tick('2026-12-31 14:33:00+00');") if w[0] == "plan"]
    return m[2]


@needs_pg
def test_the_rules_own_pause_of_that_day_counts():
    """R72-PHONE-1: the check-in of the morning the decision is made up."""
    beat = pause(ts="2026-12-31 14:31:30+00")
    assert PAUSED in said(custom(**OWN), beat, missed())
    assert PAUSED not in said(custom(**OWN), missed())
    # its limit was changed during the missed day: the check-in after the open already speaks by the new one
    assert PAUSED in said(custom(**OWN), later(at=f"{DAY} 18:00:00+00", month_loss_pct=1.5), beat, missed())


@needs_pg
def test_a_day_without_a_decision_is_not_explained_by_a_limit():
    """R72-WEB-2: a sale did not go out either, and no limit holds a sale."""
    got = words(*late(), nothing(), tick(NEXT, "09:32"))
    assert not [w for w in got if w[0] == "summary"]
    assert ("summary", "No orders went out", f"Wed 20 Jan. {COST}") in words(*late(), nothing("market weak"), tick(NEXT, "09:32"))


@needs_pg
def test_cash_aside_limits_the_stocks_of_an_own_rule():
    """R73-WEB-1: the engine takes the smaller of "In stocks overall" and what "Cash aside" leaves (risk/gate.py)."""
    [dec] = put("level", upto="2027-01-19T22", since="2027-01-19T21")

    def got(**s) -> list:
        return rules(*book("level"), custom(level="aggressive", **s), dec)["limits"]
    held = [{"why": "stocks", "symbols": ["COST"], "pct": 54, "max": 50}]
    assert got(max_exposure_pct=100, min_cash_pct=50) == got(max_exposure_pct=50, min_cash_pct=0) == got(max_exposure_pct=50) == held
    assert got(max_exposure_pct=30, min_cash_pct=50)[0]["max"] == 30
    for aside in (0, 3, 40, None):
        assert got(max_exposure_pct=100, min_cash_pct=aside) == []


def test_the_file_changes_two_functions_and_no_rights():
    text = FILE.read_text().lower()
    assert "if lvl > 143 then" in text and "0143 needs 0142" in text and text.rstrip().endswith("commit;")
    assert not any(w in text for w in ("drop ", "truncate", "alter ", "grant ", "revoke ", "delete from"))
    assert text.count("create or replace function") == 2
