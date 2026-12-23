#!/usr/bin/env python3
"""Who may talk to the repository, and whether the owner's review is a real second pair of eyes (audit 3 O-6, #840).

    python3 scripts/github_guard_check.py            # read-only; one line per check, then "N problem(s)"
    python3 scripts/github_guard_check.py --agent-login kaibot-agents   # also: is that the identity in use here?

It asks GitHub's REST API through `gh api` (GET only; gh's own sign-in, never a token of its own) and reads
.github/CODEOWNERS. Lines start with OK, WARNING or FAILED; the exit code is the number of FAILED lines (0: all good).

1. The interaction limit is "collaborators only" (`interaction-limits`): no outside account can open an issue, a
   pull request or a comment. It lasts at most six months: a WARNING within 14 days of its end.
2. main's ruleset requires a pull request with a code owner's review (`require_code_owner_review`) and at least one
   approval, so a pull request that touches a code-owner path cannot merge until the owner approves.
3. .github/CODEOWNERS names the owner for every path that decides what runs on the owner's Mac without a person (the
   runner's allow-list and queue, the runner, the release and start scripts, CI, the agents' instructions), and every
   path it names exists.
4. The identity this gh signs in as. With `--agent-login` (the agents' machine account, docs/ops/github_identity.md)
   it must be that account and not the owner. Without it, a session signed in as the owner gets a WARNING: agents
   that act as the owner make the owner's review meaningless (they could approve their own changes).

5. main's ruleset still blocks deletion and force pushes and still requires the checks REQUIRED_CHECKS (audit 6
   O6-1, #1549): while merges need no person (below), these and the green checks are all that stand between a pull
   request and main, so a ruleset that lost one is a FAILED.

`--ci` (the weekly .github/workflows/guard.yml, audit 6 O6-1): the owner decided in #1274 (14 Dec 2026) that merges
stay without a human review while the account is paper only (option A; option B, the agents' own identity and the
owner's review, in January). So the two review checks of 2 print ACCEPTED, not FAILED; every other check still
fails the run. The interaction limit needs an admin token to read: unreadable there is a WARNING, and the identity
check is left out (the workflow's token is GitHub Actions', not a person's).

Stdlib only. Prints no token. Runbook: docs/ops/github_identity.md.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import github_repo  # noqa: E402

REPO = github_repo.here()  # read-only calls: GitHub redirects the old name
OWNER = "@falconomad"
# the paths the owner must review (CODEOWNERS patterns, as written there)
REQUIRED_PATHS = (
    "/ops/runner/", "/scripts/research_runner.py", "/scripts/runner_token.sh", "/scripts/install_runner.sh",
    "/.github/", "/scripts/release.sh", "/scripts/auto_release.py", "/scripts/install_auto_release.sh",
    "/scripts/run_engine.sh", "/scripts/engine_entry.sh", "/scripts/service.sh", "/scripts/service_run.sh",
    "/scripts/install_service.sh", "/scripts/build_image.sh", "/compose.yaml", "/CLAUDE.md", "/.claude/",
)
RENEW_WARN = timedelta(days=14)
REQUIRED_CHECKS = ("python", "python-tests (1/2)", "python-tests (2/2)", "web")
ACCEPTED_DECISION = "owner decision #1274: no human review while paper only; option B in January (#1549)"


def gh_get(path: str, run=subprocess.run):
    """GET a REST path with gh: (parsed JSON, "") or (None, why)."""
    try:
        r = run(["gh", "api", "--method", "GET", path], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as e:
        return None, type(e).__name__
    if r.returncode != 0:
        text = (r.stderr or r.stdout).strip()
        return None, text.splitlines()[-1][:200] if text else "gh failed"
    try:
        return json.loads(r.stdout or "null"), ""
    except ValueError:
        return None, "not JSON"


def codeowners(root: Path = ROOT) -> dict[str, list[str]]:
    lines = [ln.split() for ln in (root / ".github" / "CODEOWNERS").read_text().splitlines()
             if ln.strip() and not ln.lstrip().startswith("#")]
    return {p: owners for p, *owners in lines}


def check_limit(run, now: datetime) -> list[str]:
    d, why = gh_get(f"repos/{REPO}/interaction-limits", run)
    if d is None:
        return [f"FAILED: interaction limit: cannot be read ({why})"]
    if not d or d.get("limit") != "collaborators_only":
        got = (d or {}).get("limit") or "none"
        return [f"FAILED: interaction limit is {got}: any GitHub account can open issues and comment. Set it to "
                "collaborators only (docs/ops/github_identity.md, step 1)"]
    out = ["OK: interaction limit: collaborators only"]
    try:
        ends = datetime.fromisoformat(str(d.get("expires_at")).replace("Z", "+00:00"))
        if ends - now <= RENEW_WARN:
            out.append(f"WARNING: the interaction limit ends {ends.date()}: renew it (step 1)")
        else:
            out[0] += f", until {ends.date()}"
    except ValueError:
        out.append("WARNING: the interaction limit has no readable end date")
    return out


def check_ruleset(run) -> list[str]:
    rules, why = gh_get(f"repos/{REPO}/rules/branches/main", run)
    if rules is None:
        return [f"FAILED: main's rules cannot be read ({why})"]
    pr = next((r for r in rules if r.get("type") == "pull_request"), None)
    if pr is None:
        return ["FAILED: main's rules require no pull request: anyone who can push can change main"]
    p = pr.get("parameters") or {}
    out = []
    if not p.get("require_code_owner_review"):
        out.append("FAILED: main's ruleset does not require a code owner's review: an agent's pull request that "
                   "touches ops/runner/allowed.yaml can merge without the owner (step 3)")
    if int(p.get("required_approving_review_count") or 0) < 1:
        out.append("FAILED: main's ruleset requires no approval (required_approving_review_count is 0; step 3)")
    return out or ["OK: main requires a pull request with a code owner's approval"]


def check_required(run) -> list[str]:
    """Audit 6 O6-1 (#1549): the rules that still stand when no person reviews."""
    rules, why = gh_get(f"repos/{REPO}/rules/branches/main", run)
    if rules is None:
        return [f"FAILED: main's rules cannot be read ({why})"]
    kinds = {r.get("type") for r in rules}
    out = [f"FAILED: main's rules no longer block {what}" for kind, what in
           (("deletion", "deleting main"), ("non_fast_forward", "force pushes to main")) if kind not in kinds]
    have = {c.get("context") for r in rules if r.get("type") == "required_status_checks"
            for c in (r.get("parameters") or {}).get("required_status_checks") or []}
    missing = [c for c in REQUIRED_CHECKS if c not in have]
    if missing:
        out.append(f"FAILED: main's rules no longer require the check(s) {', '.join(missing)}: a pull request can "
                   "merge without them")
    return out or [f"OK: main blocks deletion and force pushes and requires {', '.join(REQUIRED_CHECKS)}"]


def accept(lines: list[str]) -> list[str]:
    """--ci: the two review checks the owner accepted are ACCEPTED, not FAILED."""
    return [f"ACCEPTED ({ACCEPTED_DECISION}): {ln.removeprefix('FAILED: ')}"
            if ln.startswith("FAILED: main's ruleset") and ("review" in ln or "approval" in ln) else ln
            for ln in lines]


def check_codeowners(root: Path = ROOT) -> list[str]:
    owned = codeowners(root)
    out = []
    for path in REQUIRED_PATHS:
        if owned.get(path) != [OWNER]:
            out.append(f"FAILED: CODEOWNERS does not give {path} to {OWNER} alone")
    for path in owned:
        bare = path.strip("/").rstrip("*").rstrip("/")
        if "*" not in path and bare and not (root / bare).exists():
            out.append(f"FAILED: CODEOWNERS names {path}, which does not exist")
    return out or [f"OK: CODEOWNERS gives the {len(REQUIRED_PATHS)} paths that decide what runs to {OWNER}"]


def check_identity(run, agent_login: str | None) -> list[str]:
    d, why = gh_get("user", run)
    if d is None:
        return [f"WARNING: cannot tell which identity gh uses here ({why})"]
    login = str(d.get("login") or "")
    owner = OWNER.lstrip("@")
    if agent_login:
        if login.lower() == agent_login.lower() and login.lower() != owner:
            return [f"OK: this session acts as {login}, the agents' own identity"]
        return [f"FAILED: this session acts as {login}, not the agents' identity {agent_login}"]
    if login.lower() == owner:
        return [f"WARNING: this session acts as the owner ({login}): an agent with this sign-in can approve its own "
                "changes. Give agents their own identity (docs/ops/github_identity.md, step 2)"]
    return [f"OK: this session acts as {login}, not the owner"]


def main(argv=None, run=subprocess.run, now: datetime | None = None, root: Path = ROOT) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--agent-login", help="the agents' machine account: the identity this session must use")
    ap.add_argument("--ci", action="store_true", help="the weekly workflow: review checks ACCEPTED (#1274), no "
                    "identity check, an unreadable interaction limit is a WARNING")
    a = ap.parse_args(argv)
    limit = check_limit(run, now or datetime.now(UTC))
    if a.ci:
        limit = [f"WARNING: {ln.removeprefix('FAILED: ')} (the workflow's token cannot read it)"
                 if ln.startswith("FAILED: interaction limit: cannot be read") else ln for ln in limit]
    review = accept(check_ruleset(run)) if a.ci else check_ruleset(run)
    lines = [*limit, *review, *check_required(run), *check_codeowners(root),
             *([] if a.ci else check_identity(run, a.agent_login))]
    for ln in lines:
        print(ln)
    bad = sum(ln.startswith("FAILED") for ln in lines)
    print(f"github guard: {bad} problem(s)")
    return bad


if __name__ == "__main__":
    sys.exit(min(main(), 100))
