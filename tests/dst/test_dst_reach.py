"""Audit 3, T-9 (#865): the reach check of the per-PR seeds (tests/dst/reach.py), and the path it was written for.

The `dst` workflow's seeds write what they reached; `reach.py check` fails a change after which no seed reaches a
required path. #807's path (the watchdog closes a position whose buy is not booked yet, the engine books both later)
had no seed in 1-600: the generator now draws its ingredients on a tenth of the seeds (`WATCHDOG_CLOSE_SHARE`, its own
stream), and the delay is DROP_MINUTES' longest. The done-when: with the 1500-minute delay removed from the menu the
path is not reached, and the check fails.
"""

from __future__ import annotations

import json

import pytest
import reach
from scenarios import quiet
from test_822_split_and_failsafe_sale import FAILSAFE_CLOSE
from world import D1, D2, KNOWN, WATCHDOG_CLOSE_SHARE, Outage, Scenario, et, run_scenario, run_seed

from kaibot.broker import faulty
from kaibot.broker.faulty import Forced

# Audit 6 (E36-2 #1539, E36-7 #1544): many of these worlds rest a fail-safe stop on the live rule, which the
# fail-safes no longer place (and the engine now cancels at its next sync): they run in the world they were written
# for (tests/conftest.py `failsafes_before_audit6`); the new behaviour: tests/test_audit6_e36_2_e36_7_failsafe_rule.py
pytestmark = pytest.mark.usefixtures("failsafes_before_audit6")

REACH_SEED = 20  # a summer seed of the per-PR range drawn into the path (also 12, 178)


def test_the_per_pr_seeds_draw_the_watchdog_close():
    drawn = [s for s in range(1, 201) if Scenario.from_seed(s).forced]
    assert len(drawn) >= 200 * WATCHDOG_CLOSE_SHARE * 0.6, drawn
    assert REACH_SEED in drawn
    assert not any(Scenario.from_seed(s, liveness=True).forced for s in drawn[:10])  # the ordinary mode only


def test_the_hand_written_case_reaches_the_path():
    res = run_scenario(FAILSAFE_CLOSE)
    assert "watchdog_close_unbooked" in reach.reached(res.stats, res.trace), res.report()


def test_a_seed_reaches_the_path_and_without_the_long_delay_the_check_fails(tmp_path, monkeypatch):
    res = run_seed(REACH_SEED)
    assert res.ok, res.report()
    assert "watchdog_close_unbooked" in reach.reached(res.stats, res.trace), res.report()
    # the done-when: the long activity delay taken out of the menu
    monkeypatch.setattr(faulty, "DROP_MINUTES", tuple(m for m in faulty.DROP_MINUTES if m < 1500))
    res = run_seed(REACH_SEED)
    got = reach.reached(res.stats, res.trace)
    assert "watchdog_close_unbooked" not in got
    reach.write(str(tmp_path), f"seed-{REACH_SEED}", res.stats, res.trace)
    counts, missing = reach.table([json.loads(p.read_text()) for p in tmp_path.glob("*.json")])
    assert "watchdog_close_unbooked" in missing and counts["watchdog_close_unbooked"] == 0
    assert reach.main(["check", str(tmp_path)]) == 1


def test_the_check_passes_when_every_path_is_reached(tmp_path):
    reach.write(str(tmp_path), "all", {"fault_kinds": list(reach.FAULT_KINDS), "watchdog_acts": 1, "kills": 1,
                                       "pauses": 1, "mac_sleeps": 1, "tick_errors": 1, "lease_lost": 0,
                                       "book_stop": "band", "close_checks": ["7b"], "kept": ["x"],
                                       "host": ["halt", "halt_feed", "clock_back"], "journal_write_fails": 1,
                                       "corporate_actions": ["symbol_change", "stock_merger"], "dividends": 1},
                [r'08-04 15:59:07 watchdog: {"state": "engine_stale", "closed": ["B"]}',
                 "08-05 09:31:07 journal 174 fill coid=kb1-trend_momentum-B-20260803-buy-1 activity=a side=buy"])
    summary = tmp_path / "summary.md"
    assert reach.main(["check", str(tmp_path), "--summary", str(summary)]) == 0
    assert "| watchdog_close_unbooked | 1 |" in summary.read_text()
    assert reach.main(["check", str(tmp_path / "none")]) == 1  # no seed wrote anything: a failure, not a pass


def test_the_carry_does_not_buy_back_a_name_a_fail_safe_sold():
    """#989 (fixed by #987), found by the path above (seeds 113, 164, 171): D2's decision still wants B, whose D1 buy
    is unbooked when the watchdog closes it over D2's close; D3's carry-over must not buy B again before the next
    decision."""
    assert 989 not in KNOWN
    res = run_scenario(quiet({D1: ("B",), D2: ("B",)}, watchdog=True,
                             outages=(Outage(et(D2, "15:58"), 2, kill=False),),
                             forced=(Forced("fill_dropped", "|B|buy", 1500),)))
    assert res.ok, res.report()
    assert "watchdog_close_unbooked" in reach.reached(res.stats, res.trace), res.report()


@pytest.mark.parametrize("seed", [113, 164, 171])
def test_the_seeds_that_found_989_pass(seed):
    res = run_seed(seed)
    assert res.ok, res.report()
