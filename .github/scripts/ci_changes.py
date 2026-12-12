"""Audit 4 T-8 (#1216): which parts of `ci` a pull request needs, from the files it changes.

Reads the changed paths on stdin (one per line) and the event name as the first argument; writes `key=value` lines
for $GITHUB_OUTPUT:

  python        full    every test (any change outside docs/ and apps/web/, any push to main, a merge group, or
                        an empty list)
                subset  only the tests that read what changed: test files that name `docs` (a docs change) or
                        `apps` (a web change), or name a changed file's base name
                none    no test reads it (the required checks still run and report success)
  pytest_args   the test files for `subset`, space separated
  web           true when apps/web/ changed, or .github/, a root file, or any file whose base name the web code or
                its tests name (they read src/kaibot/engine/config.py, config/universe_seed.yaml, docs/design/...)
  image         true when anything outside docs/ and apps/web/ changed

Over-running is the safe side: every rule errs towards running more. A push to main always runs everything, so a
miss here is caught on main by the next push. Standard library only: it runs before any install.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WEB = "apps/web/"
DOCS = "docs/"
WEB_SOURCE_DIRS = ("apps/web/src", "apps/web/api", "apps/web/scripts")
WEB_SOURCE_SUFFIXES = {".ts", ".tsx", ".js", ".mjs", ".cjs", ".json", ".html", ".css"}


def _is_docs(path: str) -> bool:
    return path.startswith(DOCS) or ("/" not in path and path.endswith(".md"))


def _texts(root: Path, dirs: tuple[str, ...], suffixes: set[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for d in dirs:
        base = root / d
        if not base.is_dir():
            continue
        for p in base.rglob("*"):
            if p.is_file() and p.suffix in suffixes and "node_modules" not in p.parts:
                try:
                    out[p.relative_to(root).as_posix()] = p.read_text(errors="replace")
                except OSError:
                    continue
    return out


def _test_files(root: Path) -> dict[str, str]:
    return {k: v for k, v in _texts(root, ("tests",), {".py"}).items() if re.search(r"(^|/)test_[^/]*\.py$", k)}


def decide(event: str, changed: list[str], root: Path = ROOT) -> dict[str, str]:
    changed = sorted({c.strip() for c in changed if c.strip()})
    if event != "pull_request" or not changed:
        return {"python": "full", "pytest_args": "", "web": "true", "image": "true"}
    web_files = [c for c in changed if c.startswith(WEB)]
    docs_files = [c for c in changed if _is_docs(c)]
    other = [c for c in changed if c not in web_files and c not in docs_files]
    if other:
        python, args = "full", ""
    else:
        words = {Path(c).name for c in changed}
        if docs_files:
            words.add("docs")
        if web_files:
            words.add("apps")
        picked = sorted(f for f, text in _test_files(root).items() if any(w in text for w in words))
        python, args = ("subset", " ".join(picked)) if picked else ("none", "")
    if web_files or any(c.startswith(".github/") or "/" not in c for c in other):
        web = True
    else:
        web_text = "\n".join(_texts(root, WEB_SOURCE_DIRS, WEB_SOURCE_SUFFIXES).values())
        web = any(Path(c).name in web_text for c in changed)
    return {"python": python, "pytest_args": args, "web": str(web).lower(), "image": str(bool(other)).lower()}


def main(argv: list[str]) -> int:
    event = argv[1] if len(argv) > 1 else ""
    for key, value in decide(event, sys.stdin.read().splitlines()).items():
        print(f"{key}={value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
