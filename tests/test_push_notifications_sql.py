"""Migration 0074: push notifications from the engine's own events (owner's request of 12 Dec 2026; #1233, #1376).

The engine is not changed: an AFTER INSERT trigger on kaibot.event appends one row to kaibot.notify_outbox (and can
never fail or hold the event insert), and kaibot.notify_tick() (pg_cron, every minute) turns the outbox into
notifications. The texts are checked here against payloads recorded from production (the sale of PFE and BIIB on
Wed 9 Dec 2026, the 30 buys of Wed 18 Nov with 7 fills and 23 expired orders, TSLA's fail-safe stop of Mon 7 Dec, the
halts of Sat 12 Dec), so a change in what the engine writes shows here first.

The file checks run everywhere; the SQL checks need the scratch Postgres of tests/pg_scratch.py (KAIBOT_TEST_PG; CI
and KAIBOT_TEST_PG_AUTO=1 build one; skipped otherwise)."""

# ruff: noqa: E501  (the SQL and the expected texts read best whole)
from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MIG = next((ROOT / "migrations").glob("*_push_notifications.sql"))
ENGINE = ROOT / "src" / "kaibot" / "engine" / "live_daily.py"
PG = os.environ.get("KAIBOT_TEST_PG")
needs_pg = pytest.mark.skipif(not PG, reason="set KAIBOT_TEST_PG to a scratch Postgres with the migrations applied")
OWNER, OTHER = "00000000-0000-0000-0000-000000000001", "00000000-0000-0000-0000-000000000002"
RULE = "trend_momentum"


def _code() -> str:
    return "\n".join(ln for ln in MIG.read_text().splitlines() if not ln.lstrip().startswith("--")).lower()


# ---------------------------------------------------------------- the file


def test_additive_only():
    s = _code()
    assert not re.search(r"\b(drop|truncate|alter table kaibot\.(?!notify_)\w+|delete from kaibot\.(?!notify_))", s)
    assert not re.search(r"\bupdate kaibot\.(?!notify_)", s)
    assert "create or replace trigger event_notify_outbox after insert on kaibot.event" in s


def test_the_trigger_only_appends_and_swallows_every_error():
    s = MIG.read_text()
    body = s[s.index("create or replace function kaibot.notify_enqueue()"):s.index("create or replace trigger event_notify_outbox")]
    assert "insert into kaibot.notify_outbox (event_id, type, ts) values (new.id, new.type, new.ts);" in body
    assert "exception when others then" in body and "raise warning" in body
    assert "lock_timeout" in body
    assert not re.search(r"\bnet\.|http|raise exception", body)  # no HTTP and no error out of it


def test_owner_functions_follow_0067s_pattern():
    s = _code()
    for fn in ("kb_notify_status", "kb_notify_subscribe", "kb_notify_unsubscribe", "kb_notify_test"):
        i = s.index(f"create or replace function public.{fn}(")
        head = s[i:s.index("begin", i) + 200]
        assert "security definer set search_path = ''" in head
        assert "if not kaibot.is_owner() then raise exception 'not authorised'" in head
    for fn in ("kb_notify_claim", "kb_notify_report", "kb_notify_sender_key"):
        assert f"'public.{fn}(" in s  # granted to service_role only (the rights block)
    assert " to anon" not in s


def test_the_event_payload_keys_read_are_the_ones_the_engine_writes():
    src = ENGINE.read_text()
    fill = re.search(r'self\.event\("multi_day_fill", \{(.*?)\}\)', src, re.S).group(1)
    assert {"strategy", "symbol", "side", "qty", "px", "coid"} <= set(re.findall(r'"(\w+)":', fill))
    orders = re.search(r'self\.event\("multi_day_orders", \{(.*?)\}\)\n', src, re.S).group(1)
    assert {"strategy", "session", "sent", "skipped", "withheld"} <= set(re.findall(r'"(\w+)"', orders))
    dec = re.search(r'self\.event\("multi_day_decision", \{(.*?)\}\)\n', src, re.S).group(1)
    assert {"strategy", "fill_session", "decides", "buy", "sell", "buy_candidates", "held"} <= set(re.findall(r'"(\w+)"', dec))
    sent = re.search(r'sent = \[\{(.*?)\} for x in res\.sent\]', src, re.S).group(1)
    assert {"coid", "symbol", "side", "qty", "state", "reason"} <= set(re.findall(r'"(\w+)":', sent))


# ---------------------------------------------------------------- on a scratch Postgres


def psql(sql: str, uid: str = "") -> str:
    r = subprocess.run(["psql", *shlex.split(PG), "-tA", "-q", "-v", "ON_ERROR_STOP=1"],
                       input=f"set test.uid = '{uid}';\n" + sql, capture_output=True, text=True)
    if r.returncode:
        raise AssertionError(r.stderr)
    return r.stdout.strip()


@pytest.fixture(autouse=True)
def owner():
    if PG:
        psql(f"""insert into auth.users (id) values ('{OWNER}'), ('{OTHER}') on conflict do nothing;
          insert into kaibot.owner (user_id) values ('{OWNER}') on conflict do nothing;""")


def _ev(ts: str, typ: str, payload: dict) -> str:
    body = json.dumps(payload).replace("'", "''")
    return f"insert into kaibot.event (ts, run_id, type, payload, hash) values ('{ts}'::timestamptz, :r1, '{typ}', '{body}'::jsonb, md5(random()::text));"


DEVICE = f"""insert into kaibot.notify_device (user_id, channel, endpoint, p256dh, auth, device)
  values ('{OWNER}', 'webpush', 'https://web.push.apple.com/QWERTY', 'BPk', 'au', 'iPhone');"""
# (0124: a run that is told to sell everything has no reminder, so a command another test file left waiting in this database is
# closed first; all of it is rolled back)
SEED = """update kaibot.command set applied_at = now() where applied_at is null;
insert into kaibot.run (amount_usd, status) values (95000, 'running') returning id as r1 \\gset
insert into kaibot.heartbeat (process, ts, detail) values ('engine', '2100-01-01', '{"state": "ok"}')
  on conflict (process) do update set ts = excluded.ts, detail = excluded.detail;
"""


def _lp(session: str, sym: str, qty: float, cost: float) -> str:
    return (f"insert into kaibot.ledger_position (run_id, session, strategy, symbol, qty, avg_cost, mark, priced, stop_state)"
            f" values (:r1, '{session}', '{RULE}', '{sym}', {qty}, {cost}, {cost}, true, 'none_by_design');")


def run(steps: list[str], ticks: list[str], extra: str = "", device: bool = True) -> list[dict]:
    """In one rolled-back transaction: seed a run (and the owner's device), apply `steps` (events and rows), run
    kaibot.notify_tick at each time of `ticks` (UTC), and return every notification written, oldest first."""
    sql = "begin;\n" + SEED + (DEVICE if device else "") + "\n" + "\n".join(steps) + "\n" + extra + "\n"
    sql += "\n".join(f"select kaibot.notify_tick('{t}'::timestamptz);" for t in ticks)
    sql += """
      select coalesce(jsonb_agg(jsonb_build_object('key', m.key, 'category', m.category, 'title', m.title, 'body', m.body,
               'url', m.url, 'dry_run', m.dry_run, 'status', (select string_agg(d.status, ',') from kaibot.notify_delivery d where d.message_id = m.id),
               'not_before', (select min(d.not_before) from kaibot.notify_delivery d where d.message_id = m.id))
               order by m.id), '[]') from kaibot.notify_message m;
      rollback;"""
    out = psql(sql).splitlines()
    return json.loads(out[-1])


def titles(msgs: list[dict], category: str | None = None) -> list[str]:
    return [m["title"] for m in msgs if category is None or m["category"] == category]


# recorded from production (kaibot.event 414, 416, 417, 419-423; decision payload shortened to the keys read)
DEC_1209 = {"buy": [], "held": {"A": 17.0, "PFE": 140.0, "BIIB": 9.0, "WMT": 27.0}, "sell": {"PFE": "rank", "BIIB": "gap"},
            "ranked": 268, "decides": True, "session": "2026-12-08", "strategy": RULE, "decided_at": "2026-12-09T02:56:11+00:00",
            "fill_session": "2026-12-09", "buy_candidates": []}
ORD_1209 = {"sent": [{"qty": 140, "coid": "kb128381296941-trend_momentum-PFE-20261209-sell-1", "side": "sell", "state": "accepted", "reason": None, "symbol": "PFE"},
                     {"qty": 9, "coid": "kb128381296941-trend_momentum-BIIB-20261209-sell-1", "side": "sell", "state": "accepted", "reason": None, "symbol": "BIIB"}],
            "retry": False, "session": "2026-12-09", "skipped": [], "canceled": [], "deferred": [], "strategy": RULE}


def _fill(sym: str, side: str, qty: float, px: float, coid: str, ts: str | None = None, purpose: str | None = None) -> dict:
    return {"px": px, "qty": qty, "coid": coid, "side": side, "symbol": sym, "strategy": RULE,
            **({"ts": ts} if ts else {}), **({"purpose": purpose} if purpose else {})}


FILLS_1209 = [
    ("2026-12-09 20:51:10.937+00", _fill("PFE", "sell", 64, 28.38, ORD_1209["sent"][0]["coid"], "2026-12-09T20:50:28.200397Z", "sell")),
    ("2026-12-09 20:51:10.945+00", _fill("BIIB", "sell", 7, 301.13, ORD_1209["sent"][1]["coid"], "2026-12-09T20:50:29.022718Z", "sell")),
    ("2026-12-09 20:51:10.953+00", _fill("PFE", "sell", 76, 28.38, ORD_1209["sent"][0]["coid"], "2026-12-09T20:50:29.247943Z", "sell")),
    ("2026-12-09 20:51:10.961+00", _fill("BIIB", "sell", 1, 301.13, ORD_1209["sent"][1]["coid"], "2026-12-09T20:50:29.998451Z", "sell")),
    ("2026-12-09 20:51:10.969+00", _fill("BIIB", "sell", 1, 300.97, ORD_1209["sent"][1]["coid"], "2026-12-09T20:50:32.573597Z", "sell")),
]
BOOK_1208 = [_lp("2026-12-08", "PFE", 140, 28.5039), _lp("2026-12-08", "BIIB", 9, 251.48)]


@needs_pg
def test_the_week_of_9_dec_plan_reminder_each_sale_and_the_summary():
    steps = [*BOOK_1208, _ev("2026-12-09 02:56:12+00", "multi_day_decision", DEC_1209),
             _ev("2026-12-09 20:50:12+00", "multi_day_orders", ORD_1209),
             *[_ev(ts, "multi_day_fill", f) for ts, f in FILLS_1209]]
    msgs = run(steps, ["2026-12-09 20:40:30+00", "2026-12-09 20:52:00+00"])
    assert [(m["category"], m["title"], m["body"]) for m in msgs] == [
        ("plan", "Plan for Wed 9 Dec, 21:50 (15:50 ET)", "Sell 2 (PFE, BIIB)."),
        ("reminder", "Orders go out in 10 minutes: 2 sells", "At 21:50 (15:50 ET). Sell PFE, BIIB."),
        ("order", "Sold 9 BIIB at $301.11 · ▲ +$446.69", "Wed 9 Dec, 21:50 (15:50 ET) · $2,710.01 in total · bought at $251.48 on average"),
        ("order", "Sold 140 PFE at $28.38 · ▼ −$17.35", "Wed 9 Dec, 21:50 (15:50 ET) · $3,973.20 in total · bought at $28.50 on average"),
        ("summary", "Orders done: 2 sold, all filled", "Wed 9 Dec. Activity has each order."),
    ]
    assert all(re.fullmatch(r"/activity\?run=\d+", m["url"]) for m in msgs)  # 0124: on the run they are about
    assert {m["status"] for m in msgs} == {"pending"}
    # the two sales add up to the session's reported result (session_end 429.34)
    assert round(446.69 - 17.35, 2) == 429.34


# the decision of 4 Dec 2026 (recorded from production): 6 held, nothing to sell, 41 ranked buy CANDIDATES; with
# max_names 30 there were 24 free places (and 20 were bought on 2 Dec's send, cash being the limit)
CAND_1204 = ["GILD", "ULTA", "A", "MCK", "HCA", "KR", "BDX", "PG", "ISRG", "DIS", "TSLA", "CME", "MAR", "V", "RSG", "KDP",
             "DHR", "LLY", "REGN", "HLT", "MA", "WMT", "AAPL", "MO", "COST", "ADP", "ICE", "COP", "KO", "AMGN", "EW", "ROP",
             "MDT", "PSX", "CVX", "HUM", "ECL", "ED", "RMD", "SNPS", "PGR"]
DEC_1204 = {"buy": CAND_1204[:10], "buy_candidates": CAND_1204, "sell": {}, "decides": True, "session": "2026-12-01",
            "strategy": RULE, "fill_session": "2026-12-02",
            "held": {"APA": 26, "BBY": 23, "PFE": 59, "TMO": 4, "ABBV": 5, "BIIB": 11}}


@needs_pg
def test_the_plan_names_only_as_many_buys_as_there_are_free_places():
    msgs = run([_ev("2026-12-02 02:00:00+00", "multi_day_decision", DEC_1204)], ["2026-12-02 02:01:00+00", "2026-12-02 20:41:00+00"])
    plan = next(m for m in msgs if m["category"] == "plan")
    assert plan["title"] == "Plan for Wed 2 Dec, 21:50 (15:50 ET)"
    assert plan["body"].startswith("Buy up to 24 (GILD, ULTA, A")
    rem = next(m for m in msgs if m["category"] == "reminder")
    assert rem["title"] == "Orders go out in 9 minutes: up to 24 buys"
    full = {**DEC_1209, "held": {f"S{i}": 1 for i in range(30)}, "sell": {"S0": "rank"}, "buy_candidates": ["COST", "AAPL"]}
    msgs = run([_ev("2026-12-09 02:56:12+00", "multi_day_decision", full)], ["2026-12-09 02:57:00+00"])
    assert [m["body"] for m in msgs] == ["Sell 1 (S0), buy up to 1 (COST)."]  # 30 held, 1 sold: one free place


@needs_pg
def test_a_partial_fill_waits_for_the_rest_of_its_order():
    first = FILLS_1209[0]
    msgs = run([*BOOK_1208, _ev("2026-12-09 20:50:12+00", "multi_day_orders", ORD_1209), _ev(first[0], "multi_day_fill", first[1])],
               ["2026-12-09 20:55:00+00"])
    assert titles(msgs, "order") == []  # 64 of 140 PFE: not final before the close


ORD_1118 = {"sent": [{"qty": q, "coid": f"kb128381296941-trend_momentum-{s}-20261118-buy-1", "side": "buy", "state": "accepted", "reason": None, "symbol": s}
                     for s, q in [("MPC", 4), ("APA", 48), ("BBY", 23), ("PFE", 132), ("ABBV", 13)]],
            "retry": False, "session": "2026-11-18", "skipped": [], "canceled": [], "deferred": [], "strategy": RULE}
FILLS_1118 = [("2026-11-18 21:00:07.919+00", _fill("APA", "buy", 26, 45.54, ORD_1118["sent"][1]["coid"])),
              ("2026-11-18 21:00:07.921+00", _fill("ABBV", "buy", 5, 286.16, ORD_1118["sent"][4]["coid"])),
              ("2026-11-18 21:00:07.922+00", _fill("BBY", "buy", 23, 100.32, ORD_1118["sent"][2]["coid"])),
              ("2026-11-18 21:00:07.924+00", _fill("PFE", "buy", 59, 28.07, ORD_1118["sent"][3]["coid"]))]


def _unfilled(sym: str, qty: float, filled: float) -> dict:
    return {"qty": qty, "tif": "cls", "coid": f"kb128381296941-trend_momentum-{sym}-20261118-buy-1", "left": qty - filled,
            "side": "buy", "type": "market", "filled": filled, "status": "expired", "symbol": sym, "purpose": "buy",
            "session": "2026-11-18", "strategy": RULE}


@needs_pg
def test_the_buys_of_18_nov_filled_in_part_expired_and_the_summary():
    steps = [_ev("2026-11-18 14:31:25+00", "multi_day_orders", ORD_1118), *[_ev(ts, "multi_day_fill", f) for ts, f in FILLS_1118]]
    # 21:02 UTC: BBY is complete; the others wait. 21:21 UTC (the close + 21 minutes): the rest is final.
    msgs = run(steps, ["2026-11-18 21:02:00+00", "2026-11-18 21:21:00+00"])
    assert [(m["title"], m["body"]) for m in msgs] == [
        ("Bought 23 BBY at $100.32", "Wed 18 Nov, 22:00 (16:00 ET) · $2,307.36 in total"),
        ("Bought 5 of 13 ABBV at $286.16", "8 not filled: no fill was reported by the close. Wed 18 Nov, 22:00 (16:00 ET)"),
        ("Bought 26 of 48 APA at $45.54", "22 not filled: no fill was reported by the close. Wed 18 Nov, 22:00 (16:00 ET)"),
        ("Buy of 4 MPC not filled", "No fill was reported by the close."),
        ("Bought 59 of 132 PFE at $28.07", "73 not filled: no fill was reported by the close. Wed 18 Nov, 22:00 (16:00 ET)"),
        ("Orders done: 4 bought, 3 only in part, 1 not filled", "Wed 18 Nov. Activity has each order."),
    ]


@needs_pg
def test_an_expired_order_says_so_when_the_engine_reports_it():
    steps = [_ev("2026-11-18 14:31:25+00", "multi_day_orders", ORD_1118), _ev("2026-11-18 21:05:00+00", "multi_day_unfilled", _unfilled("MPC", 4, 0))]
    msgs = run(steps, ["2026-11-18 21:06:00+00"])
    assert [(m["title"], m["body"]) for m in msgs] == [("Buy of 4 MPC not filled", "The order expired at the close.")]


@needs_pg
def test_refused_and_held_back_orders_say_why():
    orders = {**ORD_1209, "sent": [{**ORD_1209["sent"][0], "state": "rejected", "reason": "insufficient qty available for order"}],
              "withheld": [["COST", "cash budget: no room for one share"]]}
    msgs = run([*BOOK_1208, _ev("2026-12-09 20:50:12+00", "multi_day_orders", orders)], ["2026-12-09 21:21:00+00"])
    assert [(m["title"], m["body"]) for m in msgs if m["category"] == "order"] == [
        ("Sale of 140 PFE not filled", "The broker refused it: insufficient qty available for order. kaibo tries again at the next session."),
        ("Buy of COST not sent", "Held back before sending: cash budget: no room for one share."),
    ]


@needs_pg
def test_a_late_fill_after_the_final_word_sends_an_update():
    steps = [_ev("2026-11-18 14:31:25+00", "multi_day_orders", ORD_1118), _ev("2026-11-18 21:05:00+00", "multi_day_unfilled", _unfilled("MPC", 4, 0))]
    late = _ev("2026-11-19 13:00:00+00", "multi_day_fill", _fill("MPC", "buy", 4, 190.0, ORD_1118["sent"][0]["coid"]))
    msgs = run([*steps, "select kaibot.notify_tick('2026-11-18 21:06:00+00');", late], ["2026-11-19 13:01:00+00"])
    assert "Update: Bought 4 MPC at $190.00" in titles(msgs, "order")
    assert titles(msgs, "order").count("Buy of 4 MPC not filled") == 1


@needs_pg
def test_the_fail_safe_stop_of_7_dec_is_a_safety_notification():
    stop = "kbdm-trend_momentum-TSLA-20261204-dmstop.g0"
    steps = [_lp("2026-12-04", "TSLA", 4, 412.15),
             _ev("2026-12-07 14:31:17+00", "multi_day_fill", _fill("TSLA", "sell", 2, 362.19, stop, "2026-12-07T14:31:04.102203Z", "stop")),
             _ev("2026-12-07 14:33:14+00", "multi_day_fill", _fill("TSLA", "sell", 2, 359.8, stop, "2026-12-07T14:32:56.20586Z", "stop"))]
    msgs = run(steps, ["2026-12-07 14:34:00+00", "2026-12-07 14:36:00+00"])
    assert [(m["category"], m["title"], m["url"]) for m in msgs] == [
        ("safety", "Last-resort stop sold 4 TSLA at $361.00 · ▼ −$204.62", "/safety")]
    assert msgs[0]["body"] == "Mon 7 Dec, 15:32 (09:32 ET) · $1,443.98 in total · bought at $412.15 on average"


@needs_pg
def test_halts_and_critical_events_are_safety_notifications():
    steps = [
        _ev("2026-12-12 19:19:39+00", "halt", {"kind": "engine_errors", "reason": "3 loop errors in a row: Alpaca 0: giving up on GET https://paper-api.alpaca.markets/v2/clock: deadline 20 s"}),
        _ev("2026-12-12 08:57:40+00", "halt", {"kind": "engine_errors", "reason": "3 loop errors in a row: Alpaca 401: <html>\r\n<head><title>401 Authorization Required</title></head>"}),
        _ev("2026-12-16 21:05:00+00", "multi_day_error", {"step": "sale_unsent", "session": "2026-12-16", "sales": [[RULE, "PFE", 140.0, 0], [RULE, "BIIB", 9.0, 0]], "count": 2, "error": "2 due sale(s) did not go out in the send window", "action": "..."}),
        _ev("2026-12-16 21:05:00+00", "multi_day_sale_refused", {"session": "2026-12-16", "sales": [[RULE, "PFE", "kb1-x", "wash trade"]], "action": "the venue refused these sales at every try of the window: they are sent again at the next session; check the reason at the broker"}),
        _ev("2026-12-16 21:05:00+00", "session_end", {"day": "2026-12-16"}),  # not one of the kinds: never queued
    ]
    msgs = run(steps, ["2026-12-16 21:06:00+00"])
    assert [(m["title"], m["body"]) for m in msgs] == [
        ("Halted: kaibo stopped new buys", "3 loop errors in a row: Alpaca 0: giving up on GET https://paper-api.alpaca.markets/v2/clock: deadline 20 s"),
        ("Halted: kaibo stopped new buys", "3 loop errors in a row: Alpaca 401: 401 Authorization Required"),
        ("2 due sales not sent in the window", "PFE, BIIB. They are sent at the next session's window."),
        ("The broker refused a sale all through the send window", "PFE. the venue refused these sales at every try of the window: they are sent again at the next session; check the reason at the broker"),
    ]
    assert {m["url"] for m in msgs} == {"/safety"}


@needs_pg
def test_the_engine_silent_in_market_hours_and_while_orders_are_due():
    hb = "insert into kaibot.heartbeat (process, ts, detail) values ('engine', '2026-12-09 20:12:00+00', '{\"state\": \"ok\"}') on conflict (process) do update set ts = excluded.ts, detail = excluded.detail;"
    msgs = run([hb, _ev("2026-12-09 02:56:12+00", "multi_day_decision", DEC_1209)], ["2026-12-09 20:52:00+00"])
    assert [(m["title"], m["body"]) for m in msgs if m["category"] == "safety"] == [
        ("kaibo is not running", "It cannot send orders until it is back. Last sign of life: Wed 9 Dec, 21:12 (15:12 ET)."),
        ("Orders are due and kaibo is not running", "The send window is open now; nothing goes out until kaibo is back."),
    ]
    assert run([hb], ["2026-12-12 20:52:00+00"]) == []  # a Saturday: no session, nothing said


@needs_pg
def test_quiet_hours_hold_all_but_safety():
    quiet = "update kaibot.notify_device set quiet_from = '22:00', quiet_until = '07:00', tz = 'Europe/Berlin';"
    steps = [quiet, _ev("2026-12-09 02:56:12+00", "multi_day_decision", DEC_1209),
             _ev("2026-12-09 02:57:00+00", "halt", {"kind": "watchdog", "reason": "engine heartbeat 94 s old"})]
    msgs = run(steps, ["2026-12-09 02:58:00+00"])
    held = {m["category"]: datetime.fromisoformat(m["not_before"]).astimezone(UTC) for m in msgs}
    assert held["plan"] == datetime(2026, 12, 9, 6, 0, tzinfo=UTC)   # 07:00 Berlin
    assert held["safety"] == datetime(2026, 12, 9, 2, 58, tzinfo=UTC)


@needs_pg
def test_categories_switched_off_get_nothing():
    off = "update kaibot.notify_device set categories = '{safety}';"
    msgs = run([off, _ev("2026-12-09 02:56:12+00", "multi_day_decision", DEC_1209)], ["2026-12-09 02:58:00+00"])
    assert [m["status"] for m in msgs] == [None]  # the message is written (the record), no delivery


@needs_pg
def test_dry_run_writes_the_would_be_notifications_and_sends_nothing():
    dry = "update kaibot.notify_config set dry_run = true;"
    sql = ("begin;\n" + SEED + DEVICE + dry + _ev("2026-12-09 02:56:12+00", "multi_day_decision", DEC_1209)
           + "\nselect kaibot.notify_tick('2026-12-09 02:58:00+00'::timestamptz)->>'poked';"
           + "\nselect m.dry_run || ' ' || d.status from kaibot.notify_message m join kaibot.notify_delivery d on d.message_id = m.id;"
           + "\nselect count(*) from net.calls where url like '%notify-send%';\nrollback;")
    assert psql(sql).splitlines()[-3:] == ["false", "true dry_run", "0"]


@needs_pg
def test_a_pending_notification_pokes_the_sender():
    sql = ("begin;\n" + SEED + DEVICE + _ev("2026-12-09 02:56:12+00", "multi_day_decision", DEC_1209)
           + "\nselect kaibot.notify_tick('2026-12-09 02:58:00+00'::timestamptz)->>'poked';"
           + "\nselect url from net.calls order by id desc limit 1;\nrollback;")
    assert psql(sql).splitlines()[-2:] == ["true", "https://dosdkdlxejqynbgkjhup.supabase.co/functions/v1/notify-send"]


# ---------------------------------------------------------------- the outbox never fails the engine's write


@needs_pg
def test_a_broken_outbox_never_fails_the_event_insert():
    out = psql("""begin;
      insert into kaibot.run (amount_usd, status) values (10000, 'running') returning id as r1 \\gset
      alter table kaibot.notify_outbox add constraint broken check (false);
      insert into kaibot.event (run_id, type, payload, hash) values (:r1, 'halt', '{"kind": "x", "reason": "y"}', 'h') returning 'written';
      select count(*) from kaibot.notify_outbox;
      rollback;""")
    assert out.splitlines()[-2:] == ["written", "0"]


@needs_pg
def test_a_missing_outbox_table_never_fails_the_event_insert():
    out = psql("""begin;
      insert into kaibot.run (amount_usd, status) values (10000, 'running') returning id as r1 \\gset
      alter table kaibot.notify_outbox rename to notify_outbox_gone;
      insert into kaibot.event (run_id, type, payload, hash) values (:r1, 'multi_day_fill', '{}', 'h') returning 'written';
      rollback;""")
    assert out.splitlines()[-1] == "written"


@needs_pg
def test_a_locked_outbox_holds_the_event_insert_a_quarter_second_at_most():
    holder = subprocess.Popen(["psql", *shlex.split(PG), "-q", "-v", "ON_ERROR_STOP=1", "-c",
                               "begin; lock table kaibot.notify_outbox in access exclusive mode; select pg_sleep(6); commit;"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        time.sleep(1.0)
        t0 = time.monotonic()
        out = psql("""begin;
          insert into kaibot.run (amount_usd, status) values (10000, 'running') returning id as r1 \\gset
          insert into kaibot.event (run_id, type, payload, hash) values (:r1, 'halt', '{}', 'h') returning 'written';
          show lock_timeout;
          rollback;""")
        took = time.monotonic() - t0
    finally:
        holder.wait(timeout=30)
    assert out.splitlines()[-2:] == ["written", "0"]  # written, and the engine's own lock_timeout is untouched
    assert took < 3.0


@needs_pg
def test_only_the_listed_types_are_queued():
    out = psql("""begin;
      insert into kaibot.run (amount_usd, status) values (10000, 'running') returning id as r1 \\gset
      insert into kaibot.event (run_id, type, payload, hash) values (:r1, 'engine_start', '{}', 'h'), (:r1, 'multi_day_fill', '{}', 'h'),
        (:r1, 'daily_note', '{}', 'h'), (:r1, 'multi_day_decision', '{}', 'h');
      select string_agg(type, ',' order by id) from kaibot.notify_outbox;
      rollback;""")
    assert out.splitlines()[-1] == "multi_day_fill,multi_day_decision"


@needs_pg
def test_a_bad_event_is_marked_and_the_rest_go_on():
    def after(decision: dict, extra: str = "") -> list[str]:
        return titles(run([_ev("2026-12-09 02:56:12+00", "multi_day_decision", decision),
                           _ev("2026-12-09 02:57:00+00", "halt", {"kind": "watchdog", "reason": "engine heartbeat 94 s old"})],
                          ["2026-12-09 02:58:00+00"], extra))
    # its handling fails in the database (since 0128 no value of an event does that)
    assert after(DEC_1209, "alter table kaibot.notify_send add constraint t_fails check (session < '2000-01-01') not valid;") == ["Halted: kaibo stopped new buys"]
    # 0128: a day that cannot be read is the next session: the plan is said too
    assert after({**DEC_1209, "fill_session": "not a date"}) == [*after(DEC_1209)] == ["Plan for Wed 9 Dec, 21:50 (15:50 ET)", "Halted: kaibo stopped new buys"]


# ---------------------------------------------------------------- the app's and the sender's functions


def _as_owner(sql: str, uid: str = OWNER) -> str:
    return psql(f"begin; set local role authenticated; {sql}; rollback;", uid)


@needs_pg
def test_subscribe_list_test_and_unsubscribe_as_the_owner():
    out = psql("""begin;
      set local role authenticated;
      select public.kb_notify_subscribe('webpush', 'https://web.push.apple.com/ABC', 'BPk', 'au', 'iPhone',
             '{plan,order,safety}', '22:00', '07:00', 'Europe/Berlin')->>'ok';
      select (public.kb_notify_status()->'devices'->0)::text;
      select public.kb_notify_test('https://web.push.apple.com/ABC')->>'devices';
      reset role;
      select count(*) from net.calls where url like '%notify-send%';
      set local role authenticated;
      select public.kb_notify_status()->'recent'->0->>'title';
      select public.kb_notify_unsubscribe('https://web.push.apple.com/ABC')->>'ok';
      rollback;""", OWNER).splitlines()
    assert out[0] == "true"
    dev = json.loads(out[1])
    assert (dev["device"], dev["categories"], dev["quiet_from"], dev["quiet_until"]) == ("iPhone", ["plan", "order", "safety"], "22:00", "07:00")
    assert out[2:] == ["1", "1", "Test from kaibo", "true"]


@needs_pg
def test_nobody_but_the_owner():
    with pytest.raises(AssertionError, match="not authorised"):
        _as_owner("select public.kb_notify_subscribe('webpush', 'https://x.example/1', 'k', 'a', 'x', null, null, null, null)", OTHER)
    with pytest.raises(AssertionError, match="not authorised"):
        _as_owner("select public.kb_notify_status()", OTHER)
    for fn in ("public.kb_notify_claim(int)", "public.kb_notify_report(jsonb)", "public.kb_notify_sender_key(text)",
               "kaibot.notify_tick(timestamptz)"):
        assert psql(f"select has_function_privilege('authenticated', '{fn}', 'execute');") == "f", fn
    assert psql("select has_function_privilege('anon', 'public.kb_notify_test(text)', 'execute');") == "f"
    assert psql("select has_table_privilege('authenticated', 'kaibot.notify_device', 'select');") == "f"
    with pytest.raises(AssertionError, match="push service"):  # 0098 (X7-3): https alone is not enough
        _as_owner("select public.kb_notify_subscribe('webpush', 'http://not-https.example/1', 'k', 'a', 'x', null, null, null, null)")
    with pytest.raises(AssertionError, match="check"):
        _as_owner("select public.kb_notify_subscribe('webpush', 'https://web.push.apple.com/1', 'k', 'a', 'x', '{{everything}}', null, null, null)")


@needs_pg
def test_claim_and_report_sent_gone_and_retried():
    out = psql(f"""begin;
      {SEED}
      insert into kaibot.notify_device (user_id, channel, endpoint, p256dh, auth, device) values
        ('{OWNER}', 'webpush', 'https://web.push.apple.com/A', 'k', 'a', 'iPhone'),
        ('{OWNER}', 'expo', 'ExponentPushToken[abc123]', null, null, 'Android'),
        ('{OWNER}', 'webpush', 'https://fcm.googleapis.com/B', 'k', 'a', 'Mac');
      select kaibot.notify_emit('k1', 'safety', 'T', 'B', '/safety', 't', null, now() + interval '1 hour');
      set local role service_role;
      select jsonb_agg(x->>'channel' order by x->>'id') from jsonb_array_elements(public.kb_notify_claim(10)) x;
      select public.kb_notify_claim(10)::text;
      reset role;
      select jsonb_agg(jsonb_build_object('id', d.id,
               'ok', d.device_id = (select id from kaibot.notify_device where device = 'iPhone'),
               'gone', d.device_id = (select id from kaibot.notify_device where device = 'Android'), 'status', 201)) as res
        from kaibot.notify_delivery d \\gset
      set local role service_role;
      select public.kb_notify_report(:'res');
      reset role;
      select string_agg(v.device || ':' || d.status || ':' || v.active, ',' order by v.id)
        from kaibot.notify_delivery d join kaibot.notify_device v on v.id = d.device_id;
      rollback;""").splitlines()[-4:]
    assert json.loads(out[0]) == ["webpush", "expo", "webpush"]
    assert out[1] == "[]"  # claimed once
    assert out[2] == "3"
    assert out[3] == "iPhone:sent:true,Android:gone:false,Mac:pending:true"


@needs_pg
def test_the_sender_reports_only_its_public_key():
    out = psql("""begin;
      set local role service_role;
      select public.kb_notify_sender_key(repeat('A', 87));
      select public.kb_notify_sender_key(repeat('A', 87));
      reset role;
      select vapid_public = repeat('A', 87) from kaibot.notify_config;
      rollback;""").splitlines()
    assert out[-1] == "t"
    with pytest.raises(AssertionError, match="not a VAPID public key"):
        psql("begin; set local role service_role; select public.kb_notify_sender_key('{\"d\": \"a private key\"}'); rollback;")
    assert "vault" not in _code()  # the private key never reaches the database
