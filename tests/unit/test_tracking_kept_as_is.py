"""Audit loop, round 2 review: the weekly target-list check did not know a stock the engine keeps as it is.

A held stock whose split is in dispute, or whose prices failed the evening's check, is taken out of the holdings before
the rule decides and put back as it is (`kept_held`). The replay handed it to the rule as a holding, which sold it: the
page then said that the live list was not reproduced. Also when the dispute was settled later: the rule then ranked and
bought it, and another stock lost its place."""

from __future__ import annotations

import pytest
from test_d6_2_held_split_suspect import KD, S
from test_dispute_keeps_holding_r1 import _quiet, _run  # noqa: F401  (its autouse fixture too)
from test_tracking_record_1104 import tracking_report as tr

from kaibot.engine import daily_report as dr
from kaibot.engine.daily import DailyData
from kaibot.evaluation import tracking


def view(folder, last):
    store = next(p for p in folder.rglob("daily") if p.is_dir())
    m, _ = dr.load_store(store.parent, next(folder.rglob("*.yaml")), "today", "2000-01-01", str(last))
    return DailyData.from_market(m)


@pytest.mark.parametrize("settled", [False, True])
def test_a_stock_the_engine_kept_as_it_is_is_kept_by_the_check_too(tmp_path, monkeypatch, settled):
    h, full = _run(tmp_path / "clean", monkeypatch)
    day, last = full.day(KD), full.day(len(full.dates) - 1)
    keep = h.decision(day)["target"]["features"]["keep"]
    for i, sym in enumerate(keep):
        h, _ = _run(tmp_path / f"doubt{i}", monkeypatch, sym)
        body = h.decision(day)
        assert list(body["target"]["features"]["kept_as_is"]) == [sym]
        data = view(tmp_path / ("clean" if settled else f"doubt{i}"), last)
        ok = data.ok.copy()
        got = tr.decide_on_live_holdings(data, S.name, {str(day): body})
        row, = tracking.compare_targets({str(day): body["target"]}, got)
        assert row["same"] and row["edge"] is None and row["ranked_live"] == row["ranked_replay"], (sym, row)
        assert row["held_only_live"] == row["held_only_replay"] == []
        assert (data.ok == ok).all()  # the view is as it was for the next decision


def test_a_kept_stock_the_view_has_no_column_for_is_still_compared(tmp_path, monkeypatch):
    h, full = _run(tmp_path, monkeypatch)
    day = full.day(KD)
    body = h.decision(day)
    data = view(tmp_path, full.day(len(full.dates) - 1))
    body["held"]["GONE"] = 5.0
    body["target"]["features"]["kept_as_is"] = {"GONE": "daily prices failed the check"}
    skipped = {}
    got = tr.decide_on_live_holdings(data, S.name, {str(day): body}, skipped)
    assert skipped == {} and "GONE" in dict(got[str(day)]["weights"])
