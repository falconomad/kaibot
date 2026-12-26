"""`low_beta_sleeve` through the ENGINE with SimBroker (docs/prereg/low_beta_sleeve.md, frozen). Research only.

    python scripts/low_beta_sleeve.py --data data --end 2024-12-31                                     # the real run
    python scripts/low_beta_sleeve.py --fixture --out /tmp/b --trials '' --control-runs 20             # seconds

The primary metric is the correlation of the rule's active returns with `trend_momentum`'s on the same data, costs and
fill. Rejected when it is above 0.3 or when S1 fails. Gate v3's sleeve test is printed beside it.

Trials: n_trials 1 for the rule and each neighbour (six configurations), 0 for the cost and reference runs. Every row is
logged before anything is judged.
"""

from __future__ import annotations

import argparse
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from kaibot.engine import daily_report as dr  # noqa: E402
from kaibot.engine.daily import momentum_builder  # noqa: E402
from kaibot.evaluation import gate_v3 as g3  # noqa: E402
from kaibot.evaluation import holdout, snapshot  # noqa: E402
from kaibot.evaluation import prereg as prereg_mod  # noqa: E402
from kaibot.evaluation import sleeve_run as sr  # noqa: E402
from kaibot.evaluation import tbill as tbill_mod  # noqa: E402
from kaibot.evaluation import trials as trials_mod  # noqa: E402
from kaibot.strategies.low_beta import LowBetaSleeve  # noqa: E402
from kaibot.strategies.momentum import VERSIONS  # noqa: E402

RULE, REFERENCE = "low_beta_sleeve", "trend_momentum"
COSTS = (1.0, 2.0, 3.0, 0.0)
CORRELATION_MAX = 0.3  # the pre-registration's own mark
CONTROL_RUNS, CONTROL_SEED = 2000, 8


def without(y: np.ndarray, x: np.ndarray) -> np.ndarray:
    """What is left of `y` once a straight line in `x` is taken out."""
    d = x - x.mean()
    return y - y.mean() - d * float(d @ y) / float(d @ d)


def correlation(gate: g3.GateV3, mine: dict, other: dict) -> dict:
    """The primary metric on the two runs' common sessions, its 90% interval (the gate's paired bootstrap) and, for
    information, the same once SPY is taken out of both. `mine`, `other`: `gate_v3.active_return`."""
    a, b = mine["active"].align(other["active"], join="inner")
    x, y, spy = a.to_numpy(), b.to_numpy(), mine["spy"].reindex(a.index).to_numpy()
    r = float(np.corrcoef(x, y)[0, 1])
    rows = g3.bootstrap_paths(gate, len(x))
    p, q = x[rows], y[rows]
    p, q = p - p.mean(axis=1, keepdims=True), q - q.mean(axis=1, keepdims=True)
    boot = (p * q).sum(axis=1) / np.sqrt((p * p).sum(axis=1) * (q * q).sum(axis=1))
    return {"correlation": r, "interval_90": [float(v) for v in np.quantile(boot, [0.05, 0.95])], "sessions": len(x),
            "without_spy": float(np.corrcoef(without(x, spy), without(y, spy))[0, 1]), "max": CORRELATION_MAX,
            "met": bool(r <= CORRELATION_MAX)}


def main(argv: list[str] | None = None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--data", default="data")
    ap.add_argument("--start", default="2016-01-04", help="first session loaded (the warm-up)")
    ap.add_argument("--end", default="2024-12-31")
    ap.add_argument("--universe-file", default=str(ROOT / "config" / "universe_history.yaml"))
    ap.add_argument("--fixture", action="store_true", help="the committed made-up prices (tests)")
    ap.add_argument("--control-runs", type=int, default=CONTROL_RUNS)
    ap.add_argument("--out", default=None, help="report directory (default <data>/reports)")
    ap.add_argument("--trials", default=None, help="trial registry (default <data>/trials.jsonl; '' = none, fixture)")
    holdout.add_argument(ap)
    a = ap.parse_args(argv)
    data_dir = Path(a.data)
    trials_mod.guard(RULE)  # registered before any data is read
    trials_mod.guard(REFERENCE)
    trials_path = trials_mod.script_registry(a.trials, data_dir, fixture=a.fixture)
    holdout.enforce(script=__file__, end=a.end, rule=RULE, opening=a.open_holdout, data=data_dir)
    pre = prereg_mod.load(RULE)
    t0 = time.time()
    s = sr.load(data_dir, Path(a.universe_file), fixture=a.fixture, start=a.start, end=a.end)
    print(f"{RULE}: {s.window[0]} to {s.window[1]}, universe {s.universe}, fill {s.source['fill']}", flush=True)

    def play(label: str, rule: LowBetaSleeve, **kw):
        return sr.play(s, label, rule, builder=rule.builder(momentum_builder(rule, s.pol, 100.0)), **kw)

    rule = LowBetaSleeve()
    for c in COSTS:
        play(f"rule|{c:g}x", rule, cost=c, n_trials=int(c == 1.0))
    for n in rule.neighbours():
        play(f"neighbour|{n.name.split('~')[1]}", n, n_trials=1)
    sr.play(s, f"reference|{REFERENCE}", VERSIONS[REFERENCE])
    run_at = datetime.now(UTC)
    tag = f"{RULE}_{sr.LEVEL}_{s.universe}_{run_at.strftime('%Y%m%dT%H%M%S')}"
    bills = tbill_mod.find(data_dir)
    if trials_path is not None:
        sr.log_trials(s, trials_path, tag, run_at, lambda label: REFERENCE if label.startswith("reference") else RULE,
                      bills)
    control = None
    if a.control_runs > 0:
        def tick(n: int) -> None:
            if n % 100 == 0:
                print(f"  random control: {n} of {a.control_runs}, {time.time() - t0:.0f}s", flush=True)

        control = dr.control_for(s.runs["rule|1x"][0], s.market, REFERENCE, s.pol, a.control_runs, CONTROL_SEED,
                                 sr.EQUITY0, tick)
    corr = correlation(s.gate, sr.active(s, "rule|1x"), sr.active(s, f"reference|{REFERENCE}"))
    source = {**s.source, "run_at": run_at.isoformat(timespec="seconds")}
    rep = g3.evaluate_sleeve(s.gate, rule=RULE, account=sr.account(s, "rule|1x", control=control),
                             neighbours={k.split("|")[1]: sr.account(s, k) for k in s.runs if k.startswith("neigh")},
                             prereg=pre, source=source, tbill=bills, first_run_at=run_at, as_of=run_at,
                             registry=trials_mod.load(trials_file=trials_path) if trials_path is not None else None)
    s1 = bool(rep["marks"]["s1"]["met"])
    why = [w for w, bad in ((f"its active returns move with {REFERENCE}'s (above {CORRELATION_MAX})", not corr["met"]),
                            ("S1 fails: no return above SPY at its own exposure", not s1)) if bad]
    years = sr.by_year(s, "rule|1x")
    out = {"run_at": source["run_at"], "code_sha": sr.code_sha(), "rule": RULE, "prereg_sha256": pre.sha256,
           "gate_sha": s.gate.sha, "holdout": holdout.stamp(None), "data_snapshot": snapshot.store_snapshot(data_dir),
           "universe": s.universe, "data": s.info, "window": s.window, "minutes": s.minutes, "source": source,
           "primary": corr, "rejected": bool(why), "rejected_because": why, "gate_v3_sleeve": rep, "by_year": years,
           "rows": [r for _, r in s.runs.values()], "control_runs": a.control_runs, "control": control,
           "runtime_s": round(time.time() - t0, 1)}
    lo, hi = corr["interval_90"]
    head = "Rejected: " + "; ".join(why) if why else "Not rejected by its own two rules"
    text = (f"# {RULE}\n\n**{head}.** Gate v3: {rep['verdict_text']}.\n\nCorrelation of active returns with "
            f"`{REFERENCE}`: **{corr['correlation']:.3f}** (90% interval {lo:.3f} to {hi:.3f}; "
            f"at most {CORRELATION_MAX}). With SPY taken out of both, for information: {corr['without_spy']:.3f}.\n\n"
            f"{g3.render_sleeve(rep)}\n{sr.tables(s, years)}")
    out["file"] = sr.write(s, Path(a.out or data_dir / "reports"), tag, out, text)
    return out


if __name__ == "__main__":
    main()
