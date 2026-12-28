"""Side runs (M38 B6, issue #1910; decision 31 G2): every active side run's new sessions, played each evening through
the one decision core on `SimBroker`. A side run is SIMULATED: nothing of it is sent to Alpaca.

    python -m kaibot.evaluation.side_runs              # plays and records every finished session not recorded yet
    python -m kaibot.evaluation.side_runs --dry-run    # plays them, records nothing

A research-runner job (ops/runner/allowed.yaml: that entry is its own pull request, for QA-Ops and the owner). It is
outside `src/kaibot/engine/`, the engine never imports it, it starts no engine, takes no lease, holds no broker key and
builds no broker: `engine.daily.run_daily` makes its own `SimBroker`. It signs in as the helper (helper.env,
docs/ops/helper_role.md; never the service key) and writes only through migration 0108's functions.

One session of one side run:
1. the profile version in force at that session's 09:30 ET open, as the engine reads it (`engine/run_profile`), turned
   into the rule, its book and the stocks it may hold by the live path's own functions (`engine/profile_rules`);
2. the daily view of that evening from the live engine's own point-in-time loader (`live_daily.StoreLoader`: rows up to
   that close, available by now, the integrity gate). A missed evening is played later on the view of ITS session,
   oldest first; a session whose prices are not ready stops every later one;
3. `run_daily` for that one session, resumed from the recorded book (tests/unit/test_run_daily_resume.py: identical to
   one continuous run), with the paper account's fill model: near-close orders at 15:50 ET filled at the closing
   print, cost model v1, the replay scripts/tracking_report.py sets against the paper record;
4. the decision for the next session (`decide_after_close`), with the live path's two adjustments: a held name outside
   the view is sold, one whose prices failed the check tonight, or whose split is in dispute, is kept (the owner's own
   exits still judge the second);
5. the run end (`gate.book_run_ended`) on the close: the book is sold at the next session's close and the run ends.
   (The live engine checks it each minute and sells at once: a side run's exit is a session later.)
The session is recorded once, in order (0108 refuses anything else); a repeat changes nothing.

The daily loss cap (every profile has one: the level's, or Custom's own) stops new buys for the day. The main run checks
it every minute; a side run knows opens and closes. A book that opens past the cap buys nothing that day, as the main
run would. A cap passed only later in the day is not acted on (the close is not known at 15:50): the day's buys stand
and each says so in the ledger (`MAYBE_STOPPED`).

Refused, never guessed: a profile that saves a setting this module does not simulate; another rule while the book still
holds the old rule's stocks (as the live engine: start a new run). A run that holds stocks is still played then: the
last version that was in force keeps its stops, exits and limits, and nothing is bought. Also refused: a Flexible
session without the market filter before
the registry holds the `trend_momentum~nofilter` trial row (0108 checks it too). A Custom run never waits for a test on
past prices, missing, skipped or failed (the owner, 22 Dec 2026).

The hold-out (config/holdout.yaml): these sessions are inside it. A side run only ever plays sessions that opened
after it was started, so it reads no history it could have been chosen on, but it is a rule's performance on held-back
days. So the job asks `holdout.check` like every other run that reads them, under the opening `OPENING` (purpose
`side_run`, Product, 22 Dec 2026): forward from the run's own start only (`play` refuses any earlier session), and the
results are "simulated, not tested": never evidence that a rule passed, never in the trial registry, never a go/no-go
number. Without the opening the job stops before it reads a price.

Prices that are not in yet (audit 8, D8-5): while the newest finished session is missing from the store, or the store is
held for a person's check, the job plays nothing, reads nothing and ends with exit code 75: the runner starts it again
at its next tick, and the session is played once, when the prices are there. Past 03:30 ET, or held, each waiting run
says why on its page. When the opening's reads are used up, every waiting run says that (D8-8).

A split listed late (R21-ENGINE-1): a held stock whose price moved like a split in the session to play, with none in the
corporate-actions table, stops the run there with a note while the main run's gate would keep that stock too
(`SPLIT_HOLD_SESSIONS` sessions). Once it is listed (or confirmed as a real move) the missed evenings are played in
order. After those sessions the step is played as a real price change, and the run says so from then on
(`state["unlisted"]`). A stock only about to be bought is left out that evening. A dividend, or a split too small to
show in the price, that is listed after its session was played is never booked.

Not modelled: the pre-open review, live quotes, filing flags, halts, unfilled paper orders, spin-off shares, and what
the main run's daily-data checks block (`ingest/entry_checks`, docs/ops/failsafe.md): every buy while SPY's bar is
missing or wrong, the index change log is too old or members have no prices; a buy of a stock with a stale or wrong
bar, a split the table lacks, or an announced corporate action (`engine/corp_guard`). The main run may therefore have
bought less than its side run (D8-12). No trial is
logged: a side run tests nothing (its profile's trial is logged when the version is saved, #1909) and its numbers are
never a rule's verdict.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np

from kaibot.engine import profile_rules as pr
from kaibot.engine import run_profile as rp
from kaibot.engine.daily import (
    FILL_SESSIONS,
    DailyData,
    DayPlan,
    DayPosition,
    DayState,
    decide_after_close,
    price_exits,
    run_daily,
)
from kaibot.engine.owner_limits import Past, split_exits
from kaibot.engine.profile_limits import nets_refusal, relaxed_refusal
from kaibot.ingest.entry_checks import SPLIT_HOLD_SESSIONS
from kaibot.risk.gate import CUSTOM_BOOK_KEYS, book_run_ended

ROOT = Path(__file__).resolve().parents[3]
RULE = "trend_momentum"  # every profile's rule unless a Custom one names another (#1909)
OPENING = "side_runs.forward"  # config/holdout.yaml, purpose `side_run`: Product's decision, not this module's
LABEL = "simulated, not tested"  # what every result of a side run is called (the opening's condition)
SCRIPT = "side_runs.py"
FEW_READS = 10  # D8-8: from here on each job's output says how many evenings the opening still allows
USED_UP = ("side runs stand still: all the evenings they were allowed to play are used. A new permission must be added "
           "(Product); the missing days are then played")
NOT_ALLOWED = "side runs stand still: reading the newest prices is not allowed for them right now"
SIMULATED = frozenset({"level", "market_filter", "rule", "daily_loss_pct", *CUSTOM_BOOK_KEYS, *pr.RULE_FIELDS,
                       *pr.UNIVERSE_FIELDS, *pr.SIGNAL_FIELDS})
# settings about the venue, the Mac or a send pass: a simulation has none of them, so either value plays the same
NO_VENUE = frozenset({"pass_cap", "net_auto_halts", "net_failsafe_stops", "net_watchdog", "net_deadman",
                      "preopen_review"})
NOT_TRADING = rp.NOT_TRADING  # Custom: whether and how a saved version is tested, and the messages; no trade changes
MAX_SESSIONS = 10  # catch-up a job plays at most (about a minute each); the next evening goes on. Only sessions that
# a run played count: a run that waits every evening keeps its old ones and must not use up the others' (R12-APP-1)
CLOSE_BEFORE, CLOSE_AFTER = timedelta(minutes=60), timedelta(minutes=30)  # winter: 20:00 to 21:30 UTC
STATE_VERSION = 1
NOT_IN_VIEW = "not_in_daily_view"
RUN_END = "run_end"
MAYBE_STOPPED = "buy (the daily loss cap was passed by the close: the main run may not have bought)"
SPLIT_STEP = re.compile(r" (\d{4}-\d\d-\d\d) split_not_applied:")  # the session in the gate's reason (`split_holds`)


class Refused(Exception):
    """This side run cannot be played as its profile says; the message is shown on the dashboard."""


# ---------------------------------------------------------------- the profile


def version_at(run: Mapping, opens: datetime) -> Mapping:
    """The profile version in force at a session's open (the last one saved by then)."""
    got = [v for v in run["versions"] if datetime.fromisoformat(str(v["created_at"])) <= opens]
    if not got:
        raise Refused("no profile version was saved before the session's open")
    return max(got, key=lambda v: int(v["version"]))


def rule_for(run: Mapping, version: Mapping, nofilter_trial: object):
    """(the live rule with its book, the policy, the profile) of one version, or Refused."""
    from kaibot.risk.profiles import load_profiles

    p = rp.parse({**version, "run_id": run["id"], "profile_id": run["profile_id"], "kind": run["kind"]}, run["id"])
    base = version.get("defaults") or {}
    unknown = sorted(k for k, v in p.settings.items()
                     if k not in SIMULATED | NO_VENUE | NOT_TRADING and not (k in base and base[k] == v))
    if unknown:
        raise Refused(f"side runs do not simulate {', '.join(unknown)} yet")
    if p.filter_off() and not p.custom and nofilter_trial is not True:  # Custom: no test ever blocks it (the owner)
        raise Refused("waits for the test of the rule without the market filter (trend_momentum~nofilter)")
    level = str(p.effective.get("level") or "")
    pols = load_profiles()
    if level not in pols:
        raise Refused(f"unknown level {level!r}")
    try:  # paper=True: `play` checks the venue it really ran on (SimBroker) with the engine's own test
        (rule,) = pr.profile_rules(p, (RULE,), pols[level], level, paper=True, nets_off=p.engine_nets_off())
    except ValueError as e:
        raise Refused(f"the profile's settings are refused: {e}") from None
    return rule, pols[level], p


def own_exits(run: Mapping) -> bool:
    """Whether a version of the run has an exit of the owner's own that looks back to the buy."""
    keys = [k for k, *_ in pr.PRICE_EXITS if k != "min_hold_days"]
    return any((v.get("settings") or {}).get(k) is not None for v in run["versions"] for k in keys)


def loss_cap(profile: rp.RunProfile, pol) -> float | None:
    """The day's loss, in percent, at which the run stops buying (None: Custom switched it off): `Engine.daily_loss_cap`
    without the owner config, which is the main run's."""
    is_set, own = pr.daily_loss(profile)
    return own if is_set else float(pol.max_daily_loss_pct)


# ---------------------------------------------------------------- the book between two evenings, as JSON
# (lists of pairs where the order matters: Postgres does not keep an object's key order)


def state_json(st: DayState, *, rule: str, version: int, peak: float, ending: bool, keys: Mapping[str, str],
               idle: Mapping[str, int]) -> dict:
    from kaibot.engine.live_daily import target_to_json

    return {"v": STATE_VERSION, "rule": rule, "version": version, "equity": st.equity, "cash": st.cash,
            "positions": [{**asdict(p), "entry": str(p.entry)} for p in st.positions],
            "target": target_to_json(st.target), "pending": [[s, w] for s, w in st.pending.items()],
            "plan": None if st.plan is None else {
                "session": str(st.plan.session), "targets": [list(t) for t in st.plan.targets],
                "base": [[s, q] for s, q in st.plan.base.items()],
                "ended": [[s, w] for s, w in st.plan.ended.items()]},
            "part_sales": [[s, list(x)] for s, x in st.part_sales.items()],
            "past": None if st.past is None else asdict(st.past),
            "peak": peak, "ending": ending, "keys": dict(keys), "idle": dict(idle)}


def state_from(d: Mapping) -> DayState:
    from kaibot.engine.live_daily import target_from_json

    if d.get("v") != STATE_VERSION:
        raise Refused(f"the recorded book has version {d.get('v')!r}, this job reads {STATE_VERSION}")
    pl, past = d.get("plan"), d.get("past")
    return DayState(float(d["equity"]), float(d["cash"]),
                    tuple(DayPosition(**{**p, "entry": date.fromisoformat(p["entry"])}) for p in d["positions"]),
                    target_from_json(d.get("target")), dict(d.get("pending") or []),
                    None if pl is None else DayPlan(date.fromisoformat(pl["session"]),
                                                    tuple((s, int(q), p) for s, q, p in pl["targets"]),
                                                    dict(pl["base"]), dict(pl["ended"])),
                    part_sales=dict(d.get("part_sales") or []),
                    past=past and Past(past["amount"], tuple((s, v) for s, v in past["closes"]),
                                       tuple((s, sym, v) for s, sym, v in past["sales"])))


def renamed(st: DayState, names: Mapping[str, str]) -> DayState:
    """The book with old tickers replaced by their company's ticker of today (`names`: old -> new)."""
    def m(d: Mapping) -> dict:
        return {names.get(k, k): v for k, v in d.items()}

    tl = st.target
    if tl is not None:
        # the lists too (audit 8, round 7): `runs_on` keeps a part sale's rest as it is (engine/daily.builder_sizing)
        f = tl.features
        lists = {k: [names.get(s, s) for s in f[k]] for k in ("runs_on", "keep", "buy") if f.get(k)}
        tl = replace(tl, weights=m(tl.weights), features={**f, **lists, "sell": m(f.get("sell") or {})})
    pl = st.plan
    if pl is not None:
        pl = replace(pl, targets=tuple((names.get(s, s), q, p) for s, q, p in pl.targets), base=m(pl.base),
                     ended=m(pl.ended))
    return replace(st, positions=tuple(replace(p, symbol=names.get(p.symbol, p.symbol)) for p in st.positions),
                   target=tl, pending=m(st.pending), plan=pl, part_sales=m(st.part_sales),
                   past=st.past and replace(st.past, sales=tuple((d, names.get(s, s), v) for d, s, v in st.past.sales)))


def with_columns(data: DailyData, symbols: Sequence[str]) -> DailyData:
    """`data` with a column without any bar for each symbol it lacks: never tradable, never a member. A holding (or
    a target) the evening's view dropped keeps its last mark and its orders find no bar, instead of a KeyError."""
    import copy

    new = [s for s in dict.fromkeys(symbols) if s not in data._col]
    if not new:
        return data
    out, shape = copy.copy(data), (len(data.dates), len(data.symbols))
    for k, a in vars(data).items():
        if isinstance(a, np.ndarray) and a.shape == shape:
            fill = np.nan if a.dtype.kind == "f" else 0
            setattr(out, k, np.hstack([a, np.full((shape[0], len(new)), fill, dtype=a.dtype)]))
    out.symbols = [*data.symbols, *new]
    out._col = {s: j for j, s in enumerate(out.symbols)}
    return out


# ---------------------------------------------------------------- one session


def split_steps(data: DailyData) -> dict[str, date]:
    """The stocks the gate keeps tonight for a split-sized step no split explains -> the session of that step."""
    got = {s: SPLIT_STEP.search(why) for s, why in data.dropped.items()}
    return {s: date.fromisoformat(m[1]) for s, m in got.items() if m}


def not_bought(st: DayState, out: Sequence[str]) -> DayState:
    """`st` without the buys of the stocks in `out` that it was about to make (none of them is held)."""
    tl, pl = st.target, st.plan
    if tl is not None:
        tl = replace(tl, weights={s: w for s, w in tl.weights.items() if s not in out})
    if pl is not None:
        pl = replace(pl, targets=tuple(t for t in pl.targets if t[0] not in out))
    return replace(st, target=tl, plan=pl)


def _num(x, digits: int = 6) -> float | None:
    if x is None:
        return None
    v = float(x)
    if not math.isfinite(v):
        raise ValueError("a figure of the session is not a number")
    return round(v, digits)


def ledger_rows(booked: Sequence[tuple[str, dict]], trades, shares: Mapping[str, float],
                bought: str = "buy") -> list[dict]:
    """The session's ledger entries as 0108 stores them. `shares`: held before the session (a dividend's cash,
    a split's fraction).
    `bought`: what a purchase's row says."""
    pnl: dict[tuple[str, str], list[float]] = {}
    for t in trades:
        pnl.setdefault((t.symbol, t.reason), []).append(float(t.pnl))
    out = []
    for kind, e in booked:
        if kind == "fill":
            q, px, fees = float(e["qty"]), float(e["px"]), float(e.get("fees") or 0.0)
            got = pnl.get((e["symbol"], e["reason"])) if e["side"] == "sell" else None
            why = e.get("reason")
            cash = (q if e["side"] == "sell" else -q) * px - fees
            out.append({"kind": "fill", "symbol": e["symbol"], "side": e["side"], "qty": _num(q), "price": _num(px),
                        "fees": _num(fees), "amount_usd": _num(cash),
                        "pnl_usd": _num(got.pop(0)) if got else None,
                        "reason": bought if e["side"] == "buy" else str(why)})
        elif kind == "dividend":
            q = float(shares.get(e["symbol"], 0.0))
            out.append({"kind": "dividend", "symbol": e["symbol"], "qty": _num(q), "price": _num(e["per_share"]),
                        "amount_usd": _num(q * float(e["per_share"])), "reason": "dividend"})
        elif kind == "split":
            # the run's book is whole shares: a fraction is paid out in cash at the entry's price (engine/daily);
            # audit 8 round 4: without it the entries did not add up to the day's cash
            exact = float(shares.get(e["symbol"], 0.0)) * float(e["ratio"])
            frac = max(0.0, exact - math.floor(exact + 1e-9))
            paid = frac * float(e["price"]) if frac > 1e-9 and e.get("price") is not None else None
            out.append({"kind": "split", "symbol": e["symbol"], "qty": _num(e["ratio"]),
                        "price": _num(e.get("price")), "amount_usd": _num(paid), "reason": "split"})
    return out


def _last_version(run: Mapping, old: Mapping) -> Mapping | None:
    """The version the recorded book was last played with (a book from before it was recorded: the version in force at
    the last recorded session)."""
    from kaibot.ingest.nyse_sessions import open_utc

    if old.get("version") is not None:
        return next((v for v in run["versions"] if int(v["version"]) == int(old["version"])), None)
    return version_at(run, open_utc(date.fromisoformat(str(run["last_session"])))) if run.get("last_session") else None


def _in_force(run: Mapping, version: Mapping, nofilter_trial: object, data: DailyData, old: Mapping,
              st: DayState | None):
    """`rule_for` and the view of the stocks the version may hold, or Refused: also another rule than the one whose
    stocks the run still holds (each rule manages its own, #1909)."""
    rule, pol, profile = rule_for(run, version, nofilter_trial)
    try:
        data = pr.profile_view(profile, data)
    except ValueError as e:
        raise Refused(f"the profile's stocks are refused: {e}") from None
    if st is not None and st.positions and old.get("rule", RULE) != rule.name:
        raise Refused(f"still holds {old.get('rule', RULE)}'s stocks: start a new side run to change the rule")
    return rule, pol, profile, data


def play(run: Mapping, day: date, nxt: date, data: DailyData, nofilter_trial: object,
         newest: date | None = None) -> dict:
    """Session `day` of one side run: {"day", "ledger", "state", "end", "note"}, the first four as
    `kb_helper_side_run_record` takes them.
    `data`: the view of that evening, its last row is `day`. `newest`: the last session the store has prices of (None:
    `day`), for how long a split may still be listed. Pure: no network, no file, no clock."""
    from kaibot.engine.live_daily import held_in_doubt, kept_held, sold_outside
    from kaibot.ingest.nyse_sessions import open_utc, sessions

    i = data.index_of(day)
    if i != len(data.dates) - 1:
        raise ValueError(f"the view ends {data.dates[-1]}, not {day}: nothing after the session is read")
    if open_utc(day) <= datetime.fromisoformat(str(run["created_at"])):  # the opening's condition: forward only
        raise ValueError(f"{day} opened before this side run was started: an earlier session is never played")
    version = version_at(run, open_utc(day))
    amount = float(run["amount_usd"])
    old = run.get("state") or {}
    st = state_from(old) if old else None
    refused, now = None, int(version["version"])
    try:
        rule, pol, profile, data = _in_force(run, version, nofilter_trial, data, old, st)
    except Refused as e:  # as the live engine (`Engine._last_in_force`): the held stocks keep their stops and exits
        # Custom only: no other kind has stops of its own, and 0108 records no filter-off version without its trial
        was = _last_version(run, old) if run["kind"] == "custom" and st is not None and st.positions else None
        if was is None or int(was["version"]) == int(version["version"]):
            raise
        refused = (f"version {version['version']} is not used: {e}. Until then nothing is bought, and version "
                   f"{was['version']}'s stops, exits and limits hold")
        version = was
        rule, pol, profile, data = _in_force(run, version, nofilter_trial, data, old, st)
    if st is not None and old.get("rule", RULE) != rule.name:
        st = replace(st, target=None, plan=None, pending={},  # nothing the old rule decided is bought
                     part_sales={}, past=st.past and replace(st.past, sales=()))
    keys, idle = dict(old.get("keys") or {}), dict(old.get("idle") or {})
    ticker_key = data.notes.get("ticker_key") or {}
    moved: list[dict] = []
    if st is not None:  # a company that changed its ticker overnight: the same store key under another name
        by_key = {k: t for t, k in ticker_key.items()}
        # by the key, also when another company has the old ticker tonight (audit 8, round 7)
        names = {p.symbol: by_key[keys[p.symbol]] for p in st.positions
                 if keys.get(p.symbol) in by_key and ticker_key.get(p.symbol) != keys[p.symbol]}
        if len({names.get(p.symbol, p.symbol) for p in st.positions}) < len(st.positions):
            raise ValueError(f"two holdings would share one ticker after a change ({names}): not played")
        if names:
            st = renamed(st, names)
            idle = {names.get(s, s): n for s, n in idle.items()}
            moved = [{"kind": "symbol_change", "symbol": new, "reason": f"was {was}"} for was, new in names.items()]
    wanted = [] if st is None else [*(p.symbol for p in st.positions), *(st.target.weights if st.target else {}),
                                    *(s for s, _, _ in (st.plan.targets if st.plan else ()))]
    steps, unlisted, left_out = split_steps(data), dict(old.get("unlisted") or {}), []
    if st is not None and steps:
        # held over the step; one bought in that session or later was bought at the new price
        over = {p.symbol: steps[p.symbol] for p in st.positions if p.symbol in steps and p.entry < steps[p.symbol]}
        new = sorted(s for s, d in over.items() if d == day)
        if new and len(sessions(day, newest or day)) <= SPLIT_HOLD_SESSIONS:  # as long as the gate keeps it
            raise Refused(f"waits: on {day} the price of {', '.join(new[:5])}{' and others' if len(new) > 5 else ''} "
                          "moved as in a share split, but no split is listed yet. The missed evenings are played in "
                          f"order once that is clear, or after {SPLIT_HOLD_SESSIONS} trading days")
        unlisted = {**{s: str(d) for s, d in over.items()}, **unlisted}  # the first one counts: wrong from there on
        held_now = {p.symbol for p in st.positions}
        due_buys = st.target.weights if st.target else [
            s for s, q, _ in (st.plan.targets if st.plan else ()) if q > 0 and s not in st.plan.ended]
        left_out = sorted({s for s in due_buys if steps.get(s) == day and s not in held_now})
        if left_out:
            st = not_bought(st, left_out)
    known = set(data._col)
    view = with_columns(data, wanted)
    before = {} if st is None else {p.symbol: p.qty for p in st.positions}
    cap = loss_cap(profile, pol)
    r = run_daily(rule.strategy, view, pol, i, i, equity0=amount, builder=rule.builder, resume=st, keep_open=True,
                  daily_loss_pct=cap, buys=refused is None)
    why = relaxed_refusal(rule.builder.limits, r.broker) or nets_refusal(rule.nets_off, r.broker)
    if why:  # never: run_daily's venue is SimBroker
        raise Refused(why)
    if r.refused:
        raise ValueError(f"the simulated venue and the ledger disagree: {r.refused[0][1]}")
    row, st = r.book.daily[-1], r.state
    passed = cap is not None and st.equity <= float(row["start"]) * (1 - cap / 100)
    ledger = moved + ledger_rows(r.booked, r.book.trades, before, MAYBE_STOPPED if passed else "buy")
    note = f"no buys on {day}: the book opened past its daily loss cap ({cap:g}%)" if r.loss_stops else None
    said = [refused or note]
    if left_out:
        said.append(f"not bought on {day}: {', '.join(left_out)} (the price moved as in a share split, but none is "
                    "listed)")
    if unlisted:  # said for good: the recorded figures stay as they are
        said.append(f"{', '.join(f'{s} ({d})' for s, d in unlisted.items())}: the price moved as in a share split, but "
                    "none was listed in time. It counts as a real price change; if it was a split, this run's figures "
                    "are wrong since then")
    note = "; ".join(x for x in said if x) or None
    # a company whose bars stopped: after FILL_SESSIONS sessions without one it is closed at its last mark (its venue
    # would have paid it out); a name only dropped by tonight's price check waits
    held = {p.symbol: p for p in st.positions}
    idle = {s: int(idle.get(s, 0)) + 1 for s in held
            if s not in data.dropped and not math.isfinite(float(view.raw_c[i, view.col(s)]))}
    gone = [s for s, n in idle.items() if n >= FILL_SESSIONS]
    for s in gone:
        p = held.pop(s)
        idle.pop(s)
        ledger.append({"kind": "fill", "symbol": s, "side": "sell", "qty": _num(p.qty), "price": _num(p.mark),
                       "fees": 0.0, "amount_usd": _num(p.qty * p.mark), "pnl_usd": _num((p.mark - p.fill) * p.qty),
                       "reason": "delisted"})
        st = replace(st, cash=st.cash + p.qty * p.mark, positions=tuple(held.values()),
                     pending={k: w for k, w in st.pending.items() if k != s},
                     past=replace(st.past, sales=(*st.past.sales, (str(day), s, p.realized + p.qty * p.mark - p.cost))))
    peak = max(float(old.get("peak") or amount), st.equity)
    ending = bool(old.get("ending"))
    end = None
    if ending and not held:
        end = RUN_END
    elif not ending and book_run_ended(peak, st.equity, rule.builder.limits):
        ending = True
        if not held:
            end = RUN_END
    if ending:  # every holding is sold at the next close, nothing is bought; what finds no bar is tried again
        st = replace(st, target=None, plan=None, pending={s: RUN_END for s in held})
    else:
        doubt = held_in_doubt(data, held)
        kept = {**{s: data.dropped[s] for s in held if s in data.dropped}, **doubt}
        outside = {s: NOT_IN_VIEW for s in held if s not in known and s not in kept}
        mine = {s: p.qty for s, p in held.items() if s not in kept and s not in outside}
        lots = {s: (held[s].cost / held[s].qty, held[s].entry, held[s].parts) for s in held
                if (s in mine or s in doubt) and held[s].qty > 0}
        tl = decide_after_close(rule.strategy, view, i, nxt, mine, lots, st.past)
        exits, part = split_exits(rule.strategy, price_exits(rule.strategy, view, i, lots), lots)
        st = replace(st, target=kept_held(sold_outside(tl, outside), kept), pending={**st.pending, **exits},
                     part_sales=part)
    invested = sum(p.qty * p.mark for p in held.values())
    return {
        # the version in force at the open, as 0108 asks; the one whose exits hold is in the state and the note
        "day": {"session": str(day), "profile_version": now, "start_equity": _num(row["start"]),
                "close_equity": _num(st.equity), "cash": _num(st.cash),
                "exposure": _num(invested / st.equity if st.equity > 0 else 0.0), "costs": _num(row["cost"]),
                "positions": [{"symbol": s, "qty": _num(p.qty), "avg_cost": _num(p.cost / p.qty), "mark": _num(p.mark),
                               "value": _num(p.qty * p.mark), "since": str(p.entry)} for s, p in held.items()]},
        "ledger": ledger, "end": end, "note": note,
        "state": {**state_json(st, rule=rule.name, version=int(version["version"]), peak=peak, ending=ending, idle=idle,
                               keys={s: ticker_key.get(s, keys.get(s, s)) for s in held}),
                  **({"unlisted": unlisted} if unlisted else {})}}


# ---------------------------------------------------------------- the evening


def due(run: Mapping, through: date) -> list[date]:
    """The run's sessions not recorded yet, oldest first, up to `through`. The first is the first one that opened
    after the run was started: never a day of history."""
    from kaibot.ingest.nyse_sessions import first_session_opening_after, sessions

    last = run.get("last_session")
    start = date.fromisoformat(str(last)) + timedelta(days=1) if last else \
        first_session_opening_after(datetime.fromisoformat(str(run["created_at"])))
    return sessions(start, through) if start <= through else []


def around_close(now: datetime) -> bool:
    """Whether `now` is in the time around a session's close in which this job starts nothing (Product, 22 Dec 2026):
    the engine sends its orders then. Wider than the research runner's own quiet window, which would still let a late
    tick start it a few minutes before the send."""
    from kaibot.ingest.nyse_sessions import ET, close_utc, is_session

    day = now.astimezone(ET).date()
    return is_session(day) and close_utc(day) - CLOSE_BEFORE <= now < close_utc(day) + CLOSE_AFTER


def default_loader(root: Path) -> Callable[[date, datetime], DailyData]:
    from kaibot.engine import live_daily
    from kaibot.risk.profiles import live_universe

    return live_daily.StoreLoader(root / "data", root / "config" / "universe_history.yaml",
                                  wide=live_universe() == live_daily.FULL_INDEX)


def evening(session, *, root: Path = ROOT, through: date | None = None, loader: Callable | None = None,
            now: datetime | None = None, dry_run: bool = False, log: Callable = print,
            hold: Callable | None = None) -> dict:
    """Play every due session of every active side run, day by day, and record each. {"played", "waiting" (run ->
    why it stopped), "failed" (runs that stopped on an error or missing prices, not on their profile)}
    and, only while it waits, "awaits" (the session whose prices are not in yet: nothing was played or
    read, start the job again)."""
    from kaibot.engine.live_daily import DataNotReady, StoreHeld, view_since
    from kaibot.evaluation import holdout
    from kaibot.evaluation.rule_preview import latest_session, prices_wait
    from kaibot.ingest.nyse_sessions import first_session_opening_after, open_utc

    now = now or datetime.now(UTC)
    got = session.rpc("kb_helper_side_runs", {}) or {}
    runs, trial = [dict(r) for r in got.get("runs") or []], got.get("nofilter_trial")
    out: dict = {"played": 0, "waiting": {}, "failed": []}
    awaits = prices_wait(root / "data", now) if through is None else None
    through = through or latest_session(root / "data")
    todo = {r["id"]: due(r, through) for r in runs} if through is not None else {}
    days = sorted({d for v in todo.values() for d in v})

    def wait(rid: int, why: str, failed: bool = True) -> None:
        out["waiting"][rid] = why
        if failed:
            out["failed"].append(rid)
        log(f"side run {rid}: {why}")
        if not dry_run:
            session.rpc("kb_helper_side_run_note", {"p_id": rid, "p_note": why[:300]})

    if awaits is not None and (behind := [r for r in runs if due(r, awaits.session)]):
        for r in behind if awaits.late else ():  # before the night's deadline it is the ordinary wait: no note
            wait(r["id"], awaits.text, failed=False)
        log(f"side runs: {awaits.text}")
        out["awaits"] = str(awaits.session)
        return out
    if not days:
        log(f"side runs: {len(runs)} active, nothing to play (prices through {through})")
        return out
    # refused (HoldoutError) until Product commits the opening: nothing is read
    try:
        read = (hold or holdout.check)(days[-1], script=SCRIPT, rule="side_runs", data=root / "data", opening=OPENING,
                                       root=root)
    except holdout.HoldoutError as e:  # D8-8: the run's page says that it stands still, and why
        why = USED_UP if isinstance(e, holdout.HoldoutUsedUp) else NOT_ALLOWED
        for r in runs:
            if todo[r["id"]]:
                wait(r["id"], why)
        raise
    if read and (left := int(read["max_runs"]) - int(read["read"])) <= FEW_READS:
        log(f"side runs: WARNING: {left} more evenings are allowed ({OPENING} in config/holdout.yaml), then every side "
            "run stands still until Product commits a new opening")
    load = loader or default_loader(root)
    sessions_played, before = 0, 0
    for day in days:
        sessions_played, before = sessions_played + (out["played"] > before), out["played"]
        if around_close(datetime.now(UTC)):
            log("side runs: stopped before the close; the next run goes on from here")
            break
        now_playing = [r for r in runs if day in todo[r["id"]] and r["id"] not in out["waiting"]]
        if not now_playing:
            continue
        if sessions_played >= MAX_SESSIONS:
            log(f"side runs: {MAX_SESSIONS} sessions played, the next evening goes on from {day}")
            break
        if hasattr(load, "view_from"):
            load.view_from = view_since(day, [p["entry"] for r in now_playing if own_exits(r)
                                          for p in (r.get("state") or {}).get("positions") or []])
        try:
            data = load(day, now)
        except DataNotReady as e:  # these runs wait, so none plays a later session before this one; the others go on
            for r in now_playing:
                wait(r["id"], str(e) if isinstance(e, StoreHeld) else f"the prices of {day} are not ready: {e}")
            continue
        nxt = first_session_opening_after(open_utc(day))
        for r in now_playing:
            try:
                res = play(r, day, nxt, data, trial, through)
            except (Refused, rp.ProfileUnreadable) as e:
                wait(r["id"], str(e), failed=isinstance(e, rp.ProfileUnreadable))
                continue
            except Exception as e:  # one run's failure never stops the others; it is tried again next evening
                wait(r["id"], f"{day} could not be played ({type(e).__name__}: {e})")
                continue
            body = {"p_id": r["id"], "p_prev": r.get("last_session"), "p_day": res["day"], "p_ledger": res["ledger"],
                    "p_state": res["state"], "p_end": res["end"]}
            json.dumps(body, allow_nan=False)
            if not dry_run:
                try:
                    ans = session.rpc("kb_helper_side_run_record", body) or {}
                except Exception as e:  # one run's refusal never stops the others; tried again next evening
                    wait(r["id"], f"{day} could not be recorded ({type(e).__name__}: {e})")
                    continue
                if ans.get("recorded") is not True:  # stopped meanwhile, or another job recorded it: not ours
                    log(f"side run {r['id']} {day}: not recorded ({json.dumps(ans)})")
                    out["waiting"][r["id"]] = "not recorded"
                    continue
            if res["note"] and not res["end"]:
                log(f"side run {r['id']}: {res['note']}")
                if not dry_run:
                    session.rpc("kb_helper_side_run_note", {"p_id": r["id"], "p_note": res["note"]})
            r["last_session"], r["state"] = str(day), res["state"]
            out["played"] += 1
            log(f"side run {r['id']} {day}: {len(res['ledger'])} ledger rows, {len(res['day']['positions'])} held"
                + (", run end" if res["end"] else "") + (" (dry run)" if dry_run else ""))
            if res["end"]:
                todo[r["id"]] = []
    return out


def main(argv: list[str] | None = None, helper_factory: Callable | None = None) -> int:
    from kaibot.common.helper_session import TRY_AGAIN_RC, HelperError

    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--dry-run", action="store_true", help="play the sessions; record nothing")
    a = ap.parse_args(argv)
    if around_close(datetime.now(UTC)):
        print("side runs: nothing starts around the close; the job waits")
        return TRY_AGAIN_RC  # audit 8 O8-7: 0 would spend the job without a session played
    if helper_factory is not None:
        session = helper_factory()
    else:
        from kaibot.common.helper_session import HelperSession, helper_env
        from kaibot.engine.config import DEFAULT_SUPABASE_URL

        env = helper_env()
        if env is None:
            raise SystemExit("no helper.env (docs/ops/helper_role.md): the side runs sign in as the helper")
        session = HelperSession.from_env(env, DEFAULT_SUPABASE_URL)
    from kaibot.evaluation.holdout import HoldoutError

    try:
        out = evening(session, root=ROOT, dry_run=a.dry_run)
    except HoldoutError as e:
        print(f"side runs: hold-out: {e}")
        return 3
    except HelperError as e:
        if not e.missing_function:
            raise
        print(f"side runs: the database has no such function yet (migration 0108); the job waits: {e}")
        return TRY_AGAIN_RC
    if out.get("awaits"):
        return TRY_AGAIN_RC
    print(f"side runs ({LABEL}): {out['played']} sessions played, {len(out['waiting'])} runs waiting")
    return 1 if out["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
