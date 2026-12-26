"""R17-QA-1: Alpaca lists a 30% stock dividend of RJF on 13 Apr 2023 that never was (no step in the price, no more
shares in the company's own 10-Q). A reviewed line of ingest/corporate_action_refused.csv leaves such a record out;
the row stays in the table, marked, and each fetch says it. Nothing is left out without a line."""

from __future__ import annotations

import json
from datetime import date

import pyarrow.parquet as pq
import pytest
from daily_helpers import START, FakeAlpaca, bars, run, sessions

from kaibot.ingest import daily_bars as db
from kaibot.ingest.daily_store import DailyStore

RJF = {"additional_rate": 0.3, "cusip": "754730109", "ex_date": "2023-04-13", "rate": 1.3, "symbol": "RJF",
       "id": "0c3b2854-cfc1-46b1-91c2-cf22aef1a594", "payable_date": "2023-04-13", "process_date": "2023-04-13",
       "record_date": "2023-04-14"}


def row(key="RJF@2026-11-05", **kw):
    (r,) = db.normalise_action("stock_dividend", {**RJF, **kw})
    return {**r, "key": key, "dup": False}


def test_the_reviewed_record_is_marked_kept_and_said():
    said = []
    (r,), n = db.without_refused([row()], db.load_refused(), said.append)
    assert r["dup"] is True and n == 1 and r["ratio"] == 1.3 and json.loads(r["raw"]) == RJF
    assert len(said) == 1 and "RJF" in said[0] and "https://www.sec.gov/" in said[0]


@pytest.mark.parametrize("kw", [{"id": "another"}, {"ex_date": "2023-04-14"}, {"key": "RJF@2030-01-01"},
                                {"rate": 1.05, "additional_rate": 0.05}])  # Alpaca put the ratio right, same id
def test_any_other_record_is_applied(kw):
    (r,), n = db.without_refused([row(**kw)], db.load_refused())
    assert r["dup"] is False and n == 0


def test_a_line_without_its_evidence_is_refused(tmp_path):
    head = "key,type,ex_date,id,ratio,source,note\n"
    for line in ("A,stock_dividend,2023-04-13,x,1.3,http://a.example,why",
                 "A,stock_dividend,2023-04-13,,1.3,https://a.example,why",
                 "A,stock_dividend,2023-04-13,x,,https://a.example,why",
                 "A,stock_dividend,2023-04-13,x,nan,https://a.example,why",
                 "A,stock_dividend,2023-04-13,x,1.3,https://a.example,",
                 "A,cash_dividend,2023-04-13,x,1.3,https://a.example,why"):
        p = tmp_path / "refused.csv"
        p.write_text(head + line + "\n")
        with pytest.raises(ValueError, match="line 1"):
            db.load_refused(p)


def test_a_fetch_leaves_it_out_of_every_adjusted_price_and_share_count(tmp_path, monkeypatch, capsys):
    fake = FakeAlpaca()
    monkeypatch.setattr("urllib.request.urlopen", fake)
    days = sessions(START)
    for sym in ("SPY", "AAA"):
        fake.add(sym, bars(days, [50.0 + i * 0.1 for i in range(len(days))]))
    fake.act("stock_dividend", symbol="AAA", rate=1.3, additional_rate=0.3, id="false-1", ex_date="2026-10-15",
             process_date="2026-10-15")
    assert run(tmp_path, "--symbols", "AAA") == 0
    store = DailyStore(tmp_path / "data" / "daily")
    assert (store.panel(["AAA"]).split != 1.0).sum() == 1, "without a line it is applied"
    monkeypatch.setattr(db, "load_refused", lambda path=None: {
        ("AAA", "stock_dividend", date(2026, 10, 15), "false-1"): (1.3, "https://example.org/10-q")})
    capsys.readouterr()
    assert run(tmp_path, "--symbols", "AAA") == 0
    assert "not an action of this share" in capsys.readouterr().out
    store = DailyStore(tmp_path / "data" / "daily")
    p = store.panel(["AAA"])
    assert (p.split == 1.0).all() and (p.adjusted("split").c == p.c)[~(p.c != p.c)].all()
    (r,) = pq.read_table(db.actions_path(store.root)).to_pylist()
    meta = db.read_meta(db.actions_path(store.root))
    assert r["id"] == "false-1" and r["dup"] is True and (meta["refused"], meta["duplicates"]) == (1, 0)


def test_a_second_id_of_the_same_record_is_alpacas_repeat():
    """What the file says of another id: listed beside the refused one it stays out when its id sorts after,
    and is applied when it sorts before."""
    span = db.Span("RJF", "RJF", date(2020, 1, 2), date(2026, 1, 2), False)
    refused = {("RJF", "stock_dividend", date(2023, 4, 13), RJF["id"]): (1.3, "https://a.example")}
    for other, applied in (("1-after", []), ("0-before", ["0-before"])):
        got = [r for i in (RJF["id"], other) for r in db.normalise_action("stock_dividend", {**RJF, "id": i})]
        kept, n = db.without_refused(db.attribute_actions(got, [span]), refused)
        assert n == 1 and len(kept) == 2 and [r["id"] for r in kept if not r["dup"]] == applied
