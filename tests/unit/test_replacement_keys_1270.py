"""#1270 R-14 (audit 4): a replacement is named by the view its own report recorded, never by the store's 726 keys
(the 9 Dec engine run records 716)."""

from __future__ import annotations

from pathlib import Path

from kaibot.engine.config import ROOT
from kaibot.evaluation import supersede as sp


def test_the_engine_rerun_is_named_by_its_recorded_keys():
    r = sp.replacement("engine_balanced_trend_momentum_pit_20261123T130025.json")
    assert r.keys == 716 and "716 keys in its view" in r.text() and "726-key" not in r.text()
    assert "726-key" not in sp.replacement("core_balanced_trend_momentum_pit_20261113T084508.json").text()


def test_no_committed_results_page_says_726_key_view():
    for f in (ROOT / "docs" / "research" / "results").rglob("*"):
        if f.is_file() and f.suffix in (".md", ".json"):
            assert "726-key view" not in Path(f).read_text(), f.name
