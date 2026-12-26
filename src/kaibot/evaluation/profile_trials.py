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
result carries no gate verdict. Its `outcome` is one plain comparison (Amendment 1 of the addendum): `passed` when the
settings earned more after costs than the same amount held in SPY with its dividends, else `did_not_pass`. The two words
are only the stored codes of migration 0107: neither is a test of skill, and a setup with none ends above SPY about
half the time (engine audit A1-D6). `outcome_text` says it in plain words, and that is what a page shows. It is for
the owner to read; nothing waits for it and nothing refuses because of it (the owner, 22 Dec 2026).

When it may run: never from 20:00 to 21:30 UTC on a trading day, nor from an hour before a session's close to half an
hour after (the engine sends its orders then). A replay starts only when its whole time limit (LIMIT) fits before that
time. On the Mac a replay of this window took 27 to 42 seconds plus about 20 to read the prices (9 Dec 2026), so LIMIT
is a stop for a fault. docs/prereg/addenda/custom_profile_runs.md.

How the test is run is part of the version (0120; Amendment 9 there): `test_years`, `test_costs`, `test_pot`, and
`test_nearby`, which plays at most four slightly different settings after it. Each of those is a trial row of its own;
the result gives their range, never which one did best. No other module reads these settings."""

from __future__ import annotations

import argparse
import json
import signal
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from time import monotonic
from types import SimpleNamespace

import numpy as np
import pandas as pd

from kaibot.evaluation import rule_tests as rt

LABEL = "Custom paper run: not tested"
FAMILY = "custom"
OUTCOME_TEXT = {
    "passed": "Ended above the same amount held in SPY, after costs. Not a test of skill: luck alone does this about "
              "half the time.",
    "did_not_pass": "Ended at or below the same amount held in SPY, after costs. Not a test of skill."}
EXPLORATORY = "the stocks were picked by hand, knowing how they did: past prices cannot say whether that works again"
LIMIT = timedelta(minutes=15)  # one replay, prices included; past it: could_not_run
CLOSE_BEFORE, CLOSE_AFTER = timedelta(minutes=60), timedelta(minutes=30)
QUIET_UTC = (time(20, 0), time(21, 30))  # Product, 22 Dec 2026, on trading days, summer and winter
SCRIPT = "profile_trials.py"
YEARS = {"2": 2, "5": 5, "all": None}
COSTS = {"low": 0.5, "normal": 1.0, "high": 2.0}  # times cost model v2's spread and impact; fees never change
POT = (1_000, 1_000_000)  # lowest, highest; the steps of 1,000 are the page's, the server saves any number between


@dataclass(frozen=True)
class Options:
    """How a version is tested (Amendment 9). The defaults are the replay as it was before 0120."""
    years: str = "all"
    costs: str = "normal"
    pot: float = 100_000.0
    nearby: bool = False

    def said(self) -> dict:
        return {"years": self.years, "costs": self.costs, "pot": self.pot}


def options(profile) -> Options:
    """The version's test settings; a server from before 0120 has none. Refused (ValueError), never clamped."""
    src = {**profile.effective, **profile.settings}
    d = Options()
    years, costs = src.get("test_years", d.years), src.get("test_costs", d.costs)
    pot, near = src.get("test_pot", d.pot), src.get("test_nearby", d.nearby)
    if not isinstance(years, str) or years not in YEARS:
        raise ValueError(f"test_years={years!r} must be one of {', '.join(YEARS)}")
    if not isinstance(costs, str) or costs not in COSTS:
        raise ValueError(f"test_costs={costs!r} must be one of {', '.join(COSTS)}")
    if isinstance(pot, bool) or not isinstance(pot, int | float) or not POT[0] <= pot <= POT[1]:
        raise ValueError(f"test_pot={pot!r} must be from {POT[0]} to {POT[1]}")
    if not isinstance(near, bool):
        raise ValueError(f"test_nearby={near!r} must be true or false")
    return Options(years, costs, float(pot), near)


def start_of(w0: str, w1: str, years: str) -> str:
    """The window's first day for "how far back": the last n years of w0..w1, never before w0. The end stays."""
    n = YEARS[years]
    if n is None:
        return w0
    after = date.fromisoformat(w1) + timedelta(days=1)
    back = after.replace(year=after.year - n, day=min(after.day, 28) if after.month == 2 else after.day)
    return max(w0, back.isoformat())


def nearby(profile, rule) -> list[tuple[str, float, object]]:
    """The slightly different settings, at most four and in this order (Amendment 9): (setting, its number, the
    profile with it). One setting moves at a time; a number outside its setting's range is left out."""
    names = int(rule.builder.limits.max_names)
    top, keep = rule.strategy.enter_top * 100, rule.strategy.exit_top * 100
    want = [("max_names", min(names - 1, round(names * 0.8)), 1, 50),
            ("max_names", max(names + 1, round(names * 1.25)), 1, 50),
            ("enter_top_pct", round(top * 0.8, 2), 5, 50), ("enter_top_pct", round(top * 1.25, 2), 5, 50)]
    out = []
    for key, v, lo, hi in want:
        if lo <= v <= hi:
            ch = {key: v} if key != "enter_top_pct" or v <= keep else {key: v, "exit_top_pct": v}
            out.append((key, v, replace(profile, settings={**profile.settings, **ch},
                                        effective={**profile.effective, **ch})))
    return out


def not_simulated(settings, effective) -> list[str]:
    """What this replay does not act on (said with the result): what the version sets, and the run end and the daily
    loss cap whenever they are in force, also at the level's own number that nobody typed (R12-APP-2)."""
    from kaibot.engine.profile_rules import NOT_SIMULATED
    from kaibot.engine.run_profile import net_is_off

    own = ("daily_loss_pct", "run_end_pct")
    return sorted({k for k in settings if k in NOT_SIMULATED and k not in own}
                  | {k for k in own if k not in effective or not net_is_off(k, effective[k])})


def keys_of(data, root: Path) -> dict[str, str]:
    """Today's ticker of each index member -> the store key its prices are under in `data`, where the two differ (APP ->
    APP@2026-11-05, BNY -> BK): the owner names stocks by today's ticker."""
    from kaibot.ingest.sp500_pit import Membership

    ms = Membership.load(universe=root / "config" / "universe_history.yaml")
    last, out = data.dates[-1].astype(object), {}
    for key in data.symbols:
        c = ms.company_of_store_key(key, last)
        t = ms.ticker_on(c, ms.today) if c else None
        if t and t != key and t not in data._col:
            out[t] = key
    return out


class TimeUp(Exception):
    """The replay's time limit was reached."""


def next_start(now: datetime) -> datetime:
    """`now` when a replay may start (its whole LIMIT ends before today's quiet time), else when that time is over."""
    from kaibot.ingest.nyse_sessions import ET, close_utc, is_session

    day = now.astimezone(ET).date()
    if not is_session(day):
        return now
    close = close_utc(day)
    fixed = tuple(datetime.combine(day, t, UTC) for t in QUIET_UTC)
    for a, b in sorted((fixed, (close - CLOSE_BEFORE, close + CLOSE_AFTER))):
        if a - LIMIT < now < b:
            now = b
    return now


class Limit:
    """Raises TimeUp in the main thread `seconds` after `start` (the runner's own limit is for the whole job)."""

    def __init__(self, seconds: float) -> None:
        self.seconds, self.on = seconds, threading.current_thread() is threading.main_thread()
        self.was = None

    def start(self) -> None:
        if self.on:
            def up(*_):
                raise TimeUp(f"it took longer than {self.seconds / 60:g} minutes")

            self.was = signal.signal(signal.SIGALRM, up)
            signal.setitimer(signal.ITIMER_REAL, self.seconds)

    def stop(self) -> None:
        if self.on:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, self.was)


def _both(run, data, i0: int, i1: int) -> tuple[pd.Series, pd.Series, np.ndarray, bool, dict]:
    """(the rule's returns, the same amount's in SPY, SPY's own, whether with dividends, the run's series)."""
    s = rt._series(run)
    spy = data.sig_unfilled_c[:, data.spy]
    tr = None if data.spy_tr is None else np.asarray(data.spy_tr[i0:i1 + 1], dtype=float)
    have_tr = tr is not None and bool(np.isfinite(tr).all())
    bench = tr if have_tr else spy[i0:i1 + 1] / spy[i0 - 1:i1] - 1
    # what the same amount held in SPY earned: each session at the share invested at the close before it, cash at 0%
    return s["net"], s["exposure"].shift(1, fill_value=0.0).astype(float) * bench, bench, have_tr, s


def curve(run, data, i0: int, i1: int) -> list[dict]:
    """The rule and the same amount in SPY, both from 100, at each month's last session (for the page to draw)."""
    net, same, *_ = _both(run, data, i0, i1)
    return [{"date": p["date"], "rule": p["rule"], "spy_same_amount": p["spy_same_exposure"]}
            for p in rt._chart(net, same)]


def _evaluate(run, data, i0: int, i1: int) -> dict:
    net, same, bench, have_tr, s = _both(run, data, i0, i1)
    years = max(len(net) / 252, 1e-9)

    def cagr(r) -> float | None:
        total = float((1 + r).prod())
        return rt._f((total ** (1 / years) - 1) * 100) if total > 0 else -100.0

    sd = float(net.std())
    return {"spy_same_amount_cagr_pct": cagr(same), "beat_spy": bool((1 + net).prod() > (1 + same).prod()),
            "spy_with_dividends": have_tr,
            "cagr_pct": cagr(net), "spy_cagr_pct": cagr(bench), "max_drawdown_pct": rt._f(rt._drawdown_pct(net)),
            "spy_same_amount_max_drawdown_pct": rt._f(rt._drawdown_pct(same)),
            "daily_sharpe_ann": rt._f(float(net.mean()) / sd * 252 ** 0.5) if sd > 0 else None,
            "exposure_pct": rt._f(float(s["exposure"].mean()) * 100), "trades": len(run.opened)}


def _run_nearby(prof, rule, plan: Callable, trial: dict, trials_file: Path, seconds: float, log: Callable
                ) -> tuple[dict, list[dict]]:
    """The slightly different settings after the version's own replay: (what the result says of them, their rows).
    Each is logged as soon as it ends; one that fails or the time limit never touches the version's own result."""
    from kaibot.evaluation import trials as trials_mod

    todo, rows, got = nearby(prof, rule), [], []
    out: dict = {"tried": [{"setting": k, "value": v} for k, v, _ in todo]}
    end, late = monotonic() + seconds, False
    for k, (key, value, p) in enumerate(todo, 1):
        row = {**trial, "ts": datetime.now(UTC).isoformat(timespec="seconds"), "n_trials": 1,
               "trial_id": f"{trial['trial_id']}_near{k}", "params": {**trial["params"], "settings": dict(p.settings),
                                         "nearby": {"setting": key, "value": value}}}
        row.pop("metrics", None)
        timer = Limit(max(end - monotonic(), 0.01))
        try:
            timer.start()
            s, row["metrics"] = plan(p)
            timer.stop()
            row["params"]["rule"] = {a: getattr(s, a, v) for a, v in trial["params"]["rule"].items()}
            row["outcome"] = "passed" if row["metrics"]["beat_spy"] else "did_not_pass"
            row["outcome_text"] = OUTCOME_TEXT[row["outcome"]]
            got.append(row["metrics"])
        except Exception as e:  # noqa: BLE001 - a neighbour never costs the version its own result
            timer.stop()
            late = isinstance(e, TimeUp)
            row.update(outcome="could_not_run", missing=f"{type(e).__name__}: {e}"[:400])
            log(f"profile trials: {row['trial_id']}: {row['missing']}")
        rows.append(trials_mod.append(trials_file, row))
        if late:
            break
    out.update(ran=len(got), beat_spy=sum(m["beat_spy"] for m in got))
    for name in ("cagr_pct", "max_drawdown_pct"):
        v = [m[name] for m in got if m[name] is not None]
        out[name] = {"lowest": min(v), "highest": max(v)} if v else None
    if late:
        out["missing"] = "the time for the test was used up"
    return out, rows


def run_one(session, *, data: Path, trials_file: Path, root: Path = rt.ROOT, loader: Callable | None = None,
            minutes: Callable | None = None, gate=None, hold=None, log: Callable = print,
            limit: timedelta = LIMIT) -> dict:
    """Take the oldest queued version and end it as `done` or `could_not_run`. Returns what happened."""
    from kaibot.engine import profile_rules as pr
    from kaibot.engine import run_profile as rp
    from kaibot.evaluation import gate_v3 as g3
    from kaibot.evaluation import holdout, prereg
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
    result = {"label": LABEL, "tested_on": today.date().isoformat(),
              "not_simulated": not_simulated(req["settings"], req["effective"])}
    read = seen = False
    timer = Limit(limit.total_seconds())
    timer.start()
    try:
        if int(req.get("attempt") or 1) > rt.MAX_ATTEMPTS:
            raise rt.CouldNotRun("earlier runs of this replay stopped without an answer; it is not taken again")
        gate, hold = gate or g3.GateV3.load(root), hold or holdout.load(root)
        trial["holdout"] = holdout.stamp(None, hold)
        from kaibot.engine.daily import DailyData, run_daily, sessions_window
        from kaibot.risk.profiles import load_profiles

        prof = rp.parse({**req, "run_id": 0}, 0)
        try:
            opt = options(prof)
        except ValueError as e:
            raise rt.CouldNotRun(f"the test's settings are refused: {e}") from None
        result["options"] = trial["params"]["options"] = opt.said()
        level = str(prof.effective.get("level") or rt.LEVEL)
        pol = load_profiles()[level]
        try:
            (rule,) = pr.profile_rules(prof, (pr.BOOK_RULE,), pol, level, paper=True)  # SimBroker is paper
        except ValueError as e:
            raise rt.CouldNotRun(f"the settings cannot run: {e}") from None
        s = rule.strategy
        trial.update(level=level, rule=s.name)
        trial["params"]["rule"] = {k: getattr(s, k) for k in ("name", "max_names", "enter_top", "exit_top", "atr_risk",
                                                              "market_filter", "cadence", "trend_exit",
                                                              "stop_loss", "take_profit", "weekday", "new_names",
                                                              "stop_swings", "break_even", "trailing_stop", "max_hold",
                                                              "min_hold", "trend_days", "market_days",
                                                              "market_fall", "market_wait", "market_action",
                                                              "market_steps", "rebuy_wait", "stop_part", "profit_part",
                                                              "week_loss", "month_loss", "losing_sales", "orders",
                                                              "size_by", "resize_off",
                                                              "max_traded")}
        if s.name == pr.OWN_RULE:
            trial["params"]["rule"].update(signals=list(s.signal_keys), weights=list(s.weights), score=s.score,
                                           checks=dict(s.checks), checks_needed=s.checks_needed)
        try:  # the rule itself is pre-registered, the variant is the addendum's; own_rule is all addendum
            if s.name == pr.OWN_RULE:
                trial["params"]["addendum_sha256"] = prereg.require_addendum(pr.OWN_RULE, root)
            else:
                trials_mod.guard(s.name, root)
        except (prereg.PreregError, SystemExit) as e:
            raise rt.CouldNotRun(f"the rule is not registered: {e}") from None
        w0, w1 = rt.window(gate, hold)
        try:
            if holdout.check(w1, script=SCRIPT, rule=name, data=data, root=root, holdout=hold) is not None:
                raise holdout.HoldoutError("a Custom replay never reads the hold-out")
        except holdout.HoldoutError as e:
            raise rt.CouldNotRun(f"the window reaches the hold-out: {e}") from None
        w0 = start_of(w0, w1, opt.years)
        load = loader or rt.default_loader(data, root / "config" / "universe_history.yaml")
        read = True
        try:
            market, _ = load(SimpleNamespace(universe_kind="sp500", symbols=()),
                             f"{int(w0[:4]) - rt.HISTORY_YEARS}{w0[4:]}", w1)
        except SystemExit as e:
            raise rt.CouldNotRun(f"the prices could not be read: {e}") from None
        whole = DailyData.from_market(market)
        whole.notes["key_of"] = keys_of(whole, root)
        try:
            dd = pr.profile_view(prof, whole)
        except ValueError as e:
            raise rt.CouldNotRun(str(e)) from None
        if (picked := pr.picked_stocks(prof)) is not None:  # chosen today, played over years they are known to have
            result["hand_picked"] = trial["hand_picked"] = len(picked)  # survived: exploratory, said with the result
            result["exploratory"] = trial["exploratory"] = EXPLORATORY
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

        def play(r):
            return run_daily(r.strategy, dd, pol, i0, i1, builder=r.builder, cost_model=rt.COST_MODEL,
                             execution=execution, cost=COSTS[opt.costs], equity0=opt.pot)

        def plan(p) -> tuple[object, dict]:
            (r,) = pr.profile_rules(p, (pr.BOOK_RULE,), pol, level, paper=True)
            return r.strategy, _evaluate(play(r), dd, i0, i1)

        run = play(rule)
        got = _evaluate(run, dd, i0, i1)
        if not got["spy_with_dividends"]:
            raise rt.CouldNotRun("SPY's prices with dividends are missing, so there is nothing fair to compare with")
        result["outcome"] = "passed" if got["beat_spy"] else "did_not_pass"
        result["outcome_text"] = OUTCOME_TEXT[result["outcome"]]
        window = [str(dd.dates[i0]), str(dd.dates[i1])]
        result.update(got, window={"from": window[0], "to": window[1]}, fill=execution)
        trial.update(n_trials=1, outcome=result["outcome"], outcome_text=result["outcome_text"], window=window,
                     fill=execution, metrics=got,
                     universe_mode="point_in_time", not_simulated=result["not_simulated"])
        result["curve"] = curve(run, dd, i0, i1)
        state = "done"
    except (Exception, SystemExit) as e:  # noqa: BLE001 - any error ends the replay, never a request left running
        why = e.missing if isinstance(e, rt.CouldNotRun) else f"an error stopped the replay ({type(e).__name__}: {e})"
        log(f"profile trials: {tid}: {why}")
        state = "could_not_run"
        result["missing"] = why[:400]
        trial.update(n_trials=int(seen), outcome=state, missing=why[:400], read_prices=read)
    finally:
        timer.stop()
    written = trials_mod.append(trials_file, trial)
    sent = trials_mod.db_row(written)
    if state == "done" and opt.nearby:
        left = limit.total_seconds() - (datetime.now(UTC) - today).total_seconds()
        result["nearby"], rows = _run_nearby(prof, rule, plan, trial, trials_file, left, log)
        sent["more"] = [trials_mod.db_row(r) for r in rows]
    session.rpc("kb_helper_profile_trial_finish", {"p_id": req["id"], "p_state": state, "p_result": result,
                                                   "p_trial": sent})
    log(f"profile trials: {tid} {state}")
    return {"status": state, "id": req["id"], "trial_id": tid}


def main(argv: list[str] | None = None, helper_factory: Callable | None = None) -> int:
    from kaibot.common.helper_session import TRY_AGAIN_RC, HelperError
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
        now = datetime.now(UTC)
        if (at := next_start(now)) > now:
            print(f"profile trials: nothing starts around the close; the next may start at {at:%H:%M} UTC")
            if not out:
                return TRY_AGAIN_RC  # audit 8 O8-7: 0 would spend the job without a look at the queue
            break
        try:
            out.append(run_one(session, data=rt.ROOT / "data", trials_file=trials_mod.registry_file(rt.ROOT)))
        except HelperError as e:
            if out or not e.missing_function:
                raise
            print(f"profile trials: the database has no such function yet (migration 0107); the job waits: {e}")
            return TRY_AGAIN_RC
        if out[-1]["status"] == "idle":
            break
    print(json.dumps(out, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
