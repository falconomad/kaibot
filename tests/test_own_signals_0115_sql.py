"""Migration 0115: the own rule's further signals, shares and checks, and the decision days, in the settings registry.
The file check needs nothing; the SQL checks need KAIBOT_TEST_PG (CI builds it), never Supabase."""

from __future__ import annotations

import pytest
from test_run_profiles_sql import ROOT, db, do_save, j, needs_pg, save_err  # noqa: F401  (db: the fixture)

from kaibot.engine.profile_rules import CHECKS, DAYS, SIGNAL_FIELDS, WEIGHTS_OF
from kaibot.strategies.momentum import CADENCES
from kaibot.strategies.own_signals import ALL_SIGNALS, AVERAGES, NEEDED, SCORES

M115 = ROOT / "migrations" / "0115_run_profile_own_signals.sql"


def test_0115_has_the_level_guard_and_drops_nothing():
    body = "\n".join(x for x in M115.read_text().splitlines() if not x.lstrip().startswith("--")).lower()
    assert "if lvl > 115 then" in body and body.strip().startswith("begin;") and body.strip().endswith("commit;")
    for bad in ("drop ", "delete ", "truncate ", "alter table", "grant "):
        assert bad not in body, bad


@needs_pg
@pytest.mark.usefixtures("db")
def test_the_menus_and_ranges_are_the_engines():
    f = {x["key"]: x for x in j("public.kb_profile_capabilities()")["fields"]}
    assert f["own_signal"]["options"] == list(ALL_SIGNALS)
    assert f["own_signal_2"]["options"] == f["own_signal_3"]["options"] == ["none", *ALL_SIGNALS]
    assert f["schedule"]["options"] == list(CADENCES) and f["trade_day"]["options"] == list(DAYS)
    assert f["own_score"]["options"] == list(SCORES) and f["checks_needed"]["options"] == list(NEEDED)
    assert f["check_average"]["options"] == list(AVERAGES)
    for key, (_, lo, hi, _) in CHECKS.items():
        assert (f[key]["min"], f[key]["max"], f[key]["default"], f[key]["off_ok"]) == (lo, hi, None, True), key
    for key in WEIGHTS_OF:
        assert (f[key]["min"], f[key]["max"], f[key]["default"]) == (1, 100, 50)
    for key in (*SIGNAL_FIELDS, "trade_day", "new_names_max"):
        assert f[key]["live"] and not f[key]["is_net"] and f[key]["kinds"] == ["custom"], key


@needs_pg
@pytest.mark.usefixtures("db")
def test_a_full_own_rule_is_saved_and_the_engine_takes_what_the_server_answers():
    from kaibot.engine import profile_rules as pr
    from kaibot.engine import run_profile as rp
    from kaibot.risk.profiles import load_profiles

    want = {"rule": "own_rule", "own_signal": "calm", "own_signal_2": "beats_market", "own_signal_3": "busy",
            "own_weight": 50, "own_weight_2": 30, "own_weight_3": 20, "own_score": "distance", "check_price_min": 10,
            "check_traded_min": 100, "check_jump_max": 15, "check_average": "200", "check_near_high": 25,
            "check_rsi_max": 80, "check_rise_6m": True, "checks_needed": "all_but_one", "schedule": "two_weeks",
            "trade_day": "fri", "new_names_max": 5}
    for name, settings, checks in (("own 0115", want, 7), ("own 0115 plain", {"rule": "own_rule"}, 0)):
        p = do_save("custom", name, settings)
        assert {k: p["effective"][k] for k in settings} == settings and p["nets_off"] == []
        got = rp.parse({"run_id": 1, "profile_id": 1, "kind": "custom", "version": 1, "settings": settings,
                        "effective": p["effective"], "nets_off": []}, 1)
        (r,) = pr.profile_rules(got, ("trend_momentum",), load_profiles()["balanced"], "balanced", paper=True)
        assert len(r.strategy.checks) == checks and len(r.strategy.signal_keys) == (3 if checks else 1)


@needs_pg
@pytest.mark.usefixtures("db")
@pytest.mark.parametrize("bad,hint", [
    ({"own_signal": "calm", "own_signal_3": "calm"}, "own_signal_3"),
    ({"own_signal_2": "busy", "own_signal_3": "busy"}, "own_signal_3"), ({"own_signal_3": "rsi"}, "own_signal_3"),
    ({"own_signal": "calm", "own_signal_2": "calm"}, "own_signal_2"), ({"own_weight": 0}, "own_weight"),
    ({"check_price_min": 4}, "check_price_min"), ({"check_average": "90"}, "check_average"),
    ({"trade_day": "sat"}, "trade_day"), ({"new_names_max": 51}, "new_names_max"), ({"schedule": "daily"}, "schedule")])
def test_a_bad_value_is_refused_at_the_save(bad, hint):
    e = save_err("custom", "own bad 0115", {"rule": "own_rule", **bad})
    assert "22023" in e and f"HINT:  {hint}" in e, e


@needs_pg
@pytest.mark.usefixtures("db")
def test_a_check_beside_a_built_in_rule_is_refused_because_the_engine_never_reads_it():
    from kaibot.strategies.own_signals import CHECK_NEEDS

    on = {"check_price_min": 10, "check_traded_min": 100, "check_jump_max": 15, "check_average": "200",
          "check_near_high": 25, "check_rsi_max": 80, "check_rise_6m": True}
    assert len(on) == len(CHECK_NEEDS)  # a new check needs its key in the trigger function too
    for rule in ({}, {"rule": "trend_momentum"}, {"rule": "mom_12_1_band"}):
        for key, value in on.items():
            e = save_err("custom", "check 0115", {**rule, key: value})
            assert "22023" in e and f"HINT:  {key}" in e and "own_rule" in e, e
    off = {**dict.fromkeys(on), "check_average": "none", "check_rise_6m": False, "checks_needed": "any_3"}
    assert do_save("custom", "check 0115 off", off)["version"] == 1
