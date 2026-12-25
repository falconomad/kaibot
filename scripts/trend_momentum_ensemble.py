"""`trend_momentum_ensemble` through the ENGINE with SimBroker (docs/prereg/trend_momentum_ensemble.md, frozen): is
`trend_momentum` ranked by the mean of three lookbacks steadier than `trend_momentum` itself? Research only.

    python scripts/trend_momentum_ensemble.py --data data --end 2024-12-31                 # the pre-registered run
    python scripts/trend_momentum_ensemble.py --data data --end 2024-12-31 --fill close    # provisional: no minutes
    python scripts/trend_momentum_ensemble.py --fixture --out /tmp/e --trials '' --control-runs 20     # CI, seconds

Fifteen accounts of $100k through `engine.daily.run_daily` (Balanced, 100% exposure cap, cost model v2, near-close
orders at the 15:50 price): the ensemble at 1x and 2x costs and the stress fill, its five neighbours, `trend_momentum`
and its five neighbours on the same basis, and the parent at 2x. The primary metric is the spread of CAGR over each
rule's own neighbours; the gate v3 sleeve test follows, with the random control played twice (decision 33).

**All three lookbacks were already run on this window** (the pre-registration's "Hindsight"): a good return is no
evidence of skill, and a narrow spread means steadier, not better.

Trials: n_trials 1 for the ensemble, its five neighbours and the parent's five neighbours (eleven); 0 for the parent's
base (already counted at this fill) and for the cost and stress runs.
"""

from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]

import near_close_1550_rerun as near  # noqa: E402  (this folder: how the 15:50 fills were priced)

from kaibot.engine import daily_report as dr  # noqa: E402
from kaibot.engine.daily import DailyData, run_daily, sessions_window  # noqa: E402
from kaibot.evaluation import diagnostics as diag  # noqa: E402
from kaibot.evaluation import gate_v3 as g3  # noqa: E402
from kaibot.evaluation import holdout, mtm, snapshot  # noqa: E402
from kaibot.evaluation import prereg as prereg_mod  # noqa: E402
from kaibot.evaluation import research_runs as rr  # noqa: E402
from kaibot.evaluation import tbill as tbill_mod  # noqa: E402
from kaibot.evaluation import trials as trials_mod  # noqa: E402
from kaibot.risk.profiles import load_profiles  # noqa: E402
from kaibot.strategies import momentum as mom  # noqa: E402
from kaibot.strategies.momentum_ensemble import TrendMomentumEnsemble  # noqa: E402

RULE, PARENT = "trend_momentum_ensemble", "trend_momentum"
LEVEL = "balanced"
COST_MODEL = "v2"
CONTROL_SEED = 90125
SPREAD_MAX = 2.0 / 3.0  # the primary metric: a spread at least a third smaller than the parent's
MINE = ("rule|1x", "neighbour|short", "neighbour|long", "neighbour|exit30", "neighbour|nofilter", "neighbour|risk15")
THEIRS = ("parent|1x", "parent|reg60", "parent|reg125", "parent|exit30", "parent|nofilter", "parent|risk15")


def cagr_pct(net: pd.Series) -> float:
    """The unrounded CAGR in percent (the report's rows are rounded to 0.01)."""
    return float(mtm.cagr(net)) * 100


def primary(cagr: dict[str, float], net: dict[str, pd.Series], paths: np.ndarray) -> dict:
    """The primary metric and what is printed beside it. `cagr` and `net`: label -> CAGR (%) and daily returns."""
    mine, theirs = rr.spread(cagr[k] for k in MINE), rr.spread(cagr[k] for k in THEIRS)
    ratio = mine / theirs if theirs > 0 else math.nan
    look, look_p = rr.spread(cagr[k] for k in MINE[:3]), rr.spread(cagr[k] for k in THEIRS[:3])
    return {"spread_pts": mine, "parent_spread_pts": theirs, "ratio": ratio, "max_ratio": SPREAD_MAX,
            "met": bool(ratio <= SPREAD_MAX), "cagr_pct": {k: cagr[k] for k in (*MINE, *THEIRS)},
            "bootstrap": rr.spread_interval([net[k] for k in MINE], [net[k] for k in THEIRS], paths,
                                            max_ratio=SPREAD_MAX),
            "lookbacks_only": {"spread_pts": look, "parent_spread_pts": look_p,
                               "ratio": look / look_p if look_p > 0 else math.nan, "judged": False}}


def render(out: dict) -> str:
    p, f, s1 = out["primary"], out["at_1550"], out["gate_v3_sleeve"]["marks"]["s1"]["met"]
    b, k = p["bootstrap"], p["lookbacks_only"]
    told = {True: "holds", False: "fails", None: "unknown"}[s1]
    ivl = "not available" if b["interval"] is None else (
        f"{b['interval'][0]:.2f} to {b['interval'][1]:.2f}; at or below the mark in {b['share_at_or_below_mark']:.0%} "
        "of resamples")
    lines = ["All three lookbacks were already run on this window: a good return here is no evidence of skill, and a "
             "narrow spread means steadier, not better.", "",
             f"Costs {COST_MODEL}, near-close orders filled at: {out['source']['fill']}. "
             + (f"Real 15:50 prices: {f['share_of_fills_at_1550']} of fills, {f['share_of_dollars_at_1550']} of "
                "dollars; the rest at the closing print." if f else "Provisional: no verdict."), "",
             f"**{'Rejected' if out['rejected'] else 'Not rejected'}** (pre-registration: spread at most two thirds of "
             f"the parent's, and S1).", "",
             f"- Spread of CAGR over the neighbours: {p['spread_pts']:.2f} points against "
             f"{p['parent_spread_pts']:.2f}, ratio {p['ratio']:.2f}: {'holds' if p['met'] else 'missed'}. "
             f"90% interval of the ratio: {ivl}.",
             f"- S1 (active return above zero): {told}.",
             f"- Not judged, lookbacks alone: {k['spread_pts']:.2f} points against {k['parent_spread_pts']:.2f}, ratio "
             f"{k['ratio']:.2f}.", "",
             "| Run | Trials | CAGR | Sharpe | Max drawdown | Invested | Turnover | Cost bp a side |",
             "|---|---|---|---|---|---|---|---|"]
    for r in out["rows"]:
        lines.append(f"| {r['label'].replace('|', ', ')} | {r['n_trials']} | {r['cagr_pct']}% | {r['sharpe']} | "
                     f"{r['max_drawdown_pct']}% | {r['avg_exposure_pct']}% | {r['turnover']:.2f} | "
                     f"{r['cost_bp_per_side']} |")
    lines += ["", *diag.table([(r["label"].replace("|", ", "), r["diagnostics"]) for r in out["rows"]]), ""]
    for label in ("rule|1x", "parent|1x"):
        lines += [*rr.year_table(label.replace("|", ", "), out["by_year"][label]), ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> dict:
    gate = g3.GateV3.load()
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--data", default="data")
    ap.add_argument("--start", default="2016-01-04")
    ap.add_argument("--end", default="2024-12-31")
    ap.add_argument("--universe", default="pit", choices=("pit", "today"))
    ap.add_argument("--universe-file", default=str(ROOT / "config" / "universe_history.yaml"))
    ap.add_argument("--fixture", action="store_true")
    ap.add_argument("--control-runs", type=int, default=None,
                    help="random control runs (default from config/gate_v3.yaml for the rule: 2,000)")
    ap.add_argument("--out", default=None)
    ap.add_argument("--trials", default=None)
    rr.add_fill_argument(ap)
    holdout.add_argument(ap)
    a = ap.parse_args(argv)
    runs_ctl = g3.control_runs_for(gate, RULE) if a.control_runs is None else a.control_runs
    data_dir = Path(a.data)
    trials_mod.guard(RULE)  # registered before any data is read
    parent_sha = trials_mod.guard(PARENT)
    trials_path = trials_mod.script_registry(a.trials, data_dir, fixture=a.fixture)
    holdout.enforce(script=__file__, end=a.end, rule=RULE, opening=a.open_holdout, data=data_dir)
    pre = prereg_mod.load(RULE)
    t0 = time.time()
    if a.fixture:
        market, info = dr.load_fixture(dr.FIXTURE)
        universe, store_root = "fixture", dr.FIXTURE
    else:
        market, info = dr.load_store(data_dir, Path(a.universe_file), a.universe, a.start, a.end)
        universe, store_root = a.universe, data_dir / "daily"
    data = DailyData.from_market(market)
    lo, hi = gate.window
    w0 = info.get("window", [None])[0] if a.fixture else str(lo.date())
    i0, i1 = sessions_window(data, w0, min(pd.Timestamp(a.end), hi).date())
    data, minutes = rr.priced(data, a.fill, store_root=store_root, data_dir=data_dir, end=str(data.dates[i1]),
                              fixture=a.fixture)
    print(f"{RULE}: {data.dates[i0]} to {data.dates[i1]}, universe {universe}, costs {COST_MODEL}, fill {a.fill}; "
          f"loaded in {time.time() - t0:.0f}s", flush=True)
    pol = load_profiles()[LEVEL]
    runs: dict[str, tuple] = {}

    def one(label, strat, *, fill="base", cost=1.0, n_trials=0):
        t = time.time()
        r = run_daily(strat, data, pol, i0, i1, fill=fill, cost=cost, cost_model=COST_MODEL,
                      execution=rr.EXECUTION[a.fill] if fill == "base" else "near_close")
        st = dr.run_stats(r)
        runs[label] = (r, {"label": label, "spec": strat.name, "fill": fill, "cost": cost, "n_trials": n_trials,
                           "priced_at": "open" if fill == "stress" else a.fill, **st,
                           "turnover": rr.turnover(r.book.daily), "cost_bp_per_side": near.cost_bp(r),
                           "runtime_s": round(time.time() - t, 1)})
        # no result on screen before the rows are in the registry (Amendment 1, item 1)
        print(f"  {label}: done, {runs[label][1]['runtime_s']}s", flush=True)

    rule, parent = TrendMomentumEnsemble(), mom.VERSIONS[PARENT]
    one("rule|1x", rule, n_trials=1)
    one("rule|2x", rule, cost=2.0)
    one("rule|stress", rule, fill="stress")
    for n in rule.neighbours():
        one(f"neighbour|{n.name.split('~')[1]}", n, n_trials=1)
    one("parent|1x", parent)
    one("parent|2x", parent, cost=2.0)
    for n in mom.neighbours(PARENT):
        one(f"parent|{n.name.split('~')[1]}", n, n_trials=1)
    rule_run = runs["rule|1x"][0]
    print(f"  random control: {runs_ctl} portfolios, each played twice", flush=True)
    control = dr.control_for(rule_run, market, PARENT, pol, runs_ctl, CONTROL_SEED, 100_000.0,
                             cost_model=COST_MODEL) if runs_ctl > 0 else None
    spy_tr = data.spy_tr[i0:i1 + 1] if data.spy_tr is not None else None
    have_tr = spy_tr is not None and np.isfinite(np.asarray(spy_tr, dtype=float)).all()
    spy_c = data.sig_unfilled_c[:, data.spy]
    s = {k: rr.series(r) for k, (r, _) in runs.items()}
    spy = pd.Series(np.asarray(spy_tr, dtype=float) if have_tr else spy_c[i0:i1 + 1] / spy_c[i0 - 1:i1] - 1,
                    index=s["rule|1x"]["net"].index)
    uni = "point_in_time" if universe == "pit" else universe

    def account(label, **kw):
        x = s[label]
        return g3.Account(x["net"], spy, x["exposure"], x["costs"], universe=uni, **kw)

    run_at = datetime.now(UTC)
    source = {"engine": "simbroker", "cost_model": COST_MODEL, "data_repairs": universe == "pit",
              "benchmark": "spy_total_return" if have_tr else "spy_price_only", "fill": a.fill,
              "run_at": run_at.isoformat(timespec="seconds")}
    code_sha = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                              cwd=ROOT).stdout.strip()
    tag = f"{RULE}_{LEVEL}_{universe}_{run_at.strftime('%Y%m%dT%H%M%S')}"
    window = [str(data.dates[i0]), str(data.dates[i1])]
    bills = tbill_mod.find(data_dir)
    if trials_path is not None:  # the rows go into the registry before anything is judged or written
        for label, (_, row) in runs.items():
            of = PARENT if label.startswith("parent") else RULE
            trials_mod.append_verified(trials_path, {
                "ts": run_at.isoformat(timespec="seconds"), "trial_id": f"{tag}_{label}", "strategy": of,
                "variant": "engine_simbroker", "label": f"engine {label}", "level": LEVEL, "cost_model": COST_MODEL,
                "universe_mode": universe, "code_sha": code_sha,
                "prereg_sha256": parent_sha if of == PARENT else pre.sha256, "gate_sha": gate.sha,
                "n_trials": row["n_trials"], "params": {"spec": row["spec"], "fill": row["fill"],
                                                        "priced_at": row["priced_at"], "cost_multiple": row["cost"]},
                "window": window,
                "metrics": {"cagr_pct": row["cagr_pct"], "daily_sharpe_ann": row["sharpe"],
                            **({trials_mod.ACTIVE_SHARPE: g3.active_sharpe_ann(gate, of, account(label), bills)}
                               if row["n_trials"] else {}),
                            "max_drawdown_pct": row["max_drawdown_pct"], "turnover": row["turnover"]}})
    reg = trials_mod.load(trials_file=trials_path) if trials_path is not None else None
    rep = g3.evaluate_sleeve(gate, rule=RULE, account=account("rule|1x", control=control),
                             neighbours={k.split("|")[1]: account(k) for k in runs if k.startswith("neighbour|")},
                             prereg=pre, source=source, registry=reg, first_run_at=run_at, tbill=bills, as_of=run_at)
    main_metric = primary({k: cagr_pct(s[k]["net"]) for k in (*MINE, *THEIRS)},
                          {k: s[k]["net"] for k in (*MINE, *THEIRS)}, g3.bootstrap_paths(gate, i1 - i0 + 1))
    out = {"run_at": run_at.isoformat(timespec="seconds"), "code_sha": code_sha, "rule": RULE,
           "prereg_sha256": pre.sha256, "gate_sha": gate.sha, "holdout": holdout.stamp(None),
           "data_snapshot": snapshot.store_snapshot(data_dir),
           "universe": universe, "data": info, "window": window, "control_runs": runs_ctl, "source": source,
           "minutes": minutes, "at_1550": near.fill_stats(rule_run, data) if a.fill == "at_1550" else None,
           "rows": [row for _, row in runs.values()], "control": control, "primary": main_metric,
           "rejected": not (main_metric["met"] and rep["marks"]["s1"]["met"] is True),
           "by_year": {k: rr.by_year(x["net"], x["exposure"], spy) for k, x in s.items()},
           "gate_v3_sleeve": rep, "runtime_s": round(time.time() - t0, 1)}
    out_dir = Path(a.out or data_dir / "reports")
    (out_dir / tag).mkdir(parents=True, exist_ok=True)
    for label, (r, _) in runs.items():
        pd.DataFrame(r.book.daily).to_csv(out_dir / tag / f"daily_{label.replace('|', '_')}.csv", index=False)
    (out_dir / f"{tag}.json").write_text(json.dumps(out, indent=1, default=str))
    (out_dir / f"{tag}.md").write_text(render(out) + "\n" + g3.render_sleeve(rep))
    print(f"spread ratio {main_metric['ratio']:.2f} (mark 0.67); {'rejected' if out['rejected'] else 'not rejected'}; "
          f"sleeve: {rep['verdict']}; report {out_dir / tag}.json ({out['runtime_s']}s)")
    out["file"] = str(out_dir / f"{tag}.json")
    return out


if __name__ == "__main__":
    main()
