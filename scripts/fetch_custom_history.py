"""#1015: download the 10-year daily history of the custom-list tickers the dashboard queued (migration 0062).

    python scripts/fetch_custom_history.py [--env ~/Projects/kaibot-secrets/.env] [--data data] [--per-min 40]
    python scripts/fetch_custom_history.py --status       the open requests and what the store holds (no Alpaca)

Run by the night job (scripts/service_run.sh daily) right after ./scripts/fetch_daily.sh, so nobody has to start
it. It takes the daily store's fetch lock (data/fetch_daily.lock: never two downloads at once) and, for every
request of `kaibot.history_request` that is queued (or downloading, after a run that stopped), and every ready one
(kept current), does what the index names get every night:
  1. daily bars from 2016 under the plain ticker (`daily_bars.fetch_key`: raw bars with each bar's availability time,
     20:15 ET of its session, plus Alpaca's adjusted reference); a ticker the index download already holds is ready
     under the index's key and never fetched twice;
  2. holes.csv, the manifest (keys.csv) and <store>/hand_picked.csv;
  3. the corporate actions of every stored key (`daily_bars.sync_actions`, as fetch_daily.py);
  4. the point-in-time store check (scripts/check_pit_store.py; its verdict goes into the log, as fetch_daily.sh);
and writes each ticker's status back: ready, or failed with the reason in plain words (a ticker Alpaca does not know,
or a delisted one, says so). Alpaca unreachable: the requests wait for the next night (failed after 3 nights).

Keys: the Alpaca pair and the Supabase service key from the engine's .env (the service key writes only this table's
rows). Never prints key values. Exit: 0 done (or nothing to do), 3 migration 0062 not applied yet (a warning), 1 a
download, the corporate actions or Supabase failed (the night job's alarm).
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
from fetch_daily import LOCK, action_periods, fetch_lock  # noqa: E402
from fetch_history import DEFAULT_ENV, load_env  # noqa: E402

from kaibot.common import switches  # noqa: E402
from kaibot.common.http import HttpError  # noqa: E402
from kaibot.ingest import daily_bars as db  # noqa: E402
from kaibot.ingest import history_requests as hr  # noqa: E402
from kaibot.ingest.alpaca_history import ET  # noqa: E402

NOT_APPLIED = ("PGRST205", "42P01", "does not exist", "Could not find the table")


def universe_symbols(path: Path) -> set[str]:
    cfg = yaml.safe_load(Path(path).read_text())
    return {str(s) for syms in cfg["sectors"].values() for s in syms} | set(cfg["sectors"]) | {cfg["market"]}


def make_fetch(api, root: Path, now: datetime, log=print):
    """`fetch(plan)` for `history_requests.drain`: one key through `daily_bars.fetch_key` (the index's fetch). A
    request the owner made asks Alpaca again even when an earlier night left a hole marker (retry_holes). The live path
    reads none of these keys, so their revisions never count for the hold of the live store (D9-1): a note only."""

    def fetch(p: hr.Plan):
        try:
            out = db.fetch_key(api, db.Request(p.symbol), root, db.START, now, retry_holes=True, pending=False)
        except HttpError as e:  # 429, 5xx, no network: SKIP_STATUSES (400/404/422) come back as a hole instead
            raise hr.Unreachable(e.status) from None
        if out.revised:
            log(f"{p.symbol}: Alpaca changed {out.revised} stored value(s), each a row of {db.revisions_path(root)}; "
                "the live path does not read this ticker, so they do not count for the hold")
        return out

    return fetch


def meta_of(root: Path):
    def meta(key: str) -> dict:
        p = db.bars_path(root, key)
        return db.read_meta(p) if p.exists() else {}

    return meta


def pit_check(data: Path, log=print) -> int:
    """scripts/check_pit_store.py, as fetch_daily.sh runs it: the verdict line into the log. Never fails the run."""
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "check_pit_store.py"), "--data", str(data)],
                       capture_output=True, text=True, cwd=ROOT)
    lines = (r.stdout or "").strip().splitlines()
    log(f"Point-in-time store check (exit {r.returncode}): {lines[-1] if lines else (r.stderr or '').strip()[-200:]}")
    return r.returncode


def connect(env_file: str):
    """(Alpaca, Store) from the engine's .env, or the process environment (decision 11: env-only settings)."""
    from kaibot.engine.config import DEFAULT_SUPABASE_URL
    from kaibot.engine.store import Store
    from kaibot.ingest.alpaca_history import Alpaca
    from kaibot.ingest.certs import ensure_ca_bundle

    p = Path(env_file).expanduser()
    env = load_env(p) if p.is_file() else dict(os.environ)
    key, secret = env.get("ALPACA_API_KEY"), env.get("ALPACA_API_SECRET") or env.get("ALPACA_SECRET")
    service = env.get("SUPABASE_SERVICE_KEY") or env.get("SUPABASE_SERVICE_ROLE_KEY")
    if not key or not secret or not service:
        raise SystemExit(f"ALPACA_API_KEY, ALPACA_SECRET and SUPABASE_SERVICE_KEY must be set in {p}")
    ensure_ca_bundle()
    store = Store(env.get("SUPABASE_URL") or DEFAULT_SUPABASE_URL, service)
    return (lambda per_min: Alpaca(key, secret, per_min=per_min)), store


def run(store, api, data: Path, universe: set[str], now: datetime, log=print, check=pit_check) -> int:
    """The whole night step on an open lock-free store; `store` and `api` injected (tests: fakes)."""
    root = data / db.STORE
    if not db.store_keys(root):
        log(f"No daily store under {root} yet: run ./scripts/fetch_daily.sh first. The requests wait.")
        return 0
    try:
        open_rows = store.select(hr.TABLE, {"status": "in.(queued,downloading)", "select": "symbol", "limit": "1"})
    except Exception as e:  # noqa: BLE001 - the table may not exist yet, or Supabase is down
        if any(s in str(e) for s in NOT_APPLIED):
            log("kaibot.history_request does not exist yet (migration 0062 not applied): nothing to download.")
            return 3
        log(f"Supabase could not be read ({type(e).__name__}: {str(e)[:200]}). The requests wait for the next night.")
        return 1
    with fetch_lock(root) as got:
        if not got:
            log(f"Another daily fetch is running (lock {Path(root).resolve().parent / LOCK}): the requests wait for "
                "the next run.")
            return 0
        res = hr.drain(store, make_fetch(api, root, now, log), store_keys=lambda: db.store_keys(root),
                       universe=universe, meta=meta_of(root), start=db.START, through=db.complete_through(now), log=log)
        listed = hr.write_hand_picked(root, res["hand_picked"], universe)
        log(f"Custom-list history: {res['rows']} requests read; {res['ready']} ready, {res['failed']} failed, "
            f"{res['queued']} waiting for the next night, {res['refreshed']} kept current; {len(res['fetched_keys'])} "
            f"keys downloaded; {listed} hand-picked keys in {root / hr.HAND_PICKED}.")
        if not res["rows"] and not open_rows:
            return 0
        db.write_holes(root)
        info = db.write_manifest(root, now)
        log(f"Manifest: {info['rows']} keys ({len(info['added'])} new).")
        if res["fetched_keys"]:
            try:
                db.sync_actions(api, root, db.START, now, log=log, periods=action_periods(now.astimezone(ET).date()))
            except (HttpError, ValueError) as e:
                log(f"Corporate actions failed ({type(e).__name__}: {e}). The bars are stored; prices cannot be "
                    "adjusted until the next night's run.")
                return 1
    if res["fetched_keys"]:
        check(data, log)
    return 1 if res["stopped"] is not None else 0


def status(store, data: Path, log=print) -> int:
    rows = store.select(hr.TABLE, {"order": "status.asc,symbol.asc", "limit": "2000"})
    for r in rows:
        log(f"{r['symbol']:6} {r['status']:11} {r.get('store_key') or '':18} {r.get('first_bar') or ''}.."
            f"{r.get('last_bar') or ''} {r.get('reason') or ''}")
    log(f"{len(rows)} requests; {len(hr.read_hand_picked(data / db.STORE))} hand-picked keys in the store")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--env", default=switches.text("KAIBOT_ENV_FILE") or DEFAULT_ENV)
    ap.add_argument("--data", default=str(ROOT / "data"))
    ap.add_argument("--universe", default=str(ROOT / "config" / "universe_history.yaml"))
    ap.add_argument("--per-min", type=int, default=40, help="Alpaca request budget (the engine may be running)")
    ap.add_argument("--status", action="store_true", help="list the requests and exit (no Alpaca)")
    a = ap.parse_args(argv)
    make_api, store = connect(a.env)
    if a.status:
        return status(store, Path(a.data))
    return run(store, make_api(a.per_min), Path(a.data), universe_symbols(Path(a.universe)), datetime.now(UTC))


if __name__ == "__main__":
    raise SystemExit(main())
