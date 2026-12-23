"""M38 (decision 31): the run's profile as the engine reads it, once, at the session open.

`read(store, run, as_of)` asks `public.kb_engine_run_profile(p_run, p_as_of)` (migration 0103, service role only) for
the profile version in force at the session's open (point-in-time: a version saved after the run started applies from
the next session). A run started before profiles (`run.profile_id` is null) is not asked at all and has no profile:
the engine runs exactly as before (Kaibo default at the run's level).

What the engine does with it is kept here in one place, so the session start, the book's rules and the tests agree:
- `ENGINE_READS`: the settings the running engine honours today. A saved setting outside it is kept by the server
  (and shown greyed "coming soon" on the dashboard, `run_profile_field.live = false`) but changes nothing here.
  Each M38 story adds its own keys (and flips their `live` flag in its migration).
- `book_settings()`: a Custom profile's explicit book numbers (the sparse settings, never the filled-in defaults,
  so an unset key keeps the level's live book exactly as today). Only kind "custom" has any.
- `nets_in_force()`: the nets the saved version has off AND the engine honours (session_start's `nets_off` names
  only these); `not_read()`: saved as off but not read yet."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, time
from typing import Any
from zoneinfo import ZoneInfo

from kaibot.risk.gate import CUSTOM_BOOK_KEYS

log = logging.getLogger(__name__)
# settings that are honoured but never read by the engine: they change nothing in trading (#1909: whether a saved Custom
# version is tested on past prices; no start, session or decision ever looks at that test. 0120: how that test is run,
# and whether the database's notifier names the day's trades on the owner's phone)
NOT_TRADING: frozenset[str] = frozenset({"test_on_past_prices", "test_years", "test_costs", "test_pot", "test_nearby",
                                         "notify_trades"})
KINDS = ("default", "guided", "flexible", "custom")
# M38 B3 (#1907): Custom's book numbers (gate.CUSTOM_BOOK_KEYS); B2 (#1906): the market filter (Flexible, Custom).
# Later stories add their keys here.
# B5 (#1909): Custom's stocks, rule and daily loss cap (engine/profile_rules.py)
RULE_KEYS: frozenset[str] = frozenset({"universe", "universe_sectors", "universe_exclude", "rule", "enter_top_pct",
                                       "exit_top_pct", "atr_risk_pct", "schedule", "trend_exit", "daily_loss_pct",
                                       "own_signal", "own_signal_2", "stop_loss_pct", "take_profit_pct",
                                       "trade_day", "new_names_max", "own_signal_3", "own_weight", "own_weight_2",
                                       "own_weight_3", "own_score", "check_price_min", "check_traded_min",
                                       "check_jump_max", "check_average", "check_near_high", "check_rsi_max",
                                       "check_rise_6m", "checks_needed", "stop_swings", "break_even_pct",
                                       "trailing_stop_pct", "max_hold_days", "min_hold_days", "trend_exit_days",
                                       "market_avg_days", "market_fall_pct", "market_wait_days", "market_action",
                                       "market_come_back", "rebuy_wait_days", "stop_sell_part", "profit_sell_part",
                                       "week_loss_pct", "month_loss_pct", "losing_sales_max", "orders_max",
                                       "market_come_back", "universe_list_id", "universe_symbols", "size_by",
                                       "resize_off_pct", "max_traded_pct"})
# B4 (#1908): the per-run net switches the engine honours (Custom only).
NET_SWITCHES: frozenset[str] = frozenset({"pass_cap", "net_auto_halts"})
# B4 part 2: read by the backup guard (engine/watchdog.py, `main_run_net_off`) and by the database dead-man (0109)
MAIN_RUN_NETS: frozenset[str] = frozenset({"net_watchdog", "net_deadman"})
ENGINE_READS: frozenset[str] = frozenset({"level", *CUSTOM_BOOK_KEYS, "market_filter", *NET_SWITCHES, *MAIN_RUN_NETS,
                                          *RULE_KEYS})
FILTER_KINDS = ("flexible", "custom")  # the kinds that may switch the market filter off (0103's registry)

# every setting that is a net when it is off (`is_net` in the registry of 0103; off is null or false)
NETS = ("trend_exit", "run_end_pct", "max_name_pct", "max_sector_pct", "min_cash_pct", "max_gap_loss_pct",
        "daily_loss_pct", "pass_cap", "net_failsafe_stops", "net_watchdog", "net_deadman", "net_auto_halts")

# audit 8, E8-5: a limit at its widest number limits nothing, so it is that net switched off
# (kaibot.run_profile_net_is_off, migration 0103: the widest number of the registry; for the cash floor the smallest)
NET_WIDEST = {"run_end_pct": 100, "max_name_pct": 100, "max_sector_pct": 100, "min_cash_pct": 0,
              "max_gap_loss_pct": 100, "daily_loss_pct": 20}


def net_is_off(key: str, v: object) -> bool:
    """Is the net `key` off with the value `v`? false or null, or its widest number. 0 is a number, not false (E8-9)."""
    if v is None or v is False:
        return True
    widest = NET_WIDEST.get(key)
    if widest is None or isinstance(v, bool) or not isinstance(v, int | float):
        return False
    return v <= widest if key == "min_cash_pct" else v >= widest


class ProfileUnreadable(RuntimeError):
    """The run names a profile but its version in force could not be read: the session start fails and is tried
    again (buys wait; sales and the stops go on), never run on a guess."""


@dataclass(frozen=True)
class RunProfile:
    run_id: int
    profile_id: int
    kind: str
    version: int
    settings: Mapping[str, Any] = field(default_factory=dict)  # as saved (sparse)
    effective: Mapping[str, Any] = field(default_factory=dict)  # every key, defaults filled in
    nets_off: tuple[str, ...] = ()  # as saved: every net off, whether the engine reads it yet or not
    market_filter_off: bool = False

    @property
    def custom(self) -> bool:
        return self.kind == "custom"

    def book_settings(self) -> dict[str, Any] | None:
        """Custom's explicit book numbers (gate.custom_book_limits' input); None for every other kind."""
        if not self.custom:
            return None
        return {k: v for k, v in self.settings.items() if k in CUSTOM_BOOK_KEYS}

    def filter_off(self) -> bool:
        """M38 B2 (#1906): the run buys without the SPY 200-day market filter. Only Flexible and Custom may (the
        server refuses the key for the other kinds; a stray answer is ignored here too, fail safe = filter on)."""
        return self.kind in FILTER_KINDS and self.effective.get("market_filter") is False

    def engine_nets_off(self) -> frozenset[str]:
        """M38 B4 (#1908): the net switches this run has off (NET_SWITCHES). Only a Custom profile's count (the server
        lets no other kind save one; a stray answer is ignored: fail safe = every net on)."""
        if not self.custom:
            return frozenset()
        # the server's list and the settings must both say off: a switch they disagree on stays on
        return frozenset(k for k in self.nets_off if k in NET_SWITCHES and self.settings.get(k) is False)

    def nets_in_force(self) -> tuple[str, ...]:
        """The nets the engine may run without: the server's list, and for Custom every net its settings switch off
        (they are what the engine acts on: the loss cap, the trend exit, the limits). What `_judge_profile` asks the
        paper broker for and session_start names, so a list that misses one hides nothing (QA-Ops on #1961)."""
        own = [k for k in NETS if k in self.settings and net_is_off(k, self.settings[k])] if self.custom else []
        return tuple(k for k in dict.fromkeys((*self.nets_off, *own)) if k in ENGINE_READS)

    def not_read(self) -> tuple[str, ...]:
        return tuple(k for k in self.nets_off if k not in ENGINE_READS)

    def head(self) -> dict:
        """The profile's name tag for events: {id, kind, version}."""
        return {"id": self.profile_id, "kind": self.kind, "version": self.version}


def _whole(raw: Mapping, key: str) -> int:
    v = raw[key]
    if isinstance(v, bool) or not isinstance(v, int):
        raise ValueError(f"{key} must be a whole number, got {v!r}")
    return v


def parse(raw: Mapping | None, run_id: int) -> RunProfile | None:
    """kb_engine_run_profile's answer as a RunProfile. Anything missing, null, malformed or wrongly typed raises
    ProfileUnreadable (fail closed): a part that is not there is never read as "nothing is off"."""
    if raw is None:
        return None
    if isinstance(raw, list):  # PostgREST may wrap a scalar jsonb answer
        if len(raw) != 1:
            raise ProfileUnreadable(f"kb_engine_run_profile answered {len(raw)} rows")
        raw = raw[0]
        if raw is None:
            return None
    try:
        kind = raw["kind"]
        if kind not in KINDS:
            raise ValueError(f"unknown kind {kind!r}")
        if int(raw["run_id"]) != int(run_id):
            raise ValueError(f"answer for run {raw['run_id']}, asked for {run_id}")
        settings, effective, nets = raw["settings"], raw["effective"], raw["nets_off"]
        if not isinstance(settings, Mapping) or not isinstance(effective, Mapping):
            raise ValueError("settings and effective must be objects")
        if not isinstance(nets, list) or not all(isinstance(x, str) for x in nets):
            raise ValueError("nets_off must be a list of keys")
        return RunProfile(run_id=int(run_id), profile_id=_whole(raw, "profile_id"), kind=kind,
                          version=_whole(raw, "version"), settings=dict(settings), effective=dict(effective),
                          nets_off=tuple(nets), market_filter_off=raw.get("market_filter_off") is True)
    except (KeyError, TypeError, ValueError) as e:
        raise ProfileUnreadable(f"kb_engine_run_profile: {type(e).__name__}: {e}") from e


def read(store, run: Mapping, as_of: datetime) -> RunProfile | None:
    """The profile version in force at `as_of` for `run` (None: the run has no profile)."""
    if run.get("profile_id") is None:
        return None
    try:
        raw = store.rpc_public("kb_engine_run_profile", {"p_run": int(run["id"]), "p_as_of": as_of.isoformat()})
    except Exception as e:
        raise ProfileUnreadable(f"kb_engine_run_profile: {type(e).__name__}: {e}"[:200]) from e
    p = parse(raw, int(run["id"]))
    if p is None:  # the run names a profile but no version existed at the open: never guess one
        raise ProfileUnreadable(f"run {run['id']} names profile {run['profile_id']} but no version was in force")
    return p


def main_run_net_off(store, key: str, broker: object, now: datetime) -> bool:
    """M38 B4 part 2 (#1908): the main run (the one on the paper account) has this net off: a Custom profile, its
    version in force at today's open (09:30 New York), a broker proven paper, and not a version whose session the
    engine refused (it then runs with every net). Never raises: whatever cannot be read keeps the net on.
    kaibot.main_run_net_off (migration 0109) is the same rule for the database dead-man."""
    from kaibot.engine.profile_limits import broker_is_paper

    try:
        run = store.active_run()
        if not run or run.get("profile_id") is None or not broker_is_paper(broker):
            return False
        ny = ZoneInfo("America/New_York")
        p = read(store, run, datetime.combine(now.astimezone(ny).date(), time(9, 30), ny).astimezone(UTC))
        if p is None or not p.custom or key not in p.nets_off:
            return False
        rows = store.select("event", {"run_id": f"eq.{run['id']}", "type": "eq.session_start", "order": "id.desc",
                                      "limit": "1"})
        # a refusal counts unless it clearly names another version: only a clear answer switches a net off
        last = max(rows, key=lambda r: int(r.get("id") or 0))["payload"] if rows else {}
        if last.get("profile_refused", False) is not False:
            of = (last.get("profile") or {}).get("version")
            return isinstance(of, int) and not isinstance(of, bool) and of != p.version
        return True
    except Exception:
        log.exception("the run's %s switch could not be read: the net stays on", key)
        return False
