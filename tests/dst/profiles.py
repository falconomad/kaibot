"""M38 Q1 (#1916, decision 31): a Custom run in the simulation through the engine's own profile path, with any of its
safety switches off.

`Scenario.switches` is what the owner saved (a sparse settings object). The run is started by the `new_run` command that
names the profile, as `kb_new_run` queues it; the engine reads the version in force at every session's open
(`run_profile.read` -> `kb_engine_run_profile`), judges it, and `live_daily.for_engine` builds the session's rules from
it (`profile_rules`). Nothing is handed to the engine ready made. (`Scenario.custom`, the first half of #1916, gives the
engine a finished book: it checks the book's numbers and not this path.)

`answer` stands in for the database function `public.kb_engine_run_profile` (migrations 0103-0107).
tests/test_dst_profile_answer_sql.py compares the two on a scratch Postgres for every switch alone and all together, so
the stand-in cannot drift from the real function unseen.

`ProfileCheck` adds two invariants to a run with a profile:

   17  the session's rules are the registered rule with exactly the saved settings on top: its fields, its book's
       limits, the ceiling set they were checked against and its switches; and the broker is proven paper at every pass
   18  a switch that is off is really off, and only by its own setting: no daily stop with the loss cap off, no capped
       pass with the order cap off, no `engine_errors` or stale-calendar halt with the automatic halts off, nothing done
       at the venue by the backup guard with the guard off; and every session_start names exactly the nets that are off

Every other invariant of the simulation still judges the run: the books match the venue (7, 7b), Stop and sell sells
everything and ends the run (14, 14b), sizes come from the rule and its book (15), and one engine sends (the two-host
seeds).

The last-resort stop (`net_deadman`) is a database function and does not exist in this world: here the engine must trade
the same with it on or off; the function itself is judged in tests/test_main_run_nets_0109_sql.py."""

from __future__ import annotations

import random
from dataclasses import fields, replace
from datetime import datetime, timedelta

# the settings registry of 0103 as 0107 leaves it: key -> Kaibo default (a dict: by level). Compared with the database.
BY_LEVEL = ("run_end_pct", "max_name_pct", "max_exposure_pct", "daily_loss_pct")
DEFAULTS = {
    "level": "balanced", "universe": "sp500", "universe_sectors": [], "universe_list_id": None, "universe_symbols": [],
    "universe_exclude": [], "rule": "trend_momentum", "max_names": 30, "enter_top_pct": 20, "exit_top_pct": 20,
    "atr_risk_pct": 0.1, "schedule": "weekly", "market_filter": True, "trend_exit": True,
    "run_end_pct": {"conservative": 13, "balanced": 21, "aggressive": 27},
    "max_name_pct": {"conservative": 10, "balanced": 15, "aggressive": 20},
    "max_exposure_pct": {"conservative": 30, "balanced": 60, "aggressive": 100}, "max_sector_pct": 40,
    "min_cash_pct": 1, "max_gap_loss_pct": 15,
    "daily_loss_pct": {"conservative": 0.75, "balanced": 1.5, "aggressive": 3}, "pass_cap": True,
    "net_failsafe_stops": True, "net_watchdog": True, "net_deadman": True, "net_auto_halts": True,
    "preopen_review": False, "test_on_past_prices": True,
    # the single rule builder (0113 to 0120): every default is the rule without it
    "own_signal": "trend_90", "own_signal_2": "none", "own_signal_3": "none", "own_weight": 50, "own_weight_2": 50,
    "own_weight_3": 50, "own_score": "place", "check_price_min": None, "check_traded_min": None, "check_jump_max":
    None, "check_average": "none", "check_near_high": None, "check_rsi_max": None, "check_rise_6m": False,
    "checks_needed": "all", "trade_day": "wed", "new_names_max": None, "stop_loss_pct": None, "take_profit_pct":
    None, "stop_swings": None, "break_even_pct": None, "trailing_stop_pct": None, "max_hold_days": None,
    "min_hold_days": None, "trend_exit_days": "100", "market_avg_days": "200", "market_fall_pct": None,
    "market_wait_days": 1, "market_action": "stop_buying", "market_come_back": False, "rebuy_wait_days": None,
    "stop_sell_part": "all", "profit_sell_part": "all", "week_loss_pct": None, "month_loss_pct": None,
    "losing_sales_max": None, "orders_max": 120, "size_by": "swings", "resize_off_pct": None, "max_traded_pct":
    None, "test_years": "all", "test_costs": "normal", "test_pot": 100000, "test_nearby": False, "notify_trades":
    False}
IS_NET = frozenset({"trend_exit", "run_end_pct", "max_name_pct", "max_sector_pct", "min_cash_pct", "max_gap_loss_pct",
                    "daily_loss_pct", "pass_cap", "net_failsafe_stops", "net_watchdog", "net_deadman",
                    "net_auto_halts"})

# the switches of Product's list, 22 Dec 2026: what "off" is for each
SWITCHES = {"daily_loss_pct": None, "pass_cap": False, "net_auto_halts": False, "market_filter": False,
            "net_watchdog": False, "net_deadman": False}
# and every other net of the engine: the five book limits and the trend exit. `net_failsafe_stops` is left out: the
# engine does not read it (not live: both of Custom's rules are pre-registered without a stop)
BOOK_OFF = {"max_name_pct": None, "max_sector_pct": None, "min_cash_pct": None, "max_gap_loss_pct": None,
            "run_end_pct": None}
ALL_OFF = {**SWITCHES, **BOOK_OFF, "trend_exit": False}


def saved(settings: dict) -> tuple:
    """`settings` as `Scenario.switches` keeps them (a scenario is a frozen value)."""
    return tuple(sorted(settings.items()))


def named(switches: tuple) -> str:
    """How a report and `run_seed.py --switches-off` name what is off: "all", or the one switch."""
    off = {k: v for k, v in switches if k != "level"}
    return "all" if off == ALL_OFF else ",".join(sorted(off))


def by_name(name: str) -> dict:
    """The settings `named` names."""
    return dict(ALL_OFF) if name == "all" else {k: ALL_OFF[k] for k in name.split(",")}


def effective(settings: dict) -> dict:
    lvl = settings.get("level", "balanced")
    return {k: settings[k] if k in settings else d[lvl] if k in BY_LEVEL else d for k, d in DEFAULTS.items()}


def net_off(k: str, v) -> bool:
    """Off: false, null, or a limit at its widest number (audit 8, E8-5). Written out, not the engine's."""
    if v is None or v is False:
        return True
    wide = {"min_cash_pct": 0, "daily_loss_pct": 20, "run_end_pct": 100, "max_name_pct": 100, "max_sector_pct": 100,
            "max_gap_loss_pct": 100}.get(k)
    return wide is not None and v is not True and (v <= wide if k == "min_cash_pct" else v >= wide)


def nets_off(settings: dict) -> list[str]:
    return sorted(k for k in IS_NET if net_off(k, effective(settings)[k]))


def answer(run: dict | None, versions: list[dict], as_of: datetime) -> dict | None:
    """`public.kb_engine_run_profile(p_run, p_as_of)`: the version in force at `as_of` of the run's profile (never
    an older one than the run was started from: audit 8, E8-1). `versions`:
    [{"version", "settings", "created_at", "kind"}]; None: no such run, a run without a profile, or none in force."""
    if run is None or run.get("profile_id") is None:
        return None
    got = [v for v in versions if v["created_at"] <= as_of or v["version"] <= (run.get("profile_version") or 0)]
    if not got:
        return None
    v = max(got, key=lambda x: x["version"])
    eff = effective(v["settings"])
    return {"run_id": run["id"], "profile_id": run["profile_id"], "kind": v.get("kind", "custom"),
            "version": v["version"], "settings": dict(v["settings"]), "effective": eff,
            "nets_off": nets_off(v["settings"]), "market_filter_off": eff["market_filter"] is False}


def with_settings(rule, settings: dict):
    """The registered `rule` with the profile's rule settings, written out here and not taken from `profile_rules`."""
    ch = {}
    if settings.get("market_filter") is False:
        ch["market_filter"] = False
    if settings.get("trend_exit") is False:
        ch["trend_exit"] = False
    return replace(rule, **ch)


def bad_week(seed: int, s):
    """The seed's scenario `s` with a week in which the switches matter, from its own stream (nothing else the seed
    draws moves): without it most seeds never come near a loss cap, an order cap or the market filter, and a run with
    them off would prove nothing. SPY falls below its 200-day average, the stocks fall on a held day past the level's
    loss cap, the loop fails for long enough to trip the kill switch, and one pass may send only a few orders."""
    off, r = dict(s.switches), random.Random(f"kaibot-dst-switches-{seed}")
    week, moves, host, cap = s.week, list(s.moves), list(s.host), s.pass_cap
    if "daily_loss_pct" in off:
        day = r.choice(week.sessions[1:])
        # 9%: inside the pre-send gate's 10% collar and the rule's 15% one-day filter, which stay on whatever is off
        # and would rightly hold back a due buy; on three stocks (a tenth of the pot) that passes Steady's 0.75% cap
        moves += [(x, day, 0.91) for x in s.stocks]
        if not s.book:
            off["level"] = "conservative"
    if off.get("market_filter") is False:
        moves.append(("SPY", r.choice(week.days[:3]), 0.7))
    if off.get("net_auto_halts") is False:
        day = r.choice(week.sessions)
        at = week.minutes(day) - r.choice((11, 9, 60))
        start = _open(day) + timedelta(minutes=at)
        host.append(("loop_error", start, start + timedelta(minutes=r.choice((3, 4)))))
    if off.get("pass_cap") is False:
        cap = (r.choice((1, 2)), 1.5)
    return replace(s, moves=tuple(moves), host=tuple(host), pass_cap=cap, switches=saved(off),
                   level=off.get("level", s.level))


def _open(day: str) -> datetime:
    from world import session_open

    return session_open(day)


class ProfileCheck:
    """Invariants 17 and 18 for the world `w` (one per run)."""

    def __init__(self, w) -> None:
        self.w, self.off = w, dict(w.s.switches)
        self.seen = None  # the last rule object judged (the engine keeps one per profile version)
        self.judged = 0
        self.reached: dict[str, int] = {}  # what a switch that is off let through (stats["switches_reached"])

    def hit(self, what: str) -> None:
        self.reached[what] = self.reached.get(what, 0) + 1

    def on_boot(self, eng) -> None:
        """Watch the engine's halts: with the automatic halts off none of its kinds may stop the buys, once the
        session has read the profile (before that nobody knows the switch, and the net is on by design)."""
        from kaibot.engine.core import AUTO_HALT_KINDS

        real = eng._halt_entries

        def halt(kind, reason, detail=None):
            was = eng.kill
            d = eng.day
            known = d is not None and d.profile_read and not d.profile_refused
            out = real(kind, reason, detail)
            if self.off.get("net_auto_halts") is False and known and kind in AUTO_HALT_KINDS:
                self.hit("net_auto_halts")
                if eng.kill == kind and was != kind:
                    self.w.bad(f"invariant 18: the automatic halts are off, and {kind} stopped the buys ({reason})")
            return out

        eng._halt_entries = halt

    def after_pass(self) -> None:
        from kaibot.engine.profile_limits import broker_is_paper
        from kaibot.risk.gate import CUSTOM_PAPER_CEILINGS, relaxed_fields

        w, eng = self.w, self.w.eng
        d = eng.day if eng is not None else None
        if d is None or not d.profile_read or eng.run is None or eng.daily is None:
            return
        if not broker_is_paper(eng.broker):
            w.bad("invariant 17: a session with switches off runs on a broker that is not proven paper",
                  defects={("17", "paper")})
        if d.profile_refused:
            w.bad(f"invariant 17: the engine refused the profile on paper: {d.refused}", defects={("17", "refused")})
            return
        if "daily_loss_pct" in self.off and self.off["daily_loss_pct"] is None and d.start_equity:
            level_cap = eng.policies[eng.level()].max_daily_loss_pct
            if eng.equity_now()[0] <= d.start_equity * (1 - level_cap / 100):
                self.hit("daily_loss_pct")
        rules = list(eng.daily.rules)
        if len(rules) != 1:
            w.bad(f"invariant 17: the session runs {[r.name for r in rules]}, not the one rule", defects={("17", "n")})
            return
        r = rules[0]
        if r is self.seen:
            return
        self.seen, self.judged = r, self.judged + 1
        want = w.rule
        if r.strategy != want.strategy:
            diff = [f.name for f in fields(want.strategy)
                    if getattr(r.strategy, f.name) != getattr(want.strategy, f.name)]
            w.bad(f"invariant 17: the session's rule differs from the saved settings in {diff}",
                  defects={("17", "rule")})
        for f in fields(want.builder.limits):
            a, b = getattr(r.builder.limits, f.name), getattr(want.builder.limits, f.name)
            if a != b:
                w.bad(f"invariant 17: the book's {f.name} is {a}, the saved settings say {b}",
                      defects={("17", f.name)})
        relaxed = bool(relaxed_fields(want.builder.limits))
        if (r.builder.ceilings is CUSTOM_PAPER_CEILINGS) != relaxed:
            w.bad(f"invariant 17: the book is {'' if relaxed else 'not '}relaxed and checked against the "
                  f"{'hard' if relaxed else 'relaxed'} ceilings", defects={("17", "ceilings")})
        switches = {k for k in ("pass_cap", "net_auto_halts") if self.off.get(k) is False}
        if set(r.nets_off) != switches:
            w.bad(f"invariant 17: the rule carries the switches {sorted(r.nets_off)}, off are {sorted(switches)}",
                  defects={("17", "switches")})

    def on_guard(self, out: dict) -> None:
        """One step of the backup guard."""
        if self.off.get("net_watchdog") is not False:
            return
        if out.get("state") == "engine_stale_net_off":
            self.hit("net_watchdog")
        run = self.w.replica.active_run()
        known = run is not None and run.get("profile_id") is not None  # until the run's row is there nobody knows
        did = {k: out[k] for k in ("canceled", "closed", "stops") if out.get(k)}
        if known and did:
            self.w.bad(f"invariant 18: the backup guard is off and acted: {did}")

    def at_end(self) -> None:
        w = self.w
        halts, events = w.replica.tables.get("halt", []), w.replica.tables.get("event", [])
        if "daily_loss_pct" in self.off and self.off["daily_loss_pct"] is None:
            for h in halts:
                if h.get("kind") in ("daily_stop", "three_stops"):
                    w.bad(f"invariant 18: the daily loss cap is off, and the run was halted: {h.get('reason')}")
        for e in events:
            p = e.get("payload") or {}
            if e["type"] == "multi_day_error" and p.get("step") == "pass_cap" and self.off.get("pass_cap") is False:
                w.bad(f"invariant 18: the order cap is off, and a pass was capped: {str(p)[:160]}")
        starts = [e.get("payload") or {} for e in events if e["type"] == "session_start"]
        want = set(nets_off(self.off)) - {"net_failsafe_stops"}
        for p in starts:
            if set(p.get("nets_off") or []) != want or (p.get("profile") or {}).get("kind") != w.s.kind:
                w.bad(f"invariant 18: session_start of {p.get('day')} names {p.get('nets_off')} off, they are "
                      f"{sorted(want)}")
            said = p.get("market_filter")
            if (said == "off") != (self.off.get("market_filter") is False):
                w.bad(f"invariant 18: session_start of {p.get('day')} says the market filter is {said}")
        w.stats["switches_off"] = sorted(self.off)
        w.stats["switches_reached"] = dict(sorted(self.reached.items()))
        w.stats["profile_sessions"] = len(starts)
        if not self.judged or not starts:
            w.say("the profile was never judged in this run (no session started)")
