"""One research command for every registered strategy (issue #116): the unchanged `Engine` with `SimBroker` and
`SimClock` through the one runner (engine/runner.py), with only the chosen strategy switched on.

    python -m kaibot.engine.research --strategy dip_reversal
    python -m kaibot.engine.research --strategy orb_stocks_in_play --level aggressive --out /tmp/orb.json
    python -m kaibot.engine.research --list
    python -m kaibot.engine.research --strategy trend_momentum --universe pit     # multi-day: engine/daily_report.py

Bars: a directory in the engine-spine format (`bars.parquet`: symbol, ts, o/h/l/c in cents, v, vw in 1/100 cent;
`meta.json`: sessions, test_days, sector_of, market, fomc, vix_prev_close, news). The default is the committed
fixture tests/fixtures/engine_spine. A live strategy trades alone at the level; a shadow strategy runs alone in
shadow mode next to no live rule (its signals and day-end counterfactuals are in the summary). Multi-day
strategies (`trend_momentum`, `mom_12_1_band`, `mom_12_1_band_nofilter`, issue #161) run on daily bars through
`engine/daily.py` and produce a Gate B report from the engine's own fills (`engine/daily_report.py`):
`--universe fixture` (the default: tests/fixtures/daily_momentum), `today` or `pit` (the daily store under
`--data`), or `list --tickers A,B,C` (#1015: a hand-picked custom list from the same store, labelled "hand-picked
list: hindsight and survivorship bias" and logged as a trial of its own).

Numbers from here are research until a pre-registration exists (docs/prereg/), and read `pnl_venue`: the engine's
reported P&L counts SimBroker's costs twice (review of #136, D4). The engine runs on the local journal
(engine/journal.py, S77) in a temporary file, so the run is the same fold over the same entries as on paper, with
the ledger's mark-to-market close per session in the summary. `--corporate-actions` books dividends and splits
from the daily store (data/daily, docs/ops/daily_bars.md) for symbols held at an open. Nothing is written anywhere
but `--out` (and, #472, a trial row): every run is refused unless its rule is pre-registered, before any bar is
read; a run on bars other than the committed fixture passes the hold-out guard on its last day (S6-2, #1566) and
logs one trial row to `<--data>/trials.jsonl`. `--universe fixture` reads only the committed daily fixture.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from collections import Counter
from datetime import UTC, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from kaibot.engine.config import ROOT
from kaibot.engine.journal import Journal, JournalStore
from kaibot.engine.runner import simulation
from kaibot.replay.data import ET
from kaibot.risk.profiles import load_profiles
from kaibot.strategies import registry
from kaibot.strategies.base import Holding, Mode

FIXTURE = ROOT / "tests" / "fixtures" / "engine_spine"


def load_bars(directory: Path) -> dict:
    raw = pd.read_parquet(directory / "bars.parquet")
    meta = json.loads((directory / "meta.json").read_text())
    frames = {}
    for sym, g in raw.groupby("symbol", sort=True):
        f = pd.DataFrame({"ts": pd.to_datetime(g["ts"], utc=True)})
        for k in ("o", "h", "l", "c"):
            f[k] = g[k].to_numpy(dtype=float) / 100.0
        f["v"] = g["v"].to_numpy(dtype=float)
        f["vw"] = g["vw"].to_numpy(dtype=float) / 10_000.0
        frames[str(sym)] = f.sort_values("ts").reset_index(drop=True)
    vix = pd.Series({pd.Timestamp(d): float(v) for d, v in meta["vix_prev_close"].items()}).sort_index()
    news = {s: np.sort(np.array([np.datetime64(t.replace("Z", ""), "s") for t in ts], dtype="datetime64[s]"))
            for s, ts in meta.get("news", {}).items()}
    return {"frames": frames, "sector_of": dict(meta["sector_of"]), "market": meta["market"],
            "fomc": {np.datetime64(d, "D") for d in meta.get("fomc", [])}, "vix": vix, "news": news,
            "days": list(meta.get("test_days") or meta["sessions"])}


def last_day(directory: Path, days: list[str] | None) -> str | None:
    """S6-2 (#1566): the last session an intraday run on `directory` reads: the latest of `--days`, else the latest
    session the folder's meta.json names. None (read as "to the newest bar", which the hold-out refuses) when the
    folder names none. Reads meta.json only, no bar."""
    if days:
        return max(str(d)[:10] for d in days)
    try:
        meta = json.loads((directory / "meta.json").read_text())
    except (OSError, ValueError):
        return None
    named = [str(d)[:10] for d in (*(meta.get("sessions") or ()), *(meta.get("test_days") or ()))]
    return max(named) if named else None


def run(strategy: str, *, level: str = "balanced", bars: Path = FIXTURE, days: list[str] | None = None,
        cash: float = 100_000.0, corporate_actions=None) -> dict:
    strat = registry.get(strategy)
    if strat is None:
        raise SystemExit(f"unknown strategy {strategy!r}; registered: {', '.join(registry.names())}")
    if strat.holding is Holding.MULTI_DAY:
        raise SystemExit(f"{strategy} holds for days: run it with --universe (engine/daily_report.py)")
    data = load_bars(Path(bars))
    days = days or data["days"]
    live = [strategy] if strat.mode is Mode.LIVE else []
    start = pd.Timestamp(f"{days[0]} 09:00", tz=ET).tz_convert(UTC).to_pydatetime() - timedelta(minutes=30)
    with tempfile.TemporaryDirectory() as tmp:
        store = JournalStore(Journal(Path(tmp) / "journal.sqlite"))
        sim = simulation(data["frames"], data["sector_of"], data["market"], store=store, policies=load_profiles(),
                         start=start, cache_dir=Path(tmp), vix=data["vix"], fomc=data["fomc"], news=data["news"],
                         cash=cash, strategies={lv: live for lv in load_profiles()},
                         corporate_actions=corporate_actions)
        sim.engine.shadow_only = (strategy,) if strat.mode is Mode.SHADOW else ()
        store.insert("command", {"kind": "new_run", "payload": {"amount_usd": cash, "level": level},
                                 "idempotency_key": "research", "applied_at": None})
        sim.engine.startup()
        sim.engine.apply_commands()
        log = sim.run(days, strict=False)
        out = summary(strategy, level, days, store, log)
        store.journal.close()
    return out


def summary(strategy: str, level: str, days: list[str], store: JournalStore, log) -> dict:
    t = store.tables
    trades = [r for r in t.get("trade", []) if r["strategy"] == strategy]
    signals = [r for r in t.get("signal", []) if r["strategy"] == strategy]
    cf = [(r.get("features") or {}).get("counterfactual") for r in signals if r["mode"] == "shadow"]
    cf = [c for c in cf if c]
    venue = [float((r.get("features") or {}).get("pnl_venue") or 0) for r in trades if r.get("exit_ts")]
    return {
        "strategy": strategy, "level": level, "sessions": days, "ticks": log.ticks,
        "errors": [f"{ts.isoformat()} {e}" for ts, e in log.errors],
        "signals": len(signals), "vetoes": dict(Counter(r["rules_veto"] for r in signals if r["rules_veto"])),
        "trades": len(trades), "exit_reasons": dict(Counter(r.get("exit_reason") for r in trades)),
        "pnl_venue_usd": round(sum(venue), 2),
        "shadow_counterfactual": {"n": len(cf), "pnl_usd": round(sum(c["pnl_usd"] for c in cf), 2)} if cf else None,
        "halts": [r["kind"] for r in t.get("halt", [])],
        "equity": [{k: r[k] for k in ("session", "start_equity", "close_equity", "close_equity_venue", "cash",
                                      "invested", "dividends")} for r in t.get("ledger_day", [])],
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--strategy")
    ap.add_argument("--level", default="balanced", choices=sorted(load_profiles()))
    ap.add_argument("--bars", type=Path, default=FIXTURE)
    ap.add_argument("--days", nargs="*")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--corporate-actions", type=Path, metavar="DAILY_DIR",
                    help="book dividends and splits from this daily store (e.g. data/daily)")
    ap.add_argument("--list", action="store_true", help="list the registered strategies")
    md = ap.add_argument_group("multi-day strategies (daily bars, engine/daily_report.py)")
    md.add_argument("--universe", choices=("fixture", "today", "pit", "list"), default="fixture",
                    help="list (#1015): exactly --tickers, a hand-picked custom list; labelled 'hand-picked list: "
                         "hindsight and survivorship bias' and logged as a trial of its own")
    md.add_argument("--tickers", default="", help="--universe list: the hand-picked tickers, comma-separated")
    md.add_argument("--data", type=Path, default=ROOT / "data", help="holds daily/ (the store), reports/, trials.jsonl")
    md.add_argument("--universe-file", type=Path, default=ROOT / "config" / "universe_history.yaml")
    md.add_argument("--start", default="2016-01-01", help="first bar read (signals need 273 sessions before the test)")
    md.add_argument("--test-start", default="2017-05-01", help="first test session (decision 15: 2017-05 onward)")
    md.add_argument("--end", default=None)
    md.add_argument("--membership-asof", default=None, metavar="YYYY-MM-DD",
                    help="--universe pit (D4-7): the date the S&P 500 change log stands on (default: today); a "
                         "trial row's membership_asof runs it again on the same rows")
    md.add_argument("--control-runs", type=int, default=None,
                    help="exposure-matched random portfolios (the control of Gate B mark 3 and gate v3's S3; "
                         "default from config/gate_v3.yaml: 2,000 for a rule whose family has several rules, 500 "
                         "otherwise; 0 on the fixture)")
    md.add_argument("--grid", choices=("gate", "full"), default="gate")
    md.add_argument("--costs", choices=("v1", "v2"), default="v2",
                    help="cost model of the fills (#559: v2 by default, what gate v3's verdicts use; v1 reproduces "
                         "earlier reports)")
    md.add_argument("--open-holdout", default=None, metavar="ID",
                    help="read the hold-out under this opening of config/holdout.yaml (docs/ops/holdout.md)")
    a = ap.parse_args(argv)
    if a.list or not a.strategy:
        for s in (*registry.STRATEGIES, *registry.MULTI_DAY):
            print(f"{s.name:22} {s.mode:7} {s.holding:10} {'retired' if s.name in registry.RETIRED else ''}")
        return 0
    strat = registry.get(a.strategy)
    if strat is not None and strat.holding is Holding.MULTI_DAY:
        return multi_day(a)
    # #472 (Product, 22 Nov 2026): every research run is registered, the intraday path included, and refused
    # before any bar is read. A run on bars other than the committed fixture is a trial and is logged
    from kaibot.evaluation import trials as trials_mod

    rule = a.strategy.split("~")[0]
    pre_sha = trials_mod.guard(rule, ROOT)
    committed = Path(a.bars).resolve() == FIXTURE.resolve()
    held = None
    if not committed:
        # S6-2 (#1566): bars other than the committed fixture may reach into the hold-out (data/spine_2026 does).
        # The same guard as the multi-day path, on the last day the run reads, before a bar is read
        from kaibot.evaluation import holdout

        held = holdout.enforce(script=__file__, end=last_day(Path(a.bars), a.days), rule=rule,
                               opening=a.open_holdout, data=a.data)
    ca = None
    if a.corporate_actions:
        from kaibot.replay.corporate_actions import daily_store_actions

        ca = daily_store_actions(a.corporate_actions)
    rep = run(a.strategy, level=a.level, bars=a.bars, days=a.days, corporate_actions=ca)
    if not committed:
        from datetime import datetime

        from kaibot.evaluation import holdout

        now = datetime.now(UTC).isoformat(timespec="seconds")
        trials_mod.append_verified(Path(a.data) / "trials.jsonl", {
            "ts": now, "trial_id": f"research_{a.strategy}_{a.level}_{now}", "strategy": rule,
            "variant": "engine_simbroker_intraday", "label": f"engine {a.strategy}", "level": a.level,
            "prereg_sha256": pre_sha, "n_trials": 1, "params": {"spec": a.strategy, "bars": str(a.bars)},
            "window": [min(a.days), max(a.days)] if a.days else None, "holdout": holdout.stamp(held)})
    text = json.dumps(rep, indent=1, sort_keys=True, default=str)
    if a.out:
        a.out.write_text(text + "\n")
    print(text)
    return 0


def multi_day(a: argparse.Namespace) -> int:
    """A multi-day rule through the engine's daily path: the Gate B report from its own fills."""
    from kaibot.engine import daily_report as dr
    from kaibot.evaluation import prereg as prereg_mod

    strat = registry.get(a.strategy)
    try:
        sha = prereg_mod.require(strat.rule, ROOT)
    except prereg_mod.PreregError as e:
        raise SystemExit(f"no run: {e}") from e
    pre = {"file": f"docs/prereg/{strat.rule}.md", "sha256": sha}
    if a.universe == "fixture":
        # S6-2 (#1566): this path logs no trial row and has no hold-out guard, so it reads the committed fixture
        # only. Any other folder of daily bars is the store: --universe today, pit or list (guarded and logged)
        where = dr.FIXTURE if a.bars == FIXTURE else Path(a.bars)
        if where.resolve() != dr.FIXTURE.resolve():
            raise SystemExit(f"no run: --universe fixture reads only the committed fixture "
                             f"{dr.FIXTURE.relative_to(ROOT)}, not {a.bars}; run other daily bars with --universe "
                             "today, pit or list (hold-out guard and a trial row)")
        market, info = dr.load_fixture(dr.FIXTURE)
        runs = 0 if a.control_runs is None else a.control_runs
        out_dir = trials = None
    else:
        # The daily store reaches into the hold-out (M11 ticket 2.6): the same guard as the research scripts,
        # before a bar is read. No --end means "to the newest bar", which is refused. Imported here, as the
        # other evaluation modules are, so the engine's own import graph is unchanged.
        from kaibot.evaluation import holdout

        holdout.enforce(script=__file__, end=a.end, rule=strat.rule, opening=a.open_holdout, data=a.data)
        end = a.end or str(np.datetime64("today", "D"))
        tickers = None
        if a.universe == "list":
            from kaibot.ingest.alpaca_history import parse_symbols

            try:
                tickers = parse_symbols(a.tickers)
            except ValueError as e:
                raise SystemExit(f"--tickers: {e}") from None
        elif a.tickers:
            raise SystemExit("--tickers goes with --universe list only")
        asof = None
        if a.membership_asof:
            from datetime import date

            try:
                asof = date.fromisoformat(a.membership_asof)
            except ValueError:
                raise SystemExit(f"--membership-asof: not a date: {a.membership_asof!r}") from None
        market, info = dr.load_store(a.data, a.universe_file, a.universe, a.start, end, tickers=tickers, today=asof)
        info["window"] = [a.test_start, end]
        if a.control_runs is None:  # #547: never fewer than S3 needs (decision 16 section 15)
            from kaibot.evaluation import gate_v3

            runs = gate_v3.control_runs_for(gate_v3.GateV3.load(ROOT), strat.rule)
        else:
            runs = a.control_runs
        out_dir, trials = reports_dir(a.data), a.data / "trials.jsonl"
    rep = dr.report(a.strategy, market, info, universe=a.universe, level=a.level, control_runs=runs,
                    grid=a.grid, out_dir=out_dir, trials=trials, prereg=pre, cost_model=a.costs)
    if a.out:
        a.out.write_text(json.dumps(rep, indent=1, sort_keys=True, default=str) + "\n")
    print(dr.summary(rep))
    return 0


def reports_dir(data: Path) -> Path:
    """data/reports, or data/runner/reports when this user may not write there (the runner's own macOS user, before
    `install_runner.sh --fix-perms`). Asked before the run: on 29 Dec 2026 a refused file ended a run after its work."""
    for d in (data / "reports", data / "runner" / "reports"):
        try:
            d.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryFile(dir=d):
                return d
        except OSError as e:
            print(f"WARNING: no file can be written in {d.parent.name}/{d.name} ({type(e).__name__})")
    raise SystemExit("no folder for the report can be written: nothing was run")


if __name__ == "__main__":
    sys.exit(main())
