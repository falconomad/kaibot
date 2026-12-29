"""R18-ENGINE-3: Alpaca lists TransDigm's one special dividend of $90 (ex-date 2 Sep 2025) under two ids, one with
`special` false, and it was booked twice. A reviewed line of ingest/corporate_action_refused.csv leaves the second
record out, in the daily store and in the live reader; F's 0.15 + 0.15 of 18 Feb 2025 were two real payments."""

from __future__ import annotations

from datetime import date

import pytest

from kaibot.common import refused_actions
from kaibot.engine.dividends import ExDateDividends, parse_cash_dividends
from kaibot.engine.ledger import actions_from_daily_store
from kaibot.ingest import daily_bars as db

_TDG = {"cusip": "893641100", "ex_date": "2025-09-02", "foreign": False, "payable_date": "2025-09-12",
        "process_date": "2025-09-12", "rate": 90, "record_date": "2025-09-02", "symbol": "TDG"}
FALSE = {**_TDG, "id": "e86d8488-e01b-46c8-9ad7-d1c40997c83a", "special": False}
TRUE = {**_TDG, "id": "f9d7d660-bfba-4668-a5d4-9086fa9aefe9", "special": True}
_F = {"cusip": "345370860", "ex_date": "2025-02-18", "foreign": False, "payable_date": "2025-03-03",
      "process_date": "2025-03-03", "rate": 0.15, "record_date": "2025-02-18", "symbol": "F"}
F = [{**_F, "id": "70638c53-d35b-4195-b4f1-1793018526a9", "special": True},
     {**_F, "id": "fdc9aab7-f66a-4dea-9bb5-a13beacfc271", "special": False}]


def live(*rows):
    return [(x.per_share, x.special) for x in parse_cash_dividends({"corporate_actions": {"cash_dividends": rows}})]


def store(*rows, key="TDG@2026-11-05", said=None):
    span = db.Span(key, rows[0]["symbol"], date(2016, 1, 4), date(2026, 12, 24), False)
    got = [r for x in rows for r in db.normalise_action("cash_dividend", x)]
    kept, n = db.without_refused(db.attribute_actions(got, [span]), db.load_refused(), said)
    assert len(kept) == len(rows), "the row stays in the table"
    return [(r["cash"], r["special"]) for r in kept if not r["dup"]], n


@pytest.mark.parametrize("rows", [(FALSE, TRUE), (TRUE, FALSE)])
def test_the_one_dividend_counts_once_live_and_in_the_store(rows):
    said = []
    assert live(*rows) == [(90.0, True)] and store(*rows, said=said.append) == ([(90.0, True)], 1)
    assert len(said) == 1 and "TDG" in said[0] and "https://www.sec.gov/" in said[0]


def test_the_live_reader_asks_and_gives_one():
    class Data:
        def get(self, path, params):
            return {"corporate_actions": {"cash_dividends": [FALSE, TRUE]}, "next_page_token": None}
    (x,) = ExDateDividends(Data())(date(2025, 9, 2), ["TDG"])
    assert (x.per_share, x.special) == (90.0, True)


def test_fords_two_equal_payments_both_count():
    assert sorted(live(*F)) == [(0.15, False), (0.15, True)] and store(*F, key="F") == (
        [(0.15, True), (0.15, False)], 0)


@pytest.mark.parametrize("rows", [
    (FALSE,),  # Alpaca took the other record away: this one is the dividend now
    ({**FALSE, "rate": 45}, TRUE), ({**FALSE, "id": "another"}, TRUE), (FALSE, {**TRUE, "rate": 45}),
    ({**FALSE, "ex_date": "2025-09-03"}, TRUE)])
def test_nothing_else_is_left_out(rows):
    assert len(live(*rows)) == len(rows) and len(store(*rows)[0]) == len(rows)


def test_a_cash_line_needs_its_cash_and_no_ratio(tmp_path):
    head, p = "key,type,ex_date,id,ratio,cash,source,note\n", tmp_path / "refused.csv"
    p.write_text(head + "A,cash_dividend,2025-09-02,x,,90,https://a.example,why\n")
    assert db.load_refused(p) == {("A", "cash_dividend", date(2025, 9, 2), "x"): (90.0, "https://a.example")}
    for line in ("A,cash_dividend,2025-09-02,x,90,,https://a.example,why",
                 "A,cash_dividend,2025-09-02,x,1.1,90,https://a.example,why",
                 "A,cash_dividend,2025-09-02,x,,nan,https://a.example,why",
                 "A,stock_dividend,2025-09-02,x,1.1,90,https://a.example,why",
                 "A,spin_off,2025-09-02,x,1.1,,https://a.example,why"):
        p.write_text(head + line + "\n")
        with pytest.raises(ValueError, match="line 1"):
            db.load_refused(p)


def test_the_file_is_the_one_beside_the_store_code_and_research_skips_the_row():
    import pandas as pd

    assert refused_actions.REFUSED.is_file()
    span = db.Span("TDG@2026-11-05", "TDG", date(2016, 1, 4), date(2026, 12, 24), False)
    got = [r for x in (FALSE, TRUE) for r in db.normalise_action("cash_dividend", x)]
    kept, _ = db.without_refused(db.attribute_actions(got, [span]), db.load_refused())
    (a,) = actions_from_daily_store(pd.DataFrame(kept), "2025-09-02")
    assert a.per_share == 90.0
