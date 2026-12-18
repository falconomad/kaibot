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
   with `n_trials` 0 when nothing was read and no result seen. Any error ends the test as `could_not_run` with the
   error in words (#1596 S6-14), and a test taken a third time (two runs that died without an answer) ends at once;
6. the gate's own marks on the run (`evaluation/gate_v3`), as for the programme's rules (#1565 S6-1, verdict rules 2;
   decision 25's Product note of 17 Dec 2026):
   - S1 (active return against SPY at the rule's own exposure, after costs, with its bootstrap interval), S2 (the
     same at doubled costs);
   - S3: the matched random control (`replay/multiday_core.exposure_matched_control`, the runs gate v3 asks for this
     family: 500 for a first rule, 2,000 once the user has two), Bonferroni inside the user's family, Holm across
     every family of config/gate_v3.yaml;
   - S4: deflated Sharpe against every test of this user's rules (one family, decision 16's correction per family),
     counted from the registry file AND its database copy (`trials.load` through the helper, with #1441's committed
     floor; #1571 S6-7). When the database copy cannot be read the count is unknown and S4 is not judged;
   - S5: the point-in-time S&P 500. A hand-picked list is picked today, with hindsight: its test is exploratory
     only and cannot pass, whatever its numbers;
   - and the run must meet `sleeve.final_requires`: SPY total return (never SPY's price alone), orders filled at the
     15:50 price the paper account gets (`run_daily(execution="at_1550")`), cost model v2.
   The verdict is "passed" only when all of that holds; otherwise "did_not_pass", with every reason in words
   (`cannot_pass_because`). S6 (declared neighbours) is the full sleeve test's: a rule card declares none;
7. the result in the gate's language (`RESULT_KEYS`) and the trial row go back in one call. A result the server
   refuses ends the test as `could_not_run`, so a request is never left `running`.
"""

from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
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
    "idea_no_programme", "pass_mark_now", "family", "holdout", "marks", "chart", "level", "engine",
    # #1565 (verdict rules 2): what the verdict was judged by, and every reason it cannot pass, in words
    "verdict_rules", "can_pass", "cannot_pass_because", "exploratory_only", "fill", "benchmark", "chance_control",
    "registry"})
FAMILY_PREFIX = "user_rules_"
VERDICT_RULES = 2  # #1565: S1-S5 and final_requires (1: S1, S2 and S4 only, before 17 Dec 2026)
MARKS = ("s1_after_costs", "s2_doubled_costs", "s3_chance", "s4_luck", "s5_point_in_time")
CONTROL_SEED = 127  # the programme's control seed (engine/daily_report.report)
MAX_ATTEMPTS = 2  # a request taken a third time (two runs died without an answer) ends as could_not_run
HELPER_TRIALS = "kb_helper_trial_rows"  # migration 0087: the registry's database copy, read as the helper
REQUIRES_WORDS = {  # sleeve.final_requires (config/gate_v3.yaml) in words, for the reasons a test cannot pass
    "benchmark": "SPY's total return (with its dividends) was missing, so the test could only compare with SPY's "
                 "price alone",
    "fill": "the 15:50 prices were missing, so orders were filled at the closing print, not at 15:50 as the paper "
            "account trades",
    "cost_model": "the run did not use cost model v2",
    "engine": "the run did not go through the engine with SimBroker",
    "data_repairs": "the prices were not the repaired point-in-time store",
}
HAND_PICKED_WORDS = ("your list was picked today, with hindsight (and only with companies that still exist): a "
                     "test on it is exploratory only and cannot pass")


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
    # a card's signal is the price alone, so its candidate pool is every liquid index member of the day: the pool
    # the matched control draws from (config/gate_v3.yaml `existing_control: candidate_pool`)
    rules = {m: {"kind": "selection", "v3_declared": True, "existing_control": "candidate_pool"} for m in members}
    cfg = {**gate.cfg, "families": {**gate.families, fam: {"idea": "one user's rule cards (decision 25)",
                                                           "rules": rules}}}
    return replace(gate, cfg=cfg), fam, members


def decide(marks: Mapping[str, Mapping[str, Any]], unmet: Sequence[str], universe_kind: str
           ) -> tuple[str, list[dict]]:
    """#1565 (verdict rules 2): the verdict and every reason the test cannot pass. Pure.

    marks: each of `MARKS` -> {"met": True | False | None, "why": words}. unmet: the keys of `sleeve.final_requires`
    the run did not meet. "passed" only for the point-in-time S&P 500, every requirement met and every mark True;
    a hand-picked list never passes (exploratory only), a mark that could not be judged never passes."""
    reasons: list[dict] = []
    if universe_kind != "sp500":
        reasons.append({"code": "hand_picked", "words": HAND_PICKED_WORDS})
    for k in unmet:
        reasons.append({"code": f"requires_{k}", "words": REQUIRES_WORDS.get(k, f"the run did not meet {k}")})
    for k in MARKS:
        m = marks.get(k) or {}
        if k == "s5_point_in_time" and (universe_kind != "sp500" or any(r["code"].endswith("_not_judged")
                                                                         for r in reasons)):
            continue  # said already: the list, or the mark S5 repeats
        if m.get("met") is None:
            reasons.append({"code": f"{k}_not_judged", "words": str(m.get("why") or f"{k} could not be judged")})
    held = all((marks.get(k) or {}).get("met") is True for k in MARKS)
    return ("passed" if held and not reasons else "did_not_pass"), reasons


def _sentence(verdict: str, after: float, doubled: float, marks: Mapping[str, Mapping[str, Any]], n_user: int,
              pass_pts: float | None, reasons: Sequence[Mapping[str, str]], exploratory: bool) -> str:
    """What the test showed, in words, and nothing more. `n_user`: the configurations S4 corrected for (this
    user's tests, this one included, from the registry file and its database copy)."""
    ideas = f"{n_user} test{'s' if n_user != 1 else ''} of your ideas"
    met = {k: (marks.get(k) or {}).get("met") for k in MARKS}
    if verdict == "passed":
        return (f"After costs it beat the same amount in SPY by {after:.1f}% a year ({doubled:.1f}% at doubled "
                f"costs), beat random portfolios that held the same number of stocks on the same days more often "
                f"than chance explains, and by more than luck explains after {ideas}. Orders were filled at the "
                f"15:50 price, against SPY with its dividends, on the S&P 500 as it was on each day.")
    if exploratory:
        lead = "Exploratory only: your list was picked today, with hindsight, so this test cannot pass. "
        word = (f"After costs it was ahead of the same amount in SPY by {after:.1f}% a year" if after > 0 else
                f"After costs it trailed the same amount in SPY by {abs(after):.1f}% a year")
        s = f"{lead}{word} ({doubled:.1f}% at doubled costs)."
    elif after <= 0:
        s = f"After costs it trailed the same amount in SPY by {abs(after):.1f}% a year."
    elif met["s2_doubled_costs"] is not True:
        s = (f"After costs it was ahead of the same amount in SPY by {after:.1f}% a year, but at doubled costs it was "
             f"not ({doubled:.1f}%).")
    elif met["s3_chance"] is False:
        s = (f"After costs it was ahead of the same amount in SPY by {after:.1f}% a year, but random portfolios "
             f"that held the same number of stocks on the same days did as well too often: not more than chance.")
    elif met["s4_luck"] is False:
        need = f" (the pass mark now: {pass_pts:.1f}% a year)" if pass_pts is not None else ""
        s = (f"After costs it was ahead of the same amount in SPY by {after:.1f}% a year, but not by more than luck "
             f"would explain after {ideas}{need}.")
    elif met["s1_after_costs"] is False:
        s = (f"After costs it was ahead of the same amount in SPY by {after:.1f}% a year, but the range luck allows "
             f"reaches zero.")
    else:
        s = (f"After costs it was ahead of the same amount in SPY by {after:.1f}% a year ({doubled:.1f}% at doubled "
             "costs).")
    rest = [r["words"] for r in reasons if r["code"] != "hand_picked"]
    if rest:
        s += " It cannot pass as it stands: " + "; ".join(rest) + "."
    return s


def _mark(m: Mapping[str, Any] | None, why: str | None = None) -> dict:
    m = m or {}
    met = m.get("met")
    return {"met": met if met in (True, False) else None, "why": why if why is not None else str(m.get("why") or "")}


def evaluate(rule, run, data, i0: int, i1: int, *, gate, req: Mapping, registry, hold, bias: str | None,
             control: Mapping | None = None, fill: str = "at_close", db_read: bool = True,
             control_runs: int = 0) -> tuple[dict, dict]:
    """The gate's marks on the run and the result in the gate's language. Returns (result, metrics).

    registry: the trial registry (`trials.Registry`, this test's row included). control: the matched random
    control (`exposure_matched_control`'s dict) or None when none was run. fill: "at_1550" when the run's orders
    were filled at the 15:50 price, else "at_close". db_read: the registry's database copy was read (without it the
    count of this user's earlier tests is not known and S4 is not judged)."""
    from kaibot.engine import daily_report as dr
    from kaibot.evaluation import gate_v3 as g3
    from kaibot.evaluation.metrics import norm_ppf

    s = _series(run)
    spy_tr = data.spy_tr[i0:i1 + 1] if data.spy_tr is not None else None
    have_tr = spy_tr is not None and np.isfinite(np.asarray(spy_tr, dtype=float)).all()
    spy_c = data.sig_unfilled_c[:, data.spy]
    spy = pd.Series(np.asarray(spy_tr, dtype=float) if have_tr else spy_c[i0:i1 + 1] / spy_c[i0 - 1:i1] - 1,
                    index=s["net"].index)
    pit = rule.universe_kind == "sp500"
    acc = g3.Account(s["net"], spy, s["exposure"], s["costs"], universe="point_in_time" if pit else "today")
    a = g3.active_return(gate, "selection", acc)
    m1, m2 = g3.s1(gate, a["active"]), g3.s2(gate, a["active"], a["costs"])
    gate_u, fam, members = family_gate(gate, str(req["owner"]), rule.name, registry.rows)
    m3 = g3.s3(gate_u, rule.name, control, None, "candidate_pool")
    m4 = g3.s4(gate_u, rule.name, a["active"], registry, None)
    n1, n2, n4 = m1["numbers"], m2["numbers"], m4["numbers"]
    marks = {"s1_after_costs": _mark(m1), "s2_doubled_costs": _mark(m2),
             "s3_chance": _mark(m3) if pit else _mark(None, "no matched control is run on a hand-picked list"),
             "s4_luck": _mark(m4) if db_read else _mark(None, "the database copy of the trial registry could not "
                                                              "be read, so the count of your earlier tests is not "
                                                              "known")}
    first4 = [marks[k]["met"] for k in MARKS[:4]]
    if pit:
        held = g3._all(first4)
        marks["s5_point_in_time"] = _mark({"met": held}, "" if held else
                                          "S1 to S4 do not all hold on the point-in-time S&P 500" if held is False
                                          else "S1 to S4 could not all be judged on the point-in-time S&P 500")
    else:
        marks["s5_point_in_time"] = _mark({"met": False}, "a hand-picked list is not the S&P 500 as it was on each "
                                                          "day")
    source = {"engine": "simbroker", "cost_model": COST_MODEL, "data_repairs": pit,
              "benchmark": "spy_total_return" if have_tr else "spy_price_only", "fill": fill}
    need = g3.final_requires(gate, "sleeve", "selection")
    unmet = [k for k, v in need.items() if source.get(k) != v and not (k == "data_repairs" and not pit)]
    verdict, reasons = decide(marks, unmet, rule.universe_kind)
    after = float(n1["annualised"]) * 100.0
    doubled = float(n2["active_return_at"]["2x"]) * 100.0
    te = float(n1.get("tracking_error") or 0.0)
    t = int(n4.get("sessions_judged") or a["active"].size)
    dsr_min = float((m4.get("limit") or {}).get("dsr_min") or gate.cfg["sleeve"]["s4_deflated_sharpe"]["dsr_min"])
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
    n3 = m3.get("numbers") or {}
    exploratory = not pit
    result = {
        "verdict": verdict,
        "sentence": _sentence(verdict, after, doubled, marks, configs, pass_pts, reasons, exploratory),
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
        "universe": ("S&P 500 as it was on each day (point in time)" if pit
                     else f"your list of {len(rule.symbols)} stocks ({bias}): exploratory only"),
        "idea_no_user": int(req["idea_no"]), "idea_no_programme": int(registry.counted_configurations),
        "pass_mark_now": pass_mark_words,
        "family": {"name": fam, "configurations": configs, "rules": len(members)},
        "holdout": {"kept_unseen_from": hold.start.isoformat(), "final_check_used": False},
        "marks": {k: marks[k]["met"] for k in MARKS},
        "chart": _chart(a["with_cash"], a["benchmark"]),
        "level": LEVEL,
        "engine": f"engine + SimBroker (decision 15), cost model {COST_MODEL}, "
                  + ("SPY total return" if have_tr else "SPY price only")
                  + (", orders filled at 15:50" if fill == "at_1550" else ", orders filled at the closing print"),
        "verdict_rules": VERDICT_RULES,
        "can_pass": not reasons,
        "cannot_pass_because": reasons,
        "exploratory_only": exploratory,
        "fill": ("at the 15:50 price, as the paper account trades" if fill == "at_1550" else
                 "at the closing print (no 15:50 prices)"),
        "benchmark": "SPY total return (with dividends)" if have_tr else "SPY price only (no dividends)",
        "chance_control": {"runs": int(n3.get("runs") or (control or {}).get("runs") or 0),
                           "needed": int(control_runs),
                           "sharpe_percentile": _f(n3.get("percentile")), "matched": n3.get("matched"),
                           "family_p": _f(n3.get("family_p"), 4), "words": marks["s3_chance"]["why"] or None},
        "registry": {"database_read": bool(db_read), "short_by": int(registry.missing if registry.short else 0)},
    }
    sd = float(a["active"].std(ddof=1))
    metrics = {"trades": stats["trades"], "net_return_pct": stats["return_pct"], "cagr_pct": stats["cagr_pct"],
               "daily_sharpe_ann": stats["sharpe"], "max_drawdown_pct": stats["max_drawdown_pct"],
               "daily_active_sharpe_ann": (float(a["active"].mean()) / sd * math.sqrt(gate.stats_kw["periods"])
                                           if sd > 0 else 0.0),
               "active_return_ann_pct": _f(after), "exposure_pct": result["exposure_pct"]}
    return result, metrics


class HelperStore:
    """The trial registry's database copy as `trials.load` reads it (`store.select`), through migration 0087's
    helper-only reader: the helper has no table privilege, only `kb_helper_*` functions (docs/ops/helper_role.md)."""

    def __init__(self, session):
        self.session = session

    def select(self, table: str, params: Mapping[str, str]) -> list[dict]:
        got = self.session.rpc(HELPER_TRIALS, {"p_table": table, "p_offset": int(params.get("offset") or 0),
                                               "p_limit": int(params.get("limit") or 1000)})
        if not isinstance(got, list):
            raise ValueError(f"{HELPER_TRIALS} answered {type(got).__name__}, not a list")
        return got


def load_registry(session, trials_file: Path, floor: int | None = None):
    """(the registry from the file and its database copy with #1441's floor, whether the database copy was read)."""
    from kaibot.evaluation import trials as trials_mod

    reg = trials_mod.load(HelperStore(session), trials_file, floor=floor)
    db = any(n.startswith(f"table {trials_mod.TABLE}:") and "not readable" not in n for n in reg.sources)
    return reg, db


def chance_control(run, market, rule, pol, runs: int, seed: int = CONTROL_SEED) -> dict | None:
    """S3's matched random control on the engine run's own positions (engine/daily_report.control_for, with the
    card's number of holdings): random names from the same filter, same slots, same sizing, cost model v2."""
    from types import SimpleNamespace

    from kaibot.replay import multiday_core as mc
    from kaibot.replay.multiday import costs_for

    if runs <= 0:
        return None
    return mc.exposure_matched_control(market, pol, SimpleNamespace(max_names=rule.hold_top), run.book,
                                       SimpleNamespace(opened=run.opened, resized=run.resized), run.i0, run.i1,
                                       runs=runs, seed=seed, costs=costs_for(COST_MODEL))


def default_minutes(data: Path) -> Callable:
    """The 15:50 price and volume of every session (replay/minute_1550.py), as the paper account's orders trade."""
    def minutes(dd, end: str):
        from kaibot.replay import minute_1550 as m1550

        return m1550.arrays(data / "daily", dd, data, end=end)

    return minutes


def run_one(session, *, data: Path, trials_file: Path, root: Path = ROOT, loader: Callable | None = None,
            universe_file: Path | None = None, gate=None, hold=None, log: Callable = print,
            minutes: Callable | None = None, control_runs: int | None = None, floor: int | None = None) -> dict:
    """Take the oldest queued test and run it to `done` or `could_not_run`. Returns what happened.

    minutes: (DailyData, end) -> (15:50 prices, volumes, notes) (default: replay/minute_1550.py on `data`).
    control_runs: S3's control runs (default: what gate v3 asks for the user's family). floor: #1441's committed
    floor for the registry (default: `trials.load`'s)."""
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
    now = datetime.now(UTC).isoformat(timespec="seconds")
    trial = {"ts": now, "trial_id": f"{name}_test_{req['id']}", "strategy": name, "owner": str(req["owner"]),
             "variant": "engine_simbroker_user_rule", "label": f"rule builder test of {name}", "level": LEVEL,
             "cost_model": COST_MODEL, "prereg_sha256": req["prereg_sha256"], "prereg": "kaibot.user_rule (frozen)",
             "primary": False, "request_id": req["id"], "idea_no_user": req["idea_no"], "code_sha": _code_sha(root),
             "verdict_rules": VERDICT_RULES}
    t0 = time.time()
    read = False
    try:
        gate = gate or g3.GateV3.load(root)
        hold = hold or holdout.load(root)
        trial["holdout"] = holdout.stamp(None, hold)
        attempt = int(req.get("attempt") or 1)
        if attempt > MAX_ATTEMPTS:  # #1596 S6-14: the earlier runs of this test died without an answer
            raise CouldNotRun(f"the test stopped {attempt - 1} times without an answer (the job was stopped or the "
                              "machine restarted); it is not taken again")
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
        # the orders the paper account sends at 15:50 fill at the 15:50 price (gate v3's final_requires); without
        # the minute history they fill at the closing print and the test cannot pass
        fill, execution = "at_close", "near_close"
        try:
            p, v, notes = (minutes or default_minutes(data))(dd, str(dd.dates[i1]))
        except (OSError, ValueError) as e:
            log(f"rule tests: no 15:50 prices ({type(e).__name__}: {e})")
            notes = {}
        if (notes or {}).get("symbols_with_minutes"):
            dd, fill, execution = dd.with_1550(p, v), "at_1550", "at_1550"
        pol = load_profiles()[LEVEL]
        run = run_daily(rule, dd, pol, i0, i1, cost_model=COST_MODEL, execution=execution)
        bias = (info.get("hand_picked") or {}).get("bias") if rule.universe_kind == "list" else None
        if rule.universe_kind == "list":
            bias = bias or "hand-picked list: hindsight and survivorship bias"
            trial.update(universe_mode="hand_picked", bias=bias)
        else:
            trial["universe_mode"] = "point_in_time"
        trial["fill"] = fill
        # the trial row first (n_trials 1: the result is about to be seen), then the registry the gate reads: the
        # file and its database copy, with #1441's floor (#1571 S6-7)
        reg, db_read = load_registry(session, trials_file, floor)
        rows = [r for r in reg.rows if r.get("trial_id") != trial["trial_id"]]  # a test taken again counts once
        provisional = {**trial, "n_trials": 1}
        registry = replace(reg, rows=tuple(trials_mod.apply_reruns(trials_mod.merge(rows, [provisional]))))
        gate_u, _, _ = family_gate(gate, str(req["owner"]), name, registry.rows)
        needed = g3.control_runs_for(gate_u, name)  # 500 for a user's first rule, 2,000 from the second
        n_control, control = 0, None
        if rule.universe_kind == "sp500":
            n_control = needed if control_runs is None else int(control_runs)
            log(f"rule tests: {name} matched random control, {n_control} runs")
            control = chance_control(run, market, rule, pol, n_control)
        result, metrics = evaluate(rule, run, dd, i0, i1, gate=gate, req=req, registry=registry, hold=hold,
                                   bias=bias, control=control, fill=fill, db_read=db_read, control_runs=needed)
        trial.update(n_trials=1, outcome="done", window=[result["window"]["from"], result["window"]["to"]],
                     metrics=metrics, verdict=result["verdict"], marks=result["marks"],
                     control_runs=n_control, registry_database_read=db_read)
        state = "done"
    except CouldNotRun as e:
        state = "could_not_run"
        result = {"missing": e.missing, "tested_on": datetime.now(UTC).date().isoformat()}
        trial.update(n_trials=0, outcome="could_not_run", missing=e.missing, read_prices=bool(e.read or read))
    except Exception as e:  # noqa: BLE001 - #1596 S6-14: any error ends the test, never a request left running
        missing = f"the test stopped on an error ({type(e).__name__}: {str(e)[:300]})"
        log(f"rule tests: {name} (request {req['id']}) {missing}")
        state = "could_not_run"
        result = {"missing": missing, "tested_on": datetime.now(UTC).date().isoformat()}
        trial.update(n_trials=0, outcome="could_not_run", missing=missing, read_prices=bool(read))
    trial.setdefault("holdout", None)
    written = trials_mod.append(trials_file, trial)
    try:
        ans = session.rpc("kb_helper_rule_test_finish", {"p_id": req["id"], "p_state": state, "p_result": result,
                                                         "p_trial": trials_mod.db_row(written)})
    except Exception as e:  # noqa: BLE001 - #1596 S6-14: a result the server refuses ends the test, once
        if state != "done" or getattr(e, "status", None) == 0:
            raise  # the network: the request stays running and is taken again (attempt 2) after six hours
        missing = f"the server refused the result ({str(e)[:300]})"
        log(f"rule tests: {name} (request {req['id']}) {missing}")
        state, result = "could_not_run", {"missing": missing, "tested_on": datetime.now(UTC).date().isoformat()}
        # the result was seen here, so the row still counts one configuration (0082 allows 1)
        ans = session.rpc("kb_helper_rule_test_finish", {
            "p_id": req["id"], "p_state": state, "p_result": result,
            "p_trial": trials_mod.db_row({**written, "outcome": "could_not_run", "missing": missing})})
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
