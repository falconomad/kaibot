"""Describe the two momentum rules already on record (`trend_momentum`, `mom_12_1_band`): how fast their signals
fade, how alike they are, and how they did in different markets. DESCRIPTION, NEVER SELECTION.

    python scripts/momentum_description.py --data data --end 2024-12-31 --trials T --out O
    python scripts/momentum_description.py --fixture --data /tmp/d --trials ''            # CI, seconds

No setting is tried: both rules run as registered, so the run counts zero trials. It still writes one registry row
for each rule (n_trials 0, `variant: description`) before the report, so that the look itself is on record. It gives
no p-value, no verdict and no ranking of the rules. A horizon, a regime filter or a rule chosen from these tables
would be a new hypothesis found in this data: it needs its own pre-registration, and that must say it was seen here
first.

What it prints, on the research window (2017-05-01 to 2024-12-31), at the first session of each month:

1. decay: the rank correlation of each rule's score with the next 5, 10, 21, 42 and 63 sessions' return (the same
   months for every horizon, no costs);
2. likeness: the rank correlation between the two scores and how much of their top fifth is the same stocks;
3. regimes: both signals' 21-session numbers, and the daily active return of both rules' accounts, split by SPY's
   volatility, by SPY against its 200-session average, and by how many stocks are above theirs.

The accounts are the engine's (`engine.daily.run_daily`, SimBroker, cost model v2, fills at the closing print),
$100,000, Balanced: a reading beside the recorded runs, not a new result of either rule. `--control-runs` is accepted
for the runner's sake and ignored: a description has no control.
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
from kaibot.engine.daily import DailyData, daily_returns, run_daily, sessions_window  # noqa: E402
from kaibot.evaluation import describe as ds  # noqa: E402
from kaibot.evaluation import gate_v3 as g3  # noqa: E402
from kaibot.evaluation import holdout, snapshot  # noqa: E402
from kaibot.evaluation import screen as sc  # noqa: E402
from kaibot.evaluation import trials as trials_mod  # noqa: E402
from kaibot.risk.profiles import load_profiles  # noqa: E402
from kaibot.strategies import momentum as mom  # noqa: E402

RULES = ("trend_momentum", "mom_12_1_band")
LEVEL = "balanced"
LABEL = "DESCRIPTION ONLY, NEVER SELECTION: nothing here is a test, a verdict or a reason to change a rule"


def monthly_rows(data: DailyData, i0: int, i1: int, horizon: int) -> np.ndarray:
    m = data.dates.astype("datetime64[M]")
    return np.array([k for k in range(max(i0, 1), i1 - horizon + 1) if m[k] != m[k - 1]], dtype=int)


def scores_of(rule: str, data: DailyData, rows: np.ndarray) -> np.ndarray:
    """The rule's own score at each decision row, from the strategy's own code; NaN outside its filter."""
    out = np.full((len(rows), len(data.symbols)), np.nan)
    for i, k in enumerate(rows):
        if k + 1 >= mom.VERSIONS[rule].warmup:
            score, ok, _ = mom.VERSIONS[rule].signals(data.view(int(k)))
            out[i] = np.where(ok, score, np.nan)
    return out


def account(rule: str, data: DailyData, i0: int, i1: int, gate: g3.GateV3) -> tuple[dict, pd.Series, pd.Series]:
    """(statistics, daily returns, daily active returns) of the rule as registered."""
    run = run_daily(mom.VERSIONS[rule], data, load_profiles()[LEVEL], i0, i1, cost_model="v2")
    idx = pd.DatetimeIndex([pd.Timestamp(str(r["date"])) for r in run.book.daily])
    net = pd.Series(daily_returns(run.book), index=idx)
    c = data.sig_unfilled_c[:, data.spy]
    spy = data.spy_tr[i0:i1 + 1] if data.spy_tr is not None else None
    if spy is None or not np.isfinite(np.asarray(spy, dtype=float)).all():
        spy = c[i0:i1 + 1] / c[i0 - 1:i1] - 1
    acc = g3.Account(net, pd.Series(np.asarray(spy, dtype=float), index=idx),
                     pd.Series([float(r["exposure"]) for r in run.book.daily], index=idx))
    return dr.run_stats(run), net, g3.active_return(gate, "selection", acc)["active"]


def num(x, digits: int = 3) -> str:
    return "-" if x is None or not np.isfinite(x) else f"{x:.{digits}f}"


def pm(v: dict, digits: int = 3, scale: float = 1.0) -> str:
    if v["mean"] is None:
        return "-"
    return f"{num(v['mean'] * scale, digits)} ({'-' if v['se'] is None else num(v['se'] * scale, digits)})"


def render(rep: dict) -> str:
    hs = [str(h) for h in ds.HORIZONS]
    like, line = rep["likeness"], rep["volatility_line"]
    out = ["# The two momentum rules on record: a description", "", f"**{rep['label']}.** Window {rep['window'][0]} to "
           f"{rep['window'][1]}, {rep['decisions']} monthly decisions, code {rep['code_sha']}. Standard errors in "
           "brackets; a gap of less than two of them is noise, and with this many cells some larger gaps are too.", "",
           "## How fast the signals fade", "",
           "Mean rank correlation of the score with the return after it, by number of sessions, before costs.", "",
           "| Rule | " + " | ".join(hs) + " |", "|---" * (len(hs) + 1) + "|"]
    for r in RULES:
        out.append(f"| `{r}` | " + " | ".join(pm(rep["decay"][r][int(h)]) for h in hs) + " |")
        out.append("| ... top fifth over all, % | " + " | ".join(
            num(None if (x := rep["decay"][r][int(h)]["top_fifth_over_all"]) is None else 100 * x, 2) for h in hs)
            + " |")
    out += ["", "## How alike they are", "",
            f"Rank correlation between the two scores: mean {num(like['mean'], 2)}, from {num(like['lowest'], 2)} to "
            f"{num(like['highest'], 2)}. They share {num(100 * (like['top_fifth_shared'] or 0), 0)}% of their top "
            "fifth.",
            "", "| Year | " + " | ".join(like["by_year"]) + " |", "|---" * (len(like["by_year"]) + 1) + "|",
            "| Correlation | " + " | ".join(num(x, 2) for x in like["by_year"].values()) + " |", "",
            "## In which markets", "",
            "Labels are read at the decision's close, and for a session at the close before it. High volatility: "
            f"SPY's 63-session volatility above {100 * line:.1f}% a year, the median of this window (a line drawn with "
            "hindsight). Wide: at least half the stocks are above "
            "their 200-session average. Active return: the account's return above the same amount of SPY, % a year.",
            "", "| Market | Months | " + " | ".join(f"`{r}` rank correlation, 21 sessions" for r in RULES)
            + " | Sessions | " + " | ".join(f"`{r}` active return" for r in RULES) + " |", "|---" * 7 + "|"]
    for a, b in zip(rep["regimes_monthly"], rep["regimes_daily"], strict=True):
        out.append(f"| {a['regime']}: {a['side']} | {a['observations']} | " + " | ".join(pm(a[r]) for r in RULES)
                   + f" | {b['observations']} | " + " | ".join(pm(b[r], 1, 25200) for r in RULES) + " |")
    out += ["", "## The accounts by year", "",
            "Return, and in brackets the sum of the daily returns above the same amount of SPY, in %.", ""]
    years = list(rep["accounts"][RULES[0]]["by_year"])
    out += ["| Rule | " + " | ".join(years) + " |", "|---" * (len(years) + 1) + "|"]
    for r in RULES:
        got = rep["accounts"][r]["by_year"]
        out.append(f"| `{r}` | " + " | ".join(f"{100 * got[y]['return']:.1f} ({100 * got[y]['active']:+.1f})"
                                              for y in years) + " |")
    return "\n".join([*out, ""])


def main(argv: list[str] | None = None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--data", default="data")
    ap.add_argument("--start", default="2016-01-04")
    ap.add_argument("--end", default="2024-12-31")
    ap.add_argument("--universe-file", default=str(ROOT / "config" / "universe_history.yaml"))
    ap.add_argument("--fixture", action="store_true")
    ap.add_argument("--control-runs", type=int, default=0, help="ignored: a description has no control")
    ap.add_argument("--out", default=None)
    ap.add_argument("--trials", default=None)
    holdout.add_argument(ap)
    a = ap.parse_args(argv)
    t0, data_dir, gate = time.time(), Path(a.data), g3.GateV3.load()
    shas = {r: trials_mod.guard(r) for r in RULES}
    trials_path = trials_mod.script_registry(a.trials, data_dir, fixture=a.fixture)
    holdout.enforce(script=__file__, end=a.end, rule="momentum_description", opening=a.open_holdout, data=data_dir)
    if a.fixture:
        market, info = dr.load_fixture(dr.FIXTURE)
        w0, min_stocks = info["window"][0], 10
    else:
        market, info = dr.load_store(data_dir, Path(a.universe_file), "pit", a.start, a.end)
        w0, min_stocks = str(gate.window[0].date()), 30
    data = DailyData.from_market(market)
    i0, i1 = sessions_window(data, w0, min(pd.Timestamp(a.end), gate.window[1]).date())
    window = [str(data.dates[i0]), str(data.dates[i1])]
    print(f"  loaded, {time.time() - t0:.0f} s", flush=True)
    run_at = datetime.now(UTC)
    code_sha = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                              cwd=ROOT).stdout.strip()
    tag = f"momentum_description_{run_at.strftime('%Y%m%dT%H%M%S')}"
    if trials_path is not None:
        for r in RULES:  # before anything is computed: the look is on record even if the run stops
            trials_mod.append_verified(trials_path, {
                "ts": run_at.isoformat(timespec="seconds"), "trial_id": f"{tag}_{r}", "strategy": r,
                "variant": "description", "label": LABEL, "code_sha": code_sha, "prereg_sha256": shas[r],
                "n_trials": 0, "window": window, "metrics": {}})

    rows = monthly_rows(data, i0, i1, max(ds.HORIZONS))
    score = {r: scores_of(r, data, rows) for r in RULES}

    def forward(h: int) -> np.ndarray:
        return sc.forward_excess(data.sig_c, data.sig_c[:, data.spy], rows, h, terminal=data.terminal)

    decayed = {r: ds.decay(score[r], forward, min_stocks=min_stocks) for r in RULES}
    like = ds.likeness(*(score[r] for r in RULES), [str(data.dates[k])[:4] for k in rows], min_stocks=min_stocks)
    lab = ds.regimes(data.sig_c, data.ok, data.spy, i0, i1)
    line = lab.pop("volatility_line")
    f21 = forward(21)
    monthly = ds.by_regime({k: v[rows] for k, v in lab.items()},
                           {r: sc.rank_ics(score[r], f21, charge=0.0, min_stocks=min_stocks) for r in RULES})
    print(f"  signals described, {time.time() - t0:.0f} s", flush=True)
    accounts, active = {}, {}
    for r in RULES:
        stats, net, act = account(r, data, i0, i1, gate)
        stats.pop("mark_1_gate_v2", None)  # a gate's mark has no place in a description
        active[r] = act.to_numpy(dtype=float)
        accounts[r] = {**stats, "by_year": {str(y): {"return": float((1 + g).prod() - 1),
                                                     "active": float(act[act.index.year == y].sum())}
                                            for y, g in net.groupby(net.index.year)}}
        print(f"  {r}: account replayed, {time.time() - t0:.0f} s", flush=True)
    before = slice(i0 - 1, i1)  # the close before each session
    daily = ds.by_regime({k: v[before] for k, v in lab.items()}, active)
    rep = {"label": LABEL, "judged": False, "n_trials": 0, "run_at": run_at.isoformat(timespec="seconds"),
           "code_sha": code_sha, "window": window, "decisions": int(len(rows)), "data": info,
           "holdout": holdout.stamp(None), "data_snapshot": snapshot.store_snapshot(data_dir), "decay": decayed,
           "likeness": like, "volatility_line": line, "regimes_monthly": monthly, "regimes_daily": daily,
           "accounts": accounts, "runtime_s": round(time.time() - t0, 1)}
    out = Path(a.out or data_dir / "reports")
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{tag}.json").write_text(json.dumps(rep, indent=1, default=str))
    (out / f"{tag}.md").write_text(render(rep))
    print(f"{LABEL}\nreport {out / tag}.md ({rep['runtime_s']} s)")
    rep["file"] = str(out / f"{tag}.json")
    return rep


if __name__ == "__main__":
    main()
