"""Download the daily bar store (story S84, #124): RAW daily bars from 2016 plus splits and dividends. Resumable.

    ./scripts/fetch_daily.sh                  the one command: universe, former members, corporate actions, checks
    python scripts/fetch_daily.py             SPY, the sector ETFs and every stock of config/universe_history.yaml
    python scripts/fetch_daily.py --symbols-file data/universe/former_members.csv
                                              ... plus every line `symbol,asof_date` of that file (story S83): the
                                              ticker is requested as of that date, so a retired or reused ticker
                                              returns the company that had it then; stored as SYMBOL@DATE
    python scripts/fetch_daily.py --pit-universe
                                              ... plus every company of the point-in-time S&P 500 that the universe
                                              file does not cover, built from the checkout's membership itself
                                              (sp500_pit.Membership.former_members, #847): what fetch_daily.sh asks
                                              every night, so a committed index change is fetched the next night
                                              without rebuilding data/universe/former_members.csv by hand
    python scripts/fetch_daily.py --symbols NBIS,CRWV    SPY plus exactly these instead of the universe
    python scripts/fetch_daily.py --key SKYD@2026-11-05 --retry-holes
                                              exactly this point-in-time store key (#812), and nothing else: it
                                              must be a key sp500_pit.Membership names (the store's own key, #846),
                                              run under data/fetch_daily.lock (the research runner's job)
    python scripts/fetch_daily.py --status    what is stored
    python scripts/fetch_daily.py --write-manifest
                                              offline, no keys, seconds: write <data>/daily/keys.csv, the list of
                                              the keys the store holds, from its own files (#846). Read-only
                                              towards the bars. Every download writes it too; this is for a store
                                              that was filled before the manifest existed. With the manifest (or
                                              the store's files) a --key must be the key the store already holds
                                              for its company, or, when it holds none, the one a first fetch writes
    python scripts/fetch_daily.py --check     offline checks: minute history against daily bars on a sample, and
                                              the corporate-actions table against Alpaca's adjusted bars, and
                                              the integrity of every stored series (daily_integrity, #169).
                                              Exit 0: no error inside the live 600-day window (older errors are
                                              listed as old findings); 3: an error inside it; 1: no store

A key that is already complete is skipped, so stopping and starting again costs nothing. Per key: one request for
the raw bars and one for Alpaca's own adjusted series (used only by the check; --no-reference skips it). The
corporate actions of every stored key are fetched again on every run (a few dozen requests).
Writes only under <data>/daily. The live engine reads that store every evening (its multi-day decision and the
daily-data checks): a key fetched here is live data, not research data only (audit 3, D-18). Data: Alpaca SIP
history >= 15 min old under the shared `alpaca` budget (config/sources.yaml). Never prints key values.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from collections.abc import Callable
from contextlib import contextmanager
from datetime import UTC, date, datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
from fetch_history import DEFAULT_ENV, load_env, select_symbols  # noqa: E402

from kaibot.common import switches  # noqa: E402  (M10 1.23: KAIBOT_* as declared there)
from kaibot.common.http import HttpError  # noqa: E402
from kaibot.ingest import daily_bars as db  # noqa: E402
from kaibot.ingest import data_alarms  # noqa: E402  (#1526: the revision hold)
from kaibot.ingest.alpaca_history import ET, Alpaca  # noqa: E402
from kaibot.ingest.certs import CERT_HINT, ensure_ca_bundle  # noqa: E402

LOCK = "fetch_daily.lock"  # the lock scripts/fetch_daily.sh runs under (scripts/fetch_lock.py, #692)
REFUSED_IN_A_ROW = 3  # this many refusals before anything was stored means the request is wrong, not the ticker
# D6-10 (#1589): Alpaca allows 200 requests a minute per account, the engine's own budget is 150 (sources.yaml).
# fetch_daily.sh picks 40/min when the engine runs at its start, 120 otherwise; an engine that starts later is seen
# here, every ENGINE_RECHECK_S, and the run slows to ENGINE_PER_MIN for the rest of it (150 + 40 < 200).
ENGINE_PER_MIN = 40
ENGINE_RECHECK_S = 30.0


def engine_running() -> bool:
    """Is a Kaibot engine process running on this machine (the check fetch_daily.sh makes at its start)?"""
    try:
        return subprocess.run(["pgrep", "-f", "kaibot.engine"], capture_output=True, timeout=5).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


class EngineWatch:
    """D6-10: slows a run's Alpaca budget to ENGINE_PER_MIN once an engine is seen running, checking at most every
    ENGINE_RECHECK_S. Never speeds a run up again. `probe` and `clock` are for tests."""

    def __init__(self, api, per_min: int | None, probe: Callable[[], bool] = engine_running,
                 clock: Callable[[], float] = time.monotonic, every_s: float = ENGINE_RECHECK_S) -> None:
        self.api, self.per_min, self.probe, self.clock, self.every_s = api, per_min, probe, clock, every_s
        self.slowed = per_min is not None and per_min <= ENGINE_PER_MIN
        self._next = -float("inf")

    def check(self) -> bool:
        """Probe when due; True when this call slowed the run down."""
        if self.slowed or not hasattr(self.api, "budget"):
            return False
        now = self.clock()
        if now < self._next:
            return False
        self._next = now + self.every_s
        if not self.probe():
            return False
        from kaibot.common.ratelimit import REGISTRY, BudgetSpec

        old = self.api.budget
        new = REGISTRY.tighten("alpaca", BudgetSpec(((ENGINE_PER_MIN, 60.0),)))
        last = getattr(old, "_last", None)  # the new window starts empty: first let the old minute run out
        if isinstance(last, int | float) and last > -float("inf"):
            new.backoff(last + 60.0 - new.clock.monotonic())
        self.api.budget = new
        self.slowed = True
        return True


def member_keys(root: Path, today: date) -> set[str]:
    """D6-9 (#1589): the SYMBOL@ASOF keys of today's index members (the store's own key for each, else the key a
    first fetch writes). Such a key is never an ended series: a long suspension is asked again each night. Empty
    (the old rule: 10 days without a bar ends a dated key) when the membership cannot be read."""
    try:
        from kaibot.ingest.sp500_pit import Membership

        m = Membership.load(today=today, store=root if Path(root).is_dir() else None)
        return {k for c in m.current() for k in m.keys(c) if "@" in k}
    except (OSError, ValueError, KeyError) as e:
        print(f"Index members not read ({type(e).__name__}): a dated key 10 days without a bar counts as ended",
              flush=True)
        return set()


def build_requests(a: argparse.Namespace, today: date) -> list[db.Request]:
    """Everything the command line asks for, checked before any key is read or any request is sent."""
    try:
        start = date.fromisoformat(a.start)
    except ValueError:
        raise SystemExit(f"--start: expected YYYY-MM-DD, got {a.start!r}") from None
    if start >= today:
        raise SystemExit(f"--start {a.start} is not in the past")
    reqs: dict[str, db.Request] = {}
    if getattr(a, "key", None):
        if a.symbols or a.symbols_file or a.no_universe or a.pit_universe:
            raise SystemExit("--key downloads exactly those keys: not with --symbols, --symbols-file, --pit-universe "
                             "or --no-universe")
        known = pit_keys(Path(a.data) / db.STORE)
        for k in a.key:
            try:
                r = db.parse_key(k.strip())
            except ValueError:
                raise SystemExit(f"--key: expected SYMBOL@YYYY-MM-DD, got {k!r}") from None
            if r.asof is None or r.key != k.strip().upper() or not (start <= r.asof <= today):
                raise SystemExit(f"--key: expected SYMBOL@YYYY-MM-DD with a date between {start} and today, got {k!r}")
            if r.key not in known:
                raise SystemExit(f"--key {r.key}: not a key of the point-in-time universe (sp500_pit.Membership); "
                                 "only those keys are fetched one by one")
            reqs.setdefault(r.key, r)
        return list(reqs.values())
    if not a.no_universe:
        cfg = yaml.safe_load(Path(a.universe).read_text())
        for s in select_symbols(cfg, a.symbols):
            reqs.setdefault(s, db.Request(s))
    elif a.symbols:
        raise SystemExit("--symbols and --no-universe do not go together")
    for f in a.symbols_file or []:
        if not Path(f).is_file():
            raise SystemExit(f"--symbols-file: no file {f}")
        try:
            for r in db.read_symbols_file(f, start, today):
                reqs.setdefault(r.key, r)
        except ValueError as e:
            raise SystemExit(f"--symbols-file: {e}") from None
    data = getattr(a, "data", None)  # the store to attach (#846); a caller without --data proposes, as before
    if getattr(a, "pit_universe", False):
        for r in pit_requests(start, today, Path(data) / db.STORE if data else None):
            reqs.setdefault(r.key, r)
    if data and not a.no_universe and (getattr(a, "pit_universe", False) or a.symbols_file):
        # #1124: a full run also keeps every live SYMBOL@ASOF key of the store current, whatever this checkout's
        # membership knows (a Mac that booted on an older release fetched under the change log before SN and RKT)
        for r in store_live_requests(Path(data) / db.STORE, start, today):
            reqs.setdefault(r.key, r)
    if not reqs:
        raise SystemExit("nothing to download (--no-universe without --symbols-file or --pit-universe)")
    return list(reqs.values())


def pit_keys(root: Path | None = None) -> set[str]:
    """Every SYMBOL@ASOF store key the point-in-time universe names: for each company the key the store `root`
    already holds for it (its manifest and files, #846: a member's key never changes once written), else the key a
    first fetch writes (`sp500_pit.Membership.proposal`, a pure function of the change log)."""
    from kaibot.ingest.sp500_pit import Membership

    m = Membership.load(store=root if root is not None and Path(root).is_dir() else None)
    # #851 (D-8): and the old ticker's key of each committed join (joins.csv: DISCA@2022-04-01 for WBD)
    return {k for c in m.spells for k in m.keys(c) if "@" in k} | {j.old_key for j in m.joins()}


def pit_requests(start: date, today: date, root: Path | None = None) -> list[db.Request]:
    """#847 (audit 3, D-4): every company of the point-in-time S&P 500 the universe file does not download, as
    `fetch_sp500_history.py` writes them into data/universe/former_members.csv, but from the checkout's committed
    membership on `today` itself: an index change is fetched the night after it is committed, and a forgotten
    rebuild of the CSV can no longer leave a new member without bars. Checked like a --symbols-file line (a plain
    ticker, an as-of date between `start` and today); a line that fails names itself and nothing is sent. With the
    store `root` attached (#846) a company the store already holds is asked under the store's own key, never under
    a new proposal (a rename or a new STORE_DAY would otherwise fetch it again under another name)."""
    from kaibot.ingest.sp500_pit import Membership

    store = root if root is not None and Path(root).is_dir() else None
    rows = Membership.load(today=today, store=store).former_members()
    bad = [f"{s}@{d}" for s, d in rows if not (start <= d <= today)]
    out: dict[str, db.Request] = {}
    for s, d in rows:
        try:
            (sym,) = db.parse_symbols(s)
        except ValueError:
            bad.append(s)
            continue
        req = db.Request(sym, d)
        out.setdefault(req.key, req)
    if bad:
        raise SystemExit(f"--pit-universe: {len(bad)} lines of the membership cannot be asked: {', '.join(bad[:10])}")
    return list(out.values())


def store_live_requests(root: Path, start: date, today: date) -> list[db.Request]:
    """#1124: every SYMBOL@ASOF key the store holds bars under whose series is still alive (its last bar within
    DEAD_AFTER_DAYS of the session its file was fetched through), as a request under that very key.

    On 8 Dec 2026 the Mac booted on the release before #1079 and its engine started the night fetch at once: that
    checkout's change log had no SN or RKT, so it asked 742 keys, not 744, and wrote the "fetch complete" marker. The
    keys SN@2026-12-02 and RKT@2026-12-04, fetched on 7 Dec by the runner's --key jobs, kept their bars of 4 Dec and
    the full-index view had no bar of 7 Dec for two current members. A key's as-of date fixes its company, so asking
    it again only adds that company's newer sessions (point-in-time as before: each bar keeps its availability
    time). A key whose series has ended (delisted, or a key of a retired ticker no longer refreshed) is left alone,
    so no dead key is revived and no company's key changes (#845). Hole markers and plain keys are never added: a
    plain ticker asked today may be another company (hand-picked lists are fetched by their own job, #1015)."""
    out: list[db.Request] = []
    for k in db.store_keys(root):
        if "@" not in k:
            continue
        try:
            r = db.parse_key(k)
        except ValueError:
            continue
        if r.key != k or r.asof is None or not (start <= r.asof <= today):
            continue
        meta = db.read_meta(db.bars_path(root, k))
        try:
            got, last = date.fromisoformat(meta["through"]), date.fromisoformat(meta["last"])
        except (KeyError, TypeError, ValueError):
            continue
        if not db.is_dead(last, got):
            out.append(r)
    return out


def print_hole_log(data: Path, today: date) -> None:
    """#851 (audit 3, D-8): the hole log in the nightly check. Every membership spell whose bars are missing, begin
    late or end early under the key the view reads (`sp500_pit.hole_log`) is written to <data>/universe/holes.csv
    and counted; the late-starting rows are named. A report only: it never changes the exit code."""
    from collections import Counter

    from kaibot.ingest import sp500_pit as pit

    store = data / db.STORE
    try:
        m = pit.Membership.load(today=today, store=store)
        rows = pit.hole_log(m, store)
        out = data / "universe" / "holes.csv"
        pit.write_hole_log(rows, out)
    except (OSError, ValueError, KeyError) as e:
        print(f"Hole log: not written ({type(e).__name__}: {str(e)[:160]})")
        return
    by = Counter(r["kind"] for r in rows)
    print(f"Hole log: {len(rows)} spells with holes ({', '.join(f'{v} {k}' for k, v in sorted(by.items())) or 'none'})"
          f" in {out}")
    late = [r for r in rows if r["kind"] == "starts_late"]
    for r in late[:20]:
        print(f"  starts late: {r['company']} under {r['key']}: first bar {r['first_bar']}, member from "
              f"{r['spell_start']} ({r['member_days_lost']} days)")
    if len(late) > 20:
        print(f"  ... and {len(late) - 20} more")


def action_periods(today: date):
    """#851 (audit 3, D-9): the corporate actions are asked under every ticker of each key's company and joined by
    company (`sp500_pit.action_periods`), from the committed membership on `today`."""
    from kaibot.ingest.sp500_pit import Membership
    from kaibot.ingest.sp500_pit import action_periods as periods

    return lambda spans: periods(Membership.load(today=today), spans)


@contextmanager
def fetch_lock(root: Path):
    """The lock scripts/fetch_daily.sh runs under, for a run that does not come through it (--key, the research
    runner): <data>/fetch_daily.lock next to the store as resolved through links, so the runner's linked data/daily
    locks the engine's own file. Yields False, without waiting, when another fetch holds it."""
    import fcntl
    import os

    path = Path(root).resolve().parent / LOCK
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        os.ftruncate(fd, 0)
        os.pwrite(fd, str(os.getpid()).encode(), 0)
        yield True
    finally:
        os.close(fd)


def print_status(root: Path, reqs: list[db.Request] | None = None) -> None:
    st = db.store_status(root)
    done = ""
    if reqs is not None:
        have = set(db.store_keys(root))
        holes = {p.name[len("symbol="):-len(".empty")] for p in (root / "bars").glob("symbol=*.empty")}
        n = sum(r.key in have or r.key in holes for r in reqs)
        done = f"{n}/{len(reqs)} requested keys answered; "
    print(f"Daily bar store {root}: {done}{st.keys} keys with bars, {st.rows:,} sessions {st.first}..{st.last}, "
          f"{st.references} adjusted references, {st.holes} holes (holes.csv), {st.bytes / 1e6:.1f} MB")
    listed = len(db.read_manifest(root))
    named = len(db.named_keys(root))
    print(f"Manifest (keys.csv): {listed} keys listed" + (
        "" if listed == named else f"; {named - listed} keys of the store are not listed yet (the next download "
                                   "lists them, or: scripts/fetch_daily.py --write-manifest)"))
    ca = st.actions
    if ca:
        kinds = ", ".join(f"{k} {n:,}" for k, n in sorted((ca.get("by_type") or {}).items()))
        print(f"Corporate actions: {ca.get('rows', 0):,} rows ({kinds}); ex-dates {ca.get('first_ex_date')}.."
              f"{ca.get('last_ex_date')}; {ca.get('duplicates', 0)} flagged as repeats; fetched "
              f"{ca.get('fetched_at')} ({ca.get('requests')} requests, {ca.get('mode')})")
    else:
        print("Corporate actions: not fetched yet (prices cannot be adjusted without them)")


def main(argv: list[str] | None = None, api=None, now: datetime | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--env", default=switches.text("KAIBOT_ENV_FILE") or DEFAULT_ENV, help=".env with the Alpaca keys")
    ap.add_argument("--data", default="data")
    ap.add_argument("--start", default=db.START.isoformat())
    ap.add_argument("--universe", default=str(ROOT / "config" / "universe_history.yaml"))
    ap.add_argument("--symbols", default="", help="comma-separated tickers: SPY + exactly these, not the universe")
    ap.add_argument("--symbols-file", action="append", help="CSV with the header symbol,asof_date: each ticker is "
                                                             "requested as of that date (may be given more than once)")
    ap.add_argument("--pit-universe", action="store_true",
                    help="also every point-in-time S&P 500 company outside the universe file, from the membership "
                         "itself (#847; what fetch_daily.sh asks every night)")
    ap.add_argument("--no-universe", action="store_true", help="download only the --symbols-file lines")
    ap.add_argument("--key", action="append", help="exactly this point-in-time store key SYMBOL@YYYY-MM-DD and "
                                                    "nothing else (may be given more than once; #812)")
    ap.add_argument("--per-min", type=int, default=60, help="request budget for this run")
    ap.add_argument("--no-reference", action="store_true", help="skip Alpaca's adjusted series (no adjustment check)")
    ap.add_argument("--no-actions", action="store_true", help="skip the corporate actions")
    ap.add_argument("--refresh", action="store_true", help="download every key again")
    ap.add_argument("--incremental", action="store_true",
                    help="#1269 D4-10: ask only for the last 10 stored sessions of a key (the overlap is checked for "
                         "revisions, #1236) and download a key in full once a week; the night job passes it")
    ap.add_argument("--retry-holes", action="store_true", help="ask again for keys that returned nothing")
    ap.add_argument("--allow-shorter", action="store_true",
                    help="#848: a deliberate repair may replace a key's file with a shorter answer (never by default)")
    ap.add_argument("--lock-held", action="store_true",
                    help="#848: the caller holds data/fetch_daily.lock (fetch_daily.sh, the engine's fetch); without "
                         "it this run takes the lock itself, and does nothing when another fetch holds it")
    ap.add_argument("--status", action="store_true", help="show what is stored and exit")
    ap.add_argument("--write-manifest", action="store_true",
                    help="write <data>/daily/keys.csv from the store's own files and exit (offline, #846)")
    ap.add_argument("--check", action="store_true", help="run the offline checks and exit")
    ap.add_argument("--sample", default="", help="--check: compare exactly these symbols with the minute history")
    ap.add_argument("--confirm-revisions", action="store_true",
                    help="#1526 (D6-5): a person has checked revisions.csv and accepts the vendor's revised bars: "
                         "close the revision hold, so the next full download writes the fetch-complete marker")
    a = ap.parse_args(argv)

    now = now or datetime.now(UTC)
    root = Path(a.data) / db.STORE
    if a.confirm_revisions:
        done = data_alarms.confirm_hold(root, now, "fetch_daily.py --confirm-revisions")
        if done is None:
            print("No revision hold is open: nothing to confirm.")
            return 0
        db.clear_pending(root)  # #2029: what a killed run left uncounted is in the revisions.csv that was checked
        print(f"Revision hold of {done.get('at')} confirmed ({done.get('values')} value(s)). The next full download "
              "(./scripts/fetch_daily.sh, or the engine's own fetch) writes the fetch-complete marker again.")
        return 0
    if a.check:
        from kaibot.ingest.daily_check import run_check
        if not db.store_keys(root):
            print(f"No daily bars under {root}: run ./scripts/fetch_daily.sh first")
            return 1
        from kaibot.ingest.daily_integrity import run_integrity
        from kaibot.ingest.history_requests import report_only_keys
        run_check(Path(a.data), [s.strip().upper() for s in a.sample.split(",") if s.strip()] or None)
        # #1015: the custom lists' hand-picked keys are checked and listed, never counted (the live path reads none)
        cfg = yaml.safe_load(Path(a.universe).read_text())
        uni = {s for syms in cfg["sectors"].values() for s in syms}
        res = run_integrity(Path(a.data), report_only=report_only_keys(root, uni))
        print_hole_log(Path(a.data), now.astimezone(ET).date())
        print(f"Details: {root / 'check'}")
        return 3 if res["errors"] else 0  # an error the live daily path would read (old findings do not count)
    if a.write_manifest:
        return write_manifest(root, now)
    reqs = build_requests(a, now.astimezone(ET).date())
    if a.status:
        print_status(root, reqs)
        return 0
    if a.per_min <= 0:
        raise SystemExit("--per-min must be positive")

    if api is None:
        import os

        env_path = Path(a.env).expanduser()
        if env_path.is_file():
            env = load_env(env_path)
        elif os.environ.get("ALPACA_API_KEY"):  # #854: env-only settings (decision 11), as the engine's image runs
            env = dict(os.environ)
        else:
            print(f"No .env found at {env_path} (set KAIBOT_ENV_FILE=/path/to/.env or pass --env)")
            return 2
        key, secret = env.get("ALPACA_API_KEY"), env.get("ALPACA_API_SECRET") or env.get("ALPACA_SECRET")
        if not key or not secret:
            print("ALPACA_API_KEY and ALPACA_API_SECRET (or ALPACA_SECRET) must be set in the .env")
            return 2
        ensure_ca_bundle()
        api = Alpaca(key, secret, per_min=a.per_min)
        a.watch_engine = True  # D6-10: this run's own Alpaca client slows down if an engine starts (EngineWatch)

    if not a.key:
        # audit 3 D-14 (#848): one lock for every writer. fetch_daily.sh and the engine's fetch take it before they
        # start this (and say so with --lock-held); a run started any other way takes it here
        with fetch_lock(root) as got:
            if not got and not a.lock_held:
                print(f"Another daily fetch is running (lock {Path(root).resolve().parent / LOCK}): this one is not "
                      "started (that one is doing the work).", flush=True)
                return 0
            return download(a, api, reqs, root, now)
    with fetch_lock(root) as got:
        if not got:
            print(f"Another daily fetch is running (lock {Path(root).resolve().parent / LOCK}): nothing was asked. "
                  "Queue the job again under a new id once it has finished.", flush=True)
            return 1
        for r in reqs:
            marker = db.bars_path(root, r.key).with_suffix(".empty")
            if marker.exists():
                print(f"{r.key}: the store has a hole marker ({db.read_hole(marker).get('reason', '?')})"
                      + ("; asked again (--retry-holes)" if a.retry_holes else "; kept (pass --retry-holes to ask "
                                                                                 "again)"), flush=True)
        return download(a, api, reqs, root, now)


def write_manifest(root: Path, now: datetime) -> int:
    """`--write-manifest`: the store's keys.csv from its own files, under the fetch lock (a running download
    writes it itself when it ends). Nothing is asked of Alpaca and no bar file is opened for writing."""
    if not db.store_keys(root):
        print(f"No daily bars under {root}: nothing to list. Run ./scripts/fetch_daily.sh first")
        return 1
    with fetch_lock(root) as got:
        if not got:
            print(f"Another daily fetch is running (lock {Path(root).resolve().parent / LOCK}): it writes the "
                  "manifest itself when it ends. Nothing was written.", flush=True)
            return 1
        had = len(db.read_manifest(root))
        info = db.write_manifest(root, now)
    print(f"{db.manifest_path(root)}: {info['rows']} keys ({info['bars']} with bars, {info['holes']} holes); "
          f"{len(info['added'])} new since the last manifest ({had} rows before), {len(info['removed'])} gone. "
          "No bar file was changed.", flush=True)
    return 0


def refresh_stale_references(api, reqs: list[db.Request], root: Path, start: date, now: datetime,
                             refs: set[str] | None = None) -> int:
    """#1522 (audit 6, D6-1): after the corporate actions are synced, a key whose adjusted reference ends before
    a split (or other share action, or spin-off) that its raw bars already show is downloaded again in full (raw
    bars and reference), so the check and the live signals never compare a new split with an old reference.
    A few keys a year; two requests each. Returns 1 when Alpaca failed (the run ends non-zero, the next run
    retries), else 0."""
    stale = db.stale_references(root)
    if not stale:
        return 0
    by_key = {r.key: r for r in reqs}
    for key, ex in sorted(stale.items()):
        req = by_key.get(key) or db.parse_key(key)
        try:
            out = db.fetch_key(api, req, root, start, now, reference=True, refresh=True,
                               reference_key=key in (refs or {"SPY"}))
        except HttpError as err:
            print(f"WARNING: {key} has a share action on {ex} after its adjusted reference ends, and the full "
                  f"download failed (HTTP {err.status}). The check compares only up to the reference's end; run "
                  "the same command again. (#1522)", flush=True)
            return 1
        print(f"{key}: share action on {ex} after its adjusted reference ended: downloaded again in full "
              f"({out.status}, {out.rows} sessions{', + adjusted reference' if out.reference else ''}) (#1522)",
              flush=True)
    return 0


def reference_keys(a: argparse.Namespace) -> set[str]:
    """D9-2 (audit 8): SPY and the sector funds, which never lose a stored session (`daily_bars.keep_stored`). SPY alone
    when the universe file cannot be read."""
    try:
        path = Path(getattr(a, "universe", None) or ROOT / "config" / "universe_history.yaml")
        cfg = yaml.safe_load(path.read_text())
        return {"SPY", cfg["market"], *cfg["sectors"]}
    except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError):
        return {"SPY"}


def unread_keys(a: argparse.Namespace, root: Path) -> set[str]:
    """D9-1 (audit 8): the custom lists' hand-picked keys, which the live path never reads. None of them when the
    universe file cannot be read: then every revision counts."""
    from kaibot.ingest.history_requests import report_only_keys

    try:
        path = Path(getattr(a, "universe", None) or ROOT / "config" / "universe_history.yaml")
        return report_only_keys(root, select_symbols(yaml.safe_load(path.read_text())))
    except (OSError, ValueError, KeyError, TypeError, AttributeError, yaml.YAMLError):
        return set()


def judge_revisions(root: Path, now: datetime, finished: bool, unread: set[str] | None = None) -> bool:
    """The revisions report of every key since the last judged run (#1236, #2029: also of runs that stopped early), and
    the hold a mass revision opens (#1526). True when it opened one. A run that stops early and is under the limit
    leaves the count for the next run. `unread` (`unread_keys`): noted, never counted."""
    rep = db.write_revisions_report(root, now, *db.read_pending(root), unread=unread or ())
    if rep["hand_picked"]:
        print(f"Custom lists: Alpaca changed {sum(rep['hand_picked'].values())} stored value(s) of "
              f"{db.names(sorted(rep['hand_picked']), 10)}: recorded in {db.revisions_path(root)}; the live path does "
              "not read them, so they do not count for the hold", flush=True)
    if rep["values"]:
        print(("WARNING: " if rep["verdict"] == "ALARM" else "")
              + f"Alpaca revised {rep['values']} stored value(s) of past bars in {len(rep['keys'])} key(s) "
              f"({', '.join(rep['keys'][:10])}): each is recorded in {db.revisions_path(root)} (#1236). "
              f"{rep['routine']} are routine (recent volumes settling, or bars older than the live rules read), "
              f"{rep['counted']} count for the alarm"
              + (f" ({', '.join(rep['counted_keys'][:10])})" if rep["counted_keys"] else ""), flush=True)
    held = data_alarms.hold_on_alarm(root, rep, now) is not None
    if held:  # #1526 (D6-5): a mass revision holds the store
        print(f"HELD: more than {rep['alarm_above']} revised values that count: the store is held (no fetch-complete "
              f"marker) until a person confirms it ({data_alarms.hold_path(root)})", flush=True)
    if held or finished:
        db.clear_pending(root)
    return held


def stopped(root: Path, now: datetime, unread: set[str]) -> int:
    """The exit code of a download that stops early: 1, or HOLD_EXIT when what it had stored by then opens the hold."""
    return data_alarms.HOLD_EXIT if judge_revisions(root, now, False, unread) else 1


def download(a: argparse.Namespace, api, reqs: list[db.Request], root: Path, now: datetime) -> int:
    """The download itself: every request, holes.csv, the manifest (keys.csv, #846), the corporate actions, the
    status. The manifest is written wherever holes.csv is: also when the run stops early, so a key that got its
    file is named even if the run did not finish."""
    start = date.fromisoformat(a.start)
    through = db.complete_through(now)
    n_asof = sum(r.asof is not None for r in reqs)
    print(f"Daily bars for {len(reqs)} keys ({n_asof} as of a date), {a.start} -> {through} (complete sessions "
          f"only), raw prices, into {root}. Finished keys are skipped.", flush=True)
    counts = {"fetched": 0, "fresh": 0, "kept": 0, "hole": 0, "hole_known": 0, "shorter": 0}
    unread, refs = unread_keys(a, root), reference_keys(a)
    kept: list[dict] = []  # D9-2: references whose stored bars Alpaca no longer serves
    held: dict[str, str] = {}  # D10-1: the same of a known stock, key -> which bars; counted with the refused ones
    known = db.known_withdrawn(root)
    shorter: dict[str, str] = {}  # #848: key -> why: its answer lacked stored sessions (the file is kept as stored)
    refused: list[str] = []  # keys Alpaca answered with 400 / 404 / 422 in this run
    asked: list[str] = []  # #1235: keys this run asked the vendor for (their lagging asks are counted)
    members = member_keys(root, now.astimezone(ET).date()) if any(r.asof for r in reqs) else set()
    watch = EngineWatch(api, getattr(a, "per_min", None)) if getattr(a, "watch_engine", False) else None
    for i, r in enumerate(reqs, 1):
        if watch is not None and watch.check():
            print(f"The engine started during this fetch: the rest is downloaded slowly ({ENGINE_PER_MIN} requests/"
                  "min) to leave it room.", flush=True)
        try:
            out = db.fetch_key(api, r, root, start, now, reference=not a.no_reference, refresh=a.refresh,
                               retry_holes=a.retry_holes, allow_shorter=a.allow_shorter,
                               incremental=getattr(a, "incremental", False), member=r.key in members,
                               reference_key=r.key in refs, known=r.key in known)
        except HttpError as err:
            db.write_holes(root)
            db.write_manifest(root, now)
            print(f"Alpaca request failed at {r.key}: HTTP {err.status}. Stopped; run the same command again to "
                  f"resume." + (f" {CERT_HINT}" if err.status == 0 else ""), flush=True)
            return stopped(root, now, unread)
        except (ValueError, KeyError, TypeError) as err:  # an answer that is not daily bars in Alpaca's shape
            db.write_holes(root)
            db.write_manifest(root, now)
            print(f"Alpaca's answer for {r.key} could not be read ({type(err).__name__}: {err}). Stopped; nothing "
                  "was stored for it. Tell the Data team.", flush=True)
            return stopped(root, now, unread)
        counts[out.status] += 1
        if out.status in ("fetched", "kept", "shorter"):
            asked.append(r.key)
        if out.kept and r.key not in refs:
            held[r.key] = out.reason
        elif out.kept:
            kept.append({"key": r.key, "last": out.last, "reason": out.reason})
        if out.status == "fetched":
            print(f"[{i}/{len(reqs)}] {r.key}: {out.rows} sessions {out.first}..{out.last}"
                  + (" + adjusted reference" if out.reference else "") + (f"; {out.reason}" if out.reason else ""),
                  flush=True)
        elif out.status == "kept":
            print(f"[{i}/{len(reqs)}] {r.key}: Alpaca returned nothing usable now ({out.reason}); the stored bars "
                  f"{out.first}..{out.last} are kept", flush=True)
        elif out.status == "shorter":
            shorter[r.key] = out.reason
            print(f"[{i}/{len(reqs)}] {r.key}: REFUSED a shorter answer, the stored file is kept: {out.reason}",
                  flush=True)
        elif out.status == "hole":
            print(f"[{i}/{len(reqs)}] {r.key}: no usable bars ({out.reason}"
                  + (f"; Alpaca returned {out.first}..{out.last}, not the company of {r.asof}" if out.first else "")
                  + ")", flush=True)
            refused += [r.key] if out.reason.startswith("http_") else []
            plain = [k for k in refused if "@" not in k]  # today's tickers: a retired one may well be unknown
            if len(plain) >= REFUSED_IN_A_ROW and not counts["fetched"] and not counts["fresh"]:
                # an unknown ticker is refused like this, but so is a request Alpaca does not accept at all
                for key in refused:
                    db.bars_path(root, key).with_suffix(".empty").unlink(missing_ok=True)
                db.write_holes(root)
                db.write_manifest(root, now)
                print(f"Alpaca refused the first {len(plain)} requests ({out.reason}). That is not a list of "
                      "unknown tickers: the request itself is not accepted. Stopped; nothing was marked as a hole. "
                      "Tell the Data team.", flush=True)
                return stopped(root, now, unread)
    apply_joins(root)
    judge_revisions(root, now, True, unread)
    holes = db.write_holes(root)
    db.write_manifest(root, now)
    print(f"Bars: {counts['fetched']} downloaded, {counts['fresh']} already complete, {counts['kept']} kept as "
          f"stored, {counts['hole']} new holes ({holes} keys without usable bars are listed in "
          f"{db.holes_path(root)}).", flush=True)
    if len(refused) > max(5, len(reqs) // 10):
        print(f"WARNING: Alpaca refused {len(refused)} of {len(reqs)} keys as invalid. If these are not all "
              "retired tickers, tell the Data team (holes.csv lists them; --retry-holes asks again).", flush=True)

    if not a.no_actions:
        if not db.store_keys(root):
            print("No key has bars, so there are no corporate actions to fetch.")
            return 1
        try:
            info = db.sync_actions(api, root, start, now, log=lambda s: print(s, flush=True),
                                   periods=action_periods(now.astimezone(ET).date()))
        except HttpError as err:
            print(f"Corporate actions failed: HTTP {err.status}. The bars are stored, but prices cannot be adjusted "
                  "until this works. Run the same command again."
                  + (" (403: this key's plan does not serve /v1/corporate-actions; tell the Data team.)"
                     if err.status == 403 else "") + (f" {CERT_HINT}" if err.status == 0 else ""), flush=True)
            return 1
        except ValueError as err:
            print(f"Corporate actions failed: {err}. The bars are stored. Tell the Data team.", flush=True)
            return 1
        if info["unusable_rows"]:
            print(f"corporate actions: {info['unusable_rows']} rows had no usable symbol, date or rate and were "
                  "left out", flush=True)
        write_end_outcomes(root, now)
        if not a.no_reference and refresh_stale_references(api, reqs, root, start, now, refs):
            return 1
    print_status(root, reqs)
    # #1235 (audit 4, D4-1): the store is complete through k only when every requested live key holds k's bar, or
    # is recorded (asked MAX_ASKS times for k, few of them) with a reason
    cov = db.session_coverage(root, [r.key for r in reqs], through, asked, now, members, shorter | held)
    cov["kept"] += kept
    if cov["lagging"]:
        print(f"{len(cov['lagging'])} live key(s) lack session {cov['session']}: "
              + ", ".join(f"{k} (asked {cov['asks'][k]}x)" for k in cov["lagging"][:20])
              + (" ..." if len(cov["lagging"]) > 20 else ""), flush=True)
    if shorter and not full_run(a):
        print(f"FAILED: {len(shorter)} key(s) answered with fewer sessions than their stored file, which was kept: "
              f"{db.names(shorter, 10)}. Tell the Data team; a deliberate repair: {db.accept_command(shorter)}",
              flush=True)
        return 1
    # D9-2 (audit 8): one bar the vendor withdraws is not the store's end: recorded like a lagging key
    withdrawn = cov["withdrawn"]
    if withdrawn:
        print(f"NOT COMPLETE through {through}: Alpaca's answers lack stored bars of {len(withdrawn)} key(s): "
              + "; ".join(f"{k} ({cov['refused'][k]})" for k in withdrawn[:10])
              + (" ..." if len(withdrawn) > 10 else "") + ". The stored bars are kept, the new ones refused. "
              + ("Nothing to do: a run 3 hours after the first one (the night job's second) records it and marks the "
                 f"store complete. To take Alpaca's history instead, after a check: {db.accept_command(withdrawn)}"
                 if cov["few"] else "Too many to record: that is a fault at Alpaca, not a withdrawn bar. Run "
                 "./scripts/fetch_daily.sh again later; if it stays, tell the Data team."), flush=True)
        if not [k for k in cov["pending"] if k not in cov["refused"]]:
            return 1
    if full_run(a) and not cov["complete"]:
        print(f"NOT COMPLETE through {through}: {len(cov['pending'])} live key(s) have no bar of {cov['session']} "
              f"yet ({', '.join(cov['pending'][:10])}). The marker is not written; run the same command again "
              "later: it asks only for what is missing"
              + ("" if cov["few"] else " (too many to record as halted: the vendor is late; nothing is recorded)")
              + ".", flush=True)
        return 1
    if db.pending_path(root).exists():  # #2029: a stale reference's full download came after the report
        judge_revisions(root, now, True, unread)
    hold = data_alarms.active_hold(root)
    if hold is not None:  # #1526 (D6-5): never mark a mass-revised store complete before a person has confirmed it
        print("NOT MARKED COMPLETE: " + data_alarms.hold_line(hold), flush=True)
        return data_alarms.HOLD_EXIT if full_run(a) else 0
    if full_run(a):  # #848: every key of the store's list is through `through`: the live loader may decide on it
        check_splits(root)
        db.write_complete(root, through, now, len(reqs), cov, db.store_fingerprint(root)["sha256"])
        print(f"Fetch complete through {through} ({db.complete_path(root)}): {cov['holding']} of {cov['live']} live "
              f"keys hold {cov['session']}" + ("; recorded without it: " + ", ".join(
                  f"{m['key']} ({m['reason']})" for m in cov["missing"]) if cov["missing"] else "")
              + ("; older bars withdrawn by Alpaca, kept as stored: " + ", ".join(
                  f"{m['key']} ({m['reason']})" for m in cov["kept"]) if cov["kept"] else "") + ".", flush=True)
    return 0


def check_splits(root: Path) -> None:
    """R1-QUANT-3 (audit loop): this fetch's own split check, before the marker lets the live loader decide. A check
    that fails never holds the marker back: the loader then reads the last check's verdicts, as before."""
    from kaibot.ingest.daily_check import save_adjustment
    from kaibot.ingest.daily_store import DailyStore

    try:
        verdicts, _ = save_adjustment(DailyStore(root))
    except Exception as e:  # noqa: BLE001 - whatever it is, it must not stop trading
        print(f"WARNING: the split check of these prices failed ({type(e).__name__}: {str(e)[:200]}). The store is "
              "marked complete all the same; decisions use the last check that worked. Tell the Data team.", flush=True)
        return
    print(f"Split check of these prices done: {len(verdicts)} keys.", flush=True)


def write_end_outcomes(root: Path, now: datetime) -> int | None:
    """#1240 (audit 4, D4-6): the outcome of every ended index company with a merger or removal action
    (`sp500_pit.derive_outcomes`) into daily/outcomes_from_actions.csv, which `read_outcomes` reads after the
    hand-kept outcomes.csv. A membership that cannot be read leaves the file as it was."""
    from kaibot.ingest import sp500_pit as pit

    try:
        rows = pit.derive_outcomes(pit.Membership.load(today=now.astimezone(ET).date(), store=root), root, now)
    except (OSError, ValueError, KeyError) as e:
        print(f"End outcomes (#1240): not derived ({type(e).__name__}: {str(e)[:200]})", flush=True)
        return None
    n = pit.write_derived_outcomes(rows, Path(root) / pit.DERIVED_OUTCOMES)
    print(f"End outcomes (#1240): {n} ended companies have a merger or removal outcome "
          f"({Path(root) / pit.DERIVED_OUTCOMES})", flush=True)
    return n


def apply_joins(root: Path) -> list[dict]:
    """#851 (audit 3, D-8): join each committed rename the vendor does not carry (sp500/joins.csv, checked against
    the membership) into its company's key, once both keys are stored (`daily_bars.join_predecessor`). Idempotent:
    a file already joined is not written again; a key not stored yet is skipped. Touches only the keys joins.csv
    names. A row the membership rejects is reported and nothing is joined."""
    from kaibot.ingest.sp500_pit import Membership

    try:
        joins = Membership.load().joins()
    except (OSError, ValueError, KeyError) as e:
        print(f"Joins (#851): not applied ({type(e).__name__}: {str(e)[:200]})", flush=True)
        return []
    done = []
    for j in joins:
        info = db.join_predecessor(root, j.key, j.old_key, j.until)
        if info is None:
            continue
        done.append(info)
        if info["written"]:
            print(f"Joined (#851): {j.key} holds {j.old_key}'s {info['joined_rows']} sessions through {j.until} "
                  f"({j.company}'s rename): {info['rows']} sessions {info['first']}..{info['last']}", flush=True)
    return done


def full_run(a: argparse.Namespace) -> bool:
    """#848: a run that asked for every key the live view reads: the universe file plus the point-in-time members
    (--pit-universe, or the --symbols-file of KAIBOT_FORMER_MEMBERS, as fetch_daily.sh asks), not --symbols,
    --no-universe or --key, with the corporate actions. Only such a run writes the "fetch complete" marker."""
    return not (a.symbols or a.no_universe or a.key or a.no_actions) and bool(a.pit_universe or a.symbols_file)


if __name__ == "__main__":
    raise SystemExit(main())
