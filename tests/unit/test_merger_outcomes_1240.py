"""#1240 (audit 4, D4-6): merger and removal corporate actions are fetched, and a stopped series gets its outcome
from them instead of the default -30%.

- `sync_actions` asks Alpaca for cash_merger, stock_merger, stock_and_cash_merger, redemption and
  worthless_removal too and stores them (`END_TYPES`); the price reader ignores them (they adjust nothing).
- An end action dated up to END_SLACK_DAYS after an ended series' last bar is tied to that key.
- `end_outcomes(root)`: for every ended key with an end action, the terminal return at its last bar: cash paid /
  last close - 1 (cash merger, redemption); acquirer shares at the acquirer's close plus cash / last close - 1
  (stock mergers; 0.0 with a note when the acquirer is not in the store); -1 for a worthless removal.
- `sp500_pit.derive_outcomes` names the company of each key and the fetch writes `daily/outcomes_from_actions.csv`;
  `read_outcomes` reads it after the hand-kept outcomes.csv, whose rows win.
Offline."""

from __future__ import annotations

import math
from datetime import UTC, date, datetime

import pyarrow as pa

from kaibot.ingest import daily_bars as db
from kaibot.ingest import nyse_sessions as ns
from kaibot.ingest import sp500_pit as pit

NOW = datetime(2026, 12, 11, 2, 0, tzinfo=UTC)


def put_bars(root, key, first, last, close):
    days = ns.sessions(first, last)
    t = pa.table({"date": pa.array(days, pa.date32()), "o": [close] * len(days), "h": [close] * len(days),
                  "l": [close] * len(days), "c": [close] * len(days), "v": [1e6] * len(days),
                  "n": [1] * len(days), "vw": [close] * len(days),
                  "available_ts": pa.array([datetime(d.year, d.month, d.day, 1, tzinfo=UTC) for d in days],
                                           pa.timestamp("s", tz="UTC"))}, schema=db.BARS_SCHEMA)
    db.write_table(t, db.bars_path(root, key), {"schema": db.SCHEMA_VERSION, "key": key,
                                                "symbol": key.partition("@")[0], "first": days[0].isoformat(),
                                                "last": days[-1].isoformat(), "through": "2026-12-10",
                                                "rows": len(days), "asof": None, "start": "2026-01-01"})


def test_the_new_types_are_asked_and_normalised():
    for t in ("cash_merger", "stock_merger", "stock_and_cash_merger", "redemption", "worthless_removal"):
        assert t in db.CA_TYPES and t in db.END_TYPES and t not in db.ADJUSTING_TYPES
    [cm] = db.normalise_action("cash_merger", {"acquirer_symbol": "BUY", "acquiree_symbol": "TGT", "rate": 25.5,
                                               "effective_date": "2026-06-03", "process_date": "2026-06-03",
                                               "payable_date": "2026-06-05", "acquiree_cusip": "C1", "id": "m1"})
    assert (cm["symbol"], cm["type"], cm["ex_date"], cm["cash"]) == ("TGT", "cash_merger", date(2026, 6, 3), 25.5)
    [sm] = db.normalise_action("stock_merger", {"acquirer_symbol": "BUY", "acquirer_rate": 0.5,
                                                "acquiree_symbol": "TGT", "acquiree_rate": 1,
                                                "effective_date": "2026-06-03", "id": "m2"})
    assert sm["symbol"] == "TGT" and sm["ratio"] == 0.5 and math.isnan(sm["cash"])
    [sc] = db.normalise_action("stock_and_cash_merger", {"acquirer_symbol": "BUY", "acquirer_rate": 0.25,
                                                         "acquiree_symbol": "TGT", "acquiree_rate": 1, "rate": 10,
                                                         "effective_date": "2026-06-03", "id": "m3"})
    assert sc["ratio"] == 0.25 and sc["cash"] == 10
    [wr] = db.normalise_action("worthless_removal", {"symbol": "BAD", "process_date": "2026-03-02", "id": "w"})
    assert wr["symbol"] == "BAD" and wr["ex_date"] == date(2026, 3, 2)
    [rd] = db.normalise_action("redemption", {"symbol": "RED", "rate": 9.9, "process_date": "2026-03-02"})
    assert rd["cash"] == 9.9
    assert db.normalise_action("cash_merger", {"acquiree_symbol": "TGT", "rate": 25.5}) == []  # no date


def test_an_end_action_after_the_last_bar_is_tied_to_the_ended_key():
    span = db.Span("TGT", "TGT", date(2016, 1, 4), date(2026, 6, 2), True)
    rows = db.normalise_action("cash_merger", {"acquiree_symbol": "TGT", "rate": 25.5,
                                               "effective_date": "2026-06-03", "id": "m1"})
    late = db.normalise_action("cash_merger", {"acquiree_symbol": "TGT", "rate": 1.0,
                                               "effective_date": "2026-09-03", "id": "m9"})
    div = db.normalise_action("cash_dividend", {"symbol": "TGT", "rate": 1.0, "ex_date": "2026-06-03", "id": "d"})
    kept = db.attribute_actions(rows + late + div, [span])
    assert [(r["key"], r["id"]) for r in kept] == [("TGT", "m1")]


def test_end_outcomes_from_the_actions(tmp_path):
    root = tmp_path / "daily"
    put_bars(root, "CSH", date(2026, 1, 5), date(2026, 6, 2), 25.0)
    put_bars(root, "STK", date(2026, 1, 5), date(2026, 6, 2), 40.0)
    put_bars(root, "BUY", date(2026, 1, 5), date(2026, 12, 10), 100.0)
    put_bars(root, "LOST", date(2026, 1, 5), date(2026, 6, 2), 30.0)
    put_bars(root, "BAD", date(2026, 1, 5), date(2026, 3, 2), 0.5)
    put_bars(root, "ALIVE", date(2026, 1, 5), date(2026, 12, 10), 10.0)
    raw = [
        *db.normalise_action("cash_merger", {"acquiree_symbol": "CSH", "acquirer_symbol": "X", "rate": 26.0,
                                             "effective_date": "2026-06-03", "id": "1"}),
        *db.normalise_action("stock_merger", {"acquiree_symbol": "STK", "acquirer_symbol": "BUY",
                                              "acquirer_rate": 0.42, "acquiree_rate": 1,
                                              "effective_date": "2026-06-03", "id": "2"}),
        *db.normalise_action("stock_merger", {"acquiree_symbol": "LOST", "acquirer_symbol": "NOTHERE",
                                              "acquirer_rate": 1, "acquiree_rate": 1,
                                              "effective_date": "2026-06-04", "id": "3"}),
        *db.normalise_action("worthless_removal", {"symbol": "BAD", "process_date": "2026-03-04", "id": "4"}),
        *db.normalise_action("cash_merger", {"acquiree_symbol": "ALIVE", "rate": 12.0,
                                             "effective_date": "2027-02-01", "id": "5"}),
    ]
    kept = db.attribute_actions(raw, db.store_spans(root))
    db.write_table(db.actions_table(kept), db.actions_path(root), {})
    out = {o["key"]: o for o in db.end_outcomes(root, now=NOW)}
    assert set(out) == {"CSH", "STK", "LOST", "BAD"}  # ALIVE has not ended: its announced merger is no outcome yet
    assert round(out["CSH"]["terminal_return"], 4) == 0.04
    assert round(out["STK"]["terminal_return"], 4) == 0.05  # 0.42 x 100 / 40 - 1
    assert out["LOST"]["terminal_return"] == 0.0 and "not in the store" in out["LOST"]["outcome"]
    assert out["BAD"]["terminal_return"] == -1.0
    assert out["CSH"]["last_bar"] == "2026-06-02" and out["CSH"]["type"] == "cash_merger"


def test_derived_outcomes_are_read_after_the_hand_file(tmp_path):
    hand = tmp_path / "outcomes.csv"
    hand.write_text("company,terminal_return,outcome,source\nAAA,-1.0,bank failure,FDIC\n")
    derived = tmp_path / "daily" / "outcomes_from_actions.csv"
    rows = [{"company": "AAA", "key": "AAA", "terminal_return": 0.0, "outcome": "cash merger", "source": "x"},
            {"company": "BBB", "key": "BBB", "terminal_return": 0.03, "outcome": "cash merger", "source": "x"}]
    pit.write_derived_outcomes(rows, derived)
    got = pit.read_outcomes(hand, store=tmp_path / "daily")
    assert got["AAA"] == (-1.0, "bank failure") and got["BBB"][0] == 0.03
    assert pit.terminal_return("BBB", got) == 0.03 and pit.terminal_return("CCC", got) == pit.DEFAULT_TERMINAL_RETURN
    assert pit.read_outcomes(hand, store=tmp_path / "none") == {"AAA": (-1.0, "bank failure")}


def test_derive_outcomes_names_the_company(tmp_path):
    root = tmp_path / "daily"
    put_bars(root, "KVUE", date(2026, 1, 5), date(2026, 10, 30), 20.0)
    kept = db.attribute_actions(db.normalise_action("cash_merger", {"acquiree_symbol": "KVUE", "rate": 21.0,
                                                                   "effective_date": "2026-11-02", "id": "k"}),
                                db.store_spans(root))
    db.write_table(db.actions_table(kept), db.actions_path(root), {})
    m = pit.Membership.load(today=date(2026, 12, 11))
    [row] = pit.derive_outcomes(m, root, now=NOW)
    assert row["company"] == "KVUE" and round(row["terminal_return"], 4) == 0.05
    assert "Alpaca corporate actions" in row["source"]
