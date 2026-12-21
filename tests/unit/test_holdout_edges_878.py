"""M26 ticket 12.9 (#878; audit 3 S-15, S-16, D-16, D-20): the hold-out's loose edges, said or closed.

The runner's end-date check is in test_runner_holdout_end.py, the wider guard scan in test_holdout.py, the minute
bars' split basis (D-13) in test_daily_store.py."""

from __future__ import annotations

import sys

import yaml

from kaibot.engine.config import ROOT
from kaibot.evaluation import holdout as ho

sys.path.insert(0, str(ROOT / "scripts"))
import calibrate_index_costs  # noqa: E402
import run_config_replays  # noqa: E402


def test_a_final_look_is_one_script_call():
    o = {"id": "x.final", "rule": "r", "purpose": "final_check", "scripts": ["a.py"], "max_runs": 1,
         "decided_by": "Product", "decided_on": "2027-02-01", "reason": "one look"}
    raw = {"version": 1, "holdout_from": "2025-01-01", "research_window_end": "2024-12-31", "openings": [o]}
    assert ho.from_bytes(yaml.safe_dump(raw).encode()).openings[0].max_runs == 1
    example = (ROOT / "config" / "holdout.yaml").read_text()
    assert "#     max_runs: 1 " in example and "max_runs: 12" not in example


def test_the_what_if_replays_say_they_read_the_hold_out():
    # S6-9 (#1596): the design window now ends before the hold-out, so its rows carry no label; a window that
    # reached it would still say so
    assert run_config_replays.holdout_label(("2025-02-01", "2026-06-30")) == {"holdout_read": True,
                                                                              "holdout_from": "2025-01-01"}
    assert run_config_replays.holdout_label(run_config_replays.DESIGN) == {}
    assert run_config_replays.holdout_label(("2020-01-01", "2024-12-31")) == {}


def test_the_index_cost_bucket_is_labelled_hold_out_derived():
    page = (ROOT / "docs" / "research" / "results" / "index_cost_calibration.md").read_text()
    assert calibrate_index_costs.HOLDOUT_NOTE in page and "Hold-out-derived" in calibrate_index_costs.HOLDOUT_NOTE
    assert "hold-out-derived" in (ROOT / "scripts" / "spy_cost_rerun.py").read_text()


def test_decision_15_carries_its_erratum():
    text = (ROOT / "docs" / "decisions" / "15_engine_v3.md").read_text()
    i = text.index("## 11. Stakeholder decision 13 Nov 2026")
    erratum = text[i:text.index("### The decision", i)]
    for phrase in ("Erratum (M26 ticket 12.9, #878", "research_harness", "Cost model: v1", "464 sessions",
                   "core_balanced_trend_momentum_pit_20261113T084508.json", "8.28%"):
        assert phrase in erratum, phrase


def test_the_research_hindsight_conventions_are_written_down():
    text = (ROOT / "docs" / "research" / "results" / "HOW_TO.md").read_text()
    assert "## Known hindsight conventions of the research runs (#878" in text
    assert "excluded_split_basis" in text and "five IVV cross-check dates" in text
