"""Migration 0129 (audit loop, round 18, R18-APP-1): kb_book says what is left of the last close's difference.

The events are the engine's own (apps/web/src/testkit.auditloop18.rows.json and round 17's: the real engine with SimBroker, main's
engine and Monday's); the ledger's day is made here from the event of its close. Where a row is made by hand the test says so."""

# ruff: noqa: E501  (the SQL and the expected values read best whole)
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from test_audit_loop_16_0127_sql import sql
from test_audit_loop_17_0128_sql import BOOKS, ENGINES, rows
from test_notifications_run_0124_sql import NEW_RUN
from test_push_notifications_sql import OTHER, OWNER, SEED, needs_pg, owner, psql  # noqa: F401  (the fixture that seeds the owner)

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "migrations" / "0129_what_is_left_of_a_close.sql"
ROWS = json.loads((ROOT / "apps/web/src/testkit.auditloop18.rows.json").read_text())


def books(case: str, engine: str) -> list[dict]:
    """Every comparison and accept of the run, from its first day (the pages get the newest 80 events only)."""
    return ROWS[case][engine]["books"] if case in ROWS else rows(case, engine, *BOOKS)


DAY = "insert into kaibot.ledger_day (run_id, session, ts, start_equity, close_equity, close_equity_venue, cash, invested, realized_venue, pnl_venue, pnl_shadow, gross, overnight, positions, reconciled)"


def day_of(e: dict) -> str:
    body = json.dumps({k: e["payload"][k] for k in ("ok", "ts", "positions", "cash_diff")}).replace("'", "''")
    return f"""{DAY} values (:r1, ('{e["ts"]}'::timestamptz at time zone 'America/New_York')::date, '{e["ts"]}', 1, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0, '{body}') on conflict do nothing;"""


def ask(evs: list[dict], *more: str, session: str = "null", what: str = "public.kb_book(:r1, {})->'reconciled'", uid: str = OWNER):
    """kb_book's answer over these events and the ledger's day of the last one."""
    out = psql("begin;\n" + SEED + "\n".join([*(sql(e["ts"], e["type"], e["payload"]) for e in evs), *(day_of(e) for e in evs if e["type"] == "ledger_mismatch" and "during" not in e["payload"]), *more])
               + f"\nselect {what.format(session)};\nrollback;", uid)
    return json.loads(out.splitlines()[-1] or "null") if out else None


CASH = {"kind": "cash", "symbol": None}


@needs_pg
@pytest.mark.parametrize("engine", ENGINES)
def test_an_accept_of_five_weeks_ago_explains_the_last_close(engine):
    evs = books("accepted-long", engine)
    [acc] = [e for e in evs if e["type"] == "command_accept_reconcile"]
    assert acc["ts"][:10] == "2026-12-16" and evs[-1]["ts"][:10] == "2027-01-21" and len([e for e in evs if e["ts"] > acc["ts"]]) == 24
    r = ask(evs)
    d = r["difference"]
    assert r["ok"] is False and d["ts"] == r["ts"] == evs[-1]["payload"]["ts"]
    assert (d["left"], d["known"]) == (None, False)
    assert [{k: a[k] for k in ("kind", "symbol", "offset")} for a in d["accepted"]] == [{**CASH, "offset": -300.0}]
    # as an instant: the accept, and the close's event
    same = "select '%s'::timestamptz = '%s'::timestamptz;"
    assert psql(same % (d["accepted"][0]["since"], acc["ts"]) + same % (d["at"], evs[-1]["ts"])).split() == ["t", "t"]
    # an earlier close on request, and one from before the accept
    assert ask(evs, session="'2026-12-18'")["difference"]["ts"][:10] == "2026-12-18"
    # by hand: a clean close in between ended it (the engine writes nothing then), and so did another amount at the last close
    assert ask([e for e in evs if e["ts"][:10] != "2027-01-05"])["difference"]["left"] == evs[-1]["payload"]
    more = {**evs[-1], "payload": {**evs[-1]["payload"], "cash_diff": -900.0}}
    assert ask([*evs[:-1], more])["difference"] | {"at": 0} == {"ts": d["ts"], "at": 0, "left": more["payload"], "known": False, "accepted": []}


@needs_pg
@pytest.mark.parametrize("engine", ENGINES)
def test_it_says_of_every_story_what_the_notifications_say(engine):
    want = {"fee-night": (True, False, 1), "drift-night": (True, False, 1), "accepted-night": (True, False, 1), "small-gap": (True, False, 1),
            "fee-and-more": (False, False, 0), "healed-night": (False, False, 0), "cli-night": (False, False, 0), "first-evening": (False, False, 0),
            "split-night": (True, True, 0)}
    for case, (nothing, known, accepted) in want.items():
        d = ask(books(case, engine))["difference"]
        assert (d["left"] is None, d["known"], len(d["accepted"])) == (nothing, known, accepted), case
    [took] = ask(books("small-gap", engine))["difference"]["accepted"]  # $3 of cash beside it is within the engine's tolerance
    assert (took["kind"], took["symbol"], took["offset"]) == ("quantity", "KO", 3.0)


@needs_pg
def test_a_split_beside_an_accept_a_day_without_events_and_another_run():
    evs = books("split-night", "fix")
    last = evs[-1]
    # by hand: $300 less since that afternoon, accepted, beside the split: both explained, and only the cash by the owner
    acc = {"type": "command_accept_reconcile", "ts": last["ts"].replace("T21:", "T19:"), "run_id": None, "payload": {"reason": "seen", "shown": [{**CASH, "offset": -300.0}]}}
    both = {**last, "payload": {**last["payload"], "cash_diff": -300.0}}
    d = ask([*evs[:-1], acc, both])["difference"]
    assert (d["left"], d["known"], [a["kind"] for a in d["accepted"]]) == (None, True, ["cash"])
    # by hand: not accepted, the cash alone is left
    left = ask([*evs[:-1], both])["difference"]
    assert (left["left"]["cash_diff"], left["left"]["positions"], left["known"], left["accepted"]) == (-300.0, {}, True, [])
    # no difference at any close; an emergency stop's own comparison is none of a close
    clean = (f"{DAY} values (:r1, '2026-12-15', '2026-12-15 21:00+00', 1, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0,"
             "  '{\"ok\": true, \"ts\": \"2026-12-15T21:00:07+00:00\"}');")
    assert ask([], clean)["difference"] is None
    assert ask([{**last, "payload": {**last["payload"], "during": "flatten (stop)"}}], clean)["difference"] is None
    assert ask([], NEW_RUN, clean, sql(last["ts"], last["type"], last["payload"]).replace(":r1,", ":r2,"))["difference"] is None


@needs_pg
def test_a_failure_in_it_costs_only_its_own_key():
    evs = books("first-evening", "fix")
    broken = "create or replace function kaibot.notify_close_left(p_event bigint, out left_ jsonb, out by_ bigint) language plpgsql stable set search_path = '' as $$ begin raise exception 'broken'; end $$;"
    r = ask(evs, broken)
    assert r["ok"] is False and r["cash_diff"] == -40.0 and r["difference"] is None
    whole = ask(evs, broken, what="public.kb_book(:r1, {})")
    assert whole["session"] == "2026-12-17" and set(whole) == {"run_id", "session", "mtm", "positions", "exposure", "reconciled"}
    # by hand: values that cannot be read never cost the answer, and are never taken as explained
    acc = {"type": "command_accept_reconcile", "ts": evs[-1]["ts"].replace("T21:", "T20:"), "payload": {"shown": [{**CASH, "offset": -40.0}]}}
    ok = ask([*evs, acc, evs[-1]])["difference"]
    assert ok["left"] is None
    for bad in ("x", None, [], {}, 5, True):
        for p in ({"positions": bad, "cash_diff": -900.0}, {"cash_diff": bad}, {"tolerance": bad, "cash_diff": -900.0}, {"positions": {"KO": bad}}, {"positions": {"KO": {"ledger": bad, "broker": 3}}}):
            d = ask([*evs, acc, {**evs[-1], "payload": {**evs[-1]["payload"], **p}}])["difference"]
            readable = p in ({"cash_diff": None}, {"positions": {}}, {"cash_diff": 5}, {"positions": None})
            assert d is not None and (d["left"] is not None or readable), p


@needs_pg
def test_only_the_owner_asks_and_nobody_calls_the_helper():
    evs = books("first-evening", "fix")
    with pytest.raises(AssertionError, match="not authorised"):
        ask(evs, uid=OTHER)
    got = psql("""select has_function_privilege(r, f, 'execute') from (values ('anon'), ('authenticated'), ('service_role')) v(r)
      cross join (values ('kaibot.book_difference(bigint, date)'), ('public.kb_book(bigint, date)')) w(f) where r <> 'service_role' or f like 'kaibot%' order by f, r;""")
    assert got.split() == ["f", "f", "f", "f", "t"]


@needs_pg
def test_it_is_quick_a_year_after_the_accept_among_300_000_events():
    evs = books("accepted-long", "main")
    last = evs[-1]["ts"]
    year = f"""insert into kaibot.event (ts, run_id, type, payload, hash)
      select '{last}'::timestamptz + make_interval(secs => 103.0 * g), :r1, (array['multi_day_fill', 'daily_fetch', 'official_close', 'heartbeat_note'])[1 + g % 4], jsonb_build_object('symbol', 'KO', 'x', repeat('y', 100)), 'x' from generate_series(1, 300000) g;
      insert into kaibot.event (ts, run_id, type, payload, hash)
      select kaibot.notify_close_at(d::date) + interval '7 s', :r1, 'ledger_mismatch', jsonb_build_object('ok', false, 'positions', '{{}}'::jsonb, 'cash_diff', -337.33, 'tolerance', 47.5, 'ts', d), 'x'
        from generate_series('{last}'::timestamptz + interval '1 day', '{last}'::timestamptz + interval '1 year', interval '1 day') d where kaibot.notify_close_at(d::date) is not null order by d;
      analyze kaibot.event;"""
    mute = "set session_replication_role = replica;"  # the filler is not queued
    d, ms = psql("begin;\n" + SEED + mute + "\n".join([*(sql(e["ts"], e["type"], e["payload"]) for e in evs), day_of(evs[-1]), year])
                 + "\nselect kaibot.book_difference(:r1, null) is not null;\nselect clock_timestamp() as t0 \\gset\nselect kaibot.book_difference(:r1, null)->'left' = 'null'::jsonb;\nselect extract(epoch from clock_timestamp() - :'t0'::timestamptz) * 1000;\nrollback;", OWNER).splitlines()[-2:]
    assert d == "t" and float(ms) < 600, ms  # about 60 ms here; the limit leaves room for a busy machine


def test_the_file_replaces_no_right_and_deletes_nothing():
    code = re.sub(r"--[^\n]*", "", FILE.read_text())
    assert not re.search(r"\b(delete|drop|truncate)\b", code, re.I)
    assert "set local lock_timeout = '5s';" in code and "lvl > 129" in code and "0129 needs 0128" in code
    assert set(re.findall(r"create or replace function ([\w.]+)", code)) == set(re.findall(r"revoke all on function ([\w.]+)\(", code)) == {"kaibot.book_difference", "public.kb_book"}


def test_kb_book_is_0028s_with_one_more_key():
    def body(name: str) -> str:
        s = re.sub(r"--[^\n]*", "", (ROOT / "migrations" / name).read_text())
        i = s.index("create or replace function public.kb_book(")
        return re.sub(r"\s+", " ", s[i:s.index("to authenticated;", i)])

    key = ", 'difference', kaibot.book_difference(p_run, p_session)"
    new = body(FILE.name)
    assert new.count(key) == 1 and new.replace(key, "") == body("0028_stop_none_by_design.sql")
