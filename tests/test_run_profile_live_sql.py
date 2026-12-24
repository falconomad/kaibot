"""M38: which run-profile settings the engine reads (`kaibot.run_profile_field.live`), migration by migration.

The dashboard greys a setting the engine ignores (M27, "only true things"), so `live` must say exactly what the code
honours: `engine/run_profile.ENGINE_READS`. Each M38 story flips its own keys in its own migration:
0103 the level (#1905); 0104 Custom's book numbers (#1907 part 2); 0105 the market filter (#1906);
0106 the pass cap and the automatic halts (#1908); 0107 stocks, rule
settings and the daily loss cap (#1909, tests/test_profile_trials_sql.py: it does more than flip flags)."""

from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

from kaibot.engine.run_profile import ENGINE_READS, NOT_TRADING

ROOT = Path(__file__).resolve().parents[1]
PG = os.environ.get("KAIBOT_TEST_PG")
# in the registry's order (run_profile_field.ord)
LIVE = ["level", "universe", "universe_sectors", "universe_list_id", "universe_symbols", "universe_exclude", "rule",
        "max_names", "enter_top_pct", "exit_top_pct", "atr_risk_pct", "schedule", "market_filter",
        "trend_exit", "run_end_pct", "max_name_pct",
        "max_exposure_pct", "max_sector_pct", "min_cash_pct", "max_gap_loss_pct", "daily_loss_pct", "pass_cap",
        "net_watchdog", "net_deadman", "net_auto_halts", "test_on_past_prices", "own_signal", "own_signal_2",
        "stop_loss_pct", "take_profit_pct",
        "trade_day", "new_names_max", "own_signal_3", "own_weight", "own_weight_2", "own_weight_3",
        "own_score", "check_price_min", "check_traded_min", "check_jump_max", "check_average",
        "check_near_high", "check_rsi_max", "check_rise_6m", "checks_needed",
        "stop_swings", "break_even_pct", "trailing_stop_pct", "max_hold_days", "min_hold_days", "trend_exit_days",
        "market_avg_days", "market_fall_pct", "market_wait_days", "market_action", "market_come_back",
        "rebuy_wait_days", "stop_sell_part", "profit_sell_part", "week_loss_pct", "month_loss_pct", "losing_sales_max",
        "orders_max",
        "size_by", "resize_off_pct", "max_traded_pct",
        "test_years", "test_costs", "test_pot", "test_nearby", "notify_trades"]
FLIPS = {"0104_run_profile_book_live.sql": {"max_name_pct", "max_exposure_pct", "max_sector_pct", "max_names",
                                            "min_cash_pct", "max_gap_loss_pct", "run_end_pct"},
         "0105_run_profile_market_filter_live.sql": {"market_filter"},
         "0106_run_profile_net_switches_live.sql": {"pass_cap", "net_auto_halts"}}


def test_live_is_exactly_what_the_engine_reads():
    assert set(LIVE) == set(ENGINE_READS) | NOT_TRADING and not ENGINE_READS & NOT_TRADING


@pytest.mark.parametrize("name", sorted(FLIPS))
def test_each_flip_migration_has_the_guard_and_changes_only_live(name):
    text = (ROOT / "migrations" / name).read_text()
    num = int(name[:4])
    body = "\n".join(ln for ln in text.splitlines() if not ln.lstrip().startswith("--")).lower()
    assert f"if lvl > {num} then" in body and body.strip().startswith("begin;") and body.strip().endswith("commit;")
    for bad in ("drop ", "delete ", "truncate ", "alter table", "create table", "grant ", "revoke "):
        assert bad not in body, bad
    keys = set(re.findall(r"'([a-z_]+)'", body.split("update kaibot.run_profile_field set live = true")[1]))
    assert keys == FLIPS[name]


def test_the_database_marks_exactly_these_live():
    if not PG:
        pytest.skip("set KAIBOT_TEST_PG")
    import shlex
    import subprocess

    r = subprocess.run(["psql", *shlex.split(PG), "-X", "-tA", "-q", "-c",
                        "select string_agg(key, ',' order by ord) from kaibot.run_profile_field where live"],
                       capture_output=True, text=True, timeout=60, check=True)
    assert r.stdout.strip().split(",") == LIVE


def test_the_engines_list_of_nets_is_the_registrys():
    if not PG:
        pytest.skip("set KAIBOT_TEST_PG")
    import shlex
    import subprocess

    from kaibot.engine.run_profile import NETS

    r = subprocess.run(["psql", *shlex.split(PG), "-X", "-tA", "-q", "-c",
                        "select string_agg(key, ',') from kaibot.run_profile_field where is_net"],
                       capture_output=True, text=True, timeout=60, check=True)
    assert set(r.stdout.strip().split(",")) == set(NETS)
