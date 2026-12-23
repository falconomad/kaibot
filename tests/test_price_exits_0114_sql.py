"""Migrations 0114, 0116 and 0117: Custom's own exits and weak-market settings in the registry. The file
checks need nothing; the SQL checks need KAIBOT_TEST_PG (CI builds it), never Supabase."""

from __future__ import annotations

import pytest
from test_run_profiles_sql import ROOT, db, do_save, j, needs_pg, save_err  # noqa: F401  (db: the fixture)

from kaibot.engine.profile_rules import PRICE_EXITS

FILES = {114: "0114_run_profile_price_exits.sql", 116: "0116_run_profile_more_exits.sql",
         117: "0117_run_profile_market_weak.sql"}


@pytest.mark.parametrize("n", FILES)
def test_the_file_has_the_level_guard_and_drops_nothing(n):
    text = (ROOT / "migrations" / FILES[n]).read_text()
    body = "\n".join(x for x in text.splitlines() if not x.lstrip().startswith("--")).lower()
    assert f"if lvl > {n} then" in body and body.strip().startswith("begin;") and body.strip().endswith("commit;")
    for bad in ("drop ", "delete ", "truncate ", "alter table", "grant ", "update kaibot"):
        assert bad not in body, bad


@needs_pg
@pytest.mark.usefixtures("db")
def test_the_ranges_are_the_engines_and_both_are_off_and_no_nets():
    f = {x["key"]: x for x in j("public.kb_profile_capabilities()")["fields"]}
    for key, _, lo, hi, _ in PRICE_EXITS:
        x = f[key]
        assert (x["min"], x["max"], x["default"]) == (lo, hi, None)
        assert x["off_ok"] and x["live"] and not x["is_net"] and x["kinds"] == ["custom"]
    assert f["trend_exit_days"]["options"] == ["50", "100", "200"] and f["trend_exit_days"]["default"] == "100"


@needs_pg
@pytest.mark.usefixtures("db")
def test_saved_and_off_is_no_net_off():
    p = do_save("custom", "exits 0114", {"stop_loss_pct": 8, "take_profit_pct": 25})
    assert (p["effective"]["stop_loss_pct"], p["effective"]["take_profit_pct"]) == (8, 25)
    more = {"stop_swings": 2.5, "break_even_pct": 10, "trailing_stop_pct": 12, "max_hold_days": 60, "min_hold_days": 5,
            "trend_exit_days": "200"}
    p = do_save("custom", "exits 0116", more)
    assert {k: p["effective"][k] for k in more} == more and p["nets_off"] == []
    q = do_save("custom", "exits 0114 off", {"stop_loss_pct": None, "take_profit_pct": None})
    assert q["effective"]["stop_loss_pct"] is None and q["nets_off"] == []


@needs_pg
@pytest.mark.usefixtures("db")
@pytest.mark.parametrize("key,bad", [("stop_loss_pct", 0.5), ("stop_loss_pct", 51), ("take_profit_pct", 1),
                                     ("take_profit_pct", 501), ("stop_loss_pct", "8"), ("trailing_stop_pct", 51),
                                     ("max_hold_days", 1), ("min_hold_days", 2.5), ("trend_exit_days", "90")])
def test_outside_the_range_is_refused_at_the_save(key, bad):
    e = save_err("custom", "exits bad", {key: bad})
    assert "22023" in e and f"HINT:  {key}" in e, e


@needs_pg
@pytest.mark.usefixtures("db")
def test_another_kind_cannot_set_it():
    assert "22023" in save_err("flexible", "exits flex", {"stop_loss_pct": 8})


@needs_pg
@pytest.mark.usefixtures("db")
@pytest.mark.parametrize("rule", ["trend_momentum", "own_rule"])
def test_a_shortest_time_above_the_longest_is_refused(rule):
    e = save_err("custom", "exits time", {"rule": rule, "min_hold_days": 20, "max_hold_days": 10})
    assert "22023" in e and "HINT:  min_hold_days" in e, e
    assert do_save("custom", f"exits time {rule}", {"rule": rule, "min_hold_days": 10, "max_hold_days": 10})


@needs_pg
@pytest.mark.usefixtures("db")
def test_the_weak_market_settings_are_the_engines():
    from kaibot.strategies.momentum import MARKET_ACTIONS

    f = {x["key"]: x for x in j("public.kb_profile_capabilities()")["fields"]}
    assert f["market_action"]["options"] == list(MARKET_ACTIONS) and f["market_action"]["default"] == "stop_buying"
    want = {"market_avg_days": "150", "market_fall_pct": 12, "market_wait_days": 3, "market_action": "sell_all",
            "market_come_back": True}
    assert all(f[k]["live"] and not f[k]["is_net"] and f[k]["kinds"] == ["custom"] for k in want)
    p = do_save("custom", "weak 0117", want)
    assert {k: p["effective"][k] for k in want} == want and p["nets_off"] == []
    for bad in ({"market_avg_days": "50"}, {"market_wait_days": 0}, {"market_action": "short"}, {"market_fall_pct": 2}):
        e = save_err("custom", "weak bad", bad)
        assert "22023" in e and f"HINT:  {next(iter(bad))}" in e, e
