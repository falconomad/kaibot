"""Migration 0121 (audit loop, R1-DATABASE-1 to -5 and R2-OPS-2): level changes, late fills, failed promotions, the order
of two messages and the last-resort stop's state. The file checks need nothing; the SQL checks need KAIBOT_TEST_PG (CI builds it), never Supabase."""

# ruff: noqa: E501  (the SQL and the expected rows read best whole)
from __future__ import annotations

import json
import re

import pytest
from test_book_closed_intraday_sale_sql import closed
from test_replaces_run_command import (  # noqa: F401  (main, side_db: fixtures)
    _engine_marks,
    _promoted,
    _run,
    _side,
    main,
    new_run,
    queued,
    side_db,
)
from test_run_profiles_sql import OWNER, ROOT, do_save, j, needs_pg, psql
from test_tape_multiday_fills_sql import _ev, owner, tape  # noqa: F401  (owner: the autouse seed, for a test run alone)
from test_tracking_statement_sql import _statement

FILE = ROOT / "migrations" / "0121_levels_fills_promotions.sql"
REPLACED = ["public.kb_profile_save", "public.kb_book_closed", "public.kb_statement", "public.kb_results",
            "public.kb_results_orders", "public.kb_tape", "public.kb_multiday_plan",
            "kaibot.side_run_promotion_refused", "public.kb_notify_claim", "public.kb_deadman_state"]


# ---------------------------------------------------------------- the file


def test_the_file_only_replaces_and_can_go_before_or_after_0120():
    text = FILE.read_text().lower()
    assert "if lvl > 121 then" in text and text.rstrip().endswith("commit;")
    # Supabase's connector asks the owner about these words wherever they stand, also in a comment or a body
    assert not re.search(r"\b(delete|drop|truncate|alter|grant|revoke)\b", text)
    assert re.findall(r"create or replace function ([\w.]+)\(", text) == REPLACED
    assert text.count("security definer set search_path = ''") == len(REPLACED)
    m120 = (ROOT / "migrations" / "0120_run_profile_test_options.sql").read_text().lower()
    assert not set(re.findall(r"create or replace function ([\w.]+)\(", m120)) & set(REPLACED)


@needs_pg
def test_the_rights_are_as_they_were(main):  # noqa: F811
    for sig in ("kb_profile_save(bigint, text, text, jsonb, text, integer, text)", "kb_book_closed(bigint, int)",
                "kb_statement(bigint, date)", "kb_results(bigint, date, date)", "kb_results_orders(bigint)",
                "kb_tape(bigint, int, timestamptz)", "kb_multiday_plan(bigint)", "kb_deadman_state()"):
        got = psql(f"select has_function_privilege('anon', 'public.{sig}', 'execute'), "
                   f"has_function_privilege('authenticated', 'public.{sig}', 'execute');", role=None).stdout.strip()
        assert got == "f|t", sig
    got = psql("select string_agg(r || ':' || has_function_privilege(r, 'public.kb_notify_claim(int)', 'execute'), ',') "
               "from unnest(array['anon', 'authenticated', 'service_role']) r;", role=None).stdout.strip()
    assert got == "anon:false,authenticated:false,service_role:true"


# ---------------------------------------------------------------- R1-DATABASE-1 and -2


def _save(p, level, key, name="Bold"):
    return do_save("guided", name, {"level": level}, pid=p["id"], idem=key)


def _at(rid, level, day="2026-12-01"):
    psql(f"insert into kaibot.segment (run_id, level, from_session, policy_hash) values ({rid}, '{level}', '{day}', 'x');",
         role=None)


def _said(s):
    return s["saved"], s["level_change_queued"], s.get("level_command")


@needs_pg
def test_a_level_for_a_waiting_new_run_names_that_new_run(main):  # noqa: F811
    _, cur, p = main  # another profile's run (or none's) is current
    j(new_run(cur, p["id"], key="start-key-1"))
    assert _said(_save(p, "conservative", "level-key-1")) == (True, True, "profile:level-key-1")
    assert queued()[-1] == {"level": "conservative", "after_new_run": "start-key-1"}
    # back again before the engine came: the change that waits counts, not the level the new run was started with
    assert _said(_save(p, "aggressive", "level-key-2")) == (True, True, "profile:level-key-2")
    assert queued()[-1] == {"level": "aggressive", "after_new_run": "start-key-1"}


@needs_pg
def test_pressing_again_after_a_refused_change_queues_it_again(main):  # noqa: F811
    _, _, p = main
    rid = _run(p["id"])
    _at(rid, "aggressive")
    assert _said(_save(p, "conservative", "level-key-1"))[1:] == (True, "profile:level-key-1")
    _engine_marks({"refused": "too_old", "error": "it waited more than 24 hours", "current_run": rid}, "profile:level-key-1")
    # the same press (its answer was lost): the same command, whose result says that it was refused
    assert _said(_save(p, "conservative", "level-key-1")) == (False, True, "profile:level-key-1")
    assert j("public.kb_command_result('profile:level-key-1')")["reason"] == "too_old" and len(queued()) == 1
    # a new press: the settings are the same, the run is not at them
    assert _said(_save(p, "conservative", "level-key-2")) == (False, True, "profile:level-key-2")
    assert queued()[-1] == {"level": "conservative", "expected_run": rid} and len(queued()) == 2
    # one more while it waits: nothing new, and the answer names the one that waits
    assert _said(_save(p, "conservative", "level-key-3")) == (False, True, "profile:level-key-2") and len(queued()) == 2
    # the engine took it (the level holds from the next session): the run is at it, nothing is left to send
    _at(rid, "conservative", "2026-12-28")
    _engine_marks({"run_checked": True}, "profile:level-key-2")
    assert _said(_save(p, "conservative", "level-key-4")) == (False, False, None) and len(queued()) == 2
    assert _said(_save(p, "conservative", "level-key-2")) == (False, True, "profile:level-key-2")  # the press that sent it
    versions = f"select count(*) from kaibot.run_profile_version where profile_id = {p['id']};"
    assert psql(versions, role=None).stdout.strip() == "2"  # unchanged settings make no version


@needs_pg
def test_a_new_name_alone_is_saved_and_also_brings_the_run_to_its_level(main):  # noqa: F811
    _, _, p = main
    rid = _run(p["id"])
    _at(rid, "aggressive")
    assert _said(_save(p, "aggressive", "name-key-1", "Bolder")) == (True, False, None) and queued() == []
    _at(rid, "balanced", "2026-12-02")
    assert _said(_save(p, "aggressive", "name-key-2", "Boldest")) == (True, True, "profile:name-key-2")
    assert j(f"public.kb_profile_get({p['id']})")["version"] == 1


@needs_pg
def test_another_runs_waiting_change_is_not_taken_for_this_ones(main):  # noqa: F811
    _, cur, p = main
    rid = _run(p["id"])
    _at(rid, "balanced")
    psql(f"insert into kaibot.command (idempotency_key, kind, payload) values ('other-key-1', 'set_level', "
         f"'{{\"level\": \"aggressive\", \"expected_run\": {cur}}}');", role=None)
    assert _said(_save(p, "aggressive", "level-key-1")) == (False, True, "profile:level-key-1")
    # this profile's new run waits, and the change of before was for the run it replaces
    j(new_run(rid, p["id"], key="start-key-1"))
    assert _said(_save(p, "conservative", "level-key-2")) == (True, True, "profile:level-key-2")
    assert queued()[-1] == {"level": "conservative", "after_new_run": "start-key-1"}


@needs_pg
def test_a_change_queued_before_this_file_counts_as_waiting(main):  # noqa: F811
    _, cur, p = main
    j(new_run(cur, p["id"], key="start-key-1"))
    psql("insert into kaibot.command (idempotency_key, kind, payload) values ('older-key-1', 'set_level', "
         "'{\"level\": \"conservative\"}');", role=None)
    assert _said(_save(p, "conservative", "level-key-1")) == (True, True, "older-key-1") and len(queued()) == 2


# ---------------------------------------------------------------- R1-DATABASE-3

LATE = "2027-01-01 07:05:00+00"  # the Mac was opened after midnight in New York
SALE = {"strategy": "trend_momentum", "symbol": "AAPL", "side": "sell", "qty": 50, "px": 102.0,
        "coid": "kb1-trend_momentum-AAPL-20261231-sell-1", "ts": "2026-12-31T20:59:58Z"}
WD = {"symbol": "AAPL", "qty": 50, "px": 102.0, "order_id": "o1", "activity": "a1", "client_order_id": "kbwd-AAPL-1",
      "sleeves": {"trend_momentum": 50}, "fees": 0.0, "ts": "2026-12-31T20:59:58Z"}
WHY = _ev("2026-12-30 22:00:00+00", {"strategy": "trend_momentum", "fill_session": "2026-12-31", "decides": True,
                                     "sell": {"AAPL": "below_average"}}, typ="multi_day_decision")
POS = [("2026-12-30", "AAPL", 50, 100.0, 100.0, "2026-12-16"), ("2026-12-31", "AAPL", 0, 100.0, 100.0, "2026-12-16")]
LEDGER = [("2026-11-30", 10000, 10000, 5000, 0, 0, 0.5), ("2026-12-31", 10000, 10100, 10100, 100, 0, 0)]


AFTER = "update kaibot.ledger_day set ts = '2027-01-01T07:06:00Z' where session = '2026-12-31';"  # closed when it opened
WATCHDOG = _ev(LATE, WD, typ="watchdog_close_booked")


@needs_pg
@pytest.mark.parametrize("sale,why", [(_ev(LATE, SALE), "below_average"), (WATCHDOG, "watchdog_close")])
def test_a_sale_of_the_close_booked_the_next_morning_keeps_its_price_reason_and_month(sale, why):
    [row] = closed([WHY, sale], POS, ["2026-12-30", "2026-12-31"], AFTER)
    assert (row["closed_session"], row["exit_px"], row["pnl_usd"], row["reason"]) == ("2026-12-31", 102, 100, why)
    dec, res = _statement(["public.kb_statement(:r1, '2026-12-01')", "public.kb_results(:r1)"], days=LEDGER,
                          events=[WHY, sale], before=AFTER)
    assert dec["sold_usd"] == 5100 and dec["cash_check"]["diff_usd"] == 0
    assert [(f["session"], f["symbol"]) for f in dec["fills"]] == [("2026-12-31", "AAPL")]
    assert res["total"]["sold"] == 1 and res["weeks"][0]["sales"][0]["session"] == "2026-12-31"


# the ledger's cash moves when the engine books the sale: (the closed days, the positions). A: 31 Dec was never closed (the
# engine was back on 4 Jan). B: 31 Dec was closed before the engine could read the sale
FOURTH = ("2027-01-04", "AAPL", 0, 100.0, 100.0, "2026-12-16")
NEVER_CLOSED = ([("2026-12-30", 10000, 10000, 5000, 0, 0, 0.5), ("2027-01-04", 10000, 10100, 10100, 100, 0, 0)],
                [POS[0], FOURTH])
CLOSED_WITHOUT = ([("2026-12-30", 10000, 10000, 5000, 0, 0, 0.5), ("2026-12-31", 10000, 10100, 5000, 0, 0, 0.5),
                   ("2027-01-04", 10100, 10100, 10100, 100, 0, 0)],
                  [POS[0], ("2026-12-31", "AAPL", 50, 100.0, 102.0, "2026-12-16"), FOURTH])
MARKS = ("insert into kaibot.ledger_position (run_id, session, strategy, symbol, qty, avg_cost, mark, priced, opened_session, "
         "dividends, stop_state) values {};")


@needs_pg
@pytest.mark.parametrize("sale,why", [(_ev("2027-01-04 14:35:00+00", SALE), "below_average"),
                                      (_ev("2027-01-04 14:35:00+00", WD, typ="watchdog_close_booked"), "watchdog_close")])
@pytest.mark.parametrize("days,pos", [NEVER_CLOSED, CLOSED_WITHOUT], ids=["never closed", "closed without it"])
def test_a_sale_is_in_the_month_whose_close_holds_its_cash(days, pos, sale, why):
    [row] = closed([WHY, sale], pos, [d[0] for d in days])
    assert (row["closed_session"], row["exit_px"], row["pnl_usd"], row["reason"]) == ("2027-01-04", 102, 100, why)
    marks = MARKS.format(",".join(f"(:r1, '{s}', 'trend_momentum', '{y}', {q}, {c}, {m}, true, '{o}', 0, 'none_by_design')"
                                  for s, y, q, c, m, o in pos))
    dec, jan, allr, r_dec, r_jan = _statement(
        ["public.kb_statement(:r1, '2026-12-01')", "public.kb_statement(:r1, '2027-01-01')", "public.kb_results(:r1)",
         "public.kb_results(:r1, null, '2026-12-31')", "public.kb_results(:r1, '2027-01-01')"],
        days=days, events=[WHY, sale], before=marks)
    assert (dec["fills"], dec["sold_usd"], dec["cash_check"]["diff_usd"]) == ([], 0, pytest.approx(-5000))  # cash of the pot's start
    assert [(f["session"], f["symbol"]) for f in jan["fills"]] == [("2026-12-31", "AAPL")]  # the broker's day is shown
    assert jan["sold_usd"] == 5100 and jan["cash_check"]["diff_usd"] == 0
    # the results: in one range only, in the week whose close holds it, with its cost and as a sale of the whole holding
    assert (allr["total"]["sold"], r_dec["total"]["sold"], r_jan["total"]["sold"]) == (1, 0, 1)
    assert [w["sold"] for w in allr["weeks"]] == [1, 0]
    [s] = r_jan["weeks"][0]["sales"]
    assert (s["session"], s["pnl_usd"], s["closed"], s["reason"]) == ("2026-12-31", 100, True, why)
    [stock] = r_jan["stocks"]
    assert stock["contribution_usd"] == 5100 - stock["start_value"] and r_jan["total"]["other_usd"] == 0  # explained to the cent


@needs_pg
def test_a_sale_no_closed_session_holds_yet_is_on_the_closed_list_and_in_no_month():
    """Booked on 4 Jan before its close: the holding's row of today is 0 already (0067), the statement waits for the close."""
    sale = _ev("2027-01-04 14:35:00+00", SALE)
    for days, pos in (NEVER_CLOSED, CLOSED_WITHOUT):
        [row] = closed([WHY, sale], pos, [d[0] for d in days[:-1]])
        assert (row["closed_session"], row["exit_px"], row["reason"]) == ("2027-01-04", 102, "below_average")
        dec, jan, res = _statement(["public.kb_statement(:r1, '2026-12-01')", "public.kb_statement(:r1, '2027-01-01')",
                                    "public.kb_results(:r1)"], days=days[:-1], events=[WHY, sale])
        assert dec["fills"] == jan["fills"] == [] and dec["cash_check"]["diff_usd"] == -5000 and res["total"]["sold"] == 0


@needs_pg
def test_the_reason_and_the_plan_find_that_sale_too():
    plan = _ev("2026-12-31 14:00:00+00", {"strategy": "trend_momentum", "session": "2026-12-31", "decided": "2026-12-30",
                                          "targets": [["AAPL", 50, 0, "sell", "below_average"]]}, typ="multi_day_plan")
    items, orders, rules = tape([WHY, plan, _ev(LATE, SALE)], ["public.kb_tape(:r1)", "public.kb_results_orders(:r1)",
                                                               "public.kb_multiday_plan(:r1)"])
    assert [i["exit_reason"] for i in items if i["kind"] == "fill"] == ["below_average"]
    assert [(o["session"], o["reason"]) for o in orders] == [("2026-12-31", "below_average")]
    assert rules["rules"][0]["orders"][0]["state"] == "filled"


@needs_pg
def test_a_fill_without_a_readable_time_is_dated_by_its_event():
    for ts in (None, "soon", 5):
        [row] = closed([_ev("2026-12-31 20:59:58+00", {**SALE, "ts": ts})], POS, ["2026-12-30", "2026-12-31"])
        assert row["exit_px"] == 102


# ---------------------------------------------------------------- R1-DATABASE-4


@needs_pg
@pytest.mark.parametrize("extra,note", [({"error": "the database did not answer"}, "the request failed"),
                                        ({"refused": "other", "error": "x"}, "the request failed"),
                                        ({"refused": "run_changed", "error": "x"}, "the main run had changed")])
def test_a_side_run_whose_promotion_did_not_happen_goes_on(main, extra, note):  # noqa: F811
    _, cur, p = main
    sid, _, before = _promoted(p, cur)
    _engine_marks(extra)
    now = _side(sid)
    assert now["note"] == f"not made the main run: {note}"
    assert {**now, "note": None, "note_at": None} == {**before, "note": None, "note_at": None}
    assert j(f"public.kb_side_run_promote({sid}, 'promote-key-2', 'replace main run', '{cur}'::jsonb)")["side_run"]["status"] == "promoted"


@needs_pg
def test_a_promotion_that_failed_after_its_run_was_made_keeps_the_side_run_as_it_is(main):  # noqa: F811
    _, cur, p = main
    sid, *_ = _promoted(p, cur)
    _run(p["id"], status="scheduled")
    _engine_marks({"error": "the disk is full"})
    assert _side(sid)["status"] == "promoted"


# ---------------------------------------------------------------- R1-DATABASE-5


def _claimed(messages, *, before="", after="", instead=""):
    """Written in this order for two phones, claimed once: the keys that go out, by phone (and what `after` reads then)."""
    write = "\n".join(f"""insert into kaibot.notify_message (key, category, title, body, url, tag, expires_at)
        values ('{k}', 'summary', '{k}', '', '/', '{tag}', now() + interval '1 day');
      insert into kaibot.notify_delivery (message_id, device_id, status, not_before)
        select m.id, d.id, 'pending', now() from kaibot.notify_message m, kaibot.notify_device d
         where m.key = '{k}' and d.device = any ('{{{phones}}}');""" for k, tag, phones in messages)
    claim = """select coalesce(jsonb_agg(jsonb_build_array(right(x->>'endpoint', 1), x->>'title') order by x->>'endpoint', (x->>'id')::int), '[]')
      from jsonb_array_elements(public.kb_notify_claim(100)) x;"""
    out = psql(f"""begin; set session_replication_role = replica;
      delete from kaibot.notify_delivery; delete from kaibot.notify_message; delete from kaibot.notify_device;
      set session_replication_role = origin;
      insert into kaibot.notify_device (user_id, channel, endpoint, p256dh, auth, device) values
        ('{OWNER}', 'webpush', 'https://web.push.apple.com/A', 'k', 'a', 'A'), ('{OWNER}', 'webpush', 'https://web.push.apple.com/B', 'k', 'a', 'B');
      {write}
      {before}
      set local role service_role;
      {instead or claim}
      reset role;
      {after}
      rollback;""", role=None).stdout.strip().splitlines()
    if instead:
        return out
    got = [tuple(x) for x in json.loads(out[-2 if after else -1])]
    return (got, out[-1]) if after else got


SUM, TRADES = "summary:trend_momentum:2026-12-09", "trades:run:7:trend_momentum:2026-12-09"
TAG = "summary-2026-12-09"


def _is(status, more="", key="trades:%"):
    """What became of the message that takes the other's place."""
    return (f"update kaibot.notify_delivery set status = '{status}'{more} where message_id = "
            f"(select id from kaibot.notify_message where key like '{key}');")


@needs_pg
def test_the_summary_waits_for_the_message_that_names_the_trades():
    assert _claimed([(SUM, TAG, "A,B"), (TRADES, TAG, "A")]) == [("A", TRADES), ("B", SUM)]
    pair = [(SUM, TAG, "A"), (TRADES, TAG, "A")]
    state = "select status from kaibot.notify_delivery d join kaibot.notify_message m on m.id = d.message_id where m.key like 'summary:%';"
    # it is being sent, or waits for its next try: the summary is held back, not given up
    for live in (_is("sending", ", attempts = 1, claimed_at = now()"), _is("sending", ", attempts = 5, claimed_at = now()"),
                 _is("pending", ", attempts = 1, not_before = now() + interval '1 minute'")):
        assert _claimed(pair, before=live, after=state) == ([], "pending")
    # it arrived: the summary is not sent after it
    assert _claimed(pair, before=_is("sent"), after=state) == ([], "expired")
    # it never arrives, or its sender died at the last try: the summary goes out
    for lost in (_is("failed"), _is("expired"), _is("gone"), _is("sending", ", attempts = 5, claimed_at = now() - interval '6 minutes'"),
                 "update kaibot.notify_message set expires_at = now() - interval '1 minute' where key like 'trades:%';"):
        assert _claimed(pair, before=lost, after=state) == ([("A", SUM)], "sending")


@needs_pg
def test_a_message_that_cannot_be_delivered_gives_way_to_the_one_it_held_back():
    """The sender's own turns: five tries of the trades fail, then the summary; and one that arrives ends it."""
    def turns(ok):
        turn = """select coalesce(jsonb_agg(x->>'title'), '[]') from jsonb_array_elements(public.kb_notify_claim(100)) x;
          select public.kb_notify_report((select jsonb_agg(jsonb_build_object('id', id, 'ok', %s, 'status', 500))
            from kaibot.notify_delivery where status = 'sending'));
          update kaibot.notify_delivery set not_before = now() where status = 'pending';"""
        return "reset role;" + (turn % ok) * 7
    pair = [(SUM, TAG, "A"), (TRADES, TAG, "A")]
    out = _claimed(pair, instead=turns("false"))
    assert [json.loads(x) for x in out if x.startswith("[")] == [[TRADES]] * 5 + [[SUM]] * 2
    out = _claimed(pair, instead=turns("true"))
    assert [json.loads(x) for x in out if x.startswith("[")] == [[TRADES]] + [[]] * 6


@needs_pg
def test_another_rules_or_days_summary_and_a_side_run_are_left_alone():
    for other in ("trades:run:7:mom_12_1:2026-12-09", "trades:run:7:trend_momentum:2026-12-08", "trades:side:7:2026-12-09",
                  "trades:run:7:trendxmomentum:2026-12-09"):
        assert _claimed([(SUM, TAG, "A"), (other, TAG, "A")]) == [("A", SUM), ("A", other)]


@needs_pg
def test_an_orders_first_word_is_not_sent_beside_its_update():
    o, tag = "trend_momentum:2026-12-09:KO:buy", "order-2026-12-09-KO-buy"
    first, up, up2 = f"order:{o}", f"order-update:{o}:8", f"order-update:{o}:10"
    assert _claimed([(first, tag, "A"), (up, tag, "A"), (up2, tag, "A")]) == [("A", up2)]
    # the update cannot be delivered: the first word still goes
    assert _claimed([(first, tag, "A"), (up, tag, "A")], before=_is("failed", key="order-update:%")) == [("A", first)]
    assert _claimed([(first, tag, "A"), (up.replace("KO", "PG"), tag, "A")]) == [("A", first), ("A", up.replace("KO", "PG"))]


# ---------------------------------------------------------------- R2-OPS-2


def _deadman(*runs):
    """kb_deadman_state's problems with these runs only: (job, status, seconds ago)."""
    rows = ",".join(f"((select jobid from cron.job where jobname = '{job}'), '{st}', 'm', now() - interval '{ago} s')"
                    for job, st, ago in runs)
    out = psql(f"""begin;
      insert into vault.secrets (name, secret) values ('kaibot_alpaca_paper_key_id', 'k'), ('kaibot_alpaca_paper_secret', 's')
        on conflict (name) do nothing;
      insert into kaibot.deadman_key_probe (ts, req, state, status_code, settled_at) values (now(), 1, 'ok', 200, now());
      delete from cron.job_run_details;
      {f"insert into cron.job_run_details (jobid, status, return_message, start_time) values {rows};" if runs else ""}
      set local test.uid = '{OWNER}'; set local role authenticated;
      select jsonb_build_array(r->'ready', r->'problems') from public.kb_deadman_state() r;
      rollback;""", role=None).stdout.strip().splitlines()
    ready, problems = json.loads(out[-1])
    assert ready is (problems == [])
    return problems


ACT, WATCH = "kaibot_deadman", "kaibot_deadman_watch"


@needs_pg
def test_the_last_resort_stop_is_judged_by_each_jobs_own_newest_finished_run():
    assert _deadman((ACT, "succeeded", 1), (WATCH, "succeeded", 0)) == []
    # the job that acts fails every minute, the alarm job's good run is the newer one (and the other way round)
    every = [(ACT, "failed", i * 60 + 1) for i in range(5)] + [(WATCH, "succeeded", i * 60) for i in range(5)]
    assert _deadman(*every) == ["its last run failed"]
    assert _deadman((WATCH, "failed", 1), (ACT, "succeeded", 0)) == ["its last run failed"]
    assert _deadman((ACT, "succeeded", 1), (ACT, "failed", 61), (WATCH, "succeeded", 1)) == []  # it is well again
    # a run in progress says nothing yet, whatever pg_cron calls it
    for going in ("starting", "connecting", "sending", "running"):
        assert _deadman((ACT, "succeeded", 61), (WATCH, "succeeded", 61), (ACT, going, 1), (WATCH, going, 1)) == []
    assert _deadman((ACT, "failed", 61), (ACT, "running", 1), (WATCH, "succeeded", 1)) == ["its last run failed"]
    # the acting job rests at night and at weekends; the alarm job never does, and a run that hangs is no run
    assert _deadman((ACT, "succeeded", 200_000), (WATCH, "succeeded", 1)) == []
    assert _deadman((ACT, "succeeded", 1), (WATCH, "succeeded", 1800), (WATCH, "running", 1740)) == ["it has not run in the last 10 minutes"]
    assert _deadman((WATCH, "running", 1)) == _deadman() == ["it has not run yet"]
