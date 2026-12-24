"""Decision 33 (engine audit A1-D2): S3's second random control. Each random portfolio is also played with its names
sized by their own volatility, and the lower of the two percentiles is judged."""

from __future__ import annotations

import re
import sys
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

from kaibot.engine.config import ROOT
from kaibot.evaluation import gate_v2 as g2
from kaibot.evaluation import gate_v3 as g3
from kaibot.evaluation import random_control as rc

GATE = g3.GateV3.load(ROOT)
RULE, RUNS = "trend_momentum", 2000


# ---------------------------------------------------------------- the weights


def test_the_weights_are_one_risk_unit_a_name_at_the_same_total():
    w = rc.own_volatility_weights([0.10, 0.02], [0.04, 0.01])
    assert w == pytest.approx([0.024, 0.096]) and w[0] * 0.04 == pytest.approx(w[1] * 0.01)


def test_the_cap_binds_and_its_surplus_goes_to_the_others():
    assert rc.own_volatility_weights([0.1, 0.1, 0.1], [0.001, 0.01, 0.02], cap=0.15) == pytest.approx(
        [0.15, 0.10, 0.05])
    assert rc.own_volatility_weights([0.2, 0.2], [0.01, 0.01], cap=0.15) == pytest.approx([0.15, 0.15])


@pytest.mark.parametrize("bad", [np.nan, 0.0, -1.0, np.inf])
def test_a_name_without_a_volatility_keeps_its_weight(bad):
    assert rc.own_volatility_weights([0.1, 0.05, 0.05], [bad, 0.01, 0.01]) == pytest.approx([0.1, 0.05, 0.05])


def test_random_weights_keep_the_total_and_never_exceed_the_cap():
    rng = np.random.default_rng(1)
    for _ in range(200):
        n = int(rng.integers(1, 12))
        w, v = rng.uniform(0.005, 0.06, n), rng.lognormal(-4, 0.8, n)
        out = rc.own_volatility_weights(w, v, 0.15)
        assert out.max() <= 0.15 + 1e-9
        assert out.sum() == pytest.approx(min(w.sum(), 0.15 * n))


# ---------------------------------------------------------------- the control


def no_skill(reps: int, seed: int):
    """A rule that draws its names at random and sizes them by 1 / volatility; entries of 1 to 5 names a session."""
    rng = np.random.default_rng(seed)
    first, second = [], []
    for _ in range(reps):
        t_n, m, hold = 400, 120, 20
        vol = 0.018 * np.exp(0.6 * rng.standard_normal(m))
        r = 0.0004 + vol * rng.standard_normal((t_n, m))
        slots, names = [], []
        for t in range(0, t_n - hold, 4):
            n = int(rng.integers(2, 6))
            pick = rng.choice(m, n, replace=False)
            slots += [rc.Slot(t, hold - 1, float(0.0025 / vol[j])) for j in pick]
            names += pick.tolist()

        def sim(sel, own=False, slots=slots, r=r, vol=vol, t_n=t_n):
            out, w = np.zeros(t_n), np.array([s.weight for s in slots])
            ent = np.array([s.entry for s in slots])
            sel = np.asarray(sel)
            if own:
                for t in np.unique(ent):
                    k = ent == t
                    w[k] = rc.own_volatility_weights(w[k], vol[sel[k]])
            for s, j, x in zip(slots, sel, w, strict=True):
                if j >= 0:
                    out[s.entry:s.entry + s.hold + 1] += r[s.entry:s.entry + s.hold + 1, j] * x
            return out

        c = rc.matched_random_control(sim(names), slots, lambda _t, m=m: np.arange(m), sim, runs=39, seed=2,
                                      simulate_own_volatility=lambda s, sim=sim: sim(s, True))
        first.append(c.percentile)
        second.append(c.own_volatility_percentile)
    return float(np.mean(first)), float(np.mean(second))


def test_a_no_skill_volatility_sized_rule_is_flattered_by_the_copied_weights_and_not_by_its_own():
    first, second = no_skill(60, 33)
    assert first > 57  # the defect: it should be 50
    assert abs(second - 50) < abs(first - 50) and second < first


def test_the_first_control_does_not_change_when_the_second_runs():
    rng = np.random.default_rng(5)
    r = rng.normal(0, 0.01, (60, 20))
    slots = [rc.Slot(t, 9, 0.2) for t in range(0, 50, 5) for _ in range(3)]

    def sim(sel):
        out = np.zeros(60)
        for s, j in zip(slots, sel, strict=True):
            out[s.entry:s.entry + 10] += 0.2 * r[s.entry:s.entry + 10, j]
        return out

    a = rc.matched_random_control(r[:, 0], slots, lambda _t: np.arange(20), sim, runs=25, seed=7).to_dict()
    b = rc.matched_random_control(r[:, 0], slots, lambda _t: np.arange(20), sim, runs=25, seed=7,
                                  simulate_own_volatility=lambda s: 2 * sim(s) - 0.001).to_dict()
    new = {k for k in b if k.startswith("own_volatility")}
    assert {k: v for k, v in a.items() if k not in new} == {k: v for k, v in b.items() if k not in new}
    assert all(a[k] is None for k in new) and all(b[k] is not None for k in new)


def test_the_replayed_engine_control_reports_both_and_judges_the_lower():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_core_pit import I0, POL, N, raw_market

    from kaibot.replay import multiday_core as mc

    panel, stocks = raw_market()
    m = mc.Market.from_panel(panel, stocks, "SPY")
    spec = mc.VERSIONS["trend_momentum"]
    book, rule = m.run(POL, spec, I0, N - 1)
    c = mc.exposure_matched_control(m, POL, spec, book, rule, I0, N - 1, runs=9, seed=3)
    ov = c["own_volatility"]
    assert c["sharpe_percentile"] == min(c["sharpe_percentile_copied_weights"], ov["sharpe_percentile"])
    assert c["sharpe_p_value"] == pytest.approx(max(c["sharpe_p_value"], ov["p_value"]))
    assert c["matched"] and ov["committed_exposure_gap_pts"]["mean"] <= mc.EXPOSURE_TOLERANCE_PTS
    # the slots of one draw: the same sessions and the same money a session, other weights
    slots = mc.matched_schedule(book, rule, m.raw)
    sel = rc.draw_selection([rc.Slot(s.entry, s.exit - s.entry, s.weight) for s in slots],
                            lambda e: np.flatnonzero(m.signals.ok[e - 1]), np.random.default_rng(1))
    new = mc.own_volatility_slots(slots, sel, m.signals, POL.max_position_pct / 100)
    assert [(s.entry, s.exit, [r for r, _ in s.resizes]) for s in new] == [
        (s.entry, s.exit, [r for r, _ in s.resizes]) for s in slots]
    a = mc.committed_exposure([s.events() for s in slots], I0, N - 1)
    b = mc.committed_exposure([s.events() for s in new], I0, N - 1)
    assert np.abs(a - b).mean() < 0.02 and any(x.weight != y.weight for x, y in zip(slots, new, strict=True))


# ---------------------------------------------------------------- the gate


OLD = datetime(2026, 12, 9, tzinfo=UTC)  # a run made before the second control


def control(copied=99.95, own=None) -> dict:
    c = {"kind": "exposure_matched", "runs": RUNS, "matched": True, "pool": "candidate_pool",
         "sharpe_percentile": copied, "sharpe_p_value": rc.p_from_percentile(copied, RUNS)}
    if own is not None:
        c["own_volatility"] = {"sharpe_percentile": own, "p_value": rc.p_from_percentile(own, RUNS)}
    return c


def test_s3_judges_the_lower_percentile_and_never_the_higher():
    one = g3.s3(GATE, RULE, control(99.95, 90.0))
    n = one["numbers"]
    assert (n["percentile"], n["percentile_copied_weights"], n["percentile_own_volatility"]) == (90.0, 99.95, 90.0)
    assert n["p_value"] == pytest.approx(rc.p_from_percentile(90.0, RUNS))
    for a in (50.0, 90.0, 99.9, 100.0):
        for b in (40.0, 95.0, 100.0):
            with_, without = (g3.s3(GATE, RULE, c, run_at=OLD) for c in (control(a, b), control(a)))
            assert with_["numbers"]["p_value"] >= without["numbers"]["p_value"]
            assert not (with_["met"] and not without["met"])


def test_a_later_run_without_the_second_control_is_unknown_and_an_older_one_is_read_as_before():
    day = datetime(2026, 12, 24, tzinfo=UTC)
    m = g3.s3(GATE, RULE, control(), run_at=day)
    assert m["met"] is None and "decision 33" in m["why"]
    assert g3.s3(GATE, RULE, control(100.0, 100.0), run_at=day)["met"] is not None
    old = g3.s3(GATE, RULE, control(), run_at=datetime(2026, 12, 9, tzinfo=UTC))
    assert old["met"] is not None and old["numbers"]["percentile"] == 99.95


def test_a_run_without_a_date_needs_the_second_control():
    m = g3.s3(GATE, RULE, control())
    assert m["met"] is None and "not known" in m["why"] and "decision 33" in m["why"]
    assert g3.s3(GATE, RULE, control(100.0, 100.0))["met"] is not None


@pytest.mark.parametrize(("run_at", "asks"), [("2026-12-09T20:00:00Z", False), ("2026-12-24T00:00:00Z", True),
                                              (None, True), ("last week", True)])
def test_holm_asks_for_the_second_control_too(run_at, asks):
    src = dict(g3.final_requires(GATE, "sleeve")) | {"run_at": run_at}
    p, why = g3.holm_input(GATE, RULE, control(), src, 0)
    assert p is not None and any("decision 33" in w for w in why) is asks and len(why) == int(asks)
    assert g3.holm_input(GATE, RULE, control(99.9, 99.9), src, 0)[1] == []


def test_the_rules_first_run_is_not_this_runs_date(monkeypatch):
    """A run whose own date is not stated was read with the date of the rule's first logged run: an old one."""
    seen = []
    real = g3.s3
    monkeypatch.setattr(g3, "s3", lambda *a: seen.append(a[-1]) or real(*a))
    idx = pd.bdate_range("2018-01-01", periods=300)
    r = pd.Series(np.linspace(-0.01, 0.011, 300), index=idx)
    acc = g3.Account(r, r * 0.5, exposure=r * 0 + 0.5, costs=r * 0, control=control())
    g3.evaluate_sleeve(GATE, rule=RULE, account=acc, first_run_at=datetime(2026, 11, 1, tzinfo=UTC), source={})
    assert seen == [None]


def test_gate_v2_mark_3_reads_the_lower_one_too():
    gate = g2.GateV2.load(ROOT)
    r = {"percentile": 97.0, "percentile_simulated": 96.0, "runs": 500, "matched": True}
    assert g2.mark_3(gate, r)["met"] is True
    assert g2.mark_3(gate, {**r, "own_volatility_percentile": 80.0})["met"] is False
    assert g2.mark_3(gate, {**r, "own_volatility_percentile": 99.0})["numbers"]["percentile_used"] == 96.0


@pytest.mark.parametrize("change", [{"judged_control": "copied_weights"}, {"judged_control": None},
                                    {"own_volatility_from": date(2027, 6, 1)}, {"own_volatility_from": None}])
def test_the_loader_refuses_a_looser_setting(change):
    cfg = yaml.safe_load((ROOT / "config" / "gate_v3.yaml").read_text())
    cfg["sleeve"]["s3_control"].update(change)
    with pytest.raises(ValueError, match="decision 33"):
        g3.GateV3.from_bytes(yaml.safe_dump(cfg).encode())


def test_the_record_names_the_gate_it_replaces_and_the_job():
    text = (ROOT / "docs" / "decisions" / "33_second_random_control.md").read_text()
    assert f"\nconfig/gate_v3.yaml sha256: `{GATE.sha}`" in text and "proposed to the owner" in text
    job = re.search(r"^re-score job: `([^`]+)`$", text, re.M).group(1)
    assert job in (ROOT / "ops" / "runner" / "queue.yaml").read_text()
    assert "docs/decisions/33_second_random_control.md" in GATE.cfg["amended_by"]
