"""`trend_momentum` with a reduce-only size on top, through the ENGINE with SimBroker, against `trend_momentum` itself
(engine audit A1 section 8, candidates 2 and 3; docs/prereg/trend_momentum_volcap.md, trend_momentum_riskshare.md).
Research only.

    python scripts/trend_momentum_overlay.py --rule trend_momentum_volcap --data data --end 2024-12-31
    python scripts/trend_momentum_overlay.py --rule trend_momentum_riskshare --data data --end 2024-12-31
    python scripts/trend_momentum_overlay.py --rule trend_momentum_volcap --fixture --out /tmp/o --trials ''   # CI

Every run is one $100,000 account through `engine.daily.run_daily`, cost model v2, filled at the 15:50 price when the
machine has minute history (`bars_1m/` or `bars_1550/` under --data) and at the closing print when it has none (said in
the report): the parent and the rule at 1x and 2x costs, the rule's neighbours, and the reference table (the same picks
at equal weights and by inverse volatility). The rule's own paired marks (`evaluation/overlay_tests.py`) decide between
"rejected" and "not rejected"; gate v3's sleeve marks are printed beside them. The random control is off by default
(the pre-registrations say why): --control-runs 2000 adds it, about 12 minutes.

Trials: n_trials 1 for the rule and each neighbour (four configurations), 0 for the parent, the 2x and the reference
runs. The rows are in the registry before any mark is computed.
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
sys.path.insert(0, str(ROOT / "src"))

from kaibot.engine import daily_report as dr  # noqa: E402
from kaibot.engine.daily import DailyData, daily_returns, momentum_builder, run_daily, sessions_window  # noqa: E402
from kaibot.evaluation import diagnostics as diag  # noqa: E402
from kaibot.evaluation import gate_v3 as g3  # noqa: E402
from kaibot.evaluation import holdout, mtm, snapshot  # noqa: E402
from kaibot.evaluation import overlay_tests as ot  # noqa: E402
from kaibot.evaluation import prereg as prereg_mod  # noqa: E402
from kaibot.evaluation import tbill as tbill_mod  # noqa: E402
from kaibot.evaluation import trials as trials_mod  # noqa: E402
from kaibot.replay import minute_1550 as m1550  # noqa: E402
from kaibot.risk.profiles import load_profiles  # noqa: E402
from kaibot.strategies import momentum as mom  # noqa: E402
from kaibot.strategies import momentum_overlays as mo  # noqa: E402

PARENT, LEVEL, CAP, COST_MODEL = "trend_momentum", "balanced", 100.0, "v2"
RULES = {"trend_momentum_volcap": (mo.VolCap, mo.VOLCAP_NEIGHBOURS, 2602),
         "trend_momentum_riskshare": (mo.RiskShare, mo.RISKSHARE_NEIGHBOURS, 2603)}  # shape, neighbours, control seed
REFERENCES = ("equal", "inverse_volatility")
ATR_TO_SD = 1.4  # riskshare, forecast B


def series(run) -> pd.DataFrame:
    rows = run.book.daily
    return pd.DataFrame({"net": daily_returns(run.book), "exposure": [float(r["exposure"]) for r in rows],
                         "costs": [float(r["cost"]) / float(r["start"]) if r["start"] else 0.0 for r in rows]},
                        index=pd.DatetimeIndex([pd.Timestamp(str(r["date"])) for r in rows]))


def turnover(run) -> float:
    """Dollars traded a year, both sides, over mean equity."""
    rows = run.book.daily
    traded, eq = sum(float(r["traded"]) for r in rows), float(np.mean([float(r["end"]) for r in rows]))
    return traded / eq / (len(rows) / mtm.PERIODS)


def forecasts(data, log: list[dict], net: np.ndarray, i0: int, window: int) -> tuple[list[float], dict, dict]:
    """(realised, forecasts, counts) at every decision of riskshare's pre-registered comparison."""
    actual: list[float] = []
    out: dict[str, list[float]] = {"shrunk": [], "atr_sum": [], "past_60_days": [], "sample": []}
    left = {"no_holding": 0, "no_atr": 0, "no_20_sessions_after": 0, "short_history": 0}
    for row in log:
        syms = list(row["target"])
        seen = ot.realised(net, row["i"] - i0)
        atr = np.array([row["atr"][s] for s in syms])
        why = "no_holding" if not syms else "no_20_sessions_after" if seen is None else \
            "no_atr" if not np.isfinite(atr).all() else "short_history" if row["i"] - 1 < window else None
        if why:
            left[why] += 1
            continue
        px = np.array([row["px"][s] for s in syms])
        w = np.array([row["target"][s] for s in syms]) * px / row["equity"]
        closes = data.view(row["i"] - 1).close(max(window, 60) + 1)[:, [data.col(s) for s in syms]]
        r, _ = mo.book_returns(closes[-(window + 1):])
        x = r - r.mean(axis=0)
        actual.append(seen)
        out["shrunk"].append(float(np.sqrt(mo.YEAR * (w @ mo.ledoit_wolf(r)[0] @ w))))
        out["sample"].append(float(np.sqrt(mo.YEAR * (w @ (x.T @ x / len(x)) @ w))))
        out["atr_sum"].append(float((w * atr / px).sum() / ATR_TO_SD * np.sqrt(mo.YEAR)))
        out["past_60_days"].append(mo.book_vol(mo.book_returns(closes[-61:])[0], w, 60))
    return actual, out, left


def overlay_summary(log: list[dict]) -> dict:
    """How often and how much the size on top cut (dollars of the parent's book left out)."""
    rows = [r for r in log if r["parent"]]
    held = [sum(q * r["px"][s] for s, q in r["target"].items()) / sum(q * r["px"][s] for s, q in r["parent"].items())
            for r in rows]
    # a cut is what the rule asked for (a scale below 1, a stock above its share), not a rounding to whole shares
    cut = [bool(r.get("cut")) or r.get("scale", 1.0) < 1.0 for r in rows]
    fewer = [any(r["target"].get(s, 0) < q for s, q in r["parent"].items()) for r in rows]
    return {"decisions": len(log), "with_holdings": len(rows), "decisions_cut": int(sum(cut)),
            "cut_share": float(np.mean(cut)) if cut else 0.0,
            "decisions_fewer_shares": int(sum(fewer)), "fewer_shares_share": sum(fewer) / max(len(log), 1),
            "mean_kept": float(np.mean(held)) if held else None,
            "least_kept": float(np.min(held)) if held else None,
            "no_forecast": sum(1 for r in rows if r.get("forecast", 0) is None or r.get("shrinkage", 0) is None),
            "filled_cells_share": float(np.mean([r.get("filled", 0.0) for r in rows])) if rows else None}


def pct(x, digits: int = 2) -> str:
    return "n/a" if x is None else f"{x * 100:.{digits}f}%"


def span(x) -> str:
    return "n/a" if x is None else f"{pct(x[0])} to {pct(x[1])}"


def render(out: dict) -> str:
    t, a, j, c = out["paired"], out["paired_active"], out["judgement"], out["same_cut_without_timing"]
    s, act = out["overlay"], out["active"]
    note = f" (provisional: {out['provisional']})" if out["provisional"] else ""
    lines = [f"# {out['rule']} against {PARENT}", "",
             f"**{j['outcome'].capitalize()}**{note}. "
             "\"Not rejected\" means worth more work: it is not a pass and starts nothing.", "",
             f"Engine + SimBroker, cost model {COST_MODEL}, fill {out['source']['fill']}, {out['window'][0]} to "
             f"{out['window'][1]} ({out['sessions']} sessions), universe {out['universe']}. Code {out['code_sha']}, "
             f"pre-registration {out['prereg_sha256'][:12]}.", "",
             "| Rejection mark | Rejects |", "|---|---|",
             *[f"| {k.replace('_', ' ')} | {'yes' if v else 'no'} |" for k, v in j["marks"].items()], "",
             "| Rule against parent, 1x costs | Rule | Parent | Change | 90% interval |", "|---|---|---|---|---|",
             f"| Mean loss of the worst 5% of days | {pct(t['es_rule'])} | {pct(t['es_parent'])} | "
             f"{pct(t['es_change'], 1)} (relative) | {span(t['es_interval'])} |",
             f"| Maximum drawdown | {pct(t.get('dd_rule'))} | {pct(t.get('dd_parent'))} | {pct(t['dd_change'])} | "
             f"{span(t['dd_interval'])} |",
             f"| Active return a year | {pct(act['rule|1x'])} | {pct(act['parent|1x'])} | "
             f"{pct(a['active_change'])} | {span(a['active_interval'])} |",
             f"| Active return a year, 2x costs | {pct(act['rule|2x'])} | {pct(act['parent|2x'])} | "
             f"{pct(act['rule|2x'] - act['parent|2x'])} | |",
             f"| Turnover a year | {out['turnover']['rule']:.2f} | {out['turnover']['parent']:.2f} | x "
             f"{out['turnover']['ratio']:.2f} | |", "",
             f"Against the parent simply held at {c['share']:.0%} (the same average exposure, no timing): "
             f"worst-5% loss {pct(c['es_change'], 1)}, interval {span(c['es_interval'])}. "
             + ("The size on top is **no better than simply holding less**." if c["no_better"] else
                "The timing adds something beyond holding less."), "",
             f"The size on top cut at {s['decisions_cut']} of {s['with_holdings']} decisions ({s['cut_share']:.0%}); "
             f"it kept {pct(s['mean_kept'], 1)} of the parent's dollars on average, {pct(s['least_kept'], 1)} at the "
             "least."]
    if (f := out.get("forecast")) is not None:
        lines += ["", "| Forecast of the next 20 sessions' volatility | Mean error (points) | Mean signed error |",
                  "|---|---|---|",
                  *[f"| {k.replace('_', ' ')} | {f['error'][k] * 100:.2f} | {f['bias'][k] * 100:+.2f} |"
                    for k in f["error"]], "",
                  f"Improvement of the shrunk matrix over the ATR sum: {pct(f['improvement'], 1)}, interval "
                  f"{span(f['interval'])}, {f['decisions']} decisions (left out: {f['left_out']}). The ATR sum assumes "
                  "that every stock moves as one, so that mark is easy; the past 60 days are the harder one. "
                  + ("The matrix **adds nothing over the book's own past 60 days**." if f["error"] and
                     f["error"]["shrunk"] >= f["error"]["past_60_days"] else
                     "The matrix also beats the book's own past 60 days.")]
    lines += ["", "| Run | CAGR | Max drawdown | Sharpe | Average invested | Active return | Turnover | n_trials |",
              "|---|---|---|---|---|---|---|---|"]
    lines += [f"| {r['label'].replace('|', ', ')} | {r['cagr_pct']}% | {r['max_drawdown_pct']}% | {r['sharpe']} | "
              f"{pct(r['mean_exposure'], 0)} | {pct(act[r['label']])} | {r['turnover']:.2f} | "
              f"{r['n_trials']} |" for r in out["rows"]]
    lines += ["", "The two reference runs hold the parent's stocks and dollars, sized plainly. They are no candidates: "
              "nothing may be chosen from them.", "",
              "| Year | Rule | Parent | SPY at the rule's exposure |", "|---|---|---|---|"]
    lines += [f"| {y['year']} | {pct(y['rule'])} | {pct(y['parent'])} | {pct(y['benchmark'])} |"
              for y in out["by_year"]]
    lines += ["", *diag.table([(r["label"].replace("|", ", "), r["diagnostics"]) for r in out["rows"]]), "",
              g3.render_sleeve(out["gate_v3_sleeve"])]
    return "\n".join(lines) + "\n"


def by_year(rule: pd.Series, parent: pd.Series, bench: pd.Series) -> list[dict]:
    def year(x):
        return (1 + x).groupby(x.index.year).prod() - 1

    r, p, b = year(rule), year(parent), year(bench)
    return [{"year": int(y), "rule": float(r[y]), "parent": float(p[y]), "benchmark": float(b[y])} for y in r.index]


def main(argv: list[str] | None = None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--rule", required=True, choices=sorted(RULES))
    ap.add_argument("--data", default="data")
    ap.add_argument("--start", default="2016-01-04")
    ap.add_argument("--end", default="2024-12-31")
    ap.add_argument("--universe", default="pit", choices=("pit", "today"))
    ap.add_argument("--universe-file", default=str(ROOT / "config" / "universe_history.yaml"))
    ap.add_argument("--fixture", action="store_true")
    ap.add_argument("--control-runs", type=int, default=0, help="gate v3's S3 needs 2000 (default: none)")
    ap.add_argument("--out", default=None)
    ap.add_argument("--trials", default=None)
    holdout.add_argument(ap)
    a = ap.parse_args(argv)
    rule, (shape, neighbours, seed) = a.rule, RULES[a.rule]
    gate, data_dir = g3.GateV3.load(), Path(a.data)
    trials_mod.guard(rule)  # registered before any data is read
    parent_sha = trials_mod.guard(PARENT)
    trials_path = trials_mod.script_registry(a.trials, data_dir, fixture=a.fixture)
    holdout.enforce(script=__file__, end=a.end, rule=rule, opening=a.open_holdout, data=data_dir)
    pre = prereg_mod.load(rule)
    t0 = time.time()
    if a.fixture:
        market, info = dr.load_fixture(dr.FIXTURE)
        universe, store_root, first = "fixture", dr.FIXTURE, info["window"][0]
    else:
        market, info = dr.load_store(data_dir, Path(a.universe_file), a.universe, a.start, a.end)
        universe, store_root, first = a.universe, data_dir / "daily", str(gate.window[0].date())
    data = DailyData.from_market(market)
    i0, i1 = sessions_window(data, first, min(pd.Timestamp(a.end), gate.window[1]).date())
    price, volume, minutes = m1550.arrays(store_root, data, data_dir, end=str(data.dates[i1]))
    at_1550 = bool(minutes["symbols_with_minutes"])
    if at_1550:
        data = data.with_1550(price, volume)
    fill = "at_1550" if at_1550 else "close"
    print(f"{rule}: {data.dates[i0]} to {data.dates[i1]} ({i1 - i0 + 1} sessions), {len(data.stocks)} stocks, fills "
          f"{fill}, loaded in {time.time() - t0:.0f}s", flush=True)
    pol, base = load_profiles()[LEVEL], mom.VERSIONS[PARENT]
    runs: dict[str, tuple] = {}

    def one(label: str, size=None, cost: float = 1.0, n_trials: int = 0) -> None:
        t = time.time()
        name = PARENT if size is None or label.startswith("reference") else rule
        strategy = base.with_params(name=name)
        builder = None if size is None else mo.overlay(momentum_builder(strategy, pol, CAP), data, size)
        r = run_daily(strategy, data, pol, i0, i1, cost=cost, exposure_pct=CAP, builder=builder,
                      execution="at_1550" if at_1550 else "near_close", cost_model=COST_MODEL)
        x = series(r)
        row = {"label": label, "size": "" if size is None else repr(size), "cost": cost, "n_trials": n_trials,
               **dr.run_stats(r), "turnover": turnover(r), "mean_exposure": float(x["exposure"].mean()),
               "runtime_s": round(time.time() - t, 1)}
        runs[label] = (r, x, row, builder)
        print(f"  {label}: done, {row['fills']} fills, {row['runtime_s']}s", flush=True)

    one("parent|1x")
    one("parent|2x", cost=2.0)
    one("rule|1x", shape(), n_trials=1)
    one("rule|2x", shape(), cost=2.0)
    for n, kw in neighbours.items():
        one(f"neighbour|{n}", shape(**kw), n_trials=1)
    for how in REFERENCES:
        one(f"reference|{how}", mo.SameDollars(how))
    control = None
    if a.control_runs > 0:
        control = dr.control_for(runs["rule|1x"][0], market, PARENT, pol, a.control_runs, seed, 100_000.0,
                                 cost_model=COST_MODEL)

    idx = runs["rule|1x"][1].index
    spy_tr = data.spy_tr[i0:i1 + 1] if data.spy_tr is not None else None
    have_tr = spy_tr is not None and np.isfinite(np.asarray(spy_tr, dtype=float)).all()
    spy_c = data.sig_unfilled_c[:, data.spy]
    spy = pd.Series(np.asarray(spy_tr, dtype=float) if have_tr else spy_c[i0:i1 + 1] / spy_c[i0 - 1:i1] - 1, index=idx)

    def account(label, **kw):
        x = runs[label][1]
        return g3.Account(x["net"], spy, x["exposure"], x["costs"],
                          universe="point_in_time" if universe == "pit" else universe, **kw)

    run_at = datetime.now(UTC)
    code_sha = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                              cwd=ROOT).stdout.strip()
    tag = f"{rule}_{LEVEL}_{universe}_{run_at.strftime('%Y%m%dT%H%M%S')}"
    window, bills = [str(data.dates[i0]), str(data.dates[i1])], tbill_mod.find(data_dir)
    if trials_path is not None:  # before any mark is computed and any number is written
        for label, (_, _, row, _) in runs.items():
            mine = row["n_trials"] > 0 or label.startswith("rule")
            trials_mod.append_verified(trials_path, {
                "ts": run_at.isoformat(timespec="seconds"), "trial_id": f"{tag}_{label}",
                "strategy": rule if mine else PARENT, "variant": "engine_simbroker", "label": f"engine {label}",
                "level": LEVEL, "cost_model": COST_MODEL, "universe_mode": universe, "code_sha": code_sha,
                "prereg_sha256": pre.sha256 if mine else parent_sha, "gate_sha": gate.sha, "n_trials": row["n_trials"],
                "params": {"size": row["size"], "fill": fill, "cost_multiple": row["cost"], "exposure_pct": CAP},
                "window": window,
                "metrics": {"cagr_pct": row["cagr_pct"], "daily_sharpe_ann": row["sharpe"],
                            **({trials_mod.ACTIVE_SHARPE: g3.active_sharpe_ann(gate, rule, account(label), bills)}
                               if row["n_trials"] else {}),
                            "max_drawdown_pct": row["max_drawdown_pct"], "turnover": row["turnover"]}})
        print(f"  {len(runs)} rows in {trials_path}", flush=True)

    # -- the pre-registered paired tests
    act = {k: g3.active_return(gate, "selection", account(k), bills) for k in runs}
    active = {k: float(x["active"].mean() * mtm.PERIODS) for k, x in act.items()}
    net, par = act["rule|1x"]["net"], act["parent|1x"]["net"]
    rows = g3.bootstrap_paths(gate, net.size)
    tail = ot.paired_tail(net, par, rows)
    paired_active = ot.paired_active(act["rule|1x"]["active"], act["parent|1x"]["active"], rows)
    share = runs["rule|1x"][2]["mean_exposure"] / max(runs["parent|1x"][2]["mean_exposure"], 1e-12)
    flat = ot.paired_tail(net, par * share, rows)
    ends = flat["es_interval"]
    flat = {"share": share, "es_change": flat["es_change"], "es_interval": ends,
            "no_better": ends is None or not ends[1] < 0}
    mine, ref = runs["rule|1x"][2]["turnover"], runs["parent|1x"][2]["turnover"]
    turn = {"rule": mine, "parent": ref, "ratio": mine / ref if ref > 0 else float("nan")}
    log = runs["rule|1x"][3].log
    cuts, forecast = overlay_summary(log), None
    if rule == "trend_momentum_riskshare":
        actual, guess, left = forecasts(data, log, net.to_numpy(), i0, shape().window)
        forecast = {**ot.forecast_test(actual, guess), "left_out": left}
        judgement = ot.riskshare_marks(forecast, turn["ratio"], cuts["fewer_shares_share"])
    else:
        judgement = ot.volcap_marks(tail, paired_active, flat)

    source = {"engine": "simbroker", "cost_model": COST_MODEL, "data_repairs": universe == "pit",
              "benchmark": "spy_total_return" if have_tr else "spy_price_only", "fill": fill,
              "run_at": run_at.isoformat(timespec="seconds")}
    registry = trials_mod.load(trials_file=trials_path) if trials_path is not None else None
    sleeve = g3.evaluate_sleeve(gate, rule=rule, account=account("rule|1x", control=control),
                                neighbours={k.split("|")[1]: account(k) for k in runs if k.startswith("neighbour|")},
                                prereg=pre, source=source, registry=registry, first_run_at=run_at, tbill=bills,
                                as_of=run_at)
    why = [w for w in ("" if at_1550 else "no 15:50 prices, filled at the closing print",
                       "" if universe == "pit" else f"universe {universe}") if w]
    out = {"run_at": source["run_at"], "code_sha": code_sha, "rule": rule, "prereg_sha256": pre.sha256,
           "gate_sha": gate.sha, "holdout": holdout.stamp(None), "data_snapshot": snapshot.store_snapshot(data_dir),
           "universe": universe, "data": info, "window": window, "sessions": int(net.size), "minutes": minutes,
           "source": source, "control_runs": a.control_runs, "control": control, "judgement": judgement,
           "provisional": "; ".join(why), "paired": tail, "paired_active": paired_active, "active": active,
           "same_cut_without_timing": flat, "turnover": turn, "overlay": cuts, "forecast": forecast,
           "by_year": by_year(net, par, act["rule|1x"]["benchmark"]), "rows": [x[2] for x in runs.values()],
           "gate_v3_sleeve": sleeve, "runtime_s": round(time.time() - t0, 1)}
    out_dir = Path(a.out or data_dir / "reports")
    (out_dir / tag).mkdir(parents=True, exist_ok=True)
    for label, (r, _, _, b) in runs.items():
        pd.DataFrame(r.book.daily).to_csv(out_dir / tag / f"daily_{label.replace('|', '_')}.csv", index=False)
        if b is not None:
            keep = [{k: v for k, v in x.items() if k not in ("parent", "target", "px", "atr")} for x in b.log]
            pd.DataFrame(keep).to_csv(out_dir / tag / f"decisions_{label.replace('|', '_')}.csv", index=False)
    (out_dir / f"{tag}.json").write_text(json.dumps(out, indent=1, default=str))
    (out_dir / f"{tag}.md").write_text(render(out))
    print(f"{rule}: {judgement['outcome']}; sleeve {sleeve['verdict']}; {out['runtime_s']}s; report "
          f"{out_dir / tag}.md", flush=True)
    out["file"] = str(out_dir / f"{tag}.json")
    return out


if __name__ == "__main__":
    np.seterr(all="ignore")
    main()
