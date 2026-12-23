"""Audit 8, E8-4 and D8-6 (#2069): a Flexible main run without the market filter waits for the pre-registered trial row
(docs/prereg/addenda/trend_momentum_nofilter_profile.md section 3), as a side run does. Needs a scratch Postgres."""

from __future__ import annotations

import json

import pytest
from test_run_profiles_sql import do_save, err, j, needs_pg, psql, run_row
from test_side_runs_sql import db, live, start, trial  # noqa: F401

OFF = {"market_filter": False}


@pytest.fixture(autouse=True)
def _no_run_left():
    clear = ("delete from kaibot.command; update kaibot.run set status = 'ended' "
             "where status in ('scheduled', 'running', 'paused');")
    psql(clear, role=None)
    yield
    psql(clear, role=None)


def new_run(pid, key="audit8-run-1"):
    return f"public.kb_new_run(5000, null, '{key}', {pid})"


def waits(call):
    e = err(call)
    return "55000" in e and "HINT:  market_filter" in e


@needs_pg
def test_e8_4_a_flexible_main_run_without_the_filter_waits_for_the_trial_row(db):  # noqa: F811
    p = do_save("flexible", "flex", OFF)
    assert waits(new_run(p["id"]))
    assert psql("select count(*) from kaibot.command;", role=None).stdout.strip() == "0"
    trial("old", ts="2026-12-21T10:00:00Z")
    trial("other", spec="trend_momentum~slow")
    trial("today", mode="today")
    assert waits(new_run(p["id"]))
    trial("right")
    assert j(new_run(p["id"]))["queued"] is True


@needs_pg
def test_e8_4_nobody_else_waits(db):  # noqa: F811
    custom = do_save("custom", "mine", OFF)  # the owner, 22 Dec: no test ever stops a Custom paper run
    for i, p in enumerate((custom, do_save("flexible", "on", {}), do_save("guided", "g", {}))):
        assert j(new_run(p["id"], f"audit8-run-{i}"))["queued"] is True


@needs_pg
@pytest.mark.parametrize("started", ["running", "waiting"])
def test_e8_4_the_filter_is_not_switched_off_under_a_run_before_the_row_either(db, started):  # noqa: F811
    p = do_save("flexible", "flex", {})
    if started == "running":
        run_row(p["id"], 1)
    else:
        j(new_run(p["id"]))
    call = (f"public.kb_profile_save({p['id']}, 'flexible', 'flex', '{json.dumps(OFF)}'::jsonb, 'audit8-save-1', "
            "null::int, null::text)")
    assert waits(call)
    assert j(f"public.kb_profile_get({p['id']})")["version"] == 1
    assert do_save("flexible", "flex", {"level": "aggressive"}, pid=p["id"])["version"] == 2  # anything else goes
    trial("right")
    assert j(call)["version"] == 3


@needs_pg
def test_e8_4_side_run_and_promotion_wait_for_the_same_row(db):  # noqa: F811
    live()
    p = do_save("flexible", "flex", OFF)
    assert waits(start(p["id"]))
    trial("right")
    s = j(start(p["id"]))
    psql("set session_replication_role = replica; delete from kaibot.trial_registry where trial_id like 'side-test-%';",
         role=None)
    assert waits(f"public.kb_side_run_promote({s['id']}, 'audit8-prom-1', 'replace main run')")
    assert j("public.kb_side_run_list()")[0]["status"] == "active"
