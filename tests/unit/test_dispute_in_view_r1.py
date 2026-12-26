"""R1-QUANT-1 (audit loop): a held stock whose split is in dispute was sold as out of the ranking ("rank"), although no
price had changed. The live view says which stocks a dispute alone keeps out (`notes["in_doubt"]`), so that a rule can
keep a held one. Not bought, as before; research is not touched."""

from __future__ import annotations

import json
import shutil
from datetime import time

import pyarrow as pa
import pyarrow.parquet as pq
from test_audit3_e1_plain_tickers import ASOF, _pit_store
from test_live_daily import _at, _stamped_store

from kaibot.engine import daily_report as dr
from kaibot.engine import live_daily as ld
from kaibot.ingest import daily_bars as db
from kaibot.ingest import daily_check as dc
from kaibot.ingest import sp500_pit as pit
from kaibot.ingest.daily_store import DailyStore


def dispute(root, key, day, back=1, spin=True) -> None:
    """Alpaca's adjusted series of `key` up to `day`: an old spin-off, and the volume `back` sessions before the end
    corrected in this series only. Then the shipped check writes its verdict."""
    b = DailyStore(root).bars(key, end=day, bound=False)
    v = b["v"].to_numpy(float).copy()
    v[-back] *= 1.057
    c = b["c"].to_numpy(float).copy()
    if spin:
        c[:20] *= 0.8
    db.ref_path(root, key).parent.mkdir(exist_ok=True)
    pq.write_table(pa.table({"date": pa.array(list(b["date"]), pa.date32()), "c": c, "v": v}), db.ref_path(root, key))
    verdicts, _ = dc.check_adjustment(DailyStore(root), [key])
    dc._save(verdicts, root / "check" / "adjustment.csv")


def test_a_stock_in_dispute_is_named_and_not_buyable(tmp_path):
    uni, full = _stamped_store(tmp_path)
    day = full.day(294)
    dispute(tmp_path / "daily", "P24", day)
    load = ld.StoreLoader(tmp_path, uni, mode="today")
    view = load(day, _at(day, time(21)))
    assert list(view.notes["in_doubt"]) == ["P24"] and view.notes["in_doubt"]["P24"].startswith("P24: its share basis")
    assert not view.ok[-1, view.col("P24")] and view.raw_c[-1, view.col("P24")] > 0 and view.dropped == {}
    # the research reading of the same store says nothing of it and is the same bundle
    m, info = dr.load_store(tmp_path, uni, "today", "2000-01-01", str(day))
    assert "in_doubt" not in m.notes and info["excluded_split_basis"] == ["P24"]


def test_an_old_dispute_a_failed_bar_and_no_dispute_are_not_in_doubt(tmp_path):
    uni, full = _stamped_store(tmp_path)
    day, later = full.day(294), full.day(330)
    load = ld.StoreLoader(tmp_path, uni, mode="today")
    assert load(day, _at(day, time(21))).notes["in_doubt"] == {}
    dispute(tmp_path / "daily", "P24", day)
    assert load(later, _at(later, time(21))).notes["in_doubt"] == {}  # over: the rule judges the stock again
    m, _ = dr.load_store(tmp_path, uni, "today", "2000-01-01", str(day), screen=lambda symbols, stocks: ["P24"])
    assert m.notes["in_doubt"] == {}  # the integrity gate's own (its prices cannot be used): named in `dropped`


def test_the_full_index_view_names_it_by_its_ticker_and_not_once_it_left_the_index(tmp_path, monkeypatch):
    (tmp_path / "venue").mkdir()
    _, venue = _stamped_store(tmp_path / "venue")
    stocks = json.loads((dr.FIXTURE / "fixture.json").read_text())["stocks"]
    root = tmp_path / "wide"
    shutil.copytree(tmp_path / "venue" / "daily", root / "daily")
    uni, ms = _pit_store(root, stocks, ("P29",))
    monkeypatch.setattr(pit.Membership, "load", classmethod(lambda cls, *a, **k: ms))
    last = venue.day(len(venue.dates) - 1)
    db.write_complete(root / "daily", last, _at(last, time(21)), 31)
    dispute(root / "daily", f"P29@{ASOF}", last)
    load = ld.StoreLoader(root, uni, wide=True, sectors={"P29": "XLK"})
    view = load(last, _at(last, time(21)))
    assert list(view.notes["in_doubt"]) == ["P29"] and not view.ok[-1, view.col("P29")]
    mask = ms.mask

    def left(dates, symbols):
        out = mask(dates, symbols)
        out[-1, list(symbols).index(f"P29@{ASOF}")] = False
        return out

    monkeypatch.setattr(ms, "mask", left)
    assert load(last, _at(last, time(21))).notes["in_doubt"] == {}  # sold by the rule, as any stock that left
