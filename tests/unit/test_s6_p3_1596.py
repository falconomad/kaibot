"""Audit 6, area S, P3 checklist #1596: S6-10 (Gate A asks of the earliest run), S6-12 (the M4 gate's deflated
Sharpe keeps the 1/(T-1) floor and the lost rows), S6-13 (the GBM rule's control at its own cost model)."""

from __future__ import annotations

import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np

from kaibot.engine.config import ROOT
from kaibot.evaluation import gate_report as gr
from kaibot.evaluation.trials import Registry

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_gate_v3_amendment1 as a1  # noqa: E402

# ---------------------------------------------------------------- S6-10


def test_s6_10_gate_a_asks_of_the_earliest_logged_run_not_of_now():
    """The scripts pass this run's time as `first_run_at`, so "committed before the first run" was always true.
    A logged run before the pre-registration's commit (23 Nov 2026) now makes it false."""
    rows = tuple({**r, "ts": "2026-11-30T00:00:00+00:00"} for r in a1.registry().rows)
    early = Registry(rows + ({"trial_id": "early", "strategy": a1.RULE, "n_trials": 1,
                              "ts": "2026-11-20T12:00:00+00:00"},), ("test",), 0)
    now = datetime(2026, 12, 17, tzinfo=UTC)
    rep = a1.judge(a1.evidence_gate(), a1.sleeve(0.03), registry=early, first_run_at=now)
    assert rep["gate_a"]["committed_before_first_run"] is False
    assert any("not shown to be committed before the first run" in r for r in rep["provisional_reasons"])
    ok = a1.judge(a1.evidence_gate(), a1.sleeve(0.03), registry=Registry(rows, ("test",), 0), first_run_at=now)
    assert ok["gate_a"]["committed_before_first_run"] is True


def test_s6_10_the_book_asks_of_its_earliest_logged_run_too():
    early = Registry(({"trial_id": "b0", "strategy": "core_book", "n_trials": 1,
                       "ts": "2026-11-20T12:00:00+00:00"},), ("test",), 0)
    rep = a1.book(a1.book_gate(), {a1.RULE: "pass"}, registry=early)
    assert rep["gate_a"]["committed_before_first_run"] is False


# ---------------------------------------------------------------- S6-12


def _dsr(n_configurations: int, trials: dict | None = None) -> float:
    rng = np.random.default_rng(1596)
    t0 = datetime(2026, 1, 5, 15, tzinfo=UTC)
    trades, sessions = [], []
    for i in range(120):
        day = t0 + timedelta(days=i)
        trades.append({"strategy": "dip_reversal", "entry_ts": day.isoformat(),
                       "exit_ts": (day + timedelta(hours=2)).isoformat(), "pnl_usd": float(rng.normal(2, 20))})
        sessions.append({"session": day.date().isoformat(), "spy_ret": float(rng.normal(0.0004, 0.01))})
    rep = gr.evaluate(gr.Bar.load(ROOT), strategies=["dip_reversal"], trades=trades, sessions=sessions,
                      random_days=[], starts=[{"ts": "2026-01-01T00:00:00+00:00", "fingerprint": "fp"}],
                      fingerprint_now="fp", amount=5000.0, dd_cap_pct=12.0, trials=trials,
                      n_configurations=n_configurations)
    return rep["strategies"]["dip_reversal"]["criteria"]["deflated_sharpe"]["value"]


def test_s6_12_with_no_logged_sharpes_the_hurdle_still_grows_with_the_configurations():
    """With fewer than two logged Sharpes V was 0, so the hurdle was 0 for any number of configurations."""
    assert _dsr(10_000) < _dsr(1)
    assert _dsr(10_000, {"dip_reversal": [0.01]}) < _dsr(1, {"dip_reversal": [0.01]})


def test_s6_12_the_m4_gate_counts_the_lost_rows():
    src = (ROOT / "src" / "kaibot" / "evaluation" / "gate_report.py").read_text()
    assert "n_configurations=reg.counted_configurations" in src


# ---------------------------------------------------------------- S6-13


def test_s6_13_the_gbm_control_is_priced_at_the_rules_cost_model():
    src = (ROOT / "scripts" / "trend_momentum_gbm.py").read_text()
    call = src[src.index("mc.exposure_matched_control("):]
    call = call[:call.index(")\n")]
    assert "costs=costs_for(a.cost_model)" in call
    assert 'control["cost_model"] = a.cost_model' in src
