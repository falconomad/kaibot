"""Migration 0071 (#1354, from the charts design #1331): kb_price_history, one stock's closes from the ledger's marks.

The database holds a close only for the sessions a run held the stock (ledger_position.mark); the rest is #1375
(team:data). The file checks run everywhere; the SQL checks need the scratch Postgres of tests/pg_scratch.py."""

# ruff: noqa: E501
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from test_tape_multiday_fills_sql import OWNER, PG, owner, psql  # noqa: F401  (owner: the autouse seed)

ROOT = Path(__file__).resolve().parents[1]
M71 = ROOT / "migrations" / "0071_price_history.sql"
FN = "public.kb_price_history(text, int)"
needs_pg = pytest.mark.skipif(not PG, reason="set KAIBOT_TEST_PG to a scratch Postgres with migration 0071 applied")


def test_0071_is_additive_and_owner_only():
    s = "\n".join(ln for ln in M71.read_text().splitlines() if not ln.lstrip().startswith("--")).lower()
    assert not re.search(r"\b(drop|truncate|alter|delete from|insert into|update|create table)\b", s)
    assert re.findall(r"create or replace function (\w+\.\w+)\(", s) == ["public.kb_price_history"]
    assert "language plpgsql stable security definer set search_path = '' as $$" in s
    assert "if not kaibot.is_owner() then raise exception 'not authorised'" in s
    assert f"revoke all on function {FN} from public, anon;" in s and f"grant execute on function {FN} to authenticated;" in s
    assert "#1375" in s


DAYS = ["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-07"]


def history(calls: list[str]) -> list:
    d = ",".join(f"(:r1, '{s}', 1, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0, '{s}T21:00:00Z')" for s in DAYS)
    # XOM held 2-4 Dec (a mark on 4 Dec that is not priced), AMD on 7 Dec only; 8 Dec has no closed ledger day
    p = ",".join(f"(:r1, '{s}', 'trend_momentum', '{sym}', {q}, 100, {m}, {pr}, '2026-12-02', 0, null, 'none_by_design')"
                 for s, sym, q, m, pr in [("2026-12-02", "XOM", 10, 101.5, "true"), ("2026-12-03", "XOM", 10, 102.25, "true"),
                                          ("2026-12-04", "XOM", 10, 102.25, "false"), ("2026-12-07", "AMD", 3, 120, "true"),
                                          ("2026-12-08", "XOM", 10, 99, "true")])
    sel = "\n".join(f"select coalesce({c}, 'null'::jsonb)::text;" for c in calls)
    out = psql(f"""begin;
      insert into kaibot.run (amount_usd, status) values (10000, 'running') returning id as r1 \\gset
      insert into kaibot.ledger_day (run_id, session, start_equity, close_equity, close_equity_venue, cash, invested,
        realized_venue, pnl_venue, pnl_shadow, gross, overnight, positions, ts) values {d};
      insert into kaibot.ledger_position (run_id, session, strategy, symbol, qty, avg_cost, mark, priced, opened_session,
        dividends, stop_px, stop_state) values {p};
      set local test.uid = '{OWNER}'; set local role authenticated;
      {sel}
      rollback;""").splitlines()
    return [json.loads(x) for x in out[-len(calls):]]


@needs_pg
def test_the_closes_of_the_held_sessions_oldest_first_and_what_is_missing():
    xom, short, never, blank = history(["public.kb_price_history(' xom ')", "public.kb_price_history('XOM', 2)",
                                        "public.kb_price_history('TSLA')", "public.kb_price_history('')"])
    assert (xom["symbol"], xom["held"], xom["from"], xom["to"], xom["complete"], xom["adjusted"]) == ("XOM", True, "2026-12-01", "2026-12-07", False, False)
    assert xom["points"] == [{"session": "2026-12-02", "close": 101.5, "sma100": None},
                             {"session": "2026-12-03", "close": 102.25, "sma100": None}]  # unpriced and unclosed days left out
    assert "#1375" in xom["missing"] and "2 of the last 5 sessions" in xom["missing"]
    assert (short["from"], short["points"]) == ("2026-12-04", [])
    assert (never["held"], never["points"]) == (False, [])
    assert blank is None


@needs_pg
def test_owner_only():
    with pytest.raises(AssertionError, match="not authorised"):
        psql("set role authenticated; select public.kb_price_history('XOM');", uid="00000000-0000-0000-0000-000000000002")
