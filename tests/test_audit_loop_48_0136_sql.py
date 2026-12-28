"""Migration 0136 (audit loop, R48-WEB-1): the rows that a paused week leaves in the ledger (a buy planned again every session and never
made: no shares) no longer count among the 50 newest holdings of the closed list. And the review of 0135: a buy before a split of the same day,
and a fill that names no run."""

# ruff: noqa: E501  (the SQL reads best whole)
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

from test_audit_loop_7_0122_sql import _sell, _split
from test_audit_loop_47_0135_sql import DAY, LAST, SOLD, _fill, _results, _said
from test_book_closed_intraday_sale_sql import closed
from test_run_profiles_sql import needs_pg
from test_tape_multiday_fills_sql import owner  # noqa: F401  (owner: the autouse seed)

MIG = Path(__file__).resolve().parents[1] / "migrations"
FILE = MIG / "0136_the_closed_list_keeps_its_sales.sql"


@needs_pg
def test_weeks_of_planned_buys_do_not_push_the_sales_out():
    days = [str(date(2026, 12, 8) + timedelta(days=i)) for i in range(20)]
    held = [(days[0], "KO", 2, 60.0, 61, "2026-12-01"), (days[1], "KO", 0, 60.0, 62, "2026-12-01")]
    sale = [_sell("KO", days[1], 2, 62.0)]
    want = closed(sale, held, days)
    assert [(r["symbol"], r["qty"], r["pnl_usd"]) for r in want] == [("KO", 2, 4)]
    # 17 sessions with four buys planned each and none made: 68 rows, all newer than the sale
    planned = [(d, s, 0, 10.0, 10.0, d) for d in days[2:19] for s in ("NEE", "XOM", "PFE", "COST")]
    assert closed(sale, held + planned, days) == want


@needs_pg
def test_a_buy_before_a_split_of_the_same_day_counts_in_the_shares_of_the_sale():
    held = [(LAST, "AVGO", 4, 766.44)]  # 2 for 1 on the day: 8 at 383.22; one more bought before it at 872.70, so 2 at 436.35
    early = _fill("AVGO", "buy", 1, 872.70, "14:30:00")
    avgo = round((8 * 383.22 + 872.70) / 10, 4)
    assert _results([early, _split("AVGO", DAY, 2.0), _fill("AVGO", "sell", 10, 436.32, "20:52:10")], held)[("AVGO", 10)] == (round((436.32 - avgo) * 10, 2), avgo)
    # another stock's split changes nothing
    assert _results([_fill("AVGO", "buy", 1, 436.35, "14:30:00"), _split("KO", DAY, 2.0), SOLD[0]])[("AVGO", 9)][0] == 424.77


@needs_pg
def test_a_fill_that_names_no_run_counts_the_shares_held_too():
    buy, sale = ("AVGO", "buy", 1, 436.35, "20:50:10"), ("AVGO", "sell", 9, 9 * 436.32, "20:52:10")
    assert "424.77" in _said([buy, sale], run="null")


def test_the_file_changes_three_functions_and_no_rights():
    text = FILE.read_text().lower()
    assert "if lvl > 136 then" in text and text.rstrip().endswith("commit;")
    assert not any(w in text for w in ("delete from", "drop ", "truncate", "alter ", "grant ", "revoke "))
    assert text.count("create or replace function") == 3
