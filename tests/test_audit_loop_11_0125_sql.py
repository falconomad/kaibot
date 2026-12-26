"""Migration 0125 (audit loop, R11-APP-3): a stock sold on its ex-dividend day keeps that dividend in the closed list and in
Results. The SQL checks need KAIBOT_TEST_PG (CI builds it), never Supabase."""

# ruff: noqa: E501  (the SQL and the expected rows read best whole)
from __future__ import annotations

import re

import pytest
from test_audit_loop_7_0122_sql import FILE as M122
from test_audit_loop_7_0122_sql import _fn
from test_book_closed_intraday_sale_sql import closed
from test_run_profiles_sql import ROOT, needs_pg, psql
from test_tape_multiday_fills_sql import _ev, owner  # noqa: F401  (owner: the autouse seed)
from test_tracking_statement_sql import _statement

FILE = ROOT / "migrations" / "0125_dividend_of_the_sale_day.sql"

# the engine's own rows (SimBroker): GOOGL bought on 9 Dec, $0.83 a share booked in the morning of its ex-date, Wed 16 Dec, and
# sold at that day's close. No buy was planned that day, so the engine wrote no row of that day for it.
DAYS = ["2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17"]
GOOGL = [("2026-12-14", "GOOGL", 2, 204.6399, 201.1023, "2026-12-09"), ("2026-12-15", "GOOGL", 2, 204.6399, 207.4734, "2026-12-09")]
SOLD_ROW = ("2026-12-16", "GOOGL", 0, 204.6399, 207.4734, "2026-12-09")  # with a buy planned that day it wrote this one too


def _div(ts="2026-12-16 14:31:07+00", cash=1.66, sym="GOOGL", **kw) -> str:
    return _ev(ts, {"symbol": sym, "ex_date": ts[:10], "ref": f"exdiv:{sym}:{ts[:10]}", "ratio": None, "cash": cash, "note": None, **kw}, typ="dividend_booked")


def _sale(qty=2, sym="GOOGL", ts="2026-12-16 20:51:07+00", rule="trend_momentum", px=211.77173433794434) -> str:
    return _ev(ts, {"strategy": rule, "symbol": sym, "side": "sell", "qty": qty, "px": px, "purpose": "sell",
                    "coid": f"kb3-{rule}-{sym}-{ts[:10].replace('-', '')}-sell-1", "ts": f"{ts[:10]}T20:50:00+00:00"})


def results(events, positions, call="public.kb_results(:r1)", before="", divs=0) -> dict:
    days = [("2026-12-14", 10006.53, 9994.65, 7364.32, 0, 0, 0.26), ("2026-12-15", 9994.65, 10018.38, 7364.32, 0, 0, 0.26),
            ("2026-12-16", 10018.38, 10021.33, 7789.51, 14.25, 1.66, 0.22), ("2026-12-17", 10021.33, 10002.45, 7789.51, 0, 0, 0.22)]
    rows = ("insert into kaibot.ledger_position (run_id, session, strategy, symbol, qty, avg_cost, mark, priced, opened_session, dividends, "
            "stop_state) values " + ",".join(f"(:r1, '{s}', 'trend_momentum', '{y}', {q}, {c}, {m}, true, '{o}', {d}, 'none_by_design')"
                                              for (s, y, q, c, m, o), d in ((p, divs if p == SOLD_ROW else 0) for p in positions)) + ";")
    [res] = _statement([call], days=days, events=events, before=rows + before)
    return next(s for s in res["stocks"] if s["symbol"] == "GOOGL")


# ---------------------------------------------------------------- the file


def test_the_file_only_replaces_two_functions_and_only_adds_the_dividend():
    text = FILE.read_text().lower()
    assert "if lvl > 125 then" in text and text.rstrip().endswith("commit;")
    # Supabase's connector asks the owner about these words wherever they stand, also in a comment or a body
    assert not re.search(r"\b(delete|drop|truncate|alter|grant|revoke|insert|update)\b", text)
    assert re.findall(r"create or replace function ([\w.]+)\(", text) == ["public.kb_book_closed", "public.kb_results"]
    for fn in ("kb_book_closed", "kb_results"):
        old, new = _fn(M122, fn).splitlines(), _fn(FILE, fn).splitlines()
        gone = [ln for ln in old if ln not in new]
        assert len(gone) == 1 and re.search(r"dividends|last_div", gone[0]), gone  # the one line that names the dividends


@needs_pg
def test_it_refuses_a_database_without_0122_and_the_rights_are_as_they_were():
    guard = FILE.read_text().split("-- 0122's body")[0].split("begin;", 1)[1]
    psql("begin;" + guard + "rollback;", role=None)
    with pytest.raises(AssertionError, match="0125 needs 0122"):
        psql("begin;" + _fn(ROOT / "migrations" / "0121_levels_fills_promotions.sql", "kb_results") + guard + "rollback;", role=None)
    for sig in ("kb_book_closed(bigint, int)", "kb_results(bigint, date, date)"):
        got = psql(f"select has_function_privilege('anon', 'public.{sig}', 'execute'), "
                   f"has_function_privilege('authenticated', 'public.{sig}', 'execute');", role=None).stdout.strip()
        assert got == "f|t", sig


# ---------------------------------------------------------------- the dividend of the sale's day


@needs_pg
def test_a_stock_sold_on_its_ex_day_has_its_dividend():
    ev = [_div(), _sale()]
    [row] = closed(ev, GOOGL, DAYS)
    assert (row["closed_session"], row["qty"], row["pnl_usd"], row["dividends"]) == ("2026-12-16", 2, 14.26, 1.66)
    [old] = closed(ev, GOOGL, DAYS, before=_fn(M122, "kb_book_closed"))
    assert {**old, "dividends": 1.66} == row and old["dividends"] == 0  # what the audit saw; nothing else differs
    got, was = results(ev, GOOGL), results(ev, GOOGL, before=_fn(M122, "kb_results"))
    assert (got["dividends"], was["dividends"]) == (1.66, 0)
    assert got["contribution_usd"] == pytest.approx(was["contribution_usd"] + 1.66)
    assert {k for k in got if got[k] != was[k]} == {"dividends", "contribution_usd"}


@needs_pg
@pytest.mark.parametrize(("start", "end", "want"), [("2026-12-16", None, 1.66), ("2026-12-16", "2026-12-16", 1.66), (None, "2026-12-15", 0)])
def test_results_of_a_part_of_the_run_count_it_in_the_days_of_the_sale(start, end, want):
    d = lambda x: f"'{x}'" if x else "null"  # noqa: E731
    assert results([_div(), _sale()], GOOGL, f"public.kb_results(:r1, {d(start)}, {d(end)})")["dividends"] == want


@needs_pg
def test_a_row_of_the_sale_day_that_has_the_dividend_is_not_counted_twice():
    """On a day with a buy too, the engine writes the rows before the send: the sold stock's last row has the dividend."""
    told = "update kaibot.ledger_position set dividends = 1.66 where session = '2026-12-16';"
    assert closed([_div(), _sale()], [*GOOGL, SOLD_ROW], DAYS, told)[0]["dividends"] == 1.66
    assert closed([_div(), _sale()], [*GOOGL, SOLD_ROW], DAYS)[0]["dividends"] == 1.66  # written before the dividend was booked
    assert results([_div(), _sale()], [*GOOGL, SOLD_ROW], divs=1.66)["dividends"] == 1.66
    assert results([_div(), _sale()], [*GOOGL, SOLD_ROW])["dividends"] == 1.66


@needs_pg
def test_dividends_that_are_not_the_sold_holdings_stay_out():
    held = [*GOOGL, ("2026-12-16", "GOOGL", 1, 204.6399, 210, "2026-12-09"), ("2026-12-17", "GOOGL", 1, 204.6399, 210, "2026-12-09")]
    known = "update kaibot.ledger_position set dividends = 1.66 where session >= '2026-12-16';"
    assert closed([_div(), _sale(1)], held, DAYS, known) == []  # one of two sold: the next rows carry it
    assert results([_div(), _sale(1)], held)["dividends"] == 0  # (rows without it: nothing is added beside them)
    # an earlier dividend is in the rows; one of another stock, one without an amount, and one that came after the sale
    early = "update kaibot.ledger_position set dividends = 3 where symbol = 'GOOGL';"
    after = _div("2026-12-16 21:30:00+00", 9, note="paid for shares no longer held (no ex-date accrual)")
    noise = [_div("2026-12-15 14:31:07+00", 3), _div(sym="KO"), _div(cash=None), after, _div("2026-12-17 14:31:07+00", 7)]
    assert closed([*noise, _sale()], GOOGL, DAYS, early)[0]["dividends"] == 3
    assert closed([*noise, _div(), _sale()], GOOGL, DAYS, early)[0]["dividends"] == 4.66


@needs_pg
def test_two_rules_that_held_it_share_it_by_their_shares():
    other = ("insert into kaibot.ledger_position (run_id, session, strategy, symbol, qty, avg_cost, mark, priced, opened_session, dividends, stop_state) "
             "values (:r1, '2026-12-15', 'other_rule', 'GOOGL', 6, 200, 207, true, '2026-12-10', 0, 'none_by_design'){more};")
    ev = [_div(cash=6.64), _sale(), _sale(6, rule="other_rule")]
    got = {r["rule"]: r["dividends"] for r in closed(ev, GOOGL, DAYS, other.format(more=""))}
    assert got == {"trend_momentum": 1.66, "other_rule": 4.98}
    keeps = ", (:r1, '2026-12-16', 'other_rule', 'GOOGL', 6, 200, 207, true, '2026-12-10', 4.98, 'none_by_design'), (:r1, '2026-12-17', 'other_rule', 'GOOGL', 6, 200, 207, true, '2026-12-10', 4.98, 'none_by_design')"
    [one] = closed(ev[:2], GOOGL, DAYS, other.format(more=keeps))
    assert (one["rule"], one["dividends"]) == ("trend_momentum", 1.66)
