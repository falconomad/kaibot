#!/usr/bin/env python
"""Are the daily store's bars still the regular session's? (23/5 overnight trading, 7 Dec 2026) Read-only.

    .venv/bin/python scripts/check_session_envelope.py --data data            # the store's last session
    .venv/bin/python scripts/check_session_envelope.py --data data --session 2026-12-07 --json

For the store's last session (or --session), every stored daily bar's open, high, low and close must lie inside the
range of Alpaca's SIP minute bars of the regular session (09:30 through the close's minute; the open and close, the
official auction prints, only against that range, #1069). If Alpaca's daily bar starts to
include pre-market, after-hours or overnight prints (its announced combined 24/5 bars), they will not: the verdict
is FAIL. Logic and thresholds: src/kaibot/ingest/session_envelope.py. scripts/fetch_daily.sh runs it every night
after the download; a FAIL is pinged to the engine's Healthchecks check and never changes that script's exit code.
The Docker image's fetch (engine/fetch.py, #1069) runs it after its download too; the engine reads the saved report
and writes a FAIL as the critical event `daily_bars_off_session`.

Last line "OK: ..." or "FAIL: ..."; the report is saved to <data>/daily/check/envelope.json.
Exit 0: OK; 1: FAIL; 2: no store, no keys or no session. Never prints key values.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
from fetch_history import DEFAULT_ENV, load_env  # noqa: E402

from kaibot.common import switches  # noqa: E402
from kaibot.ingest import daily_bars as db  # noqa: E402
from kaibot.ingest import nyse_sessions  # noqa: E402
from kaibot.ingest import session_envelope as se  # noqa: E402


def last_session(root: Path) -> date | None:
    """The last session the store holds a bar of the market fund for."""
    import pyarrow.parquet as pq

    p = db.bars_path(root, se.MARKET)
    if not p.exists():
        return None
    dates = pq.read_table(p, columns=["date"]).column("date").to_pylist()
    return max(dates) if dates else None


def main(argv: list[str] | None = None, api=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--data", default="data")
    ap.add_argument("--env", default=switches.text("KAIBOT_ENV_FILE") or DEFAULT_ENV, help=".env with the Alpaca keys")
    ap.add_argument("--session", default="", help="YYYY-MM-DD (default: the store's last session)")
    ap.add_argument("--per-min", type=int, default=40, help="request budget for this run")
    ap.add_argument("--json", action="store_true", help="print the report as JSON before the verdict")
    a = ap.parse_args(argv)
    root = Path(a.data) / db.STORE
    if not db.store_keys(root):
        print(f"FAIL: no daily bars under {root}")
        return 2
    session = date.fromisoformat(a.session) if a.session else last_session(root)
    if session is None:
        print(f"FAIL: the store has no bar of {se.MARKET}")
        return 2
    close = "13:00" if nyse_sessions.early_close(session) else "16:00"
    if api is None:
        env_path = Path(a.env).expanduser()
        env = load_env(env_path) if env_path.is_file() else dict(os.environ)
        key, secret = env.get("ALPACA_API_KEY"), env.get("ALPACA_API_SECRET") or env.get("ALPACA_SECRET")
        if not key or not secret:
            print("FAIL: ALPACA_API_KEY and ALPACA_API_SECRET (or ALPACA_SECRET) must be set")
            return 2
        from kaibot.ingest.alpaca_history import Alpaca
        from kaibot.ingest.certs import ensure_ca_bundle

        ensure_ca_bundle()
        api = Alpaca(key, secret, per_min=a.per_min)
    rep = se.check(api, root, session, close)
    out = root / "check"
    out.mkdir(parents=True, exist_ok=True)
    (out / "envelope.json").write_text(json.dumps(rep, indent=1) + "\n")
    if a.json:
        print(json.dumps(rep, indent=1))
    for line in rep["findings"][:20]:
        print(line)
    if len(rep["findings"]) > 20:
        print(f"... and {len(rep['findings']) - 20} more ({out / 'envelope.json'})")
    print(f"{rep['verdict']}: {rep['session']}: {rep['why']}")
    return 0 if rep["verdict"] == "OK" else 1


if __name__ == "__main__":
    raise SystemExit(main())
