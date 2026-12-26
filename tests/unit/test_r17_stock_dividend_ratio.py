"""R17-QA-1 (audit loop, round 17): a stock dividend was booked one whole share per share too high. Alpaca's `rate` is
the TOTAL after it (1.05 for 5%) and `additional_rate` the extra (0.05); its changelog of 12 Dec 2026 corrected the
page that called `rate` the extra. Both readers (the live record a split row is booked by, the daily store's table)
take the ratio from one place, `common.stock_dividends.stock_dividend_ratio`."""

from __future__ import annotations

import math

import pytest

from kaibot.engine import corp_guard
from kaibot.engine.ledger import Ledger, actions_from_activities
from kaibot.ingest import daily_bars as db

CBSH = {"additional_rate": 0.05, "cusip": "200525103", "ex_date": "2026-12-01", "id": "ca7c06d8", "symbol": "CBSH",
        "payable_date": "2026-12-22", "process_date": "2026-12-22", "rate": 1.05, "record_date": "2026-12-01"}


def read(row: dict) -> tuple[float | None, float | None]:
    """(the live record's ratio, the store's) of one row; None: no usable ratio."""
    links = corp_guard.parse_links({"corporate_actions": {"stock_dividends": [row]}})
    rows = db.normalise_action("stock_dividend", row)
    assert len(links) <= 1 and len(rows) <= 1
    return (links[0].ratio if links else None, rows[0]["ratio"] if rows else None)


@pytest.mark.parametrize("rates, want", [
    ({"additional_rate": 0.05, "rate": 1.05}, 1.05),  # CBSH, 1 Dec 2026
    ({"additional_rate": 0.3, "rate": 1.3}, 1.3),  # RJF, 13 Apr 2023
    ({"additional_rate": 1, "rate": 2}, 2.0),  # CSLLY
    ({"additional_rate": "0.05", "rate": "1.05"}, 1.05),
    ({"additional_rate": 0.333333, "rate": 1.3333}, 1.333333),  # rounded apart: no contradiction
    ({"additional_rate": 0.05}, 1.05),
    ({"rate": 1.05}, 1.05),  # Alpaca's rows before `additional_rate` came
    ({"rate": 1.3, "additional_rate": None}, 1.3),
    ({"rate": 0.05}, 1.05),  # the shape the old page described and the old fixture had
])
def test_both_readers_take_the_ratio_alpaca_means(rates, want):
    row = {**{k: v for k, v in CBSH.items() if "rate" not in k}, **rates}
    assert read(row) == (pytest.approx(want), pytest.approx(want))


@pytest.mark.parametrize("rates", [
    {"additional_rate": 0.05, "rate": 1.5}, {"additional_rate": 1.05, "rate": 1.05},  # they contradict each other
    {"additional_rate": 0.05, "rate": 0.05}, {"additional_rate": 0.05, "rate": 1.0},
    {"additional_rate": 0, "rate": 1.3},
    {"additional_rate": -0.05, "rate": 1.05}, {"additional_rate": "x", "rate": 1.05},
    {"additional_rate": math.nan, "rate": 1.05}, {"additional_rate": 0.05, "rate": "x"},
    {"rate": 1.0},  # the total says no new share, the extra would say one for one
    {"rate": 0}, {"rate": -1}, {"rate": math.inf}, {"rate": math.nan}, {"rate": "x"}, {"rate": True}, {},
])
def test_a_rate_that_contradicts_the_other_or_says_nothing_is_no_ratio(rates):
    row = {**{k: v for k, v in CBSH.items() if "rate" not in k}, **rates}
    assert read(row) == (None, None)
    # the stock is still guarded: no buy of it over the date
    (a,) = corp_guard.parse({"corporate_actions": {"stock_dividends": [row]}})
    assert (a.symbol, a.action) == ("CBSH", "stock dividend")


def test_a_contradicting_record_books_nothing_and_is_said_as_a_missing_ratio():
    row = {**CBSH, "ex_date": "2026-12-22", "rate": 1.5}
    links = corp_guard.parse_links({"corporate_actions": {"stock_dividends": [row]}})
    unbooked: list = []
    acts = actions_from_activities([{"activity_type": "SPLIT", "id": "r", "date": "2026-12-22", "symbol": "CBSH"}],
                                   {"CBSH": 100.0}, {"CBSH": 105.0}, unbooked=unbooked,
                                   announced={x.symbol: [(x.on, x.ratio)] for x in links})
    assert not acts and [(s, d) for s, d, _ in unbooked] == [("CBSH", "2026-12-22")]


def test_a_hundred_shares_become_105_not_205():
    (x,) = corp_guard.parse_links({"corporate_actions": {"stock_dividends": [CBSH]}})
    b = Ledger.fold([("run", {"run_id": 1, "amount": 10000.0}),
                     ("fill", {"run_id": 1, "strategy": "s", "symbol": "CBSH", "side": "buy", "qty": 100, "px": 54.0,
                               "fees": 0.0, "ts": "2026-11-30T20:59:00+00:00"}),
                     ("split", {"run_id": 1, "symbol": "CBSH", "ex_date": x.on, "ratio": x.ratio, "ref": "x"})]).book(1)
    assert b.sleeves[("s", "CBSH")].qty == 105.0
