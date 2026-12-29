"""Migration 0141 (audit loop, round 63): a stock keeps its sector under a new ticker until the next decision (R63-WEB-1), and the
notification of a sale on the day of a split counts the cost of a new share."""

# ruff: noqa: E501  (the SQL and the expected texts read best whole)
from __future__ import annotations

import copy
from pathlib import Path

import pytest
from test_audit_loop_28_0132_sql import BOOK, ask
from test_notifications_run_0124_sql import DAY, RULE, ev, fill, told
from test_push_notifications_sql import needs_pg, owner  # noqa: F401  (the fixture that seeds the owner)
from ticker_change_rows import engine_rows, rows_sql

FILE = Path(__file__).resolve().parents[1] / "migrations" / "0141_a_new_ticker_keeps_its_sector.sql"


@needs_pg
@pytest.mark.parametrize(("forced", "name"), [((), "B"), ((("ca_rename", "B|2026-08-05", "BN"),), "BN"), ((("ca_stock_merger", "B|2026-08-05", "BQ:0.35"),), "BQ")])
def test_a_stock_keeps_its_sector_under_its_new_name_until_the_next_decision(forced, name):
    rows = copy.deepcopy(engine_rows((("B", "C"), None, None), *forced))
    for e in rows["event"]:
        if e["type"] == "multi_day_decision":
            e["payload"] = {**e["payload"], "sectors": {"B": "Energy", "C": "Utilities"}, "sell_when": {"B": {"rank": 15}, "C": {"rank": 15}}}
    [book] = ask(rows_sql(rows), BOOK, run=str(rows["run"][-1]["id"]))
    got = {p["symbol"]: (p["sector"], p["sell_when"]) for p in book["positions"] if p["qty"] > 0}
    assert got == {name: ("Energy", {"rank": 15}), "C": ("Utilities", {"rank": 15})}


HELD = (f"insert into kaibot.ledger_position (run_id, session, strategy, symbol, qty, avg_cost, mark, priced, stop_state) values (:r1, '2026-12-29', '{RULE}', 'KO', 1, 27, 27, true, 'none_by_design');")


def split(ratio: object, ts: str = f"{DAY} 14:31:00+00", sym: str = "KO") -> str:
    return ev(ts, "split_booked", {"symbol": sym, "ex_date": DAY, "ratio": ratio})


def sold(*steps: str) -> tuple[str, str]:
    [m] = [m for m in told(HELD, *steps, fill("KO", "sell"), f"select kaibot.notify_tick('{DAY} 21:22:00+00');") if m["category"] == "order"]
    return m["title"], m["body"]


@needs_pg
def test_a_sale_on_the_day_of_a_split_counts_the_cost_of_a_new_share():
    title, body = sold(split(3))
    assert "+$2.00" in title and "bought at $9.00 on average" in body
    title, body = sold(split(0.1))
    assert "−$520.00" in title and "bought at $270.00 on average" in body


@needs_pg
@pytest.mark.parametrize("step", [split(3, "2026-12-29 14:31:00+00"), split(3, sym="PEP"), split(None), split(3, f"{DAY} 20:59:00+00"), "select 1;"])
def test_without_a_split_of_that_stock_booked_before_the_sale_that_day_nothing_changes(step):
    title, body = sold(step)
    assert "−$34.00" in title and "bought at $27.00 on average" in body


def test_the_file_changes_two_functions_and_no_rights():
    text = FILE.read_text().lower()
    assert "if lvl > 141 then" in text and "0141 needs 0140" in text and text.rstrip().endswith("commit;")
    assert not any(w in text for w in ("delete from", "drop ", "truncate", "alter ", "grant ", "revoke "))
    assert text.count("create or replace function") == 2
