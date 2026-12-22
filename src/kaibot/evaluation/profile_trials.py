"""M38 B5 (#1909, decision 31 guardrail 6): one replay, and one trial row, per saved version of a Custom profile.

    python -m kaibot.evaluation.profile_trials            # take and run the oldest queued version, if any
    python -m kaibot.evaluation.profile_trials --max 3

A research-runner job, like `evaluation/rule_tests.py`: it signs in as the helper, starts no engine and takes no
lease. The version's rules, book and stocks are `engine/profile_rules.py`'s, as on paper; the account is
`engine/daily.run_daily` with SimBroker (the one decision core) at cost model v2, over gate v3's research window. The
hold-out is never read (`holdout.check`; no opening is ever passed).

The row (data/trials.jsonl, then kaibot.trial_registry through migration 0107): `strategy` custom_profile_<id>,
`family` custom, `variant` config_replay, `n_trials` 1. It belongs to no family of config/gate_v3.yaml, so it never
raises a rule's luck bar, and a config_replay row is never eligible for a verdict (`trials.verdict_eligible`). The
result carries no verdict: "Custom paper run: not tested". docs/prereg/addenda/custom_profile_runs.md."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

from kaibot.evaluation import rule_tests as rt

LABEL = "Custom paper run: not tested"
FAMILY = "custom"
SCRIPT = "profile_trials.py"


def not_simulated(settings) -> list[str]:
    """What the version sets that this replay does not act on (said with the result)."""
    from kaibot.engine.profile_rules import NOT_SIMULATED

    return sorted(k for k in settings if k in NOT_SIMULATED)


def _evaluate(run, data, i0: int, i1: int) -> dict:
    s = rt._series(run)
    net = s["net"]
    years = max(len(net) / 252, 1e-9)
    spy = data.sig_unfilled_c[:, data.spy]
    tr = data.spy_tr
    bench = tr[i0:i1 + 1] if tr is not None else spy[i0:i1 + 1] / spy[i0 - 1:i1] - 1

    def cagr(r) -> float | None:
        total = float((1 + r).prod())
        return rt._f((total ** (1 / years) - 1) * 100) if total > 0 else -100.0

    sd = float(net.std())
    return {"cagr_pct": cagr(net), "spy_cagr_pct": cagr(bench), "max_drawdown_pct": rt._f(rt._drawdown_pct(net)),
            "daily_sharpe_ann": rt._f(float(net.mean()) / sd * 252 ** 0.5) if sd > 0 else None,
            "exposure_pct": rt._f(float(s["exposure"].mean()) * 100), "trades": len(run.opened)}


def run_one(session, *, data: Path, trials_file: Path, root: Path = rt.ROOT, loader: Callable | None = None,
            minutes: Callable | None = None, gate=None, hold=None, log: Callable = print) -> dict:
    """Take the oldest queued version and end it as `done` or `could_not_run`. Returns what happened."""
    from kaibot.engine import profile_rules as pr
    from kaibot.engine import run_profile as rp
    from kaibot.evaluation import gate_v3 as g3
    from kaibot.evaluation import holdout
    from kaibot.evaluation import trials as trials_mod

    req = session.rpc("kb_helper_profile_trial_next", {})
    if not req:
        log("profile trials: the queue is empty")
        return {"status": "idle"}
    name, tid = f"custom_profile_{req['profile_id']}", f"custom_profile_{req['profile_id']}_v{req['version']}"
    today = datetime.now(UTC)
    trial = {"ts": today.isoformat(timespec="seconds"), "trial_id": tid, "strategy": name, "family": FAMILY,
             "variant": trials_mod.CONFIG_REPLAY, "label": LABEL, "primary": False, "cost_model": rt.COST_MODEL,
             "code_sha": rt._code_sha(root), "params": {"kind": "run_profile", "profile_id": req["profile_id"],
                                                        "version": req["version"], "settings": req["settings"]}}
    result = {"label": LABEL, "tested_on": today.date().isoformat(), "not_simulated": not_simulated(req["settings"])}
    read = seen = False
    try:
        if int(req.get("attempt") or 1) > rt.MAX_ATTEMPTS:
            raise rt.CouldNotRun("earlier runs of this replay stopped without an answer; it is not taken again")
        gate, hold = gate or g3.GateV3.load(root), hold or holdout.load(root)
        trial["holdout"] = holdout.stamp(None, hold)
        from kaibot.engine.daily import DailyData, run_daily, sessions_window
        from kaibot.risk.profiles import load_profiles

        prof = rp.parse({**req, "run_id": 0}, 0)
        level = str(prof.effective.get("level") or rt.LEVEL)
        pol = load_profiles()[level]
        try:
            (rule,) = pr.profile_rules(prof, (pr.BOOK_RULE,), pol, level, paper=True)  # SimBroker is paper
        except ValueError as e:
            raise rt.CouldNotRun(f"the settings cannot run: {e}") from None
        s = rule.strategy
        trial.update(level=level, rule=s.name)
        trial["params"]["rule"] = {k: getattr(s, k) for k in ("name", "max_names", "enter_top", "exit_top", "atr_risk",
                                                              "market_filter", "cadence", "trend_exit")}
        trials_mod.guard(s.name, root)  # the rule itself is pre-registered; the variant is the addendum's
        w0, w1 = rt.window(gate, hold)
        try:
            if holdout.check(w1, script=SCRIPT, rule=name, data=data, root=root, holdout=hold) is not None:
                raise holdout.HoldoutError("a Custom replay never reads the hold-out")
        except holdout.HoldoutError as e:
            raise rt.CouldNotRun(f"the window reaches the hold-out: {e}") from None
        load = loader or rt.default_loader(data, root / "config" / "universe_history.yaml")
        read = True
        try:
            market, _ = load(SimpleNamespace(universe_kind="sp500", symbols=()),
                             f"{int(w0[:4]) - rt.HISTORY_YEARS}{w0[4:]}", w1)
        except SystemExit as e:
            raise rt.CouldNotRun(f"the prices could not be read: {e}") from None
        whole = DailyData.from_market(market)
        try:
            dd = pr.profile_view(prof, whole)
        except ValueError as e:
            raise rt.CouldNotRun(str(e)) from None
        if pr.chosen_stocks(prof)[0] is not None:
            # the sectors are today's: a past member without one is left out, which is said, not guessed
            lost = int(sum(whole.ok[:, j].any() and not whole.sector.get(x) for j, x in enumerate(whole.symbols)))
            result["stocks_without_a_sector_left_out"] = trial["no_sector"] = lost
        i0, i1 = sessions_window(dd, w0, w1)
        i0 = max(i0, s.warmup, 1)
        if i1 - i0 + 1 < 60:
            raise rt.CouldNotRun("not enough history for the rule's signals")
        execution = "near_close"
        try:
            p, v, notes = (minutes or rt.default_minutes(data))(dd, str(dd.dates[i1]))
            if (notes or {}).get("symbols_with_minutes"):
                dd, execution = dd.with_1550(p, v), "at_1550"
        except (OSError, ValueError) as e:
            log(f"profile trials: no 15:50 prices ({type(e).__name__}: {e})")
        seen = True
        run = run_daily(s, dd, pol, i0, i1, builder=rule.builder, cost_model=rt.COST_MODEL, execution=execution)
        got = _evaluate(run, dd, i0, i1)
        window = [str(dd.dates[i0]), str(dd.dates[i1])]
        result.update(got, window={"from": window[0], "to": window[1]}, fill=execution)
        trial.update(n_trials=1, outcome="done", window=window, fill=execution, metrics=got,
                     universe_mode="point_in_time", not_simulated=result["not_simulated"])
        state = "done"
    except Exception as e:  # noqa: BLE001 - any error ends the replay, never a request left running
        why = e.missing if isinstance(e, rt.CouldNotRun) else f"an error stopped the replay ({type(e).__name__}: {e})"
        log(f"profile trials: {tid}: {why}")
        state = "could_not_run"
        result["missing"] = why[:400]
        trial.update(n_trials=int(seen), outcome=state, missing=why[:400], read_prices=read)
    written = trials_mod.append(trials_file, trial)
    session.rpc("kb_helper_profile_trial_finish", {"p_id": req["id"], "p_state": state, "p_result": result,
                                                   "p_trial": trials_mod.db_row(written)})
    log(f"profile trials: {tid} {state}")
    return {"status": state, "id": req["id"], "trial_id": tid}


def main(argv: list[str] | None = None, helper_factory: Callable | None = None) -> int:
    from kaibot.evaluation import trials as trials_mod

    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--max", type=int, default=1, help="at most this many versions, one after the other (1 to 5)")
    a = ap.parse_args(argv)
    if not 1 <= a.max <= 5:
        raise SystemExit("--max: 1 to 5")
    if helper_factory is None:
        from kaibot.common.helper_session import HelperSession, helper_env
        from kaibot.engine.config import DEFAULT_SUPABASE_URL

        env = helper_env()
        if env is None:
            raise SystemExit("no helper.env (docs/ops/helper_role.md): the replays sign in as the helper")
        session = HelperSession.from_env(env, DEFAULT_SUPABASE_URL)
    else:
        session = helper_factory()
    out = []
    for _ in range(a.max):
        out.append(run_one(session, data=rt.ROOT / "data", trials_file=trials_mod.registry_file(rt.ROOT)))
        if out[-1]["status"] == "idle":
            break
    print(json.dumps(out, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
