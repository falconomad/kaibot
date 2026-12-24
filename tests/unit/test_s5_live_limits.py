"""Audit 4, S-5 (P2): the limits that govern the live multi-day book, in the engine's heartbeat, and no dead settings.

`config/profiles.yaml` `levels` (Hunter: daily stop 3%, 8 positions, run end 12%) govern only the retired intraday
path; the live book holds up to 30 names and ends at 27%. (Its daily stop is the level's: audit 8, E8-7.) The
heartbeat's `multi_day.limits` block (LiveDaily.limits_block) says what does govern it, so the dashboard can show the
truth; its keys are pinned here (a frontend reads them). And every key of `all_levels` has a reader in src/."""

from __future__ import annotations

import re
from pathlib import Path

import yaml
from test_live_daily import EQ0, POL, RID, Harness, data  # noqa: F401  (the module's fixture)

from kaibot.engine import live_daily as ld
from kaibot.engine.daily import momentum_limits
from kaibot.risk.profiles import DEFAULT_PATH, load_profiles, rule_book_limits
from kaibot.strategies import momentum as mom

ROOT = Path(__file__).resolve().parents[2]


def test_the_limits_keys_are_stable():
    assert ld.LIMITS_KEYS == ("rule", "max_names", "name_cap_pct", "sector_cap_pct", "gross_cap_pct",
                              "cash_floor_pct", "cash_reserve_pct", "book_line_pct", "leverage", "gap_scenario",
                              "daily_stop")


def test_the_heartbeat_reports_the_live_books_limits_at_hunter(data, tmp_path):  # noqa: F811
    s = mom.VERSIONS["trend_momentum"]
    hunter = load_profiles()["aggressive"]
    lim = ld.live_limits(s, hunter, rule_book_limits("trend_momentum", "aggressive", research=True))
    h = Harness(data, s, ld.live_builder(s, lim), tmp_path)
    got = h.live.status()["limits"]
    assert tuple(got) == ld.LIMITS_KEYS
    assert got == {"rule": "trend_momentum", "max_names": 30, "name_cap_pct": 20.0, "sector_cap_pct": 40.0,
                   "gross_cap_pct": 100.0, "cash_floor_pct": 1.0, "cash_reserve_pct": 3.0, "book_line_pct": 27.0,
                   "leverage": False, "gap_scenario": {"cap_pct": 15.0, "shock_pct": 10.0}, "daily_stop": None}
    h.live.daily_stop_pct = lambda: 3.0  # audit 8, E8-7: the engine's own cap (tests/unit/test_profile_rules.py)
    assert h.live.status()["limits"]["daily_stop"] == 3.0
    # not the intraday level's numbers (8 positions, a 12% run end)
    assert got["max_names"] != 8 and got["book_line_pct"] != 12.0


def test_a_retired_rule_has_no_limits_block(data, tmp_path):  # noqa: F811
    s = mom.VERSIONS["trend_momentum"]
    h = Harness(data, s, ld.live_builder(s, momentum_limits(s, POL, 100.0)), tmp_path)
    assert "limits" in h.live.status()
    h.journal.append("md_retired", {"rule": s.name, "run_id": RID, "session": str(data.day(300)),
                                    "drawdown_pct": 30.0, "end_pct": 27.0, "peak": EQ0, "retirement_id": "x"})
    assert "limits" not in h.live.status()


# every all_levels key -> a pattern its reader matches in src/ (a key without one is dead: remove it or read it)
READERS = {
    "allow_short": r"allow_short=common\[\"allow_short\"\]",
    "allow_leverage": r"get\(\"allow_leverage\"",
    "allow_overnight": r"get\(\"allow_overnight\"",
    "max_quote_age_s": r"common\[\"max_quote_age_s\"\]",
}


def test_every_all_levels_key_has_a_reader():
    cfg = yaml.safe_load(DEFAULT_PATH.read_text())
    keys = set(cfg["all_levels"])
    assert keys == set(READERS), f"a key without a known reader (dead) or a reader without a key: {keys ^ set(READERS)}"
    src = "\n".join(p.read_text() for p in (ROOT / "src" / "kaibot").rglob("*.py"))
    for k, pat in READERS.items():
        assert re.search(pat, src), f"all_levels.{k} has no reader in src/"
