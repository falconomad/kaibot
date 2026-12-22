"""#1910 (M38 B6): `run_daily` played one session a call (`resume`, `keep_open`) is the continuous run: the same
decisions, orders, fills, costs and equity. So a side run played evening by evening is the one decision core on
SimBroker, never a second simulator."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest

from kaibot.engine import daily_report as dr
from kaibot.engine import live_daily as ld
from kaibot.engine.daily import DailyData, decide_after_close, run_daily
from kaibot.risk.profiles import load_profiles

POL = load_profiles()["balanced"]


@pytest.fixture(scope="module")
def fx():
    m, info = dr.load_fixture(dr.FIXTURE)
    data = DailyData.from_market(m)
    return data, int(np.searchsorted(data.dates, np.datetime64(info["window"][0])))


def chain(rule, data, i0, i1, equity0=25_000.0):
    state, days, booked, trades = None, [], [], []
    for i in range(i0, i1 + 1):
        r = run_daily(rule.strategy, data, POL, i, i, equity0=equity0, builder=rule.builder, resume=state,
                      keep_open=True)
        days += r.book.daily
        booked += r.booked
        trades += r.book.trades
        held = {p.symbol: p.qty for p in r.state.positions}
        tl = decide_after_close(rule.strategy, data, i, data.day(i + 1), held) if i < i1 else None
        state = replace(r.state, target=tl)
        assert r.cash_gap < 1e-6 and not r.refused
    return days, booked, trades, state


def rows(booked):
    key = ("symbol", "side", "qty", "px", "fees", "reason", "per_share", "ratio")
    return [(k, *(e.get(x) for x in key)) for k, e in booked if k not in ("mark", "run")]


@pytest.mark.parametrize("market_filter", [None, False])
def test_one_session_a_call_is_the_continuous_run(fx, market_filter):
    data, i0 = fx
    i1 = min(i0 + 120, len(data.dates) - 1)
    (rule,) = ld.rules_for(("trend_momentum",), POL, "balanced", market_filter=market_filter)
    whole = run_daily(rule.strategy, data, POL, i0, i1, equity0=25_000.0, builder=rule.builder, keep_open=True)
    days, booked, trades, state = chain(rule, data, i0, i1)
    assert len(days) == i1 - i0 + 1 and whole.book.trades and state.positions
    for a, b in zip(whole.book.daily, days, strict=True):
        assert (a["date"], a["positions"], a["trades"]) == (b["date"], b["positions"], b["trades"])
        for k in ("start", "end", "cost", "traded", "exposure", "dividends"):
            assert a[k] == pytest.approx(b[k], abs=1e-6), (a["date"], k)
    assert rows(whole.booked) == rows(booked)
    assert [(t.symbol, t.date, t.exit_date, t.hold_days) for t in whole.book.trades] == \
        [(t.symbol, t.date, t.exit_date, t.hold_days) for t in trades]
    assert [t.pnl for t in trades] == pytest.approx([t.pnl for t in whole.book.trades], abs=1e-6)
    assert [p.symbol for p in state.positions] == [p.symbol for p in whole.state.positions]


def test_keep_open_changes_only_the_last_row(fx):
    data, i0 = fx
    (rule,) = ld.rules_for(("trend_momentum",), POL, "balanced")
    a = run_daily(rule.strategy, data, POL, i0, i0 + 40, builder=rule.builder)
    b = run_daily(rule.strategy, data, POL, i0, i0 + 40, builder=rule.builder, keep_open=True)
    assert a.book.daily[:-1] == b.book.daily[:-1] and a.state is None and a.booked == []
    assert b.state.equity == b.book.daily[-1]["end"] == pytest.approx(
        b.state.cash + sum(p.qty * p.mark for p in b.state.positions))


def test_no_resume_with_resting_stops(fx):
    data, i0 = fx
    (rule,) = ld.rules_for(("trend_momentum",), POL, "balanced")
    with pytest.raises(ValueError, match="resting stops"):
        run_daily(rule.strategy, data, POL, i0, i0, protect_atr=3.0, keep_open=True)


# ------------------------------------------------------------------ the daily loss cap at the open (#1910)


def _gap_down(data, i, drop):
    """The fixture with every stock opening `drop` lower on session i (its close untouched)."""
    import copy

    out = copy.copy(data)
    out.raw_o = data.raw_o.copy()
    out.raw_o[i] = np.where(np.isfinite(data.raw_c[i - 1]), data.raw_c[i - 1] * (1 - drop), out.raw_o[i])
    return out


@pytest.fixture(scope="module")
def buys_while_held(fx):
    """A session on which the rule buys while it holds stocks, and the continuous run up to there."""
    data, i0 = fx
    (rule,) = ld.rules_for(("trend_momentum",), POL, "balanced")
    whole = run_daily(rule.strategy, data, POL, i0, i0 + 120, equity0=25_000.0, builder=rule.builder, keep_open=True)
    held = {r["date"]: r["positions"] for r in whole.book.daily}
    i = next(f["i"] for f in whole.fills if f["side"] == "buy" and held[data.dates[f["i"] - 1]] >= 5)
    return data, i0, i, rule


def _run(case, data, i1, **kw):
    _, i0, _, rule = case
    return run_daily(rule.strategy, data, POL, i0, i1, equity0=25_000.0, builder=rule.builder, keep_open=True, **kw)


def test_a_loss_past_the_cap_at_the_open_stops_the_days_buys_and_nothing_else(buys_while_held):
    data, _, i, _ = buys_while_held
    d = _gap_down(data, i, 0.10)
    free, cut = _run(buys_while_held, d, i), _run(buys_while_held, d, i, daily_loss_pct=1.5)
    today = lambda r, side: [(f["symbol"], f["qty"]) for f in r.fills if f["i"] == i and f["side"] == side]  # noqa: E731
    assert today(free, "buy") and today(cut, "buy") == [] and cut.loss_stops == [i]
    assert today(cut, "sell") == today(free, "sell")  # sales go out as ever
    assert free.loss_stops == []


def test_the_stopped_buys_go_out_the_next_session_as_on_the_live_path(buys_while_held):
    data, _, i, _ = buys_while_held
    r = _run(buys_while_held, _gap_down(data, i, 0.10), i + 1, daily_loss_pct=1.5)
    assert [f for f in r.fills if f["i"] == i + 1 and f["side"] == "buy"] and r.carried


def test_a_loss_below_the_cap_or_no_cap_changes_nothing(buys_while_held):
    data, _, i, _ = buys_while_held
    d = _gap_down(data, i, 0.001)
    a, b = _run(buys_while_held, d, i), _run(buys_while_held, d, i, daily_loss_pct=20.0)
    assert a.fills == b.fills and b.loss_stops == []


def test_the_cap_reads_the_open_never_the_close(buys_while_held):
    """The close is not known at 15:50: a day that opens flat and closes 10% lower keeps its buys."""
    import copy

    data, _, i, _ = buys_while_held
    d = copy.copy(_gap_down(data, i, 0.0))
    d.raw_c = data.raw_c.copy()
    d.raw_c[i] *= 0.90
    r = _run(buys_while_held, d, i, daily_loss_pct=1.5)
    assert r.loss_stops == [] and [f for f in r.fills if f["i"] == i and f["side"] == "buy"]
