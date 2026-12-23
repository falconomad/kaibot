"""Migration 0114: Custom's stop loss and take profit in the settings registry. The file check needs nothing; the SQL
checks need KAIBOT_TEST_PG (CI builds it), never Supabase."""

from __future__ import annotations

import pytest
from test_run_profiles_sql import ROOT, db, do_save, j, needs_pg, save_err  # noqa: F401  (db: the fixture)

from kaibot.engine.profile_rules import PRICE_EXITS

M114 = ROOT / "migrations" / "0114_run_profile_price_exits.sql"


def test_0114_has_the_level_guard_and_drops_nothing():
    body = "\n".join(x for x in M114.read_text().splitlines() if not x.lstrip().startswith("--")).lower()
    assert "if lvl > 114 then" in body and body.strip().startswith("begin;") and body.strip().endswith("commit;")
    for bad in ("drop ", "delete ", "truncate ", "alter table", "grant ", "update "):
        assert bad not in body, bad


@needs_pg
@pytest.mark.usefixtures("db")
def test_the_ranges_are_the_engines_and_both_are_off_and_no_nets():
    f = {x["key"]: x for x in j("public.kb_profile_capabilities()")["fields"]}
    for key, _, lo, hi in PRICE_EXITS:
        x = f[key]
        assert (x["min"], x["max"], x["default"]) == (lo, hi, None)
        assert x["off_ok"] and x["live"] and not x["is_net"] and x["kinds"] == ["custom"]


@needs_pg
@pytest.mark.usefixtures("db")
def test_saved_and_off_is_no_net_off():
    p = do_save("custom", "exits 0114", {"stop_loss_pct": 8, "take_profit_pct": 25})
    assert (p["effective"]["stop_loss_pct"], p["effective"]["take_profit_pct"]) == (8, 25)
    q = do_save("custom", "exits 0114 off", {"stop_loss_pct": None, "take_profit_pct": None})
    assert q["effective"]["stop_loss_pct"] is None and q["nets_off"] == []


@needs_pg
@pytest.mark.usefixtures("db")
@pytest.mark.parametrize("key,bad", [("stop_loss_pct", 0.5), ("stop_loss_pct", 51), ("take_profit_pct", 1),
                                     ("take_profit_pct", 501), ("stop_loss_pct", "8")])
def test_outside_the_range_is_refused_at_the_save(key, bad):
    e = save_err("custom", "exits bad", {key: bad})
    assert "22023" in e and f"HINT:  {key}" in e, e


@needs_pg
@pytest.mark.usefixtures("db")
def test_another_kind_cannot_set_it():
    assert "22023" in save_err("flexible", "exits flex", {"stop_loss_pct": 8})
