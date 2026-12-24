"""What the December 2026 research scripts share (scripts/low_beta_sleeve.py, scripts/earnings_surprise_drift.py): the
data of one test, one engine run and its row, the gate's account of it, the trial rows and the report's tables. Research
only. It simulates nothing itself: every account comes from `engine.daily.run_daily` with `SimBroker`.

Costs are model v2. Orders fill at the 15:50 price when the machine has any minute history (`execution="at_1550"`), else
at the closing print; `Setup.source` says which, and gate v3 passes only the first.
"""

from __future__ import annotations

import json
import math
import subprocess
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from kaibot.engine import daily_report as dr
from kaibot.engine.config import ROOT
from kaibot.engine.daily import DailyData, daily_returns, run_daily, sessions_window
from kaibot.evaluation import gate_v3 as g3
from kaibot.evaluation import trials as trials_mod
from kaibot.evaluation.diagnostics import table as diagnostics_table
from kaibot.replay import minute_1550 as m1550
from kaibot.replay.multiday_core import year_returns
from kaibot.risk.profiles import load_profiles

LEVEL, COST_MODEL, EQUITY0 = "balanced", "v2", 100_000.0


@dataclass
class Setup:
    gate: g3.GateV3
    market: object
    data: DailyData
    info: dict
    universe: str
    i0: int
    i1: int
    execution: str  # at_1550 | near_close
    minutes: dict
    spy: pd.Series
    source: dict
    pol: object = field(default_factory=lambda: load_profiles()[LEVEL])
    runs: dict = field(default_factory=dict)  # label -> (DailyRun, row)

    @property
    def window(self) -> list[str]:
        return [str(self.data.dates[self.i0]), str(self.data.dates[self.i1])]


def load(data_dir: Path, universe_file: Path, *, fixture: bool, start: str, end: str) -> Setup:
    """The point-in-time store (or the committed fixture) cut to gate v3's research window."""
    gate = g3.GateV3.load(ROOT)
    if fixture:
        market, info = dr.load_fixture(dr.FIXTURE)
        universe, store, first = "fixture", dr.FIXTURE, info["window"][0]
    else:
        market, info = dr.load_store(data_dir, universe_file, "pit", start, end)
        universe, store, first = "pit", data_dir / "daily", str(gate.window[0].date())
    data = DailyData.from_market(market)
    i0, i1 = sessions_window(data, first, min(pd.Timestamp(end), gate.window[1]).date())
    if i0 > i1:
        raise SystemExit("no session in the test window")
    price, volume, minutes = m1550.arrays(store, data, data_dir, end=str(data.dates[i1]))
    execution = "near_close"
    if minutes["symbols_with_minutes"]:
        data, execution = data.with_1550(price, volume), "at_1550"
    else:
        print("WARNING: no minute history here, so orders fill at the closing print (fill: close). Gate v3 asks for "
              "the 15:50 price: this run is provisional, whatever its marks say", flush=True)
    index = pd.DatetimeIndex(data.dates[i0:i1 + 1].astype("datetime64[ns]"))
    total = None if data.spy_tr is None else np.asarray(data.spy_tr[i0:i1 + 1], dtype=float)
    have = total is not None and np.isfinite(total).all()
    c = data.sig_unfilled_c[:, data.spy]
    spy = pd.Series(total if have else c[i0:i1 + 1] / c[i0 - 1:i1] - 1, index=index)
    source = {"engine": "simbroker", "cost_model": COST_MODEL, "data_repairs": universe == "pit",
              "benchmark": "spy_total_return" if have else "spy_price_only",
              "fill": "at_1550" if execution == "at_1550" else "close"}
    return Setup(gate, market, data, info, universe, i0, i1, execution, minutes, spy, source)


def play(s: Setup, label: str, strategy, *, cost: float = 1.0, n_trials: int = 0, builder=None, late: int = 0):
    """One continuous account from `late` sessions after the window's first, kept in `s.runs[label]` with its row."""
    t = time.time()
    r = run_daily(strategy, s.data, s.pol, s.i0 + late, s.i1, cost=cost, equity0=EQUITY0, execution=s.execution,
                  cost_model=COST_MODEL, builder=builder)
    st = dr.run_stats(r)
    row = {"label": label, "spec": strategy.name, "fill": s.source["fill"], "cost": cost, "n_trials": n_trials,
           "start_offset": late, **st, "share_filled_at_1550": filled_at_1550(s, r)}
    row["runtime_s"] = round(time.time() - t, 1)
    s.runs[label] = (r, row)
    print(f"  {label}: {len(r.book.daily)} sessions in {row['runtime_s']}s", flush=True)
    return r


def filled_at_1550(s: Setup, run) -> float | None:
    """The share of the run's order fills that had a real 15:50 price."""
    if s.execution != "at_1550":
        return 0.0
    f = [x for x in run.fills if x["reason"] not in ("cash_in_lieu", "delisted", "end_of_data")]
    good = sum(math.isfinite(float(s.data.raw_1550[x["i"], s.data.col(x["symbol"])])) for x in f)
    return round(good / len(f), 4) if f else None


def account(s: Setup, label: str, **kw) -> g3.Account:
    """The run as gate v3 reads it: net returns, SPY, exposure at the close and the day's costs."""
    d = s.runs[label][0].book.daily
    index = pd.DatetimeIndex([pd.Timestamp(str(r["date"])) for r in d])
    costs = [float(r["cost"]) / float(r["start"]) if r["start"] else 0.0 for r in d]
    return g3.Account(pd.Series(daily_returns(s.runs[label][0].book), index=index), s.spy.reindex(index),
                      pd.Series([float(r["exposure"]) for r in d], index=index), pd.Series(costs, index=index),
                      universe="point_in_time" if s.universe == "pit" else s.universe, **kw)


def active(s: Setup, label: str) -> dict:
    """`gate_v3.active_return`: the active return (`active`), its benchmark and SPY on the research window."""
    return g3.active_return(s.gate, "selection", account(s, label))


def code_sha() -> str:
    return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, cwd=ROOT
                          ).stdout.strip()


def log_trials(s: Setup, path: Path, tag: str, run_at, rule_of: Callable[[str], str], bills=None) -> None:
    """One row a run, before anything is judged or written. `rule_of(label)`: the rule a run belongs to. A rule
    without a pre-registration ends the run here and nothing is logged."""
    shas = {r: trials_mod.guard(r) for r in dict.fromkeys(map(rule_of, s.runs))}
    for label, (_, row) in s.runs.items():
        rule = rule_of(label)
        params = {k: row[k] for k in ("spec", "fill", "cost", "start_offset")}
        trials_mod.append_verified(path, {
            "ts": run_at.isoformat(timespec="seconds"), "trial_id": f"{tag}_{label}", "strategy": rule,
            "variant": "engine_simbroker", "label": f"engine {label}", "level": LEVEL, "cost_model": COST_MODEL,
            "universe_mode": s.universe, "code_sha": code_sha(), "prereg_sha256": shas[rule], "gate_sha": s.gate.sha,
            "n_trials": row["n_trials"], "params": {**params, "cost_multiple": row["cost"]}, "window": s.window,
            "metrics": {"cagr_pct": row["cagr_pct"], "daily_sharpe_ann": row["sharpe"],
                        **({trials_mod.ACTIVE_SHARPE: g3.active_sharpe_ann(s.gate, rule, account(s, label), bills)}
                           if row["n_trials"] else {}),
                        "max_drawdown_pct": row["max_drawdown_pct"], "turnover": row.get("turnover")}})


def by_year(s: Setup, label: str) -> dict[str, dict]:
    """Calendar year -> the run's, its benchmark's (SPY at the same exposure) and SPY's return, in percent."""
    a = active(s, label)
    cols = {"rule": a["net"], "spy_same_exposure": a["benchmark"], "spy": a["spy"]}
    got = {k: year_returns(x.index.to_numpy(), x.to_numpy()) for k, x in cols.items()}
    return {y: {k: got[k][y] for k in cols} for y in got["rule"]}


def tables(s: Setup, years: Mapping[str, dict]) -> str:
    """The run table, the by-year table and the diagnostics, as markdown."""
    out = ["| Run | CAGR % | Max drawdown % | Sharpe | Closed positions | Filled at a real 15:50 price | n_trials |",
           "|---|---|---|---|---|---|---|"]
    rows = [r for _, r in s.runs.values()]
    keys = ("cagr_pct", "max_drawdown_pct", "sharpe", "trades", "share_filled_at_1550", "n_trials")
    out += [f"| {r['label'].replace('|', ', ')} | " + " | ".join(str(r[k]) for k in keys) + " |" for r in rows]
    out += ["", "By calendar year, percent (2017 starts in May):", "",
            "| Year | Rule | SPY at its exposure | SPY |", "|---|---|---|---|"]
    out += [f"| {y} | {v['rule']} | {v['spy_same_exposure']} | {v['spy']} |" for y, v in years.items()]
    out += ["", *diagnostics_table([(r["label"].replace("|", ", "), r["diagnostics"]) for r in rows])]
    return "\n".join(out) + "\n"


def write(s: Setup, out_dir: Path, tag: str, report: dict, text: str) -> str:
    """The JSON, the markdown page and one CSV of daily rows a run. Returns the JSON's path."""
    (out_dir / tag).mkdir(parents=True, exist_ok=True)
    for label, (r, _) in s.runs.items():
        pd.DataFrame(r.book.daily).to_csv(out_dir / tag / f"daily_{label.replace('|', '_')}.csv", index=False)
    (out_dir / f"{tag}.json").write_text(json.dumps(report, indent=1, default=str))
    (out_dir / f"{tag}.md").write_text(text)
    print(f"report {out_dir / tag}.json", flush=True)
    return str(out_dir / f"{tag}.json")
