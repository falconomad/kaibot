"""#1237 (audit 4, D4-3): the daily store's last session against a second free source (Massive grouped daily).

python scripts/fetch_crosscheck.py --env ~/Projects/kaibot-secrets/.env       one request, compare, report
python scripts/fetch_crosscheck.py --file grouped.json --session 2026-12-11   compare a saved answer (offline)

One request to Massive's grouped daily bars (unadjusted) under the `massive` budget of config/sources.yaml, key
MASSIVE_API_KEY from the --env file (sent as a header, never printed). Session: the store's "fetch complete"
marker's session, else the newest stored last bar. Report: <data>/daily/check/second_source.json
(src/kaibot/ingest/price_crosscheck.py); the last line printed is the verdict (OK, WARN, UNAVAILABLE). Report only:
exit 0 whatever the verdict; 1 when there is no key, no store or the request failed. The night job
(scripts/fetch_daily.sh) runs it after the download and never lets it change its own exit code.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import UTC, date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from kaibot.common.http import HttpError, get  # noqa: E402
from kaibot.common.secret_files import read_names  # noqa: E402
from kaibot.ingest import daily_bars as db  # noqa: E402
from kaibot.ingest import price_crosscheck as pc  # noqa: E402


def session_of(root: Path) -> date | None:
    done = db.read_complete(root) or {}
    if done.get("through"):
        from kaibot.ingest.nyse_sessions import sessions

        d = date.fromisoformat(done["through"])
        return sessions(date(d.year - 1, 1, 1), d)[-1]
    lasts = [db.read_meta(db.bars_path(root, k)).get("last", "") for k in db.store_keys(root)]
    return date.fromisoformat(max(lasts)) if any(lasts) else None


def main(argv: list[str] | None = None, now: datetime | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--env", help="the .env holding MASSIVE_API_KEY")
    ap.add_argument("--data", default=str(ROOT / "data"), help="the folder holding daily/")
    ap.add_argument("--file", help="a saved grouped-daily JSON answer (offline)")
    ap.add_argument("--session", help="the session to compare (default: the store's)")
    a = ap.parse_args(argv)
    now = now or datetime.now(UTC)
    root = Path(a.data) / "daily"
    day = date.fromisoformat(a.session) if a.session else session_of(root)
    if day is None:
        print("UNAVAILABLE: no daily store to compare")
        return 1
    if a.file:
        doc = json.loads(Path(a.file).read_text())
    else:
        key = (read_names(a.env, ["MASSIVE_API_KEY"]) if a.env else {}).get("MASSIVE_API_KEY") \
            or os.environ.get("MASSIVE_API_KEY", "")
        if not key:
            print("UNAVAILABLE: no MASSIVE_API_KEY (the second-source check needs the free key)")
            return 1
        try:
            r = get(pc.URL.format(day=day.isoformat()), source=pc.SOURCE, params={"adjusted": "false"},
                    headers={"Authorization": f"Bearer {key}"}, attempts=3, max_bytes=64 * 1024 * 1024)
            doc = json.loads(r.body)
        except (HttpError, ValueError) as e:
            status = getattr(e, "status", "?")
            print(f"UNAVAILABLE: the second source did not answer (HTTP {status})")
            return 1
    rep = pc.compare(pc.store_session(root, day), pc.parse_grouped(doc), day, now)
    pc.write_report(root, rep)
    for c in rep.get("closes", [])[:20]:
        print(f"  {c['key']}: close {c['ours']} here, {c['theirs']} at {pc.SOURCE} ({c['rel']:.2%})")
    print(f"{rep['verdict']}: {rep['why']} ({root / pc.REPORT})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
