"""The rule builder's test runner (decision 25; issue #1392): one queued rule test, `queued` -> `done` or
`could_not_run`, through the one decision core with SimBroker.

    python -m kaibot.evaluation.rule_tests            # take and run the oldest queued test, if any
    python -m kaibot.evaluation.rule_tests --max 3    # at most three, one after the other

A research-runner job (scripts/research_runner.py, ops/runner/allowed.yaml), never the live loop: this module is
outside `src/kaibot/engine/`, the engine never imports it, and it starts no engine process and takes no lease. It
signs in as the helper (helper.env, docs/ops/helper_role.md; never the service key) and moves a request on only
through migration 0082's two functions (`kb_helper_rule_test_next`, `kb_helper_rule_test_finish`). It never
creates a request: the budget (3 tests a month per user) is counted by 0073's `kb_rule_freeze`, on the server.

One test, in order, and nothing is read before the checks pass:
1. the frozen row is this request's (same pre-registration hash), its text is its pre-registration
   (`prereg.require_frozen`: the database variant of `docs/prereg/`, keyed by `prereg_sha256`) and it compiles
   (`strategies/user_rule.compile_rule`, pure: the five fields and nothing else; no LLM anywhere in the path);
2. the window is gate v3's research window (`config/gate_v3.yaml`, 2017-05-01 to 2024-12-31) and must end before
   the hold-out (`config/holdout.yaml`; `holdout.check` refuses otherwise, and no opening is ever passed: a test is
   never the rule's final check);
3. the daily store as it was (`engine/daily_report.load_store`: `pit` for the S&P 500, `list` for a hand-picked list,
   labelled "hindsight and survivorship bias"), read point-in-time by the rule (`DailyView`: rows <= k only);
4. one continuous account through `engine/daily.run_daily` with SimBroker and cost model v2, sized by the portfolio
   builder at the Balanced level (kaibo sets size, caps, stops and exits; the card cannot) - decision 15: no second
   simulator, no builder-only backtester;
5. one trial row (data/trials.jsonl, `evaluation/trials.append`): the user, `user_rule_<id>`, the frozen hash,
   `n_trials` 1, `primary: false` (decision 23: a user rule is exploratory). A test that could not run logs one too,
   with `n_trials` 0 when nothing was read and no result seen;
6. the gate's own marks on the run (`evaluation/gate_v3`): S1 (active return against SPY at the rule's own exposure,
   after costs, with its bootstrap interval), S2 (the same at doubled costs) and S4 (deflated Sharpe against every
   test this user has run: the user's rules are one family, decision 16's correction per family). The verdict is
   "passed" only when all three hold. S3 (the random control), S5 and S6 are the full sleeve test's, not this one's;
7. the result in the gate's language (`RESULT_KEYS`) and the trial row go back in one call.
"""

from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
import time
from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = "rule_tests.py"
LEVEL = "balanced"
COST_MODEL = "v2"
POWER = 0.80  # the power line: the true edge this test finds four times in five
HISTORY_YEARS = 2  # bars read before the window: every signal and the 200-day filter need 253 sessions
RESULT_KEYS = frozenset({
    "verdict", "sentence", "tested_on", "after_costs_vs_spy", "doubled_costs_vs_spy", "luck_range", "power_line",
    "exposure_pct", "deepest_fall", "spy_deepest_fall", "trades_week", "window", "universe", "idea_no_user",
    "idea_no_programme", "pass_mark_now", "family", "holdout", "marks", "chart", "level", "engine"})
FAMILY_PREFIX = "user_rules_"


class CouldNotRun(Exception):
    """The test cannot run; the message says what was missing, in words. `read`: prices were read. Either way no
    result was seen, so its trial row counts 0 configurations (it is logged, and the request still counts against
    the user's budget in 0073)."""

    def __init__(self, missing: str, read: bool = False):
        super().__init__(missing)
        self.missing, self.read = missing, read


def window(gate, hold) -> tuple[str, str]:
    """The test window: gate v3's research window, ending no later than the last session before the hold-out."""
    lo, hi = gate.window
    end = min(hi.date(), hold.research_end)
    return lo.date().isoformat(), end.isoformat()


def default_loader(data: Path, universe_file: Path) -> Callable:
    def load(rule, start: str, end: str):
        from kaibot.engine import daily_report as dr

        if rule.universe_kind == "sp500":
            return dr.load_store(data, universe_file, "pit", start, end)
        return dr.load_store(data, universe_file, "list", start, end, tickers=list(rule.symbols))

    return load


def _code_sha(root: Path) -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, cwd=root,
                              timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def _f(x: Any, digits: int = 2) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return round(v, digits) if math.isfinite(v) else None


def _series(run) -> dict[str, pd.Series]:
    from kaibot.engine.daily import daily_returns

    idx = pd.DatetimeIndex([pd.Timestamp(str(r["date"])) for r in run.book.daily])
    return {"net": pd.Series(daily_returns(run.book), index=idx),
            "exposure": pd.Series([float(r["exposure"]) for r in run.book.daily], index=idx),
            "costs": pd.Series([float(r["cost"]) / float(r["start"]) if r["start"] else 0.0
                                for r in run.book.daily], index=idx)}


def _chart(rule: pd.Series, bench: pd.Series) -> list[dict]:
    """The rule and the same amount in SPY, from 100 at the first session, at each month's last session."""
    a = (1.0 + rule).cumprod()
    b = (1.0 + bench).cumprod()
    a, b = a / a.iloc[0] * 100.0, b / b.iloc[0] * 100.0
    keep = pd.Series(a.index, index=a.index).groupby([a.index.year, a.index.month]).max().tolist()
    keep = sorted({a.index[0], *keep})
    return [{"date": d.date().isoformat(), "rule": round(float(a[d]), 2), "spy_same_exposure": round(float(b[d]), 2)}
            for d in keep]


def _drawdown_pct(r: pd.Series) -> float:
    eq = (1.0 + r).cumprod()
    return float(((eq / eq.cummax()) - 1.0).min() * -100.0)


def family_gate(gate, owner: str, name: str, rows) -> tuple[Any, str, list[str]]:
    """Gate v3 with this user's rules as one family of selection rules (decision 25 section 2 point 3: the
    correction per user family, decision 23: never a primary hypothesis). Only in memory; config/gate_v3.yaml is
    unchanged and no programme family gains or loses a rule."""
    members = sorted({str(r.get("strategy")) for r in rows
                      if r.get("owner") == owner and str(r.get("strategy") or "").startswith("user_rule_")} | {name})
    taken = [m for m in members if gate.family_of(m) is not None]
    if taken:
        raise ValueError(f"{', '.join(taken)} already belong to a family of config/gate_v3.yaml")
    fam = FAMILY_PREFIX + owner
    rules = {m: {"kind": "selection", "v3_declared": True, "existing_control": "none"} for m in members}
    cfg = {**gate.cfg, "families": {**gate.families, fam: {"idea": "one user's rule cards (decision 25)",
                                                           "rules": rules}}}
    return replace(gate, cfg=cfg), fam, members


def _sentence(verdict: str, after: float, doubled: float, marks: Mapping[str, bool | None], n_user: int,
              pass_pts: float | None, bias: str | None) -> str:
    """`n_user`: the configurations S4 corrected for (this user's tests that ran, this one included)."""
    ideas = f"{n_user} test{'s' if n_user != 1 else ''} of your ideas"
    if verdict == "passed":
        s = (f"After costs it beat the same amount in SPY by {after:.1f}% a year ({doubled:.1f}% at doubled costs), "
             f"by more than luck explains after {ideas}.")
    elif after <= 0:
        s = f"After costs it trailed the same amount in SPY by {abs(after):.1f}% a year."
    elif marks.get("s2_doubled_costs") is not True:
        s = (f"After costs it was ahead of the same amount in SPY by {after:.1f}% a year, but at doubled costs it was "
             f"not ({doubled:.1f}%).")
    else:
        need = f" (the pass mark now: {pass_pts:.1f}% a year)" if pass_pts is not None else ""
        s = (f"After costs it was ahead of the same amount in SPY by {after:.1f}% a year, but not by more than luck "
             f"would explain after {ideas}{need}.")
    return s + (f" {bias[0].upper()}{bias[1:]}: the list was picked today." if bias else "")


def evaluate(rule, run, data, i0: int, i1: int, *, gate, req: Mapping, rows, programme: int,
             hold, bias: str | None) -> tuple[dict, dict]:
    """The gate's marks on the run and the result in the gate's language. Returns (result, metrics)."""
    from kaibot.engine import daily_report as dr
    from kaibot.evaluation import gate_v3 as g3
    from kaibot.evaluation.metrics import norm_ppf
    from kaibot.evaluation.trials import Registry

    s = _series(run)
    spy_tr = data.spy_tr[i0:i1 + 1] if data.spy_tr is not None else None
    have_tr = spy_tr is not None and np.isfinite(np.asarray(spy_tr, dtype=float)).all()
    spy_c = data.sig_unfilled_c[:, data.spy]
    spy = pd.Series(np.asarray(spy_tr, dtype=float) if have_tr else spy_c[i0:i1 + 1] / spy_c[i0 - 1:i1] - 1,
                    index=s["net"].index)
    acc = g3.Account(s["net"], spy, s["exposure"], s["costs"],
                     universe="point_in_time" if rule.universe_kind == "sp500" else "today")
    a = g3.active_return(gate, "selection", acc)
    m1, m2 = g3.s1(gate, a["active"]), g3.s2(gate, a["active"], a["costs"])
    gate_u, fam, _ = family_gate(gate, str(req["owner"]), rule.name, rows)
    m4 = g3.s4(gate_u, rule.name, a["active"], Registry(tuple(rows)), None)
    n1, n2, n4 = m1["numbers"], m2["numbers"], m4["numbers"]
    after = float(n1["annualised"]) * 100.0
    doubled = float(n2["active_return_at"]["2x"]) * 100.0
    marks = {"s1_after_costs": m1["met"], "s2_doubled_costs": m2["met"], "s4_luck": m4["met"]}
    verdict = "passed" if all(v is True for v in marks.values()) else "did_not_pass"
    te = float(n1.get("tracking_error") or 0.0)
    t = int(n4.get("sessions_judged") or a["active"].size)
    dsr_min = float(m4["limit"]["dsr_min"])
    pass_pts = detect_pts = None
    if n4.get("hurdle") is not None and t > 1 and te > 0:
        se = math.sqrt(gate.stats_kw["periods"] / (t - 1))
        need_ir = float(n4["hurdle"]) + norm_ppf(dsr_min) * se  # the measured information ratio S4 asks for
        pass_pts = need_ir * te * 100.0
        detect_ir = need_ir + norm_ppf(POWER) * se  # the true one it finds four times in five
        detect_pts = detect_ir * te * 100.0
    stats = dr.run_stats(run)
    weeks = max(len(s["net"]) / 5.0, 1.0)
    configs = int(n4.get("configurations") or 1)
    pass_mark_words = (f"beat the same amount in SPY by {pass_pts:.1f}% a year after costs (after {configs} "
                       f"test{'s' if configs != 1 else ''} of your ideas)" if pass_pts is not None else
                       "not available: too few sessions")
    result = {
        "verdict": verdict,
        "sentence": _sentence(verdict, after, doubled, marks, configs, pass_pts, bias),
        "tested_on": datetime.now(UTC).date().isoformat(),
        "after_costs_vs_spy": _f(after), "doubled_costs_vs_spy": _f(doubled),
        "luck_range": [_f(x * 100.0) for x in n1["interval"]],
        "power_line": {"could_detect_pts": _f(detect_pts), "shows_pts": _f(after),
                       "words": (f"This test finds an edge of {detect_pts:.1f}% a year four times in five; yours "
                                 f"shows {after:.1f}%." if detect_pts is not None else
                                 "The power of this test could not be computed.")},
        "exposure_pct": _f(float(a["exposure"].mean()) * 100.0, 1),
        "deepest_fall": _f(_drawdown_pct(a["net"]), 1), "spy_deepest_fall": _f(_drawdown_pct(a["benchmark"]), 1),
        "trades_week": _f(float(stats["trades"]) / weeks, 1),
        "window": {"from": a["net"].index[0].date().isoformat(), "to": a["net"].index[-1].date().isoformat()},
        "universe": ("S&P 500 as it was on each day (point in time)" if rule.universe_kind == "sp500"
                     else f"your list of {len(rule.symbols)} stocks ({bias})"),
        "idea_no_user": int(req["idea_no"]), "idea_no_programme": int(programme),
        "pass_mark_now": pass_mark_words,
        "family": {"name": fam, "configurations": configs},
        "holdout": {"kept_unseen_from": hold.start.isoformat(), "final_check_used": False},
        "marks": marks,
        "chart": _chart(a["with_cash"], a["benchmark"]),
        "level": LEVEL,
        "engine": f"engine + SimBroker (decision 15), cost model {COST_MODEL}, "
                  + ("SPY total return" if have_tr else "SPY price only"),
    }
    sd = float(a["active"].std(ddof=1))
    metrics = {"trades": stats["trades"], "net_return_pct": stats["return_pct"], "cagr_pct": stats["cagr_pct"],
               "daily_sharpe_ann": stats["sharpe"], "max_drawdown_pct": stats["max_drawdown_pct"],
               "daily_active_sharpe_ann": (float(a["active"].mean()) / sd * math.sqrt(gate.stats_kw["periods"])
                                           if sd > 0 else 0.0),
               "active_return_ann_pct": _f(after), "exposure_pct": result["exposure_pct"]}
    return result, metrics


def run_one(session, *, data: Path, trials_file: Path, root: Path = ROOT, loader: Callable | None = None,
            universe_file: Path | None = None, gate=None, hold=None, log: Callable = print) -> dict:
    """Take the oldest queued test and run it to `done` or `could_not_run`. Returns what happened."""
    from kaibot.evaluation import gate_v3 as g3
    from kaibot.evaluation import holdout
    from kaibot.evaluation import prereg as prereg_mod
    from kaibot.evaluation import trials as trials_mod
    from kaibot.strategies import user_rule as ur

    taken = session.rpc("kb_helper_rule_test_next", {})
    if not taken:
        log("rule tests: the queue is empty")
        return {"status": "idle"}
    req, row = taken["request"], taken["rule"]
    name = f"user_rule_{req['rule_id']}"
    gate = gate or g3.GateV3.load(root)
    hold = hold or holdout.load(root)
    now = datetime.now(UTC).isoformat(timespec="seconds")
    trial = {"ts": now, "trial_id": f"{name}_test_{req['id']}", "strategy": name, "owner": str(req["owner"]),
             "variant": "engine_simbroker_user_rule", "label": f"rule builder test of {name}", "level": LEVEL,
             "cost_model": COST_MODEL, "prereg_sha256": req["prereg_sha256"], "prereg": "kaibot.user_rule (frozen)",
             "primary": False, "request_id": req["id"], "idea_no_user": req["idea_no"], "code_sha": _code_sha(root),
             "holdout": holdout.stamp(None, hold)}
    t0 = time.time()
    read = False
    try:
        if row.get("id") != req["rule_id"] or row.get("prereg_sha256") != req["prereg_sha256"]:
            raise CouldNotRun("the frozen rule is not the one this test was requested for")
        try:
            prereg_mod.require_frozen(name, row.get("prereg_text"), row.get("prereg_sha256"))
            rule = ur.compile_rule(row)
        except (prereg_mod.PreregError, ur.RuleCardError) as e:
            raise CouldNotRun(f"the frozen rule could not be read: {e}") from None
        trial["params"] = {"signals": list(rule.signal_keys), "hold_top": rule.hold_top, "keep_rank": rule.keep_rank,
                           "cadence": rule.cadence, "cadence_day": row.get("cadence_day"),
                           "market_filter": rule.market_filter, "universe": rule.universe_kind,
                           "symbols": list(rule.symbols)}
        w0, w1 = window(gate, hold)
        try:
            if holdout.check(w1, script=SCRIPT, rule=name, data=data, root=root, holdout=hold) is not None:
                raise holdout.HoldoutError("a rule test never reads the hold-out")
        except holdout.HoldoutError as e:
            raise CouldNotRun(f"the test window reaches the hold-out: {e}") from None
        start = f"{int(w0[:4]) - HISTORY_YEARS}{w0[4:]}"
        load = loader or default_loader(data, universe_file or root / "config" / "universe_history.yaml")
        read = True
        try:
            market, info = load(rule, start, w1)
        except SystemExit as e:
            raise CouldNotRun(f"the prices could not be read: {e}", read=True) from None
        from kaibot.engine.daily import DailyData, run_daily, sessions_window
        from kaibot.risk.profiles import load_profiles

        dd = DailyData.from_market(market)
        i0, i1 = sessions_window(dd, w0, w1)
        i0 = max(i0, rule.warmup, 1)
        if i1 - i0 + 1 < 60:
            raise CouldNotRun(f"not enough history: {max(i1 - i0 + 1, 0)} sessions after the {rule.warmup} the "
                              "signals need", read=True)
        run = run_daily(rule, dd, load_profiles()[LEVEL], i0, i1, cost_model=COST_MODEL)
        bias = (info.get("hand_picked") or {}).get("bias") if rule.universe_kind == "list" else None
        if rule.universe_kind == "list":
            bias = bias or "hand-picked list: hindsight and survivorship bias"
            trial.update(universe_mode="hand_picked", bias=bias)
        else:
            trial["universe_mode"] = "point_in_time"
        # the trial row first (n_trials 1: the result is about to be seen), then the registry the gate reads
        rows, _ = trials_mod.read_jsonl(trials_file)
        rows = [r for r in rows if r.get("trial_id") != trial["trial_id"]]  # a test taken again counts once
        provisional = {**trial, "n_trials": 1}
        registry = trials_mod.Registry(tuple(trials_mod.apply_reruns(trials_mod.merge(rows, [provisional]))))
        result, metrics = evaluate(rule, run, dd, i0, i1, gate=gate, req=req, rows=registry.rows,
                                   programme=registry.configurations, hold=hold, bias=bias)
        trial.update(n_trials=1, outcome="done", window=[result["window"]["from"], result["window"]["to"]],
                     metrics=metrics, verdict=result["verdict"], marks=result["marks"])
        state = "done"
    except CouldNotRun as e:
        state = "could_not_run"
        result = {"missing": e.missing, "tested_on": datetime.now(UTC).date().isoformat()}
        trial.update(n_trials=0, outcome="could_not_run", missing=e.missing, read_prices=bool(e.read or read))
    written = trials_mod.append(trials_file, trial)
    ans = session.rpc("kb_helper_rule_test_finish", {"p_id": req["id"], "p_state": state, "p_result": result,
                                                     "p_trial": trials_mod.db_row(written)})
    log(f"rule tests: {name} (request {req['id']}) {state} in {time.time() - t0:.0f}s; trial {trial['trial_id']}")
    return {"status": state, "request_id": req["id"], "rule": name, "trial_id": trial["trial_id"], "answer": ans}


def main(argv: list[str] | None = None, helper_factory: Callable | None = None) -> int:
    """`python -m kaibot.evaluation.rule_tests`: the research runner's job (no --data, no --env: the runner forbids
    them; the store is <repo>/data, the registry `trials.registry_file`, the helper's file helper.env)."""
    from kaibot.evaluation import trials as trials_mod

    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--max", type=int, default=1, help="at most this many tests, one after the other (1 to 5)")
    a = ap.parse_args(argv)
    if not 1 <= a.max <= 5:
        raise SystemExit("--max: 1 to 5")
    if helper_factory is None:
        from kaibot.common.helper_session import HelperSession, helper_env
        from kaibot.engine.config import DEFAULT_SUPABASE_URL

        env = helper_env()
        if env is None:
            raise SystemExit("no helper.env (docs/ops/helper_role.md): the rule tests sign in as the helper")
        session = HelperSession.from_env(env, DEFAULT_SUPABASE_URL)
    else:
        session = helper_factory()
    data, tf = ROOT / "data", trials_mod.registry_file(ROOT)
    out = []
    for _ in range(a.max):
        r = run_one(session, data=data, trials_file=tf)
        out.append(r)
        if r["status"] == "idle":
            break
    print(json.dumps(out, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
