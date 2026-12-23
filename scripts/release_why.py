#!/usr/bin/env python3
"""Why main is not released yet, in one line (#1255, audit 4 O-6), from GitHub's own record.

The Safety page says how far main is ahead of the release the engine runs (apps/web/src/lib/release.ts, GitHub's
public API). This says *why*, from the same public record, so nobody has to read a workflow log:

  - main's head is the newest release's commit: "main is rel-YYYYMMDD-N";
  - the newest release was made today: "one release a day: main's newer commits wait for tomorrow's";
  - else the newest completed run of release.yml on main: its own reason ("No release: the newest nightly soak (run
    123 on abc1234) is failure, not green", the line its `candidate` job prints), or "made rel-..." when it made one;
  - no completed release run: "no release run yet".

`.github/workflows/release-why.yml` runs this twice a day, after the release workflow's two crons, and posts the line
as the commit status `release/why` on main's head and on the newest release's commit (public, no token needed to
read: GET /repos/falconomad/kaibot/commits/<sha>/statuses). Read-only here: every call is a GET through `gh api`.

  python3 scripts/release_why.py               # JSON: {main, newest, newest_sha, why}
  python3 scripts/release_why.py --line        # the line only
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime

REPO = os.environ.get("GITHUB_REPOSITORY") or "falconomad/kaibot"  # in the workflow: the name it has now
TAG = re.compile(r"^rel-(\d{8})-(\d+)$")
NO_RELEASE = re.compile(r"No release: (.+?)\s*$", re.M)
MAX = 140  # a commit status's description holds 140 characters


@dataclass
class Facts:
    main: str  # main's head sha
    newest: str | None  # the newest rel-* tag
    newest_sha: str | None  # its commit
    today: str  # YYYYMMDD, UTC
    run_id: int | None = None  # the newest completed release.yml run on main
    run_at: str | None = None
    tag_job: str | None = None  # the `tag` job's conclusion (success: it made a tag)
    refusal: str | None = None  # the `candidate` job's "No release: ..." reason


@dataclass
class Why:
    main: str
    newest: str | None
    newest_sha: str | None
    why: str


def newest_tag(names: list[str]) -> str | None:
    keyed = [(int(m[1]), int(m[2]), n) for n in names if (m := TAG.match(n))]
    return max(keyed)[2] if keyed else None


def short(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= MAX else text[:MAX - 1] + "…"


def explain(f: Facts) -> Why:
    if f.newest and f.newest_sha == f.main:
        why = f"main is {f.newest}: nothing waits"
    elif f.newest and f.newest[4:12] == f.today:
        why = f"{f.newest} was made today; one release a day: main's newer commits wait for tomorrow's"
    elif f.run_id is None:
        why = "no completed release run on main yet"
    elif f.tag_job == "success":
        why = f"release run {f.run_id} made a release; main moved on after it"
    elif f.refusal:
        why = f"release run {f.run_id}: {f.refusal}"
    else:
        why = f"release run {f.run_id} made no release and gave no reason (see its log)"
    return Why(f.main, f.newest, f.newest_sha, short(why))


def gh(path: str, raw: bool = False) -> object:
    """GET through `gh api` (it follows the log's redirect without sending the token on)."""
    p = subprocess.run(["gh", "api", "-H", "Accept: application/vnd.github+json", path],
                       capture_output=True, text=True, timeout=60)
    if p.returncode:
        raise RuntimeError(f"gh api {path.split('?')[0]}: {p.stderr.strip()[:200]}")
    return p.stdout if raw else json.loads(p.stdout or "null")


def gather(api: Callable[..., object] | None = None, now: datetime | None = None) -> Facts:
    api = api or gh
    now = now or datetime.now(UTC)
    main = str(api(f"repos/{REPO}/commits/main")["sha"])  # type: ignore[index]
    refs = api(f"repos/{REPO}/git/matching-refs/tags/rel-") or []
    names = [str(r["ref"]).removeprefix("refs/tags/") for r in refs]  # type: ignore[union-attr]
    newest = newest_tag(names)
    newest_sha = None
    if newest:
        obj = api(f"repos/{REPO}/git/ref/tags/{newest}")["object"]  # type: ignore[index]
        newest_sha = obj["sha"]
        if obj["type"] == "tag":  # annotated: the tag object names the commit
            newest_sha = api(f"repos/{REPO}/git/tags/{newest_sha}")["object"]["sha"]  # type: ignore[index]
    f = Facts(main, newest, newest_sha, now.strftime("%Y%m%d"))
    runs = api(f"repos/{REPO}/actions/workflows/release.yml/runs?branch=main&status=completed&per_page=1")
    run = ((runs or {}).get("workflow_runs") or [None])[0]  # type: ignore[union-attr]
    if not run:
        return f
    f.run_id, f.run_at = int(run["id"]), run.get("created_at")
    jobs = (api(f"repos/{REPO}/actions/runs/{f.run_id}/jobs") or {}).get("jobs") or []  # type: ignore[union-attr]
    by = {j["name"]: j for j in jobs}
    f.tag_job = (by.get("tag") or {}).get("conclusion")
    cand = by.get("candidate")
    if cand and f.tag_job != "success":
        try:
            log = str(api(f"repos/{REPO}/actions/jobs/{cand['id']}/logs", raw=True))
        except RuntimeError:
            log = ""  # an expired or unreadable log: "gave no reason"
        # the step's script is printed before it runs (`no() { echo "No release: $*" ...`): the last real line counts
        said = [r for r in NO_RELEASE.findall(log) if "$" not in r]
        if said:
            f.refusal = said[-1]
    return f


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--line", action="store_true", help="print the line only")
    a = ap.parse_args(argv)
    try:
        w = explain(gather())
    except (RuntimeError, KeyError, TypeError, ValueError) as e:
        print(f"release_why: GitHub's record could not be read ({e})", file=sys.stderr)
        return 2
    print(w.why if a.line else json.dumps(asdict(w)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
