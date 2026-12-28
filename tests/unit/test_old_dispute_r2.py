"""R2-QUANT-2 (audit loop): a split dispute older than the live view's 600 days blocked a stock for good: the live run
and the side runs could never buy it, and a held one was kept for ever, while the test on past prices, which reads the
whole history, blocks only the sessions around the dispute. Now the live view locates it on the whole history too.
Research reads as before."""

from __future__ import annotations

from datetime import time

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import test_live_daily as T
from test_d6_2_held_split_suspect import KD, S
from test_dispute_in_view_r1 import dispute
from test_dispute_keeps_holding_r1 import _quiet, _run  # noqa: F401
from test_live_daily import _at, _stamped_store

from kaibot.engine import daily_report as dr
from kaibot.engine import live_daily as ld
from kaibot.engine.daily import DailyData, decide_after_close
from kaibot.evaluation import rule_preview
from kaibot.ingest import daily_bars as db

SYM = "P24"


def _views(tmp_path, uni, day):
    """(the live view of the evening of `day`, the whole-history reading of the same store up to `day`)."""
    live = ld.StoreLoader(tmp_path, uni, mode="today")(day, _at(day, time(21)))
    m, _ = dr.load_store(tmp_path, uni, "today", "2000-01-01", str(day))
    return live, DailyData.from_market(m)


def _same_day(live, test, sym=SYM) -> bool:
    """Whether `sym` may be bought tonight, after a check that both readings say and rank the same."""
    assert live.dates[-1] == test.dates[-1] and live.symbols == test.symbols
    np.testing.assert_array_equal(live.ok[-1], test.ok[-1])
    n, j = min(len(live.dates), 300), live.col(sym)
    np.testing.assert_allclose(live.sig_c[-n:, j], test.sig_c[-n:, j])
    np.testing.assert_array_equal(live.ok[-n:, j], test.ok[-n:, j])
    k = live.dates[-1].astype(object)
    a, b = (decide_after_close(S, d, len(d.dates) - 1, T.date.fromordinal(k.toordinal() + 1), {}, {}, None)
            for d in (live, test))
    assert (a is None) == (b is None)
    if a is not None:
        assert list(a.weights) == list(b.weights)
        np.testing.assert_allclose(list(a.weights.values()), list(b.weights.values()))
        assert a.features["buy"] == b.features["buy"]
    return bool(live.ok[-1, j])


def test_a_dispute_before_the_view_leaves_the_stock_to_the_rule_as_the_test_does(tmp_path):
    uni, full = _stamped_store(tmp_path)
    n = len(full.dates)
    dispute(tmp_path / "daily", SYM, full.day(n - 1), back=500, spin=False)
    decided = 0
    for i in range(n - 5, n):  # a week: its decision day is in here
        live, test = _views(tmp_path, uni, full.day(i))
        assert live.day(0) > full.day(n - 500 + 5)  # the dispute and its window are before the view
        assert _same_day(live, test) and live.notes["in_doubt"] == {}
        assert "before this view" in live.notes["disputed_splits"][SYM]
        decided += decide_after_close(S, live, len(live.dates) - 1, full.day(n - 1), {}, {}, None) is not None
    assert decided


def test_the_window_still_blocks_where_it_reaches_into_the_view(tmp_path):
    uni, full = _stamped_store(tmp_path)
    n = len(full.dates)
    first = full.index_of(ld.StoreLoader(tmp_path, uni, mode="today")(full.day(n - 1), _at(full.day(n - 1), time(21)))
                          .day(0))
    dispute(tmp_path / "daily", SYM, full.day(n - 1), back=n - first + 2, spin=False)  # two sessions before the view
    live, test = _views(tmp_path, uni, full.day(n - 1))
    j, at = live.col(SYM), len(test.dates) - len(live.dates)
    assert not live.member[:4, j].any() and live.member[4:, j].all()
    np.testing.assert_array_equal(live.member[:, j], test.member[at:, j])


@pytest.mark.parametrize("back,free", [(1, False), (6, False), (7, True), (60, True)])
def test_a_dispute_inside_the_view_blocks_as_before(tmp_path, back, free):
    uni, full = _stamped_store(tmp_path)
    day = full.day(len(full.dates) - 1)
    dispute(tmp_path / "daily", SYM, day, back=back)
    live, test = _views(tmp_path, uni, day)
    assert _same_day(live, test) is free
    assert (SYM in live.notes["in_doubt"]) is not free


def test_a_dispute_that_is_not_known_yet_is_not_read(tmp_path):
    """Point in time: the view of an earlier session is the same whether a later one differs or not."""
    uni, full = _stamped_store(tmp_path)
    n = len(full.dates)
    day = full.day(n - 20)
    dispute(tmp_path / "daily", SYM, full.day(n - 1), back=500, spin=False)
    a, _ = _views(tmp_path, uni, day)
    path = db.ref_path(tmp_path / "daily", SYM)
    t = pq.read_table(path)
    v = t["v"].to_numpy().copy()
    v[-15] *= 1.057  # five sessions after `day`
    pq.write_table(t.set_column(t.column_names.index("v"), "v", pa.array(v)), path)
    b, _ = _views(tmp_path, uni, day)
    assert a.ok[-1, a.col(SYM)]
    np.testing.assert_array_equal(a.ok, b.ok)
    np.testing.assert_array_equal(a.sig_c, b.sig_c)
    assert a.notes["disputed_splits"] == b.notes["disputed_splits"]


def test_without_a_place_for_the_dispute_the_stock_is_never_bought_and_research_reads_as_before(tmp_path):
    uni, full = _stamped_store(tmp_path)
    day = full.day(len(full.dates) - 1)
    dispute(tmp_path / "daily", SYM, day, back=500, spin=False)
    start = str(full.day(200))
    m, _ = dr.load_store(tmp_path, uni, "today", start, str(day))  # a research run on a part of the history
    assert not m.signals.ok[:, m.raw.col(SYM)].any()
    assert m.notes["disputed_splits"][SYM].startswith("never bought")
    # the whole history does not show it either (its reference is gone): the view keeps the stock out, as before
    db.ref_path(tmp_path / "daily", SYM).unlink()
    live = ld.StoreLoader(tmp_path, uni, mode="today")(day, _at(day, time(21)))
    assert not live.ok[:, live.col(SYM)].any() and list(live.notes["in_doubt"]) == [SYM]


def test_a_held_stock_with_an_old_dispute_is_sold_by_the_rule_when_its_time_comes(tmp_path, monkeypatch):
    """It was kept as it is on every decision, for good."""
    monkeypatch.setattr(ld.StoreLoader, "LOOKBACK_DAYS", 380)  # the fixture is short: a view that starts after `back`
    first, full = _run(tmp_path / "a", monkeypatch)
    sell = first.decision(full.day(KD))["target"]["sell"]
    assert sell
    sym = sell[0][0]
    real = dispute
    monkeypatch.setattr("test_dispute_keeps_holding_r1.dispute", lambda r, s, d: real(r, s, d, back=285, spin=False))
    h, _ = _run(tmp_path / "b", monkeypatch, sym)
    target = h.decision(full.day(KD))["target"]
    assert target["sell"] == sell and "kept_as_is" not in target["features"]
    assert sym not in h.account.held(S.name)


def test_the_rule_previews_own_lists_read_it_the_same_way(tmp_path, monkeypatch):
    monkeypatch.setattr(ld.StoreLoader, "__call__", lambda *a: None)
    uni, full = _stamped_store(tmp_path)
    day = full.day(len(full.dates) - 1)
    dispute(tmp_path / "daily", SYM, day, back=500, spin=False)
    view = rule_preview.load_views(tmp_path, day, [SYM], universe_file=uni)[1]
    assert view.ok[-1, view.col(SYM)]
