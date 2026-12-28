"""Alpha Vantage EARNINGS backfill, free tier only, research only (decision 20; docs/ops/alphavantage.md).

  python scripts/fetch_av_earnings.py                    the calendar (1 request), then up to 19 more today (13 s apart)
  python scripts/fetch_av_earnings.py --no-calendar      the backfill only (still keeps 1 request for the calendar)
  python scripts/fetch_av_earnings.py --budget 5         spend at most 5 of today's requests (never above 23)
  python scripts/fetch_av_earnings.py --status           offline: progress and today's count; sends nothing
  python scripts/fetch_av_earnings.py --check-key        is a key configured? (says yes/no, never shows it)

Symbols: the engine's universe (the 500 current S&P 500 members, kaibot.ingest.sp500_pit), alphabetical. Uncached
symbols first, then no-data answers older than 14 days (#877); cached ones older than 100 days are re-read only
once every symbol is cached. Stops at once on Alpha Vantage's rate-limit answer ("Information" / "Note"), which is
never stored as data.

First, once a UTC day: the upcoming-earnings calendar (EARNINGS_CALENDAR, horizon 3month: ONE request for every US
symbol), filtered to the engine universe and written to kaibot.earnings_calendar. #838 (10B.5, third audit O-11):
signed in as the HELPER (helper.env, docs/ops/helper_role.md) through public.kb_helper_calendar_refresh (migration
0058), never with the service key, once that path works. Until then (no helper.env yet, 0058 not applied, the helper
not registered) the run says so in a WARNING and writes with the --env file's Supabase service key through 0054's
kaibot.earnings_calendar_refresh, as before, so the Home card never goes stale while the owner's setup waits; the
first run on which the helper path works uses it and nothing else. A helper.env that holds a service key is refused
and never used. DISPLAY ONLY: the dashboard's "Upcoming earnings" card reads it; the engine never does. Neither path
working (or 0054 not applied): a WARNING, the CSV stays cached and is pushed again (no new request) by the next run.

Key: ALPHAVANTAGE_API_KEY in ~/Projects/kaibot-secrets/data.env (KAIBOT_DATA_ENV_FILE names another file), else in
the --env file the research runner passes, else the environment. No key: a WARNING and exit 0 (nothing to do yet).
Writes data/earnings/alphavantage/ (raw/<SYMBOL>.json, state.json); prints no key.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from kaibot.ingest import alphavantage as av  # noqa: E402

DATA = ROOT / "data" / "earnings" / "alphavantage"


def universe() -> list[str]:
    """The engine universe today: the current S&P 500 members' tickers (500), alphabetical."""
    from kaibot.ingest.sp500_pit import Membership

    m = Membership.load()
    return sorted({m.spells[c][-1].tickers[-1] for c in m.current()})


class ServiceKeyCalendar:
    """The service-key path (0054's kaibot.earnings_calendar_refresh), only until the helper's path works (#838)."""

    calendar_fn = av.SERVICE_FN

    def __init__(self, store):
        self.store = store

    def rpc(self, fn: str, args: dict):
        if fn != av.SERVICE_FN:
            raise ValueError(f"the service key writes only the calendar here, not {fn}")
        return self.store.rpc(fn, args)


def make_helper():
    """The helper's sign-in (#838), from the helpers' own file only (KAIBOT_HELPER_ENV_FILE, else
    ~/Projects/kaibot-secrets/helper.env): (session, "") or (None, why not). Nothing of the file is printed."""
    from kaibot.common.helper_session import HelperSession, helper_env
    from kaibot.engine.config import DEFAULT_SUPABASE_URL

    try:
        env = helper_env()
    except SystemExit as e:  # a helper.env holding a service key, or incomplete: refused, never used
        return None, str(e)
    if env is None:
        return None, "no helper.env yet (docs/ops/helper_role.md)"
    return HelperSession.from_env(env, DEFAULT_SUPABASE_URL), ""


def make_store(env_file: str | None):
    """The service-key client for the calendar write, from the --env file's SUPABASE_URL and service key only, or
    None. Used only while the helper's path does not work (#838). The key is never printed."""
    from kaibot.common.secret_files import read_names
    from kaibot.engine.config import DEFAULT_SUPABASE_URL
    from kaibot.engine.store import Store

    names = ["SUPABASE_URL", "SUPABASE_SERVICE_KEY", "SUPABASE_SERVICE_ROLE_KEY"]
    env = read_names(env_file, names) if env_file else {}
    key = env.get("SUPABASE_SERVICE_KEY") or env.get("SUPABASE_SERVICE_ROLE_KEY")
    if not key:
        return None
    return ServiceKeyCalendar(Store(env.get("SUPABASE_URL", DEFAULT_SUPABASE_URL).rstrip("/"), key).quick(timeout=20.0))


def write_calendar(rows, fetched_at, env_file, helper_factory=None, store_factory=None):
    """(answer, "helper" | "service key") of the one write, or raises the last error. The helper first; the service
    key only when the helper's path is not there yet or fails, and only when helper.env holds no service key."""
    helper, why = (helper_factory or make_helper)()
    if helper is not None:
        try:
            return av.push_calendar(rows, fetched_at, helper, av.HELPER_FN), "helper"
        except Exception as e:  # noqa: BLE001 - 0058 not applied, the helper not registered: the old path, said
            why = f"the helper's path failed ({str(e)[:160]})"
    elif "holds a Supabase service key" in why:
        raise RuntimeError(why)  # a broken setup is fixed, never worked around with the service key
    store = (store_factory or make_store)(env_file)
    if store is None:
        raise LookupError(f"no calendar path: {why}, and no SUPABASE_SERVICE_KEY in the --env file")
    print(f"WARNING: calendar written with the service key until the helper's path works: {why}")
    return av.push_calendar(rows, fetched_at, store, getattr(store, "calendar_fn", av.SERVICE_FN)), "service key"


def finnhub_rows(symbols: list[str], today, env_file: str | None):
    """#1224: the Finnhub calendar (10 requests: 63 days in 7-day chunks, `finnhub` budget) for `symbols`, as
    `earnings_calendar.parse` rows; (None, why) without a key or when Finnhub refuses. The key is never printed."""
    import os
    from datetime import UTC, datetime, timedelta

    from kaibot.common.secret_files import read_names
    from kaibot.ingest import earnings_calendar as cal

    token = (read_names(env_file, ["FINNHUB_API_KEY"]) if env_file else {}).get("FINNHUB_API_KEY") \
        or os.environ.get("FINNHUB_API_KEY", "")
    if not token:
        return None, "no FINNHUB_API_KEY"
    get, now, rows = cal.finnhub_getter(token), datetime.now(UTC), []
    d, end = today, today + timedelta(days=cal.HORIZON_DAYS)
    try:
        while d <= end:
            hi = min(d + timedelta(days=cal.CHUNK_DAYS - 1), end)
            rows += cal.parse(json.loads(get(cal.URL, {"from": d.isoformat(), "to": hi.isoformat()})), symbols, now)
            d = hi + timedelta(days=1)
    except (cal.Unavailable, ValueError) as e:
        return None, str(e)[:200]
    return rows, ""


def fill_calendar(symbols: list[str], av_rows: list[dict], fetched_at, env_file, finnhub=None, helper_factory=None,
                  store_factory=None, accepts_source: bool = False) -> int:
    """#1224 (audit 4, W4-10): the universe symbols Alpha Vantage's calendar lacks, from Finnhub, written with the
    same `fetched_at` (so the card's newest-fetch filter, 0063, shows both) and source "finnhub". Only when the
    database keeps the source per row (migration 0075: the refresh answers `accepts_source`); before that nothing
    is written, so no Finnhub row is ever labelled Alpha Vantage. Display only. Returns the rows written."""
    from zoneinfo import ZoneInfo

    missing = sorted(set(symbols) - {r["symbol"] for r in av_rows})
    if not missing:
        return 0
    today = fetched_at.astimezone(ZoneInfo("America/New_York")).date()
    got, why = (finnhub or finnhub_rows)(missing, today, env_file)
    if got is None:
        print(f"calendar fill (#1224): {len(missing)} universe symbols have no Alpha Vantage row; Finnhub not "
              f"asked or refused ({why})")
        return 0
    rows = av.finnhub_fill(av_rows, symbols, got, today)
    if not accepts_source:
        print(f"calendar fill (#1224): {len(rows)} Finnhub rows for {len(missing)} symbols Alpha Vantage lacks are "
              "NOT written: the database does not keep a source per row yet (migration 0075 pending)")
        return 0
    if rows:
        out, how = write_calendar(rows, fetched_at, env_file, helper_factory, store_factory)
        print(f"calendar fill (#1224): {len(rows)} rows from Finnhub for symbols Alpha Vantage lacks ({how}): {out}")
    return len(rows)


def run_calendar(symbols: list[str], data: Path, get, budget: int, env_file: str | None, store_factory=None,
                 helper_factory=None, finnhub=None) -> int:
    from datetime import UTC, datetime

    res, st = av.fetch_calendar(symbols, data, get, budget=budget)
    print(f"upcoming-earnings calendar: {res.status}" + (f", {len(res.rows)} rows of the universe" if res.rows else ""))
    if res.status not in ("fetched", "cached"):
        return res.exit_code
    if res.status == "cached" and st.calendar_pushed_day == st.day:
        return 0
    fetched_at = datetime.now(UTC)
    try:
        out, how = write_calendar(res.rows, fetched_at, env_file, helper_factory, store_factory)
    except Exception as e:  # noqa: BLE001 - display data: never blocks the backfill
        msg = str(e)
        hint = (" (a calendar migration not applied yet: docs/ops/migrations_pending.md)"
                if "PGRST202" in msg or "calendar_refresh" in msg or "404" in msg else "")
        print(f"WARNING: calendar not written to the database{hint}: {msg[:200]}")
        return 0
    av.mark_pushed(data, st.day)
    print(f"calendar written ({how}): {out}")
    try:
        fill_calendar(symbols, res.rows, fetched_at, env_file, finnhub, helper_factory, store_factory,
                      accepts_source=bool(isinstance(out, dict) and out.get("accepts_source")))
    except Exception as e:  # noqa: BLE001 - display data: a failed fill never blocks the backfill
        print(f"WARNING: calendar fill (#1224) not written: {str(e)[:200]}")
    return 0


def summary(symbols: list[str], state: av.State, budget: int, res: av.RunResult | None = None) -> str:
    p = av.progress(symbols, state, budget)
    lines = [f"Alpha Vantage EARNINGS cache: {p['cached']}/{p['total']} symbols cached, {p['no_data']} without data; "
             f"requests used today (UTC {p['day_utc'] or 'n/a'}): {p['requests_today']} of {budget}"
             + (f"; stopped today: {p['stopped_today']}" if p["stopped_today"] else "")]
    if res is not None:
        lines.append(f"this run: {res.used_this_run} requests, {len(res.cached)} cached, {len(res.no_data)} without "
                     f"data" + (f", stopped: {res.stopped}" if res.stopped else ""))
        if res.stopped == "rate_limit":
            lines.append("Alpha Vantage answered with its rate-limit text: nothing stored for it, no more requests "
                         "today (the key's 25 a day are shared with the owner's other uses)")
        if res.stopped == "key":
            lines.append("Alpha Vantage refused the key: check ALPHAVANTAGE_API_KEY in data.env "
                         "(docs/ops/alphavantage.md)")
    left = p["total"] - p["cached"] - p["no_data"]
    if left > 0 and budget:
        lines.append(f"{left} symbols left: about {-(-left // budget)} more days at {budget} a day")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--env", help="the engine's .env (the research runner passes it); data.env is read first")
    ap.add_argument("--data", default=str(DATA))
    ap.add_argument("--budget", type=int, default=av.DEFAULT_BUDGET,
                    help=f"requests today at most (default {av.DEFAULT_BUDGET}, never above {av.HARD_MAX_PER_DAY})")
    ap.add_argument("--no-calendar", action="store_true",
                    help="skip the upcoming-earnings calendar (its 1 request stays reserved for today)")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--status", action="store_true")
    g.add_argument("--check-key", action="store_true")
    a = ap.parse_args(argv)
    if not 0 <= a.budget <= av.HARD_MAX_PER_DAY:
        ap.error(f"--budget must be 0..{av.HARD_MAX_PER_DAY} (Alpha Vantage free tier: 25 a day, shared)")
    data = Path(a.data)
    key = "" if a.status else av.api_key(a.env)
    if a.check_key:
        print(f"{av.KEY_NAME}: " + ("configured (not shown)" if key else "NOT configured"))
        return 0 if key else 1
    symbols = universe()
    if a.status:
        st = av.State.load(data / "state.json")
        print(summary(symbols, st, a.budget))
        return 0
    if not key:
        print(f"WARNING: no {av.KEY_NAME} in data.env, the --env file or the environment: no Alpha Vantage request "
              "sent (research only, non-blocking). Setup: docs/ops/alphavantage.md")
        return 0
    get = av.http_getter(key)
    cal_rc = 0 if a.no_calendar else run_calendar(symbols, data, get, a.budget, a.env)
    res, st = av.backfill(symbols, data, get, budget=a.budget, reserve_calendar=True)
    print(summary(symbols, st, a.budget, res))
    print(json.dumps(av.progress(symbols, st, a.budget)))
    # round 7: a key refused earlier today is still refused: the 07:45 check must not turn the 03:15 failure green
    return res.exit_code or cal_rc or (2 if st.stopped_today == "key" else 0)


if __name__ == "__main__":
    sys.exit(main())
