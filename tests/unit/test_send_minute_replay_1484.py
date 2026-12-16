"""#1484 (from #1249 option A, audit 4 R-10): the tracking replay at the journalled send minute.

Beside the stop rule's replay (near-close orders filled at the closing print), the weekly page replays the same
sessions with each session's near-close orders filled at the open of the minute the paper engine really sent them
in (`om_intent.created`): a name the live engine ordered that session at its own send minute, every other name at
the session's median send minute. That is the engine's `run_daily(execution="at_1550")` with those prices in place
of the 15:50 price, at cost model v2 (the judged 15:50 runs' configuration); a session or name without a minute bar
falls back to the closing print, counted. Stop rule 2 stays judged on the closing-print replay.
"""

from __future__ import annotations

import sys
from datetime import UTC, date

import numpy as np
import pandas as pd
import pytest

from kaibot.engine import daily_report as dr
from kaibot.engine.config import ROOT
from kaibot.engine.daily import DailyData
from kaibot.evaluation import tracking
from kaibot.replay import fill_compare as fc

sys.path.insert(0, str(ROOT / "scripts"))
import tracking_report as trp  # noqa: E402


@pytest.fixture(scope="module")
def market():
    return dr.load_fixture()[0]


def utc(day: str, hhmm: str) -> str:
    return pd.Timestamp(f"{day} {hhmm}", tz="America/New_York").tz_convert(UTC).isoformat()


def test_prices_at_each_names_own_send_minute_else_the_sessions_median(market):
    data = DailyData.from_market(market)
    day, other = str(data.dates[-2]), str(data.dates[-1])
    a, b, c = data.symbols[0], data.symbols[1], data.symbols[2]
    i, ja, jb, jc = data.index_of(date.fromisoformat(day)), data.col(a), data.col(b), data.col(c)
    close = data.raw_c[i]
    orders = [{"coid": "1", "symbol": a, "side": "buy", "qty": 10, "session": day, "created": utc(day, "15:53:57")},
              {"coid": "2", "symbol": b, "side": "sell", "qty": 5, "session": day, "created": utc(day, "15:51:10")},
              {"coid": "3", "symbol": b, "side": "buy", "qty": 5, "session": day, "created": utc(day, "15:52:00")}]
    minutes = {(a, "15:53"): close[ja] * 1.001, (b, "15:51"): close[jb] * 0.999, (c, "15:52"): close[jc] * 1.002,
               (c, "15:53"): close[jc] * 9.0}

    def open_at(s, t):
        p = minutes.get((s, t.astimezone(fc.NY).strftime("%H:%M")))
        return None if p is None else (float(p), 100.0)

    p, v, notes = fc.send_minute_prices(data, orders, open_at)
    assert p.shape == data.raw_c.shape and v.shape == data.raw_c.shape
    assert p[i, ja] == pytest.approx(close[ja] * 1.001)  # its own send minute (15:53)
    assert p[i, jb] == pytest.approx(close[jb] * 0.999)  # its first order's minute (15:51)
    assert p[i, jc] == pytest.approx(close[jc] * 1.002)  # not ordered: the session's median minute (15:52)
    assert np.isnan(p[data.index_of(date.fromisoformat(other))]).all()  # no paper order that session
    assert np.isnan(p[i, 3:]).all()  # no minute bar: the closing print, counted
    assert notes["sessions"] == {day: "15:52"} and notes["orders"] == 3 and notes["orders_priced"] == 3
    # a minute open more than 5% from the session's close is on another split basis: not used, counted
    minutes[(c, "15:52")] = close[jc] * 1.2
    p, _, notes = fc.send_minute_prices(data, orders, open_at)
    assert np.isnan(p[i, jc]) and notes["basis_dropped"] == 1


def test_the_replay_at_the_send_minute_runs_the_engine_with_those_prices(market):
    data = DailyData.from_market(market)
    first, last = str(data.dates[-40]), str(data.dates[-1])
    base, _, _ = trp.replay(DailyData.from_market(market), trp.RULE, "aggressive", 95_000.0, first, last, [])
    same = (data.raw_c.copy(), np.full(data.raw_c.shape, 1e6))
    at_close, _, _ = trp.replay(DailyData.from_market(market), trp.RULE, "aggressive", 95_000.0, first, last, [],
                                send_minute=same)
    assert list(at_close.index) == list(base.index)
    dear = (data.raw_c * 1.003, np.full(data.raw_c.shape, 1e6))  # every fill 30 bp dearer than the close
    dearer, _, _ = trp.replay(DailyData.from_market(market), trp.RULE, "aggressive", 95_000.0, first, last, [],
                              send_minute=dear)
    assert (1 + dearer).prod() != pytest.approx((1 + at_close).prod(), abs=1e-9)


def test_the_page_shows_the_send_minute_tracking_beside_the_stop_rules_replay():
    idx = pd.bdate_range("2026-11-30", periods=5)
    live = pd.Series([0.001, 0.002, -0.001, 0.0, 0.003], index=idx)
    rep = pd.Series([0.0, 0.002, -0.001, 0.001, 0.003], index=idx)
    send = pd.Series([0.001, 0.002, -0.0012, 0.0, 0.003], index=idx)
    sm = trp.send_minute_section(live, rep, send, {"sessions": {"2026-12-01": "15:53"}, "orders": 24,
                                                   "orders_priced": 20, "basis_dropped": 0})
    assert sm["tracking"]["sessions"] == 5
    assert sm["tracking"]["mean_abs_bp"] < sm["close_mean_abs_bp"]
    text = "\n".join(tracking._send_minute_lines(sm))
    assert "## Tracking at the journalled send minute (#1484, audit 4 R-10)" in text
    assert "20 of 24" in text and "Stop rule 2 above stays judged on the closing-print replay" in text
    assert "| 2026-12-03 | -10.0 bp | +0.0 bp |" in text  # live - closing-print replay, live - send-minute replay
    assert "\n".join(tracking._send_minute_lines(None)).count("not run") == 1
    res = trp.report({"id": 1, "level": "aggressive", "amount_usd": 95000, "started_on": "2026-11-30"}, live, rep,
                     {}, {}, [], {}, "2026-12-04", [], written="2026-12-07", fills=[], send_minute=sm)
    assert "Tracking at the journalled send minute" in res["page"] and res["send_minute"]["tracking"]["sessions"] == 5
