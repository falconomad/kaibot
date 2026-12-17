"""Audit 6 S6-33 (#1597): mark S3's random portfolios of an engine verdict are simulated by the research harness
(`replay.multiday.Engine`, `multiday_core.exposure_matched_control`), not by the engine with SimBroker. The engine
report said so in a caveat; gate v3's own page did not. It now says it on the control's line."""

from __future__ import annotations

import copy

from test_gate_v3 import judge

from kaibot.evaluation import gate_v3 as g3


def test_s6_33_the_sleeve_page_names_the_harness_behind_an_exposure_matched_control():
    rep = judge()
    assert "research harness" not in g3.render_sleeve(rep)
    harness = copy.deepcopy(rep)
    harness["marks"]["s3"]["numbers"]["kind"] = "exposure_matched"
    text = g3.render_sleeve(harness)
    line = next(x for x in text.splitlines() if x.startswith("- Control:"))
    assert "simulated by the research harness (the replay package's multi-day engine)" in line
    assert "not by the engine" in line
