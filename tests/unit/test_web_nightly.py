"""The nightly web workflow runs every browser check that is too slow for the `ci` web job, check:states included."""

from __future__ import annotations

import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WF = ROOT / ".github" / "workflows" / "web-nightly.yml"


def test_every_browser_check_runs_nightly():
    scripts = json.loads((ROOT / "apps" / "web" / "package.json").read_text())["scripts"]
    runs = "\n".join(s.get("run", "") for s in yaml.safe_load(WF.read_text())["jobs"]["browser-checks"]["steps"])
    for name in ("check:mobile", "check:a11y", "check:pwa", "check:states"):
        assert name in scripts, name
        assert f"npm run {name}" in runs, name


def test_check_states_runs_even_when_an_earlier_check_failed():
    steps = yaml.safe_load(WF.read_text())["jobs"]["browser-checks"]["steps"]
    step = next(s for s in steps if "npm run check:states" in s.get("run", ""))
    assert step.get("if") == "${{ !cancelled() }}"
    assert "PATH=/tmp/pw/bin:$PATH" in step["run"]  # the hash-locked Playwright
