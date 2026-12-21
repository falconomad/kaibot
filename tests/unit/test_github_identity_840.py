"""#840 (M22 10B.7, audit 3 O-6): who may talk to the repository, and the owner's review as a real second identity.

The repository files: .github/CODEOWNERS gives every path that decides what runs on the Mac (and what the agents
are told) to the owner; scripts/github_guard_check.py reads the GitHub settings and says which are missing. No
network: gh is a stand-in that answers recorded REST responses."""

from __future__ import annotations

import importlib.util
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("github_guard_check", ROOT / "scripts" / "github_guard_check.py")
gg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gg)
NOW = datetime(2026, 12, 1, 12, tzinfo=UTC)

# main's rules as read on 30 Nov 2026 (no code owner review, no approval)
RULES_TODAY = [{"type": "deletion", "parameters": None}, {"type": "non_fast_forward", "parameters": None},
               {"type": "pull_request", "parameters": {"require_code_owner_review": False,
                                                       "required_approving_review_count": 0}},
               {"type": "required_status_checks", "parameters": {"required_status_checks": [
                   {"context": c} for c in ("python", "python-tests (1/2)", "python-tests (2/2)", "web")]}}]
RULES_DONE = [{**r, "parameters": {"require_code_owner_review": True, "required_approving_review_count": 1}}
              if r["type"] == "pull_request" else r for r in RULES_TODAY]


class FakeGh:
    def __init__(self, answers):
        self.answers, self.calls = answers, []

    def __call__(self, cmd, **kw):
        self.calls.append(cmd)
        assert cmd[:4] == ["gh", "api", "--method", "GET"]  # read-only, always
        got = self.answers.get(cmd[4])
        if got is None:
            return subprocess.CompletedProcess(cmd, 1, "", "gh: Not Found (HTTP 404)")
        return subprocess.CompletedProcess(cmd, 0, json.dumps(got), "")


def world(limit=None, rules=RULES_TODAY, login="falconomad"):
    return FakeGh({"repos/falconomad/kaibot/interaction-limits": limit or {},
                   "repos/falconomad/kaibot/rules/branches/main": rules, "user": {"login": login}})


def test_codeowners_gives_every_path_that_decides_what_runs_to_the_owner():
    owned = gg.codeowners()
    for path in gg.REQUIRED_PATHS:
        assert owned.get(path) == ["@falconomad"], path
    assert gg.check_codeowners() == [f"OK: CODEOWNERS gives the {len(gg.REQUIRED_PATHS)} paths that decide what runs "
                                     "to @falconomad"]
    assert "/ops/runner/" in gg.REQUIRED_PATHS and "/CLAUDE.md" in gg.REQUIRED_PATHS  # the ticket's path, the agents'


def test_todays_settings_are_reported_as_the_tickets_problems(capsys):
    gh = world()
    assert gg.main([], run=gh, now=NOW) == 3
    out = capsys.readouterr().out
    assert "FAILED: interaction limit is none" in out
    assert "does not require a code owner's review" in out and "requires no approval" in out
    assert "WARNING: this session acts as the owner (falconomad)" in out
    assert out.strip().endswith("github guard: 3 problem(s)")


def test_the_settings_done_and_an_agent_identity_pass(capsys):
    gh = world(limit={"limit": "collaborators_only", "origin": "repository", "expires_at": "2027-05-30T12:00:00Z"},
               rules=RULES_DONE, login="kaibot-agents")
    assert gg.main(["--agent-login", "kaibot-agents"], run=gh, now=NOW) == 0
    out = capsys.readouterr().out
    assert "OK: interaction limit: collaborators only, until 2027-05-30" in out
    assert "OK: main requires a pull request with a code owner's approval" in out
    assert "OK: this session acts as kaibot-agents, the agents' own identity" in out
    assert all(c[3] == "GET" for c in gh.calls)


def test_an_agent_session_signed_in_as_the_owner_fails_the_identity_check():
    assert gg.check_identity(world(), "kaibot-agents") == [
        "FAILED: this session acts as falconomad, not the agents' identity kaibot-agents"]
    assert gg.check_identity(world(login="falconomad"), "falconomad")[0].startswith("FAILED")  # never the owner


@pytest.mark.parametrize(("limit", "line"), [
    ({"limit": "existing_users", "expires_at": "2027-01-01T00:00:00Z"}, "FAILED: interaction limit is existing_users"),
    ({"limit": "collaborators_only", "expires_at": "2026-12-10T00:00:00Z"}, "WARNING: the interaction limit ends"),
])
def test_a_weaker_limit_fails_and_one_about_to_end_warns(limit, line):
    assert any(ln.startswith(line) for ln in gg.check_limit(world(limit=limit), NOW))


def test_unreadable_settings_are_failures_not_passes():
    gh = FakeGh({})
    assert gg.check_limit(gh, NOW)[0].startswith("FAILED: interaction limit: cannot be read")
    assert gg.check_ruleset(gh)[0].startswith("FAILED: main's rules cannot be read")


def test_a_codeowners_path_that_does_not_exist_fails(tmp_path):
    (tmp_path / ".github").mkdir()
    (tmp_path / ".github" / "CODEOWNERS").write_text("".join(f"{p} @falconomad\n" for p in gg.REQUIRED_PATHS))
    out = gg.check_codeowners(tmp_path)
    assert any("/ops/runner/, which does not exist" in ln for ln in out)


def test_the_runbook_lists_the_owner_steps():
    doc = (ROOT / "docs" / "ops" / "github_identity.md").read_text()
    for needle in ("collaborators_only", "Require review from Code Owners", "role **Write**",
                   "scripts/github_guard_check.py", "author_association"):
        assert needle in doc, needle


# Audit 6 O6-1 (#1549): the weekly CI run of the check.
def test_o6_1_ci_accepts_the_owners_review_decision_and_fails_on_nothing_else_today(capsys):
    gh = world(limit=None)
    gh.answers.pop("repos/falconomad/kaibot/interaction-limits")  # the workflow's token cannot read it
    assert gg.main(["--ci"], run=gh, now=NOW) == 0
    out = capsys.readouterr().out
    assert out.count("ACCEPTED (owner decision #1274") == 2 and "FAILED" not in out
    assert "WARNING: interaction limit: cannot be read" in out
    assert "OK: main blocks deletion and force pushes and requires python" in out
    assert not [c for c in gh.calls if c[4] == "user"]  # no identity check in CI


@pytest.mark.parametrize(("drop", "line"), [
    ("deletion", "no longer block deleting main"),
    ("non_fast_forward", "no longer block force pushes"),
    ("required_status_checks", "no longer require the check(s) python, python-tests (1/2)"),
])
def test_o6_1_a_ruleset_that_lost_a_rule_fails_also_in_ci(drop, line, capsys):
    gh = world(limit={"limit": "collaborators_only", "expires_at": "2027-05-30T12:00:00Z"},
               rules=[r for r in RULES_TODAY if r["type"] != drop])
    assert gg.main(["--ci"], run=gh, now=NOW) == 1
    assert line in capsys.readouterr().out


def test_o6_1_one_required_check_dropped_is_named():
    rules = [{**r, "parameters": {"required_status_checks": [{"context": "python"}, {"context": "web"}]}}
             if r["type"] == "required_status_checks" else r for r in RULES_TODAY]
    assert gg.check_required(world(rules=rules)) == [
        "FAILED: main's rules no longer require the check(s) python-tests (1/2), python-tests (2/2): a pull request "
        "can merge without them"]


def test_o6_1_the_weekly_workflow_runs_the_check_in_ci_mode():
    wf = (ROOT / ".github" / "workflows" / "guard.yml").read_text()
    assert "scripts/github_guard_check.py --ci" in wf and "schedule:" in wf and "contents: read" in wf
    assert "ops/runner/allowed.yaml" in wf  # O6-2 (#1550): the runner's scripts are listed too
