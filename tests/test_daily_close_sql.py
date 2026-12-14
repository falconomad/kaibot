"""Migration 0076 (#1375): kaibot.daily_close (the data job's split-adjusted closes and 100-day average) and
kb_price_history reading it with 0072's answer shape. The file checks run everywhere; the SQL checks need the scratch
Postgres of tests/pg_scratch.py."""

# ruff: noqa: E501
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from test_tape_multiday_fills_sql import OWNER, PG, owner, psql  # noqa: F401  (owner: the autouse seed)

ROOT = Path(__file__).resolve().parents[1]
M76 = ROOT / "migrations" / "0076_daily_close.sql"
needs_pg = pytest.mark.skipif(not PG, reason="set KAIBOT_TEST_PG to a scratch Postgres with migration 0076 applied")


def _code() -> str:
    return "\n".join(ln for ln in M76.read_text().splitlines() if not ln.lstrip().startswith("--")).lower()


def test_0076_is_additive_and_closed():
    s = _code()
    assert not re.search(r"\b(drop|truncate|delete from)\b", s)
    assert re.findall(r"create table if not exists (\w+\.\w+)", s) == ["kaibot.daily_close"]
    assert "alter table kaibot.daily_close enable row level security;" in s
    assert "revoke all on kaibot.daily_close from public, anon, authenticated;" in s
    assert "grant select, insert, update on kaibot.daily_close to service_role;" in s
    assert "grant execute on function kaibot.daily_close_targets() to service_role;" in s
    assert " to anon" not in s and "to authenticated;" in s  # only kb_price_history, as 0072
    body = s.split("create or replace function public.kb_price_history(")[1].split("end $$;")[0]
    assert body.index("if not kaibot.is_owner() then raise exception 'not authorised'") < body.index("from kaibot.")
    for fn in re.split(r"create or replace function ", s)[1:]:
        head = fn.split("as $$")[0]
        assert "set search_path = ''" in head


DAYS = ["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-07"]


def history(calls: list[str], closes: bool) -> list:
    d = ",".join(f"(:r1, '{s}', 1, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0, '{s}T21:00:00Z')" for s in DAYS)
    p = ",".join(f"(:r1, '{s}', 'trend_momentum', '{sym}', {q}, 100, {m}, true, '2026-12-02', 0, null, 'none_by_design')"
                 for s, sym, q, m in [("2026-12-02", "XOM", 10, 101.5), ("2026-12-03", "XOM", 10, 102.25),
                                      ("2026-12-07", "AMD", 3, 120)])
    rows = ""
    if closes:
        # SPY: all five sessions on the newest basis. XOM: a 2-for-1 went ex on 4 Dec; the night job rewrote
        # 2-7 Dec on the new basis (as of 7 Dec), and an old-basis row of 1 Dec (as of 3 Dec) was left behind
        spy = ",".join(f"('SPY', '{s}', 600, 600, 590, '2026-12-07')" for s in DAYS)
        new = ",".join(f"('XOM', '{s}', {50 + i}, {(100 + 2 * i) if s < '2026-12-04' else 50 + i}, {49 + i}, '2026-12-07')"
                       for i, s in enumerate(DAYS) if i)
        rows = ("insert into kaibot.daily_close (symbol, session, close, raw_close, sma100, adjusted_as_of) values "
                f"{spy}, {new}, ('XOM', '2026-12-01', 200, 200, null, '2026-12-03');")
    sel = "\n".join(f"select coalesce({c}, 'null'::jsonb)::text;" for c in calls)
    out = psql(f"""begin;
      insert into kaibot.run (amount_usd, status) values (10000, 'running') returning id as r1 \\gset
      insert into kaibot.ledger_day (run_id, session, start_equity, close_equity, close_equity_venue, cash, invested,
        realized_venue, pnl_venue, pnl_shadow, gross, overnight, positions, ts) values {d};
      insert into kaibot.ledger_position (run_id, session, strategy, symbol, qty, avg_cost, mark, priced, opened_session,
        dividends, stop_px, stop_state) values {p};
      {rows}
      select kaibot.daily_close_targets()::text;
      set local test.uid = '{OWNER}'; set local role authenticated;
      {sel}
      rollback;""").splitlines()
    return out[-len(calls) - 1:]


@needs_pg
def test_kb_price_history_reads_the_newest_basis_with_the_average():
    targets, *got = history(["public.kb_price_history('xom')", "public.kb_price_history('XOM', 4)",
                             "public.kb_price_history('AMD')"], closes=True)
    assert targets == "{AMD,SPY,XOM}"
    xom, four, amd = (json.loads(x) for x in got)
    assert (xom["source"], xom["adjusted"], xom["from"], xom["to"]) == ("daily_close", True, "2026-12-01", "2026-12-07")
    assert [p["session"] for p in xom["points"]] == DAYS[1:]  # the old-basis row of 1 Dec is not read
    assert xom["points"][0] == {"session": "2026-12-02", "close": 51, "sma100": 50}
    assert xom["complete"] is False and "4 of the last 90 sessions" in xom["missing"]
    assert (four["complete"], four["missing"], len(four["points"])) == (True, None, 4)
    # AMD is held but the job wrote no row for it yet: 0072's answer from the ledger's marks
    assert (amd["source"], amd["points"]) == ("ledger_marks", [{"session": "2026-12-07", "close": 120, "sma100": None}])


@needs_pg
def test_without_rows_the_answer_is_0072s():
    _, xom = history(["public.kb_price_history('XOM')"], closes=False)
    xom = json.loads(xom)
    assert (xom["source"], xom["complete"], xom["adjusted"]) == ("ledger_marks", False, False)
    assert "#1375" in xom["missing"]


@needs_pg
def test_closed_to_the_api_roles():
    for role in ("anon", "authenticated"):
        with pytest.raises(AssertionError, match="permission denied"):
            psql(f"set role {role}; select count(*) from kaibot.daily_close;")
        with pytest.raises(AssertionError, match="permission denied"):
            psql(f"set role {role}; select kaibot.daily_close_targets();")
    assert psql("select has_table_privilege('service_role', 'kaibot.daily_close', 'insert');") == "t"
