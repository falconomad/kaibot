"""Migration 0135 (audit loop, R47-WEB-1): a stock bought and sold in the same session has its right result, in the sale's notification and
in kb_results. The case: 8 AVGO held, 1 more bought at the weekly orders of 15:50 New York, all sold at 15:52 ("Sell everything"); COST bought
new that day, with an older holding that had ended the week before."""

# ruff: noqa: E501  (the SQL reads best whole)
from __future__ import annotations

import json
from pathlib import Path

import pytest
from test_audit_loop_7_0122_sql import _split, _statement
from test_run_profiles_sql import needs_pg, psql
from test_tape_multiday_fills_sql import _ev, owner  # noqa: F401  (owner: the autouse seed)

FILE = Path(__file__).resolve().parents[1] / "migrations" / "0135_bought_and_sold_the_same_day.sql"
RULE, DAY, LAST = "trend_momentum", "2026-12-30", "2026-12-29"
HELD = [("2026-12-23", "COST", 4, 905.33), ("2026-12-24", "COST", 0, 905.33), (LAST, "AVGO", 8, 383.22)]


def _held(rows, run: str = ":r1") -> str:
    return ("insert into kaibot.ledger_position (run_id, session, strategy, symbol, qty, avg_cost, mark, priced, opened_session, dividends, stop_state) values "
            + ",".join(f"({run}, '{s}', '{RULE}', '{y}', {q}, {c}, {c}, true, '2026-12-09', 0, 'none_by_design')" for s, y, q, c in rows) + ";")


def _fill(sym: str, side: str, qty, px, at: str) -> str:
    return _ev(f"{DAY} {at}+00", {"strategy": RULE, "symbol": sym, "side": side, "qty": qty, "px": px, "session": DAY, "ts": f"{DAY}T{at}Z",
                                  "coid": f"kb1-{RULE}-{sym}-20261230-{side}-1", "purpose": "flatten" if side == "sell" else side})


BOUGHT = [_fill("AVGO", "buy", 1, 436.35, "20:50:10"), _fill("COST", "buy", 3, 889.29, "20:50:11")]
SOLD = [_fill("AVGO", "sell", 9, 436.32, "20:52:10"), _fill("COST", "sell", 3, 889.63, "20:52:11")]


def _results(events, held=HELD):
    days = [(d, 10000, 10000, 9000, 0, 0, 0.1) for d in ("2026-12-23", "2026-12-24", LAST, DAY)]
    [res] = _statement(["public.kb_results(:r1)"], days=days, events=events, before=_held(held))
    return {(s["symbol"], s["qty"]): (s["pnl_usd"], s["avg_cost"]) for w in res["weeks"] for s in w["sales"]}


@needs_pg
def test_kb_results_counts_what_was_bought_minutes_before():
    avgo = round((8 * 383.22 + 436.35) / 9, 4)
    assert _results([*BOUGHT, *SOLD]) == {("AVGO", 9): (round((436.32 - avgo) * 9, 2), avgo), ("COST", 3): (1.02, 889.29)}
    # without a buy that day, and with one that came after the sale: as before
    assert _results(SOLD[:1])[("AVGO", 9)] == (477.9, 383.22)
    late = [_fill("AVGO", "sell", 8, 436.32, "15:00:00"), _fill("AVGO", "buy", 1, 436.35, "20:50:10")]
    assert _results(late)[("AVGO", 8)] == (424.8, 383.22)


@needs_pg
def test_kb_results_through_a_split_of_the_same_day():
    held = [(LAST, "AVGO", 4, 766.44)]  # 2 for 1 on the day: 8 at 383.22
    avgo = round((8 * 383.22 + 436.35) / 9, 4)
    assert _results([_split("AVGO", DAY, 2.0), BOUGHT[0], SOLD[0]], held)[("AVGO", 9)] == (round((436.32 - avgo) * 9, 2), avgo)


def _said(orders: list[tuple], held=HELD, run: str = "(select max(id) from kaibot.run)") -> str:
    """The words of the last order: (symbol, side, shares, value, time)."""
    rows = ",".join(f"('{RULE}', '{DAY}', '{y}', '{side}', {run}, '{side}', '{{c}}', {q}, {v}, '{DAY} {at}+00', {q})" for y, side, q, v, at in orders)
    sym, side = orders[-1][:2]
    out = psql("begin; insert into kaibot.run (amount_usd, status) values (20000, 'running') returning id as r1 \\gset\n"
               + "insert into kaibot.ledger_day (run_id, session, start_equity, close_equity, close_equity_venue, cash, invested, realized_venue, pnl_venue, pnl_shadow, gross, overnight, positions, ts) values "
               + ",".join(f"(:r1, '{d}', 1, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0, '{d} 21:20:00+00')" for d in ("2026-12-23", "2026-12-24", LAST)) + ";" + _held(held)
               + f"insert into kaibot.notify_order (strategy, session, symbol, side, run_id, purpose, coids, filled, value, last_fill_ts, ordered) values {rows};"
               + f"select to_jsonb(x) from kaibot.notify_order o cross join lateral kaibot.notify_order_text(o, 'Europe/Berlin') x where o.symbol = '{sym}' and o.side = '{side}' and o.session = '{DAY}'; rollback;", role=None)
    said = json.loads(next(x for x in out.stdout.splitlines() if x.startswith("{")))
    return f"{said['title']} {said['body']}"


@needs_pg
def test_the_notification_of_the_sale():
    buy, sale = ("AVGO", "buy", 1, 436.35, "20:50:10"), ("AVGO", "sell", 9, 9 * 436.32, "20:52:10")
    assert "424.77" in _said([buy, sale]) and "389.12" in _said([buy, sale])
    assert "477.90" in _said([sale])  # no buy that day: as before
    assert "424.80" in _said([("AVGO", "buy", 1, 436.35, "20:50:10"), ("AVGO", "sell", 8, 8 * 436.32, "15:00:00")])  # bought again after the sale
    cost = _said([("COST", "buy", 3, 3 * 889.29, "20:50:11"), ("COST", "sell", 3, 3 * 889.63, "20:52:11")])
    assert "1.02" in cost and "905.33" not in cost


def test_the_file_changes_two_functions_and_no_rights():
    text = FILE.read_text().lower()
    assert "if lvl > 135 then" in text and text.rstrip().endswith("commit;")
    assert not any(w in text for w in ("delete from", "drop ", "truncate", "alter "))
    assert text.count("create or replace function") == 2


@needs_pg
def test_it_refuses_a_database_without_0134():
    old = (FILE.parent / "0124_notifications_know_their_run.sql").read_text()
    i = old.index("create or replace function kaibot.notify_run_state(")
    guard = FILE.read_text().split("-- ---------- 1)")[0].split("begin;", 1)[1]
    psql("begin;" + guard + "rollback;", role=None)
    with pytest.raises(AssertionError, match="0135 needs 0134"):
        psql("begin;" + old[i:old.index("end $$;", i) + 7] + guard + "rollback;", role=None)
