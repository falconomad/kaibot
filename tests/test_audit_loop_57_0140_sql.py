"""Migration 0140 (audit loop, R57-WEB-2): a part sale and the sale of the rest in one session show the exact result on Closed and Activity."""

# ruff: noqa: E501  (the SQL reads best whole)
from __future__ import annotations

from pathlib import Path

from test_book_closed_intraday_sale_sql import closed
from test_run_profiles_sql import needs_pg
from test_tape_multiday_fills_sql import _ev, owner  # noqa: F401  (owner: the autouse seed)

FILE = Path(__file__).resolve().parents[1] / "migrations" / "0140_two_sales_in_one_session.sql"
RULE, DAY = "trend_momentum", "2026-12-09"
HELD = [("2026-12-08", "JPM", 4, 470.51, 440.0, "2026-12-01"), (DAY, "JPM", 0, 0, 439.15, "2026-12-01")]


def sale(at: str, qty: float, px: float, purpose: str) -> str:
    return _ev(f"{DAY} {at}+00", {"strategy": RULE, "symbol": "JPM", "side": "sell", "purpose": purpose, "qty": qty, "px": px, "coid": f"kb1-{RULE}-JPM-20261209-{purpose}-1"})


HALF, REST = sale("20:50:20", 2, 438.50, "half_stop"), sale("20:55:20", 2, 439.15, "flatten")
SOLD = _ev(f"{DAY} 20:55:21+00", {"keys": [f"{RULE}|JPM"], "symbol": "JPM", "px": 439.15, "reason": "flatten"}, typ="multi_day_sold")


def one(*events: str) -> tuple:
    [r] = closed(list(events), HELD, ["2026-12-08", DAY])
    return r["qty"], r["pnl_usd"], [s["pnl_usd"] for s in r["sales"]]


@needs_pg
def test_two_sales_of_one_session_add_up_with_the_engines_second_record():
    assert one(HALF, REST) == one(HALF, REST, SOLD) == (4, -126.74, [-64.02, -62.72])


@needs_pg
def test_without_a_fill_the_engines_record_still_gives_the_price():
    assert one(SOLD)[:2] == (4, round(4 * (439.15 - 470.51), 2))


def test_the_file_changes_one_function_and_no_rights():
    text = FILE.read_text().lower()
    assert "if lvl > 140 then" in text and "0140 needs 0139" in text and text.rstrip().endswith("commit;")
    assert not any(w in text for w in ("delete from", "drop ", "truncate", "alter ", "grant ", "revoke "))
    assert text.count("create or replace function") == 1
