"""#1078: a held company whose bars stop at a terminal return of -100% or worse is closed at a price of 0 by the
research runner (`run_daily`). The ledger books that write-off (a `delisted` sale at 0, no fees); before, it refused
the fill, kept the shares the venue no longer had, and the run failed at the end of data (KeyError). Every other
fill at a price of 0 is still refused."""

from __future__ import annotations

import math

import numpy as np
import pytest

from kaibot.engine.daily import DailyData, run_daily
from kaibot.engine.ledger import Ledger
from kaibot.risk.profiles import load_profiles
from kaibot.strategies.base import TargetList

POL = load_profiles()["balanced"]
N = 40


class Rule:
    """Buys A after the close of session 24, then never decides again."""

    name, rule, atr_risk, max_names, market_filter = "scr", "scr", 0.002, 10, False

    def on_event(self, ctx):
        return TargetList(self.name, ctx.fill_session, {"A": 1.0}) if ctx.view.k == 24 else None

    def signals(self, v):
        return np.ones(len(v.symbols)), np.zeros(len(v.symbols), bool), lambda j: None


def data(ret):
    dates = np.busday_offset(np.datetime64("2026-01-02"), np.arange(N), roll="forward").astype("datetime64[D]")
    t = np.arange(N)[:, None]
    c = np.array([100.0, 400.0])[None, :] * (1 + 0.001 * t) + np.where(t % 2, 0.5, -0.5)
    v = np.full((N, 2), 2e6)
    return DailyData(dates=dates, symbols=["A", "SPY"], sig_c=c, sig_h=c + 1, sig_l=c - 1, raw_o=c - 0.2,
                     raw_c=c.copy(), raw_h=c + 1, raw_l=c - 1, v_first=v / 10, v_last=v / 10, raw_v=v,
                     stocks=np.array([0]), spy=1, sig_unfilled_c=c.copy(), terminal={0: (29, ret)})


@pytest.mark.parametrize("ret", [-1.0, -1.5])
def test_a_total_loss_delisting_closes_the_position_everywhere(ret):
    run = run_daily(Rule(), data(ret), POL, 25, 35)
    (buy,) = [f for f in run.fills if f["side"] == "buy"]
    (gone,) = [f for f in run.fills if f["reason"] == "delisted"]
    assert (gone["i"], gone["symbol"], gone["qty"], gone["px"], gone["fees"]) == (29, "A", buy["qty"], 0.0, 0.0)
    assert run.ledger.pos == {} and "A" not in run.broker.pos
    assert run.cash_gap < 1e-6 and run.refused == []
    (tr,) = run.book.trades
    assert tr.reason == "delisted" and tr.exit == 0.0 and tr.qty == buy["qty"]
    assert tr.pnl == pytest.approx(-buy["qty"] * tr.entry)  # the whole position is lost
    assert run.book.equity == pytest.approx(run.ledger.cash)
    assert not [f for f in run.fills if f["reason"] == "end_of_data"]
    # the run's journal folds to the same book (Ledger.fold(entries))
    assert Ledger.fold(run.ledger.entries).book(1).cash == pytest.approx(run.ledger.cash)


def test_a_delisting_above_zero_is_as_before():
    run = run_daily(Rule(), data(-0.4), POL, 25, 35)
    (gone,) = [f for f in run.fills if f["reason"] == "delisted"]
    assert gone["px"] == pytest.approx(data(-0.4).raw_c[29, 0] * 0.6) and run.ledger.pos == {}


def fill(**kw):
    return {"run_id": 1, "strategy": "s", "symbol": "A", "side": "sell", "qty": 5.0, "px": 0.0, "fees": 0.0,
            "reason": "delisted", **kw}


def test_the_ledger_books_only_a_delisting_without_fees_at_zero():
    def book(*entries):
        led = Ledger()
        led.apply("run", {"run_id": 1, "strategy": "s", "amount": 1000.0})
        led.apply("fill", {"run_id": 1, "strategy": "s", "symbol": "A", "side": "buy", "qty": 5.0, "px": 10.0,
                           "fees": 0.0})
        for e in entries:
            led.apply("fill", e)
        return led.book(1)

    b = book(fill())
    assert ("s", "A") not in b.sleeves and b.cash == 950.0 and b.realized_venue == -50.0
    for bad in (fill(reason="rank"), fill(reason=None), fill(fees=0.5), fill(side="buy"), fill(px=-1.0),
                fill(px=math.nan)):
        b = book(bad)
        assert b.sleeves[("s", "A")].qty == 5.0 and b.cash == 950.0, bad
