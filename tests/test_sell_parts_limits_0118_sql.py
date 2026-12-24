"""Migration 0118: Custom's part sales, the wait before buying back and the limits on new buys in the registry. The
file check needs nothing; the SQL checks need KAIBOT_TEST_PG (CI builds it), never Supabase."""

from __future__ import annotations

import pytest
from test_run_profiles_sql import ROOT, db, do_save, j, needs_pg, save_err  # noqa: F401  (db: the fixture)

from kaibot.engine.profile_rules import LIMITS, ORDERS_NET, PARTS

SETS = {"rebuy_wait_days": 10, "stop_sell_part": "half", "profit_sell_part": "third", "week_loss_pct": 4.5,
        "month_loss_pct": 8, "losing_sales_max": 5, "orders_max": 12}


def test_the_file_has_the_level_guard_and_drops_nothing():
    text = (ROOT / "migrations" / "0118_run_profile_sell_parts_limits.sql").read_text()
    body = "\n".join(x for x in text.splitlines() if not x.lstrip().startswith("--")).lower()
    assert "if lvl > 118 then" in body and body.strip().startswith("begin;") and body.strip().endswith("commit;")
    for bad in ("drop ", "delete ", "truncate ", "alter table", "grant ", "update kaibot"):
        assert bad not in body, bad


@needs_pg
@pytest.mark.usefixtures("db")
def test_the_ranges_are_the_engines_and_every_default_is_the_run_without_it():
    f = {x["key"]: x for x in j("public.kb_profile_capabilities()")["fields"]}
    assert all(f[k]["live"] and not f[k]["is_net"] and f[k]["kinds"] == ["custom"] for k in SETS)
    for key, _, lo, hi, *_ in LIMITS:
        assert (f[key]["min"], f[key]["max"], f[key]["default"], f[key]["off_ok"]) == (lo, hi, None, True)
    for key, (_, options) in PARTS.items():
        assert (f[key]["options"], f[key]["default"], f[key]["off_ok"]) == (list(options), "all", False)
    x = f["orders_max"]
    assert (x["min"], x["max"], x["default"], x["off_ok"]) == (1, ORDERS_NET, ORDERS_NET, False)


@needs_pg
@pytest.mark.usefixtures("db")
def test_saved_and_read_back_and_no_net_is_off():
    p = do_save("custom", "limits 0118", SETS)
    assert {k: p["effective"][k] for k in SETS} == SETS and p["nets_off"] == []
    q = do_save("custom", "limits 0118 off", {"week_loss_pct": None})  # off is null, or left out as the website does
    off = ("rebuy_wait_days", "week_loss_pct", "month_loss_pct", "losing_sales_max")
    assert [q["effective"][k] for k in off] == [None] * 4 and q["nets_off"] == []
    assert q["effective"]["orders_max"] == 120


@needs_pg
@pytest.mark.usefixtures("db")
@pytest.mark.parametrize("key,bad", [("rebuy_wait_days", 0), ("rebuy_wait_days", 251), ("rebuy_wait_days", 1.5),
                                     ("stop_sell_part", "third"), ("profit_sell_part", "quarter"),
                                     ("week_loss_pct", 0.5), ("week_loss_pct", 41), ("month_loss_pct", 61),
                                     ("losing_sales_max", 1), ("losing_sales_max", 21), ("orders_max", 0),
                                     ("orders_max", 121), ("orders_max", None)])
def test_outside_the_range_is_refused_at_the_save(key, bad):
    e = save_err("custom", "limits bad", {key: bad})
    assert "22023" in e and f"HINT:  {key}" in e, e


@needs_pg
@pytest.mark.usefixtures("db")
def test_another_kind_cannot_set_it():
    assert "22023" in save_err("flexible", "limits flex", {"orders_max": 12})
