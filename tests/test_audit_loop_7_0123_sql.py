"""Migration 0123 (audit loop, R7-APP-2 and R7-APP-3): a stock sold in parts, or on the day its split takes effect. The file
checks need nothing; the SQL checks need KAIBOT_TEST_PG (CI builds it), never Supabase."""

# ruff: noqa: E501  (the SQL and the expected rows read best whole)
from __future__ import annotations

import re

import pytest
from test_book_closed_intraday_sale_sql import closed
from test_run_profiles_sql import ROOT, needs_pg, psql
from test_tape_multiday_fills_sql import _ev, owner  # noqa: F401  (owner: the autouse seed)
from test_tracking_statement_sql import _statement

FILE = ROOT / "migrations" / "0123_sales_in_parts_and_splits.sql"
M121 = ROOT / "migrations" / "0121_levels_fills_promotions.sql"


def _fn(path, name: str) -> str:
    s = path.read_text()
    i = s.index(f"create or replace function public.{name}(")
    return s[i:s.index("end $$;", i) + len("end $$;")] + "\n"


# ---------------------------------------------------------------- the file


def test_the_file_only_replaces_two_functions_and_keeps_their_signatures():
    text = FILE.read_text().lower()
    assert "if lvl > 123 then" in text and text.rstrip().endswith("commit;")
    # Supabase's connector asks the owner about these words wherever they stand, also in a comment or a body
    assert not re.search(r"\b(delete|drop|truncate|alter|grant|revoke|insert|update)\b", text)
    assert re.findall(r"create or replace function ([\w.]+)\(", text) == ["public.kb_book_closed", "public.kb_results"]
    for fn in ("kb_book_closed", "kb_results"):
        head = _fn(M121, fn).split("$$")[0]
        assert head in FILE.read_text() and "security definer set search_path = ''" in head


@needs_pg
def test_it_refuses_a_database_without_0121_and_the_rights_are_as_they_were():
    guard = FILE.read_text().split("-- 0121's body")[0].split("begin;", 1)[1]
    psql("begin;" + guard + "rollback;", role=None)
    old = (ROOT / "migrations" / "0067_book_closed_intraday_sale.sql").read_text()
    i = old.index("create or replace function public.kb_book_closed")
    with pytest.raises(AssertionError, match="0123 needs 0121"):
        psql("begin;" + old[i:old.index("end $$;", i) + 7] + guard + "rollback;", role=None)
    for sig in ("kb_book_closed(bigint, int)", "kb_results(bigint, date, date)"):
        got = psql(f"select has_function_privilege('anon', 'public.{sig}', 'execute'), "
                   f"has_function_privilege('authenticated', 'public.{sig}', 'execute');", role=None).stdout.strip()
        assert got == "f|t", sig


# ---------------------------------------------------------------- R7-APP-2: sold in parts

TM = {"strategy": "trend_momentum"}


def _sell(sym, day, qty, px, n=1, **kw):
    return _ev(f"{day} 20:51:07+00", {**TM, "symbol": sym, "side": "sell", "qty": qty, "px": px, "purpose": "sell",
                                      "coid": f"kb1-trend_momentum-{sym}-{day.replace('-', '')}-sell-{n}", "ts": f"{day}T20:50:00Z", **kw})


def _buy(sym, day, qty, px, at="20:51:07"):
    return _ev(f"{day} {at}+00", {**TM, "symbol": sym, "side": "buy", "qty": qty, "px": px, "coid": f"b-{sym}-{day}", "purpose": "buy"})


def _split(sym, day, ratio, **kw):
    return _ev(f"{day} 14:31:07+00", {"symbol": sym, "ex_date": day, "ref": f"split:{sym}:{day}:{ratio}", "ratio": ratio, "cash": 0.0, **kw},
               typ="split_booked")


# the auditor's JPM (state s-wk): 2 shares at $230.263, a $3.00 dividend, one sold on 9 Dec and one on 10 Dec
DAYS = ["2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11"]
JPM = [("2026-12-08", "JPM", 2, 230.263, 229, "2026-11-18"), ("2026-12-09", "JPM", 1, 230.263, 227, "2026-11-18"),
       ("2026-12-10", "JPM", 0, 230.263, 232, "2026-11-18")]
JPM_SALES = [_sell("JPM", "2026-12-09", 1, 226.83766895715473), _sell("JPM", "2026-12-10", 1, 232.03232980755016)]
DIV = "update kaibot.ledger_position set dividends = 3 where symbol = 'JPM';"


@needs_pg
def test_a_stock_sold_on_two_days_is_one_row_with_both_sales():
    [row] = closed(JPM_SALES, JPM, DAYS, DIV)
    assert (row["closed_session"], row["qty"], row["avg_cost"], row["dividends"]) == ("2026-12-10", 2, 230.263, 3)
    assert row["exit_px"] == pytest.approx((226.837669 + 232.03233) / 2)
    assert row["pnl_usd"] == -1.66  # with the dividends +$1.34, as Results says
    assert [(s["session"], s["qty"], s["pnl_usd"]) for s in row["sales"]] == [("2026-12-09", 1, -3.43), ("2026-12-10", 1, 1.77)]
    assert [s["coid"][-15:] for s in row["sales"]] == ["20261209-sell-1", "20261210-sell-1"]


@needs_pg
def test_0121s_body_gave_the_audits_wrong_row():
    [row] = closed(JPM_SALES, JPM, DAYS, DIV + _fn(M121, "kb_book_closed"))
    assert (row["qty"], row["pnl_usd"], row["dividends"]) == (1, 1.77, 3)


@needs_pg
def test_the_reason_and_the_price_of_the_last_part_stay_its_own():
    half = _sell("JPM", "2026-12-09", 1, 260.0, reason="half_profit")
    stop = _sell("JPM", "2026-12-10", 1, 220.0, reason="stop_loss")
    [row] = closed([half, stop], JPM, DAYS)
    assert (row["qty"], row["pnl_usd"], row["reason"]) == (2, 19.48, "stop_loss")
    # one part of it sold by the watchdog: it counts too, by its own order id
    wd = _ev("2026-12-09 15:00:00+00", {"symbol": "JPM", "qty": 1, "px": 260.0, "client_order_id": "kbwd-JPM-1", "sleeves": {"trend_momentum": 1}},
             typ="watchdog_close_booked")
    [row] = closed([wd, stop], JPM, DAYS)
    assert (row["qty"], row["pnl_usd"], [s["coid"] for s in row["sales"]][0]) == (2, 19.48, "kbwd-JPM-1")


@needs_pg
def test_more_bought_between_two_sales_each_has_the_cost_of_its_day():
    pos = [("2026-12-08", "KO", 4, 70.0, 71, "2026-12-01"), ("2026-12-09", "KO", 2, 70.0, 71, "2026-12-01"),
           ("2026-12-10", "KO", 4, 75.0, 71, "2026-12-01"), ("2026-12-11", "KO", 0, 0, 71, "2026-12-01")]
    [row] = closed([_sell("KO", "2026-12-09", 2, 72.0), _buy("KO", "2026-12-10", 2, 80.0), _sell("KO", "2026-12-11", 4, 76.0)], pos, DAYS)
    assert [s["pnl_usd"] for s in row["sales"]] == [4, 4] and row["pnl_usd"] == 8
    assert (row["qty"], row["avg_cost"]) == (6, pytest.approx((2 * 70 + 4 * 75) / 6))


@needs_pg
def test_a_sale_of_the_holding_before_is_not_counted_again():
    """Sold and bought back within one day: the new holding starts after its purchase. A part sold on its first day counts."""
    pos = [("2026-12-08", "XOM", 5, 90.0, 91, "2026-12-01"), ("2026-12-09", "XOM", 4, 95.0, 95, "2026-12-09"),
           ("2026-12-10", "XOM", 0, 95.0, 97, "2026-12-09")]
    old, back = _sell("XOM", "2026-12-09", 5, 94.0), _buy("XOM", "2026-12-09", 6, 95.0, "20:51:08")
    part = _ev("2026-12-09 20:51:09+00", {**TM, "symbol": "XOM", "side": "sell", "qty": 2, "px": 96.0, "coid": "p1"})
    rows = closed([old, back, _sell("XOM", "2026-12-10", 4, 97.0)], pos, DAYS)
    assert [(r["opened_session"], r["qty"], r["pnl_usd"]) for r in rows] == [("2026-12-09", 4, 8), ("2026-12-01", 5, 20)]
    [row] = closed([back, part, _sell("XOM", "2026-12-10", 4, 97.0)], pos[1:], DAYS)
    assert (row["qty"], [s["pnl_usd"] for s in row["sales"]], row["pnl_usd"]) == (6, [2, 8], 10)


@needs_pg
def test_sold_in_one_go_the_answer_is_0121s_and_names_the_one_sale():
    one = [_sell("JPM", "2026-12-09", 2, 226.8376)]
    pos = [JPM[0], ("2026-12-09", "JPM", 0, 230.263, 227, "2026-11-18")]
    [new], [old] = closed(one, pos, DAYS, DIV), closed(one, pos, DAYS, DIV + _fn(M121, "kb_book_closed"))
    [sale] = new.pop("sales")
    assert new == old and (sale["qty"], sale["pnl_usd"]) == (2, new["pnl_usd"])
    [none] = closed([], pos, DAYS)  # no fill was booked: no price, as before
    assert (none["qty"], none["exit_px"], none["pnl_usd"], none["sales"]) == (2, None, None, [])


# ---------------------------------------------------------------- R7-APP-3: sold after a split

# the auditor's NVDA (state t-wk): 3 shares at $148.7365, 4 for 1 on the morning of 9 Dec, 12 sold at that close
NVDA = [("2026-12-08", "NVDA", 3, 148.7365, 154, "2026-11-18"), ("2026-12-09", "NVDA", 0, 37.1841, 38.6, "2026-11-18")]
SOLD = _sell("NVDA", "2026-12-09", 12, 38.58305461872549)
SPLIT = _split("NVDA", "2026-12-09", 4.0)


@needs_pg
def test_a_stock_sold_on_the_day_of_its_split_has_its_true_result():
    [row] = closed([SPLIT, SOLD], NVDA, DAYS)
    assert (row["qty"], row["pnl_usd"], row["avg_cost"]) == (12, 16.79, pytest.approx(37.184125))
    assert [(s["qty"], s["pnl_usd"]) for s in row["sales"]] == [(12, 16.79)]
    [old] = closed([SPLIT, SOLD], NVDA, DAYS, _fn(M121, "kb_book_closed"))
    assert old["pnl_usd"] == -330.46  # what the audit saw


@needs_pg
def test_parts_sold_before_on_and_after_the_split_add_up():
    pos = [("2026-12-08", "NVDA", 3, 148.0, 150, "2026-11-18"), ("2026-12-09", "NVDA", 2, 148.0, 150, "2026-11-18"),
           ("2026-12-10", "NVDA", 3, 37.0, 38, "2026-11-18"), ("2026-12-11", "NVDA", 0, 37.0, 39, "2026-11-18")]
    sales = [_sell("NVDA", "2026-12-09", 1, 152.0), _split("NVDA", "2026-12-10", 4.0), _sell("NVDA", "2026-12-10", 5, 38.0),
             _sell("NVDA", "2026-12-11", 3, 39.0)]
    [row] = closed(sales, pos, DAYS)
    assert [(s["qty"], s["pnl_usd"]) for s in row["sales"]] == [(4, 4), (5, 5), (3, 6)]  # all in the shares of the last sale
    assert (row["qty"], row["avg_cost"], row["pnl_usd"]) == (12, 37, 15)
    # another stock's split, one before the holding's last close, and shares credited at no cost change nothing
    others = [_split("KO", "2026-12-10", 4.0), _split("NVDA", "2026-12-08", 2.0), _split("NVDA", "2026-12-10", 3.0, credited=6)]
    assert closed([*others, *sales], pos, DAYS) == [row]


@needs_pg
def test_a_reverse_split_counts_the_other_way():
    pos = [("2026-12-08", "XYZ", 30, 2.0, 2.1, "2026-11-18"), ("2026-12-09", "XYZ", 0, 60.0, 63, "2026-11-18")]
    [row] = closed([_split("XYZ", "2026-12-09", 1 / 30), _sell("XYZ", "2026-12-09", 1, 63.0)], pos, DAYS)
    assert (row["qty"], row["pnl_usd"], row["avg_cost"]) == (1, 3, pytest.approx(60, abs=1e-4))


@needs_pg
def test_kb_results_names_the_same_results():
    days = [(d, 10000, 10000, 9000, 0, 0, 0.1) for d in DAYS]
    marks = ("insert into kaibot.ledger_position (run_id, session, strategy, symbol, qty, avg_cost, mark, priced, opened_session, dividends, "
             "stop_state) values " + ",".join(f"(:r1, '{s}', 'trend_momentum', '{y}', {q}, {c}, {m}, true, '{o}', 0, 'none_by_design')"
                                               for s, y, q, c, m, o in [*NVDA, *JPM]) + ";")
    [res] = _statement(["public.kb_results(:r1)"], days=days, events=[SPLIT, SOLD, *JPM_SALES], before=marks)
    sales = {(s["symbol"], s["session"]): (s["pnl_usd"], s["avg_cost"]) for w in res["weeks"] for s in w["sales"]}
    assert sales == {("NVDA", "2026-12-09"): (16.79, 37.184125), ("JPM", "2026-12-09"): (-3.43, 230.263), ("JPM", "2026-12-10"): (1.77, 230.263)}
    assert {s["symbol"]: s["realized_usd"] for s in res["stocks"]} == {"NVDA": 16.79, "JPM": -1.66}
    [old] = _statement(["public.kb_results(:r1)"], days=days, events=[SPLIT, SOLD], before=marks + _fn(M121, "kb_results"))
    assert old["weeks"][0]["sales"][0]["pnl_usd"] == -1321.84  # what the audit saw
