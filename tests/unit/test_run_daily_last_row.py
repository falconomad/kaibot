"""#1081: at the end of data `run_daily` sells what is still held and rewrites the last daily row. Its `trades` now
adds the end-of-data sales to the session's own exits, as cost and traded do (and as the research harness's
`Engine.run` counts them); before, the session's own exits were dropped."""

from __future__ import annotations

import numpy as np

from kaibot.engine.daily import DailyData, run_daily
from kaibot.risk.profiles import load_profiles
from kaibot.strategies.base import TargetList

POL = load_profiles()["balanced"]
N = 40


class Rule:
    name, rule, atr_risk, max_names, market_filter = "scr", "scr", 0.002, 10, False

    def __init__(self, plan):
        self.plan = plan

    def on_event(self, ctx):
        w = self.plan.get(ctx.view.k)
        return TargetList(self.name, ctx.fill_session, w) if w is not None else None

    def signals(self, v):
        return np.ones(len(v.symbols)), np.zeros(len(v.symbols), bool), lambda j: None


def data():
    dates = np.busday_offset(np.datetime64("2026-01-02"), np.arange(N), roll="forward").astype("datetime64[D]")
    t = np.arange(N)[:, None]
    c = np.array([100.0, 50.0, 400.0])[None, :] * (1 + 0.001 * t) + np.where(t % 2, 0.5, -0.5)
    v = np.full((N, 3), 2e6)
    return DailyData(dates=dates, symbols=["A", "B", "SPY"], sig_c=c, sig_h=c + 1, sig_l=c - 1, raw_o=c - 0.2,
                     raw_c=c.copy(), raw_h=c + 1, raw_l=c - 1, v_first=v / 10, v_last=v / 10, raw_v=v,
                     stocks=np.array([0, 1]), spy=2, sig_unfilled_c=c.copy())


def exits_on(run, d, i):
    return sum(1 for t in run.book.trades if t.exit_date == d.dates[i])


def test_the_last_row_counts_the_sessions_own_exits_and_the_end_of_data_sales():
    d = data()
    run = run_daily(Rule({24: {"A": 1.0, "B": 0.5}, 34: {"B": 0.5}}), d, POL, 25, 35)
    last = [(f["symbol"], f["reason"]) for f in run.fills if f["i"] == 35]
    assert last == [("A", "rank"), ("B", "end_of_data")]
    assert run.book.daily[-1]["trades"] == 2 == exits_on(run, d, 35)


def test_the_last_row_without_its_own_exits_counts_the_end_of_data_sales():
    d = data()
    run = run_daily(Rule({24: {"A": 1.0, "B": 0.5}}), d, POL, 25, 35)
    assert run.book.daily[-1]["trades"] == 2 == exits_on(run, d, 35)
    flat = run_daily(Rule({}), d, POL, 25, 35)
    assert flat.book.daily[-1]["trades"] == 0
