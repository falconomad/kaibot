"""Migration 0056 (third audit, W-7; #884): Activity's "Buys & sells" lists every sale, at the broker's own fill time.

kb_tape (0050) listed the multi-day rule's `multi_day_fill` events at the time the engine booked them, and not the
sales the watchdog made while the engine was down (`watchdog_close_booked`). 0056 adds the broker's time
(`filled_at`), the watchdog's sales, the fail-safe stops' reason, and the page's other engine rows (orders not filled at
the close, corporate actions) as `kind: 'event'` items paged with the rest.

The file checks run everywhere; the SQL checks need the scratch Postgres of tests/pg_scratch.py (KAIBOT_TEST_PG; CI and
KAIBOT_TEST_PG_AUTO=1 build one; skipped otherwise)."""

# ruff: noqa: E501  (the SQL lines and the expected rows read best whole)
from __future__ import annotations

import ast
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest
from test_tape_multiday_fills_sql import FN, PG, XOM, _ev, owner, tape  # noqa: F401  (owner: the autouse seed)

ROOT = Path(__file__).resolve().parents[1]
M50 = ROOT / "migrations" / "0050_tape_multiday_fills.sql"
M56 = ROOT / "migrations" / "0056_tape_every_sale_broker_time.sql"
ENGINE = ROOT / "src" / "kaibot" / "engine" / "live_daily.py"
WEB = ROOT / "apps" / "web" / "src"
needs_pg = pytest.mark.skipif(not PG, reason="set KAIBOT_TEST_PG to a scratch Postgres with migration 0056 applied")


def _body(path: Path) -> list[str]:
    s = path.read_text()
    i = s.index("create or replace function public.kb_tape")
    return [ln for ln in s[i:s.index("end $$;", i)].splitlines() if not ln.lstrip().startswith("--")]


def _code(path: Path) -> str:
    return "\n".join(ln for ln in path.read_text().splitlines() if not ln.lstrip().startswith("--")).lower()


# ---------------------------------------------------------------- the file


def test_0056_is_0050s_kb_tape_with_only_the_named_changes():
    old, new = _body(M50), _body(M56)
    added = [ln for ln in new if ln not in old]
    removed = [ln for ln in old if ln not in new]
    # 0050's purpose line is kept as the fallback inside a coalesce, re-indented
    assert removed == ["          (string_to_array(e.payload->>'coid', '-'))[cardinality(string_to_array(e.payload->>'coid', '-')) - 1] as purpose"]
    text = "\n".join(added)
    for want in ("'filled_at', m.filled_at", "'failsafe_stop'", "e.payload->>'purpose'", "e.type = 'watchdog_close_booked'",
                 "'exit_reason', 'watchdog_close'", "'kind', 'event'", "'multi_day_unfilled'", "'spin_off_adopted'"):
        assert want in text, want
    # every new branch is the run's own (or the account's), paged by ts like the rest
    assert text.count("(p_before is null or e.ts < p_before)") == 2
    assert "e.run_id = p_run and e.type = 'watchdog_close_booked'" in text and "(e.run_id = p_run or e.run_id is null)" in text
    # the broker's time is never cast in SQL: a bad value cannot break the tape
    assert "::timestamptz" not in text


def test_0056_reads_the_keys_the_engine_sends():
    src = ENGINE.read_text()
    assert '("ts", f.ts), ("purpose", f.purpose)' in src
    # the payload's keys, read from the call itself (a regex stops at the first "})" of a `**({...} if x else {})`)
    (call,) = [n for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Call) and n.args
               and isinstance(n.args[0], ast.Constant) and n.args[0].value == "watchdog_close_booked"]
    sent = {k.value for d in ast.walk(call.args[1]) if isinstance(d, ast.Dict)
            for k in d.keys if isinstance(k, ast.Constant)} | {"ts"}  # `when` adds ts
    read = set(re.findall(r"e\.payload->>?'(\w+)'", "\n".join(_body(M56))))
    assert {"symbol", "qty", "px", "activity", "sleeves", "fees", "ts"} <= sent and {"ts", "purpose", "activity", "sleeves", "fees"} <= read


def test_0056_is_additive_and_keeps_the_grants():
    s = _code(M56)
    assert not re.search(r"\b(drop|truncate|alter|delete from|insert into|update)\b", s)
    assert re.findall(r"create or replace function (\w+\.\w+)\(", s) == ["public.kb_tape"]
    assert "language plpgsql stable security definer set search_path = '' as $$" in s
    assert "if not kaibot.is_owner() then raise exception 'not authorised'" in s
    assert f"revoke all on function {FN} from public, anon;" in s
    assert f"grant execute on function {FN} to authenticated;" in s
    assert " to anon" not in s


def test_the_page_lists_every_event_type_0056_serves():
    """The six event types are the ones Activity turns into rows (lib/engineevents.ts, unfilled.ts, corpactions.ts)."""
    types = re.findall(r"'(\w+)'", M56.read_text().split("and e.type in (")[1].split(")")[0])
    web = "".join((WEB / "lib" / f"{f}.ts").read_text() for f in ("corpactions", "engineevents", "unfilled"))
    assert len(types) == 6
    for t in types:
        assert f'"{t}"' in web, t


# ---------------------------------------------------------------- on a scratch Postgres


@needs_pg
def test_a_fill_carries_the_brokers_time_and_a_fail_safe_stops_reason():
    timed = {**XOM, "ts": "2026-11-25T20:51:25.118Z", "purpose": "target"}
    dm = {"strategy": "trend_momentum", "symbol": "TMO", "side": "sell", "qty": 4, "px": 615.1,
          "coid": "kbdm-trend_momentum-TMO-20261130-dmstop.g1", "purpose": "stop", "ts": "2026-11-30T19:02:41Z"}
    old_dm = {**dm, "symbol": "BBY", "coid": "kbwd-trend_momentum-BBY-1732-stop"}
    del old_dm["purpose"], old_dm["ts"]
    bad = {**XOM, "symbol": "CVX", "ts": 12}
    [items] = tape([_ev("2026-11-25 20:52:10+00", timed), _ev("2026-11-30 20:45:11+00", dm),
                    _ev("2026-11-30 20:45:00+00", old_dm), _ev("2026-11-25 20:40:00+00", bad)], ["public.kb_tape(:r1)"])
    by = {i["symbol"]: i for i in items}
    assert by["XOM"]["filled_at"] == "2026-11-25T20:51:25.118Z"
    assert datetime.fromisoformat(by["XOM"]["ts"]) == datetime(2026, 11, 25, 20, 52, 10, tzinfo=UTC)  # booking, for paging
    assert (by["TMO"]["exit_reason"], by["TMO"]["filled_at"]) == ("failsafe_stop", "2026-11-30T19:02:41Z")
    assert (by["BBY"]["exit_reason"], by["BBY"]["filled_at"]) == ("failsafe_stop", None)  # an older event, no time
    assert by["CVX"]["filled_at"] is None  # not a string: left out, never an error


@needs_pg
def test_a_watchdog_sale_is_a_sell_item_once_and_malformed_ones_are_skipped():
    wd = {"symbol": "BIIB", "qty": 11, "px": 264.2, "order_id": "o-9", "activity": "20261130::a9",
          "sleeves": {"trend_momentum": 11}, "fees": 0.03, "ts": "2026-11-30T20:31:02Z"}
    [items, other] = tape([_ev("2026-11-30 20:45:10+00", wd, typ="watchdog_close_booked"),
                           _ev("2026-11-30 20:45:20+00", {**wd, "qty": "11"}, typ="watchdog_close_booked"),
                           _ev("2026-11-30 20:45:30+00", {**wd, "sleeves": [1]}, typ="watchdog_close_booked"),
                           _ev("2026-11-30 20:45:40+00", {**wd, "symbol": "X"}, run=":r2", typ="watchdog_close_booked")],
                          ["public.kb_tape(:r1)", "public.kb_tape(:r2)"])
    sells = [i for i in items if i["kind"] == "fill"]
    assert [(i["symbol"], i["strategy"]) for i in sells] == [("BIIB", None), ("BIIB", "trend_momentum")]
    x = next(i for i in sells if i["strategy"] == "trend_momentum")
    x.pop("ts")
    assert x == {"kind": "fill", "source": "multi_day", "side": "sell", "qty": 11, "venue_px": 264.2, "shadow_px": None,
                 "fees": 0.03, "tag": None, "symbol": "BIIB", "strategy": "trend_momentum", "coid": None, "trade_id": None,
                 "filled_at": "2026-11-30T20:31:02Z", "activity": "20261130::a9", "exit_reason": "watchdog_close",
                 "pnl_usd": None}
    assert [i["symbol"] for i in other if i["kind"] == "fill"] == ["X"]


@needs_pg
def test_unfilled_orders_and_corporate_actions_are_paged_with_the_tape():
    u = {"strategy": "trend_momentum", "symbol": "MPC", "side": "buy", "qty": 4, "filled": 0, "left": 4, "session": "2026-11-18"}
    evs = [_ev("2026-11-18 21:00:30+00", u, typ="multi_day_unfilled"),
           _ev("2026-11-18 21:00:20+00", {"parent": "GE", "symbol": "GEV", "qty": 3}, run="null", typ="spin_off_adopted"),
           _ev("2026-11-18 21:00:10+00", {"x": 1}, typ="multi_day_decision"),
           _ev("2026-11-18 20:59:00+00", {**XOM, "symbol": "AAPL"})]
    first, rest = tape(evs, ["public.kb_tape(:r1, 2)", "public.kb_tape(:r1, 2, '2026-11-18 21:00:20+00')"])
    assert [(i["kind"], i.get("type")) for i in first] == [("event", "multi_day_unfilled"), ("event", "spin_off_adopted")]
    assert first[0]["payload"] == u and first[1]["run_id"] is None
    assert [(i["kind"], i.get("symbol")) for i in rest] == [("fill", "AAPL")]  # the decision event is not listed


@needs_pg
def test_0056_is_live_in_the_scratch_database():
    from test_tape_multiday_fills_sql import psql
    assert psql("select prosrc like '%watchdog_close_booked%' and prosrc like '%filled_at%' "
                "from pg_proc where proname = 'kb_tape';") == "t"
