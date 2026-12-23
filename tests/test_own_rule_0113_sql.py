"""Migration 0113: Custom's own rule in the settings registry and in the dead-man's lists. The file checks need
nothing; the SQL checks need KAIBOT_TEST_PG (CI builds it), never Supabase."""

from __future__ import annotations

import pytest
from test_run_profiles_sql import ROOT, db, do_save, j, needs_pg, psql, save_err  # noqa: F401  (db: the fixture)

from kaibot.engine.profile_rules import RULES
from kaibot.strategies.user_rule import SIGNALS

M113 = ROOT / "migrations" / "0113_run_profile_own_rule.sql"


def test_0113_has_the_level_guard_and_drops_nothing():
    body = "\n".join(x for x in M113.read_text().splitlines() if not x.lstrip().startswith("--")).lower()
    assert "if lvl > 113 then" in body and body.strip().startswith("begin;") and body.strip().endswith("commit;")
    for bad in ("drop ", "delete ", "truncate ", "alter table", "grant "):
        assert bad not in body, bad


@needs_pg
@pytest.mark.usefixtures("db")
def test_the_menus_are_the_engines():
    f = {x["key"]: x for x in j("public.kb_profile_capabilities()")["fields"]}
    assert f["rule"]["options"] == list(RULES)
    assert f["own_signal"]["options"][:6] == list(SIGNALS)  # 0115 adds more after them
    assert f["own_signal_2"]["options"][:7] == ["none", *SIGNALS]
    assert f["own_signal"]["kinds"] == ["custom"] and f["own_signal"]["live"] and not f["own_signal"]["is_net"]
    keys = psql("select string_agg(x->>'key', ',') from jsonb_array_elements(kaibot.rule_signals()) x;",
                role=None).stdout.strip()
    assert keys.split(",") == list(SIGNALS)


@needs_pg
@pytest.mark.usefixtures("db")
def test_a_profile_with_an_own_rule_is_saved_and_shows_its_signals():
    p = do_save("custom", "own 0113", {"rule": "own_rule", "own_signal": "calm", "own_signal_2": "mom_12_1"})
    assert p["effective"]["own_signal"] == "calm" and p["effective"]["own_signal_2"] == "mom_12_1"
    assert do_save("custom", "own 0113 plain", {"rule": "own_rule"})["effective"]["own_signal_2"] == "none"


@needs_pg
@pytest.mark.usefixtures("db")
@pytest.mark.parametrize("bad,hint", [({"rule": "own_rule", "own_signal": "rsi"}, "own_signal"),
                                      ({"rule": "own_rule", "own_signal": "none"}, "own_signal"),
                                      ({"rule": "own_rule", "own_signal": "calm", "own_signal_2": "calm"},
                                       "own_signal_2"),
                                      ({"rule": "own_rule", "own_signal_2": "trend_90"}, "own_signal_2")])
def test_an_unknown_or_doubled_signal_is_refused_at_the_save(bad, hint):
    e = save_err("custom", "own bad", bad)
    assert "22023" in e and f"HINT:  {hint}" in e, e


@needs_pg
@pytest.mark.usefixtures("db")
def test_another_kind_cannot_set_it_and_another_rule_ignores_it():
    assert "22023" in save_err("flexible", "own flex", {"own_signal": "calm"})
    do_save("custom", "own unused", {"own_signal": "calm", "own_signal_2": "calm"})


@needs_pg
@pytest.mark.usefixtures("db")
def test_the_dead_man_holds_its_stocks_overnight_and_puts_no_stop_under_them():
    q = ("select kaibot.deadman_wants_stop('own_rule')::text || kaibot.deadman_wants_stop('x')::text || "
         "(select holding from kaibot.strategy_holding where name = 'own_rule');")
    assert psql(q, role=None).stdout.strip() == "falsetruemulti_day"
