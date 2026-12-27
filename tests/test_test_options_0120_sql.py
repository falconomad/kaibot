"""Migration 0120: how a Custom version is tested on past prices, the rows of its slightly different settings, and the
message when a run trades. The file checks need nothing; the SQL checks need KAIBOT_TEST_PG, never Supabase."""

# ruff: noqa: E501  (the SQL and the expected texts read best whole)
from __future__ import annotations

import json
import re

from test_profile_trials_sql import HELPER, LABEL, _finish, _row
from test_profile_trials_sql import db as _db
from test_push_notifications_sql import RULE, _ev, _fill
from test_run_profiles_sql import OWNER, ROOT, do_save, err, j, needs_pg, psql, save_err

from kaibot.evaluation import profile_trials as pt

db = _db
M = ROOT / "migrations"
FILE = M / "0120_run_profile_test_options.sql"


def _code(p):
    return "\n".join(x for x in p.read_text().splitlines() if not x.lstrip().startswith("--"))


def _fn(p, name):
    return _code(p).split(f"create or replace function {name}(")[1].split("end $$;")[0]


# ---------------------------------------------------------------- the file


def test_the_file_has_the_level_guard_and_drops_nothing():
    body = _code(FILE).lower()
    assert "if lvl > 120 then" in body and body.strip().startswith("begin;") and body.strip().endswith("commit;")
    rest = body.replace(_fn(FILE, "kaibot.notify_tick").lower(), "")
    for bad in ("drop ", "delete ", "truncate ", "alter table", "create table", "grant "):
        assert bad not in rest, bad
    for f in body.split("create or replace function ")[1:]:
        assert "security definer set search_path = ''" in f.split("as $$")[0]


def _lines_added(name, old):
    """The new body holds every line of the old one, in order: (the lines it lacks, how many it has)."""
    new = _fn(FILE, name).splitlines()
    it = iter(new)
    lost = [ln for ln in _fn(old, name).splitlines() if not any(ln == x for x in it)]
    return lost, len(new)


def test_the_replaced_functions_are_the_old_bodies_plus_lines():
    assert _lines_added("kaibot.notify_tick", M / "0074_push_notifications.sql")[0] == []
    assert _lines_added("public.kb_helper_profile_trial_finish", M / "0107_run_profile_custom_rule.sql")[0] == []
    assert _lines_added("public.kb_profile_trials", M / "0107_run_profile_custom_rule.sql")[0] == []


# ---------------------------------------------------------------- the settings


@needs_pg
def test_the_settings_are_the_tests_own_and_start_as_it_was(db):
    f = {x["key"]: x for x in j("public.kb_profile_capabilities()")["fields"]}
    assert f["test_years"]["options"] == list(pt.YEARS) and f["test_costs"]["options"] == list(pt.COSTS)
    assert (f["test_pot"]["min"], f["test_pot"]["max"]) == pt.POT
    d = pt.Options()
    assert [f[k]["default"] for k in ("test_years", "test_costs", "test_pot", "test_nearby", "notify_trades")] == [
        d.years, d.costs, d.pot, d.nearby, False]
    for k in ("test_years", "test_costs", "test_pot", "test_nearby", "notify_trades"):
        assert f[k]["live"] and not f[k]["is_net"] and not f[k]["off_ok"] and f[k]["kinds"] == ["custom"] and f[k]["unit"] is None
    want = {"test_years": "2", "test_costs": "high", "test_pot": 5000, "test_nearby": True, "notify_trades": True}
    p = do_save("custom", "t", want)
    assert {k: p["effective"][k] for k in want} == want and p["nets_off"] == []
    for bad in ({"test_years": "3"}, {"test_costs": "free"}, {"test_pot": 999}, {"test_pot": 1000001}, {"test_nearby": None}):
        assert "22023" in save_err("custom", "bad", bad), bad
    assert "22023" in save_err("flexible", "flex", {"notify_trades": True})


# ---------------------------------------------------------------- the rows


def _near(pid, k, v=1, **kw):
    return {**_row(pid, v, **kw), "trial_id": f"custom_profile_{pid}_v{v}_near{k}"}


@needs_pg
def test_each_nearby_run_is_a_trial_and_counts_as_a_look(db):
    p = do_save("custom", "n", {"test_nearby": True})
    t = j("public.kb_helper_profile_trial_next()", HELPER)
    assert t["effective"]["test_nearby"] is True and t["effective"]["test_pot"] == 100000
    j(_finish(t["id"], {**_row(p["id"], 1), "more": [_near(p["id"], k) for k in (1, 2, 3, 4)]}), HELPER)
    do_save("custom", "n", {"test_nearby": True, "test_costs": "low"}, pid=p["id"])
    assert [(x["version"], x["looks"]) for x in j(f"public.kb_profile_trials({p['id']})")] == [(2, None), (1, 5)]
    t = j("public.kb_helper_profile_trial_next()", HELPER)
    j(_finish(t["id"], _row(p["id"], 2)), HELPER)  # another option is another look; without `more` as before 0120
    assert [(x["version"], x["looks"]) for x in j(f"public.kb_profile_trials({p['id']})")] == [(2, 6), (1, 5)]
    n = psql(f"select count(*), sum(n_trials) from kaibot.trial_registry where strategy = 'custom_profile_{p['id']}';", role=None)
    assert n.stdout.strip() == "6|6"


@needs_pg
def test_a_nearby_row_that_is_not_this_versions_is_refused_and_nothing_is_kept(db):
    p = do_save("custom", "n", {"test_nearby": True})
    pid = p["id"]
    t = j("public.kb_helper_profile_trial_next()", HELPER)
    for more in ([_near(pid, 2)], [_near(pid, 1), _near(pid, 1)], [_near(pid, 1, v=2)], [_near(pid + 1, 1)],
                 [_near(pid, 1, family="trend_momentum")], [_near(pid, 1, variant="engine_simbroker")],
                 [_near(pid, 1, n_trials=0)], [_near(pid, k) for k in (1, 2, 3, 4, 5)], {"a": 1}):
        assert "22023" in err(_finish(t["id"], {**_row(pid, 1), "more": more}), HELPER), more
    no = {**_row(pid, 1, n_trials=0), "more": [_near(pid, 1)]}
    assert "22023" in err(_finish(t["id"], no, "could_not_run", {"label": LABEL, "missing": "x"}), HELPER)
    assert psql("select count(*) from kaibot.trial_registry where strategy like 'custom_profile_%';", role=None).stdout.strip() == "0"


@needs_pg
def test_the_jobs_own_answer_goes_in(db, tmp_path, monkeypatch):
    """The real job on the fixture against the real functions."""
    from kaibot.engine import daily_report as dr
    from kaibot.evaluation import rule_tests as rt

    p = do_save("custom", "real", {"test_nearby": True, "test_costs": "high", "test_pot": 20000})
    m, info = dr.load_fixture(dr.FIXTURE)
    monkeypatch.setattr(rt, "window", lambda gate, hold: tuple(str(x) for x in info["window"]))
    monkeypatch.setattr("kaibot.evaluation.holdout.check", lambda *a, **k: None)

    class Helper:
        def rpc(self, fn, args):
            def one(v):
                return "'" + (v if isinstance(v, str) else json.dumps(v)).replace("'", "''") + "'" + ("" if isinstance(v, str) else "::jsonb")
            return j(f"public.{fn}({', '.join(f'{k} => {v if isinstance(v, int) else one(v)}' for k, v in args.items())})", HELPER)

    out = pt.run_one(Helper(), data=tmp_path, trials_file=tmp_path / "t.jsonl", loader=lambda *a: (m, info),
                     minutes=lambda dd, end: (None, None, {}), log=lambda *a: None)
    assert out["status"] == "done"
    (x,) = j(f"public.kb_profile_trials({p['id']})")
    assert x["looks"] == 5 and x["result"]["options"] == {"years": "all", "costs": "high", "pot": 20000}
    assert x["result"]["nearby"]["ran"] == 4 and x["result"]["curve"][0]["rule"] == 100


# ---------------------------------------------------------------- the message

DAY = "2026-12-09"
COID = "kb1-trend_momentum-{}-20261209-{}-1"


def _phone(name, cats="plan,reminder,order,summary,safety", extra=""):
    return (f"insert into kaibot.notify_device (user_id, channel, endpoint, p256dh, auth, device, categories{', quiet_from, quiet_until' if extra else ''}) "
            f"values ('{OWNER}', 'webpush', 'https://web.push.apple.com/{name}', 'BPk', 'au', '{name}', '{{{cats}}}'{extra});")


def _sent(sym, side, qty):
    return {"qty": qty, "coid": COID.format(sym, side), "side": side, "state": "accepted", "reason": None, "symbol": sym}


def _trades(pid, *, phones, ticks, created="2026-12-01", steps=None):
    """In one rolled-back transaction: the main run with this profile buys COST and KO and sells PFE on 9 Dec."""
    evs = steps if steps is not None else [
        _ev(f"{DAY} 20:50:12+00", "multi_day_orders", {"session": DAY, "strategy": RULE, "skipped": [], "withheld": [],
            "sent": [_sent("COST", "buy", 6), _sent("KO", "buy", 10), _sent("PFE", "sell", 140)]}),
        *[_ev(f"{DAY} 20:51:10+00", "multi_day_fill", _fill(s, d, q, 10, COID.format(s, d), f"{DAY}T20:50:28Z", d))
          for s, d, q in (("KO", "buy", 10), ("COST", "buy", 6), ("PFE", "sell", 140))]]
    out = psql(f"""begin; set session_replication_role = replica;
      delete from kaibot.notify_device; delete from kaibot.notify_message;
      update kaibot.run_profile_version set created_at = '{created}' where profile_id = {pid}; set session_replication_role = origin;
      insert into kaibot.run (amount_usd, status, profile_id, profile_version) values (95000, 'running', {pid}, 1) returning id as r1 \\gset
      insert into kaibot.heartbeat (process, ts, detail) values ('engine', '2100-01-01', '{{"state": "ok"}}') on conflict (process) do update set ts = excluded.ts, detail = excluded.detail;
      {" ".join(phones)}
      {chr(10).join(evs)}
      {" ".join(f"select kaibot.notify_tick('{t}'::timestamptz);" for t in ticks)}
      select coalesce(jsonb_agg(jsonb_build_object('key', m.key, 'title', m.title, 'body', m.body, 'url', m.url, 'tag', m.tag, 'phones',
        (select coalesce(jsonb_agg(jsonb_build_array(d.device, dl.status, dl.not_before) order by d.id), '[]') from kaibot.notify_delivery dl join kaibot.notify_device d on d.id = dl.device_id where dl.message_id = m.id)) order by m.id), '[]')
        from kaibot.notify_message m;
      rollback;""", role=None).stdout.strip().splitlines()
    return json.loads(out[-1])


def _mine(msgs):
    return [m for m in msgs if m["key"].startswith("trades:")]


AFTER = [f"{DAY} 20:52:00+00", f"{DAY} 20:53:00+00", f"{DAY} 21:30:00+00"]


@needs_pg
def test_one_message_names_the_days_buys_and_sales_once(db):
    p = do_save("custom", "Calm", {"notify_trades": True})
    msgs = _trades(p["id"], phones=[_phone("few", "summary,safety"), _phone("all")], ticks=AFTER)
    (m,) = _mine(msgs)
    assert (m["title"], m["body"], m["url"]) == ("“Calm”: 2 bought, 1 sold", "Wed 9 Dec. Bought COST, KO. Sold PFE.", "/activity")
    # the phone that gets each order already gets no second word about it; on the other it takes the summary's place
    assert [x[0] for x in m["phones"]] == ["few"] and m["phones"][0][1] == "pending"
    (s,) = [x for x in msgs if x["key"].startswith("summary:")]
    assert s["tag"] == m["tag"] and msgs.index(s) < msgs.index(m)
    assert len([x for x in msgs if x["key"].startswith("order:")]) == 3


@needs_pg
def test_off_by_default_and_every_other_message_is_the_same(db):
    off, on = do_save("custom", "Off", {}), do_save("custom", "On", {"notify_trades": True})
    a, b = (_trades(p["id"], phones=[_phone("few", "summary,safety")], ticks=AFTER) for p in (off, on))
    # 0124: each names its own run, in the key and the address
    a, b = (json.loads(re.sub(r"(#|run=|run:)\d+", r"\1N", json.dumps(x))) for x in (a, b))
    assert _mine(a) == [] and len(_mine(b)) == 1 and [m for m in b if m not in _mine(b)] == a


@needs_pg
def test_the_version_in_force_at_the_open_decides(db):
    p = do_save("custom", "Late", {"notify_trades": True})
    few = [_phone("few", "summary,safety")]
    assert _mine(_trades(p["id"], phones=few, ticks=AFTER, created=f"{DAY} 14:31:00+00")) == []  # saved after 09:30 ET
    assert len(_mine(_trades(p["id"], phones=few, ticks=AFTER, created=f"{DAY} 14:30:00+00"))) == 1


@needs_pg
def test_no_phone_no_fill_no_message_and_quiet_hours_hold_it(db):
    p = do_save("custom", "Calm", {"notify_trades": True})
    (m,) = _mine(_trades(p["id"], phones=[], ticks=AFTER))
    assert m["phones"] == []  # written once in the log, sent nowhere
    none = [_ev(f"{DAY} 20:50:12+00", "multi_day_orders", {"session": DAY, "strategy": RULE, "sent": [_sent("COST", "buy", 6)]})]
    assert _mine(_trades(p["id"], phones=[_phone("few", "summary")], ticks=[f"{DAY} 21:30:00+00"], steps=none)) == []
    for quiet, until in (("'21:00', '07:00'", "2026-12-10T06:00"), ("'21:00', '23:00'", "2026-12-09T22:00"), ("'08:00', '12:00'", "2026-12-09T20:52")):
        (m,) = _mine(_trades(p["id"], phones=[_phone("few", "summary", f", {quiet}")], ticks=AFTER))
        assert m["phones"][0][2].startswith(until), quiet


@needs_pg
def test_a_side_run_says_it_is_simulated_and_reaches_every_phone_once(db):
    on, off = do_save("custom", "Bold", {"notify_trades": True}), do_save("custom", "Quiet", {})
    sql = f"""begin; set session_replication_role = replica;
      delete from kaibot.notify_device; delete from kaibot.notify_message; delete from kaibot.notify_order;
      delete from kaibot.side_run_ledger; delete from kaibot.side_run_day; delete from kaibot.side_run;
      update kaibot.run_profile_version set created_at = '2026-12-01'; set session_replication_role = origin;
      {_phone("all")}
      insert into kaibot.side_run (owner, profile_id, started_version, amount_usd, idem, created_at)
        select '{OWNER}', x, 1, 10000, 'side-trades-' || x, '2026-12-02' from unnest(array[{on["id"]}, {off["id"]}]) x;
      insert into kaibot.side_run_day (side_run_id, session, profile_version, start_equity, close_equity, cash, exposure, costs, positions, recorded_at)
        select id, d, 1, 10000, 10000, 0, 1, 0, '[]', '{DAY} 23:00+00' from kaibot.side_run, unnest(array['{DAY}', '2026-12-08']::date[]) d;
      insert into kaibot.side_run_ledger (side_run_id, session, seq, kind, symbol, side)
        select id, '{DAY}', k, kind, s, side from kaibot.side_run, (values (1, 'fill', 'KO', 'buy'), (2, 'fill', 'COST', 'buy'), (3, 'dividend', 'PG', null)) v(k, kind, s, side);
      select kaibot.notify_trades_due('{DAY} 23:01+00'), kaibot.notify_trades_due('{DAY} 23:02+00'), kaibot.notify_trades_due('2026-12-12');
      select jsonb_agg(jsonb_build_object('title', title, 'body', body, 'url', url, 'n', (select count(*) from kaibot.notify_delivery d where d.message_id = m.id))) from kaibot.notify_message m;
      rollback;"""
    counts, got = psql(sql, role=None).stdout.strip().splitlines()[-2:]
    (m,) = json.loads(got)
    assert counts == "1|0|0" and m["title"] == "Simulated side run “Bold”: 2 bought" and m["n"] == 1
    assert m["body"] == "Wed 9 Dec. Bought COST, KO." and m["url"].startswith("/side/")


@needs_pg
def test_nobody_but_the_notifier_calls_it(db):
    for role in ("anon", "authenticated", "service_role"):
        for f in ("notify_trades_due(timestamptz)", "notify_trades_on(bigint, date)", "notify_tick(timestamptz)",
                  "notify_trades_emit(text, text, date, text[], text[], text, text, text, timestamptz)"):
            if role == "service_role" and f.startswith("notify_tick"):
                continue  # as 0074 left it
            assert psql(f"select has_function_privilege('{role}', 'kaibot.{f}', 'execute');", role=None).stdout.strip() == "f", (role, f)
