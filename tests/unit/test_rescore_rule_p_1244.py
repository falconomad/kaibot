"""#1244 (audit 4 R-5): the re-score's pass 1 never takes a superseded run's or a variant's p-value for a rule.

On main @ f3c6770 the families table showed the 489-key engine run of 23 Nov (p 0.0725, superseded by #812) for
`trend_momentum` instead of its 9 Dec re-run (0.2184), and `weekly_fall_rebound_20`'s p (0.2714) for
`weekly_fall_rebound` (0.2554)."""

from __future__ import annotations

import sys

from kaibot.engine.config import ROOT
from kaibot.evaluation import gate_v3 as g3
from kaibot.evaluation import results

sys.path.insert(0, str(ROOT / "scripts"))
import gate_v3_rescore as rs  # noqa: E402

GATE = g3.GateV3.load(ROOT)
P = {"engine_balanced_trend_momentum_pit_20261123T130025.json": 0.0725,
     "engine_balanced_trend_momentum_pit_20261209T145654.json": 0.2184,
     "oneshots_weekly_fall_rebound_20261130T093109.json|weekly_fall_rebound_20": 0.2714,
     "oneshots_weekly_fall_rebound_20261130T093109.json|weekly_fall_rebound": 0.2554}


def row(report, rule, set_, run_at, **meta):
    return results.Row(report=report, set=set_, rule=rule, label=f"{rule}|base|1x|cap100", role="base",
                       neighbour=None, cost=1.0, daily_file=None, control=None,
                       meta={"universe_mode": "point_in_time", "run_at": run_at, **meta})


OLD = row("engine_balanced_trend_momentum_pit_20261123T130025.json", "trend_momentum", "engine_core",
          "2026-11-23T13:00:25+00:00")
NEW = row("engine_balanced_trend_momentum_pit_20261209T145654.json", "trend_momentum", "engine_core",
          "2026-12-09T14:56:54+00:00")
WFR = row("oneshots_weekly_fall_rebound_20261130T093109.json", "weekly_fall_rebound", "oneshots",
          "2026-11-30T09:31:09+00:00")
WFR20 = row("oneshots_weekly_fall_rebound_20261130T093109.json", "weekly_fall_rebound_20", "oneshots",
            "2026-11-30T09:31:09+00:00", report_rule="weekly_fall_rebound")


def check(why=("fill is 'not stated', Holm needs 'at_1550'",)):
    def f(name, r):
        p = P.get(r.report) or P[f"{r.report}|{r.rule}"]
        return p, list(why)
    return f


def test_a_superseded_run_and_a_variant_are_never_the_rules_p():
    assert rs.not_the_rules_p(GATE, OLD) == "Superseded by #812"
    assert rs.not_the_rules_p(GATE, NEW) is None
    assert rs.gate_rule(GATE, WFR20) == "weekly_fall_rebound"
    assert rs.not_the_rules_p(GATE, WFR20).startswith("variant weekly_fall_rebound_20 of weekly_fall_rebound")
    assert rs.not_the_rules_p(GATE, WFR) is None


def test_the_greyed_figure_is_the_current_base_runs():
    # the old run sorts first (same evidence rank, label tie): before #1244 it was taken
    rule_p, greyed = rs.pick_rule_p(GATE, [OLD, NEW, WFR20, WFR], check())
    assert rule_p == {}
    assert greyed["trend_momentum"]["p"] == 0.2184 and greyed["trend_momentum"]["report"] == NEW.report
    assert greyed["weekly_fall_rebound"]["p"] == 0.2554
    assert greyed["weekly_fall_rebound"]["label"].startswith("weekly_fall_rebound|")


def test_a_superseded_or_variant_row_that_met_final_requires_never_enters_holm():
    rule_p, greyed = rs.pick_rule_p(GATE, [OLD, WFR20], check(why=()))
    assert rule_p == {} and greyed == {}
    rule_p, _ = rs.pick_rule_p(GATE, [OLD, NEW, WFR20, WFR], check(why=()))
    assert rule_p == {"trend_momentum": 0.2184, "weekly_fall_rebound": 0.2554}
