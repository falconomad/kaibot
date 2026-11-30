"""M26 ticket 12.9 (#878; audit 3 S-15, D-16 c): the runner's check fails on a queued job whose end date is in the
hold-out, whatever its script's pattern allows; and no allow-list pattern accepts such a date any more."""

from __future__ import annotations

import sys

import pytest
import yaml

from kaibot.engine.config import ROOT

sys.path.insert(0, str(ROOT / "scripts"))
import research_runner as rr  # noqa: E402


def loose_allowed(tmp_path):
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "index_core.py").write_text('ap.add_argument("--end")\nap.add_argument("--start")\n')
    f = tmp_path / "allowed.yaml"
    f.write_text(yaml.safe_dump({"repo": "falconomad/kaibot", "scripts": {"scripts/index_core.py": {
        "flags": {"--end": r"\d{4}-\d{2}-\d{2}", "--start": r"\d{4}-\d{2}-\d{2}"}}}}))
    return rr.load_allowed(f, tmp_path)


@pytest.mark.parametrize("args", [["--end", "2025-01-01"], ["--end", "2026-11-27"], ["--start", "2025-06-01"]])
def test_a_queued_job_that_reaches_the_hold_out_is_rejected_by_the_check(tmp_path, args):
    cfg = loose_allowed(tmp_path)
    assert cfg.extra["holdout_from"] == "2025-01-01"
    with pytest.raises(rr.JobError, match="inside the hold-out"):
        rr.check_job({"id": "x", "script": "scripts/index_core.py", "args": args, "posts_to_issue": 878}, cfg)


def test_the_last_research_session_is_allowed(tmp_path):
    cfg = loose_allowed(tmp_path)
    j = rr.check_job({"id": "x", "script": "scripts/index_core.py", "args": ["--end", "2024-12-31"],
                      "posts_to_issue": 878}, cfg)
    assert j.args == ("--end", "2024-12-31")


def test_no_committed_pattern_accepts_an_end_in_the_hold_out():
    for target, spec in rr.load_allowed().specs.items():
        pat = spec.flags.get("--end")
        if pat is not None:
            for day in ("2025-01-02", "2026-11-27"):
                assert not pat.fullmatch(day), f"{target}: --end {day} matches {pat.pattern!r}"
