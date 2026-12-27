"""Migration 0133 (audit loop, R31-APP-2): Activity and Closed say why a trim, a part sale or a price exit was sold.

The rows are the real engine's with SimBroker (apps/web/src/testkit.auditloop31.rows.json, which the pages' tests read too): "trims" is the
week after Hunter to Steady with one trim not filled, one filled in part and one refused; "exits" a rule with a stop loss, a longest time and
half sold at a gain. The answers in that file are what the database says over them, checked here."""

# ruff: noqa: E501  (the SQL and the expected rows read best whole)
from __future__ import annotations

import json
import re

import pytest
from test_audit_loop_7_0122_sql import _fn
from test_audit_loop_28_0132_sql import Book, engine_rows, raw, rows_sql
from test_audit_loop_30_0133_sql import FILE, KIT31, ROWS, book, ev, put
from test_push_notifications_sql import needs_pg, psql

from kaibot.engine.daily import PRICE_EXITS
from kaibot.engine.ledger import PART_SALES

[WAS] = FILE.parent.glob("0132_*.sql")
PLAN, BOOK, TAPE, ORDERS, CLOSED = "public.kb_multiday_plan({r})", "public.kb_book({r})", "public.kb_tape({r}, 500)", "public.kb_results_orders({r})", "public.kb_book_closed({r})"
# what is asked when: the minute after the orders, that evening, and at the end
MOMENTS = {"trims": {"sent": "2026-12-16T20:52", "evening": "2026-12-16T22", "end": "9999"}, "exits": {"sent": "2026-12-23T20:52", "end": "9999"}}


def seed(case: str, upto: str = "9999", events=lambda e: e) -> str:
    """The run as the database held it at `upto`: the engine's rows written by then, and the closes booked by then."""
    rows = {**ROWS[case], "ledger_day": [d for d in ROWS[case]["ledger_day"] if d["ts"].replace(" ", "T") <= upto]}
    rows["ledger_position"] = [p for p in rows["ledger_position"] if p["session"] in {d["session"] for d in rows["ledger_day"]}]
    kept, ROWS["_at"] = ROWS.get("_at"), {**rows, "events": [e for x in rows["events"] if (e := events(json.loads(json.dumps(x))))]}
    try:
        return "insert into kaibot.run (amount_usd, status, level) values (95000, 'running', 'balanced') returning id as r1 \\gset\n" + "\n".join([*book("_at"), *put("_at", upto=upto)]) + "\n"
    finally:
        if kept is None:
            del ROWS["_at"]


def ask(sql: str, *calls) -> list:
    return [json.loads(x) for x in raw(sql, calls)]


def sales(tape: list) -> dict:
    return {(x["ts"][:10], x["symbol"]): x["exit_reason"] for x in tape if x["kind"] == "fill" and x["side"] == "sell"}


@needs_pg
def test_activity_says_why_a_trim_and_a_price_exit_were_sold():
    [trims] = ask(seed("trims"), TAPE)
    assert sales(trims) == {("2026-12-16", "CAT"): "rank", ("2026-12-16", "GOOGL"): "resize", ("2026-12-16", "V"): "resize", ("2026-12-17", "KO"): "resize", ("2026-12-17", "GOOGL"): "resize"}
    [exits, orders] = ask(seed("exits"), TAPE, ORDERS)
    assert {(o["session"], o["symbol"]): o["reason"] for o in orders if o["side"] == "sell"} == sales(exits)  # Results reads the same fills
    assert sales(exits) == {("2026-12-17", "GOOGL"): "max_hold", ("2026-12-18", "AMZN"): "stop_loss", ("2026-12-23", "KO"): "max_hold", ("2026-12-23", "V"): "max_hold", ("2026-12-23", "LLY"): "half_profit"}
    assert all(x["exit_reason"] is None for x in trims + exits if x["kind"] == "fill" and x["side"] == "buy")


@needs_pg
def test_closed_says_it_too_and_a_part_sale_is_not_closed():
    [trims] = ask(seed("trims"), CLOSED)
    assert [(c["symbol"], c["reason"]) for c in trims] == [("CAT", "rank")]
    [exits] = ask(seed("exits"), CLOSED)
    assert {c["symbol"]: c["reason"] for c in exits} == {"GOOGL": "max_hold", "AMZN": "stop_loss", "KO": "max_hold", "V": "max_hold"}


@needs_pg
def test_what_sold_it_is_the_plan_of_its_day_not_the_decision():
    """GOOGL at its longest time on the evening the weekly decision had it out of the ranks too; made by hand: the decision's reason."""
    def clash(e):
        if e["type"] == "multi_day_decision" and e["payload"].get("fill_session") == "2026-12-17":
            e["payload"]["sell"] = {"GOOGL": "rank"}
        return e
    dec = {"ts": "2026-12-16T21:01:00+00:00", "type": "multi_day_decision", "payload": {"strategy": "trend_momentum", "session": "2026-12-16", "fill_session": "2026-12-17", "decides": True, "sell": {"GOOGL": "rank"}}}
    rows = seed("exits", events=clash)
    # the decision is written before the plan of the next day, as the engine does
    first = seed("exits", "2026-12-16T22", clash) + ev(dec["ts"], dec["type"], dec["payload"]) + "\n" + "\n".join(put("exits", since="2026-12-17T00", upto="2026-12-17T23"))
    [tape] = ask(first, TAPE)
    assert sales(tape)["2026-12-17", "GOOGL"] == "max_hold" and sales(ask(rows, TAPE)[0])["2026-12-17", "GOOGL"] == "max_hold"


@needs_pg
@pytest.mark.parametrize("purpose", ["half_stop", "half_profit", "third_profit", "resize"])
def test_a_part_sale_says_its_purpose_also_when_only_the_order_id_has_it(purpose):
    def named(e):
        if e["type"] == "multi_day_fill" and e["payload"]["symbol"] == "LLY" and e["payload"]["side"] == "sell":
            del e["payload"]["purpose"]
            e["payload"]["coid"] = f"kb3-trend_momentum-LLY-20261223-{purpose}-1"
        return e
    assert sales(ask(seed("exits", events=named), TAPE)[0])["2026-12-23", "LLY"] == purpose


@needs_pg
def test_without_the_engines_reason_the_old_answer_stays():
    """An older run: plans without targets. A price exit says "sold" as before, the weekly sale its decision's reason."""
    def bare(e):
        if e["type"] == "multi_day_plan":
            e["payload"].pop("targets")
        return e
    assert sales(ask(seed("exits", events=bare), TAPE)[0])["2026-12-18", "AMZN"] is None
    assert sales(ask(seed("trims", events=bare), TAPE)[0])["2026-12-16", "CAT"] == "rank"


@needs_pg
def test_a_run_without_them_gets_the_answers_of_0132_to_the_byte():
    old = "".join(_fn(WAS, fn).replace(f"public.{fn}(", f"public.old_{fn}(", 1) for fn in ("kb_tape", "kb_results_orders", "kb_book_closed")) + "grant execute on all functions in schema public to authenticated;\n"
    calls = [TAPE, ORDERS, CLOSED]
    both = [*calls, *(c.replace("public.kb_", "public.old_kb_") for c in calls)]
    # the weekly sale alone, a fail-safe's sale, a stop of the engine and a "sell everything"
    def weekly(e):
        return None if e["type"] == "multi_day_fill" and e["payload"]["purpose"] == "resize" else e
    out = raw(seed("trims", events=weekly) + old, both)
    assert out[:3] == out[3:] and '"rank"' in out[0] and '"rank"' in out[2]
    for purpose, coid in (("stop", "kb3-trend_momentum-CAT-20261216-stop-1"), ("flatten", "kb3-trend_momentum-CAT-20261216-flatten-1"), ("sell", "kbdm-CAT-1")):
        def other(e, purpose=purpose, coid=coid):
            if (e := weekly(e)) and e["type"] == "multi_day_fill" and e["payload"]["symbol"] == "CAT":
                e["payload"] |= {"purpose": purpose, "coid": coid}
            return e
        out = raw(seed("trims", events=other) + old, both)
        assert out[:3] == out[3:], purpose
    rows = engine_rows((("B", "C"), None, ("C",)), ("ca_rename", "B|2026-08-04", "BN"))
    out = raw(rows_sql(rows) + old, both, run=str(rows["run"][-1]["id"]))
    assert out[:3] == out[3:] and len(out[0]) > 100


@needs_pg
def test_a_price_exit_under_a_new_ticker_is_found_under_the_name_of_that_day():
    b = Book()
    b.fill("buy", "OLD", 10, 100)
    b.fill("buy", "OLD", 10, 100, rule="other")  # it keeps the stock, so the rename is of the closed holding too
    b.day()
    b.event("20:50", "multi_day_plan", {"strategy": "tm", "session": str(b.d), "targets": [["OLD", 10.0, 0, "sell", "stop_loss"]]})
    b.fill("sell", "OLD", 10, 90)
    b.day()
    b.change("OLD", "NEW")
    b.day()
    [tape, orders, closed] = ask(b.sql(), TAPE, ORDERS, CLOSED)
    assert [(o["symbol"], o["reason"]) for o in orders if o["side"] == "sell"] == [("NEW", "stop_loss")]
    assert [x["exit_reason"] for x in tape if x["kind"] == "fill" and x["side"] == "sell"] == ["stop_loss"]
    assert [(c["symbol"], c["reason"]) for c in closed] == [("NEW", "stop_loss")]


@needs_pg
def test_the_answers_the_pages_are_tested_with_are_the_databases_own():
    kit = json.loads(KIT31.read_text())
    for case, moments in MOMENTS.items():
        for name, upto in moments.items():
            got = dict(zip(("plan", "book", "tape", "closed"), ask(seed(case, upto), PLAN, BOOK, TAPE, CLOSED), strict=True))
            assert [x["ts"] for x in got["tape"]] == sorted((x["ts"] for x in got["tape"]), reverse=True)
            assert json.dumps(ties(kit[case]["answers"][name]), sort_keys=True) == json.dumps(ties(neutral(got)), sort_keys=True), (case, name)


def ties(answers: dict) -> dict:
    """Activity's rows of one and the same moment in a fixed order: the tape orders by the time alone, so theirs is the plan's of the day."""
    rows = sorted(answers["tape"], key=lambda x: json.dumps(x, sort_keys=True))
    return {**answers, "tape": sorted(rows, key=lambda x: x["ts"], reverse=True)}


def neutral(x):
    """Without the numbers a database gives out (the run's id)."""
    if isinstance(x, dict):
        return {k: 1 if k == "run_id" and v is not None else neutral(v) for k, v in x.items()}
    return [neutral(v) for v in x] if isinstance(x, list) else x


def test_the_file_knows_every_exit_of_the_engine():
    body = FILE.read_text().split("function kaibot.sold_why(")[1].split("$$;")[0]
    parts, exits = (set(re.findall(r"'(\w+)'", x)) for x in re.findall(r" in \(([^)]*)\)", body)[:2])
    assert parts == {"resize", *PART_SALES} and exits == {*PRICE_EXITS, "weak_market", "rank", "trend", "gap", "universe"}  # and the rules' own


@needs_pg
def test_nobody_but_the_database_calls_the_helper_and_activity_keeps_its_rights():
    fn = "kaibot.sold_why(bigint, text, text, date, text, bigint)"
    assert psql(f"select has_function_privilege(r, '{fn}', 'execute') from unnest(array['anon', 'authenticated']) r;").split() == ["f", "f"]
    assert psql("select has_function_privilege('anon', 'public.kb_tape(bigint, int, timestamptz)', 'execute'), has_function_privilege('authenticated', 'public.kb_tape(bigint, int, timestamptz)', 'execute');") == "f|t"


def _closed_in_one_session(part: str, qty: int, last: dict) -> Book:
    """20 AAA; in the session that closes the holding a part is sold first (booked first), then the rest by `last`."""
    b = Book()
    b.fill("buy", "AAA", 20, 100)
    b.fill("buy", "ZZZ", 5, 10)
    b.day()
    day = str(b.d)
    b.event("20:50", "multi_day_plan", {"strategy": "tm", "session": day, "targets": [["AAA", 20.0, 20 - qty, part, 20 - qty]]})
    if last.get("decided"):  # the part's fill arrives a day late, on the day of the sale
        b.event("21:01", "multi_day_decision", {"strategy": "tm", "session": day, "fill_session": last["decided"], "decides": True, "sell": {"AAA": "rank"}})
        b.day()
        assert str(b.d) == last["decided"]
        b.event("20:50", "multi_day_plan", {"strategy": "tm", "session": str(b.d), "targets": [["AAA", 20.0 - qty, 0, "sell", "rank"]]})
    for n, purpose, at, coid in ((qty, part, "14:00" if last.get("decided") else "20:51", None), (20 - qty, last.get("purpose"), "20:56", last.get("coid"))):
        b.fill("sell", "AAA", n, 110, "tm", at)
        p = b.ev[-1][2]
        p["purpose"], p["coid"] = purpose, coid or p["coid"].replace("-sell-1", f"-{purpose}-1")
        if purpose is None:
            del p["purpose"]
        if purpose == part and last.get("decided"):
            p["ts"] = f"{day}T20:51:00+00:00"
    b.day()
    return b


@needs_pg
@pytest.mark.parametrize(("part", "qty", "last", "want"), [
    ("resize", 5, {"purpose": "flatten"}, "flatten"),
    ("resize", 5, {"purpose": "sell", "decided": "2026-01-07"}, "rank"),
    ("half_profit", 10, {"coid": "kbdm-tm-AAA-20260106-stop.g0"}, "failsafe_stop"),
])
def test_a_part_sold_in_the_closing_session_is_not_why_it_closed(part, qty, last, want):
    [closed] = ask(_closed_in_one_session(part, qty, last).sql(), CLOSED)
    assert [(c["symbol"], c["reason"]) for c in closed] == [("AAA", want)]


@needs_pg
def test_a_weekly_sale_filled_a_day_later_still_says_why():
    """R35-APP-1: the decision names the day the orders were meant for; sent, or filled to the end, a day later, the plan of that day has the reason."""
    for first in (0, 4):  # nothing went out on the day meant; four of the seven were filled then
        b = Book()
        b.fill("buy", "AAA", 7, 100)
        b.fill("buy", "ZZZ", 5, 10)
        b.day()
        meant = str(b.d)
        b.ev.insert(0, ("2026-01-05T21:01:00+00:00", "multi_day_decision", {"strategy": "tm", "session": "2026-01-05", "fill_session": meant, "decides": True, "sell": {"AAA": "rank"}}))
        if first:
            b.event("20:50", "multi_day_plan", {"strategy": "tm", "session": meant, "targets": [["AAA", 7.0, 0, "sell", "rank"]]})
            b.fill("sell", "AAA", first, 110)
        b.day()
        b.event("20:50", "multi_day_plan", {"strategy": "tm", "session": str(b.d), "targets": [["AAA", 7.0 - first, 0, "sell", "rank"]]})
        b.fill("sell", "AAA", 7 - first, 111)
        b.day()
        tape, orders, closed = ask(b.sql(), TAPE, ORDERS, CLOSED)
        assert set(sales(tape).values()) == {"rank"} and {o["reason"] for o in orders if o["side"] == "sell"} == {"rank"}
        assert [(c["symbol"], c["reason"]) for c in closed] == [("AAA", "rank")]


@needs_pg
def test_what_sold_the_rest_of_a_weekly_sale_is_why_it_closed():
    """A closing order filled in part, then "Sell everything" before the close: as before 0133, also when the weekly part says its reason."""
    b = Book()
    b.fill("buy", "AAA", 7, 100)
    b.fill("buy", "ZZZ", 5, 10)
    b.day()
    b.event("20:50", "multi_day_plan", {"strategy": "tm", "session": str(b.d), "targets": [["AAA", 7.0, 0, "sell", "rank"]]})
    b.fill("sell", "AAA", 4, 110)
    b.fill("sell", "AAA", 3, 109, at="20:56")
    b.ev[-1][2]["purpose"] = "flatten"
    b.day()
    tape, closed = ask(b.sql(), TAPE, CLOSED)
    assert sorted(x["exit_reason"] for x in tape if x["side"] == "sell") == ["flatten", "rank"]
    assert [(c["symbol"], c["reason"]) for c in closed] == [("AAA", "flatten")]
