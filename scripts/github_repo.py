"""This repository on GitHub: one number, two names (docs/ops/one_kaibo_folder.md).

    python3 scripts/github_repo.py        the name it has now, asked with `gh`; exit 1 when GitHub does not confirm it

The owner renames falconomad/kaibot to falconomad/kaibo. GitHub redirects git and GET requests from the old name,
but a POST must go to the name the repository has now. Its number never changes, so a name counts only when GitHub
answers with this number. scripts/auto_release.py holds the same two values: its installed copy imports nothing.
Stdlib only. Prints no token.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

REPO_ID = 1452606242
NAMES = ("falconomad/kaibot", "falconomad/kaibo")


def confirmed(answer: object) -> str | None:
    """The name in GitHub's answer to GET repos/<name>, when it is this repository under one of its two names."""
    if isinstance(answer, dict) and answer.get("id") == REPO_ID and answer.get("full_name") in NAMES:
        return str(answer["full_name"])
    return None


def here() -> str:
    """For read-only calls, which GitHub redirects: in a workflow the name it has now, else the first of the two."""
    name = os.environ.get("GITHUB_REPOSITORY", "")
    return name if name in NAMES else NAMES[0]


def ask(name: str, run=subprocess.run, env: dict | None = None) -> object:
    """GET repos/<name> with gh; None when it cannot be read."""
    try:
        r = run(["gh", "api", "--method", "GET", f"repos/{name}"], capture_output=True, text=True, timeout=60, env=env)
        return json.loads(r.stdout or "null") if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError, ValueError, TypeError):
        return None


def current(run=subprocess.run, env: dict | None = None) -> str | None:
    """The name to POST to; None when GitHub does not confirm either."""
    return next((n for n in (confirmed(ask(name, run, env)) for name in NAMES) if n), None)


if __name__ == "__main__":
    found = current()
    print(found or "")
    sys.exit(0 if found else 1)
