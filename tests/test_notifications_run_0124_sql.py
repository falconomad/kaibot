"""Migration 0124 (audit loop, R8-APP-1, R8-APP-4, R8-APP-8): notifications know which run they are about, a side run that
the evening job ends says so once, and four indexes for a long history. The order day is Wed 30 Dec 2026, as in the audit."""

# ruff: noqa: E501  (the SQL and the expected texts read best whole)
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from test_push_notifications_sql import DEVICE, OWNER, RULE, SEED, needs_pg, owner, psql  # noqa: F401  (the fixture that seeds the owner)

MIG = Path(__file__).resolve().parents[1] / "migrations"
FILE = MIG / "0124_notifications_know_their_run.sql"
DAY = "2026-12-30"
REMIND, AFTER = f"{DAY} 20:40:30+00", f"{DAY} 21:26:00+00"  # 10 minutes before the send window; the close + 26 minutes
SILENT = f"update kaibot.heartbeat set ts = '{DAY} 20:00:00+00' where process = 'engine';"
NEW_RUN = "insert into kaibot.run (amount_usd, status) values (20000, 'running') returning id as r2 \\gset\n"


def ev(ts: str, typ: str, payload: dict, run: str = ":r1") -> str:
    body = json.dumps({"strategy": RULE, **payload}).replace("'", "''")
    return f"insert into kaibot.event (ts, run_id, type, payload, hash) values ('{ts}'::timestamptz, {run}, '{typ}', '{body}'::jsonb, 'h');"


def decided(buys=("NEE",), sells=(), run=":r1", ts="2026-12-30 02:56:12+00") -> str:
    return ev(ts, "multi_day_decision", {"decides": True, "fill_session": DAY, "held": {"PFE": 1, "KO": 1}, "sell": dict.fromkeys(sells, "rank"), "buy_candidates": list(buys)}, run)


def sent(syms, side, run=":r1", ts=f"{DAY} 20:50:12+00") -> str:
    return ev(ts, "multi_day_orders", {"session": DAY, "sent": [{"symbol": s, "side": side, "qty": 2, "state": "accepted", "coid": f"kb1-{RULE}-{s}-20261230-{side}-1"} for s in syms]}, run)


def fill(sym, side, run=":r1", ts=f"{DAY} 20:51:00+00", qty=2) -> str:
    return ev(ts, "multi_day_fill", {"symbol": sym, "side": side, "qty": qty, "px": 10, "coid": f"kb1-{RULE}-{sym}-20261230-{side}-1", "purpose": side}, run)


def status(run: str, st: str) -> str:
    return f"update kaibot.run set status = '{st}' where id = {run};"


def tick(ts: str) -> str:
    return f"select kaibot.notify_tick('{ts}'::timestamptz);"


def told(*steps: str) -> list[dict]:
    sql = "begin;\ndelete from kaibot.notify_delivery; delete from kaibot.notify_message;\n" + SEED + DEVICE + "\n" + "\n".join(steps) + """
      select coalesce(jsonb_agg(jsonb_build_object('key', m.key, 'category', m.category, 'title', m.title, 'body', m.body, 'tag', m.tag,
        'run', case when m.url = '/activity?run=' || :r1 then 1 when m.url like '/activity?run=%' then 2 end, 'url', m.url) order by m.id), '[]')
        from kaibot.notify_message m;
      rollback;"""
    return json.loads(psql(sql).splitlines()[-1])


def of(msgs: list[dict], *cats: str) -> list[str]:
    return [m["title"] for m in msgs if m["category"] in cats]


# ---------------------------------------------------------------- R8-APP-1


@needs_pg
def test_no_reminder_for_a_run_that_ended_or_is_being_sold():
    assert of(told(decided(), tick(REMIND)), "reminder") == ["Orders go out in 10 minutes: up to 1 buy"]
    for st in ("stopped", "ended"):
        assert of(told(decided(), status(":r1", st), tick(REMIND)), "reminder") == [], st
    for kind in ("flatten_and_stop", "new_run"):
        waits = f"insert into kaibot.command (idempotency_key, kind) values ('k8-waits', '{kind}');"
        assert of(told(decided(), waits, tick(REMIND)), "reminder") == [], kind
        done = "update kaibot.command set applied_at = now() where idempotency_key = 'k8-waits';"
        assert len(of(told(decided(), waits, done, tick(REMIND)), "reminder")) == 1, kind


@needs_pg
def test_no_reminder_after_the_runs_own_end_line():
    """R46-WEB-1 (0134): the engine sold everything at the run's end line, but the run's row stays 'running'."""
    ended = lambda ts, run=":r1": ev(ts, "multi_day_book_ended", {"reason": "book drawdown"}, run)  # noqa: E731
    both = decided(sells=("PFE",))
    assert of(told(both, tick(REMIND)), "reminder") == ["Orders go out in 10 minutes: 1 sell, up to 1 buy"]
    assert of(told(both, ended(f"{DAY} 16:16:00+00"), tick(REMIND)), "reminder") == []
    assert of(told(both, SILENT, ended(f"{DAY} 16:16:00+00"), tick(REMIND), tick(AFTER)), "reminder", "order", "summary") == []  # nor "are due", nor "No orders went out"
    # an end before the decision (a run opened again) and the end of another run say nothing about this one
    assert len(of(told(both, ended("2026-12-29 16:16:00+00"), tick(REMIND)), "reminder")) == 1
    assert len(of(told(NEW_RUN, both, ended(f"{DAY} 16:16:00+00", ":r2"), tick(REMIND)), "reminder")) == 1


@needs_pg
def test_a_new_run_of_the_same_day_has_its_own_plan_reminder_and_summary():
    msgs = told(decided(), tick(f"{DAY} 03:00:00+00"),
                *[fill(s, "sell", ts=f"{DAY} 15:01:00+00") for s in ("PFE", "KO")], status(":r1", "ended"), tick(f"{DAY} 15:07:00+00"),
                NEW_RUN, decided(("NVDA", "NEE"), run=":r2", ts=f"{DAY} 15:31:00+00"), tick(REMIND),
                sent(("NVDA", "NEE"), "buy", ":r2"), fill("NVDA", "buy", ":r2"), fill("NEE", "buy", ":r2"), tick(AFTER))
    assert [(m["run"], m["title"]) for m in msgs if m["category"] != "order"] == [
        (1, "Plan for Wed 30 Dec, 21:50 (15:50 ET)"), (1, "Orders done: 2 sold, all filled"),
        (2, "Plan for Wed 30 Dec, 21:50 (15:50 ET)"), (2, "Orders go out in 10 minutes: up to 2 buys"), (2, "Orders done: 2 bought, all filled")]
    first, second = [m["tag"] for m in msgs if m["category"] == "summary"]
    assert first == f"summary-{DAY}" and second.startswith(first + "-")  # beside it, not silently in its place


@needs_pg
def test_a_paused_run_says_paused_never_that_buys_go_out():
    only = [m for m in told(status(":r1", "paused"), decided(), tick(REMIND)) if m["category"] in ("plan", "reminder")]
    assert only[0]["body"] == "Buy up to 1 (NEE). Buying is paused: no buy goes out until you resume."
    assert (only[1]["title"], only[1]["body"]) == ("Buying is paused: no buys today", "Planned for 21:50 (15:50 ET): buy NEE. Nothing is bought unless you resume before then.")
    both = [m for m in told(decided(sells=("PFE",)), status(":r1", "paused"), tick(REMIND)) if m["category"] == "reminder"]
    assert [(m["title"], m["body"]) for m in both] == [("Orders go out in 10 minutes: 1 sell, no buys while buying is paused", "At 21:50 (15:50 ET). Sell PFE. Planned but paused: buy NEE.")]
    sells = [m for m in told(decided((), ("PFE",)), status(":r1", "paused"), tick(REMIND)) if m["category"] == "reminder"]
    assert [m["title"] for m in sells] == ["Orders go out in 10 minutes: 1 sell"]


def beat(code: str | None, ts: str = f"{DAY} 20:40:10+00", **more) -> str:
    """The engine's heartbeat with what holds the buys (engine/core.py `trading_detail`)."""
    detail = json.dumps({"state": "managing", "trading_state": "reducing_only" if code else "active", "entry_block": code, **more})
    return f"update kaibot.heartbeat set ts = '{ts}', detail = '{detail}'::jsonb where process = 'engine';"


@needs_pg
@pytest.mark.parametrize(("code", "why"), [
    ("halted", "A safety stop is in force"), ("daily_stop", "The daily stop is in force"), ("reconcile_difference", "The books and the broker differ"),
    ("data_check", "A check that every buy needs is not passed"), ("lease_unverified", "A check that every buy needs is not passed"), ("account_not_clean", "A check that every buy needs is not passed")])
def test_the_reminder_says_that_buying_is_stopped(code, why):
    """R10: a halt, the daily stop or a difference with the broker: "up to 1 buy" goes out in 10 minutes was not true."""
    say = lambda *s: [(m["title"], m["body"]) for m in told(*s, tick(REMIND)) if m["category"] == "reminder"]  # noqa: E731
    # ("no buys" since 0127, R16-ENGINE-1: two stocks are held, and their sizes may still be adjusted; before: "no orders go out")
    assert say(decided(), beat(code)) == [("Buying is stopped: no buys as it stands", f"Planned for 21:50 (15:50 ET): buy NEE. {why}. Nothing is bought unless that ends before then.")]
    assert say(decided(sells=("PFE",)), beat(code)) == [("Orders go out in 10 minutes: 1 sell, no buys while buying is stopped", f"At 21:50 (15:50 ET). Sell PFE. Planned but held back: buy NEE. {why}.")]
    assert [t for t, _ in say(decided((), ("PFE",)), beat(code))] == ["Orders go out in 10 minutes: 1 sell"]  # nothing to buy
    assert [t for t, _ in say(decided(), status(":r1", "paused"), beat(code))] == ["Buying is paused: no buys today"]


@needs_pg
def test_the_reminder_goes_by_what_is_known_now():
    say = lambda *s: of(told(decided(), *s, tick(REMIND)), "reminder")  # noqa: E731
    goes = ["Orders go out in 10 minutes: up to 1 buy"]
    assert say(beat(None)) == goes
    assert say(beat("daily_stop", ts=f"{DAY} 20:30:00+00")) == ["Orders are due in 10 minutes and kaibo is not running"]  # ten minutes old: the stop is not known now, and kaibo is down (0133)
    assert say(beat("paused")) == goes  # resumed since: the run's own row says it runs
    assert say(beat("market_filter_off")) == goes  # it held an earlier send's buys


@needs_pg
def test_a_buy_held_back_by_a_pause_says_so():
    held = ev(f"{DAY} 20:50:12+00", "multi_day_orders", {"session": DAY, "sent": [], "skipped": [["NEE", "entries blocked: no running run"]]})
    for st, why in (("paused", "buying was paused"), ("ended", "the run had ended")):
        msgs = told(decided(), status(":r1", st), held, tick(AFTER))
        assert [(m["title"], m["body"]) for m in msgs if m["category"] == "order"] == [("Buy of NEE not sent", f"Held back before sending: {why}.")]


@needs_pg
@pytest.mark.parametrize("why", ["entries blocked: no running run", "entries blocked: the run is paused", "entries blocked: halted: engine_errors", "entries blocked: daily stop"])
def test_a_day_of_the_carry_on_which_nothing_goes_out_is_silent(why):
    """R10-APP-2: with an event for each session a paused week would say "not sent" and "none filled" every evening."""
    def day(d: str, **p) -> str:
        return ev(f"{d} 20:50:12+00", "multi_day_orders", {"session": d, "sent": [], **p})

    held = {"skipped": [["NEE", why]]}
    msgs = told(status(":r1", "paused"), decided(), day(DAY, **held), tick(AFTER), day("2026-12-31", **held), tick("2026-12-31 21:30:00+00"), day("2027-01-04", **held), tick("2027-01-04 21:30:00+00"))
    assert of(msgs, "order", "summary") == ["Buy of NEE not sent", "Orders done: none filled"]  # of its own day, once
    # resumed inside a later window: what goes out then is said, and what is held back beside it
    out = {"sent": [{"symbol": "NEE", "side": "buy", "qty": 2, "state": "accepted", "coid": f"kb1-{RULE}-NEE-20261231-carry-1"}], "skipped": [["XOM", "entries blocked: daily stop"]]}
    late = told(day("2026-12-31", **held), day("2026-12-31", **out),
                ev("2026-12-31 20:55:00+00", "multi_day_fill", {"symbol": "NEE", "side": "buy", "qty": 2, "px": 10, "coid": f"kb1-{RULE}-NEE-20261231-carry-1", "purpose": "carry"}), tick("2026-12-31 21:30:00+00"))
    assert of(late, "order", "summary") == ["Bought 2 NEE at $10.00", "Buy of XOM not sent", "Orders done: 1 bought, 1 not filled"]
    # another reason than a block of all buys is still said (it is about that stock)
    own = told(day("2026-12-31", withheld=[["NEE", "withheld: the stock is halted"]]), tick("2026-12-31 21:30:00+00"))
    assert of(own, "order") == ["Buy of NEE not sent"]


@needs_pg
@pytest.mark.parametrize(("case", "want"), [
    ("daily stop after a pause", ["Buy of NEE not sent", "Buy of XOM not sent", "Orders done: none filled"] * 2),
    ("engine off on the plan's day", ["Buy of NEE not sent", "Buy of XOM not sent", "Orders done: none filled"]),
    ("a reason about each stock", ["Buy of NEE not sent", "Buy of XOM not sent", "Orders done: none filled"] * 2),
    ("sent and expired", ["Buy of 5 NEE not filled", "Bought 5 XOM at $92.31", "Orders done: 1 bought, 1 not filled", "Buy of NEE not sent", "Orders done: none filled"])])
def test_a_later_day_says_what_no_earlier_day_has_said(case, want):
    """R11: only the same reason again is silent. The events are the engine's own (SimBroker): XOM and NEE to buy on Wed 16 Dec, and
    Thursday's carry: the daily stop after a resumed pause; the engine off on Wednesday and paused on Thursday; the daily-data check of
    each stock after a resumed pause; NEE sent on Wednesday, expired at the close, and a pause on Thursday."""
    wed, thu, fri = "2026-12-16", "2026-12-17", "2026-12-18"
    off = "entries blocked: no running run"
    no = lambda xom, nee: [[s, w] for s, w in (("XOM", xom), ("NEE", nee)) if w]  # noqa: E731

    def orders(d, skipped, sent=()):
        return ev(f"{d} 20:50:07+00", "multi_day_orders", {"session": d, "sent": list(sent), "skipped": skipped, "deferred": [], "canceled": [], "retry": bool(skipped)})

    def bar(s):
        return f"entries blocked: data check daily_bar_stale {s}: no daily bars in the store"

    dec = ev("2026-12-15 21:00:07+00", "multi_day_decision", {"session": "2026-12-15", "decides": True, "fill_session": wed, "buy": ["XOM", "NEE"], "sell": {}, "buy_candidates": ["XOM", "NEE"],
                                                            "held": {"NVDA": 3.0, "GOOGL": 2.0, "CAT": 1.0, "KO": 6.0, "V": 2.0, "AMZN": 2.0}})
    paused, resumed = status(":r1", "paused"), status(":r1", "running")
    out = [{"coid": f"kb3-{RULE}-{s}-20261216-buy-1", "symbol": s, "side": "buy", "qty": 5.0, "state": "accepted", "reason": None} for s in ("XOM", "NEE")]
    got_xom = ev(f"{wed} 20:51:07+00", "multi_day_fill", {"symbol": "XOM", "side": "buy", "qty": 5.0, "px": 92.31208797649192, "coid": f"kb3-{RULE}-XOM-20261216-buy-1", "ts": f"{wed}T20:50:00+00:00", "purpose": "buy"})
    expired = ev(f"{wed} 21:00:07+00", "multi_day_unfilled", {"symbol": "NEE", "side": "buy", "qty": 5.0, "filled": 0.0, "left": 5.0, "coid": f"kb3-{RULE}-NEE-20261216-buy-1", "session": wed, "status": "expired", "purpose": "buy"})
    first, second, after = {
        "daily stop after a pause": (paused + orders(wed, no(off, off)), resumed + orders(thu, no("entries blocked: daily stop", "entries blocked: daily stop")), "the daily stop had stopped buying"),
        "engine off on the plan's day": ("", paused + orders(thu, no(off, off)), "buying was paused"),
        "a reason about each stock": (paused + orders(wed, no(off, off)), resumed + orders(thu, no(bar("XOM"), bar("NEE"))), "data check daily_bar_stale NEE: no daily bars in the store"),
        "sent and expired": (orders(wed, [], out) + got_xom + expired, paused + orders(thu, no("", off)), "buying was paused")}[case]
    again = second.replace(thu, fri)
    msgs = told(dec, first, tick(f"{wed} 21:30:00+00"), second, tick(f"{thu} 21:30:00+00"), again, tick(f"{fri} 21:30:00+00"))
    assert of(msgs, "order", "summary") == want  # and Friday, with the same reason, says nothing
    assert [m["body"] for m in msgs if m["title"] == "Buy of NEE not sent"][-1] == f"Held back before sending: {after}."


@needs_pg
def test_orders_are_due_is_said_only_for_a_run_whose_orders_go_out():
    due = "Orders are due and kaibo is not running"
    at = tick(f"{DAY} 20:52:00+00")
    assert due in of(told(SILENT, decided(), at), "safety")
    for st in ("ended", "paused"):
        assert of(told(SILENT, decided(), status(":r1", st), at), "safety") == ["kaibo is not running"], st
    assert due in of(told(SILENT, decided(sells=("PFE",)), status(":r1", "paused"), at), "safety")  # a sale is due


# ---------------------------------------------------------------- the update itself


def before() -> str:
    """The functions of the day before the update, over the same tables."""
    out = []
    for f, name in (("0074_push_notifications", "notify_due"), ("0074_push_notifications", "notify_order_text"), ("0112_owner_alarms_push", "notify_handle")):
        s = (MIG / f"{f}.sql").read_text()
        i = s.index(f"create or replace function kaibot.{name}(")
        out.append(s[i:s.index("\nend $$;", i) + 8])
    return "\n".join(out)


def update() -> str:
    return re.sub(r"^(begin|commit);$", "", FILE.read_text(), flags=re.M)


@needs_pg
def test_installed_in_the_middle_of_a_send_nothing_is_said_twice_and_late_fills_find_their_order():
    s = [before(), decided(("NEE", "KO"), ("PFE",)), tick(REMIND), sent(("NEE", "KO"), "buy"), sent(("PFE",), "sell"),
         fill("PFE", "sell"), fill("NEE", "buy", qty=1), tick(f"{DAY} 20:52:00+00")]
    rest = [fill("NEE", "buy", qty=1), fill("KO", "buy"), tick(f"{DAY} 20:53:00+00"), tick(AFTER)]
    now, then = told(*s, update(), *rest), told(*s, *rest)
    strip = lambda ms: [(m["category"], m["title"], m["body"]) for m in ms]  # noqa: E731
    assert strip(now) == strip(then) and len(then) == 6  # plan, reminder, three orders, one summary
    # after it: the same decision told again, and quiet minutes, say nothing new
    again = told(*s, *rest, update(), decided(("NEE", "KO"), ("PFE",)), tick(REMIND), tick(AFTER), tick("2026-12-31 15:00:00+00"))
    assert strip(again) == strip(then)
    # a fill that comes after the last word is the order's update, under the row it had
    late = told(*s, *rest[1:], update(), fill("NEE", "buy", qty=1, ts="2026-12-31 13:00:00+00"), tick("2026-12-31 13:01:00+00"))
    assert of(late, "order")[-1] == "Update: Bought 2 NEE at $10.00"


@needs_pg
@pytest.mark.parametrize("at", range(6))
def test_installed_in_a_send_without_a_decision_every_order_keeps_one_row(at):
    """R9: a sale still due and a carried buy go out without a decision of the evening before; their run is the event's."""
    held = ev(f"{DAY} 20:50:12+00", "multi_day_orders", {"session": DAY, "sent": [], "skipped": [["XOM", "entries blocked: daily stop"]], "withheld": [["CVX", "withheld: the stock is halted"]]})
    gone = ev(f"{DAY} 21:01:00+00", "multi_day_unfilled", {"symbol": "MRK", "side": "buy", "qty": 2, "status": "expired", "session": DAY, "coid": "c-mrk"})
    s = [sent(("PFE",), "sell") + sent(("NEE", "KO"), "buy") + held, tick(f"{DAY} 20:50:30+00"), fill("PFE", "sell") + fill("NEE", "buy", qty=1), tick(f"{DAY} 20:52:00+00"),
         gone + tick(f"{DAY} 21:01:30+00"), fill("NEE", "buy", qty=1) + fill("KO", "buy") + tick(f"{DAY} 21:02:00+00"), tick(AFTER)]
    msgs = told(before(), *s[:at], update(), *s[at:])
    last = {m["tag"]: (m["title"].removeprefix("Update: "), m["body"]) for m in msgs if m["category"] == "order"}
    assert sorted(t for t, _ in last.values()) == ["Bought 2 KO at $10.00", "Bought 2 NEE at $10.00", "Buy of 2 MRK not filled", "Buy of CVX not sent", "Buy of XOM not sent", "Sold 2 PFE at $10.00"]
    assert sum(m["category"] == "summary" and m["title"] == "Orders done: none filled" for m in msgs) == 0
    if at == 0:  # the file first: one summary, once every order has its last word
        assert of(msgs, "summary") == ["Orders done: 1 sold, 2 bought, 3 not filled"]
        assert last[f"order-{DAY}-XOM-buy"][1] == "Held back before sending: the daily stop had stopped buying."
        assert last[f"order-{DAY}-CVX-buy"][1] == "Held back before sending: the stock is halted."


@needs_pg
def test_a_fill_read_before_its_order_is_not_the_last_word():
    """R9: such a row has no ordered shares yet, and null is not "all of it is filled"."""
    early = [decided(), fill("NEE", "buy", ts=f"{DAY} 20:50:10+00", qty=1), tick(f"{DAY} 20:50:30+00")]
    assert of(told(*early), "order", "summary") == []
    msgs = told(*early, sent(("NEE",), "buy"), tick(f"{DAY} 20:51:00+00"), fill("NEE", "buy", qty=1), tick(f"{DAY} 20:52:00+00"), tick(AFTER))
    assert of(msgs, "order", "summary") == ["Bought 2 NEE at $10.00", "Orders done: 1 bought, all filled"]
    assert of(told(*early, tick(f"{DAY} 20:56:00+00")), "order", "summary") == ["Bought 1 NEE at $10.00", "Orders done: 1 bought, all filled"]  # no order's event came


@needs_pg
@pytest.mark.parametrize(("why", "st", "words"), [
    ("entries blocked: the run is paused", "paused", "buying was paused"), ("entries blocked: no running run", "paused", "buying was paused"),
    ("entries blocked: no running run", "ended", "the run had ended"), ("entries blocked: daily stop", "running", "the daily stop had stopped buying"),
    ("entries blocked: halted: engine_errors", "running", "a safety stop had stopped buying (engine errors)"),
    ("entries blocked: account not clean", "running", "account not clean"), ("withheld: the stock is halted", "running", "the stock is halted"),
    ("cash budget: no room for one share", "running", "cash budget: no room for one share")])
def test_the_engines_reasons_in_plain_words(why, st, words):
    assert psql(f"select kaibot.notify_held_words('{why}', '{st}');") == words


@needs_pg
def test_after_the_update_a_new_run_of_that_day_still_gets_its_own_words():
    msgs = told(before(), decided(), tick(REMIND), *[fill(s, "sell", ts=f"{DAY} 15:01:00+00") for s in ("PFE", "KO")], tick(f"{DAY} 15:07:00+00"),
                status(":r1", "ended"), update(), NEW_RUN, decided(("NVDA",), run=":r2"), tick(f"{DAY} 20:41:00+00"), sent(("NVDA",), "buy", ":r2"), fill("NVDA", "buy", ":r2"), tick(AFTER))
    assert of([m for m in msgs if m["run"] == 2], "plan", "reminder", "summary") == ["Plan for Wed 30 Dec, 21:50 (15:50 ET)", "Orders go out in 9 minutes: up to 1 buy", "Orders done: 1 bought, all filled"]
    assert of(msgs, "summary") == ["Orders done: 2 sold, all filled", "Orders done: 1 bought, all filled"]


@needs_pg
def test_an_event_without_a_run_works_as_before():
    (plan,) = told(decided(run="null"), tick(f"{DAY} 03:00:00+00"))
    assert (plan["key"], plan["url"]) == (f"plan:{RULE}:{DAY}", "/activity")


def test_nothing_is_dropped_or_deleted_in_the_file():
    code = "\n".join(ln for ln in FILE.read_text().splitlines() if not ln.lstrip().startswith("--")).lower()
    assert not re.search(r"\b(drop|truncate|delete from)\b", code)


# ---------------------------------------------------------------- R8-APP-4


def side(end_reason: str | None = "run_end", st: str = "ended", quiet: str = "") -> str:
    done = "null" if st == "active" else f"'{DAY} 22:30:00+00'"
    why = f"'{end_reason}'" if end_reason else "null"
    return f"""{quiet}
      set local session_replication_role = replica;
      insert into kaibot.run_profile (id, owner, kind, name, created_at) overriding system value values (9001, '{OWNER}', 'custom', 'Wild one', '2026-12-01');
      insert into kaibot.side_run (id, owner, profile_id, started_version, amount_usd, idem, created_at, status, end_reason, finished_at, last_session)
        overriding system value values (9001, '{OWNER}', 9001, 1, 10000, 'side-ended-x', '2026-12-02', '{st}', {why}, {done}, '{DAY}');
      insert into kaibot.side_run_day (side_run_id, session, profile_version, start_equity, close_equity, cash, exposure, costs, positions, recorded_at)
        values (9001, '2026-12-29', 1, 10000, 10500, 0, 1, 0, '[]', '{DAY} 00:00+00'), (9001, '{DAY}', 1, 10500, 7875, 7875, 0, 0, '[]', '{DAY} 22:30+00');
      set local session_replication_role = origin;"""


@needs_pg
def test_a_side_run_that_reached_its_end_line_says_so_once():
    ticks = [tick(f"{DAY} 22:31:00+00"), tick(f"{DAY} 22:32:00+00"), tick("2026-12-31 21:00:00+00"), tick("2027-01-02 21:00:00+00")]
    (m,) = told(side(), *ticks)
    assert (m["category"], m["title"], m["url"]) == ("summary", "Side run “Wild one” ended at its end line", "/side/9001")
    assert m["body"] == "On Wed 30 Dec at $7,875.00, 25.0% below its peak. It plays no more evenings. It was simulated: nothing was sold at the broker."
    for reason, st in ((None, "active"), ("stopped by you", "stopped"), ("made the main run", "promoted")):  # the owner did those
        assert told(side(reason, st), *ticks) == [], st


@needs_pg
def test_it_waits_for_the_end_of_the_quiet_hours():
    quiet = "update kaibot.notify_device set quiet_from = '22:00', quiet_until = '07:00', tz = 'Europe/Berlin';"
    out = psql("begin;\n" + SEED + DEVICE + side(quiet=quiet) + tick(f"{DAY} 22:31:00+00") + "\nselect d.not_before at time zone 'UTC' from kaibot.notify_delivery d;\nrollback;")
    assert out.splitlines()[-1] == "2026-12-31 06:00:00"


# ---------------------------------------------------------------- R8-APP-8, rights


@needs_pg
def test_the_four_indexes_are_there():
    got = psql("select string_agg(indexname, ',' order by indexname) from pg_indexes where schemaname = 'kaibot' and indexname in ('event_run_type', 'event_run_symbol', 'ledger_position_run_symbol', 'ledger_day_run_ts');")
    assert got == "event_run_symbol,event_run_type,ledger_day_run_ts,ledger_position_run_symbol"


@needs_pg
@pytest.mark.parametrize("fn", ["notify_run_key(text, bigint)", "notify_run_url(text, bigint)", "notify_run_state(bigint)", "notify_said(text, text, date, bigint)",
                                "notify_held_words(text, text)", "notify_buying_stopped(timestamptz)", "plan_held(bigint, date, text)", "notify_handle(bigint, timestamptz)", "notify_due(timestamptz)"])
def test_nobody_but_the_notifier_calls_it(fn):
    for role in ("anon", "authenticated"):
        assert psql(f"select has_function_privilege('{role}', 'kaibot.{fn}', 'execute');") == "f", role




# ---------------------------------------------------------------- R8-APP-3


@needs_pg
def test_an_order_that_was_not_sent_says_why():
    from test_tape_multiday_fills_sql import _ev, tape

    def e(when, typ, **p):
        return _ev(when, {"strategy": RULE, **p}, typ=typ)

    dec = e("2026-12-30 02:56:12+00", "multi_day_decision", session="2026-12-29", decides=True, fill_session=DAY, sell={}, buy_candidates=["NEE", "KO", "PFE", "XOM"])
    plan = e(f"{DAY} 14:00:00+00", "multi_day_plan", session=DAY, decided="2026-12-29", targets=[[s, 0, 6, "buy", "rank"] for s in ("NEE", "KO", "PFE", "XOM")])
    orders = e(f"{DAY} 20:50:12+00", "multi_day_orders", session=DAY, sent=[{"symbol": "PFE", "side": "buy", "qty": 6, "state": "accepted", "coid": "c1"}],
               skipped=[["NEE", "no running run"], ["PFE", "earlier"]], withheld=[["KO", "sector cap"]])
    for events, want in (([dec, plan, orders], {"NEE": "no running run", "KO": "sector cap", "PFE": None, "XOM": None}),
                         ([dec, plan], {"NEE": None, "KO": None, "PFE": None, "XOM": None}),
                         ([dec, plan, e(f"{DAY} 20:50:12+00", "multi_day_orders", session=DAY, skipped="x", sent=[])], dict.fromkeys(("NEE", "KO", "PFE", "XOM")))):
        [got] = tape(events, ["public.kb_multiday_plan(:r1)"])
        assert {o["symbol"]: o["held"] for o in got["rules"][0]["orders"]} == want
        assert {o["symbol"]: o["state"] for o in got["rules"][0]["orders"]}["NEE"] == "planned"
    # R9-APP-1: "no running run" is what engines up to 25 Dec 2026 say of a pause too. Of a run that ended later it was a pause; of one that ended that day nobody can tell
    old = e(f"{DAY} 20:50:12+00", "multi_day_orders", session=DAY, sent=[], skipped=[["NEE", "entries blocked: no running run"], ["KO", "entries blocked: the run is paused"]])
    for end, want in (("2026-12-31", "entries blocked: no running run"), (DAY, "the run was paused or had ended")):
        [got] = tape([dec, plan, old + f"; update kaibot.run set status = 'ended', ended_on = '{end}' where id = :r1"], ["public.kb_multiday_plan(:r1)"])
        held = {o["symbol"]: o["held"] for o in got["rules"][0]["orders"]}
        assert (held["NEE"], held["KO"]) == (want, "entries blocked: the run is paused")


@needs_pg
def test_an_order_filled_in_part_says_how_many_shares():
    """R11-APP-1, with the engine's own events (SimBroker): XOM filled 2 of 5 and the sale of GOOGL 1 of 2 at the close of Wed 16 Dec, the rest on Thursday."""
    from test_tape_multiday_fills_sql import _ev, tape

    def e(when, typ, **p):
        return _ev(when, {"strategy": RULE, **p}, typ=typ)

    def fill_(sym, sd, qty, d, n):
        return e(f"{d} 20:51:07+00", "multi_day_fill", symbol=sym, side=sd, qty=qty, px=90.0, coid=f"kb3-{RULE}-{sym}-{d.replace('-', '')}-{n}-1", ts=f"{d}T20:50:00+00:00", purpose=n)

    wed, thu = "2026-12-16", "2026-12-17"
    dec = e("2026-12-15 21:00:07+00", "multi_day_decision", session="2026-12-15", decides=True, fill_session=wed, sell={"GOOGL": "rank"}, buy_candidates=["XOM", "NEE"])
    plan = e(f"{wed} 20:50:07+00", "multi_day_plan", session=wed, decided="2026-12-15", targets=[["GOOGL", 2.0, 0, "sell", "rank"], ["XOM", 0.0, 5, "buy", 5.0], ["NEE", 0.0, 5, "buy", 5.0], ["KO", 0.0, 5, "buy", 5.0]])
    sent_ = e(f"{wed} 20:50:07+00", "multi_day_orders", session=wed, sent=[{"coid": f"c-{s}", "symbol": s, "side": sd, "qty": q, "state": "accepted", "reason": None} for s, sd, q in (("GOOGL", "sell", 2.0), ("XOM", "buy", 5.0), ("NEE", "buy", 5.0), ("KO", "buy", 5.0))], skipped=[])
    first = [dec, plan, sent_, fill_("GOOGL", "sell", 1.0, wed, "sell"), fill_("XOM", "buy", 2.0, wed, "buy"), fill_("NEE", "buy", 3.0, wed, "buy"), fill_("NEE", "buy", 2.0, wed, "buy")]
    want = {"GOOGL": ("filled", 1), "XOM": ("filled", 2), "NEE": ("filled", 5), "KO": ("working", None)}
    for events in (first, [*first, fill_("GOOGL", "sell", 1.0, thu, "sell"), fill_("XOM", "buy", 3.0, thu, "carry")]):  # Thursday's are not that day's
        [got] = tape(events, ["public.kb_multiday_plan(:r1)"])
        assert {o["symbol"]: (o["state"], o["filled_qty"]) for o in got["rules"][0]["orders"]} == want


@needs_pg
def test_the_latest_try_of_the_plans_buys():
    """R10-APP-1: `last`, with the engine's own events of a week in which buys were carried (SimBroker, paused on the plan's day; the pages'
    test reads the answers for the whole week: apps/web/src/lib/carried.week.fixture.json)."""
    from test_tape_multiday_fills_sql import _ev, tape

    def e(when, typ, **p):
        return _ev(when, {"strategy": RULE, **p}, typ=typ)

    def out(sym, day, qty):
        return {"coid": f"kb3-{RULE}-{sym}-{day}-carry-1", "symbol": sym, "side": "buy", "qty": qty, "state": "accepted", "reason": None}

    def got(*events) -> dict:
        [r] = tape([dec, plan, *events], ["public.kb_multiday_plan(:r1)"])
        return r["rules"][0]["last"]

    no = [["XOM", "entries blocked: no running run"], ["NEE", "entries blocked: no running run"]]
    dec = e("2026-12-15 21:00:07+00", "multi_day_decision", session="2026-12-15", decides=True, fill_session="2026-12-16", sell={"CAT": "rank"}, buy_candidates=["XOM", "NEE"])
    plan = e("2026-12-16 20:50:07+00", "multi_day_plan", session="2026-12-16", decided="2026-12-15", targets=[["CAT", 1, 0, "sell", "rank"], ["XOM", 0, 5, "buy", 5], ["NEE", 0, 5, "buy", 5]])
    cat = {"coid": f"kb3-{RULE}-CAT-20261216-sell-1", "symbol": "CAT", "side": "sell", "qty": 1, "state": "accepted", "reason": None}
    wed = [e("2026-12-16 20:50:07+00", "multi_day_orders", session="2026-12-16", sent=[cat], skipped=no), e("2026-12-16 20:51:07+00", "multi_day_orders", session="2026-12-16", sent=[], skipped=no)]
    assert got() == {"session": None, "sent": {}, "held": {}, "bought": {}}
    held = {"session": "2026-12-16", "sent": {}, "held": dict(no), "bought": {}}
    assert got(*wed) == held  # a sale is not a buy
    assert got(*wed, e("2026-12-17 20:50:07+00", "multi_day_carry", session="2026-12-17", of="2026-12-16", carried=[["XOM", 5, 0], ["NEE", 5, 0]], skipped={}, risk_off=False)) == held  # the engine says the same: no event
    thu = [e("2026-12-17 20:50:07+00", "multi_day_orders", session="2026-12-17", sent=[out("XOM", "20261217", 5)], skipped=[["NEE", "unconfirmed order"]]),
           e("2026-12-17 20:51:07+00", "multi_day_orders", session="2026-12-17", sent=[out("NEE", "20261217", 5)], skipped=[]),
           *[e("2026-12-17 20:52:07+00", "multi_day_fill", symbol=s, side="buy", qty=q, px=90, coid=f"kb3-{RULE}-{s}-20261217-carry-1", purpose="carry") for s, q in (("XOM", 5), ("NEE", 3))]]
    assert got(*wed, *thu) == {"session": "2026-12-17", "sent": {"XOM": "accepted", "NEE": "accepted"}, "held": {}, "bought": {"XOM": 5, "NEE": 3}}
    fri = e("2026-12-18 20:50:07+00", "multi_day_orders", session="2026-12-18", sent=[], skipped=[["NEE", "entries blocked: halted: engine_errors"]])
    assert got(*wed, *thu, fri) == {"session": "2026-12-18", "sent": {}, "held": {"NEE": "entries blocked: halted: engine_errors"}, "bought": {"XOM": 5, "NEE": 3}}


@needs_pg
def test_the_plan_is_still_only_the_owners():
    assert psql("select has_function_privilege('anon', 'public.kb_multiday_plan(bigint)', 'execute'), has_function_privilege('authenticated', 'public.kb_multiday_plan(bigint)', 'execute');") == "f|t"


# ---------------------------------------------------------------- R37: a reminder while kaibo is down, and a plan taken late


@needs_pg
def test_the_reminder_says_that_kaibo_is_not_running():
    def say(*steps, buys=("COST",), sells=("PFE",)):
        return [(m["title"], m["body"]) for m in told(decided(buys, sells), *steps, tick(REMIND)) if m["category"] == "reminder"]

    down, fresh = beat(None, ts=f"{DAY} 12:00:00+00"), beat(None)
    [(title, body)] = say(down)
    assert title == "Orders are due in 10 minutes and kaibo is not running"
    assert body.startswith("At 21:50 (15:50 ET). Sell PFE; buy COST") and body.endswith(" Nothing goes out until kaibo is back.")
    [(up, was)] = say(fresh)
    assert up == "Orders go out in 10 minutes: 1 sell, up to 1 buy" and was == body.removesuffix(" Nothing goes out until kaibo is back.")
    assert [t for t, _ in say(down, "update kaibot.run set status = 'paused' where id = :r1;", sells=())] == ["Buying is paused: no buys today"]  # true either way
    # stopped as planned: nothing goes out either
    [(title, body)] = say(down, f"insert into kaibot.planned_stop (ts, until) values ('{DAY} 12:00:30+00', '{DAY} 23:00:00+00');")
    assert title == "Orders are due in 10 minutes and kaibo is stopped" and body.endswith(" Nothing goes out until kaibo is back.")


@needs_pg
@pytest.mark.parametrize(("taken", "title"), [
    ("2026-12-30 02:56:12+00", "Plan for Wed 30 Dec, 21:50 (15:50 ET)"), ("2026-12-30 20:56:00+00", "Plan for Wed 30 Dec, 21:50 (15:50 ET)"),
    ("2026-12-30 20:58:00+00", "Late plan of Wed 30 Dec, for Thu 31 Dec, 21:50 (15:50 ET)"), ("2026-12-31 15:01:00+00", "Late plan of Wed 30 Dec, for Thu 31 Dec, 21:50 (15:50 ET)"),
    ("2026-12-31 21:10:00+00", "Late plan of Wed 30 Dec, for Mon 4 Jan, 21:50 (15:50 ET)"), ("2027-01-04 15:00:00+00", "Late plan of Wed 30 Dec, for Mon 4 Jan, 21:50 (15:50 ET)")])
def test_a_plan_taken_after_its_window_names_the_day_its_orders_go_out_and_still_arrives(taken, title):
    msgs = told(beat(None, ts=taken), decided(("COST",), ("PFE",), ts=taken), tick(taken),
                f"insert into kaibot.notify_message (key, category, title, body, url, tag) select 'left', 'test', extract(epoch from (expires_at - '{taken}')) / 3600, '', '/', '' from kaibot.notify_message where category = 'plan';")
    assert [m["title"] for m in msgs if m["category"] == "plan"] == [title]
    hours = float(next(m["title"] for m in msgs if m["key"] == "left"))
    assert hours >= 24
