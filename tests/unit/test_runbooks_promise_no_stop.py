"""Audit 8, T9-1 (#2089): since #1867 no fail-safe places a stop for a rule that is registered without one. The two
runbooks beside failsafe.md, drills.md and outage_drill.md (those: #2081) must not promise one."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from kaibot.engine import failsafe

OPS = Path(__file__).resolve().parents[2] / "docs" / "ops"
PROMISES = ("emergency stop 10% below", "with an emergency stop each", "covered while the engine is away",
            "stops rest at the broker; the watchdog")


@pytest.mark.parametrize("name", ["paper_start.md", "recovery.md"])
def test_no_stop_is_promised_for_a_silent_engine(name):
    assert not failsafe.wants_stop("trend_momentum")  # when this changes, the documents change with it
    text = re.sub(r"\s+", " ", (OPS / name).read_text())
    assert [p for p in PROMISES if p in text] == []
    assert "Nothing sells or stops the held shares until the engine is back" in text
