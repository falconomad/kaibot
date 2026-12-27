"""M38 B5 (#1909, migration 0107): each saved Custom version queues one replay; the helper takes it and writes its
trial row; the owner reads it. Needs KAIBOT_TEST_PG (KAIBOT_TEST_PG_AUTO=1 builds it)."""

# ruff: noqa: E501  (the messages read best whole)
from __future__ import annotations

import json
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
    result = result or {"label": LABEL, "outcome": "did_not_pass"}
    return f"public.kb_helper_profile_trial_finish({tid}, '{state}', {lit(result)}, {lit(trial)})"


def test_the_file_has_the_guard_and_only_adds():
    body = "\n".join(x for x in M107.read_text().splitlines() if not x.lstrip().startswith("--")).lower()
    assert "if lvl > 107 then" in body and body.strip().startswith("begin;") and body.strip().endswith("commit;")
    for bad in ("drop ", "delete ", "truncate ", "alter table kaibot.run "):
        assert bad not in body, bad
    fns = body.split("create or replace function ")[1:]
    assert len(fns) == 6 and all("security definer set search_path = ''" in f.split("as $$")[0] for f in fns)


def test_only_custom_versions_queue_a_replay_one_each(db):
    do_save("guided", "g", {"level": "aggressive"})
    p = do_save("custom", "c", {"enter_top_pct": 15})
    do_save("custom", "c", {"enter_top_pct": 15}, pid=p["id"])  # the same settings: no new version, no new replay
    do_save("custom", "c", {"enter_top_pct": 16}, pid=p["id"])
    got = j(f"public.kb_profile_trials({p['id']})")
    assert [(x["version"], x["state"]) for x in got] == [(2, "waiting"), (1, "waiting")]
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
    assert x["state"] == "did_not_pass" and x["result"] == {"label": LABEL, "outcome": "did_not_pass"}
    assert "55000" in err(_finish(t["id"], _row(p["id"], 1)), HELPER)  # once


def test_a_row_that_is_not_customs_or_a_verdict_is_refused(db):
    p = do_save("custom", "c", {"max_names": 5})
    t = j("public.kb_helper_profile_trial_next()", HELPER)
    for bad in (_row(p["id"], 1, family="trend_momentum"), _row(p["id"], 1, variant="engine_simbroker"),
                _row(p["id"], 2), _row(p["id"] + 1, 1), _row(p["id"], 1, n_trials=2), _row(p["id"], 1, n_trials=0)):
        assert "22023" in err(_finish(t["id"], bad), HELPER)
    for res in ({"label": "passed", "outcome": "passed"}, {"label": LABEL, "verdict": "passed", "outcome": "passed"},
                {"label": LABEL}, {"label": LABEL, "outcome": "great"}):
        assert "22023" in err(_finish(t["id"], _row(p["id"], 1), result=res), HELPER)
    j(_finish(t["id"], _row(p["id"], 1, n_trials=0), "could_not_run", {"label": LABEL, "missing": "no prices"}), HELPER)


def test_rights(db):
    p = do_save("custom", "c", {"max_names": 5})
    assert "42501" in err("public.kb_helper_profile_trial_next()")  # the owner is not the helper
    assert "42501" in err(f"public.kb_profile_trials({p['id']})", HELPER)
    for call in ("public.kb_helper_profile_trial_next()", f"public.kb_profile_trials({p['id']})"):
        assert "42501" in err(call, role="anon")
    assert "42501" in psql("select * from kaibot.run_profile_trial;", check=False).stderr


def test_too_few_picked_stocks_are_refused_and_every_way_to_choose_is_live(db):
    assert "22023" in save_err("custom", "c", {"universe": "picked", "universe_symbols": ["AAPL"]})
    f = {x["key"]: x for x in j("public.kb_profile_capabilities()")["fields"]}
    assert f["universe"]["options"] == ["sp500", "sectors", "list", "picked"] and f["universe"]["live"] is True
    assert f["universe_symbols"]["live"] and f["universe_list_id"]["live"]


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


# ------------------------------------------------------------------ optional, never blocking (the owner, 22 Dec 2026)


def _state(pid, version=None):
    got = {x["version"]: x["state"] for x in j(f"public.kb_profile_trials({pid})")}
    return got[version or max(got)]


def test_the_setting_is_customs_on_by_default_and_not_a_net(db):
    f = {x["key"]: x for x in j("public.kb_profile_capabilities()")["fields"]}["test_on_past_prices"]
    assert (f["type"], f["default"], f["live"], f["is_net"], f["off_ok"], f["kinds"]) == (
        "bool", True, True, False, False, ["custom"])
    assert "22023" in save_err("flexible", "f", {"test_on_past_prices": False})
    p = do_save("custom", "c", {"test_on_past_prices": False})  # no typed confirmation: nothing is less safe
    assert p["nets_off"] == [] and p["effective"]["test_on_past_prices"] is False


def test_off_is_stored_as_not_tested_and_can_be_tested_later_once(db):
    p = do_save("custom", "c", {"max_names": 8, "test_on_past_prices": False})
    assert _state(p["id"]) == "not_tested"
    assert j("public.kb_helper_profile_trial_next()", HELPER) is None
    now = f"public.kb_profile_test_now({p['id']}, 1)"
    assert "42501" in err(now, HELPER) and "42501" in err(now, role="anon")
    assert "P0002" in err(f"public.kb_profile_test_now({p['id']}, 2)")
    assert j(now) == {"version": 1, "state": "waiting"}
    assert "55000" in err(now)
    t = j("public.kb_helper_profile_trial_next()", HELPER)
    assert t["version"] == 1 and _state(p["id"]) == "running" and "55000" in err(now)
    j(_finish(t["id"], _row(p["id"], 1), result={"label": LABEL, "outcome": "passed"}), HELPER)
    assert _state(p["id"]) == "passed" and "55000" in err(now)
    g = do_save("guided", "g", {"level": "aggressive"})
    assert "P0002" in err(f"public.kb_profile_test_now({g['id']}, 1)")


def _to(pid, version, state):
    """Bring a version's test to `state` through the real functions."""
    if state in ("not_tested", "waiting"):
        return
    t = j("public.kb_helper_profile_trial_next()", HELPER)
    assert (t["profile_id"], t["version"]) == (pid, version)
    if state == "could_not_run":
        j(_finish(t["id"], _row(pid, version, n_trials=0), state, {"label": LABEL, "missing": "x"}), HELPER)
    elif state != "running":
        j(_finish(t["id"], _row(pid, version), result={"label": LABEL, "outcome": state}), HELPER)


@pytest.mark.parametrize("state", ["not_tested", "waiting", "running", "did_not_pass", "could_not_run", "passed"])
def test_no_state_of_the_test_ever_stops_a_custom_run(db, state):
    """Save and change, start as main run, start as side run, make it the main run: the same answer in every state."""
    psql("""update kaibot.side_run set status = 'stopped' where status = 'active';
      insert into kaibot.side_run_runner (id, last_seen) values (1, now())
        on conflict (id) do update set last_seen = now();""", role=None)
    s = {"max_names": 8, **({"test_on_past_prices": False} if state == "not_tested" else {})}
    p = do_save("custom", f"c {state}", s)
    _to(p["id"], 1, state)
    assert _state(p["id"]) == state
    run = j(f"public.kb_new_run(10000, null, 'start-{state}-{p['id']}', {p['id']})")
    assert run["queued"] is True and run["profile_version"] == 1
    side = j(f"public.kb_side_run_start({p['id']}, 10000, 'side-{state}-{p['id']}')")
    assert side["status"] == "active"
    up = j(f"public.kb_side_run_promote({side['id']}, 'promote-{state}-{p['id']}', 'replace main run')")
    assert up["new_run"]["queued"] is True and up["side_run"]["status"] == "promoted"
    # a running profile is changed: the engine's read answers the new version, whatever its test says
    rid = psql(f"insert into kaibot.run (amount_usd, status, profile_id, profile_version) values (10000, 'running', "
               f"{p['id']}, 1) returning id;", role=None).stdout.strip()
    do_save("custom", f"c {state}", {**s, "max_names": 9}, pid=p["id"])
    got = psql(f"select public.kb_engine_run_profile({rid}, now() + interval '1 hour')->>'version';",
               role="service_role").stdout.strip()
    psql(f"update kaibot.run set status = 'stopped' where id = {rid};", role=None)
    assert got == "2"


def test_nothing_in_the_database_reads_the_test_but_its_own_functions(db):
    """Every function that names the table: the queue, the helper's two, the owner's two. No start, run or side run."""
    got = psql("select string_agg(proname, ',' order by proname) from pg_proc where prosrc like '%run_profile_trial%' "
               "and pronamespace in ('public'::regnamespace, 'kaibot'::regnamespace);", role=None).stdout.strip()
    assert set(got.split(",")) == {"kb_helper_profile_trial_finish", "kb_helper_profile_trial_next",
                                   "kb_profile_test_now", "kb_profile_trials", "run_profile_trial_queue"}


# ---------------------------------------------------------------- 0133 (R38-APP-1): the owner hears that the test is done


def _told() -> list[dict]:
    return json.loads(psql("select coalesce(jsonb_agg(jsonb_build_object('title', title, 'body', body, 'url', url, 'to', "
                           "(select count(*) from kaibot.notify_delivery d where d.message_id = m.id)) order by id), '[]') "
                           "from kaibot.notify_message m where category = 'rule_test';", role=None).stdout)


@pytest.fixture
def phone(db):
    clear = "delete from kaibot.notify_delivery; delete from kaibot.notify_message; delete from kaibot.notify_device;"
    psql(f"""{clear} insert into kaibot.notify_device (user_id, channel, endpoint, p256dh, auth, categories)
      values ('{OWNER}', 'webpush', 'https://web.push.apple.com/r38', '{"B" * 87}', '{"a" * 22}', array['rule_test']);""", role=None)
    yield
    psql(clear, role=None)


@pytest.mark.parametrize(("state", "result", "title", "says"), [
    ("done", {"outcome": "passed"}, "Your rule's test is in", "it beat the S&P 500 on past prices. One look at the past; it can be luck."),
    ("done", {"outcome": "did_not_pass"}, "Your rule's test is in", "it did not beat the S&P 500 on past prices. You can still run it on paper."),
    ("could_not_run", {"missing": "no prices"}, "Your rule's test could not run", "open it to see why. You can still run it on paper.")])
def test_a_finished_test_is_said_once_to_the_owner(phone, state, result, title, says):
    p = do_save("custom", "Calm one", {"max_names": 5})
    t = j("public.kb_helper_profile_trial_next()", HELPER)
    assert _told() == []  # waiting and running are not said
    j(_finish(t["id"], _row(p["id"], 1), state, {"label": LABEL, **result}), HELPER)
    assert _told() == [{"title": title, "body": f"“Calm one”, version 1: {says}", "url": f"/profiles/custom/{p['id']}", "to": 1}]


def test_a_deleted_rule_and_a_version_that_was_replaced_are_not_said(phone):
    p = do_save("custom", "Edited", {"max_names": 5})
    do_save("custom", "Edited", {"max_names": 6}, pid=p["id"])
    for v in (1, 2):
        t = j("public.kb_helper_profile_trial_next()", HELPER)
        assert t["version"] == v
        j(_finish(t["id"], _row(p["id"], v)), HELPER)
    assert [m["body"].split(":")[0] for m in _told()] == ["“Edited”, version 2"]
    q = do_save("custom", "Gone", {"max_names": 7})
    t = j("public.kb_helper_profile_trial_next()", HELPER)
    psql(f"update kaibot.run_profile set archived_at = now() where id = {q['id']};", role=None)
    assert j(_finish(t["id"], _row(q["id"], 1)), HELPER)["state"] == "done"
    assert len(_told()) == 1


def test_anothers_rule_is_not_said_and_a_broken_push_never_holds_the_finish(phone):
    p = do_save("custom", "c", {"max_names": 5})
    psql(f"set session_replication_role = replica; update kaibot.run_profile set owner = '{HELPER}' where id = {p['id']};", role=None)
    t = j("public.kb_helper_profile_trial_next()", HELPER)
    assert j(_finish(t["id"], _row(p["id"], 1)), HELPER)["state"] == "done" and _told() == []
    q = do_save("custom", "d", {"max_names": 6})
    t = j("public.kb_helper_profile_trial_next()", HELPER)
    psql("alter table kaibot.notify_message rename to notify_message_away;", role=None)
    try:
        assert j(_finish(t["id"], _row(q["id"], 1)), HELPER)["state"] == "done"
    finally:
        psql("alter table kaibot.notify_message_away rename to notify_message;", role=None)
    assert _told() == []
