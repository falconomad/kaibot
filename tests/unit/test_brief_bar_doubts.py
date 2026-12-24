"""Engine audit A3, D3 and D4: frozen bars, a last close nobody confirms and a close the second source disputes hold
that stock's buys (never a sale) until they clear. Before, each was a warning or a ping only."""

from __future__ import annotations

import json
import math
import os
from datetime import timedelta

import numpy as np
import pandas as pd
import pytest
from test_entry_checks import _actions, _bars, _FakeChecks, _path, _walk, _write_actions, _write_bars

from kaibot.engine import bar_doubts as bd
from kaibot.engine import daily_report as dr
from kaibot.ingest import price_crosscheck as pc

SPY = _bars(_walk(seed=9))
LAST = SPY["date"].iloc[-1]


def _frozen(first, n, c=None):
    """`n` flat bars from index `first` (negative: from the end), at one price."""
    b = _bars(_walk(seed=2) if c is None else c)
    i = len(b) + first
    b.loc[i:i + n - 1, ["o", "h", "l", "c"]] = b.loc[i - 1, "c"]
    return b


def _report(closes=(), absent=(), session=LAST, **kw):
    return {"verdict": "WARN" if closes else "OK", "source": "massive", "session": str(session), "compared": 500,
            "absent": list(absent), "closes": [{"key": k, "ours": o, "theirs": t} for k, o, t in closes], **kw}


def _codes(bars, report=None, actions=None, unchanged=True):
    return [d.code for d in bd.doubts("AAA", bars, SPY, actions, report, unchanged)]


# ---------------------------------------------------------------- frozen bars


def test_a_frozen_run_in_the_atr_window_holds_the_buy_until_it_has_left_it():
    assert _codes(_bars(_walk(seed=2))) == []
    assert _codes(_frozen(-15, 15)) == ["bars_frozen"]
    assert _codes(_frozen(-5, 5)) == ["bars_frozen"]
    assert _codes(_frozen(-4, 4)) == []  # STALE_RUN is 5, as the integrity check has it
    assert _codes(_frozen(-24, 5)) == ["bars_frozen"]  # its last bar is the window's first
    assert _codes(_frozen(-25, 5)) == []  # out of the window: cleared by itself
    (d,) = bd.doubts("AAA", _frozen(-15, 15), SPY, None, None)
    assert d.text().startswith("data check bars_frozen AAA: 15 flat bars") and d.as_dict()["words"]


# ---------------------------------------------------------------- the last close


def _jumped(q, at=-1):
    c = _walk(seed=2)
    c[at:] *= q
    return _bars(c)


@pytest.mark.parametrize("q", [1.4, 1.6, 3.3, 0.7])
def test_an_implausible_last_close_holds_the_buy_unless_the_second_source_has_it_too(q):
    b = _jumped(q)
    assert _codes(b) == ["last_close_unconfirmed"]  # no report
    assert _codes(b, _report()) == []  # compared, and the same there: a real move
    assert _codes(b, _report(absent=["AAA"])) == ["last_close_unconfirmed"]
    assert _codes(b, _report(verdict="UNAVAILABLE")) == ["last_close_unconfirmed"]
    assert _codes(b, _report(session=LAST - timedelta(days=1))) == ["last_close_unconfirmed"]
    assert _codes(b, _report(compared=0)) == ["last_close_unconfirmed"]
    assert _codes(b, _report(), unchanged=False) == ["last_close_unconfirmed"]  # written after the comparison
    assert _codes(_jumped(q, at=-2)) == []  # the next session has a new last bar


def test_ordinary_moves_and_a_recorded_action_are_no_doubt():
    assert _codes(_jumped(1.05)) == _codes(_jumped(0.92)) == []  # below the 10% / 8 sigma line
    assert _codes(_jumped(0.6), actions=_actions([["AAA", "spin_off", LAST]])) == []


# ---------------------------------------------------------------- the second source


def test_a_disputed_close_holds_the_buy_until_it_is_corrected():
    b = _bars(_walk(seed=2))
    c = float(b["c"].iloc[-1])
    assert _codes(b, _report([("AAA", c, c * 1.02)])) == ["second_source_disagrees"]
    assert _codes(b, _report([("BBB", c, c * 1.02)])) == []
    assert _codes(b, _report([("AAA", c * 0.98, c)])) == []  # corrected since: the stored close agrees now
    d5 = b["date"].iloc[-6]  # an older session, no newer report: held while the wrong bar is in the ATR window
    old = float(b["c"].iloc[-6])
    assert _codes(b, _report([("AAA", old, old * 1.02)], session=d5)) == ["second_source_disagrees"]
    d30, old = b["date"].iloc[-31], float(b["c"].iloc[-31])
    assert _codes(b, _report([("AAA", old, old * 1.02)], session=d30)) == []


@pytest.mark.parametrize("theirs", [None, "x", math.nan, 0.0, -1.0, [1.0]])
def test_a_malformed_row_holds_its_own_stock_only(theirs):
    b = _bars(_walk(seed=2))
    rep = _report([("AAA", 1.0, theirs)])
    assert _codes(b, rep) == ["second_source_disagrees"]
    assert bd.doubts("BBB", b, SPY, None, rep) == []
    rep["closes"] = [{"key": "AAA"}]
    assert _codes(b, rep) == ["second_source_disagrees"] and bd.doubts("BBB", b, SPY, None, rep) == []


@pytest.mark.parametrize("row", [None, "AAA", {}, {"key": None, "theirs": 1.0}, {"key": ["AAA"], "theirs": 1.0}])
def test_a_row_that_names_no_stock_is_reported_and_holds_nobody(row):
    b, c = _bars(_walk(seed=2)), float(_bars(_walk(seed=2))["c"].iloc[-1])
    rep = _report([("AAA", c, c * 1.02)])
    rep["closes"].insert(0, row)
    rep["absent"] = [row]
    assert _codes(b, rep) == ["second_source_disagrees"] and bd.doubts("BBB", b, SPY, None, rep) == []
    assert bd.nameless(rep) == 1
    assert _codes(_jumped(1.4), _report() | {"closes": [row]}) == ["last_close_unconfirmed"]  # it may be this one


# ---------------------------------------------------------------- on the store, and in the live path


@pytest.fixture
def store(tmp_path):
    root = tmp_path / "daily"
    _write_bars(root, "SPY", SPY)
    _write_bars(root, "AAA", _jumped(1.4))
    _write_bars(root, "BBB", _frozen(-15, 15))
    _write_bars(root, "CCC", _bars(_walk(seed=4)))
    _write_actions(root, [])
    return root


def test_the_store_checks_read_the_report_and_clear_with_it(store):
    chk = bd.BuyChecks(store, frozenset({"daily_bar_stale"}))
    codes = lambda s: [b.code for b in chk.stock_blocks(s)]  # noqa: E731
    assert (codes("AAA"), codes("BBB"), codes("CCC")) == (["last_close_unconfirmed"], ["bars_frozen"], [])
    st = chk.status()
    assert st["blocked"] == 2 and [d["symbol"] for d in st["doubts"]] == ["AAA", "BBB"]
    c = float(_walk(seed=4)[-1])
    pc.write_report(store, _report([("CCC", c, c * 1.01)]))
    later = os.stat(store / pc.REPORT).st_mtime + 5
    os.utime(store / pc.REPORT, (later, later))
    assert (codes("AAA"), codes("BBB"), codes("CCC")) == ([], ["bars_frozen"], ["second_source_disagrees"])
    assert codes("NONE") == ["daily_bar_stale"]
    (store / pc.REPORT).write_text(json.dumps(_report() | {"closes": ["?"]}))
    assert codes("CCC") == [] and chk.status()["report_rows_unreadable"] == 1
    (store / pc.REPORT).write_text("[]")
    with pytest.raises(ValueError):  # the caller fails closed: `checks_failed` (LiveDaily.data_block)
        chk.stock_blocks("AAA")


def test_the_live_path_holds_the_buy_with_the_reason_and_never_asks_for_a_sale(store, tmp_path):

    chk = bd.BuyChecks(store, frozenset({"daily_bar_stale"}))
    p, *_ = _path(tmp_path, _FakeChecks(stock={s: chk.stock_blocks(s) for s in ("AAA", "BBB", "CCC")}))
    assert "last_close_unconfirmed AAA" in p.gate.allows("AAA", "buy")
    assert "bars_frozen BBB" in p.gate.allows("BBB", "buy")
    assert p.gate.allows("CCC", "buy") is None
    assert p.gate.allows("AAA", "sell") is None and p.gate.allows("BBB", "sell") is None


def test_how_often_each_doubt_holds_a_buy_on_the_clean_fixture():
    """The repo's daily fixture (30 stocks, 2022 to 2024) with no second source at all,
    the worst case for `last_close_unconfirmed`: nothing is held on frozen bars, and next to nothing on a last close."""
    from kaibot.engine.daily import DailyData

    m, _ = dr.load_fixture(dr.FIXTURE)
    d = DailyData.from_market(m)
    assert str(d.day(len(d.dates) - 1)) < "2025"
    n = {"bars_frozen": 0, "last_close_unconfirmed": 0}
    asked = 0

    def frame(s, k):
        j, a = d.col(s), k - 80
        cols = {x: getattr(d, f"raw_{x}")[a:k + 1, j] for x in "ohlc"}
        f = pd.DataFrame({"date": [d.day(i) for i in range(a, k + 1)], **cols, "v": 1e6})
        return f[np.isfinite(f["c"])]

    for k in range(80, len(d.dates), 5):  # a decision a week
        spy = frame("SPY", k)
        for s in sorted(x for x in d._col if x.startswith("P")):
            b = frame(s, k)
            if not len(b) or b["date"].iloc[-1] != d.day(k):
                continue
            asked += 1
            for x in bd.doubts(s, b, spy, None, None):
                n[x.code] += 1
    print("asked", asked, n)
    assert asked > 1000 and n["bars_frozen"] == 0 and n["last_close_unconfirmed"] <= 0.005 * asked
