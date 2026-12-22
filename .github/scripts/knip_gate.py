"""#1604 (audit 7 N7-5): new dead code in apps/web fails the build.

Reads `knip --production --reporter json` (config .github/knip/web.json) and compares every finding with the
baseline (.github/knip/web-baseline.json): the dead code that was already there on 22 Dec 2026, for frontend to
remove. A finding not in the baseline fails the step. A baseline entry knip no longer reports is only a notice
(frontend removing dead code never turns this red); QA-Ops prunes the baseline.

    python3 .github/scripts/knip_gate.py knip.json .github/knip/web-baseline.json
    python3 .github/scripts/knip_gate.py knip.json .github/knip/web-baseline.json --write   # rebuild the baseline
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

KINDS = ("files", "dependencies", "devDependencies", "optionalPeerDependencies", "unlisted", "binaries",
         "unresolved", "exports", "nsExports", "types", "nsTypes", "enumMembers", "classMembers", "duplicates")


def findings(report: dict) -> set[str]:
    """Every finding as one line "kind file symbol" (symbol "" for a whole file)."""
    out: set[str] = set()
    for f in report.get("files") or []:  # older knip reporters list unused files at the top
        out.add(f"files {f} ")
    for issue in report.get("issues") or []:
        file = issue.get("file", "")
        for kind in KINDS:
            items = issue.get(kind)
            if not items:
                continue
            if kind == "files":
                out.add(f"files {file} ")
                continue
            if isinstance(items, dict):  # enum/class members: {parent: [members]}
                items = [{"name": f"{k}.{m.get('name', m)}"} for k, ms in items.items() for m in ms]
            for it in items:
                if isinstance(it, list):  # duplicates: [[{name}, {name}], ...] or [{name}, ...]
                    name = "|".join(sorted(x.get("name", "") for x in it))
                else:
                    name = it.get("name", "") if isinstance(it, dict) else str(it)
                out.add(f"{kind} {file} {name}")
    return out


def main(argv: list[str]) -> int:
    report = json.loads(Path(argv[1]).read_text())
    base_path = Path(argv[2])
    now = findings(report)
    if "--write" in argv:
        base_path.write_text(json.dumps(sorted(now), indent=1) + "\n")
        print(f"baseline written: {len(now)} findings")
        return 0
    base = set(json.loads(base_path.read_text()))
    new, gone = sorted(now - base), sorted(base - now)
    for g in gone:
        print(f"::notice::knip: no longer dead (remove from {base_path}): {g}")
    for n in new:
        print(f"::error::knip --production: new dead code in apps/web: {n}")
    print(f"knip: {len(now)} findings, {len(base)} in the baseline, {len(new)} new, {len(gone)} gone")
    if new:
        print("Remove the unused file/export/dependency, or use it. Test-only helpers go under the test globs of "
              ".github/knip/web.json. Do not add to the baseline.")
    return 1 if new else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
