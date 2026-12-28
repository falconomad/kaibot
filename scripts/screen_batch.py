"""One batch of the tier-one screen (M11 ticket 2.11, issue #462; docs/research/tier_one_screen/design.md). Research
only: never a go/no-go number; a survivor earns a pre-registration and an engine run.

    python scripts/screen_batch.py --batch docs/research/tier_one_screen/batches/<id>.yaml --data data   # the Mac
    python scripts/screen_batch.py --batch <file> --fixture --data /tmp/s --trials ''                    # CI

The batch file (committed BEFORE the run; the run refuses an uncommitted or edited one) names its id, its date, its
family in config/gate_v3.yaml and its candidates (a name, a signal of `evaluation.screen.SIGNALS` and its
parameters). The run reads the point-in-time daily store on the research window only (`holdout.enforce`), takes
the batch's level q_b from the committed budget ledger (docs/research/tier_one_screen/budget.md), computes each
candidate's monthly rank IC, its Newey-West t and p, and runs Benjamini-Hochberg at q_b. It writes one trial row
per candidate (n_trials 1, `variant: screen`; not counted in S4), then the report (JSON and MD), and prints the
ledger line that the pull request recording the batch appends.

A batch may name its pre-registration (`prereg:`, a file of docs/prereg/addenda/, committed before the run). A
candidate may use a signal of `evaluation.screen_signals` (sectors, SEC company facts from `<data>/fundamentals`). Two
optional fields only make a candidate harder to keep:

- `paired: true`: it must also beat its comparison score (12-1 momentum on the same stocks). Its p is the larger of
  its own and that of the monthly difference;
- `min_coverage: 0.70`: below that share of rankable stocks its p is 1 and its rank ICs are not computed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from kaibot.data.fundamentals import Fundamentals  # noqa: E402
from kaibot.engine import daily_report as dr  # noqa: E402
from kaibot.engine.daily import DailyData, sessions_window  # noqa: E402
from kaibot.evaluation import gate_v3 as g3  # noqa: E402
from kaibot.evaluation import holdout, snapshot  # noqa: E402
from kaibot.evaluation import prereg as prereg_mod  # noqa: E402
from kaibot.evaluation import screen as sc  # noqa: E402
from kaibot.evaluation import screen_signals as ss  # noqa: E402
from kaibot.evaluation import trials as trials_mod  # noqa: E402
from kaibot.ingest import sp500_pit  # noqa: E402
from kaibot.replay import multiday_core as mc  # noqa: E402


def load_batch(path: Path, gate: g3.GateV3) -> dict:
    b = yaml.safe_load(path.read_text()) or {}
    for k in ("id", "date", "family", "candidates"):
        if k not in b:
            raise SystemExit(f"{path}: the batch file needs `{k}`")
    if b["family"] not in gate.families:
        raise SystemExit(f"{path}: family {b['family']!r} is not in config/gate_v3.yaml (add it first)")
    names = [c["name"] for c in b["candidates"]]
    if len(set(names)) != len(names) or any(gate.family_of(n) or gate.book(n) for n in names):
        raise SystemExit(f"{path}: candidate names must be unique and must not be a rule's or a book's name")
    for c in b["candidates"]:
        if c.get("signal") not in {*sc.SIGNALS, *ss.SIGNALS}:
            raise SystemExit(f"{path}: {c['name']}: unknown signal {c.get('signal')!r}")
        if (c.get("paired") or c.get("min_coverage") is not None) and c["signal"] != "quality_momentum":
            raise SystemExit(f"{path}: {c['name']}: {c['signal']} has no comparison and no coverage to judge")
    return b


def prereg_sha(batch: dict, committed: bool) -> str | None:
    """The hash of the batch's committed pre-registration; None for a batch that names none."""
    if not batch.get("prereg"):
        return None
    if not committed:  # tests only
        return hashlib.sha256((ROOT / "docs" / "prereg" / "addenda" / f"{batch['prereg']}.md").read_bytes()).hexdigest()
    try:
        return prereg_mod.require_addendum(str(batch["prereg"]))
    except prereg_mod.PreregError as e:
        raise SystemExit(f"screen: {e}") from None


def panel_of(data: DailyData, rows: np.ndarray, data_dir: Path, universe_file: Path, facts: bool,
             fixture: bool) -> ss.Panel:
    """Closes, filter, today's sector labels and, when a candidate asks, gross profit / assets on each decision day."""
    symbols, last = data.symbols, date.fromisoformat(str(data.dates[-1]))
    if fixture:
        company, extra = {s: s for s in symbols}, {}
        labels = data.sector
    else:
        ms = sp500_pit.Membership.load(universe=universe_file, store=data_dir / "daily")
        bars = sp500_pit.store_last_bar(data_dir / "daily")
        company = {symbols[j]: ms.company_of_store_key(symbols[j], bars(symbols[j])) or symbols[j]
                   for j in data.stocks}
        extra, labels = sp500_pit.read_sectors(), mc.universe_sectors(yaml.safe_load(universe_file.read_text()))
    gpa = None
    if facts:
        store = Fundamentals(data_dir / "fundamentals")
        if not fixture and (store.facts.empty or store.ciks.empty):
            raise SystemExit(f"screen: no SEC company facts in {data_dir / 'fundamentals'}: nothing was run")
        # only what this signal reads: the store holds about a million rows
        store._facts = store.facts[store.facts["metric"].isin(["gross_profit", "total_assets"])]
        days = [date.fromisoformat(str(data.dates[k])) for k in rows]
        gpa = ss.gross_profitability(store, [company.get(s) for s in symbols], days)
    print(f"  data to {last}: {len(data.stocks)} stocks, {len(rows)} decision days", flush=True)
    return ss.Panel(data.sig_c, data.ok, data.spy,
                    ss.sector_labels(symbols, data.stocks, labels, company, extra), gpa)


def judge(cand: dict, scored: ss.Scored, fwd: np.ndarray, st: dict, months: list[str]) -> dict:
    """The statistic of one candidate, and its p for the batch (module docstring)."""
    kw = {"top_fraction": float(st["top_fraction"]), "charge": 2 * float(st["charge_bp_a_side"]) / 1e4,
          "min_stocks": int(st["min_stocks"])}
    periods, extra = int(st["periods_per_year"]), {"counts": scored.counts, "coverage": scored.coverage}
    need = cand.get("min_coverage")
    if need is not None and not (scored.coverage is not None and scored.coverage >= float(need)):
        return {"months": 0, "mean_ic": None, "t": None, "p": 1.0, **extra,
                "why": f"coverage {100 * (scored.coverage or 0):.0f}% is under {100 * float(need):.0f}%: rejected, "
                       "rank ICs not computed"}
    ics = sc.rank_ics(scored.score, fwd, **kw)
    out = {**sc.statistic(ics, periods), **extra, "by_year": by_year(ics, months)}
    if cand.get("paired"):
        base = sc.rank_ics(scored.against, fwd, **kw)
        gain = sc.statistic(ics - base, periods)
        out.update({"own_p": out["p"], "gain": gain, "comparison": sc.statistic(base, periods),
                    "gain_by_year": by_year(ics - base, months), "p": max(out["p"], gain["p"])})
    return out


def facts_sha(data_dir: Path) -> str:
    """One hash over the company-facts files the run read."""
    root = data_dir / "fundamentals"
    files = [(p.relative_to(root).as_posix(), p) for p in root.rglob("*.parquet")]
    return hashlib.sha256("\n".join(snapshot.manifest(files)).encode()).hexdigest()


def by_year(ics: np.ndarray, months: list[str]) -> dict[str, float]:
    s = pd.Series(ics, index=[m[:4] for m in months]).dropna()
    return {str(y): float(v) for y, v in s.groupby(level=0).mean().items()}


def render(rep: dict) -> str:
    def n(x, d=3):
        return "-" if x is None or not np.isfinite(x) else f"{x:.{d}f}"

    out = [f"# Screen batch {rep['batch']}", "", f"Window {rep['window'][0]} to {rep['window'][1]}, {rep['decisions']} "
           f"monthly decisions, level {rep['level']:.4f} (Benjamini-Hochberg over {len(rep['candidates'])}). Code "
           f"{rep['code_sha']}. Rank IC: correlation of the score with the next 21 sessions' return over SPY, after "
           "the entry charge. No number here is a verdict on a rule.", "",
           "| Candidate | Mean rank IC | t | p for the batch | Adjusted p | Coverage | Result |",
           "|---|---|---|---|---|---|---|"]
    for k, v in rep["candidates"].items():
        cov = "-" if v.get("coverage") is None else f"{100 * v['coverage']:.0f}%"
        out.append(f"| `{k}` | {n(v['mean_ic'])} | {n(v['t'], 2)} | {n(v['p'])} | {n(v['adjusted'])} | {cov} | "
                   f"{'survives' if v['survives'] else 'rejected'} |")
    for k, v in rep["candidates"].items():
        out += ["", f"## `{k}`", ""]
        if v.get("why"):
            out.append(f"{v['why']}.")
        if v.get("gain"):
            g = v["gain"]
            out.append(f"Against 12-1 momentum on the same stocks: gain {n(g['mean_ic'])} (t {n(g['t'], 2)}, p "
                       f"{n(g['p'])}); momentum alone {n(v['comparison']['mean_ic'])}.")
        if v.get("counts"):
            out.append("Counts over all decisions: " + ", ".join(
                f"{a} {b}" for a, b in v["counts"].items() if not isinstance(b, list)) + ".")
        if v.get("by_year"):
            ys = list(v["by_year"])
            out += ["", "| Mean rank IC | " + " | ".join(ys) + " |", "|---" * (len(ys) + 1) + "|",
                    f"| score | {' | '.join(n(v['by_year'][y]) for y in ys)} |"]
            if v.get("gain_by_year"):
                out.append(f"| gain | {' | '.join(n(v['gain_by_year'].get(y, np.nan)) for y in ys)} |")
    return "\n".join([*out, "", "Ledger line to append (docs/research/tier_one_screen/budget.md):", "",
                      rep["ledger_line"], ""])


def counted_proposals(batch: dict, trials_path: Path | None) -> set[str]:
    """The proposal ids the batch names, each checked against the trial registry: a candidate may log 0 trials only
    for a proposal whose own row (`variant: proposal`, n_trials at least 1, #575's `propose.py`) is already in the
    registry. A proposal id the registry does not hold is refused: else any batch could skip its count by naming one."""
    named = [str(c["proposal_id"]).strip() for c in batch["candidates"] if c.get("proposal_id") is not None]
    if not named:
        return set()
    if any(not n for n in named) or len(set(named)) != len(named):
        raise SystemExit("screen: a proposal_id must be non-empty and named by one candidate only")
    rows, _ = trials_mod.read_jsonl(trials_path)
    counted = {str(r.get("proposal_id")) for r in rows
               if r.get("variant") == "proposal" and trials_mod.configurations_of(r) >= 1}
    screened = {str(r.get("proposal_id")) for r in rows if r.get("variant") == "screen" and r.get("proposal_id")}
    missing = sorted(set(named) - counted)
    if missing:
        raise SystemExit(f"screen: proposal_id {', '.join(missing)} has no counted proposal row in the trial registry "
                         f"({trials_path or 'none given'}): log it with scripts/propose.py first")
    return set(named) - screened  # a proposal screened before counts again in a later batch


def decision_rows(data: DailyData, i0: int, i1: int, horizon: int) -> np.ndarray:
    d = pd.DatetimeIndex(data.dates.astype("datetime64[ns]"))
    rows = [k for k in range(max(i0, 1), i1 + 1) if d[k].month != d[k - 1].month and k + horizon <= i1]
    return np.asarray(rows, dtype=int)


def ran_before(batch_id: str, trials_path: Path | None) -> None:
    """S6-16 (#1596): the ledger line that marks a batch as run is appended by hand in a later pull request; until
    it is merged the ledger does not know the batch. Its trial rows (`screen_<id>_<candidate>`) are written by the
    run itself, so a batch with any such row in the registry has run and is refused."""
    if trials_path is None:
        return
    rows, _ = trials_mod.read_jsonl(trials_path)
    if any(r.get("variant") == "screen" and str(r.get("batch")) == str(batch_id) for r in rows):
        raise SystemExit(f"screen: batch {batch_id} already has trial rows in {trials_path}: a batch runs once")


def main(argv: list[str] | None = None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--batch", required=True)
    ap.add_argument("--data", default="data")
    ap.add_argument("--start", default="2016-01-04")
    ap.add_argument("--end", default="2024-12-31")
    ap.add_argument("--universe-file", default=str(ROOT / "config" / "universe_history.yaml"))
    ap.add_argument("--fixture", action="store_true")
    ap.add_argument("--control-runs", type=int, default=0, help="ignored: the screen has no random control")
    ap.add_argument("--out", default=None)
    ap.add_argument("--trials", default=None)
    ap.add_argument("--committed", default="yes", choices=("yes", "no"), help=argparse.SUPPRESS)  # tests only
    holdout.add_argument(ap)
    a = ap.parse_args(argv)
    data_dir, path = Path(a.data), Path(a.batch)
    gate = g3.GateV3.load()
    batch = load_batch(path, gate)
    trials_path = trials_mod.script_registry(a.trials, data_dir, fixture=a.fixture)  # S6-6 (#1570)
    ran_before(batch["id"], trials_path)  # S6-16 (#1596): a batch runs once, also before its ledger line is merged
    holdout.enforce(script=__file__, end=a.end, rule=f"screen:{batch['id']}", opening=a.open_holdout, data=data_dir)
    if a.committed == "yes":
        try:
            prereg_mod._check_committed(path.resolve(), ROOT)
        except prereg_mod.PreregError as e:
            raise SystemExit(f"screen: {e}") from None
        except ValueError:
            raise SystemExit(f"screen: {path} is not in the repository: a batch file is committed before its run")\
                from None
    pre_sha = prereg_sha(batch, a.committed == "yes")
    free = counted_proposals(batch, trials_path)
    cfg = sc.load_config()
    cfg_sha = hashlib.sha256(sc.CONFIG.read_bytes()).hexdigest()
    budget = sc.Budget.from_config(cfg)
    led = sc.read_ledger(ROOT / cfg["ledger"], budget)
    if batch["id"] in led["batches"]:
        raise SystemExit(f"screen: batch {batch['id']} is already in the ledger: a batch runs once")
    level = led["next_level"]
    if level <= 0:
        raise SystemExit(f"screen: the budget is spent (wealth {led['wealth']:.4f}): Product resets it by decision "
                         "record")
    st = cfg["statistic"]
    if a.fixture:
        market, info = dr.load_fixture(dr.FIXTURE)
        w0 = info["window"][0]
    else:
        market, info = dr.load_store(data_dir, Path(a.universe_file), "pit", a.start, a.end)
        w0 = str(gate.window[0].date())
    data = DailyData.from_market(market)
    i0, i1 = sessions_window(data, w0, min(pd.Timestamp(a.end), gate.window[1]).date())
    rows = decision_rows(data, i0, i1, int(st["horizon_sessions"]))
    c, ok = data.sig_c, data.ok
    fwd = sc.forward_excess(c, c[:, data.spy], rows, int(st["horizon_sessions"]), terminal=data.terminal)
    months = [str(data.dates[k])[:7] for k in rows]
    used = {x["signal"] for x in batch["candidates"]}
    panel = panel_of(data, rows, data_dir, Path(a.universe_file), bool(used & ss.NEEDS_FACTS), a.fixture) \
        if used & set(ss.SIGNALS) else None
    results = {}
    for cand in batch["candidates"]:
        params = cand.get("params") or {}
        scored = ss.SIGNALS[cand["signal"]](panel, rows, **params) if cand["signal"] in ss.SIGNALS else \
            ss.Scored(sc.candidate_scores(c, ok, rows, cand["signal"], params))
        print(f"  {cand['name']}: scored", flush=True)
        results[cand["name"]] = {**judge(cand, scored, fwd, st, months), "signal": cand["signal"],
                                 "params": cand.get("params") or {},
                                 "proposal_id": None if cand.get("proposal_id") is None
                                 else str(cand["proposal_id"]).strip()}
    verdict = sc.screen_batch({k: v["p"] for k, v in results.items()}, level)
    for k in results:
        results[k].update(verdict[k])
    survivors = sorted(k for k, v in results.items() if v["survives"])
    run_at = datetime.now(UTC)
    code_sha = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                              cwd=ROOT).stdout.strip()
    line = sc.ledger_line(run_at.date().isoformat(), batch["id"], led["wealth"], level, len(survivors), budget)
    window = [str(data.dates[i0]), str(data.dates[i1])]
    if trials_path is not None:
        # S6-6 (#1570): the rows go into the registry before the report is written
        for k, v in results.items():
            trials_mod.append_verified(trials_path, {
                "ts": run_at.isoformat(timespec="seconds"), "trial_id": f"screen_{batch['id']}_{k}",
                "strategy": f"screen:{batch['id']}:{k}",
                "candidate": k, "variant": "screen",
                "family": batch["family"], "batch": batch["id"], "code_sha": code_sha,
                # Product, 22 Nov 2026: a proposal (#575) was counted at its intake; its screen row counts 0
                "n_trials": 0 if v.get("proposal_id") in free else 1, "proposal_id": v.get("proposal_id"),
                "config_sha256": cfg_sha, "batch_prereg": batch.get("prereg"), "batch_prereg_sha256": pre_sha,
                "params": {"signal": v["signal"], **v["params"]}, "window": window,
                "metrics": {"mean_ic": v["mean_ic"], "t": v["t"], "p": v["p"], "level": level,
                            "survives": v["survives"],
                            **({"coverage": v["coverage"]} if v.get("coverage") is not None else {}),
                            **({"gain_ic": v["gain"]["mean_ic"], "gain_t": v["gain"]["t"]}
                               if v.get("gain") else {})}})
    rep = {"run_at": run_at.isoformat(timespec="seconds"), "code_sha": code_sha, "batch": batch["id"],
           "family": batch["family"], "level": level, "wealth_before": led["wealth"], "decisions": int(len(rows)),
           "window": window, "candidates": results, "survivors": survivors,
           "ledger_line": line, "holdout": holdout.stamp(None),
           "prereg": batch.get("prereg"), "prereg_sha256": pre_sha,
           "fundamentals_sha256": facts_sha(data_dir) if used & ss.NEEDS_FACTS else None,
           "data_snapshot": snapshot.store_snapshot(data_dir),  # #1245
           "note": "a survivor needs a pre-registration and an engine run; no result here is a verdict"}
    out_dir = Path(a.out or data_dir / "reports")
    out_dir.mkdir(parents=True, exist_ok=True)
    f = out_dir / f"screen_{batch['id']}_{run_at.strftime('%Y%m%dT%H%M%S')}.json"
    f.write_text(json.dumps(rep, indent=1, default=str))
    f.with_suffix(".md").write_text(render(rep))
    print(f"batch {batch['id']}: level {level:.4f}, survivors {survivors or 'none'}; report {f}")
    print(f"ledger line to append (docs/research/tier_one_screen/budget.md):\n{line}")
    rep["file"] = str(f)
    return rep


if __name__ == "__main__":
    main()
