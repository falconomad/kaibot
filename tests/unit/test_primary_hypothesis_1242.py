"""#1242 (audit 4 R-3): decision 23 row 3, "one primary hypothesis per family, judged at N = 1", in the gate code
and in a pre-registration field.

On main @ f3c6770 there was no `primary` anywhere in gate_v3.py, prereg.py or gate_v3.yaml: the next pre-registered
momentum rule naming its primary hypothesis would have been deflated by the family's 761 configurations (IR needed
1.61) instead of N = 1 (0.46), contradicting the decision record."""

from __future__ import annotations

import subprocess
import sys
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from kaibot.engine.config import ROOT
from kaibot.evaluation import gate_v3 as g3
from kaibot.evaluation import prereg
from kaibot.evaluation.trials import Registry

sys.path.insert(0, str(ROOT / "tests" / "unit"))
from test_gate_v3 import GATE, RULE, judge, sleeve  # noqa: E402
from test_gate_v3 import prereg as make_prereg  # noqa: E402
from test_prereg import filled, git, put  # noqa: E402

FIRST_RUN = datetime(2026, 11, 25, tzinfo=UTC)


def big_family(n=761) -> Registry:
    rows = tuple({"trial_id": f"t{i}", "strategy": RULE, "n_trials": 1 if i else n - 5,
                  "metrics": {"daily_active_sharpe_ann": 0.1 + 0.01 * (i % 7)}} for i in range(6))
    return Registry(rows, ("test",), 0)


def primary(declared=datetime(2026, 11, 1, tzinfo=UTC)):
    return replace(make_prereg(), primary=True, primary_declared_at=declared)


def test_the_field_reads_true_false_or_unsaid():
    assert prereg.primary_of("- **Primary hypothesis:** true, the family's one test\n") is True
    assert prereg.primary_of("- **Primary:** `yes`\n") is True
    assert prereg.primary_of("- **Primary hypothesis:** false\n") is False
    assert prereg.primary_of("- **Primary hypothesis:** maybe\n") is None
    assert prereg.primary_of("no such line") is None
    # the last line wins, so an amendment can declare it (and the commit time then decides whether it counts)
    assert prereg.primary_of("- **Primary:** false\n\n## Amendment 1\n\n- **Primary:** true\n") is True
    assert "- **Primary hypothesis:** <<true or false" in (ROOT / "docs" / "prereg" / "TEMPLATE.md").read_text()


def test_a_declared_primary_is_judged_at_n_1_and_an_exploratory_run_at_the_family():
    acc = sleeve(0.02, noise=0.002)
    explo = judge(acc, registry=big_family())["marks"]["s4"]["numbers"]
    assert explo["configurations"] == 761 and not explo["primary_hypothesis"]
    assert explo["primary_why"] == "its pre-registration names no primary hypothesis"
    prim = judge(acc, registry=big_family(), prereg=primary(), primaries=[RULE])["marks"]["s4"]
    n = prim["numbers"]
    assert n["configurations"] == 1 and n["family_configurations"] == 761 and n["primary_hypothesis"]
    assert prim["limit"]["trials"] == "1 (primary hypothesis)"
    assert n["hurdle"] < explo["hurdle"] and n["dsr"] > explo["dsr"] and n["power"] > explo["power"]


def test_hindsight_two_primaries_or_no_committed_line_stay_exploratory():
    late = g3.primary_status(GATE, RULE, primary(datetime(2026, 11, 26, tzinfo=UTC)), FIRST_RUN, [RULE])
    assert not late["primary"] and "hindsight" in late["why"]
    two = g3.primary_status(GATE, RULE, primary(), FIRST_RUN, [RULE, "mom_12_1_band"])
    assert not two["primary"] and "more than one primary" in two["why"]
    unseen = g3.primary_status(GATE, RULE, primary(None), FIRST_RUN, [RULE])
    assert not unseen["primary"] and "committed" in unseen["why"]
    assert g3.primary_status(GATE, RULE, primary(), None, [RULE])["primary"]  # no run logged yet: before it
    assert g3.primary_status(GATE, RULE, primary(), FIRST_RUN, [RULE])["primary"]
    s4 = judge(sleeve(0.02), registry=big_family(), prereg=primary(datetime(2026, 11, 26, tzinfo=UTC)),
               primaries=[RULE])["marks"]["s4"]["numbers"]
    assert s4["configurations"] == 761 and "hindsight" in s4["primary_why"]


def test_the_declaration_time_is_the_first_commit_that_says_true(tmp_path: Path):
    git(tmp_path, "init", "-q")
    line = "- **Primary hypothesis:** "
    base = filled("my_rule").replace(line + "Filled in for the test.", line + "false")
    put(tmp_path, "my_rule", base)
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "prereg", "--date", "2026-11-01T10:00:00+00:00")
    p = prereg.load("my_rule", tmp_path)
    assert p.primary is False and p.primary_declared_at is None
    put(tmp_path, "my_rule", base + "\n## Amendment 1 (2026-11-02)\n\n- **Primary hypothesis:** true\n")
    git(tmp_path, "commit", "-qam", "primary")
    p = prereg.load("my_rule", tmp_path)
    head = subprocess.run(["git", "-C", str(tmp_path), "log", "-1", "--format=%cI"], capture_output=True,
                          text=True).stdout.strip()
    assert p.primary is True and p.primary_declared_at == datetime.fromisoformat(head)
    assert p.summary()["primary"] is True


def test_no_committed_pre_registration_declares_a_primary_yet_so_no_verdict_moves():
    assert all(g3.family_primaries(GATE, f) == [] for f in GATE.families)


# ---------------------------------------------------------------- engine audit A1-D3: the family's figure beside it


def test_a_primary_verdict_prints_the_family_figure_and_its_earlier_relatives_and_judges_neither():
    acc = sleeve(0.02, noise=0.002)
    fam = [r for r in GATE.families[GATE.family_of(RULE)]["rules"] if r != RULE]
    active = {"metrics": {"daily_active_sharpe_ann": 0.1}, "n_trials": 10}
    rows = [*big_family().rows,
            {"trial_id": "a", "strategy": fam[0], "ts": "2026-11-01T10:00:00+00:00", **active},
            {"trial_id": "b", "strategy": fam[0], "ts": "2026-12-20T10:00:00+00:00", **active},
            {"trial_id": "me", "strategy": RULE, "ts": "2026-12-01T10:00:00+00:00", **active}]
    reg = Registry(tuple(rows), ("test",), 0)
    rep = judge(acc, registry=reg, prereg=primary(), primaries=[RULE])
    n = rep["marks"]["s4"]["numbers"]
    explo = judge(acc, registry=reg)
    e = explo["marks"]["s4"]["numbers"]
    assert n["configurations"] == 1 and (n["family_dsr"], n["family_hurdle"]) == (e["dsr"], e["hurdle"])
    assert n["relatives_configurations_before"] == 10  # the relative's later row did not come first
    assert "family_dsr" not in e
    text = g3.render_sleeve(rep)
    assert "For information, not judged: against all 791 configurations of its family" in text
    assert "10 configurations of related rules came before this rule's first run." in text
    assert "For information, not judged" not in g3.render_sleeve(explo)
