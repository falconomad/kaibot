"""The rule builder's "what this rule would pick today" (#1619, audit 7 B7-2; the owner's decision of 17 Dec 2026):
one snapshot a session of WHERE each stock stands in each signal's order, published for migration 0086's
`kb_rule_preview`.

    python -m kaibot.evaluation.rule_preview              # the newest finished session, published once
    python -m kaibot.evaluation.rule_preview --dry-run    # computed and summarised, nothing sent

What it reads, and why it is not a research run:
- the session the daily store's fetch-complete marker names (`ingest/daily_bars.read_complete`), through the live
  engine's own point-in-time loader (`engine/live_daily.StoreLoader`: rows <= that close only, the integrity gate,
  the live universe of config/profiles.yaml), plus the stocks of the users' hand-picked lists through the research
  loader in mode "list" (`engine/daily_report.load_store`), read to the same close;
- it computes each signal with the compiled rule's own code (`strategies/user_rule.UserRule._raw`, the code the
  rule test and a frozen rule run), over the last 253 sessions of that close, and nothing after it.
It computes no return of a rule, no book, no fill and no statistic, and it never looks forward from a date: it is
the cross-section the live engine itself sees each evening, so `config/holdout.yaml` (which guards research runs
whose result is a rule's performance) does not apply, and no trial is logged (CLAUDE.md: a trial row is for a
strategy or parameter change; nothing is tested here). What it sends is only each stock's PLACE in each signal's
order (1 = best), its membership flags and its name: no signal value, no return, no price (0086 refuses any other
key). The engine never imports this module and it starts no engine process, holds no lease and sends no order.

It signs in as the helper (helper.env, docs/ops/helper_role.md; never the service key) and writes only through
0086's `kb_helper_rule_preview_publish`. A research-runner job after the evening's fetch (ops/runner/allowed.yaml:
the entry is a separate pull request for the owner).
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
WINDOW = 253  # the longest signal (12-month rise, 52-week high) needs 253 closes; nothing older is read into it
NAMES_FILE = ROOT / "apps" / "web" / "src" / "data" / "symbols.json"
ROW_KEYS = ("symbol", "name", "pos", "in_index", "list_ok", "o_trend_90", "o_mom_12_1", "o_mom_6_1", "o_near_high",
            "o_above_avg_100", "o_calm")


@dataclass
class _View:
    """The few reads `UserRule._raw` makes, over the joined columns of the index view and the lists' view."""

    closes: np.ndarray  # (WINDOW x columns), the last row is the session's close
    symbols: list[str]
    adv_row: np.ndarray

    def __post_init__(self) -> None:
        self.k = 0
        self.d = SimpleNamespace(adv=self.adv_row[None, :])

    def close(self, n: int) -> np.ndarray:
        w = self.closes[-n:]
        return np.vstack([np.full((n - len(w), w.shape[1]), np.nan), w]) if len(w) < n else w


def _floors(data, k: int) -> np.ndarray:
    """kaibo's universe floors on row k (price >= $5, 20-day dollar volume >= $50M, a stock), without membership."""
    from kaibot.engine.daily import MIN_ADV, MIN_PRICE

    mask = np.zeros(len(data.symbols), dtype=bool)
    mask[np.asarray(data.stocks, dtype=int)] = True
    with np.errstate(invalid="ignore"):
        return np.isfinite(data.raw_c[k]) & (data.raw_c[k] >= MIN_PRICE) & (data.adv[k] >= MIN_ADV) & mask


def _window(data, day: date, dates: Sequence) -> tuple[np.ndarray, np.ndarray]:
    """(closes on `dates`, NaN where the view has no row; adv of `day`) of every column of `data`."""
    rows = [data._row.get(d) for d in dates]
    out = np.full((len(dates), len(data.symbols)), np.nan)
    for i, r in enumerate(rows):
        if r is not None:
            out[i] = data.sig_c[r]
    return out, np.asarray(data.adv[data.index_of(day)], dtype=float)


def snapshot(index, lists, day: date, names: Mapping[str, str] | None = None,
             list_tickers: Mapping[str, str] | None = None) -> tuple[list[dict], bool]:
    """The rows 0086 stores for session `day`, and whether the market filter buys that session (SPY above its
    200-day average). `index`: the live view (DailyData) or None; `lists`: the lists' view or None; each must end
    at `day`. `list_tickers`: store key -> ticker of the lists' view. Pure: reads rows <= `day` only."""
    from kaibot.broker.protocol import is_ticker
    from kaibot.strategies.momentum import SMA_MARKET, market_on
    from kaibot.strategies.user_rule import SIGNALS, UserRule

    base = index if index is not None else lists
    if base is None:
        raise ValueError("nothing to rank: neither the index view nor the lists' view")
    k = base.index_of(day)
    if k != len(base.dates) - 1:
        raise ValueError(f"the view ends {base.dates[-1]}, not {day}: nothing after the session is read")
    dates = [base.day(i) for i in range(max(0, k - WINDOW + 1), k + 1)]
    cols: list[str] = []
    in_index: list[bool] = []
    list_ok: list[bool] = []
    blocks, advs = [], []
    if index is not None:
        c, a = _window(index, day, dates)
        ok, fl = np.asarray(index.ok[k], dtype=bool), _floors(index, k)
        keep = [j for j, s in enumerate(index.symbols) if is_ticker(s) and (ok[j] or fl[j])]
        cols += [index.symbols[j] for j in keep]
        in_index += [bool(ok[j]) for j in keep]
        list_ok += [bool(fl[j]) for j in keep]
        blocks.append(c[:, keep])
        advs.append(a[keep])
    if lists is not None:
        if lists.dates[-1].astype(object) != day:
            raise ValueError(f"the lists' view ends {lists.dates[-1]}, not {day}")
        kl = lists.index_of(day)
        c, a = _window(lists, day, dates)
        fl = _floors(lists, kl)
        tick = dict(list_tickers or {})
        have = set(cols)
        keep = []
        for j, s in enumerate(lists.symbols):
            t = tick.get(s, s)
            if fl[j] and is_ticker(t) and t not in have:
                keep.append(j)
                have.add(t)
        cols += [tick.get(lists.symbols[j], lists.symbols[j]) for j in keep]
        in_index += [False] * len(keep)
        list_ok += [True] * len(keep)
        blocks.append(c[:, keep])
        advs.append(a[keep])
    closes = np.hstack(blocks) if blocks else np.empty((len(dates), 0))
    view = _View(closes, cols, np.concatenate(advs) if advs else np.empty(0))
    ok = np.asarray(in_index, dtype=bool) | np.asarray(list_ok, dtype=bool)
    # the compiled rule's own signal code (any card: `_raw` reads none of its fields)
    rule = UserRule(name="user_rule_preview", signal_keys=(SIGNALS[0],), hold_top=5, keep_rank=5, cadence="monthly",
                    weekday=None, market_filter=False, universe_kind="sp500", symbols=(), prereg_sha256="0" * 64)
    places: dict[str, np.ndarray] = {}
    for key in SIGNALS:
        v = np.asarray(rule._raw(key, view, ok), dtype=float) if len(cols) else np.empty(0)
        js = np.flatnonzero(ok & np.isfinite(v))
        order = js[np.argsort(-v[js], kind="stable")]  # best first; ties keep the column order (momentum.ranking)
        p = np.zeros(len(cols), dtype=int)
        p[order] = np.arange(1, len(order) + 1)
        places[key] = p
    spy_src = index if index is not None else lists
    ks = spy_src.index_of(day)
    on = bool(market_on(spy_src.view(ks).close(SMA_MARKET)[:, spy_src.spy]))
    nm = dict(names or {})
    rows = []
    for j, s in enumerate(cols):
        row = {"symbol": s, "name": nm.get(s), "pos": j, "in_index": in_index[j], "list_ok": list_ok[j]}
        for key in SIGNALS:
            row[f"o_{key}"] = int(places[key][j]) or None
        rows.append(row)
    return rows, on


def read_names(path: Path = NAMES_FILE) -> dict[str, str]:
    """Ticker -> company name from the dashboard's public symbol file (no key, no network)."""
    try:
        doc = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return {str(k): str(v["name"])[:120] for k, v in doc.items()
            if isinstance(v, dict) and isinstance(v.get("name"), str) and v["name"].strip()}


def latest_session(root: Path) -> date | None:
    """The last session the daily fetch finished (the store's fetch-complete marker), or None."""
    from kaibot.ingest.daily_bars import read_complete

    done = read_complete(root / "daily") or {}
    try:
        return date.fromisoformat(str(done.get("through")))
    except ValueError:
        return None


@dataclass(frozen=True)
class Wait:
    """Why the evening's jobs cannot read the last session yet. `late`: a person should know (the store is held for a
    check, or the night's deadline of 03:30 ET is over); else it is the ordinary wait for the night's fetch."""

    session: date
    text: str
    late: bool


def prices_wait(data: Path, now: datetime) -> Wait | None:
    """D8-5 (audit 8): the wait for the newest session whose bars can exist at `now` (from 20:15 ET), or None when the
    store is complete through it and not held. Only the marker and the hold file are read, no price: a job that waits
    spends no hold-out read and is tried again (`helper_session.TRY_AGAIN_RC`)."""
    from kaibot.ingest import daily_bars as dbars
    from kaibot.ingest import data_alarms
    from kaibot.ingest.entry_checks import data_deadline

    day = dbars.last_session(dbars.complete_through(now))
    hold = data_alarms.active_hold(data / "daily")
    if hold is not None:
        return Wait(day, data_alarms.held_reason(hold), True)
    through = latest_session(data)
    if through is not None and through >= day:
        return None
    return Wait(day, f"the prices of {day} are not in yet (the last complete fetch reached {through or 'no session'}); "
                     "tried again every 15 minutes", now >= data_deadline(day))


def load_views(root: Path, day: date, list_symbols: Sequence[str], now: datetime | None = None,
               universe_file: Path | None = None):
    """(index view, lists' view or None, key -> ticker of the lists' view, tickers without history)."""
    from kaibot.engine import daily_report as dr
    from kaibot.engine import live_daily
    from kaibot.engine.daily import DailyData
    from kaibot.ingest import daily_bars as dbars
    from kaibot.ingest.daily_store import DailyStore
    from kaibot.ingest.history_requests import resolve
    from kaibot.risk.profiles import live_universe

    uf = universe_file or ROOT / "config" / "universe_history.yaml"
    wide = live_universe() == live_daily.FULL_INDEX
    index = live_daily.StoreLoader(root, uf, wide=wide)(day, now or datetime.now(UTC))
    lists, keymap, missing = None, {}, []
    if list_symbols:
        droot = root / "daily"
        got, missing = resolve(list_symbols, DailyStore(droot).keys(),
                               lambda k: dbars.read_meta(dbars.bars_path(droot, k))
                               if dbars.bars_path(droot, k).exists() else {})
        if got:
            start = day - timedelta(days=live_daily.StoreLoader.LOOKBACK_DAYS)
            m, _ = dr.load_store(root, uf, "list", str(start), str(day), tickers=list(got), short_view=True)
            lists = DailyData.from_market(m)
            keymap = {v: t for t, v in got.items()}
            if lists.dates[-1].astype(object) != day:
                lists = None  # the lists' bars do not reach the session: ranked from the index view only
    return index, lists, keymap, missing


def _code_sha(root: Path) -> str | None:
    try:
        out = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, cwd=root,
                             timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return out or None


def publish(session, *, root: Path, day: date | None = None, views: Callable | None = None, dry_run: bool = False,
            log: Callable = print) -> dict:
    """Compute the newest session's snapshot and send it once. Returns what happened."""
    day = day or latest_session(root / "data")
    if day is None:
        log("rule preview: the daily store has no fetch-complete marker yet; nothing published")
        return {"status": "no_session"}
    syms = [] if session is None else list(session.rpc("kb_helper_rule_preview_symbols", {}) or [])
    index, lists, keymap, missing = (views or (lambda d, s: load_views(root / "data", d, s)))(day, syms)
    rows, on = snapshot(index, lists, day, read_names(), keymap)
    meta = {"market_on": on, "code_sha": _code_sha(root)}
    summary = {"as_of": day.isoformat(), "stocks": len(rows), "in_index": sum(r["in_index"] for r in rows),
               "market_on": on, "lists_without_history": sorted(missing)}
    if dry_run or session is None:
        log(f"rule preview (dry run): {json.dumps(summary)}")
        return {"status": "dry_run", **summary}
    ans = session.rpc("kb_helper_rule_preview_publish", {"p_as_of": day.isoformat(), "p_meta": meta,
                                                         "p_rows": rows})
    log(f"rule preview: {json.dumps({**summary, 'answer': ans})}")
    return {"status": "already" if (ans or {}).get("already") else "published", **summary}


def main(argv: list[str] | None = None, helper_factory: Callable | None = None) -> int:
    """`python -m kaibot.evaluation.rule_preview`: the research runner's job (no --data, no --env). Exit code 75: the
    last session's prices are not in yet, the runner tries again at its next tick (D8-5)."""
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--dry-run", action="store_true", help="compute and summarise; send nothing")
    a = ap.parse_args(argv)
    session = None
    if helper_factory is not None:
        session = helper_factory()
    elif not a.dry_run:
        from kaibot.common.helper_session import HelperSession, helper_env
        from kaibot.engine.config import DEFAULT_SUPABASE_URL

        env = helper_env()
        if env is None:
            raise SystemExit("no helper.env (docs/ops/helper_role.md): the rule preview signs in as the helper")
        session = HelperSession.from_env(env, DEFAULT_SUPABASE_URL)
    from kaibot.common.helper_session import TRY_AGAIN_RC
    from kaibot.engine.live_daily import DataNotReady

    if wait := prices_wait(ROOT / "data", datetime.now(UTC)):
        print(f"rule preview: {wait.text}; the job waits")
        return TRY_AGAIN_RC  # D8-5: 0 would spend the job, and the page would keep an older session
    try:
        publish(session, root=ROOT, dry_run=a.dry_run)
    except DataNotReady as e:
        print(f"rule preview: the session is not ready ({e}); nothing published")
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
