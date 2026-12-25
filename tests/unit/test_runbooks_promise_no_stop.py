"""Audit 8, T9-1 (#2089): since #1867 no fail-safe places a stop for a rule that is registered without one. The two
runbooks beside failsafe.md, drills.md and outage_drill.md (those: #2081) must not promise one."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from kaibot.engine import failsafe

ROOT = Path(__file__).resolve().parents[2]
OPS = ROOT / "docs" / "ops"
PROMISES = ("emergency stop 10% below", "with an emergency stop each", "covered while the engine is away",
            "stops rest at the broker; the watchdog", "keep their stop", "keep protecting open positions",
            "keeps protecting the positions", "keep their broker-held stops", "keep only their broker-held stops",
            "the broker-held stops stay", "the stops stay at the broker", "(already the multi-day design)")


@pytest.mark.parametrize("name", ["paper_start.md", "recovery.md", "run_engine.md"])
def test_no_stop_is_promised_for_a_silent_engine(name):
    assert not failsafe.wants_stop("trend_momentum")  # when this changes, the documents change with it
    text = re.sub(r"\s+", " ", (OPS / name).read_text())
    assert [p for p in PROMISES if p in text] == []
    assert "Nothing sells or stops the held shares until the engine is back" in text


def test_r4_ops_3_no_runbook_or_script_comment_promises_one():
    """Audit loop R4-OPS-3: the sentence stood in five more places. Every page, and what the scripts print or say.
    `migrations_pending.md` and the incidents tell what was true on their day."""
    files = [p for p in OPS.glob("*.md") if p.name != "migrations_pending.md"]
    files += [*(ROOT / "scripts").glob("*.sh"), *(OPS / "linux").iterdir(), ROOT / "README.md", ROOT / "compose.yaml"]
    # a comment or a banner that goes on over the next line reads as one sentence
    said = {p.name: re.sub(r"\s+", " ", re.sub(r"\s*!*\n\s*(#|!!)?\s*", " ", p.read_text())) for p in files}
    assert {n: [w for w in PROMISES if w in t] for n, t in said.items() if any(w in t for w in PROMISES)} == {}


def test_r4_ops_3_recovery_names_the_newest_restore_that_passed():
    text = re.sub(r"\s+", " ", (OPS / "recovery.md").read_text())
    assert "No restore drill is recorded" not in text and "drill_records/2026-12-24-restore.md" in text
