"""Audit 8, E8-5 and E8-9 (#2070): a Custom limit at its widest number is a safety net off, for the server and the
engine alike. Needs a scratch Postgres (KAIBOT_TEST_PG)."""

from __future__ import annotations

import json

import pytest
from test_run_profiles_sql import do_save, end_run, err, j, needs_pg, psql, run_row
from test_side_runs_sql import db  # noqa: F401

from kaibot.engine.run_profile import NET_WIDEST, NETS, RunProfile
from kaibot.risk.gate import CUSTOM_PAPER_CEILINGS

WIDEST = {"max_name_pct": 100, "max_sector_pct": 100, "max_gap_loss_pct": 100, "run_end_pct": 100, "min_cash_pct": 0,
          "daily_loss_pct": 20}


@needs_pg
@pytest.mark.parametrize("key", sorted(WIDEST))
def test_e8_5_a_limit_at_its_widest_number_is_a_net_off(db, key):  # noqa: F811
    s = {key: WIDEST[key]}
    e = err(f"public.kb_profile_save(null::bigint, 'custom', 'wide', '{json.dumps(s)}'::jsonb, 'audit8-wide-1', "
            "null::int, null::text)")
    assert "KB428" in e and key in e
    p = do_save("custom", "wide", s, confirm="turn off")
    assert p["nets_off"] == [key]
    kinds = psql("select type || ' ' || coalesce(detail->>'key', '') from kaibot.run_profile_event order by id;",
                 role=None).stdout.splitlines()
    assert f"safety_net_off {key}" in kinds
    rid = run_row(p["id"], 1)
    got = j(f"public.kb_engine_run_profile({rid}, now())", role="service_role")
    assert got["nets_off"] == [key]
    # one step inside the range it is a limit again
    step = {**s, key: s[key] + (1 if key == "min_cash_pct" else -0.5)}
    assert do_save("custom", "wide", step, pid=p["id"])["nets_off"] == []
    end_run(rid)


@needs_pg
def test_e8_5_the_engine_and_the_registry_name_the_same_nets(db):  # noqa: F811
    rows = json.loads(psql("select jsonb_object_agg(key, case when key = 'min_cash_pct' then min else max end) from "
                           "kaibot.run_profile_field where is_net and type = 'number';", role=None).stdout)
    assert rows == NET_WIDEST == WIDEST
    p = do_save("custom", "all wide", WIDEST, confirm="turn off")
    assert p["nets_off"] == sorted(WIDEST)
    # the engine's own reading, without the server's list
    r = RunProfile(1, 1, "custom", 1, settings=WIDEST)
    assert sorted(r.nets_in_force()) == sorted(WIDEST)


def test_e8_9_zero_is_a_number_and_not_a_switch():
    def off(**s):
        return RunProfile(1, 1, "custom", 1, settings=s).nets_in_force()

    assert off(min_cash_pct=0) == ("min_cash_pct",)  # its widest number, not because 0 equals False
    assert off(max_name_pct=0) == off(run_end_pct=0) == off(pass_cap=0) == ()
    assert off(trend_exit=False, max_name_pct=None) == ("trend_exit", "max_name_pct")
    assert set(NET_WIDEST) <= set(NETS)
    for key, field in (("max_name_pct", "max_name_pct"), ("max_sector_pct", "max_sector_pct"),
                       ("min_cash_pct", "min_cash_pct"), ("max_gap_loss_pct", "max_gap_loss_pct"),
                       ("run_end_pct", "run_drawdown_end_pct")):  # the same book as the net switched off
        assert NET_WIDEST[key] == getattr(CUSTOM_PAPER_CEILINGS, field)


@needs_pg
@pytest.mark.parametrize("mode", ["force_custom_plan", "force_generic_plan"])
def test_e8_5_every_value_of_every_net_is_read_whatever_plan_postgres_picks(db, mode):  # noqa: F811
    """CI's Postgres cast a switch's `true` to a number before the type was checked, and every save failed (#2083). The
    local version (16) never did, so the check is now written step by step and tried under both kinds of plan."""
    values = ["true", "false", "null", '"x"', "[]", "{}", "0", "0.5", "20", "99.5", "100", "1e3"]
    rows = psql(f"set plan_cache_mode = {mode};\n" + "\n".join(
        f"select '{k}', '{v}', kaibot.run_profile_net_is_off('{k}', '{v}'::jsonb);" for k in [*NETS, "level", "gone"]
        for v in values), role=None).stdout.split()
    got = {tuple(r.split("|")[:2]): r.split("|")[2] == "t" for r in rows}
    assert len(got) == len(values) * (len(NETS) + 2)
    for (k, v), off in got.items():
        n = float(v) if v[0].isdigit() else None
        wide = n is not None and k in NET_WIDEST and (n <= 0 if k == "min_cash_pct" else n >= NET_WIDEST[k])
        assert off is (v in ("false", "null") or wide), (k, v)
