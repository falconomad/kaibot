"""#1375: write the held stocks' daily closes and 100-day average into kaibot.daily_close (migration 0076), for the
stock sheet's price chart (kb_price_history). Display only: the engine never reads the table.

    python scripts/fetch_daily_close.py [--env ~/Projects/kaibot-secrets/.env] [--data data] [--dry-run]

Run by ./scripts/fetch_daily.sh after the night's download and its checks. Reads only the local daily store (no
market-data request, no new source: config/sources.yaml unchanged); asks Supabase for the symbols any run holds or
held (kaibot.daily_close_targets(), plus SPY) and upserts the last 200 sessions of each on the newest split basis
(src/kaibot/ingest/daily_close.py). Sessions only up to the store's fetch-complete marker (point in time).

Keys: the Supabase service key from the engine's .env, or the process environment; never printed.
Exit: 0 written (or nothing to do), 3 migration 0076 not applied yet (a warning), 1 Supabase or the store failed.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from kaibot.ingest import daily_bars as db  # noqa: E402
from kaibot.ingest import daily_close as dc  # noqa: E402

NOT_APPLIED = ("daily_close", "PGRST202", "PGRST205", "42P01", "42883")


def connect(env_file: str):
    from fetch_history import load_env

    from kaibot.engine.config import DEFAULT_SUPABASE_URL
    from kaibot.engine.store import Store
    from kaibot.ingest.certs import ensure_ca_bundle

    p = Path(env_file).expanduser()
    env = load_env(p) if p.is_file() else dict(os.environ)
    service = env.get("SUPABASE_SERVICE_KEY") or env.get("SUPABASE_SERVICE_ROLE_KEY")
    if not service:
        raise SystemExit(f"SUPABASE_SERVICE_KEY must be set in {p} or the environment")
    ensure_ca_bundle()
    return Store(env.get("SUPABASE_URL") or DEFAULT_SUPABASE_URL, service)


def run(store, data: Path, dry_run: bool = False, log=print) -> int:
    root = data / db.STORE
    try:
        targets = store.rpc(dc.TARGETS_FN, {}) or []
    except Exception as e:  # noqa: BLE001 - the function may not exist yet, or Supabase is down
        if any(s in str(e) for s in NOT_APPLIED):
            log("daily closes (#1375): kaibot.daily_close_targets does not exist yet (migration 0076 not applied); "
                "nothing written.")
            return 3
        log(f"daily closes (#1375): Supabase could not be read ({type(e).__name__}: {str(e)[:200]}).")
        return 1
    try:
        res = dc.build(root, [str(s) for s in targets])
    except (OSError, ValueError) as e:
        log(f"daily closes (#1375): the store could not be read ({type(e).__name__}: {str(e)[:200]}).")
        return 1
    if not res.rows:
        log(f"daily closes (#1375): nothing written ({res.reason or 'no rows'}).")
        return 0
    if res.missing:
        log(f"daily closes (#1375): no bars in the store for {', '.join(res.missing[:20])}"
            f"{' …' if len(res.missing) > 20 else ''}")
    if dry_run:
        log(f"daily closes (#1375): DRY RUN, {len(res.rows)} rows for {len(res.written)} symbols through "
            f"{res.through}; nothing written.")
        return 0
    try:
        n = dc.write(store, res.rows)
    except Exception as e:  # noqa: BLE001
        if any(s in str(e) for s in NOT_APPLIED):
            log("daily closes (#1375): kaibot.daily_close does not exist yet (migration 0076 not applied).")
            return 3
        log(f"daily closes (#1375): the write failed ({type(e).__name__}: {str(e)[:200]}).")
        return 1
    log(f"daily closes (#1375): {n} rows for {len(res.written)} symbols through {res.through} "
        f"(split basis as of {res.rows[0]['adjusted_as_of']}).")
    return 0


def main(argv: list[str] | None = None) -> int:
    from fetch_history import DEFAULT_ENV

    from kaibot.common import switches

    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--env", default=switches.text("KAIBOT_ENV_FILE") or DEFAULT_ENV)
    ap.add_argument("--data", default=str(ROOT / "data"))
    ap.add_argument("--dry-run", action="store_true", help="build the rows and say how many; write nothing")
    a = ap.parse_args(argv)
    return run(connect(a.env), Path(a.data), a.dry_run)


if __name__ == "__main__":
    raise SystemExit(main())
