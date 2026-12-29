"""Print the SQL that publishes one agreement text (migration 0123, docs/legal/README.md). It touches no database.

    python3 scripts/agreement_publish.py statements 1.0
    python3 scripts/agreement_publish.py privacy 1.0 --details ~/kaibo-operator.json
    python3 scripts/agreement_publish.py terms 1.0 --details ~/kaibo-operator.json [--changes changes.json]

The details file is needed only when a text names the operator as `{{operator}}` and `{{contact}}`
(docs/legal/README.md): {"operator": "...", "contact": "..."}. It must never be in this repository.
A placeholder without a value stops the script. Changes: [{"title", "before", "after"}],
shown to people who agreed to the version before."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

LEGAL = Path(__file__).resolve().parents[1] / "docs" / "legal"
DOCS = ("statements", "privacy", "terms")  # the order to publish them in: the terms switch the requirement on


def fill(text: str, details: dict[str, str]) -> str:
    left = sorted({k for k in re.findall(r"\{\{(\w+)\}\}", text) if not str(details.get(k, "")).strip()})
    if left:
        raise SystemExit(f"no value for: {', '.join(left)}")
    return re.sub(r"\{\{(\w+)\}\}", lambda m: str(details[m.group(1)]).strip(), text).strip() + "\n"


def lit(s: str) -> str:
    if "\\" in s:
        raise SystemExit("a backslash in the text or the changes: write it without one")
    return "'" + s.replace("'", "''") + "'"


def statement(doc: str, version: str, body: str, changes: list[dict]) -> str:
    if not re.fullmatch(r"\d+\.\d+", version):
        raise SystemExit("the version is two numbers, such as 1.0")
    for c in changes:
        if set(c) != {"title", "before", "after"} or not all(isinstance(v, str) for v in c.values()):
            raise SystemExit("each change is {title, before, after}, all text")
    return (f"select doc, version, sha256 from kaibot.agreement_publish({lit(doc)}, {lit(version)}, {lit(body)}, "
            f"{lit(json.dumps(changes, ensure_ascii=False))}::jsonb);\n")


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("doc", choices=DOCS)
    p.add_argument("version")
    p.add_argument("--details", type=Path)
    p.add_argument("--changes", type=Path)
    a = p.parse_args(argv)
    details = json.loads(a.details.expanduser().read_text()) if a.details else {}
    changes = json.loads(a.changes.read_text()) if a.changes else []
    sys.stdout.write(statement(a.doc, a.version, fill((LEGAL / f"{a.doc}.md").read_text(), details), changes))


if __name__ == "__main__":
    main()
