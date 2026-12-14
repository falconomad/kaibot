"""Audit 3 O-21 (#839): dependency updates wait seven days; what gets installed is owner-reviewed; a weekly check
says whether Dependabot alerts are on and whether a high or critical one is open.

The alerts step is run as written in supply-chain.yml, with a stand-in `gh` on PATH (no network, no token)."""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
DEPENDABOT = yaml.safe_load((ROOT / ".github" / "dependabot.yml").read_text())
SUPPLY = yaml.safe_load((ROOT / ".github" / "workflows" / "supply-chain.yml").read_text())


def test_every_update_entry_waits_seven_days():
    entries = DEPENDABOT["updates"]
    assert {e["package-ecosystem"] for e in entries} == {"uv", "npm", "github-actions"}
    for e in entries:
        assert e.get("cooldown", {}).get("default-days", 0) >= 7, (e["package-ecosystem"], e["directory"])
        assert set(e["cooldown"]) <= {"default-days", "semver-major-days", "semver-minor-days", "semver-patch-days",
                                      "include", "exclude"}


def _owned() -> dict[str, list[str]]:
    lines = [ln.split() for ln in (ROOT / ".github" / "CODEOWNERS").read_text().splitlines()
             if ln.strip() and not ln.startswith("#")]
    return {p: o for p, *o in lines}


@pytest.mark.parametrize("path", ["/uv.lock", "/pyproject.toml", "/requirements-*.txt", "/apps/web/package.json",
                                  "/apps/web/package-lock.json", "/apps/mobile/package.json",
                                  "/apps/mobile/package-lock.json", "/Dockerfile", "/.github/"])
def test_what_gets_installed_is_a_code_owner_path(path):
    assert _owned().get(path) == ["@falconomad"], path


def test_the_owned_patterns_cover_every_lock_file_in_the_repo():
    """A new requirements export or lock file must not fall outside the owner's review."""
    owned = _owned()
    files = [*ROOT.glob("requirements-*.txt"), ROOT / "uv.lock", ROOT / "apps" / "web" / "package-lock.json",
             ROOT / "apps" / "mobile" / "package-lock.json", *(ROOT / ".github" / "audit").glob("*")]
    for f in files:
        rel = "/" + str(f.relative_to(ROOT))
        assert any(rel == p or (p.endswith("/") and rel.startswith(p))
                   or (p == "/requirements-*.txt" and f.name.startswith("requirements-")) for p in owned), rel


def test_the_alerts_job_runs_weekly_and_by_hand_only_with_a_read_token():
    job = SUPPLY["jobs"]["dependabot-alerts"]
    on = SUPPLY.get("on", SUPPLY.get(True))
    assert "workflow_dispatch" in on and "schedule" in on
    assert "pull_request" not in job["if"] and "schedule" in job["if"] and "workflow_dispatch" in job["if"]
    assert job["permissions"] == {"security-events": "read"}
    assert SUPPLY["permissions"] == {"contents": "read"}


def _run_step(tmp_path: Path, gh_body: str, gh_code: int = 0) -> tuple[subprocess.CompletedProcess, str]:
    step = SUPPLY["jobs"]["dependabot-alerts"]["steps"][0]
    bindir = tmp_path / "bin"
    bindir.mkdir()
    (tmp_path / "body").write_text(gh_body)
    gh = bindir / "gh"
    gh.write_text(f"#!/bin/sh\ncat '{tmp_path / 'body'}'\nexit {gh_code}\n")
    gh.chmod(gh.stat().st_mode | stat.S_IXUSR)
    summary = tmp_path / "summary.md"
    env = {"PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}", "GITHUB_REPOSITORY": "o/r",
           "GITHUB_STEP_SUMMARY": str(summary), "GH_TOKEN": "x"}
    r = subprocess.run(["bash", "-c", step["run"]], env=env, capture_output=True, text=True, timeout=30)
    return r, summary.read_text() if summary.exists() else ""


needs_jq = pytest.mark.skipif(shutil.which("jq") is None, reason="needs jq (present on GitHub's runners)")


@needs_jq
def test_alerts_on_and_none_open_passes(tmp_path):
    r, summary = _run_step(tmp_path, "[]")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Dependabot alerts: on; open 0, high or critical 0" in summary


@needs_jq
def test_alerts_off_fails_and_says_what_the_owner_does(tmp_path):
    r, _ = _run_step(tmp_path, "gh: Dependabot alerts are disabled for this repository. (HTTP 403)", gh_code=1)
    assert r.returncode == 1
    assert "did not answer 200" in r.stdout and "Settings > Advanced Security > Dependabot alerts" in r.stdout


@needs_jq
def test_a_high_alert_fails_and_a_moderate_one_does_not(tmp_path):
    def alert(sev, name):
        return {"security_advisory": {"severity": sev, "summary": f"{name} bug"},
                "dependency": {"package": {"ecosystem": "pip", "name": name}}}
    r, summary = _run_step(tmp_path, json.dumps([alert("moderate", "a")]))
    assert r.returncode == 0 and "- moderate pip/a: a bug" in summary
    (tmp_path / "bin").rename(tmp_path / "bin-old")
    (tmp_path / "summary.md").unlink()
    r, summary = _run_step(tmp_path, json.dumps([alert("moderate", "a"), alert("critical", "b")]))
    assert r.returncode == 1 and "1 open high or critical" in r.stdout and "- critical pip/b: b bug" in summary
