"""M5 S48: replay one owner config on the design window (CLAUDE.md: every parameter change runs a replay that logs a
trial). Uses the same pipeline and simulator as scripts/run_replay.py (Variant A exits), with the config's rules:
risk limits, focus (Only keeps the focus symbols), entry window, pause rule and VIX limit.

Caveats recorded with every result: Prefer mode ranks only when slots compete, which the replay does not model
(it replays as All); SPY momentum is not part of this replay; the spread and price filters need quotes the bar data
lacks, so the universe filter (>= $5, >= $50M ADV) stands in for them.

S6-9 (#1596; Product, 21 Dec 2026): the replay never reads the hold-out (`config/holdout.yaml`). Its window ends
before `holdout_from`; a window that reaches it is clamped (`research_window`), one that starts inside it is refused,
and every read appends its window to `<data>/config_replay_reads.jsonl` before any bar is read."""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from kaibot.engine.events import from_fomc_dates, load_calendar
from kaibot.engine.userconfig import Rules
from kaibot.evaluation.metrics import max_drawdown, sharpe, t_stat
from kaibot.replay.data import load_news_times, load_symbol
from kaibot.replay.features import regime
from kaibot.replay.pipeline import prepare
from kaibot.replay.sim import run_portfolio

# S6-9 (#1596): the last 17 months of the research period (was 2025-02-01..2026-06-30, wholly inside the hold-out)
DESIGN = ("2023-08-01", "2024-12-31")
CALENDAR = Path(__file__).resolve().parents[3] / "config" / "macro_calendar.yaml"  # what engine/__main__ loads
READ_LOG = "config_replay_reads.jsonl"  # S6-9: one line per replay read, under the data directory


class NoData(RuntimeError):
    """The minute-bar history (M0 #3) or the VIX cache is not on this machine yet."""


class HoldoutWindow(RuntimeError):
    """S6-9: the replay would read the hold-out, or its read could not be logged; nothing was read."""


def research_window(window: tuple[str, str], root: Path | None = None) -> tuple[str, str]:
    """S6-9: `window` with its end moved to the day before the hold-out starts when it reaches it. A window that
    starts inside the hold-out is refused (`HoldoutWindow`): clamping it would leave nothing to replay."""
    from kaibot.evaluation import holdout

    first = holdout.load(root).start
    start, end = date.fromisoformat(str(window[0])), date.fromisoformat(str(window[1]))
    if start >= first:
        raise HoldoutWindow(f"the what-if window starts on {start}, inside the hold-out (every session from {first} "
                            "on is held back: config/holdout.yaml)")
    return start.isoformat(), min(end, first - timedelta(days=1)).isoformat()


def log_read(data_dir: Path, asked: tuple[str, str], read: tuple[str, str], config_sha: str | None) -> dict:
    """S6-9: append one line for this read before any bar is read; if it cannot be written nothing is read."""
    from kaibot.evaluation import holdout

    h = holdout.load()
    if h.holds(date.fromisoformat(read[1])):  # never: research_window clamps; a second lock on the same door
        raise HoldoutWindow(f"the what-if window ends on {read[1]}, inside the hold-out")
    row = {"ts": datetime.now(UTC).isoformat(timespec="seconds"), "window_asked": list(asked),
           "window_read": list(read), "clamped": list(asked) != list(read), "holdout_from": h.start.isoformat(),
           "holdout_read": False, "config_sha": config_sha}
    f = Path(data_dir) / READ_LOG
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        with f.open("a") as fh:
            fh.write(json.dumps(row) + "\n")
    except OSError as e:
        raise HoldoutWindow(f"the replay read could not be logged to {f} ({type(e).__name__}); nothing was read") \
            from None
    return row


def have_data(data_dir: Path, symbols: list[str]) -> bool:
    return all(any((data_dir / "bars_1m" / f"symbol={s}").glob("*.parquet")) for s in symbols) and (
        data_dir / "inputs" / "fred_vixcls.json").exists()


def load_vix(data_dir: Path) -> pd.Series:
    obs = json.loads((data_dir / "inputs" / "fred_vixcls.json").read_text())
    obs = obs.get("observations", obs) if isinstance(obs, dict) else obs
    s = pd.Series({pd.Timestamp(o["date"]): float(o["value"]) for o in obs if o.get("value") not in (".", None)})
    return s.sort_index().shift(1)  # previous close: point-in-time


def replay_config(rules: Rules, cfg: dict, data_dir: Path, fomc: set, equity0: float = 100_000.0,
                  window: tuple[str, str] = DESIGN, events: dict | None = None) -> dict:
    """`events` None = the live engine's macro calendar (every event type, so the owner's quiet window also blocks
    CPI mornings once it reaches 09:35, as `engine.events.in_blackout` does live), plus any `fomc` date it lacks."""
    if events is None:
        events = {d: list(v) for d, v in load_calendar(CALENDAR)[0].items()}
        for d, evs in from_fomc_dates(fomc).items():
            if not any(e == "fomc_statement_1400" for e, _ in events.get(d, ())):
                events.setdefault(d, []).extend(evs)
    sector_of = {s: e for e, syms in cfg["sectors"].items() for s in syms}
    if not have_data(data_dir, [cfg["market"], *cfg["sectors"], *sector_of]):
        raise NoData("minute-bar history or the VIX cache is missing (run ./scripts/fetch_history.sh, M0 #3)")
    # S68: custom tickers replay like any other symbol, against the sector ETF stored in the config. The $-volume
    # filter is point-in-time (candidates()); a ticker without downloaded history blocks the replay, never fakes it.
    custom = {s: e for s, e in rules.custom_universe().items() if s not in sector_of}  # Only mode; else none
    missing = [s for s in sorted(custom) if not any((data_dir / "bars_1m" / f"symbol={s}").glob("*.parquet"))]
    if missing:
        raise NoData(f"minute-bar history is missing for custom ticker(s) {', '.join(missing)} "
                     "(fetch them with scripts/fetch_history.py and a universe file that lists them)")
    sector_of = {**sector_of, **custom}
    asked = (str(window[0]), str(window[1]))
    window = research_window(asked)  # S6-9: never the hold-out
    log_read(data_dir, asked, window, rules.config_sha)
    start, end = np.datetime64(window[0], "D"), np.datetime64(window[1], "D")
    lo = start - np.timedelta64(120, "D")
    spy = load_symbol(data_dir, cfg["market"], lo, end)
    etfs = {e: load_symbol(data_dir, e, lo, end) for e in cfg["sectors"]}
    etfs[cfg["market"]] = spy  # a custom ticker with no known industry is measured against the market
    tradable = [s for s in sector_of if rules.tradable(s)]
    stocks = {s: load_symbol(data_dir, s, lo, end) for s in tradable}
    stocks = {s: sd for s, sd in stocks.items() if sd is not None}
    news = {s: load_news_times(data_dir, s) for s in stocks}
    prep = prepare(stocks, etfs, sector_of, news, start, end, arrays=False)
    cands = prep.cands
    if len(cands):
        cands = cands[(cands["m"] + 1 >= rules.first_entry_m) & (cands["m"] + 1 <= rules.last_entry_m)]
    vix = load_vix(data_dir)
    reg = {}
    for d, (off, vx) in regime(spy, vix).items():
        if start <= d <= end:
            reg[d] = (off | (np.isfinite(vx) and vx > rules.vix_max), vx)
    book = run_portfolio(prep.bars, cands, reg, fomc, rules.policy, equity0=equity0, variant="A",
                         pause_after_losses=rules.pause_losses, pause_minutes=rules.pause_minutes,
                         event_window=rules.event_window_min, events=events)
    trades = pd.DataFrame([t.__dict__ for t in book.trades])
    daily = pd.DataFrame(book.daily)
    n = len(trades)
    per_trade = (trades["pnl"] / equity0).to_numpy() if n else np.array([])
    daily_ret = (daily["pnl"] / daily["start"]).to_numpy() if len(daily) else np.array([])
    eq = equity0 + np.cumsum(daily["pnl"].to_numpy()) if len(daily) else np.array([equity0])
    months = (end - start).astype(int) / 30.44
    return {
        "window": list(window), "symbols": len(stocks), "trades": n,
        **({"window_asked": list(asked)} if list(asked) != list(window) else {}),
        "custom_list": ({"name": rules.custom_name, "tickers": [[s, e] for s, e in sorted(custom.items())]}
                        if custom else None),
        "trades_per_month": round(n / months, 1) if months else None,
        "net_pnl_usd": round(float(trades["pnl"].sum()), 2) if n else 0.0,
        "net_return_pct": round(float(trades["pnl"].sum()) / equity0 * 100, 3) if n else 0.0,
        "t_stat_per_trade": round(t_stat(per_trade), 3), "daily_sharpe_ann": round(sharpe(daily_ret) * np.sqrt(252), 3),
        # #702: that Sharpe is of the ABSOLUTE return. A config-panel replay has no SPY-at-exposure benchmark, so it
        # logs no `daily_active_sharpe_ann`; gate v3's S4 flags such rows and leaves them out of its variance
        "daily_sharpe_series": "absolute_return",
        "max_drawdown": round(max_drawdown(np.r_[equity0, eq]), 4),
        "policy": asdict(rules.policy), "config_sha": rules.config_sha,
        "caveats": ["Prefer mode replays as All (ranking only matters when slots compete)",
                    "SPY momentum not included", "spread/price filters approximated by the universe filter",
                    "survivorship: today's large caps applied to the past",
                    *(["custom tickers: accepted today, applied to the past (tradability and listing history are "
                       "not point-in-time); only the $-volume filter is"] if custom else [])],
    }
