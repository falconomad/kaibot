#!/usr/bin/env python3
"""Audit 6 O-4 (#1552): is the owner's restore drill recent? The newest docs/ops/drill_records/<YYYY-MM-DD>-restore.md
must be at most 35 days old. Run monthly by .github/workflows/restore-drill-age.yml, which opens an issue when not.

    python scripts/restore_drill_age.py [--records DIR] [--today YYYY-MM-DD]

Exit 0 and one line when recent; exit 1 and the reason when there is none or the newest is older. Stdlib only."""

from __future__ import annotations

import argparse
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RECORDS = ROOT / "docs" / "ops" / "drill_records"
MAX_DAYS = 35
NAME = re.compile(r"^(\d{4}-\d{2}-\d{2})-restore\.md$")


def check(records: Path, today: str | None = None, max_days: int = MAX_DAYS) -> tuple[int, str]:
    t = date.fromisoformat(today) if today else date.today()
    found = sorted((m[1], p.name) for p in records.glob("*-restore.md") if (m := NAME.match(p.name)))
    if not found:
        return 1, (f"no restore drill record in {records.name}/: no restore has been proven on the Mac "
                   "(docs/ops/backup_restore.md, \"The owner's restore drill\")")
    day, name = found[-1]
    age = (t - date.fromisoformat(day)).days
    if age > max_days:
        return 1, (f"newest restore drill record: {name} ({age} days old, more than {max_days}): run the restore "
                   "drill again (docs/ops/backup_restore.md, \"The owner's restore drill\")")
    return 0, f"newest restore drill record: {name} ({age} days old)"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--records", type=Path, default=RECORDS)
    ap.add_argument("--today")
    a = ap.parse_args(argv)
    code, msg = check(a.records, a.today)
    print(msg)
    return code


if __name__ == "__main__":
    sys.exit(main())
