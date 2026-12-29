"""Migration 0067 (fourth audit, W4-03; #1186): the Closed list keeps a sale made during the session.

kb_book_closed (0020) took the newest ledger_position row as the closing state. A sale during the session leaves a
qty 0 row on the sale day, so TSLA's stop-out of Mon 7 Dec 2026 (4 shares: 2 at 362.19 and 2 at 359.80, 09:31-09:32
ET, -$204.62) read "sold · Dec 8 · — · 0 sh". 0067 closes such a holding on its sale day with the last held row's
shares and cost, collects the sell fills from the day after the last held close, and takes the reason from the fill.

The file checks run everywhere; the SQL checks need the scratch Postgres of tests/pg_scratch.py (KAIBOT_TEST_PG; CI and
KAIBOT_TEST_PG_AUTO=1 build one; skipped otherwise)."""

# ruff: noqa: E501  (the SQL lines and the expected rows read best whole)
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from test_tape_multiday_fills_sql import OWNER, PG, _ev, owner, psql  # noqa: F401  (owner: the autouse seed)

ROOT = Path(__file__).resolve().parents[1]
M20 = ROOT / "migrations" / "0020_m7_multiday_dashboard.sql"
M67 = ROOT / "migrations" / "0067_book_closed_intraday_sale.sql"
FN = "public.kb_book_closed(bigint, int)"
needs_pg = pytest.mark.skipif(not PG, reason="set KAIBOT_TEST_PG to a scratch Postgres with migration 0067 applied")


def _code(path: Path) -> str:
    return "\n".join(ln for ln in path.read_text().splitlines() if not ln.lstrip().startswith("--")).lower()


def _fn(path: Path) -> str:
    s = path.read_text()
    i = s.index("create or replace function public.kb_book_closed")
    return s[i:s.index("end $$;", i) + len("end $$;")]


# ---------------------------------------------------------------- the file


def test_0067_is_additive_and_keeps_the_grants():
    s = _code(M67)
    assert not re.search(r"\b(drop|truncate|alter|delete from|insert into|update)\b", s)
    assert re.findall(r"create or replace function (\w+\.\w+)\(", s) == ["public.kb_book_closed"]
    assert "language plpgsql stable security definer set search_path = '' as $$" in s
    assert "if not kaibot.is_owner() then raise exception 'not authorised'" in s
    assert f"revoke all on function {FN} from public, anon;" in s
    assert f"grant execute on function {FN} to authenticated;" in s
    assert " to anon" not in s


def test_only_0067_0121_0122_0125_0132_0133_0136_and_0140_define_it_again_and_0067_answers_0020s_keys():
    later = sorted(p.name for p in (ROOT / "migrations").glob("*.sql")
                   if p.name > M20.name and "function public.kb_book_closed(" in p.read_text())
    assert later == [M67.name, "0121_levels_fills_promotions.sql",  # 0121: only the day of a fill differs
                     "0122_sales_in_parts_and_splits.sql",  # sales in parts: tests/test_audit_loop_7_0122_sql.py
                     "0125_dividend_of_the_sale_day.sql",  # its dividend: tests/test_audit_loop_11_0125_sql.py
                     "0132_a_new_ticker_is_no_sale.sql",  # a stock's name of now: tests/test_audit_loop_28_0132_sql.py
                     "0133_a_limit_that_holds_a_buy_is_said.sql",
                     "0136_the_closed_list_keeps_its_sales.sql",  # rows without shares: tests/test_audit_loop_48_0136_sql.py
                     "0140_two_sales_in_one_session.sql"]  # tests/test_audit_loop_57_0140_sql.py
    keys = lambda p: set(re.findall(r"'(\w+)', (?:h|x|case|coalesce|round)", _fn(p)))  # noqa: E731
    assert keys(M20) <= keys(M67)


# ---------------------------------------------------------------- on a scratch Postgres

DAY = "(:r1, '{s}', 10000, 10000, 10000, 0, 0, 0, 0, 0, 0, 0, 0, '{s}T21:00:00Z')"
POS = "(:r1, '{s}', 'trend_momentum', '{sym}', {q}, {c}, {m}, true, '{o}', 0, null, 'none_by_design')"


def closed(events: list[str], positions: list[tuple], days: list[str], before: str = "") -> list[dict]:
    """Seed one run with its ledger and events in a transaction, call kb_book_closed as the owner, roll back."""
    pos = ",".join(POS.format(s=s, sym=sym, q=q, c=c, m=m, o=o) for s, sym, q, c, m, o in positions)
    out = psql(f"""begin;
      insert into kaibot.run (amount_usd, status) values (100000, 'running') returning id as r1 \\gset
      insert into kaibot.ledger_day (run_id, session, start_equity, close_equity, close_equity_venue, cash, invested,
        realized_venue, pnl_venue, pnl_shadow, gross, overnight, positions, ts) values {",".join(DAY.format(s=d) for d in days)};
      insert into kaibot.ledger_position (run_id, session, strategy, symbol, qty, avg_cost, mark, priced, opened_session,
        dividends, stop_px, stop_state) values {pos};
      {"insert into kaibot.event (ts, run_id, type, payload, hash) values " + ",".join(events) + ";" if events else ""}
      {before}
      set local test.uid = '{OWNER}'; set local role authenticated;
      select coalesce(public.kb_book_closed(:r1), 'null'::jsonb)::text;
      rollback;""").splitlines()
    return json.loads(out[-1])


TSLA_POS = [("2026-12-04", "TSLA", 4, 412.15, 408.0, "2026-12-04"), ("2026-12-07", "TSLA", 0, 0, 359.8, "2026-12-04")]
DAYS = ["2026-12-04", "2026-12-07", "2026-12-08"]
STOP = {"strategy": "trend_momentum", "symbol": "TSLA", "side": "sell", "purpose": "stop"}
TSLA_FILLS = [_ev("2026-12-07 14:31:20+00", {**STOP, "qty": 2, "px": 362.19, "coid": "kb1-trend_momentum-TSLA-20261207-stop-1"}),
              _ev("2026-12-07 14:32:05+00", {**STOP, "qty": 2, "px": 359.80, "coid": "kb1-trend_momentum-TSLA-20261207-stop-2"})]


@needs_pg
def test_tsla_stopped_out_during_the_session_closes_on_its_sale_day_with_its_shares_and_loss():
    [row] = closed(TSLA_FILLS, TSLA_POS, DAYS)
    assert (row["symbol"], row["closed_session"], row["qty"], row["avg_cost"]) == ("TSLA", "2026-12-07", 4, 412.15)
    assert row["exit_px"] == pytest.approx(360.995)
    assert row["pnl_usd"] == -204.62
    assert (row["reason"], row["days_held"]) == ("stop", 3)


@needs_pg
def test_0020s_body_gave_the_audits_wrong_row():
    """The same seed through 0020's function: 0 shares, the next ledger day, no price (what the owner saw)."""
    [row] = closed(TSLA_FILLS, TSLA_POS, DAYS, before=_fn(M20) + "\n")
    assert (row["closed_session"], row["qty"], row["exit_px"], row["pnl_usd"]) == ("2026-12-08", 0, None, None)


@needs_pg
def test_a_sale_at_the_close_still_closes_on_the_next_ledger_day_with_the_decisions_reason():
    pos = [("2026-12-01", "XOM", 20, 150.0, 151.0, "2026-12-01"), ("2026-12-02", "XOM", 20, 150.0, 152.0, "2026-12-01")]
    sell = {"strategy": "trend_momentum", "symbol": "XOM", "side": "sell", "qty": 20, "px": 158.0, "coid": "kb1-trend_momentum-XOM-20261203-sell-1"}
    decision = {"strategy": "trend_momentum", "fill_session": "2026-12-03", "sell": {"XOM": "below_average"}}
    [row] = closed([_ev("2026-12-03 20:55:00+00", sell), _ev("2026-12-02 22:00:00+00", decision, typ="multi_day_decision")],
                   pos, ["2026-12-01", "2026-12-02", "2026-12-03"])
    assert (row["closed_session"], row["qty"], row["exit_px"], row["pnl_usd"], row["reason"]) == ("2026-12-03", 20, 158, 160.0, "below_average")


@needs_pg
def test_a_watchdog_sale_booked_to_the_sleeve_counts_once():
    pos = [("2026-12-04", "AMD", 10, 120.0, 118.0, "2026-12-04"), ("2026-12-07", "AMD", 0, 0, 100.0, "2026-12-04")]
    wd = {"symbol": "AMD", "qty": 10, "px": 100.0, "order_id": "o1", "activity": "a1", "by": "watchdog",
          "client_order_id": "kbwd-AMD-1", "sleeves": {"trend_momentum": 10}, "fees": 0.0}
    other_rule = {**wd, "symbol": "AMD", "sleeves": {"other_rule": 5}, "client_order_id": "kbwd-AMD-2"}
    [row] = closed([_ev("2026-12-07 14:40:00+00", wd, typ="watchdog_close_booked"),
                    _ev("2026-12-07 14:41:00+00", other_rule, typ="watchdog_close_booked")], pos, DAYS)
    assert (row["closed_session"], row["qty"], row["exit_px"], row["pnl_usd"], row["reason"]) == ("2026-12-07", 10, 100, -200.0, "watchdog_close")


@needs_pg
def test_still_owner_only():
    with pytest.raises(AssertionError, match="not authorised"):
        psql(f"set role authenticated; select {FN.split('(')[0]}(1, 5);", uid="00000000-0000-0000-0000-000000000002")
