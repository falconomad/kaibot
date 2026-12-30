"""The Gate B report of a multi-day rule from the engine's own fills (issue #161; decision 15 sections 5, 7, 10).

    python -m kaibot.engine.research --strategy trend_momentum --universe pit
    python -m kaibot.engine.research --strategy mom_12_1_band --universe pit     # 2,000 control runs (#547)
    python -m kaibot.engine.research --strategy trend_momentum            # the committed fixture (seconds)

Runtime (measured 12 Nov 2026 on 2 shared CPUs, a synthetic store of 730 stocks x 2,730 sessions, 2017-05 to
2026-11): about 80 s for the nine engine runs (about 8 s each for trend_momentum, 5 s for mom_12_1_band) plus about
85 s for the 500-run control: under 3 minutes per rule, plus loading the store. `--control-runs 0` skips mark 3.

Each run is one continuous $100k account of one frozen configuration through `engine/daily.run_daily`: the
strategy plug-in decides after each close, the shared ATR sizing rule sizes, `SimBroker` fills at the next
closing auction (cost model v1 with impact, as pre-registered), the ledger stand-in books. The Gate B marks
(`replay.multiday_core.gate_b`; mark 1 as config/gate_v2.yaml reads it, S6-32) are judged on those accounts:

- marks 1, 2: the base version (base fill, 1x costs, 100% exposure cap, hold through earnings) against SPY total
  return from the daily store (price-only SPY beside it);
- mark 3: the exposure-matched random control of decision 15 section 10 (>= 500 runs). The rule's positions are
  the engine's; the random portfolios that copy them are replayed in the research harness (the only replay of
  that control), and the lower of the rule's own percentile and that of its names replayed there counts;
- mark 4: the same account at 2x costs (3x and the break-even multiple reported);
- mark 5: on `--universe pit` the base row itself;
- mark 6: the five pre-declared neighbours at the base settings.

`--grid full` adds the rest of the pre-registered reporting grid (stress fill, 30 / 60% caps). The approximate
exit-before-earnings variant is not run here (S85). Writes data/reports/engine_<level>_<version>_<universe>_<ts>
.json (+ one daily CSV per run) and one trial row per run in data/trials.jsonl (a base configuration counts 1,
its cost and fill reports 0, as scripts/momentum_core.py counts them).

Sectors (Amendment 4's 40% sector cap, the same in the engine and the harness): a stock's sector is the sector it
is listed under in the universe file (`--universe-file`, config/universe_history.yaml). On `--universe pit` a
company the file does not list (a former member, keyed SYMBOL@ASOF in the daily store, which holds no sector) is
its own sector, as the amendment says; the report's `sectors` counts both. The fixture's sectors are in its
fixture.json.
"""

from __future__ import annotations

import json
import logging
import subprocess
import time
from dataclasses import asdict
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd

from kaibot.engine.config import ROOT
from kaibot.engine.daily import DailyData, DailyRun, daily_returns, run_daily, sessions_window
from kaibot.risk.profiles import load_profiles
from kaibot.strategies import momentum as mom

log = logging.getLogger(__name__)
FIXTURE = ROOT / "tests" / "fixtures" / "daily_momentum"
COSTS = (1.0, 2.0, 3.0, 0.0)
EXPOSURES = (100.0, 60.0, 30.0)
NEED_HISTORY = 252 + 21
STATUS = ("engine + SimBroker (decision 15): strategy plug-ins, closing-auction orders, cost model v1 with impact as "
          "pre-registered; the ledger is the documented stand-in until #117 lands")
STATUS_V2 = ("engine + SimBroker (decision 15): strategy plug-ins, near-close orders filled at the closing print, cost "
             "model v2 (broker.sim.AuctionCostsV2: ADV buckets, the print's venue, capped impact, 2026 fees; #559)")


# ---------------------------------------------------------------- data


def load_fixture(directory: Path = FIXTURE):
    """The committed fixture: a daily store in #124's layout plus `fixture.json` (membership blocks, terminal
    returns, forced exits, the test window). Returns (Market, info)."""
    from kaibot.ingest.daily_store import DailyStore
    from kaibot.replay import multiday_core as mc

    directory = Path(directory)
    meta = json.loads((directory / "fixture.json").read_text())
    store = DailyStore(directory)
    panel = store.panel(meta["symbols"], minute_share=meta.get("minute_share", 0.02))
    member = np.ones(panel.c.shape, dtype=bool)
    for sym, spans in meta.get("not_member", {}).items():
        for a, b in spans:
            member[a:b, panel.col(sym)] = False
    m = mc.Market.from_panel(panel, meta["stocks"], meta["market"], member=member,
                             terminal_returns=meta.get("terminal_returns", {}), sectors=meta.get("sectors", {}))
    for sym, sessions in meta.get("exits", {}).items():
        m.exits[m.raw.col(sym)] = list(sessions)
    where = directory.relative_to(ROOT) if directory.is_relative_to(ROOT) else directory
    return m, {"bars": f"committed fixture {where}", "window": meta["window"]}


def load_store(data: Path, universe_file: Path, mode: str, start: str, end: str, screen=None,
               tickers: list[str] | None = None, today: date | None = None, short_view: bool = False):
    """The daily store (#124) under `data/daily`: `mode` "pit" (the S&P 500 as it was, #123), "today" (the stocks
    of `universe_file`) or "list" (#1015: exactly `tickers`, a hand-picked custom list, each read under its store key;
    research only, labelled `history_requests.BIAS_LABEL`). The same preparation as scripts/momentum_core.py
    (`--bars store`).

    `screen(symbols, stocks)` (the live daily path's integrity gate, #230; None in research): called with the keys
    the view will read and its stocks before anything is read; it may raise, and the stocks it returns may not be
    bought (`Market.from_panel(exclude=...)`, as a disputed key's never-bought window). With `screen` the bundle also
    says which stocks a split dispute alone keeps out of its last session (`notes["in_doubt"]`: key -> why): the live
    path keeps a held one as it is instead of selling it as out of the ranking (audit loop, R1-QUANT-1).

    `short_view` (R2-QUANT-2; the live evening's views, never a research run): a split dispute that is older than
    `start` is located on the store's whole history up to `end`, so that it blocks a stock for the same sessions as in
    a run on the whole history, not for good (`Market.from_panel(longer=...)`)."""
    import yaml

    from kaibot.ingest.daily_store import DailyStore, read_once
    from kaibot.ingest.sp500_pit import Membership, read_outcomes, store_last_bar, terminal_return, view_end
    from kaibot.replay import multiday_core as mc

    cfg = yaml.safe_load(Path(universe_file).read_text())
    stocks = [s for syms in cfg["sectors"].values() for s in syms]
    etfs, spy = list(cfg["sectors"]), cfg["market"]
    root = Path(data) / "daily"
    store = DailyStore(root)
    have = set(store.keys())
    if spy not in have:
        raise SystemExit(f"no {spy} in the daily store {root}: run ./scripts/fetch_daily.sh first "
                         "(docs/ops/daily_bars.md)")
    member, tr = None, {}
    if mode == "pit":
        # #846: the store names its keys. D4-7: `today` (the live path: the view's last session) fixes which rows of
        # the membership are in force; None (research) keeps the clock's date, as before, and records it
        ms = Membership.load(universe=Path(universe_file), store=root, today=today)
        cand = [*stocks, *sorted(have - set(stocks) - set(etfs) - {spy})]
        # #845 (audit 3, D-3): by the stored bars, never a retired ticker's dead file while the view needs later days
        km = ms.key_map(cand, last_bar=store_last_bar(root), end=view_end(end))
        names = [cand[j] for j in sorted(set(km.values()))]
        company = {cand[j]: c for c, j in km.items()}
        outcomes = read_outcomes()
        tr = {k: terminal_return(c, outcomes) for k, c in company.items()}
    elif mode == "list":
        from kaibot.ingest import daily_bars as dbars
        from kaibot.ingest.history_requests import resolve

        if not tickers:
            raise SystemExit("--universe list needs --tickers (the hand-picked list)")
        got, missing = resolve(tickers, store.keys(),
                               lambda k: dbars.read_meta(dbars.bars_path(root, k))
                               if dbars.bars_path(root, k).exists() else {})
        if missing:
            raise SystemExit(f"no history in the daily store {root} for {', '.join(missing)}: ask for it on the "
                             "dashboard (My lists: Download 10 years of history); the night job downloads it")
        names = list(dict.fromkeys(got.values()))
    else:
        names = [s for s in stocks if s in have]
    symbols = [*names, *[e for e in etfs if e in have], spy]
    with read_once():  # the gate behind `screen`, the panel and the spin-offs share one read of each file
        exclude = list(screen(symbols, names)) if screen is not None else []
        panel = store.panel(symbols, start, end)
        actions = store.actions()
        rep = store.adjustment_report()
        bad = rep[rep.get("split_basis_days", pd.Series(dtype=float)).fillna(0) > 0]["key"].astype(str).tolist() \
            if len(rep) else []
        old = [k for k in bad if k in set(names) - set(exclude)] if short_view else []
        longer = store.panel([*old, spy], None, end, minute_share=None) if old else None
    if mode == "pit":
        member = ms.mask(panel.dates, panel.symbols)
    # Amendment 4's 40% sector cap: a stock's sector is the one the universe file lists it under; a stock it does
    # not list (point-in-time: a former member, whose store key is not a universe ticker) is its own sector
    sectors = mc.universe_sectors(cfg)
    # #266 (amendment 6 of both momentum pre-registrations, a data correction): spin-offs are value kept in the
    # signals and credited at their ex-date in research; the records are the store's table, as of this view
    spins = mc.spin_off_records(actions)
    m = mc.Market.from_panel(panel, names, spy, member=member, terminal_returns=tr, disputed=bad, sectors=sectors,
                             exclude=exclude, spin_offs=spins, longer=longer)
    if screen is not None:
        m.notes["in_doubt"] = _in_doubt(m, set(bad) & set(names) - set(exclude), member, panel.dates)
    m.notes["sectors"] = {"from_universe_file": sum(s in sectors for s in names),
                          "own_sector": sum(s not in sectors for s in names)}
    if mode == "pit":
        # #844: a current index member the store holds no key of is not in this view (never ranked or bought). The
        # view still loads, so one missing key never stops a decision, and the member is named: here and in
        # `notes["no_key"]` for the live path. ./scripts/check_pit_store.sh lists the same names
        m.notes["no_key"] = no_key = ms.without_key(company.values())
        if no_key:
            log.warning("daily store %s: %d current S&P 500 member%s no key and %s held back from this view (never "
                        "ranked or bought): %s. Run ./scripts/fetch_daily.sh (docs/ops/pit_universe.md); "
                        "./scripts/check_pit_store.sh shows what the store lacks", root, len(no_key),
                        " has" if len(no_key) == 1 else "s have", "is" if len(no_key) == 1 else "are",
                        ", ".join(f"{c} ({' or '.join(ms.keys(c))})" for c in no_key[:20])
                        + (f", ... and {len(no_key) - 20} more" if len(no_key) > 20 else ""))
    info = {"bars": "daily store (data/daily): raw bars; signals split-adjusted without dividends, spin-offs "
                    "as value kept; orders, costs and share counts raw; dividends and spin-off value credited",
            "stocks": len(names), "excluded_split_basis": bad,
            "sectors": m.notes["sectors"]}
    if mode == "pit":
        # D4-7: the date the membership stood on (the live view's last session, or research's clock date), for the
        # decision record and every trial row; a research run gives it again with --membership-asof
        info["membership_asof"] = m.notes["membership_asof"] = str(ms.today)
    if mode == "list":
        from kaibot.ingest.history_requests import BIAS_LABEL

        info["hand_picked"] = {"tickers": list(tickers or []), "keys": names, "bias": BIAS_LABEL}
    return m, info


def _in_doubt(m, disputed: set[str], member: np.ndarray | None, dates: np.ndarray) -> dict[str, str]:
    """The `disputed` keys whose dispute window covers the last session of `m` -> why. `member`: the index membership
    before the disputes (panel rows, `dates`; None: every stock); a stock that left the index is not in doubt."""
    if m.member is None:
        return {}
    row = int(np.searchsorted(dates, m.raw.dates[-1]))
    return {s: f"{s}: its share basis differs from Alpaca's adjusted prices (a split or volume in dispute)"
            for s in sorted(disputed) if not m.member[-1, m.raw.col(s)]
            and (member is None or member[row, m.raw.col(s)])}


# ---------------------------------------------------------------- one account and its statistics


HAND_PICKED = "hand_picked"  # #1015: the universe mode of a run on a custom list (trial rows, report, gate B)


def list_sha(tickers) -> str:
    """Eight hex digits naming a hand-picked list (order and case ignored): its runs share a configuration key."""
    import hashlib

    return hashlib.sha256(",".join(sorted({str(t).upper() for t in tickers})).encode()).hexdigest()[:8]


_GATE_V2 = None


def mark_1_pre_declared(net: pd.Series) -> dict:
    """S6-32 (audit 6, #1597): Gate B mark 1 as config/gate_v2.yaml pre-declares it (`gate_v2.mark_1`) on a daily
    net return series: {"met", "numbers", "limit", "why"}. The report's marks 1, 4, 5 and 6 read it
    (`multiday_core.mark1`), so the engine report and the gate say the same thing."""
    global _GATE_V2
    from kaibot.evaluation import gate_v2

    if _GATE_V2 is None:
        _GATE_V2 = gate_v2.GateV2.load(ROOT)
    return gate_v2.mark_1(_GATE_V2, net)


def active_sharpe_of(book, rule: str, spy) -> float | None:
    """The annualised Sharpe of a run's return above the same amount of SPY, for its trial row
    (`trials.ACTIVE_SHARPE`; `gate_v3.active_sharpe_ann`: the research window only, hold-out sessions are dropped
    first). S4 takes its trial spread from it. `spy`: SPY's daily returns on the run's own sessions. None when it
    cannot be computed (fewer than 30 sessions on the research window)."""
    from kaibot.evaluation import gate_v3

    idx = pd.DatetimeIndex(pd.to_datetime([str(r["date"]) for r in book.daily]))
    acc = gate_v3.Account(pd.Series([r["pnl"] / r["start"] for r in book.daily], index=idx, dtype=float),
                          pd.Series(np.asarray(spy, dtype=float), index=idx),
                          pd.Series([float(r["exposure"]) for r in book.daily], index=idx))
    try:
        got = gate_v3.active_sharpe_ann(gate_v3.GateV3.load(ROOT), rule, acc)
    except ValueError:  # a session without a finite return: no number, never a wrong one
        return None
    return got if got is not None and np.isfinite(got) else None


_GATE_V3 = None


def research_end() -> pd.Timestamp:
    """The last session before the hold-out (config/gate_v3.yaml `window.research_to`), read once."""
    global _GATE_V3
    from kaibot.evaluation import gate_v3

    if _GATE_V3 is None:
        _GATE_V3 = gate_v3.GateV3.load(ROOT)
    return _GATE_V3.window[1]


def run_stats(run: DailyRun) -> dict:
    from kaibot.evaluation.diagnostics import diagnostics
    from kaibot.replay import multiday_core as mc

    st = mc.account_stats(run.book)
    net = pd.Series(mc.daily_returns(run.book),
                    index=pd.DatetimeIndex(pd.to_datetime([str(r["date"]) for r in run.book.daily])))
    st["mark_1_gate_v2"] = mark_1_pre_declared(net)
    st["diagnostics"] = diagnostics(net, run.book.trades, last=research_end())  # information: no mark reads them
    od = run.ledger.overdrafts
    eq = {str(r["date"]): r["end"] for r in run.book.daily}
    st.update({"new_entries": len(run.opened), "skipped_under_one_share": run.skipped,
               "orders_rejected": len(run.rejected), "fills": len(run.fills),
               # cuts by the outer guards (gap scenario, cash floor): any > 0 is not the pre-registered sizing
               "guard_cuts": len(run.guards), "basis_gaps": len(run.basis_gaps),
               "overdraft_days": len(od),
               "max_overdraft_pct": round(max((-c / eq[d] * 100 for d, c in od if eq.get(d)), default=0.0), 3)})
    return st


def control_for(run: DailyRun, market, spec_name: str, pol, runs: int, seed: int, equity0: float,
                progress=None, cost_model: str | None = None) -> dict:
    """Gate B mark 3 on the engine's positions (see the module docstring). #578: the random portfolios are priced
    with the run's own cost model (`run.cost_model`, or `cost_model` when given), so the comparison is like for
    like: a v2 run's control is a v2 control. The returned dict says which (`cost_model`)."""
    from kaibot.replay import multiday_core as mc
    from kaibot.replay.multiday import costs_for

    model = cost_model or getattr(run, "cost_model", "v1")
    rule = SimpleNamespace(opened=run.opened, resized=run.resized)
    out = mc.exposure_matched_control(market, pol, mc.VERSIONS[spec_name], run.book, rule, run.i0, run.i1,
                                      runs=runs, seed=seed, equity0=equity0, progress=progress,
                                      costs=costs_for(model))
    out["cost_model"] = model
    return out


def label(name: str, fill: str, cost: float, cap: float) -> str:
    return f"{name}|{fill}|{cost:g}x|cap{cap:g}|hold"


def report(version: str, market, info: dict, *, universe: str, level: str = "balanced", start: str | None = None,
           end: str | None = None, equity0: float = 100_000.0, control_runs: int | None = None,
           control_seed: int = 127,
           grid: str = "gate", out_dir: Path | None = None, trials: Path | None = None, prereg: dict | None = None,
           log=print, cost_model: str = "v2") -> dict:
    """Every run Gate B needs (or the full pre-registered grid), the marks, the benchmarks. Writes the report,
    the daily CSVs and the trial rows when `out_dir` / `trials` are given. `cost_model` (#559): "v2" by default
    (Product, 22 Nov 2026: gate v3's final verdicts use cost model v2), "v1" to reproduce an earlier report. Mark 3's
    random portfolios are replayed in the research harness at the run's own cost model (#578: like for like)."""
    from kaibot.replay import multiday_core as mc

    t0 = time.time()
    if control_runs is None:  # #547: the runs gate v3's S3 needs for this rule (config/gate_v3.yaml)
        from kaibot.evaluation import gate_v3

        control_runs = gate_v3.control_runs_for(gate_v3.GateV3.load(ROOT), mom.VERSIONS[version].rule)
    pol = load_profiles()[level]
    data = DailyData.from_market(market)
    w = info.get("window") or [start or "2017-05-01", end or str(data.dates[-1])]
    i0, i1 = sessions_window(data, w[0], w[1])
    if i0 > i1:
        raise SystemExit(f"no session in the test window {w}")
    strategy = mom.VERSIONS[version]
    runs: dict[str, tuple[DailyRun, dict, dict]] = {}

    def one(strat, kind: str, fill: str, cost: float, cap: float) -> dict:
        t = time.time()
        r = run_daily(strat, data, pol, i0, i1, fill=fill, cost=cost, exposure_pct=cap, equity0=equity0,
                      cost_model=cost_model)
        st = run_stats(r)
        lab = label(strat.name, fill, cost, cap)
        row = {"label": lab, "kind": kind, "spec": strat.name, "fill": fill, "cost": cost, "exposure_pct": cap,
               "earnings": "hold", "runtime_s": round(time.time() - t, 1), **st}
        runs[lab] = (r, row, st)
        log(f"  {lab}: CAGR {st['cagr_pct']}%, max drawdown {st['max_drawdown_pct']}%, {st['trades']} trades, "
            f"{row['runtime_s']}s")
        if st["guard_cuts"]:
            log(f"  {lab}: WARNING {st['guard_cuts']} purchases cut by the outer guards: this run is not the "
                "pre-registered sizing (#168)")
        return row

    log(f"{version}: engine + SimBroker, sessions {data.dates[i0]} to {data.dates[i1]} ({i1 - i0 + 1}), "
        f"{len(data.symbols)} symbols, universe {universe}")
    fills = ("base", "stress") if grid == "full" else ("base",)
    caps = EXPOSURES if grid == "full" else (100.0,)
    break_even = {}
    for fill in fills:
        for cap in caps:
            got = {c: one(strategy, "grid" if c else "break_even_input", fill, c, cap) for c in COSTS}
            break_even[got[1.0]["label"]] = mc.break_even_cost(got[1.0]["net_pnl"], got[0.0]["net_pnl"],
                                                               got[1.0]["spread_impact_paid"])
    rows = [row for _, row, _ in runs.values()]
    for r in rows:
        r["break_even"] = break_even.get(r["label"])
    nb = {s.name.split("~")[1]: one(s, "neighbour", "base", 1.0, 100.0) for s in mom.neighbours(version)}
    base_label = label(version, "base", 1.0, 100.0)
    by = {r["label"]: r for r in [*rows, *nb.values()]}
    base = by[base_label]
    dates = data.dates[i0:i1 + 1]
    spy_c = data.sig_unfilled_c[:, data.spy]
    spy_r = spy_c[i0:i1 + 1] / spy_c[i0 - 1:i1] - 1
    bench = {"spy": mc.series_stats(dates, spy_r)}
    spy_ret = spy_r  # what a run's active return is measured against: SPY total return when the store has it
    if data.spy_tr is not None:
        r = np.asarray(data.spy_tr[i0:i1 + 1], dtype=float)
        if np.isfinite(r).all():
            spy_ret = r
            bench["spy_total_return"] = mc.series_stats(dates, r)
    control = None
    if control_runs > 0:
        def tick(n: int) -> None:
            if n % 50 == 0:
                log(f"  exposure-matched control: {n} of {control_runs} runs, {time.time() - t0:.0f}s")

        control = control_for(runs[base_label][0], market, version, pol, control_runs, control_seed, equity0, tick)
        base["control"] = {k: control.get(k) for k in ("kind", "runs", "sharpe_percentile", "cagr_percentile",
                                                       "median", "matched", "committed_exposure_gap_pts", "cost_model",
                                                       "sharpe_p_value",
                                                       "sharpe_percentile_copied_weights",
                                                       "own_volatility")}  # S6-4: the exact p-value
    hand = info.get("hand_picked") if universe == "list" else None
    mode = "point_in_time" if universe == "pit" else HAND_PICKED if universe == "list" else "today"
    gate = mc.gate_b(base, by.get(label(version, "base", 2.0, 100.0)), by.get(label(version, "base", 3.0, 100.0)),
                     bench["spy"], control, nb, break_even.get(base_label), spy_tr=bench.get("spy_total_return"),
                     universe=mode)
    code_sha = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                              cwd=ROOT).stdout.strip()
    run_at = datetime.now(UTC)
    # #1015: a hand-picked list is its own configuration (own trial id and config key) per set of tickers
    where = universe if hand is None else f"list-{list_sha(hand['tickers'])}"
    tag = f"engine_{level}_{version}_{where}_{run_at.strftime('%Y%m%dT%H%M%S')}"
    rep = {"run_at": run_at.isoformat(timespec="seconds"), "code_sha": code_sha, "set": "engine_core",
           "status": STATUS_V2 if cost_model == "v2" else STATUS, "cost_model": cost_model, "version": version,
           "rule": strategy.rule, "prereg": prereg, "level": level,
           "universe": universe, "universe_mode": mode, "data": info, "oos_window": [str(dates[0]), str(dates[-1])],
           "oos_sessions": int(i1 - i0 + 1), "symbols": len(data.symbols), "equity": equity0, "grid": grid,
           "base_label": base_label, "rows": rows, "neighbours": nb, "benchmarks": bench, "control": control,
           "gate_b": gate, "all_marks_pass": all(m["verdict"] == "pass" for m in gate),
           "warnings": ([f"only {i0} sessions before the first test session ({NEED_HISTORY} are needed)"]
                        if i0 < NEED_HISTORY else []),
           "caveats": [
               "mark 3: the random portfolios are replayed in the research harness (the rule's positions are the "
               "engine's); the lower of the two percentiles counts",
               "the exit-before-earnings variant is not run (approximate earnings window; S85)",
               "the ledger is the stand-in of engine/daily.py until #117 merges",
               "Amendment 3: buys are sized against cash minus 3% of equity, a buy above the cash at the print is "
               "cut to whole shares (the venue's cash book never goes below zero), split fractions are paid in "
               "cash; the same in the research harness"],
           "runtime_s": round(time.time() - t0, 1)}
    if hand is not None:
        rep["bias_label"] = hand["bias"]
        rep["hand_picked"] = {"tickers": hand["tickers"], "keys": hand["keys"]}
        rep["warnings"] = [f"{hand['bias']}: the list was picked today, knowing which companies did well and which "
                           "still exist. A gate trial of its own; never the rule's verdict", *rep["warnings"]]  # type: ignore[misc]
        rep["caveats"] = [hand["bias"], *rep["caveats"]]  # type: ignore[misc]
    # S6-6 (#1570; as #1733 for the research scripts): the run's trial rows are appended BEFORE the report is
    # written, so no result reaches the disk without its rows (a failed append writes no report)
    if trials is not None:
        from kaibot.evaluation import trials as trials_registry  # #472: every row through trials.append

        Path(trials).parent.mkdir(parents=True, exist_ok=True)
        for lab, (r, row, st) in runs.items():
            trials_registry.append(trials, json.loads(json.dumps({
                "ts": run_at.isoformat(timespec="seconds"), "trial_id": f"{tag}_{lab}", "strategy": strategy.rule,
                "variant": "engine_simbroker", "label": f"engine {lab}", "level": level, "cost_model": cost_model,
                "universe_mode": universe if hand is None else HAND_PICKED, "code_sha": code_sha, "status": "engine",
                **({"membership_asof": info["membership_asof"]} if info.get("membership_asof") else {}),  # D4-7
                **({"bias": hand["bias"], "hand_picked": hand["tickers"]} if hand is not None else {}),
                "prereg_sha256": (prereg or {}).get("sha256"),
                "n_trials": int(row["fill"] == "base" and row["cost"] == 1.0),
                "params": {"spec": row["spec"], "fill": row["fill"], "cost_multiple": row["cost"],
                           "exposure_cap_pct": row["exposure_pct"], "kind": row["kind"]},
                "window": rep["oos_window"],
                "metrics": {"trades": st["trades"], "net_return_pct": st["return_pct"], "cagr_pct": st["cagr_pct"],
                            "daily_sharpe_ann": st["sharpe"],
                            trials_registry.ACTIVE_SHARPE: active_sharpe_of(r.book, strategy.rule, spy_ret),
                            "max_drawdown_pct": st["max_drawdown_pct"]}},
                default=str)))
        # The series go after every row: on 29 Dec 2026 the runner could not write into the shared folder (its owner's),
        # so a finished run stopped after its first row, without its other rows and its report.
        unsaved = _save_series(Path(trials).parent / "trials", tag, runs)
        if unsaved:
            rep["warnings"] = [*rep["warnings"], unsaved]
            print(f"WARNING: {unsaved}")
    if out_dir is not None:
        out_dir = Path(out_dir)
        (out_dir / tag).mkdir(parents=True, exist_ok=True)
        for lab, (r, _, _) in runs.items():
            safe = lab.replace("|", "_").replace("~", "-")
            pd.DataFrame(r.book.daily).to_csv(out_dir / tag / f"daily_{safe}.csv", index=False)
            pd.DataFrame([asdict(t) for t in r.book.trades]).to_csv(out_dir / tag / f"trades_{safe}.csv", index=False)
        (out_dir / f"{tag}.json").write_text(json.dumps(rep, indent=1, default=str))
        rep["file"] = str(out_dir / f"{tag}.json")
    return rep


def _save_series(folder: Path, tag: str, runs: dict) -> str | None:
    """Each run's daily returns into data/trials/ (for scripts/trial_report.py), when that folder is there. One this
    user may not write in is said, not raised: the rows are logged and the report keeps its own daily files."""
    if not folder.is_dir():
        return None
    for lab, (r, _, _) in runs.items():
        try:
            pd.DataFrame({"date": [str(x["date"]) for x in r.book.daily], "ret": daily_returns(r.book)}).to_csv(
                folder / f"{tag}_{lab.replace('|', '_').replace('~', '-')}.csv", index=False)
        except OSError as e:
            return (f"daily returns not saved in {folder.parent.name}/{folder.name} ({type(e).__name__}): "
                    "scripts/trial_report.py will not have this run's series")
    return None


def summary(rep: dict) -> str:
    """The report as a short markdown table."""
    from kaibot.evaluation.diagnostics import table

    b = rep["benchmarks"]
    lines = [f"## {rep['version']} through the engine ({rep['universe']}), {rep['oos_window'][0]} to "
             f"{rep['oos_window'][1]}", "",
             *([f"**{rep['bias_label']}** ({', '.join(rep['hand_picked']['tickers'])})", ""]
               if rep.get("bias_label") else []),
             rep["status"], "",
             "| Run | Total % | CAGR % | Sharpe | Max DD % | Positive years | Trades | Max overdraft % |",
             "|---|---|---|---|---|---|---|---|"]
    for r in [*rep["rows"], *rep["neighbours"].values()]:
        lines.append(f"| {r['label']} | {r['return_pct']} | {r['cagr_pct']} | {r['sharpe']} | {r['max_drawdown_pct']} "
                     f"| {r['positive_years']} of {r['n_years']} | {r['trades']} | {r['max_overdraft_pct']} |")
    for k, s in b.items():
        lines.append(f"| {k} | {s['return_pct']} | {s['cagr_pct']} | {s['sharpe']} | {s['max_drawdown_pct']} | "
                     f"{s['positive_years']} of {s['n_years']} | | |")
    shown = [(r["label"], r["diagnostics"]) for r in [*rep["rows"], *rep["neighbours"].values()]
             if r.get("diagnostics")]  # a report written before they existed has none
    if shown:
        lines += ["", *table(shown)]
    lines += ["", "| Gate B mark | Verdict | Detail |", "|---|---|---|"]
    lines += [f"| {m['mark']} | {m['verdict']} | {m['detail']} |" for m in rep["gate_b"]]
    lines += ["", f"All marks pass: {'yes' if rep['all_marks_pass'] else 'no'}. Runtime {rep['runtime_s']}s."]
    return "\n".join(lines)

