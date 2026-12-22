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
    for name in ("check:mobile", "check:a11y", "check:pwa", "check:states", "check:csp"):
        assert name in scripts, name
        assert f"npm run {name}" in runs, name


def test_every_check_runs_even_when_an_earlier_one_failed():
    """A failing check:mobile once hid check:a11y, check:pwa and check:csp for days. One failure still fails the job."""
    steps = yaml.safe_load(WF.read_text())["jobs"]["browser-checks"]["steps"]
    assert [s for s in steps if s.get("id") == "browser" and "playwright install" in s["run"]]
    checks = [s for s in steps if "npm run check:" in s.get("run", "")]
    assert len(checks) == 7
    for step in checks:
        assert step.get("if") == "${{ !cancelled() && steps.browser.outcome == 'success' }}", step["name"]
        assert "continue-on-error" not in step, step["name"]
        assert step["run"].count("npm run check:") == 1, step["name"]  # a second one would be skipped by the first's failure
        assert "PATH=/tmp/pw/bin:$PATH" in step["run"]  # the hash-locked Playwright
