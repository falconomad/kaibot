"""Load aggressiveness profiles from config/profiles.yaml into validated RiskPolicy objects."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import yaml

from kaibot.risk.gate import BOOK_HARD_CEILINGS, BookLimits, RiskPolicy, tighten_book, validate_book, validate_policy

DEFAULT_PATH = Path(__file__).resolve().parents[3] / "config" / "profiles.yaml"


def load_profiles(path: Path = DEFAULT_PATH) -> dict[str, RiskPolicy]:
    cfg = yaml.safe_load(path.read_text())
    common = cfg["all_levels"]
    out: dict[str, RiskPolicy] = {}
    for name, lv in cfg["levels"].items():
        pol = RiskPolicy(
            risk_per_trade_pct=lv["risk_per_trade_pct"],
            max_position_pct=lv["max_position_pct"],
            # PRD v2: open risk may never exceed the room left before the daily stop
            max_open_risk_pct=lv["daily_stop_pct"],
            max_daily_loss_pct=lv["daily_stop_pct"],
            max_positions=lv["max_positions"],
            max_entries_per_day=lv["max_entries_per_day"],
            run_drawdown_end_pct=lv["run_drawdown_end_pct"],
            max_quote_age_s=common["max_quote_age_s"],
            allow_short=common["allow_short"],
        )
        validate_policy(pol)
        out[name] = pol
    return out


def allow_leverage(path: Path = DEFAULT_PATH) -> bool:
    """Audit 4, S-1: `all_levels.allow_leverage`, read (before, no code did). The hard ceiling is no leverage, so
    profiles may only say false (a file without the key says false); true is refused (ValueError: the engine does
    not start). With it false the pre-send gate keeps a running cash budget (engine/execution.CashBudget): cash never
    below zero after a send, so gross at live prices is at most 100% of equity."""
    cfg = yaml.safe_load(path.read_text())
    v = (cfg.get("all_levels") or {}).get("allow_leverage", False)
    if v is not False:
        raise ValueError(f"profile all_levels.allow_leverage={v!r}: the hard ceiling is no leverage (false only)")
    return False


def intraday_enabled(path: Path = DEFAULT_PATH) -> bool:
    """M10 1.19 (#444): whether the live engine builds the intraday path (profiles.yaml `intraday.enabled`). Off
    unless the file says `true`: a file without the key (an older copy) runs no intraday rule."""
    cfg = yaml.safe_load(path.read_text())
    return (cfg.get("intraday") or {}).get("enabled") is True


def load_strategies(path: Path = DEFAULT_PATH, intraday: bool | None = None) -> dict[str, list[str]]:
    """Which live strategies each level runs (profiles.yaml `strategies`). Shadow strategies are separate.

    `intraday`: None (the live engine) reads the file's own switch; True gives the levels' lists whatever the
    switch says (the owner-config replays and the tests of the levels themselves: research, not the live loop).

    M10 1.19 (#444): the levels' intraday rules count only with `intraday.enabled: true`; with it off (the live
    default) every level's list is empty, so the engine built from this map has no intraday path at all.
    With KAIBOT_MULTIDAY=on (read now, from the environment) the multi-day rules switched on in `multi_day.rules`
    are added to every level; with it off (the default) the lists are exactly the levels' own."""
    cfg = yaml.safe_load(path.read_text())
    from kaibot.strategies.registry import DEFAULT_LIVE, multi_day_enabled

    md = enabled_multi_day(path) if multi_day_enabled() else []
    if not ((cfg.get("intraday") or {}).get("enabled") is True if intraday is None else intraday):
        return {name: [*md] for name in cfg["levels"]}
    return {name: [*(lv.get("strategies") or DEFAULT_LIVE), *md] for name, lv in cfg["levels"].items()}


@dataclass(frozen=True)
class MultiDayRule:
    """One multi-day rule's live settings (profiles.yaml `multi_day.rules`)."""

    name: str
    enabled: bool
    max_exposure_pct: dict[str, float]  # level -> gross and overnight cap of the rule (% of equity)
    retire_drawdown_pct: dict[str, float]  # level -> the experiment's retirement trigger (run drawdown, %)
    # #875 (owner, 4 Dec 2026, decision 23): what an experiment is called and the day it is reviewed. Records only:
    # the engine does not stop the rule on that day; the owner reviews it (docs/decisions/23_owner_research_*.md)
    experiment_label: str | None = None
    experiment_ends_on: date | None = None


def load_multi_day_rules(path: Path = DEFAULT_PATH) -> dict[str, MultiDayRule]:
    """`multi_day.rules`, validated: a known multi-day rule; a rule that is `enabled` passed Gate B or is a stakeholder
    experiment (registry.may_run_on_paper) and has a cap and a retirement trigger for every level; every cap is a
    number in (0, BOOK_HARD_CEILINGS.max_gross_pct] (tighten-only). Anything else refuses to load (ValueError)."""
    from kaibot.strategies import registry

    cfg = yaml.safe_load(path.read_text())
    levels = set(cfg["levels"])
    out: dict[str, MultiDayRule] = {}
    for name, body in ((cfg.get("multi_day") or {}).get("rules") or {}).items():
        if name not in registry.RESEARCH_ONLY:
            raise ValueError(f"multi_day.rules: {name!r} is not a multi-day rule")
        if True in body or False in body:  # YAML 1.1 reads a bare `on:` / `off:` key as a boolean
            raise ValueError(f"multi_day.rules.{name}: use `enabled: true|false`, not `on`/`off`")
        on = body.get("enabled", False)
        if not isinstance(on, bool):
            raise ValueError(f"multi_day.rules.{name}.enabled must be true or false")
        maps = {}
        for key in ("max_exposure_pct", "retire_drawdown_pct"):
            raw = body.get(key) or {}
            if set(raw) - levels:
                raise ValueError(f"multi_day.rules.{name}.{key}: unknown level(s) {sorted(set(raw) - levels)}")
            if on and set(raw) != levels:
                raise ValueError(f"multi_day.rules.{name}.{key} needs a value for every level")
            vals = {}
            for lv, v in raw.items():
                if isinstance(v, bool) or not isinstance(v, int | float) or not math.isfinite(v) or v <= 0:
                    raise ValueError(f"multi_day.rules.{name}.{key}.{lv}={v!r} must be a number > 0")
                vals[lv] = float(v)
            maps[key] = vals
        for lv, cap in maps["max_exposure_pct"].items():
            if cap > BOOK_HARD_CEILINGS.max_gross_pct:
                raise ValueError(f"multi_day.rules.{name}.max_exposure_pct.{lv}={cap:g} loosens the hard ceiling "
                                 f"({BOOK_HARD_CEILINGS.max_gross_pct:g})")
        if on and not registry.may_run_on_paper(name):
            raise ValueError(f"multi_day.rules.{name} is on, but it has not passed Gate B and is not a stakeholder "
                             "experiment (strategies/registry.EVIDENCE)")
        label, ends = body.get("experiment_label"), body.get("experiment_ends_on")
        if label is not None and (not isinstance(label, str) or not label.strip()):
            raise ValueError(f"multi_day.rules.{name}.experiment_label must be a non-empty text")
        if ends is not None and (not isinstance(ends, date) or isinstance(ends, bool)):
            raise ValueError(f"multi_day.rules.{name}.experiment_ends_on must be a date (YYYY-MM-DD), not {ends!r}")
        out[name] = MultiDayRule(name, on, maps["max_exposure_pct"], maps["retire_drawdown_pct"], label, ends)
    return out


def enabled_multi_day(path: Path = DEFAULT_PATH) -> list[str]:
    """The multi-day rules switched on for the live (paper) path, in registry order (used only when
    KAIBOT_MULTIDAY=on)."""
    from kaibot.strategies import registry

    rules = load_multi_day_rules(path)
    return [s.name for s in registry.MULTI_DAY if s.name in rules and rules[s.name].enabled]


def rule_exposure_pct(name: str, level: str, path: Path = DEFAULT_PATH) -> float:
    """The exposure cap a multi-day rule trades under at `level` (the `exposure_pct` of engine/daily.momentum_limits
    and momentum_builder). A rule without a configured cap gets 0: it may hold nothing."""
    r = load_multi_day_rules(path).get(name)
    return float(r.max_exposure_pct.get(level, 0.0)) if r is not None else 0.0


def rule_book_limits(name: str, level: str, path: Path = DEFAULT_PATH, *, research: bool = False) -> BookLimits:
    """The level's multi-day book limits tightened by the rule's exposure cap: gross and overnight both at most the
    cap (never above the level's value: live with allow_overnight false the overnight cap stays 0), and the book's
    run end at most the rule's retirement trigger (#206). Validated against the level (tighten-only) and
    BOOK_HARD_CEILINGS."""
    base = load_book_limits(path, research=research)[level]
    cap = rule_exposure_pct(name, level, path)
    out = {"max_gross_pct": min(base.max_gross_pct, cap), "max_overnight_pct": min(base.max_overnight_pct, cap)}
    r = load_multi_day_rules(path).get(name)
    retire = r.retire_drawdown_pct.get(level) if r is not None else None
    if retire is not None:  # #206: the retirement trigger is the book's run end (engine-enforced; the smaller wins)
        out["run_drawdown_end_pct"] = min(base.run_drawdown_end_pct, float(retire))
    return tighten_book(base, out)


def experiments(names_on, level: str, path: Path = DEFAULT_PATH) -> list[dict]:
    """The label rows for the multi-day rules among `names_on` that carry a Gate B verdict, for the engine journal
    (`session_start.experiments`) and the heartbeat (`detail.experiments`). Empty for an intraday-only session."""
    from kaibot.strategies import registry

    names = [n for n in registry.multi_day_names(names_on) if registry.evidence(n) is not None]
    if not names:
        return []
    rules = load_multi_day_rules(path)
    out = []
    for n in names:
        e, r = registry.evidence(n), rules.get(n)
        out.append({"strategy": n, "evidence": e.status, "experiment": e.experiment, "label": e.label,
                    "real_money": e.real_money, "decided": e.decided, "decision": e.decision, "level": level,
                    "max_exposure_pct": r.max_exposure_pct.get(level) if r else 0.0,
                    "retire_drawdown_pct": r.retire_drawdown_pct.get(level) if r else None,
                    # #1289: the owner's review date (experiment_ends_on), a record only: nothing acts on it
                    "ends_on": str(r.experiment_ends_on) if r and r.experiment_ends_on else None})
    return out


def load_book_limits(path: Path = DEFAULT_PATH, *, research: bool = False) -> dict[str, BookLimits]:
    """Book limits per level for multi-day sleeves (profiles.yaml `multi_day`; confirmed by the stakeholder on
    13 Nov 2026, decision 15 section 11), validated against BOOK_HARD_CEILINGS.

    Live (`research=False`): while `all_levels.allow_overnight` is false no multi-day sleeve may hold anything over
    the close, so `max_overnight_pct` is 0. `research=True` (the ten-year test with SimBroker) keeps the values."""
    cfg = yaml.safe_load(path.read_text())
    md = cfg["multi_day"]["levels"]
    overnight_ok = cfg["all_levels"].get("allow_overnight", False)
    if not isinstance(overnight_ok, bool):  # #1595 R6-12: bool("false") is True; only a YAML true/false is read
        raise ValueError(f"all_levels.allow_overnight={overnight_ok!r} must be true or false")
    out: dict[str, BookLimits] = {}
    for name in cfg["levels"]:
        lim = BookLimits(**_book_fields(name, dict(md[name])))
        if not (research or overnight_ok):
            lim = BookLimits(**{**lim.__dict__, "max_overnight_pct": 0.0})
        validate_book(lim)
        out[name] = lim
    return out


BOOK_OPTIONAL = ("max_index_pct",)  # absent = its default (0: no index fund), the tightest value


def _book_fields(level: str, lv: dict) -> dict:
    """#1595 (audit 6, R6-12): a level's `multi_day` book values, strictly. Every BookLimits field but
    BOOK_OPTIONAL must be there (a missing key no longer takes the dataclass default, which may be looser); each is
    a real number (a YAML boolean or text is refused, `float(true)` was 1.0); `max_names` a whole number. Unknown
    keys are refused by BookLimits itself. Ceilings are then checked by `validate_book`."""
    fields = [f for f in BookLimits.__dataclass_fields__ if f not in BOOK_OPTIONAL]
    missing = [f for f in fields if f not in lv]
    if missing:
        raise ValueError(f"multi_day.levels.{level}: missing {', '.join(missing)}")
    out = {}
    for k, v in lv.items():
        if isinstance(v, bool) or not isinstance(v, int | float) or not math.isfinite(v):
            raise ValueError(f"multi_day.levels.{level}.{k}={v!r} must be a number")
        if k == "max_names" and float(v) != int(v):
            raise ValueError(f"multi_day.levels.{level}.max_names={v!r} must be a whole number")
        out[k] = int(v) if k == "max_names" else float(v)
    return out


def book_limits_provisional(path: Path = DEFAULT_PATH) -> bool:
    """False since 13 Nov 2026: the stakeholder confirmed the level values (decision 15 section 11)."""
    return bool(yaml.safe_load(path.read_text())["multi_day"].get("provisional", True))


LIVE_UNIVERSES = ("tickers", "full_index")


def live_universe(path: Path = DEFAULT_PATH) -> str:
    """#849 (audit 3, 10C.7): the live multi-day path's universe, `multi_day.live_universe` ("tickers" when absent):
    "tickers", the index members the daily store holds under their plain ticker (audit 3 E-1, #824); "full_index",
    every member, its store key mapped to its ticker at the view's boundary (engine/live_daily.widen). A file in the
    release, read once at the engine's start: the live engine changes universe only with a release, never
    mid-session. Any other value is refused (the engine does not start)."""
    v = (yaml.safe_load(path.read_text()).get("multi_day") or {}).get("live_universe", "tickers")
    if v not in LIVE_UNIVERSES:
        raise ValueError(f"multi_day.live_universe={v!r} must be one of {', '.join(LIVE_UNIVERSES)}")
    return str(v)


PASS_CAP_DEFAULT = (120, 1.5)  # E-9 (#1194): orders per send pass, and their value as a multiple of equity


def pass_cap(path: Path = DEFAULT_PATH) -> tuple[int, float]:
    """E-9 (fourth audit, #1194): `multi_day.pass_cap` {max_orders, max_turnover}: the most one pass of the live
    send loop sends, in orders (sales and buys) and in value as a multiple of the account's equity. A backstop
    independent of the portfolio builder (which bounds the plan): generous, never binding on a normal day (a full
    turnover of a 30-name book is 60 orders and 2x the invested value at most). Absent: PASS_CAP_DEFAULT. A value
    that is not a positive number is refused (the engine does not start)."""
    v = (yaml.safe_load(path.read_text()).get("multi_day") or {}).get("pass_cap") or {}
    n = v.get("max_orders", PASS_CAP_DEFAULT[0])
    x = v.get("max_turnover", PASS_CAP_DEFAULT[1])
    if isinstance(n, bool) or not isinstance(n, int) or n < 1 or isinstance(x, bool) \
            or not isinstance(x, (int, float)) or not x > 0:
        raise ValueError(f"multi_day.pass_cap={v!r}: max_orders a positive whole number, max_turnover above 0")
    return int(n), float(x)
