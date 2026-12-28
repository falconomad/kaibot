"""M38 B5 (#1909, decision 31 G6 and G7): a run's profile as rules and as the stocks they may choose from. Pure: the
live path (`live_daily.for_engine`), the per-version replay (`evaluation/profile_trials.py`) and the side runs
(#1910) call these two functions, so all of them run the same thing on the one decision core.

- `profile_rules(profile, names, pol, level, paper=)`: the session's rules with their books. No profile, a kind
  other than Custom, or a Custom with nothing set: `live_daily.rules_for` as it was. Custom: the rule it names, with
  its own settings (`RULE_FIELDS`), on the level's live book with its own limits (`gate.CUSTOM_BOOK_KEYS`) and size
  per stock. The hard ceilings bind unless a number is past them; then `gate.CUSTOM_PAPER_CEILINGS`, only with
  `paper` exactly True.
- `profile_view(profile, data)`: the same daily view with the stocks the run may hold: the point-in-time index, its
  members in the chosen sectors, or those of a stock list of the owner's (`picked_stocks`), less the never-hold list.
  It only ever takes stocks away. A stock already held that is taken away is out of the ranking, so the rule sells it
  at its next decision, as an index leaver.

Values are refused (ValueError), never clamped: the server (0103, 0119) checks the same ranges at the save. The rule may
be the owner's own (`OWN_RULE`).

What a replay or a side run does not simulate (`NOT_SIMULATED`): the switches that act on the live process."""

from __future__ import annotations

import copy
import math
from collections.abc import Mapping, Sequence
from dataclasses import replace

import numpy as np

from kaibot.engine.live_daily import Rule, live_builder, live_limits, rules_for
from kaibot.engine.run_profile import RunProfile
from kaibot.risk.gate import (
    BOOK_HARD_CEILINGS,
    CUSTOM_PAPER_CEILINGS,
    RiskPolicy,
    custom_book_limits,
    relaxed_fields,
    validate_book,
)
from kaibot.risk.portfolio import SIZES
from kaibot.strategies.momentum import CADENCES, MARKET_ACTIONS

OWN_RULE = "own_rule"  # "Build your own": one or two signals of the rule builder (strategies/own_rule.py)
RULES = ("trend_momentum", "mom_12_1_band", OWN_RULE)
BOOK_RULE = "trend_momentum"  # the level's live book (config/profiles.yaml): the one the registry's defaults show
SECTORS = frozenset({"XLB", "XLC", "XLE", "XLF", "XLI", "XLK", "XLP", "XLRE", "XLU", "XLV", "XLY"})
RULE_FIELDS = ("enter_top_pct", "exit_top_pct", "atr_risk_pct", "schedule", "trend_exit", "max_names",
               "stop_loss_pct", "take_profit_pct", "trade_day", "new_names_max", "stop_swings",
               "break_even_pct", "trailing_stop_pct", "max_hold_days", "min_hold_days", "trend_exit_days",
               "market_avg_days", "market_fall_pct", "market_wait_days", "market_action", "market_come_back",
               "rebuy_wait_days", "stop_sell_part", "profit_sell_part", "week_loss_pct", "month_loss_pct",
               "losing_sales_max", "orders_max",
               "size_by", "resize_off_pct", "max_traded_pct")
SIGNALS_OF = ("own_signal", "own_signal_2", "own_signal_3")
WEIGHTS_OF = ("own_weight", "own_weight_2", "own_weight_3")
# setting -> (the check in strategies/own_signals.py, lowest, highest, what one unit of the rule is in the setting)
CHECKS = {"check_price_min": ("price", 5, 1000, 1), "check_traded_min": ("traded", 50, 5000, 1),
          "check_jump_max": ("jump", 3, 50, 100), "check_near_high": ("near_high", 1, 80, 100),
          "check_rsi_max": ("rsi", 50, 95, 1)}
# read only with OWN_RULE; kept, unused, with another rule
SIGNAL_FIELDS = (*SIGNALS_OF, *WEIGHTS_OF, "own_score", *CHECKS, "check_average", "check_rise_6m", "checks_needed")
DAYS = ("mon", "tue", "wed", "thu", "fri")
# the owner's own exits (addenda/price_exits.md): setting, the strategy's field, lowest, highest, and the setting's
# units in one of the field's (100: percent; 1: ranges; 0: whole sessions)
PRICE_EXITS = (("stop_loss_pct", "stop_loss", 1, 50, 100), ("take_profit_pct", "take_profit", 2, 500, 100),
               ("stop_swings", "stop_swings", 0.5, 20, 1), ("break_even_pct", "break_even", 1, 200, 100),
               ("trailing_stop_pct", "trailing_stop", 1, 50, 100), ("max_hold_days", "max_hold", 2, 750, 0),
               ("min_hold_days", "min_hold", 2, 250, 0))
# the wait before buying back and the limits on new buys (docs/prereg/addenda/sell_parts_limits.md), in the same shape
LIMITS = (("rebuy_wait_days", "rebuy_wait", 1, 250, 0), ("week_loss_pct", "week_loss", 1, 40, 100),
          ("month_loss_pct", "month_loss", 1, 60, 100), ("losing_sales_max", "losing_sales", 2, 20, 0))
PARTS = {"stop_sell_part": ("stop_part", ("all", "half")),
         "profit_sell_part": ("profit_part", ("all", "half", "third"))}
ORDERS_NET = 120  # `orders_max` at its default is the send pass's own net (`pass_cap`), no limit of the rule's
UNIVERSE_FIELDS = ("universe", "universe_sectors", "universe_exclude", "universe_list_id", "universe_symbols")
FEWEST_PICKED, MOST_PICKED = 5, 50  # stocks of a list or picked by hand, after the never-hold ones
NOT_SIMULATED = frozenset({"daily_loss_pct", "pass_cap", "net_failsafe_stops", "net_watchdog", "net_deadman",
                           "net_auto_halts", "preopen_review", "run_end_pct"})


def _number(key: str, v, lo: float, hi: float) -> float:
    if isinstance(v, bool) or not isinstance(v, int | float) or not math.isfinite(v) or not lo <= v <= hi:
        raise ValueError(f"{key}={v!r} must be a number from {lo:g} to {hi:g}")
    return float(v)


def daily_loss(profile: RunProfile | None) -> tuple[bool, float | None]:
    """Custom's daily loss cap: (the profile sets it, its percent or None for off). Not set: the level's own stop."""
    if profile is None or not profile.custom or "daily_loss_pct" not in profile.settings:
        return False, None
    v = profile.settings["daily_loss_pct"]
    return True, None if v is None else _number("daily_loss_pct", v, 0.5, 20)


def rule_name(profile: RunProfile | None) -> str | None:
    """The rule a Custom profile names (None: it names none, or it is another kind)."""
    n = profile.settings.get("rule") if profile is not None and profile.custom else None
    if n is not None and n not in RULES:
        raise ValueError(f"rule={n!r} is not one of {', '.join(RULES)}")
    return n


def rule_names(profile: RunProfile | None, names: Sequence[str]) -> tuple[str, ...]:
    """The session's multi-day rules: `names` (the level's), or the one a Custom profile names. None stay none."""
    n = rule_name(profile)
    return tuple(names) if n is None or not names else (n,)


def _whole(key: str, v: object, lo: int, hi: int) -> int:
    n = _number(key, v, lo, hi)
    if n != int(n):
        raise ValueError(f"{key}={n!r} must be a whole number")
    return int(n)


def _choice(key: str, v: object, options: Sequence[str]) -> str:
    if not isinstance(v, str) or v not in options:
        raise ValueError(f"{key}={v!r} must be one of {', '.join(options)}")
    return v


def _own(src: Mapping) -> dict:
    """The owner's own rule: signals, weights, how they add up, and the checks that are on (null or none: off)."""
    from kaibot.strategies import own_signals as sig
    from kaibot.strategies.own_rule import signal_keys

    ch: dict = {"signal_keys": signal_keys(*(src.get(k) for k in SIGNALS_OF))}
    used = [w for k, w in zip(SIGNALS_OF, WEIGHTS_OF, strict=True) if k == SIGNALS_OF[0] or
            src.get(k) not in (None, "none")]
    weights = [50.0 if src.get(w) is None else _number(w, src[w], 1, 100) for w in used]
    if len(set(weights)) > 1:  # equal ones stay out: the plain mean
        ch["weights"] = tuple(weights)
    if src.get("own_score") is not None:
        ch["score"] = _choice("own_score", src["own_score"], sig.SCORES)
    checks = [(name, _number(key, src[key], lo, hi) / unit) for key, (name, lo, hi, unit) in CHECKS.items()
              if src.get(key) is not None]
    if (avg := src.get("check_average")) is not None and _choice("check_average", avg, sig.AVERAGES) != "none":
        checks.append(("average", float(avg)))
    if (rise := src.get("check_rise_6m")) is not None:
        if not isinstance(rise, bool):
            raise ValueError(f"check_rise_6m={rise!r} must be true or false")
        if rise:
            checks.append(("rise_6m", 0.0))
    ch["checks"] = tuple(checks)
    if src.get("checks_needed") is not None:
        ch["checks_needed"] = _choice("checks_needed", src["checks_needed"], sig.NEEDED)
    return ch


def _strategy(profile: RunProfile, name: str):
    """The registered rule with the profile's settings. With another rule than Kaibo default's the effective values
    count (what the dashboard shows as set), else only what the owner set."""
    from kaibot.strategies import registry

    base = registry.get(name)
    src: Mapping = profile.settings if name == BOOK_RULE else {**profile.effective, **profile.settings}
    ch: dict = {}
    for key, attr in (("enter_top_pct", "enter_top"), ("exit_top_pct", "exit_top")):
        if key in src:
            ch[attr] = _number(key, src[key], 5, 50 if attr == "enter_top" else 100) / 100
    if "atr_risk_pct" in src:
        ch["atr_risk"] = _number("atr_risk_pct", src["atr_risk_pct"], 0.05, 1) / 100
    if "max_names" in src:
        ch["max_names"] = _whole("max_names", src["max_names"], 1, 50)
    if "schedule" in src:
        ch["cadence"] = _choice("schedule", src["schedule"], CADENCES)
    if "trade_day" in src:
        ch["weekday"] = DAYS.index(_choice("trade_day", src["trade_day"], DAYS))
        ch.setdefault("cadence", "weekly")  # the day alone: the weekly rhythm the dashboard shows
    if src.get("new_names_max") is not None:
        ch["new_names"] = _whole("new_names_max", src["new_names_max"], 1, 50)
    if "trend_exit" in src:
        if not isinstance(src["trend_exit"], bool):
            raise ValueError(f"trend_exit={src['trend_exit']!r} must be true or false")
        ch["trend_exit"] = src["trend_exit"]
    for key, attr, lo, hi, unit in (*PRICE_EXITS, *LIMITS):
        if src.get(key) is not None:  # null, the default: off
            ch[attr] = _number(key, src[key], lo, hi) / unit if unit else _whole(key, src[key], lo, hi)
    for key, (attr, options) in PARTS.items():
        if key in src:
            ch[attr] = _choice(key, src[key], options)
    if "orders_max" in src and (n := _whole("orders_max", src["orders_max"], 1, ORDERS_NET)) < ORDERS_NET:
        ch["orders"] = n
    if "trend_exit_days" in src:
        ch["trend_days"] = int(_choice("trend_exit_days", src["trend_exit_days"], ("50", "100", "200")))
    if "market_avg_days" in src:
        ch["market_days"] = int(_choice("market_avg_days", src["market_avg_days"], ("100", "150", "200")))
    if src.get("market_fall_pct") is not None:
        ch["market_fall"] = _number("market_fall_pct", src["market_fall_pct"], 3, 50) / 100
    if "market_wait_days" in src:
        ch["market_wait"] = _whole("market_wait_days", src["market_wait_days"], 1, 20)
    if "market_action" in src:
        ch["market_action"] = _choice("market_action", src["market_action"], MARKET_ACTIONS)
    if "market_come_back" in src:
        if not isinstance(src["market_come_back"], bool):
            raise ValueError(f"market_come_back={src['market_come_back']!r} must be true or false")
        ch["market_steps"] = src["market_come_back"]
    if "size_by" in src:
        ch["size_by"] = _choice("size_by", src["size_by"], SIZES)
    if src.get("resize_off_pct") is not None:
        ch["resize_off"] = _number("resize_off_pct", src["resize_off_pct"], 1, 100) / 100
    if src.get("max_traded_pct") is not None:
        ch["max_traded"] = _number("max_traded_pct", src["max_traded_pct"], 0.1, 10)
    if name == OWN_RULE:
        ch.update(_own(src))
    if profile.filter_off():
        ch["market_filter"] = False
    s = replace(base, **ch)
    if s.exit_top < s.enter_top:
        raise ValueError("exit_top_pct must be at least enter_top_pct")
    if s.min_hold is not None and s.max_hold is not None and s.min_hold > s.max_hold:
        raise ValueError("min_hold_days must be at most max_hold_days")
    return s


def profile_rules(profile: RunProfile | None, names: Sequence[str], pol: RiskPolicy, level: str, *, paper: bool,
                  nets_off: frozenset = frozenset()) -> list[Rule]:
    names = tuple(names)
    if profile is None or not names:
        return rules_for(names, pol, level)
    if not profile.custom:
        return rules_for(names, pol, level, market_filter=False if profile.filter_off() else None)
    chosen_stocks(profile)  # a choice of stocks that is not built or not valid refuses the whole profile
    daily_loss(profile)
    book = profile.book_settings() or {}
    own = rule_name(profile) is not None or any(k in profile.settings for k in RULE_FIELDS)
    if not own and not book:
        return rules_for(names, pol, level, market_filter=False if profile.filter_off() else None, nets_off=nets_off)
    from kaibot.strategies import registry

    out = []
    for n in rule_names(profile, names):
        if n not in RULES:
            raise ValueError(f"the settings are for {', '.join(RULES)}, not {n}")
        s = _strategy(profile, n)
        lim = live_limits(registry.get(n), pol, rule_limits(level))
        # the names cap the dashboard shows, also when the other rule's own default is smaller
        lim = custom_book_limits(lim, {**({} if n == BOOK_RULE else {"max_names": s.max_names}), **book},
                                 CUSTOM_PAPER_CEILINGS)
        if s.atr_risk != registry.get(n).atr_risk:
            lim = replace(lim, atr_risk_pct=s.atr_risk * 100)
        relaxed = relaxed_fields(lim)
        if relaxed and paper is not True:
            raise ValueError(f"relaxed limits ({', '.join(relaxed)}) need the paper broker")
        ceil = CUSTOM_PAPER_CEILINGS if relaxed else BOOK_HARD_CEILINGS
        validate_book(lim, ceil)
        out.append(Rule(s, live_builder(s, lim, ceil), frozenset(nets_off)))
    return out


def rule_limits(level: str):
    from kaibot.risk.profiles import rule_book_limits

    return rule_book_limits(BOOK_RULE, level)


def chosen_stocks(profile: RunProfile | None) -> tuple[frozenset[str] | None, frozenset[str]]:
    """(the sectors the run may hold or None for all, the stocks it never holds)."""
    if profile is None or not profile.custom:
        return None, frozenset()
    s = profile.settings
    kind = s.get("universe", "sp500")
    if kind not in ("sp500", "sectors", "list", "picked"):
        raise ValueError(f"universe={kind!r} is not one of sp500, sectors, list, picked")
    ex = s.get("universe_exclude") or []
    if not isinstance(ex, list) or not all(isinstance(x, str) for x in ex):
        raise ValueError("universe_exclude must be a list of tickers")
    sectors = None
    if kind == "sectors":
        got = s.get("universe_sectors")
        if not isinstance(got, list) or not got or not set(got) <= SECTORS:
            raise ValueError(f"universe_sectors={got!r} must name one or more sectors")
        sectors = frozenset(got)
    if kind in ("list", "picked"):
        _picked(s, frozenset(ex))
    return sectors, frozenset(ex)


def _picked(s: Mapping, never: frozenset[str]) -> frozenset[str]:
    got = s.get("universe_symbols")
    if not isinstance(got, list) or not all(isinstance(x, str) and x for x in got) or len(set(got)) != len(got):
        raise ValueError(f"universe_symbols={got!r} must be the stocks of the list, each once")
    left = frozenset(got) - never
    if len(left) < FEWEST_PICKED or len(got) > MOST_PICKED:
        raise ValueError(f"universe_symbols: at least {FEWEST_PICKED} stocks after the never-hold ones, at most "
                         f"{MOST_PICKED}; got {len(left)} of {len(got)}")
    return left


def picked_stocks(profile: RunProfile | None) -> frozenset[str] | None:
    """The stocks of the owner's list, or picked by hand; None: the run chooses from the index or its sectors. The
    server (0119) writes a list's stocks into the version when it is saved, so what the list becomes later, also when it
    is deleted, changes no run until the profile is saved again. `universe_list_id` only says which list it was."""
    _, never = chosen_stocks(profile)
    if profile is None or not profile.custom or profile.settings.get("universe") not in ("list", "picked"):
        return None
    return _picked(profile.settings, never)


def profile_view(profile: RunProfile | None, data):
    """`data` (engine.daily.DailyData) with only the stocks the run may hold. The same object when it may hold all;
    otherwise a copy that shares every array but the universe filter. Raises when no stock is left at the last
    session: that is a reason to decide nothing, never to sell the whole book."""
    sectors, never = chosen_stocks(profile)
    only = picked_stocks(profile)
    if sectors is None and not never and only is None:
        return data
    # past prices are under store keys (`notes["key_of"]`, evaluation/profile_trials.py); live they are tickers
    key_of = (getattr(data, "notes", None) or {}).get("key_of") or {}
    never = {key_of.get(s, s) for s in never}
    only = None if only is None else {key_of.get(s, s) for s in only}
    off = [j for j, sym in enumerate(data.symbols)
           if sym in never or (only is not None and sym not in only)
           or (sectors is not None and data.sector.get(sym) not in sectors)]
    out = copy.copy(data)
    out.ok = np.array(data.ok, copy=True)
    out.ok[:, off] = False
    if doubt := (getattr(data, "notes", None) or {}).get("in_doubt"):
        # NO-3 (audit loop): what the owner took away is sold, never kept for a split in dispute (R1-QUANT-1)
        gone = {data.symbols[j] for j in off}
        out.notes = {**data.notes, "in_doubt": {s: w for s, w in doubt.items() if s not in gone}}
    if not out.ok[-1].any():
        raise ValueError("the profile's choice of stocks leaves no stock to choose from")
    return out
