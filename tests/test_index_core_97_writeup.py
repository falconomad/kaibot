"""#710 (second audit 6.10): the write-up of the 97% index core says what the ticket's check asks for. It must
give the book result with N counted and the hindsight label, keep the hold-out unread, and cite only runs that
exist. Repository only: no run, no network."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "docs" / "research" / "engine_v3" / "index_core_97_consistency_check.md"


def test_the_page_labels_hindsight_counts_n_and_keeps_the_hold_out_unread():
    text = PAGE.read_text()
    assert text.lower().count("hindsight") >= 3 and "consistency check, never a clean test" in text.lower()
    assert "The hold-out was not read" in text and "--end 2024-12-31" in text
    assert "N = 18" in text and "B7" in text and "the owner's" in text
    assert "The live index cap stays 27%" in text


def test_the_cited_jobs_are_queued_and_the_reports_are_the_97_percent_ones():
    text = PAGE.read_text()
    queue = (ROOT / "ops" / "runner" / "queue.yaml").read_text()
    for job in ("index-core-97-2026-11-26", "index-core-book-97-2026-11-26", "index-core-book-97-after812-2026-11-27",
                "gate-v3-1-rescore-after812-complete-2026-11-30"):
        assert f"`{job}`" in text and f"id: {job}" in queue, job
    reports = re.findall(r"`(index_core\w*_cap(\d+)_\d{8}T\d{6}\.json)`", text)
    assert len(reports) == 3 and {cap for _, cap in reports} == {"97"}


def test_both_pre_registrations_carry_amendment_6_with_the_hold_out_flag():
    for name in ("index_core.md", "index_core_trend_momentum.md"):
        prereg = (ROOT / "docs" / "prereg" / name).read_text()
        part = prereg.split("## Amendment 6", 1)[1]
        assert "design_saw_holdout:** true" in part and "97%" in part, name
