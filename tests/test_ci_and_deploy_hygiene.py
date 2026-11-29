"""Audit 3 O-23 and O-24 (#892): the web's dev-tool audit blocks, and only `main` (and a branch asked for as a preview)
creates a Vercel deployment.

Vercel's rule for `git.deploymentEnabled` (docs, "Git configuration"): a branch that matches several patterns is
deployed when at least one of them is true; a branch that matches none is deployed. The patterns are minimatch
globs. `fnmatch` stands in for minimatch here: `*` matching `/` makes it match at least what `**` matches."""

from __future__ import annotations

import json
from fnmatch import fnmatchcase
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
VERCEL = json.loads((ROOT / "apps" / "web" / "vercel.json").read_text())


def deploys(branch: str) -> bool:
    rules = VERCEL["git"]["deploymentEnabled"]
    if isinstance(rules, bool):
        return rules
    hits = [on for pattern, on in rules.items() if fnmatchcase(branch, pattern)]
    return any(hits) if hits else True


@pytest.mark.parametrize(("branch", "expect"), [
    ("main", True),
    ("preview/home-card", True),  # a preview on request: push the branch under preview/
    ("fix/w1-official-closes", False), ("feat/x", False), ("m20/9.3", False), ("design/logo", False),
    ("docs/teams", False), ("dependabot/npm_and_yarn/apps/web/vite-8.0.1", False),
    ("runner/gate-v3-1-rescore-after812-2026-11-27", False), ("team/frontend/S12-x", False),
    ("team/qa-ops/S892-hygiene", False), ("data/10c1-universe-guard", False), ("mainline", False),
])
def test_only_main_and_previews_on_request_deploy(branch, expect):
    """O-24: every push to a side branch created a deployment (cancelled when the build was skipped, still counted
    against the free plan's 100 a day)."""
    assert deploys(branch) is expect


def test_the_dev_tool_audit_blocks():
    """O-23: `npm audit` of the dev tools was continue-on-error, waiting for vitest 4.1.11; vitest is 5.x now."""
    steps = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text())["jobs"]["web"]["steps"]
    audits = [s for s in steps if "npm audit" in str(s.get("run", ""))]
    assert {s["run"] for s in audits} == {"npm audit --omit=dev --audit-level=high", "npm audit --audit-level=high"}
    assert not any(s.get("continue-on-error") for s in audits)
