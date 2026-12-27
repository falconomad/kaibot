"""Migration 0100 (audit 7 P7-8, #1639): Results reads the run's orders from one RPC, `kb_results_orders(p_run_id)`,
instead of paging the whole kb_tape (up to 20 x 500 rows) and grouping the fills in the browser.

The function groups the fills exactly as apps/web lib/results.ts `ordersFrom` does (the interface frontend posted on
#1639). The file checks run everywhere; the SQL checks need the scratch Postgres of tests/pg_scratch.py
(KAIBOT_TEST_PG; CI and KAIBOT_TEST_PG_AUTO=1 build one; skipped otherwise)."""

# ruff: noqa: E501  (the SQL lines and the expected rows read best whole)
from __future__ import annotations

import re
from pathlib import Path

import pytest
from test_tape_multiday_fills_sql import PG, XOM, _ev, owner, psql, tape  # noqa: F401  (owner: the autouse seed)

ROOT = Path(__file__).resolve().parents[1]
M100 = ROOT / "migrations" / "0100_results_orders.sql"
M56 = ROOT / "migrations" / "0056_tape_every_sale_broker_time.sql"
FN = "public.kb_results_orders(bigint)"
needs_pg = pytest.mark.skipif(not PG, reason="set KAIBOT_TEST_PG to a scratch Postgres with migration 0100 applied")


def _code(path: Path) -> str:
    return "\n".join(ln for ln in path.read_text().splitlines() if not ln.lstrip().startswith("--")).lower()


# ---------------------------------------------------------------- the file


def test_0100_is_additive_owner_only_and_closed_to_anon():
    s = _code(M100)
    assert not re.search(r"\b(drop|truncate|alter|delete from|insert into|update)\b", s)
    assert re.findall(r"create or replace function (\w+\.\w+)\(", s) == ["kaibot.results_ts", "public.kb_results_orders"]
    assert "create or replace function public.kb_results_orders(p_run_id bigint)\nreturns jsonb\nlanguage plpgsql stable security definer set search_path = '' as $$" in s
    assert "if not kaibot.is_owner() then raise exception 'not authorised'" in s
    assert f"revoke all on function {FN} from public, anon;" in s
    assert f"grant execute on function {FN} to authenticated;" in s
    assert "revoke all on function kaibot.results_ts(text) from public, anon, authenticated;" in s
    assert " to anon" not in s


def test_0100_reads_the_fills_kb_tape_lists():
    """The same three sources as 0056's kb_tape, with the same filters (a later kb_tape change must be mirrored)."""
    s, tape_sql = _code(M100), _code(M56)
    for want in ("from kaibot.fill f join kaibot.\"order\" o on o.id = f.order_id",
                 "e.type = 'multi_day_fill'", "e.type = 'watchdog_close_booked'", "o2.client_order_id = m.coid",
                 "m.side in ('buy', 'sell') and m.qty > 0 and m.px > 0 and coalesce(m.symbol, '') <> ''",
                 "case when m.coid like 'kbdm-%' or m.coid like 'kbwd-%' then 'failsafe_stop' end",
                 "case when m.purpose in ('stop', 'flatten') then m.purpose end", "'watchdog_close'"):
        assert want in s and want in tape_sql, want
    later = sorted(p.name for p in (ROOT / "migrations").glob("*.sql")
                   if p.name > M56.name and "function public.kb_tape(" in p.read_text())
    # 0121 took the reason's day from the broker's time in both functions (tests/test_audit_loop_1_0121_sql.py)
    # 0132 gave both a stock taken over for cash, from one helper (tests/test_audit_loop_28_0132_sql.py)
    # 0133 gave both the reason of a trim and of a price exit, from one helper (tests/test_audit_loop_31_0133_sql.py)
    assert later == ["0121_levels_fills_promotions.sql", "0132_a_new_ticker_is_no_sale.sql", "0133_a_limit_that_holds_a_buy_is_said.sql"], "kb_tape changed after 0133: check kb_results_orders reads the same fills"


def test_the_page_groups_the_way_the_function_does():
    """ordersFrom's rules, as the function's header states them; a change to ordersFrom must change both."""
    src = (ROOT / "apps" / "web" / "src" / "lib" / "results.ts").read_text()
    assert 'if (t.kind !== "fill" || !(t.qty > 0) || !Number.isFinite(t.venue_px)) continue;' in src
    assert "const key = t.coid ? `c:${t.coid}` : `${session}|${t.symbol}|${t.side}`;" in src
    assert "if (own.length === fills.length) pnl = own.reduce" in src


# ---------------------------------------------------------------- on a scratch Postgres


def _md(symbol: str, side: str, qty, px, coid: str | None, **kw) -> dict:
    return {"strategy": "trend_momentum", "symbol": symbol, "side": side, "qty": qty, "px": px,
            **({"coid": coid} if coid else {}), **kw}


@needs_pg
def test_fills_of_one_order_are_one_row_with_the_weighted_price():
    a = _md("AAPL", "buy", 3, 100.0, "kb1-trend_momentum-AAPL-20261124-buy-1", ts="2026-11-24T20:50:01Z")
    b = _md("AAPL", "buy", 1, 104.0, "kb1-trend_momentum-AAPL-20261124-buy-1", ts="2026-11-24T20:50:03Z")
    [orders] = tape([_ev("2026-11-24 20:51:00+00", a), _ev("2026-11-24 20:51:01+00", b)],
                    ["public.kb_results_orders(:r1)"])
    assert orders == [{"key": "c:kb1-trend_momentum-AAPL-20261124-buy-1", "session": "2026-11-24", "side": "buy",
                       "symbol": "AAPL", "qty": 4, "avg_px": 101.0, "pnl_usd": None, "reason": None}]


@needs_pg
def test_without_an_order_id_fills_group_by_new_york_session_symbol_and_side():
    # 01:30 UTC on 25 Nov is 20:30 New York on 24 Nov: the same session as the 20:50 UTC fill
    x1 = _md("XOM", "sell", 5, 150.0, None, exit_reason="target")
    x2 = _md("XOM", "sell", 5, 160.0, None, ts="2026-11-25T01:30:00Z")
    x3 = _md("XOM", "sell", 2, 170.0, None)
    [orders] = tape([_ev("2026-11-24 20:50:00+00", x1), _ev("2026-11-26 03:00:00+00", x2),
                     _ev("2026-11-25 20:50:00+00", x3)], ["public.kb_results_orders(:r1)"])
    assert [(o["key"], o["qty"], o["avg_px"], o["reason"]) for o in orders] == [
        ("2026-11-24|XOM|sell", 10, 155.0, "target"), ("2026-11-25|XOM|sell", 2, 170.0, None)]


@needs_pg
def test_oldest_first_sales_before_buys_and_bad_rows_left_out():
    evs = [_ev("2026-11-25 20:50:00+00", _md("MSFT", "buy", 2, 400.0, "c-msft")),
           _ev("2026-11-25 20:50:01+00", _md("BIIB", "sell", 4, 260.0, "c-biib")),
           _ev("2026-11-24 20:50:00+00", _md("ZTS", "buy", 1, 170.0, "c-zts")),
           _ev("2026-11-24 20:50:00+00", _md("BAD", "buy", 0, 10.0, "c-bad0")),
           _ev("2026-11-24 20:50:00+00", _md("BAD", "buy", "3", 10.0, "c-badq")),
           _ev("2026-11-24 20:50:00+00", _md("BAD", "buy", 3, 10.0, "c-badts", ts="not a time")),
           _ev("2026-11-24 20:50:00+00", _md("OTHER", "buy", 3, 10.0, "c-other"), run=":r2")]
    [orders] = tape(evs, ["public.kb_results_orders(:r1)"])
    assert [(o["session"], o["side"], o["symbol"]) for o in orders] == [
        ("2026-11-24", "buy", "BAD"), ("2026-11-24", "buy", "ZTS"),
        ("2026-11-25", "sell", "BIIB"), ("2026-11-25", "buy", "MSFT")]
    assert orders[0]["key"] == "c:c-badts"  # a filled_at that is no time: the booking time, never an error


@needs_pg
def test_a_watchdog_sale_and_a_fail_safe_stop_carry_their_reason():
    wd = {"symbol": "BIIB", "qty": 11, "px": 264.2, "order_id": "o-9", "activity": "a9",
          "sleeves": {"trend_momentum": 11}, "fees": 0.03, "ts": "2026-11-30T20:31:02Z"}
    dm = _md("TMO", "sell", 4, 615.1, "kbdm-trend_momentum-TMO-20261130-dmstop.g1", purpose="stop")
    [orders] = tape([_ev("2026-11-30 20:45:10+00", wd, typ="watchdog_close_booked"),
                     _ev("2026-11-30 20:45:20+00", dm)], ["public.kb_results_orders(:r1)"])
    assert [(o["symbol"], o["reason"], o["pnl_usd"]) for o in orders] == [
        ("BIIB", "watchdog_close", None), ("TMO", "failsafe_stop", None)]


@needs_pg
def test_intraday_fills_carry_the_trades_pnl_and_a_multi_day_copy_is_not_counted_twice():
    seed = """
      insert into kaibot.signal (run_id, ts, mode, strategy, symbol, entry, stop, target, features_hash, features)
        values (:r1, '2026-11-24 15:00+00', 'live', 'dip', 'NVDA', 100, 95, 110, 'h', '{}') returning id as s1 \\gset
      insert into kaibot."order" (signal_id, client_order_id, legs, status)
        values (:s1, 'c-nvda-sell', '{}', 'filled') returning id as o1 \\gset
      insert into kaibot.trade (run_id, signal_id, strategy, symbol, qty, entry_ts, entry_px, exit_ts, exit_px, pnl_usd, exit_reason)
        values (:r1, :s1, 'dip', 'NVDA', 5, '2026-11-24 15:00+00', 100, '2026-11-24 19:00+00', 104, 20, 'target');
      insert into kaibot.fill (order_id, ts, side, qty, venue_px, shadow_px, fees)
        values (:o1, '2026-11-24 19:00+00', 'sell', 5, 104, 104, 0);"""
    copy = _md("NVDA", "sell", 5, 104.0, "c-nvda-sell")
    [orders] = tape([_ev("2026-11-24 19:00:05+00", copy)], ["public.kb_results_orders(:r1)"], extra=seed)
    assert orders == [{"key": "2026-11-24|NVDA|sell", "session": "2026-11-24", "side": "sell", "symbol": "NVDA",
                       "qty": 5, "avg_px": 104.0, "pnl_usd": 20, "reason": "target"}]


@needs_pg
def test_only_the_owner_may_read_and_anon_may_not_call():
    out = psql(f"""select has_function_privilege('anon', '{FN}', 'execute'),
                          has_function_privilege('authenticated', '{FN}', 'execute'),
                          has_function_privilege('authenticated', 'kaibot.results_ts(text)', 'execute');""")
    assert out == "f|t|f"
    with pytest.raises(AssertionError, match="not authorised"):
        psql(f"set role authenticated; set test.uid = '00000000-0000-0000-0000-000000000002'; select {FN.replace('bigint', '1')};")
