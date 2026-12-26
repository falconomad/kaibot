"""`trend_momentum_band` through the ENGINE with SimBroker, judged by gate v3's sleeve test (M11 ticket 2.9, issue
#460; docs/prereg/trend_momentum_band.md with Amendments 1 and 2, frozen). Research only.

    python scripts/trend_momentum_band.py --data data --end 2024-12-31                 # the pre-registered run
    python scripts/trend_momentum_band.py --data data --end 2024-12-31 --fill close    # provisional: no 15:50 minutes
    python scripts/trend_momentum_band.py --fixture --out /tmp/b --trials '' --control-runs 20     # CI, seconds

Each run is one continuous $100k account through `engine.daily.run_daily` at the rule's pre-registered sizing
(`engine.daily.momentum_builder`, Balanced, 100% exposure cap), at cost model v2 with the near-close orders filled at
the 15:50 price (Amendment 2): the rule at 1x, 2x, 3x and 0x costs and the stress fill (the next open), its five
neighbours, and `trend_momentum` on the same basis for the turnover mark. The exposure-matched random control
(`daily_report.control_for`, seed 460) has 2,000 runs by default, each played twice (decision 33).
`gate_v3.evaluate_sleeve` judges the rule under the evidence-based tier; the pre-registration's turnover mark is judged
beside it: at most two thirds of `trend_momentum`'s, over the mean equity AND over the mean dollars invested.

Trials: n_trials 1 for the rule and each neighbour (six configurations), 0 for the cost, fill and reference runs.
"""

from __future__ import annotations

import argparse
import json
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
from kaibot.evaluation import holdout, snapshot  # noqa: E402
from kaibot.evaluation import prereg as prereg_mod  # noqa: E402
from kaibot.evaluation import research_runs as rr  # noqa: E402
from kaibot.evaluation import tbill as tbill_mod  # noqa: E402
from kaibot.evaluation import trials as trials_mod  # noqa: E402
from kaibot.risk.profiles import load_profiles  # noqa: E402
from kaibot.strategies import momentum as mom  # noqa: E402
from kaibot.strategies.momentum_band import TrendMomentumBand  # noqa: E402

RULE = "trend_momentum_band"
LEVEL = "balanced"
COSTS = (1.0, 2.0, 3.0, 0.0)
TURNOVER_MAX = 2.0 / 3.0  # the pre-registration's own mark: at most two thirds of trend_momentum's
CONTROL_SEED = 460
COST_MODEL = "v2"  # Amendment 2, item 1


def turnover_mark(mine: dict, ref: dict) -> dict:
    """Amendment 2, items 5 and 6: at most two thirds of the parent's over the equity AND over the money invested."""
    out = {"max_ratio": TURNOVER_MAX, "exposure_pct": {"rule": mine["avg_exposure_pct"],
                                                       "trend_momentum": ref["avg_exposure_pct"]}}
    for key in ("turnover", "turnover_invested"):
        a, b = mine[key], ref[key]
        out[key] = {"rule": a, "trend_momentum": b, "ratio": a / b if b > 0 else float("nan"),
                    "met": bool(b > 0 and a <= TURNOVER_MAX * b)}
    out["met"] = out["turnover"]["met"] and out["turnover_invested"]["met"]
    return out


def rejected_because(turn: dict, rep: dict) -> list[str]:
    """Amendment 2, item 9: what rejects the rule. Empty = not rejected."""
    return [] + ([] if turn["met"] else ["turnover mark"]) + \
        [m.upper() for m in ("s1", "s2", "s6") if not rep["marks"][m]["met"]]


def verdict_line(because: list[str]) -> str:
    if because:
        return f"**Rejected: {', '.join(because)} not met** (Amendment 2, item 9).\n\n"
    return "**Not rejected** (Amendment 2, item 9): at best evidence-based, not proven here.\n\n"


def render(out: dict) -> str:
    t, f = out["turnover_mark"], out["at_1550"]
    lines = [f"Costs {out['source']['cost_model']}, near-close orders filled at: {out['source']['fill']}. "
             + (f"Real 15:50 prices: {f['share_of_fills_at_1550']} of fills, {f['share_of_dollars_at_1550']} of "
                "dollars; the rest at the closing print." if f else "Provisional: no verdict (Amendment 2, item 4)."),
             "", "Turnover mark (Amendment 2, items 5 and 6): both ratios at most two thirds of trend_momentum's. "
             f"**{'Holds' if t['met'] else 'Fails its own turnover mark'}.**", ""]
    for key, what in (("turnover", "traded a year over the mean equity"),
                      ("turnover_invested", "traded a year over the mean dollars invested")):
        x = t[key]
        lines.append(f"- {what}: {x['rule']:.2f} against {x['trend_momentum']:.2f}, ratio {x['ratio']:.2f}: "
                     f"{'holds' if x['met'] else 'missed'}")
    lines += [f"- average exposure: {t['exposure_pct']['rule']}% against {t['exposure_pct']['trend_momentum']}%", "",
              "| Run | Trials | CAGR | Sharpe | Max drawdown | Invested | Turnover | Of invested | Cost bp a side |",
              "|---|---|---|---|---|---|---|---|---|"]
    for r in out["rows"]:
        lines.append(f"| {r['label'].replace('|', ', ')} | {r['n_trials']} | {r['cagr_pct']}% | {r['sharpe']} | "
                     f"{r['max_drawdown_pct']}% | {r['avg_exposure_pct']}% | {r['turnover']:.2f} | "
                     f"{r['turnover_invested']:.2f} | {r['cost_bp_per_side']} |")
    lines += ["", *diag.table([(r["label"].replace("|", ", "), r["diagnostics"]) for r in out["rows"]]), ""]
    for k in ("rule|1x", "reference|trend_momentum"):
        lines += [*rr.year_table(k.replace("|", ", "), out["by_year"][k]), ""]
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
    c = gate.cfg["sleeve"]["s3_control"]
    fam = gate.family_of(RULE)  # gate_v3.control_runs_for (#553) does the same; written out for this branch's base
    several = fam is not None and len(gate.families[fam]["rules"]) > 1
    default = int(c.get("random_runs_min_several_rules", c["random_runs_min"]) if several else c["random_runs_min"])
    runs_ctl = default if a.control_runs is None else a.control_runs
    data_dir = Path(a.data)
    trials_mod.guard(RULE)  # #472: registered before any data is read
    ref_sha = trials_mod.guard("trend_momentum")  # the reference run for the turnover mark is registered too
    trials_path = trials_mod.script_registry(a.trials, data_dir, fixture=a.fixture)  # S6-6 (#1570)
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
                           "turnover": rr.turnover(r.book.daily),
                           "turnover_invested": rr.turnover_invested(r.book.daily),
                           "cost_bp_per_side": near.cost_bp(r), "runtime_s": round(time.time() - t, 1)})
        # no result on screen before the rows are in the registry (Amendment 3, item 1)
        print(f"  {label}: done, {runs[label][1]['runtime_s']}s", flush=True)
        return r

    base = TrendMomentumBand()
    rule_run = None
    for c in COSTS:
        r = one(f"rule|{c:g}x", base.fresh(), cost=c, n_trials=int(c == 1.0))
        rule_run = r if c == 1.0 else rule_run
    one("rule|stress", base.fresh(), fill="stress")
    for n in base.neighbours():
        one(f"neighbour|{n.name.split('~')[1]}", n, n_trials=1)
    one("reference|trend_momentum", mom.VERSIONS["trend_momentum"])
    print(f"  random control: {runs_ctl} portfolios, each played twice", flush=True)
    control = dr.control_for(rule_run, market, "trend_momentum", pol, runs_ctl, CONTROL_SEED, 100_000.0,
                             cost_model=COST_MODEL) if runs_ctl > 0 else None
    spy_tr = data.spy_tr[i0:i1 + 1] if data.spy_tr is not None else None
    have_tr = spy_tr is not None and np.isfinite(np.asarray(spy_tr, dtype=float)).all()
    spy_c = data.sig_unfilled_c[:, data.spy]
    s = rr.series(rule_run)
    spy = pd.Series(np.asarray(spy_tr, dtype=float) if have_tr else spy_c[i0:i1 + 1] / spy_c[i0 - 1:i1] - 1,
                    index=s["net"].index)
    uni = "point_in_time" if universe == "pit" else universe

    def account(label, **kw):
        x = rr.series(runs[label][0])
        return g3.Account(x["net"], spy, x["exposure"], x["costs"], universe=uni, **kw)

    run_at = datetime.now(UTC)
    source = {"engine": "simbroker", "cost_model": COST_MODEL, "data_repairs": universe == "pit",
              "benchmark": "spy_total_return" if have_tr else "spy_price_only",
              "fill": a.fill, "run_at": run_at.isoformat(timespec="seconds")}  # #876; decision 33 reads the date
    code_sha = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                              cwd=ROOT).stdout.strip()
    tag = f"{RULE}_{LEVEL}_{universe}_{run_at.strftime('%Y%m%dT%H%M%S')}"
    window = [str(data.dates[i0]), str(data.dates[i1])]
    bills = tbill_mod.find(data_dir)
    if trials_path is not None:
        # S6-3 (#1567), S6-6 (#1570): the run's rows go into the registry BEFORE it is judged and before any number
        # is written, so S4 counts this run's own configurations and a crash cannot leave a seen result unlogged
        for label, (_, row) in runs.items():
            trials_mod.append_verified(trials_path, {
                "ts": run_at.isoformat(timespec="seconds"), "trial_id": f"{tag}_{label}",
                "strategy": RULE if not label.startswith("reference") else "trend_momentum",
                "variant": "engine_simbroker", "label": f"engine {label}", "level": LEVEL, "cost_model": COST_MODEL,
                "universe_mode": universe, "code_sha": code_sha,
                "prereg_sha256": pre.sha256 if not label.startswith("reference") else ref_sha, "gate_sha": gate.sha,
                "n_trials": row["n_trials"], "params": {"spec": row["spec"], "fill": row["fill"],
                                                        "priced_at": row["priced_at"], "cost_multiple": row["cost"]},
                "window": window,
                "metrics": {"cagr_pct": row["cagr_pct"], "daily_sharpe_ann": row["sharpe"],
                            # #702: the active-return Sharpe S4 takes its variance from, for configurations that count
                            **({trials_mod.ACTIVE_SHARPE: g3.active_sharpe_ann(gate, RULE, account(label), bills)}
                               if row["n_trials"] else {}),
                            "max_drawdown_pct": row["max_drawdown_pct"], "turnover": row["turnover"],
                            "turnover_invested": row["turnover_invested"]}})
    reg = trials_mod.load(trials_file=trials_path) if trials_path is not None else None
    rep = g3.evaluate_sleeve(gate, rule=RULE, account=account("rule|1x", control=control),
                             neighbours={k.split("|")[1]: account(k) for k in runs if k.startswith("neighbour|")},
                             prereg=pre, source=source, registry=reg, first_run_at=run_at,
                             tbill=bills, as_of=run_at)
    turn = turnover_mark(runs["rule|1x"][1], runs["reference|trend_momentum"][1])
    because = rejected_because(turn, rep)
    years = {k: rr.by_year(x["net"], x["exposure"], spy) for k in runs for x in [rr.series(runs[k][0])]}
    fills_1550 = near.fill_stats(rule_run, data) if a.fill == "at_1550" else None
    out = {"run_at": run_at.isoformat(timespec="seconds"), "code_sha": code_sha, "rule": RULE,
           "prereg_sha256": pre.sha256, "gate_sha": gate.sha, "holdout": holdout.stamp(None),
           "data_snapshot": snapshot.store_snapshot(data_dir),  # #1245
           "universe": universe,
           "data": info, "window": window, "control_runs": runs_ctl,
           "source": source, "rows": [row for _, row in runs.values()], "control": control,
           "minutes": minutes, "at_1550": fills_1550, "by_year": years,
           "rejected": bool(because), "rejected_because": because,
           "turnover_mark": turn, "gate_v3_sleeve": rep, "runtime_s": round(time.time() - t0, 1)}
    out_dir = Path(a.out or data_dir / "reports")
    (out_dir / tag).mkdir(parents=True, exist_ok=True)
    for label, (r, _) in runs.items():
        pd.DataFrame(r.book.daily).to_csv(out_dir / tag / f"daily_{label.replace('|', '_')}.csv", index=False)
    (out_dir / f"{tag}.json").write_text(json.dumps(out, indent=1, default=str))
    (out_dir / f"{tag}.md").write_text(verdict_line(because) + g3.render_sleeve(rep) + "\n" + render(out))
    print(f"{'rejected' if because else 'not rejected'}; sleeve: {rep['verdict']}; "
          f"turnover mark {'holds' if turn['met'] else 'missed'}; report "
          f"{out_dir / tag}.json ({out['runtime_s']}s)")
    out["file"] = str(out_dir / f"{tag}.json")
    return out


if __name__ == "__main__":
    main()
