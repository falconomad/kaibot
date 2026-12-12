"""Audit 4 T-8 (#1216): `ci` runs only what a pull request needs, and the required checks still report success.

.github/scripts/ci_changes.py decides from the changed files; ci.yml must never skip a required job (km2.sh and the
ruleset want `success`, a skipped job reports `skipped`), only steps inside it."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
CI = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text())
REQUIRED = {"python", "python-tests", "web"}  # python-tests (1/2) and (2/2) are the matrix of one job

_spec = importlib.util.spec_from_file_location("ci_changes", ROOT / ".github" / "scripts" / "ci_changes.py")
ci_changes = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ci_changes)


def decide(*files: str, event: str = "pull_request") -> dict[str, str]:
    return ci_changes.decide(event, list(files), ROOT)


def test_engine_change_runs_everything():
    d = decide("src/kaibot/engine/core.py")
    assert d == {"python": "full", "pytest_args": "", "web": "true", "image": "true"}


@pytest.mark.parametrize("event", ["push", "merge_group", "workflow_dispatch", "schedule"])
def test_main_and_merge_queue_run_everything(event):
    assert decide("docs/teams.md", event=event)["python"] == "full"
    assert decide("docs/teams.md", event=event)["web"] == "true"


def test_empty_list_runs_everything():
    assert decide()["python"] == "full"


def test_docs_only_skips_web_and_runs_only_the_doc_readers():
    d = decide("docs/research/engine_v3/a_note_nobody_reads.md")
    assert d["web"] == "false" and d["image"] == "false"
    assert d["python"] == "subset"
    picked = d["pytest_args"].split()
    assert "tests/test_migrations_pending_hygiene.py" in picked  # reads docs/ops
    assert len(picked) < 0.5 * len(list((ROOT / "tests").rglob("test_*.py")))


def test_web_only_skips_the_python_suite_and_image():
    d = decide("apps/web/src/App.tsx")
    assert d["web"] == "true" and d["image"] == "false"
    assert d["python"] == "subset"
    assert "tests/test_ci_and_deploy_hygiene.py" in d["pytest_args"].split()  # reads apps/web/vercel.json


def test_a_file_the_web_tests_read_runs_web():
    # apps/web/src/brandsystem.test.tsx reads docs/design/brand/tokens_v1.css
    assert decide("docs/design/brand/tokens_v1.css")["web"] == "true"
    # apps/web/src/lib/config.test.ts reads config/universe_seed.yaml (and that is not docs: python runs in full)
    assert decide("config/universe_seed.yaml") == {"python": "full", "pytest_args": "", "web": "true", "image": "true"}


def test_a_workflow_change_runs_everything():
    d = decide(".github/workflows/ci.yml")
    assert d["python"] == "full" and d["web"] == "true"


def test_mixed_docs_and_code_runs_everything():
    assert decide("docs/teams.md", "src/kaibot/engine/core.py")["python"] == "full"


def test_required_jobs_are_never_skipped_whole():
    """A job-level `if` would make a required check `skipped`; only `python` has one, `always()`, to fail closed."""
    jobs = CI["jobs"]
    for name in REQUIRED:
        assert name in jobs
        cond = jobs[name].get("if")
        assert cond in (None, "always()"), f"{name}: {cond}"
    assert jobs["python"]["if"] == "always()"
    for name in ("python-tests", "web"):
        assert jobs[name]["needs"] == "changes"


def test_the_full_suite_is_not_skipped_by_a_step_condition_on_main():
    """Every gated step in the required jobs keys on the `changes` outputs (`full`/`true` off pull requests)."""
    for name in ("python-tests", "web"):
        for step in CI["jobs"][name]["steps"]:
            cond = step.get("if")
            if cond:
                assert "needs.changes.outputs." in cond, f"{name}: {cond}"


def test_concurrency_cancels_superseded_pull_request_runs_only():
    for wf in ("ci", "replay", "stateful", "supply-chain"):
        conc = yaml.safe_load((ROOT / ".github" / "workflows" / f"{wf}.yml").read_text())["concurrency"]
        assert conc["cancel-in-progress"] == "${{ github.event_name == 'pull_request' }}", wf
        assert "github.event.pull_request.number" in conc["group"] and "github.sha" in conc["group"], wf
