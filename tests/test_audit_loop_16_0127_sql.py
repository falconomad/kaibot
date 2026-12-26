"""Migration 0127 (audit loop, round 16): what the owner is told, and how often. R16-APP-3 (an unreadable broker is said once,
not every 15 minutes), R16-APP-4 (the daily stop and the pause after three of them are said), R16-ENGINE-1 (the plan names
the sales of the rule's own lines and never says "No orders" before them), R16-ENGINE-2 (buys only for the places the run's
own rule has), the "orders at most" limit, and "No planned orders went out" beside an emergency stop.

The events, halt rows and heartbeats are the engine's own: written by the real engine with SimBroker, by the engine of this
branch's partner ("fix") and by main's ("main"), and kept in apps/web/src/testkit.auditloop16.rows.json (the pages' tests
read the same file). Where a row is made by hand the test says so."""

# ruff: noqa: E501  (the SQL and the expected texts read best whole)
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from test_audit_loop_15_0126_sql import plan, said
from test_notifications_run_0124_sql import AFTER, DAY, NEW_RUN, REMIND, beat, decided, ev, fill, tick, told
from test_push_notifications_sql import OWNER, SEED, needs_pg, owner, psql  # noqa: F401  (the fixture that seeds the owner)

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "migrations" / "0127_what_the_owner_is_told.sql"
ROWS = json.loads((ROOT / "apps/web/src/testkit.auditloop16.rows.json").read_text())
ENGINES = ("fix", "main")
UNREAD = ("The broker could not be read: new buys wait", "kaibo could not compare its books with the broker. It tries again every 15 minutes while it runs. Sales still go out.")
DIFFER = ("Books differ from the broker: new buys stopped", "entries blocked until the book matches the broker or the owner accepts the difference")
DAILY = ("Daily stop reached: no new buys today", "The pot fell to its limit for one day. The stop itself sells nothing.")
THREE = ("kaibo paused buying after three daily stops", "No new buys until you resume. Sales still go out.")
# a Custom rule of four stocks (the rule the rows of gp-full and gp-exit were made with)
FOUR = f"""insert into kaibot.run_profile (owner, kind, name) values ('{OWNER}', 'custom', 'four stocks') returning id as p1 \\gset
insert into kaibot.run_profile_version (profile_id, version, settings, idem, created_at) values (:p1, 1, '{{"level": "balanced", "max_names": 4, "stop_loss_pct": 5}}'::jsonb, 'four-1', '2026-12-01');
update kaibot.run set profile_id = :p1, profile_version = 1 where id = :r1;"""


def sql(ts: str, typ: str, payload: dict) -> str:
    body = json.dumps(payload).replace("'", "''")
    return f"insert into kaibot.event (ts, run_id, type, payload, hash) values ('{ts}'::timestamptz, :r1, '{typ}', '{body}'::jsonb, 'h');"


def events(case: str, engine: str, *types: str) -> list[dict]:
    return [e for e in ROWS[case][engine]["events"] if not types or e["type"] in types]


def put(case: str, engine: str, *types: str) -> list[str]:
    return [sql(e["ts"], e["type"], e["payload"]) for e in events(case, engine, *types)]


def halts(case: str, engine: str) -> list[dict]:
    return sorted(ROWS[case][engine]["halts"], key=lambda h: h["ts"])


def halt(h: dict) -> str:
    return f"insert into kaibot.halt (run_id, ts, kind, reason, session) values (:r1, '{h['ts']}'::timestamptz, '{h['kind']}', '{h['reason']}', '{h['session']}');"


def after(ts: str, secs: int = 40) -> str:
    return f"select kaibot.notify_tick('{ts}'::timestamptz + interval '{secs} seconds');"


def each(rows: list[dict]) -> list[str]:
    """Each event as the engine wrote it, and the notifier's minute after it."""
    return [s for e in rows for s in (sql(e["ts"], e["type"], e["payload"]), after(e["ts"]))]


def text(m: dict) -> tuple[str, str, str]:
    return m["category"], m["title"], m["body"]


def before_0127() -> str:
    """The four functions 0127 replaces, as 0124 and 0126 left them: the database of today."""
    def fn(nr: str, name: str, end: str) -> str:
        s = next((ROOT / "migrations").glob(f"{nr}_*.sql")).read_text()
        a = s.index(f"create or replace function {name}(")
        return s[a:s.index(end, a) + len(end)]
    return "\n".join([fn("0124", "kaibot.notify_handle", "\nend $$;"), fn("0126", "kaibot.notify_due", "\nend $$;"),
                      fn("0126", "kaibot.plan_left_out", "\n$$;"), fn("0126", "public.kb_multiday_plan", "\nend $$;")])


def apply_0127() -> str:
    """The file as it is applied, inside the test's own transaction."""
    return re.sub(r"(?m)^(begin|commit);$", "", FILE.read_text())


# ---------------------------------------------------------------- R16-APP-3


@needs_pg
@pytest.mark.parametrize("engine", ENGINES)
def test_a_broker_that_cannot_be_read_is_said_once_not_every_15_minutes(engine):
    blocked = events("since-unall", engine, "reconcile_blocked")
    assert len(blocked) >= 12 and {e["payload"]["when"] for e in blocked} == {"session_start", "recheck"}  # three hours of it
    assert said("safety", *each(blocked)) == [UNREAD]
    # the night of the finding: unread from Wed 09:31 to Thu 11:16 New York, every 15 minutes (the engine's last row again,
    # with later times: the recorded run ended after three hours). 89 pushes before; now the first, and one after 24 hours
    last, n = blocked[-1], len(blocked)
    night = [sql(ts, "reconcile_blocked", last["payload"]) + after(ts) for ts in quarter_hours("2026-12-16 17:46:07", 91)]
    assert n + len(night) >= 100
    assert said("safety", *each(blocked), *night) == [UNREAD, UNREAD]  # 14:31 on the 16th, then 14:31 on the 17th
    # read again for an hour, then unread again: that is news
    back = [sql(ts, "reconcile_blocked", last["payload"]) + after(ts) for ts in ("2026-12-16 18:46:07+00", "2026-12-16 19:01:07+00")]
    assert said("safety", *each(blocked), *back) == [UNREAD, UNREAD]


def quarter_hours(start: str, n: int) -> list[str]:
    from datetime import datetime, timedelta
    t0 = datetime.fromisoformat(start)
    return [f"{t0 + timedelta(minutes=15 * i)}+00" for i in range(n)]


def book(ts: str, *diffs: dict, when: str = "recheck") -> str:
    """Made by hand in the engine's form (`Reconciliation.summary`, core.py `_startup_reconcile`), each with the notifier's minute."""
    return sql(ts, "reconcile_blocked", {"when": when, "ok": False, "diffs": list(diffs), "accepted": [],
                                         "action": "entries blocked until the book matches the broker or the owner accepts the difference"}) + after(ts)


def cash(gap: float) -> dict:
    return {"kind": "cash", "symbol": None, "ledger_change": -1000.0, "broker_change": round(-1000.0 + gap, 2), "receivable": 0.0, "tolerance": 12.5}


def qty(sym: str, ledger: float, broker: float) -> dict:
    return {"kind": "quantity", "symbol": sym, "ledger": ledger, "broker": broker}


NO_READ = {"kind": "unavailable", "symbol": None, "error": "TimeoutError: The read operation timed out"}
SPLIT = {"kind": "split_not_applied_at_venue", "symbol": "NEE", "ledger": 4.5, "broker": 3.0, "ratio": 1.5, "action": "ask Alpaca support"}
D = "2026-12-17"


@needs_pg
def test_a_new_difference_of_the_same_kind_in_the_same_stock_is_said():
    """The second person's proofs: a later cash difference, and other shares of the same stock, were silent for 24 hours."""
    # cash: 50 dollars less at 15:01 (seen at each recheck until 15:31, then healed), 900 less at 19:01
    assert said("safety", book(f"{D} 15:01:07+00", cash(-50)), book(f"{D} 15:16:07+00", cash(-50)), book(f"{D} 15:31:07+00", cash(-50)),
                book(f"{D} 19:01:07+00", cash(-900)), book(f"{D} 19:16:07+00", cash(-900))) == [DIFFER, DIFFER]
    # the amount changes from one recheck to the next, with no gap
    assert said("safety", book(f"{D} 15:01:07+00", cash(-50)), book(f"{D} 15:16:07+00", cash(-900)), book(f"{D} 15:31:07+00", cash(-900))) == [DIFFER, DIFFER]
    # AMZN: 2 in the books and 5 at the broker, then 2 and 0
    assert said("safety", book(f"{D} 15:01:07+00", qty("AMZN", 2, 5)), book(f"{D} 15:16:07+00", qty("AMZN", 2, 5)),
                book(f"{D} 15:31:07+00", qty("AMZN", 2, 0)), book(f"{D} 15:46:07+00", qty("AMZN", 2, 0))) == [DIFFER, DIFFER]
    # and back to the first amount: said again
    assert len(said("safety", book(f"{D} 15:01:07+00", qty("AMZN", 2, 5)), book(f"{D} 15:16:07+00", qty("AMZN", 2, 0)), book(f"{D} 15:31:07+00", qty("AMZN", 2, 5)))) == 3


@needs_pg
def test_the_same_difference_is_said_again_after_a_gap_and_after_an_accept():
    same = qty("AMZN", 2, 5)
    # healed (the engine writes nothing while the books match) and back two hours later with the same numbers
    assert said("safety", book(f"{D} 15:01:07+00", same), book(f"{D} 15:16:07+00", same), book(f"{D} 17:16:07+00", same), book(f"{D} 17:31:07+00", same)) == [DIFFER, DIFFER]
    # the next morning's session start finds it again (the engine does not recheck a real difference after the close)
    assert said("safety", book(f"{D} 20:46:07+00", same), book("2026-12-18 14:31:07+00", same, when="session_start"), book("2026-12-18 14:46:07+00", same)) == [DIFFER, DIFFER]
    # the owner accepted (the engine's `command_accept_reconcile`), and it is there again at the next recheck
    accept = sql(f"{D} 15:20:00+00", "command_accept_reconcile", {"reason": "a fee"})
    assert said("safety", book(f"{D} 15:01:07+00", same), book(f"{D} 15:16:07+00", same), accept, book(f"{D} 15:31:07+00", same), book(f"{D} 15:46:07+00", same)) == [DIFFER, DIFFER]
    # what an accept left open is said when the engine writes it (`when: accepted`), once
    left = book(f"{D} 15:20:00+00", same, when="accepted")
    assert said("safety", book(f"{D} 15:01:07+00", same, cash(-50)), left, accept, book(f"{D} 15:31:07+00", same), book(f"{D} 15:46:07+00", same)) == [DIFFER, DIFFER]
    assert said("safety", book(f"{D} 15:01:07+00", same), left, accept, book(f"{D} 15:31:07+00", same)) == [DIFFER, DIFFER]
    # a refused accept is said each time and does not make the recheck after it speak
    refused = sql(f"{D} 15:20:00+00", "reconcile_blocked", {"when": "accept_refused", "ok": False, "diffs": [same], "accepted": [], "refused": "changed", "action": "entries stay blocked: look at the difference again"}) + after(f"{D} 15:20:00+00")
    assert len(said("safety", book(f"{D} 15:01:07+00", same), refused, book(f"{D} 15:31:07+00", same), book(f"{D} 15:46:07+00", same))) == 2


@needs_pg
def test_what_went_on_unchanged_stays_quiet_and_what_is_new_beside_it_speaks():
    same = qty("AMZN", 2, 5)
    # three hours of one difference: the pot's own size and both cash sides move with a sale, the gap does not
    hours = [book(ts, same, {**cash(-50), "ledger_change": -1000.0 + i, "broker_change": -1050.0 + i, "tolerance": 12.5 + i / 100}) for i, ts in enumerate(quarter_hours(f"{D} 15:01:07", 12))]
    assert said("safety", *hours) == [DIFFER]
    # 26 hours without a break (made by hand: the engine rechecks a real difference in market hours only): once more after 24
    assert said("safety", *(book(ts, same) for ts in quarter_hours(f"{D} 15:01:07", 104))) == [DIFFER, DIFFER]
    # a read that failed once between two rechecks is not a gap; the first failed read is said (R15-APP-1's words)
    assert said("safety", book(f"{D} 15:01:07+00", same), book(f"{D} 15:16:07+00", NO_READ), book(f"{D} 15:31:07+00", same)) == [DIFFER, UNREAD]
    # an unread broker that turns out to be a real difference; a second stock; a split joined by a share difference
    assert said("safety", book(f"{D} 15:01:07+00", NO_READ), book(f"{D} 15:16:07+00", NO_READ), book(f"{D} 15:31:07+00", same), book(f"{D} 15:46:07+00", same)) == [UNREAD, DIFFER]
    assert len(said("safety", book(f"{D} 15:01:07+00", same), book(f"{D} 15:16:07+00", same, qty("KO", 1, 0)), book(f"{D} 15:31:07+00", same, qty("KO", 1, 0)))) == 2
    assert len(said("safety", book(f"{D} 15:01:07+00", SPLIT), book(f"{D} 15:16:07+00", SPLIT, same), book(f"{D} 15:31:07+00", SPLIT, same))) == 2
    # another run's difference is its own
    other = book(f"{D} 15:16:07+00", same).replace(":r1,", ":r2,")
    assert len(said("safety", NEW_RUN, book(f"{D} 15:01:07+00", same), other)) == 2


@needs_pg
@pytest.mark.parametrize("engine", ENGINES)
def test_a_real_difference_is_said_once_and_another_one_too(engine):
    rows = events("ga-none-differs", engine, "reconcile_blocked", "halt")
    assert sum(e["type"] == "reconcile_blocked" for e in rows) >= 6
    halted = [("Halted: kaibo stopped new buys", "positions differ from the broker")] * sum(e["type"] == "halt" for e in rows)
    got = said("safety", *each(rows))
    assert sorted(got) == sorted([DIFFER, *halted])  # every halt is said as before
    # made by hand from the engine's last row: another stock differs, the broker could not be read beside it, the owner's
    # "accept" was refused twice
    last = [e for e in rows if e["type"] == "reconcile_blocked"][-1]
    other = {**last["payload"], "diffs": [{**last["payload"]["diffs"][0], "symbol": "KO"}]}
    both = {**last["payload"], "diffs": [*last["payload"]["diffs"], {"kind": "unavailable", "symbol": None, "error": "TimeoutError"}]}
    refused = {**last["payload"], "when": "accept_refused"}
    more = [sql(f"2026-12-17 18:{m}:07+00", "reconcile_blocked", p) + after(f"2026-12-17 18:{m}:07+00") for m, p in (("01", both), ("16", other), ("31", other), ("40", refused), ("41", refused))]
    assert said("safety", *each(rows), *more)[len(got):] == [DIFFER, DIFFER, DIFFER]  # KO once, each refusal


# ---------------------------------------------------------------- one stock's buys wait (R16-APP-5's words in the notification)

ONLY = "Only buys of NEE wait. No other buy is stopped by this."
ONE_STOCK = {  # the engine's own rows: split-next from its run, the others from its comparison (fix_proofs/book1.py)
    "split-next": ("NEE: a split is not applied in the paper account", f"{ONLY} Ask Alpaca support to apply the split of NEE to the paper position."),
    "book-unbooked": ("NEE: a fill is not in the books yet", f"{ONLY} It usually clears by itself within minutes."),
    "book-aged": ("NEE: a fill was never reported. Book it or accept it", f"{ONLY} The broker says an order of NEE filled and never sent the report: decide on Safety."),
    "book-foreign": ("NEE: the broker filled an order kaibo did not place", ONLY)}


@needs_pg
@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize("case", list(ONE_STOCK))
def test_a_difference_that_holds_one_stocks_buys_says_so_and_not_new_buys_stopped(case, engine):
    [row] = events(case, engine, "reconcile_blocked")
    assert said("safety", *each([row])) == [ONE_STOCK[case]]


@needs_pg
def test_the_one_stock_words_only_when_every_difference_is_of_such_a_kind():
    [split] = events("split-next", "fix", "reconcile_blocked")
    [aged] = events("book-aged", "fix", "reconcile_blocked")
    ts, p, d = split["ts"], split["payload"], split["payload"]["diffs"]
    say = lambda diffs, **more: said("safety", *each([{"ts": ts, "type": "reconcile_blocked", "payload": {**p, "diffs": diffs, **more}}]))  # noqa: E731
    # made by hand from the engine's rows: a share difference, cash, a failed read, a cut list or no stock beside it stop every buy
    for other in (qty("KO", 1, 0), cash(-50), NO_READ, {**d[0], "symbol": None}, {"kind": "new_kind", "symbol": "KO"}):
        [(title, _)] = say([*d, other])
        assert title == DIFFER[0], other
    assert say(d, more=2)[0][0] == DIFFER[0] and say("x")[0][0] == DIFFER[0] and say([])[0][0] == DIFFER[0]
    # two stocks of such kinds: both named, each with what the owner does
    fill = {**aged["payload"]["diffs"][0], "symbol": "KO"}
    assert say([*d, fill]) == [("KO: a fill was never reported. Book it or accept it", "Only buys of KO, NEE wait. No other buy is stopped by this. Ask Alpaca support to apply the split of NEE to the paper position. The broker says an order of KO filled and never sent the report: decide on Safety.")]
    assert say([*d, {**fill, "aged": False}])[0][0] == "Books differ from the broker in KO, NEE only"
    # a refused "accept" of the aged fill: the same true words, and that it was not taken
    assert say(aged["payload"]["diffs"], when="accept_refused", refused="changed") == [(ONE_STOCK["book-aged"][0], ONE_STOCK["book-aged"][1] + ' Your "accept" was not taken: look at it again.')]


# ---------------------------------------------------------------- R16-APP-4


@needs_pg
@pytest.mark.parametrize("engine", ENGINES)
def test_the_daily_stop_is_said_once(engine):
    [h] = halts("stops-one", engine)
    assert h["kind"] == "daily_stop" and not events("stops-one", engine, "halt")  # the engine writes the row and no event
    assert said("safety", halt(h), after(h["ts"], 30)) == []  # a minute is left for an engine that writes the event too
    assert said("safety", halt(h), after(h["ts"], 90), after(h["ts"], 150), after(h["ts"], 3600)) == [DAILY]
    assert said("safety", halt(h), after(h["ts"], 3 * 3600)) == []  # no news after two hours: nothing late
    # made by hand: an engine that writes the `halt` event as well. Its notification is the only one
    event = sql(h["ts"], "halt", {"kind": "daily_stop", "reason": h["reason"]})
    assert [t for t, _ in said("safety", halt(h), event, after(h["ts"], 90))] == ["Halted: kaibo stopped new buys"]


@needs_pg
@pytest.mark.parametrize("engine", ENGINES)
def test_three_daily_stops_and_the_pause_after_them_are_said(engine):
    rows = halts("stops-three", engine)
    assert [h["kind"] for h in rows] == ["daily_stop"] * 3 + ["three_stops"] and events("stops-three", engine, "run_paused")
    steps = [s for h in rows for s in (halt(h), after(h["ts"], 90))]
    assert said("safety", *steps) == [DAILY, DAILY, DAILY, THREE]
    assert {m["url"] for m in told(*steps) if m["category"] == "safety"} == {"/safety"}


# ---------------------------------------------------------------- R16-ENGINE-1 and R16-ENGINE-2


def planned(case: str, engine: str, *more: str, profile: str = FOUR, ticks=("2026-12-15 21:01:00+00", "2026-12-16 20:40:30+00")) -> list[tuple[str, str]]:
    rows = put(case, engine, "multi_day_price_exit", "multi_day_decision")
    return [(m["title"], m["body"]) for m in told(profile, *rows, *more, *(tick(t) for t in ticks)) if m["category"] in ("plan", "reminder")]


@needs_pg
@pytest.mark.parametrize("engine", ENGINES)
def test_the_plan_names_the_sale_of_the_rules_own_stop_and_only_buys_that_have_a_place(engine):
    [exit_] = events("gp-exit", engine, "multi_day_price_exit")
    [dec] = events("gp-exit", engine, "multi_day_decision")
    assert exit_["payload"]["sell"] == {"KO": "stop_loss"} and dec["payload"]["sell"] == {} and len(dec["payload"]["held"]) == 4
    assert dec["payload"]["buy_candidates"] == ["XOM", "NEE"] and exit_["id"] < dec["id"]
    assert planned("gp-exit", engine) == [
        ("Plan for Wed 16 Dec, 21:50 (15:50 ET)", "Sell 1 (KO), buy up to 1 (XOM)."),
        ("Orders go out in 10 minutes: 1 sell, up to 1 buy", "At 21:50 (15:50 ET). Sell KO; buy XOM.")]
    # the notifier's own 30 places, for a run without a rule of its own: both candidates, as before
    assert planned("gp-exit", engine, profile="")[0] == ("Plan for Wed 16 Dec, 21:50 (15:50 ET)", "Sell 1 (KO), buy up to 2 (XOM, NEE).")


@needs_pg
@pytest.mark.parametrize("engine", ENGINES)
def test_four_of_four_stocks_held_announces_no_buy_and_no_untrue_no_orders(engine):
    [dec] = events("gp-full", engine, "multi_day_decision")
    assert len(dec["payload"]["held"]) == 4 and dec["payload"]["buy_candidates"] == ["XOM", "NEE"] and dec["payload"]["sell"] == {}
    assert planned("gp-full", engine) == [("Nothing to sell or buy on Wed 16 Dec", "kaibo keeps all 4 stocks. It may still adjust their sizes at the close.")]
    assert planned("gp-full", engine, profile="")[0] == ("Plan for Wed 16 Dec, 21:50 (15:50 ET)", "Buy up to 2 (XOM, NEE).")


@needs_pg
def test_a_sale_of_a_part_is_named_and_frees_no_place():
    # made by hand from the engine's row: `sell_part` beside `sell` (engine/live_daily.py writes {symbol: [why, ...]})
    [exit_] = events("gp-exit", "fix", "multi_day_price_exit")
    [dec] = events("gp-exit", "fix", "multi_day_decision")
    part = sql(exit_["ts"], exit_["type"], {**exit_["payload"], "sell_part": {"NVDA": ["take_profit_half", 0.5], "KO": ["x", 0.5]}})
    only_part = sql(exit_["ts"], exit_["type"], {**exit_["payload"], "sell": {}, "sell_part": {"NVDA": ["take_profit_half", 0.5]}})
    other_day = sql(exit_["ts"], exit_["type"], {**exit_["payload"], "fill_session": "2026-12-17", "session": "2026-12-16"})
    d = sql(dec["ts"], dec["type"], dec["payload"])

    def plan_(*steps: str) -> tuple[str, str]:
        return next((m["title"], m["body"]) for m in told(FOUR, *steps, tick("2026-12-15 21:01:00+00")) if m["category"] == "plan")
    assert plan_(part, d)[1] == "Sell 2 (KO, NVDA), buy up to 1 (XOM)."
    assert plan_(only_part, d)[1] == "Sell 1 (NVDA)."
    assert plan_(other_day, d)[0] == "Nothing to sell or buy on Wed 16 Dec"  # another evening's exit is not this plan's
    assert plan_(sql(dec["ts"], dec["type"], {**dec["payload"], "held": {"KO": 6.0}, "buy_candidates": []}))[1] == "kaibo keeps its 1 stock. It may still adjust its size at the close."
    assert plan_(sql(dec["ts"], dec["type"], {**dec["payload"], "held": {}, "buy_candidates": []}))[1] == "kaibo holds no stocks and buys none this time."


@needs_pg
def test_the_reminder_says_no_buys_when_stocks_are_held():
    def title(*steps: str) -> list[str]:
        return [t for t, _ in said("reminder", *steps, tick(REMIND))]
    nothing = ev("2026-12-30 02:56:12+00", "multi_day_decision", {"decides": True, "fill_session": DAY, "held": {}, "sell": {}, "buy_candidates": ["NEE"]})
    assert title(decided(), beat("daily_stop")) == ["Buying is stopped: no buys as it stands"]  # two stocks held: sizes may be adjusted
    assert title(decided(), "update kaibot.run set status = 'paused' where id = :r1;") == ["Buying is paused: no buys today"]
    assert title(nothing, beat("daily_stop")) == ["Buying is stopped: no orders go out as it stands"]
    assert title(nothing, "update kaibot.run set status = 'paused' where id = :r1;") == ["Buying is paused: no orders go out today"]


# ---------------------------------------------------------------- the "orders at most" limit, and an emergency stop


@needs_pg
def test_the_summary_and_the_plan_say_what_the_order_limit_left_out():
    rows = ROWS["gb-after"]
    [p_fix] = [e for e in events("gb-after", "fix", "multi_day_plan") if e["payload"].get("over_orders_max")][-1:]
    left = p_fix["payload"]["over_orders_max"]
    assert left and not any("over_orders_max" in e["payload"] for e in events("gb-after", "main", "multi_day_plan"))  # main's engine does not say it
    words = f"Not bought: {', '.join(left)}: your rule's limit of orders a day."
    assert words in (ROOT / "apps/web/src/lib/planwords.ts").read_text().replace("${names}", ", ".join(left)) or "your rule's limit of orders a day." in (ROOT / "apps/web/src/lib/planwords.ts").read_text()
    day = p_fix["payload"]["session"]
    late = tick(f"{day} 21:26:00+00")
    for engine in ENGINES:
        [summary] = [m for m in told(*put("gb-after", engine), late) if m["category"] == "summary"]
        assert (words in summary["body"]) == (engine == "fix"), (engine, summary)
        assert summary["title"].startswith("Orders done: ") and summary["body"].endswith("Activity has each order.")
    # the pages' tests read the answer kb_multiday_plan gave over these rows: it is the one it gives here
    for engine in ENGINES:
        answer = json.loads(psql("begin;\n" + SEED + "\n".join(put("gb-after", engine)) + f"\nset local test.uid = '{OWNER}'; set local role authenticated;\nselect public.kb_multiday_plan(:r1)::text;\nrollback;").splitlines()[-1])
        assert answer["rules"][0]["over_orders_max"] == rows[engine]["kb_multiday_plan"]["rules"][0]["over_orders_max"] == (left if engine == "fix" else [])


@needs_pg
def test_the_plan_answers_the_limit_to_the_pages():
    from test_tape_multiday_fills_sql import _ev, tape

    dec = _ev("2026-12-30 02:56:12+00", {"strategy": "trend_momentum", "session": "2026-12-29", "decides": True, "fill_session": DAY, "sell": {}, "buy_candidates": ["COST"]}, typ="multi_day_decision")

    def got(p: dict) -> list:
        [r] = tape([dec, _ev(f"{DAY} 20:50:07+00", {"strategy": "trend_momentum", "session": DAY, "targets": [["KO", 0, 3, "buy", 3]], **p}, typ="multi_day_plan")], ["public.kb_multiday_plan(:r1)"])
        return r["rules"][0]["over_orders_max"]
    assert got({}) == [] and got({"over_orders_max": "COST"}) == [] and got({"over_orders_max": {"COST": 1}}) == []
    assert got({"over_orders_max": ["COST", "KO", "LLY"]}) == ["COST", "LLY"]  # KO has its own order


@needs_pg
def test_no_planned_orders_went_out_when_only_an_emergency_stop_sold():
    # the plan and the fill are made by hand as in 0126's tests (the sim made no last-resort stop's sale)
    nothing = [decided(("COST", "LLY")), tick(REMIND), plan(left=("COST", "LLY"))]
    stop = ev(f"{DAY} 15:10:00+00", "multi_day_fill", {"symbol": "PFE", "side": "sell", "qty": 1, "px": 10, "coid": "kb1-trend_momentum-PFE-20261230-stop-1", "purpose": "stop"})
    small = "Wed 30 Dec. Not bought: COST, LLY. One share costs more than the rule puts in a stock with this pot."
    assert said("summary", *nothing, tick(AFTER)) == [("No orders went out", small)]
    assert said("summary", *nothing, stop, tick(f"{DAY} 15:13:00+00"), tick(AFTER)) == [("No planned orders went out", small)]
    assert [t for t, _ in said("safety", *nothing, stop, tick(f"{DAY} 15:13:00+00"), tick(AFTER))] == ["Last-resort stop sold 1 PFE at $10.00"]
    over = plan(over_orders_max=["COST", "LLY"])
    assert said("summary", decided(("COST", "LLY")), over, tick(AFTER)) == [("No orders went out", "Wed 30 Dec. Not bought: COST, LLY: your rule's limit of orders a day.")]
    assert fill  # (0124's helper, used by the tests this file borrows from)


# ---------------------------------------------------------------- applying it on a database with rows of today


@needs_pg
@pytest.mark.parametrize("engine", ENGINES)
def test_applied_in_the_middle_of_a_day_nothing_is_said_again_or_lost(engine):
    blocked = events("since-unall", engine, "reconcile_blocked")
    old = [h for h in halts("stops-three", engine)]  # daily stops of 11, 14 and 15 Dec and the pause of the 16th, 14:31 UTC
    day = [decided(("NEE",), ts="2026-12-16 02:56:12+00").replace(DAY, "2026-12-16"), *(halt(h) for h in old)]
    first, rest = each(blocked[:5]), each(blocked[5:])  # applied at 15:20 UTC, in market hours, the fifth push just out
    was = told(before_0127(), *day, tick("2026-12-16 03:00:00+00"), *first)
    assert [(m["category"], m["title"]) for m in was] == [("plan", "Plan for Wed 16 Dec, 21:50 (15:50 ET)")] + [("safety", UNREAD[0])] * 5  # today's fault, and no word of the pause
    now = told(before_0127(), *day, tick("2026-12-16 03:00:00+00"), *first, apply_0127(), tick("2026-12-16 15:20:00+00"), *rest,
               tick("2026-12-16 20:40:30+00"), tick("2026-12-16 21:26:00+00"), tick("2026-12-17 14:00:00+00"))
    assert [text(m) for m in now[:len(was)]] == [text(m) for m in was]
    new = [(m["category"], m["title"]) for m in now[len(was):]]
    # the pause of 14:31 is 49 minutes old: said once, now. No daily stop of the days before, no sixth "could not be read",
    # and the reminder of the plan that was said before
    assert new == [("safety", THREE[0]), ("reminder", "Orders go out in 10 minutes: up to 1 buy")]


@needs_pg
def test_applied_in_the_evening_nothing_of_the_last_three_days_is_sent():
    old = halts("stops-three", "fix")
    steps = [before_0127(), *(halt(h) for h in old), *each(events("since-unall", "fix", "reconcile_blocked")),
             *put("gb-after", "fix"), tick("2026-12-16 21:26:00+00")]
    was = told(*steps)
    now = told(*steps, apply_0127(), *(tick(f"2026-12-{d} {h}:00:30+00") for d in (16, 17) for h in ("22", "23")), tick("2026-12-18 14:00:00+00"))
    assert len(was) > 15 and [text(m) for m in now] == [text(m) for m in was]


# ---------------------------------------------------------------- the file


@needs_pg
def test_nobody_but_the_notifier_calls_the_helpers():
    for fn in ("notify_places(bigint, timestamptz)", "notify_books_cause(jsonb)", "notify_one_stock(jsonb)", "plan_over_orders_max(jsonb)", "plan_left_out(bigint, text, date)", "notify_due(timestamptz)", "notify_handle(bigint, timestamptz)"):
        for role in ("anon", "authenticated"):
            assert psql(f"select has_function_privilege('{role}', 'kaibot.{fn}', 'execute');") == "f", (fn, role)


def test_nothing_is_dropped_and_0126_is_as_it_was():
    code = re.sub(r"--[^\n]*", "", FILE.read_text())
    assert not re.search(r"\b(drop|delete|truncate)\b", code, re.I)
    assert "set local lock_timeout = '5s';" in code and "if lvl > 127 then" in code and "0127 needs 0126" in code
    assert "kaibot.notify_tick(" not in code  # 0120's body deletes old rows: it is not copied here
    page = (ROOT / "apps/web/src/lib/planwords.ts").read_text()
    sender = (ROOT / "supabase/functions/notify-send/planwords.ts").read_text()
    assert "your rule''s limit of orders a day." in code and "your rule's limit of orders a day." in page
    for words in ("Nothing to sell or buy on ", "kaibo holds no stocks and buys none this time.", "It may still adjust "):
        assert words in code and words in sender, words
