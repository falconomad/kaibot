"""M38 B5 (#1909, migration 0107): each saved Custom version queues one replay; the helper takes it and writes its
trial row; the owner reads it. Needs KAIBOT_TEST_PG (KAIBOT_TEST_PG_AUTO=1 builds it)."""

from __future__ import annotations

from pathlib import Path

import pytest
from test_run_profiles_sql import OWNER, PG, do_save, err, j, lit, psql, save_err

M107 = Path(__file__).resolve().parents[1] / "migrations" / "0107_run_profile_custom_rule.sql"
HELPER = "00000000-0000-0000-0000-0000000000d7"
LABEL = "Custom paper run: not tested"


@pytest.fixture
def db():
    if not PG:
        pytest.skip("set KAIBOT_TEST_PG")
    psql(f"""set session_replication_role = replica;
      delete from kaibot.run_profile_trial; delete from kaibot.run_profile_event;
      delete from kaibot.command where payload ? 'profile_id' or idempotency_key like 'profile:%';
      update kaibot.run set profile_id = null where profile_id is not null;
      delete from kaibot.run_profile_version; delete from kaibot.run_profile;
      delete from kaibot.trial_registry where strategy like 'custom_profile_%';
      set session_replication_role = origin;
      insert into auth.users (id) values ('{OWNER}'), ('{HELPER}') on conflict do nothing;
      insert into kaibot.owner (user_id) values ('{OWNER}') on conflict do nothing;
      insert into kaibot.helper (user_id, name) values ('{HELPER}', 'runner') on conflict do nothing;""", role=None)


def _row(pid, v, **kw):
    n = f"custom_profile_{pid}"
    row = {"strategy": n, "family": "custom", "variant": "config_replay", "n_trials": 1, **kw}
    return {"trial_id": f"{n}_v{v}", "ts": "2026-12-22T20:00:00+00:00", "strategy": n, "n_trials": row["n_trials"],
            "row": row}


def _finish(tid, trial, state="done", result=None):
    return (f"public.kb_helper_profile_trial_finish({tid}, '{state}', {lit(result or {'label': LABEL})}, "
            f"{lit(trial)})")


def test_the_file_has_the_guard_and_only_adds():
    body = "\n".join(x for x in M107.read_text().splitlines() if not x.lstrip().startswith("--")).lower()
    assert "if lvl > 107 then" in body and body.strip().startswith("begin;") and body.strip().endswith("commit;")
    for bad in ("drop ", "delete ", "truncate ", "alter table kaibot.run "):
        assert bad not in body, bad
    fns = body.split("create or replace function ")[1:]
    assert len(fns) == 4 and all("security definer set search_path = ''" in f.split("as $$")[0] for f in fns)


def test_only_custom_versions_queue_a_replay_one_each(db):
    do_save("guided", "g", {"level": "aggressive"})
    p = do_save("custom", "c", {"enter_top_pct": 15})
    do_save("custom", "c", {"enter_top_pct": 15}, pid=p["id"])  # the same settings: no new version, no new replay
    do_save("custom", "c", {"enter_top_pct": 16}, pid=p["id"])
    got = j(f"public.kb_profile_trials({p['id']})")
    assert [(x["version"], x["state"]) for x in got] == [(2, "queued"), (1, "queued")]
    assert psql("select count(*) from kaibot.run_profile_trial;", role=None).stdout.strip() == "2"


def test_the_helper_takes_it_and_its_trial_is_in_the_registry(db):
    p = do_save("custom", "c", {"rule": "mom_12_1_band", "universe": "sectors", "universe_sectors": ["XLK"]})
    t = j("public.kb_helper_profile_trial_next()", HELPER)
    assert t["profile_id"] == p["id"] and t["kind"] == "custom" and t["attempt"] == 1
    assert t["settings"]["rule"] == "mom_12_1_band" and t["effective"]["enter_top_pct"] == 20
    assert j("public.kb_helper_profile_trial_next()", HELPER) is None  # taken
    assert j(_finish(t["id"], _row(p["id"], 1)), HELPER)["state"] == "done"
    reg = psql(f"select \"row\"->>'family', n_trials from kaibot.trial_registry where trial_id = "
               f"'custom_profile_{p['id']}_v1';", role=None).stdout.strip()
    assert reg == "custom|1"
    (x,) = j(f"public.kb_profile_trials({p['id']})")
    assert x["state"] == "done" and x["result"] == {"label": LABEL}
    assert "55000" in err(_finish(t["id"], _row(p["id"], 1)), HELPER)  # once


def test_a_row_that_is_not_customs_or_a_verdict_is_refused(db):
    p = do_save("custom", "c", {"max_names": 5})
    t = j("public.kb_helper_profile_trial_next()", HELPER)
    for bad in (_row(p["id"], 1, family="trend_momentum"), _row(p["id"], 1, variant="engine_simbroker"),
                _row(p["id"], 2), _row(p["id"] + 1, 1), _row(p["id"], 1, n_trials=2), _row(p["id"], 1, n_trials=0)):
        assert "22023" in err(_finish(t["id"], bad), HELPER)
    for res in ({"label": "passed"}, {"label": LABEL, "verdict": "passed"}):
        assert "22023" in err(_finish(t["id"], _row(p["id"], 1), result=res), HELPER)
    j(_finish(t["id"], _row(p["id"], 1, n_trials=0), "could_not_run", {"label": LABEL, "missing": "no prices"}), HELPER)


def test_rights(db):
    p = do_save("custom", "c", {"max_names": 5})
    assert "42501" in err("public.kb_helper_profile_trial_next()")  # the owner is not the helper
    assert "42501" in err(f"public.kb_profile_trials({p['id']})", HELPER)
    for call in ("public.kb_helper_profile_trial_next()", f"public.kb_profile_trials({p['id']})"):
        assert "42501" in err(call, role="anon")
    assert "42501" in psql("select * from kaibot.run_profile_trial;", check=False).stderr


def test_stocks_that_are_not_built_are_refused_at_the_save(db):
    assert "22023" in save_err("custom", "c", {"universe": "picked", "universe_symbols": ["AAPL"]})
    f = {x["key"]: x for x in j("public.kb_profile_capabilities()")["fields"]}
    assert f["universe"]["options"] == ["sp500", "sectors"] and f["universe"]["live"] is True
    assert not f["universe_symbols"]["live"] and not f["universe_list_id"]["live"]


def test_the_daily_loss_cap_starts_on_at_the_levels_value_and_off_is_a_net(db):
    """Product, 22 Dec: the live book has the level's daily stop today, so Custom starts with it on."""
    import yaml

    levels = yaml.safe_load((M107.parents[1] / "config" / "profiles.yaml").read_text())["levels"]
    f = {x["key"]: x for x in j("public.kb_profile_capabilities()")["fields"]}["daily_loss_pct"]
    assert f["by_level"] is True and f["is_net"] is True and f["off_ok"] is True
    assert f["default"] == {k: v["daily_stop_pct"] for k, v in levels.items()}
    assert "nothing is sold" in f["help"]
    p = do_save("custom", "c", {"level": "aggressive"})
    assert p["effective"]["daily_loss_pct"] == 3 and p["nets_off"] == []
    assert "KB428" in save_err("custom", "off", {"daily_loss_pct": None})
    q = do_save("custom", "off", {"daily_loss_pct": None}, confirm="turn off")
    assert q["nets_off"] == ["daily_loss_pct"]
    ev = [e for e in j(f"public.kb_profile_events({q['id']})") if e["type"] == "safety_net_off"]
    assert [e["detail"]["key"] for e in ev] == ["daily_loss_pct"]
