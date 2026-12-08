"""#875 (M26 12.6, audit 3 S-5): every verdict prints its power line: how often its deflated-Sharpe test would pass
a rule with a true information ratio (or a book with a true Sharpe gain over SPY) of 0.5 a year. Printed, never
judged; config/gate_v3.yaml does not change."""
from __future__ import annotations

import math
import sys
from datetime import UTC, datetime

import numpy as np
import pandas as pd
import pytest

from kaibot.engine.config import ROOT
from kaibot.evaluation import gate_v3 as g3
from kaibot.evaluation import mtm
from kaibot.evaluation.metrics import norm_ppf

sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests" / "unit"))
import gate_v3_rescore as rescore  # noqa: E402
from test_gate_v3 import FINAL, IDX, judge  # noqa: E402
from test_gate_v3_1_books import entry, gate_with, reg, spy  # noqa: E402


def test_power_is_the_chance_the_measured_sharpe_clears_the_hurdle():
    se = math.sqrt(252 / 1930)
    assert mtm.dsr_power(0.5, 0.0, se, 0.9) == pytest.approx(0.5407, abs=1e-3)
    # at a true Sharpe exactly on the bar the test needs, the chance is one half
    bar = 0.3 + norm_ppf(0.9) * se
    assert mtm.dsr_power(bar, 0.3, se, 0.9) == pytest.approx(0.5)
    assert mtm.dsr_power(0.5, 1.0, se, 0.9) < mtm.dsr_power(0.5, 0.5, se, 0.9) < mtm.dsr_power(0.5, 0.0, se, 0.9)
    assert mtm.dsr_power(0.5, 0.0, 0.0, 0.9) is None and mtm.dsr_power(0.5, None, se, 0.9) is None


def test_power_matches_a_simulation_of_the_test():
    rng = np.random.default_rng(875)
    t, per, hurdle = 1000, 252, 0.4
    true_daily = mtm.POWER_IR / math.sqrt(per)
    passes = 0
    for _ in range(2000):
        r = rng.normal(true_daily * 0.01, 0.01, t)
        sr_ann = r.mean() / r.std(ddof=1) * math.sqrt(per)
        passes += mtm.norm_cdf((sr_ann - hurdle) / math.sqrt(per / (t - 1))) >= 0.9
    expect = mtm.dsr_power(mtm.POWER_IR, hurdle, math.sqrt(per / (t - 1)), 0.9)
    assert passes / 2000 == pytest.approx(expect, abs=0.03)


def test_the_sleeve_verdict_prints_its_power_line_and_the_marks_do_not_move():
    rep = judge()
    n4 = rep["marks"]["s4"]["numbers"]
    assert 0.0 <= n4["power"] <= 1.0 and n4["power_ir"] == 0.5
    page = g3.render_sleeve(rep)
    assert "- Power: a true information ratio of 0.5 a year would pass this test" in page
    assert "printed, never judged" in page


def test_the_book_verdict_prints_its_power_line():
    s = spy(11)
    acc = g3.Account(0.6 * s + 0.0003, s, costs=pd.Series(0.00001, index=IDX), universe="point_in_time")
    rep = g3.evaluate_book(gate_with({"core_book": entry("core")}), book="core_book", account=acc, sleeves={},
                           source=FINAL, registry=reg({"core_book": 6}),
                           first_run_at=datetime(2026, 11, 25, tzinfo=UTC), as_of=datetime(2026, 12, 1, tzinfo=UTC))
    ch = rep["marks"]["b2"]["numbers"]["chance"]
    assert 0.0 <= ch["power"] <= 1.0
    assert "- Power: a true Sharpe gain over SPY of 0.5 a year would pass this test" in g3.render_book(rep)


def test_the_rescore_prints_a_power_row_for_every_verdict():
    res = {"rows": [{"rule": "r1", "run": "core, point_in_time",
                     "gate_v3": {"marks": {"s4": {"numbers": {"configurations": 761, "power": 0.21}}}}}],
           "books": [{"book": "b1", "index_cap": "97%", "gate_v3": {
               "book_configurations": {"configurations": 18},
               "marks": {"b2": {"numbers": {"chance": {"power": 0.08}}}}}}]}
    out = "\n".join(rescore._power(res))
    assert "## Power of each verdict (printed, never judged)" in out
    assert "| r1 | core, point_in_time | 761 | 21% |" in out and "| b1 | index cap 97% | 18 | 8% |" in out


def test_the_config_shows_the_experiments_label_and_end_date():
    from datetime import date

    from kaibot.risk.profiles import load_multi_day_rules

    tm = load_multi_day_rules()["trend_momentum"]
    assert tm.experiment_ends_on == date(2027, 1, 31)
    assert tm.experiment_label and tm.experiment_label.startswith("Experiment:")
    assert tm.max_exposure_pct == {"conservative": 30.0, "balanced": 60.0, "aggressive": 100.0}, "caps unchanged"


@pytest.mark.parametrize("bad", ["experiment_ends_on: soon", "experiment_ends_on: 20270131", "experiment_label: ''"])
def test_a_bad_label_or_end_date_refuses_to_load(tmp_path, bad):
    from kaibot.risk.profiles import load_multi_day_rules

    text = (ROOT / "config" / "profiles.yaml").read_text()
    key = bad.split(":")[0]
    lines = [ln for ln in text.splitlines() if not ln.strip().startswith(key + ":")]
    out = "\n".join(lines).replace("      retire_drawdown_pct: {conservative: 13, balanced: 21, aggressive: 27}",
                                   "      retire_drawdown_pct: {conservative: 13, balanced: 21, aggressive: 27}\n"
                                   f"      {bad}", 1)
    f = tmp_path / "profiles.yaml"
    f.write_text(out + "\n")
    with pytest.raises(ValueError, match=key):
        load_multi_day_rules(f)


def test_decision_23_is_on_record():
    text = (ROOT / "docs" / "decisions" / "23_owner_research_decisions.md").read_text()
    for must in ("T-bill", "31 Jan 2027", "15:50", "one main pre-registered hypothesis per family",
                 "not on paper", "does not count as a pass", "new trial"):
        assert must.lower() in text.lower(), must
