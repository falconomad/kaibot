"""#1526 (audit 6, D6-5): the night's data alarms (src/kaibot/ingest/data_alarms.py), at the end of fetch_daily.sh.

python scripts/fetch_alarms.py --data data --second-source "<its last line>" --holdings "<its last line>"

Prints one line per alarm (an open revision hold once per hold, a second-source or holdings WARN, a source that has
not answered on 3 nights in a row, then every 28 days) and exits 1 when there is one, 0 when there is none;
fetch_daily.sh then sends the lines as one Healthchecks /fail ping and, only when that ping was delivered, runs
`fetch_alarms.py --delivered`: an outage counts as said from then on (#2051). Offline; reads and writes only
<data>/daily/check/.
"""

from __future__ import annotations

import argparse
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from kaibot.ingest import data_alarms  # noqa: E402


def main(argv: list[str] | None = None, now: datetime | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", default=str(ROOT / "data"), help="the folder holding daily/")
    ap.add_argument("--second-source", default="", help="the second-source check's last printed line")
    ap.add_argument("--holdings", default="", help="the index-holdings check's last printed line")
    ap.add_argument("--revisions-only", action="store_true",
                    help="the download stopped on a revision hold: only that alarm (the two checks did not run)")
    ap.add_argument("--delivered", action="store_true",
                    help="the ping with the last run's alarm was delivered: record its outages as said, check nothing")
    a = ap.parse_args(argv)
    if a.delivered:
        names = data_alarms.outages_delivered(Path(a.data) / "daily")
        print(f"OK: delivered{', said: ' + ', '.join(names) if names else ''}")
        return 0
    lines = data_alarms.night_alarms(Path(a.data) / "daily", now or datetime.now(UTC), a.second_source, a.holdings,
                                     revisions_only=a.revisions_only)
    if not lines:
        print("OK: no data alarm tonight")
        return 0
    print("ALARM: " + " | ".join(lines))
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
