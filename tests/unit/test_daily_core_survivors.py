"""#546 (weekly mutation testing), target `decision` (engine/daily.py), last pass: the survivors of the branch trial
48253165788 on main @ bcb87e0 (300 of 2,751). Mostly the pieces the runner's tests reach only through whole runs:
the run's ledger view (`RunLedger`: the trade rows, the daily rows, the marks, the splits and dividends), the
daily arrays (`DailyData`: the derived arrays, the venue's bars, the 15:50 copy, the constructors' mapping, the
split and sigma reads), `DailyView.close`, `builder_sizing`'s inputs to the builder, `ended_buys`' window edges,
`carry_targets`' edges and `sessions_window`. Each test states what the code must do, on small hand-made data."""

from __future__ import annotations

import math
import time as _time
import warnings
from datetime import UTC, date, datetime, time, timedelta
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from test_daily_runner_survivors import SYMS, arr, market

from kaibot.engine import daily as dmod
from kaibot.engine.daily import (
    CARRY,
    GAP_ATR,
    SIGMA_FALLBACK,
    UNBOOKED,
    DailyData,
    RunLedger,
    Trade,
    builder_sizing,
    carry_targets,
    ended_buys,
    sessions_window,
)
from kaibot.engine.orders import OrderRecord, St
from kaibot.engine.targets import Target
from kaibot.strategies.base import TargetList

HALF = {"close": 0.01, "open": 0.03, "continuous": 0.02}
A, B = SYMS.index("A"), SYMS.index("B")


def ledger(data=None, amount=100_000.0):
    """A run's ledger whose spread part of a fill is HALF[venue]; `halves` lists every (mid, symbol, i, venue) asked."""
    halves = []

    def half(mid, symbol, i, at):
        halves.append((mid, symbol, i, at))
        return HALF[at]

    return RunLedger("mom", "rule", data if data is not None else market(), amount, 1.0, half=half), halves


def fill(led, i, symbol, side, qty, px, mid, *, at="close", fees=0.0, reason="buy", equity=100_000.0, **kw):
    body = {"i": i, "session": str(led.d.day(i)), "symbol": symbol, "side": side, "qty": qty, "px": px, "mid": mid,
            "reason": reason, "equity": equity, **kw}
    if at is not None:
        body["at"] = at
    if fees is not None:
        body["fees"] = fees
    led.apply("fill", body)


def mark(led, i, **prices):
    led.mark(i, str(led.d.day(i)), prices)


# ------------------------------------------------------------------ RunLedger: the trade rows
def test_a_position_bought_twice_and_sold_in_three_lots_gives_three_exact_trade_rows():
    split = arr(1.0)
    split[12, A] = 2.0  # the first buy's session opens on a split: its risk column uses the ATR in that day's shares
    d = market(split=split)
    led, halves = ledger(d)
    fill(led, 12, "A", "buy", 10, 101.0, 100.0, at="close")
    fill(led, 12, "A", "buy", 30, 104.0, 102.0, at="open", equity=99_000.0)  # the first buy's equity stays
    mark(led, 12, A=104.0)
    led.apply("dividend", {"symbol": "A", "ex_date": "2026-01-20", "per_share": 0.5, "i": 14})
    led.apply("dividend", {"symbol": "A", "ex_date": "2026-01-21", "per_share": 0.25, "i": 14})
    mark(led, 14, A=105.0)
    fill(led, 15, "A", "sell", 10, 108.0, 108.5, at="open", fees=0.25, reason="rank")
    fill(led, 15, "A", "sell", 29, 110.0, 109.0, at="close", fees=0.75, reason="resize")
    mark(led, 15, A=110.0)
    fill(led, 17, "A", "sell", 1, 112.0, 112.5, at=None, fees=None, reason="stop")  # no venue, no fees: close, 0
    mark(led, 17)

    risk0 = 10 * GAP_ATR * float(d.atr14[11, A]) / 2.0  # ATR(14) of the close before, in the new shares
    q = 40
    half_ = (0.01 * 10 + 0.03 * 30) / q
    imp_ = ((101.0 - 100.0 - 0.01) * 10 + (104.0 - 102.0 - 0.03) * 30) / q
    fill_ = (101.0 * 10 + 104.0 * 30) / q
    mid_ = (100.0 * 10 + 102.0 * 30) / q
    risk = risk0 * q / 10
    divs = 0.75 * q
    d0, dates = d.dates[12], d.dates

    def row(i, lot, px, mid, h, fees, reason, at, risk_, divs_):
        return Trade("A", d0, dates[i], i - 12, float(lot), fill_, px, math.nan, reason, (px - fill_) * lot - fees,
                     risk_, (mid - mid_) * lot, (half_ + h) * lot, (imp_ + abs(px - mid) - h) * lot, 0.0, fees, False,
                     100_000.0, "rule", "mom", at, divs_)

    want = [row(15, 10, 108.0, 108.5, 0.03, 0.25, "rank", "open", risk * 10 / 40, divs * 10 / 40),
            row(15, 29, 110.0, 109.0, 0.01, 0.75, "resize", "close", risk * 30 / 40 * 29 / 30,
                divs * 30 / 40 * 29 / 30),
            row(17, 1, 112.0, 112.5, 0.01, 0.0, "stop", "close", risk * 30 / 40 / 30, divs * 30 / 40 / 30)]
    got = led.book.trades
    assert len(got) == 3 and "A" not in led.stats
    for g, w in zip(got, want, strict=True):
        for f in Trade.__dataclass_fields__:
            gv, wv = getattr(g, f), getattr(w, f)
            if isinstance(wv, float) and math.isnan(wv):
                assert math.isnan(gv), f
            elif isinstance(wv, float):
                assert gv == pytest.approx(wv, rel=1e-12, abs=1e-9), f
            else:
                assert gv == wv and type(gv) is type(wv), f
    # every fill asked for its spread at its own venue, and a fill without a venue at the close
    assert [h[3] for h in halves] == ["close", "open", "open", "close", "close"]
    assert halves[0] == (100.0, "A", 12, "close")
    # the run's totals and each day's row
    assert led.book.bought == pytest.approx(101.0 * 10 + 104.0 * 30)
    assert led.book.sold == pytest.approx(108.0 * 10 + 110.0 * 29 + 112.0)
    assert led.book.dividends == pytest.approx(30.0)
    day12, day14, day15, day17 = led.book.daily
    assert (day12["cost"], day12["traded"], day12["trades"], day12["dividends"]) == pytest.approx(
        ((101 - 100) * 10 + (104 - 102) * 30, 1010 + 3120, 0, 0.0))
    assert (day14["cost"], day14["traded"], day14["trades"], day14["dividends"]) == pytest.approx((0, 0, 0, 30.0))
    assert (day15["cost"], day15["traded"], day15["trades"]) == pytest.approx(
        ((108.5 - 108) * 10 + 0.25 + (109 - 110) * 29 + 0.75, 1080 + 3190, 2))
    assert (day17["cost"], day17["traded"], day17["trades"], day17["positions"]) == pytest.approx((0.5, 112, 1, 0))


def test_a_sale_of_all_but_one_share_keeps_the_last_shares_statistics():
    led, _ = ledger()
    fill(led, 12, "A", "buy", 40, 100.0, 100.0)
    fill(led, 13, "A", "sell", 39, 101.0, 101.0, reason="rank")
    assert led.stats["A"].qty == 1
    fill(led, 14, "A", "sell", 1, 102.0, 102.0, reason="rank")
    assert [t.qty for t in led.book.trades] == [39, 1] and "A" not in led.stats


def test_a_delisted_sale_has_no_spread_and_no_impact():
    led, halves = ledger()
    fill(led, 12, "B", "buy", 5, 51.0, 50.0)
    fill(led, 14, "B", "sell", 5, 50.0, 51.0, reason="delisted")  # its mid is not read for a cost
    assert len(halves) == 1  # only the buy asked for a spread
    t = led.book.trades[0]
    assert t.cost_spread == pytest.approx(0.01 * 5) and t.cost_impact == pytest.approx((51 - 50 - 0.01) * 5)
    assert (t.reason, t.entry_at, t.cost_fees, t.pnl) == ("delisted", "close", 0.0, pytest.approx(-5.0))


def test_a_new_ledger_starts_its_book_at_the_amount_and_its_day_at_zero():
    led, _ = ledger(amount=50_000.0)
    assert led.book.equity == 50_000.0 and led.equity == 50_000.0
    mark(led, 3)
    r = led.book.daily[0]
    assert (r["start"], r["end"], r["pnl"], r["cost"], r["traded"], r["dividends"], r["trades"], r["positions"]) == (
        50_000.0, 50_000.0, 0.0, 0.0, 0.0, 0.0, 0, 0)
    assert r["date"] == led.d.dates[3] and r["exposure"] == 0.0


# ------------------------------------------------------------------ RunLedger: splits
def test_a_whole_split_rescales_the_position_and_writes_no_cash_row():
    led, _ = ledger()
    fill(led, 12, "A", "buy", 10, 100.0, 99.5)
    led.apply("split", {"symbol": "A", "ex_date": "2026-01-21", "ratio": 2.0, "i": 14, "price": 55.0})
    assert led.book.trades == [] and led.pos == {"A": 20.0}
    p = led.stats["A"]
    assert (p.qty, p.fill, p.mid, p.half, p.imp) == pytest.approx((20, 50.0, 49.75, 0.005, 0.245))
    fill(led, 15, "A", "sell", 20, 60.0, 60.0, reason="rank")
    t = led.book.trades[0]
    assert (t.qty, t.entry, t.gross_pnl, t.cost_spread, t.cost_impact) == pytest.approx(
        (20, 50.0, (60 - 49.75) * 20, (0.005 + 0.01) * 20, (0.245 - 0.01) * 20))


def test_a_split_that_leaves_a_fraction_pays_it_in_cash_on_its_own_trade_row():
    led, _ = ledger()
    fill(led, 12, "B", "buy", 3, 60.0, 59.0)  # half 0.01, impact 0.99
    led.apply("split", {"symbol": "B", "ex_date": "2026-01-21", "ratio": 1.5, "i": 14, "price": 40.0})
    (t,) = led.book.trades
    assert (t.symbol, t.reason, t.entry_at, t.qty, t.exit, t.cost_fees) == ("B", "cash_in_lieu", "open",
                                                                       pytest.approx(0.5), 40.0, 0.0)
    assert t.entry == pytest.approx(40.0) and t.pnl == pytest.approx(0.0)
    assert t.cost_spread == pytest.approx(0.01 / 1.5 * 0.5) and t.cost_impact == pytest.approx(0.99 / 1.5 * 0.5)
    assert t.gross_pnl == pytest.approx((40.0 - 59.0 / 1.5) * 0.5)
    assert led.stats["B"].qty == pytest.approx(4.0) and led.pos == {"B": 4.0}


def test_a_split_without_a_price_keeps_the_fraction_and_writes_no_row():
    led, _ = ledger()
    fill(led, 12, "B", "buy", 3, 60.0, 59.0)
    led.apply("split", {"symbol": "B", "ex_date": "2026-01-21", "ratio": 1.5, "i": 14})
    assert led.book.trades == [] and led.stats["B"].qty == pytest.approx(4.5)


# ------------------------------------------------------------------ RunLedger: the marks and the daily rows
def test_the_mark_entry_prices_held_names_only_and_reports_the_days_result():
    led, _ = ledger()
    fill(led, 12, "A", "buy", 10, 100.0, 100.0)
    mark(led, 12, A=101.0, B=50.0, C=math.nan)  # B is not held, C has no price
    kind, body = led.entries[-1]
    assert kind == "mark" and body["prices"] == {"mom|A": 101.0}
    assert (body["pnl_venue"], body["pnl_shadow"]) == pytest.approx((10.0, 10.0))
    c = led.lb.closes[-1]
    assert (c.pnl_venue, c.pnl_shadow) == pytest.approx((10.0, 10.0)) and led.lb.days[-1] == pytest.approx(10.0)
    assert led.equity == pytest.approx(100_010.0)
    # a held name without a price keeps its last mark; one never marked counts at its cost
    fill(led, 13, "B", "buy", 5, 50.0, 50.0)
    mark(led, 13, A=math.nan)
    _, body = led.entries[-1]
    assert body["prices"] == {} and (body["pnl_venue"], body["pnl_shadow"]) == pytest.approx((0.0, 0.0))
    mark(led, 14, A=99.0, B=52.0)
    _, body = led.entries[-1]
    assert body["pnl_venue"] == pytest.approx(-20.0 + 10.0)


@pytest.mark.parametrize("amount, px, overdraft", [(0.0, 1e-6, False), (0.0, None, False), (0.0, 0.5, True)])
def test_an_overdraft_beyond_a_micro_dollar_is_recorded(amount, px, overdraft):
    led, _ = ledger(amount=amount)
    if px is not None:
        fill(led, 12, "C", "buy", 1, px, px)
    mark(led, 12, C=px if px is not None else math.nan)
    assert led.overdrafts == ([(str(led.d.day(12)), pytest.approx(-px))] if overdraft else [])


def test_exposure_is_invested_over_equity_and_zero_without_equity():
    led, _ = ledger(amount=0.0)
    fill(led, 12, "C", "buy", 1, 0.5, 0.5)
    mark(led, 12, C=0.5)  # equity 0: no exposure (and no division)
    assert led.book.daily[-1]["exposure"] == 0.0
    led, _ = ledger(amount=0.75)
    fill(led, 12, "C", "buy", 1, 0.5, 0.5)
    mark(led, 12, C=0.5)  # equity 0.75, invested 0.5
    assert led.book.daily[-1]["exposure"] == pytest.approx(0.5 / 0.75)


# ------------------------------------------------------------------ DailyData: the derived arrays
def test_a_missing_close_is_carried_five_sessions_and_no_more():
    raw_c = market().raw_c.copy()
    raw_c[20:27, A] = np.nan
    d = market(raw_c=raw_c)
    assert d.px[24, A] == raw_c[19, A] and np.isnan(d.px[25, A]) and np.isnan(d.px[26, A])
    assert d.px[27, A] == raw_c[27, A]


def test_adv_is_the_20_session_dollar_volume_mean_with_at_least_15():
    d = market()
    dv = d.px[:, A] * d.raw_v[:, A]
    assert np.isnan(d.adv[13, A]) and d.adv[14, A] == pytest.approx(dv[:15].mean(), rel=1e-12)
    assert d.adv[16, A] == pytest.approx(dv[:17].mean(), rel=1e-12)
    assert d.adv[30, A] == pytest.approx(dv[11:31].mean(), rel=1e-12)


def flat(price, volume):
    """Every session at these prices and share volumes (one per column of SYMS)."""
    c = np.ones((40, len(SYMS))) * np.array(price, dtype=float)
    v = np.ones((40, len(SYMS))) * np.array(volume, dtype=float)
    return dict(sig_c=c.copy(), sig_h=c + 1, sig_l=c - 1, raw_o=c.copy(), raw_c=c.copy(), raw_h=c + 1,
                raw_l=c - 1, raw_v=v, v_first=v / 10, v_last=v / 10, sig_unfilled_c=c.copy())


def test_the_universe_filter_takes_five_dollars_and_fifty_million_exactly_and_stocks_only():
    # A at $5 and $50M a day exactly; B below $5 with a big volume; C liquid enough in price, not in volume;
    # SPY above both, but not a stock
    a = flat([5.0, 4.99, 100.0, 400.0], [1e7, 1e9, 1e4, 1e9])
    d = market(**a)
    assert d.adv[25, A] == 5e7
    assert d.ok[25].tolist() == [True, False, False, False]
    member = np.ones((40, len(SYMS)), dtype=bool)
    assert market(member=member, **a).ok[25].tolist() == [True, False, False, False]
    member[:, A] = False
    assert market(member=member, **a).ok[25].tolist() == [False, False, False, False]


def test_a_market_without_stocks_has_nothing_to_trade():
    d = market(stocks=np.array([], dtype=int))
    assert not d.ok.any()


def test_the_derived_arrays_raise_no_floating_point_warnings():
    """A close of 0 or a 0 / 0 factor gives inf or NaN rows quietly (they are filtered), never a warning."""
    m = market()
    raw_c, sig_c, unf = m.raw_c.copy(), m.sig_c.copy(), m.sig_unfilled_c.copy()
    raw_c[5, A], unf[5, A] = 0.0, 0.0  # 0 / 0: invalid
    raw_c[6, A] = 0.0  # x / 0: divide
    sig_c[7, B] = 0.0  # the next return divides by 0
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        market(raw_c=raw_c, sig_c=sig_c, sig_unfilled_c=unf)


def test_the_atrs_are_in_each_sessions_raw_dollars_with_their_minimum_counts():
    plain = market()
    c, h, lo = plain.sig_c, plain.sig_h, plain.sig_l
    adj = market(sig_c=2 * c, sig_h=2 * h, sig_l=2 * lo, sig_unfilled_c=2 * c)  # adjusted at twice the raw level
    np.testing.assert_allclose(adj.atr20, plain.atr20, rtol=1e-12, equal_nan=True)
    np.testing.assert_allclose(adj.atr14, plain.atr14, rtol=1e-12, equal_nan=True)
    prev = np.r_[np.nan, c[:-1, A]]
    tr = np.fmax(np.fmax(h[:, A] - lo[:, A], np.abs(h[:, A] - prev)), np.abs(lo[:, A] - prev))
    assert plain.atr20[30, A] == pytest.approx(tr[11:31].mean(), rel=1e-12)
    assert plain.atr20[14, A] == pytest.approx(tr[:15].mean(), rel=1e-12) and np.isnan(plain.atr20[13, A])
    assert plain.atr14[30, A] == pytest.approx(tr[17:31].mean(), rel=1e-12)
    assert plain.atr14[9, A] == pytest.approx(tr[:10].mean(), rel=1e-12) and np.isnan(plain.atr14[8, A])


def test_sigma_is_the_20_return_standard_deviation_per_minute():
    d = market()
    c = d.sig_c[:, A]
    ret = c[1:] / c[:-1] - 1  # ret[t - 1] is session t's return
    assert np.isnan(d.sigma[19, A]) and np.isnan(d.sigma[0, A])
    assert d.sigma[20, A] == pytest.approx(np.std(ret[0:20], ddof=1) / math.sqrt(390), rel=1e-9)
    assert d.sigma[30, A] == pytest.approx(np.std(ret[10:30], ddof=1) / math.sqrt(390), rel=1e-9)


def test_sigma_at_reads_the_row_before_and_falls_back_without_a_positive_number():
    d = market()
    assert d.sigma_at(31, A) == float(d.sigma[30, A]) and d.sigma_at(30, A) == float(d.sigma[29, A])
    assert math.isfinite(d.sigma[-1, A])
    assert d.sigma_at(0, A) == SIGMA_FALLBACK  # no row before the first
    assert d.sigma_at(5, A) == SIGMA_FALLBACK  # fewer than 20 returns
    d.sigma[30, A] = 0.0
    assert d.sigma_at(31, A) == SIGMA_FALLBACK
    d.sigma[30, A] = np.inf
    assert d.sigma_at(31, A) == SIGMA_FALLBACK


def test_split_at_takes_a_positive_finite_ratio_else_one():
    assert market().split_at(5, A) == 1.0  # no splits at all
    split = arr(1.0)
    split[5, :] = [3.0, np.nan, 0.0, -2.0]
    d = market(split=split)
    assert [d.split_at(5, j) for j in range(4)] == [3.0, 1.0, 1.0, 1.0]
    split[6, A] = np.inf
    assert market(split=split).split_at(6, A) == 1.0


# ------------------------------------------------------------------ DailyData: the 15:50 copy and the venue's bars
def test_with_1550_keeps_float_copies_and_checks_both_shapes():
    d = market()
    ones = np.ones(d.raw_c.shape, dtype=int)
    out = d.with_1550(ones, ones)
    assert out.raw_1550.dtype == np.float64 and out.v_1550.dtype == np.float64 and d.raw_1550 is None
    with pytest.raises(ValueError, match="15:50 arrays must be"):
        d.with_1550(ones, ones[:-1])
    with pytest.raises(ValueError, match="15:50 arrays must be"):
        d.with_1550(ones[:-1], ones)


def test_the_venues_bars_fill_a_missing_open_high_and_low_and_carry_vw():
    m = market()
    raw_o, raw_h, raw_l = m.raw_o.copy(), m.raw_h.copy(), m.raw_l.copy()
    raw_o[10, A], raw_h[11, A], raw_l[12, A] = np.nan, np.nan, np.nan
    d = market(raw_o=raw_o, raw_h=raw_h, raw_l=raw_l)
    f = d.bar_history().frames["A"]
    assert list(f.columns) == ["ts", "o", "h", "l", "c", "v", "vw"] and list(f.index) == list(range(80))
    o, c = f.iloc[0::2].reset_index(drop=True), f.iloc[1::2].reset_index(drop=True)  # opening, closing prints
    assert o["o"][10] == d.raw_c[10, A] and c["vw"][10] == d.raw_c[10, A] and o["vw"][10] == d.raw_c[10, A]
    assert c["h"][11] == max(d.raw_o[11, A], d.raw_c[11, A]) and c["l"][12] == min(d.raw_o[12, A], d.raw_c[12, A])
    assert c["h"][13] == raw_h[13, A] and c["l"][13] == raw_l[13, A] and f["o"].dtype == np.float64


def test_the_1550_bar_is_at_1550_new_york_at_its_own_price_and_volume_or_the_closes():
    d0 = market()
    p, v = d0.raw_c - 0.1, np.full(d0.raw_c.shape, 777.0)
    p[10, A], p[11, A], p[12, A] = 0.0, 0.5, np.nan
    v[10, A], v[11, A], v[12, A] = np.nan, 0.0, 0.5
    d = d0.with_1550(p, v)
    f = d.bar_history(at_1550=True).frames["A"]
    assert list(f.columns) == ["ts", "o", "h", "l", "c", "v", "vw"] and list(f.index) == list(range(120))
    b = f.iloc[1::3].reset_index(drop=True)  # 09:30, 15:50, 15:59 each session
    day = pd.Timestamp(d.dates[3])
    assert b["ts"][3] == (day + pd.Timedelta(hours=15, minutes=50)).tz_localize("America/New_York").tz_convert(UTC)
    vl = d.v_last[:, A]
    for k in ("o", "h", "l", "c", "vw"):
        assert b[k][3] == p[3, A] and b[k][10] == d.raw_c[10, A] and b[k][11] == 0.5 and b[k][12] == d.raw_c[12, A]
    assert b["v"][3] == 777.0 and b["v"][10] == vl[10] and b["v"][11] == vl[11] and b["v"][12] == 0.5
    assert not f[["o", "h", "l", "c", "v", "vw"]].isna().any().any()


# ------------------------------------------------------------------ DailyData.from_market
def bundle(*, actions=None, sector=True, stocks=(0, 1, 2)):
    m0 = market()
    dates = [date(2026, 1, 2) + timedelta(days=int(x)) for x in range(40)]
    sig = SimpleNamespace(c=m0.sig_c, h=m0.sig_h, l=m0.sig_l)
    raw = SimpleNamespace(dates=dates, symbols=tuple(SYMS), o=m0.raw_o, c=m0.raw_c, h=m0.raw_h, l=m0.raw_l,
                          v_first=m0.v_first, v_last=m0.v_last, v=m0.raw_v)
    m = SimpleNamespace(sig=sig, raw=raw, actions=actions, stocks=list(stocks), spy=np.int64(3),
                        member=np.ones((40, 4), dtype=bool), terminal={2: (30, -0.5)}, exits={np.int64(1): (12, 20)},
                        spy_tr=np.full(40, 0.001), universe="pit", notes={"n": 1})
    if sector:
        m.sector = {0: "Tech", 2: "Energy"}
    return m


def test_from_market_maps_every_array_and_field():
    split, div = arr(1.0), arr(0.0)
    m = bundle(actions=(split, div))
    d = DailyData.from_market(m)
    assert d.dates.dtype == np.dtype("datetime64[D]") and d.day(0) == date(2026, 1, 2)
    assert d.symbols == SYMS and d.stocks.dtype.kind == "i" and d.stocks.tolist() == [0, 1, 2] and d.spy == 3
    assert d.member is m.member and d.split is split and d.div is div and d.spy_tr is m.spy_tr
    assert d.terminal == {2: (30, -0.5)} and d.exits == {1: [12, 20]} and type(next(iter(d.exits))) is int
    assert d.universe == "pit" and d.notes == {"n": 1} and d.notes is not m.notes
    assert d.sector == {"A": "Tech", "C": "Energy"}
    assert d.sig_unfilled_c is m.sig.c and d.raw_c is m.raw.c


def test_from_market_without_actions_or_sectors_or_stocks():
    d = DailyData.from_market(bundle(sector=False, stocks=()))
    assert d.split is None and d.div is None and d.sector == {} and not d.ok.any()


# ------------------------------------------------------------------ DailyView.close
def test_the_view_shows_the_last_n_closes_padded_before_the_first_session():
    d = market()
    w = d.view(2).close(5)
    assert w.shape == (5, 4) and w.dtype == np.float64
    assert np.isnan(w[:2]).all() and (w[2:] == d.sig_c[0:3]).all()
    assert (d.view(2).close(3) == d.sig_c[0:3]).all()
    assert (d.view(5).close(2) == d.sig_c[4:6]).all()
    assert (d.view(0).close(1) == d.sig_c[0:1]).all()


# ------------------------------------------------------------------ builder_sizing: what the builder is given
class SpyBuilder:
    """Records the builder's inputs; answers with the plan it is given."""

    def __init__(self, sequence=(), targets=None, skipped=(), guarded=None):
        self.answer = SimpleNamespace(sequence=list(sequence), targets=targets or {}, skipped=list(skipped),
                                      guarded=guarded or {})
        self.calls = []

    def build(self, lists, current, market, *, equity, cash):
        self.calls.append(SimpleNamespace(lists=lists, current=current, market=market, equity=equity, cash=cash))
        return self.answer


def test_builder_sizing_prices_each_name_in_the_sessions_shares_with_its_sector():
    i, k = 20, 19
    split = arr(1.0)
    split[i, SYMS.index("C")] = 2.0
    C, S = SYMS.index("C"), SYMS.index("SPY")
    raw_c = market().raw_c.copy()
    raw_c[13:20, S] = np.nan  # SPY held without a carried close: no ATR, so the builder keeps it
    d = market(split=split, raw_c=raw_c, sector={"A": "Tech", "C": "Energy", "SPY": "Index"})
    assert np.isnan(d.px[k, S]) and math.isfinite(d.atr20[k, S])
    held = {"A": (10.0, float(d.px[k, A])), "B": (5.0, 49.0), "SPY": (2.0, 401.0)}
    tl = TargetList("mom", d.day(i), {"A": 1.0, "B": 1.0, "C": 1.0})
    b = SpyBuilder()
    plan = builder_sizing(b, tl, held, {"B": "stop"}, d, i, 90_000.0, 1_000.0)
    (call,) = b.calls
    assert call.lists[0].weights == {"A": 1.0, "C": 1.0} and call.lists[0].strategy == "mom"  # B's sale is pending
    assert call.current == {("mom", "A"): 10.0, ("mom", "B"): 5.0, ("mom", "SPY"): 2.0}
    assert (call.equity, call.cash) == (90_000.0, 1_000.0)
    mk = call.market
    assert list(mk) == ["A", "B", "SPY", "C"]
    assert (mk["A"].px, mk["A"].atr20, mk["A"].sector) == (held["A"][1], float(d.atr20[k, A]), "Tech")
    assert (mk["B"].px, mk["B"].atr20, mk["B"].sector) == (49.0, float(d.atr20[k, B]), None)
    assert mk["SPY"].px == 401.0 and math.isnan(mk["SPY"].atr20) and mk["SPY"].sector == "Index"
    assert (mk["C"].px, mk["C"].atr20, mk["C"].sector, mk["C"].can_open) == (
        float(d.px[k, C]) / 2, float(d.atr20[k, C]) / 2, "Energy", True)
    assert plan.basis_gaps == ["B"]


@pytest.mark.parametrize("raw_ok, a14, can_open", [(True, 0.5, True), (True, 0.0, False), (True, np.nan, False),
                                                   (False, 0.5, False), (False, np.nan, False)])
def test_builder_sizing_opens_a_name_only_with_the_previous_close_and_a_positive_atr14(raw_ok, a14, can_open):
    i, k = 20, 19
    d = market()
    if not raw_ok:
        d.raw_c[k, B] = np.nan
    d.atr14[k, B] = a14
    b = SpyBuilder()
    builder_sizing(b, TargetList("mom", d.day(i), {"B": 1.0}), {}, {}, d, i, 1e5, 1e5)
    assert b.calls[0].market["B"].can_open is can_open


def test_builder_sizing_reads_the_builders_plan_back():
    from kaibot.risk.portfolio import Skip

    d = market()
    held = {"A": (10.0, 1.0), "B": (5.0, 1.0), "C": (3.0, 1.0), "SPY": (4.0, 1.0)}
    seq = [("mom", s) for s in ("A", "B", "C", "SPY")]
    b = SpyBuilder(sequence=seq, targets={("mom", "A"): 0, ("mom", "B"): 0, ("mom", "C"): 1, ("mom", "SPY"): 6},
                   skipped=[Skip("mom", "A", "unaffordable"), Skip("mom", "X", "name_cap")],
                   guarded={("mom", "C"): "cash floor"})
    tl = TargetList("mom", d.day(20), {"C": 1.0}, features={"sell": {"A": "below its 100-day average", "B": "x"}})
    plan = builder_sizing(b, tl, held, {"B": "stop"}, d, 20, 1e5, 1e5)
    assert plan.sell == {"A": "below its 100-day average", "B": "stop"}  # a pending sale keeps its own reason
    assert plan.resize == [("C", 1.0), ("SPY", 6.0)] and plan.buy == []
    assert plan.skipped == 0 and plan.guarded == {"C": "cash floor"}


# ------------------------------------------------------------------ ended_buys: the window's edges, the loop
S0, S1, S2, S3 = "2026-08-03", "2026-08-04", "2026-08-05", "2026-08-06"
_n = [0]


def rec(symbol, side="buy", state=St.FILLED, session=S1, purpose="target", strategy="mom", booked=0.0, cum=None,
        reason=None, created="", **kw):
    _n[0] += 1
    return OrderRecord(coid=f"kb7-{strategy}-{symbol}-{purpose}-{_n[0]}", strategy=strategy, symbol=symbol, side=side,
                       qty=10.0, purpose=purpose, session=session, state=state, booked=booked,
                       cum=booked if cum is None else cum, reason=reason, created=created, **kw)


def ended(*records, since=S1, before=S3, failsafe=None, **kw):
    om = SimpleNamespace(orders={r.coid: r for r in records}, failsafe_sales=failsafe or {})
    return ended_buys(om, "mom", since, before, **kw)


def test_ended_buys_an_intent_without_a_time_comes_first_in_its_session():
    assert ended(rec("A", state=St.FILLED, created=None, booked=10),
                 rec("A", state=St.CANCELED, created="2026-08-04T19:50")) == {"A": "canceled"}


def test_ended_buys_reads_every_record_after_one_it_leaves_out():
    later = rec("Z", session=S2, booked=10)  # sorted after each record below
    assert ended(rec("A", strategy="other", session=S1), later) == {"Z": "filled"}
    assert ended(rec("B", side="sell", session=S1), later) == {"B": "sold", "Z": "filled"}
    assert ended(rec("C", session=S0), later) == {"Z": "filled"}  # before the window
    assert ended(rec("D", state=St.REJECTED, reason="lost: never sent"), later) == {"Z": "filled"}
    c = rec("E", state=St.CANCELED, order_id="o9")
    assert ended(c, later, failsafe_cancels=["o9"]) == {"Z": "filled"}


def test_ended_buys_the_first_session_of_the_window_counts():
    assert ended(rec("A", side="sell", session=S1)) == {"A": "sold"}
    assert ended(rec("A", side="sell", purpose="stop", session=S1, booked=1.0)) == {"A": "sold"}
    fs = {"x": ({"session": S1, "symbol": "A"}, [("mom", 1.0)], set())}
    assert ended(failsafe=fs) == {"A": "sold"}


def test_ended_buys_a_share_is_enough_and_a_hair_is_not():
    assert ended(rec("A", side="sell", purpose="stop", session=S2, booked=1e-9)) == {}
    fs = {"x": ({"session": S2, "symbol": "A"}, [("mom", 1e-9)], set())}
    assert ended(failsafe=fs) == {}
    assert ended(rec("A", state=St.FILLED, booked=0.0, cum=1e-9)) == {"A": "filled"}
    assert ended(rec("A", state=St.FILLED, booked=9.5, cum=10.0)) == {"A": UNBOOKED}


def test_ended_buys_compares_the_shares_with_the_base_plus_every_booked_buy():
    assert ended(base={"B": 1.0}, held={}) == {"B": "sold"}  # a one-share name no longer held
    assert ended(base={"B": 1e-6}, held={}) == {}  # within the tolerance
    buy = rec("A", booked=10)
    assert ended(buy, base={}, held={"A": 10.0}) == {"A": "filled"}  # bought since, not in the base
    two = (rec("A", booked=5, session=S1), rec("A", booked=5, session=S2))
    assert ended(*two, base={"A": 0.0}, held={"A": 7.0}) == {"A": "sold"}
    assert ended(*two, base={"A": 0.0}, held={"A": 10.0}) == {"A": "filled"}


# ------------------------------------------------------------------ carry_targets: the edges
def carry_rule(market_filter=None):
    def signals(v):
        n = len(v.symbols)
        return np.ones(n), np.ones(n, dtype=bool), lambda j: None

    r = SimpleNamespace(signals=signals)
    if market_filter is not None:
        r.market_filter = market_filter
    return r


def test_carry_a_one_share_buy_not_held_and_a_buy_one_share_short():
    d = market()
    out, _ = carry_targets(carry_rule(False), "mom", [("A", 1, "buy"), ("B", 5, "buy")], {"B": 4.0}, d, 30, 32, {})
    assert out == [Target("mom", "A", 1, CARRY, {"why": CARRY}), Target("mom", "B", 5, CARRY, {"why": CARRY})]


def test_carry_a_rule_without_a_market_filter_is_never_risk_off():
    spy = np.linspace(400, 200, 260)  # SPY falling all year: below its 200-day average at the end
    n = len(spy)
    base = market(n=n)
    sig_c = np.tile(spy[:, None], (1, 4))
    d = market(n=n, sig_c=sig_c, raw_c=base.raw_c, sig_unfilled_c=base.raw_c)
    from kaibot.strategies.momentum import SMA_MARKET, market_on

    v = d.view(n - 2)
    assert not market_on(v.close(SMA_MARKET)[:, v.spy])
    assert carry_targets(carry_rule(True), "mom", [("A", 5, "buy")], {}, d, n - 4, n - 2, {})[1]["risk_off"] is True
    out, note = carry_targets(carry_rule(), "mom", [("A", 5, "buy")], {}, d, n - 4, n - 2, {})
    assert [t.symbol for t in out] == ["A"] and note["risk_off"] is False


# ------------------------------------------------------------------ sessions_window, _at
def test_sessions_window_takes_whole_days_and_its_edges():
    d = market()
    days = [d.day(i) for i in range(40)]
    assert sessions_window(d, "2025-12-01", "2027-01-01") == (1, 39)  # from session 1 at the earliest
    assert sessions_window(d, str(days[5]), str(days[30])) == (5, 30)  # both ends are sessions: both in
    assert sessions_window(d, days[5], days[30]) == (5, 30)
    noon = datetime.combine(days[5], time(12)), datetime.combine(days[30], time(12))
    assert sessions_window(d, *noon) == (5, 30)  # the day of a datetime, not its time
    assert sessions_window(d, str(days[4] + timedelta(days=1)), str(days[30] - timedelta(days=1))) == (5, 29)


def test_session_times_are_utc_whatever_the_machines_zone(monkeypatch):
    monkeypatch.setenv("TZ", "Asia/Tokyo")
    _time.tzset()
    try:
        t = dmod._at(date(2026, 8, 4), time(15, 59))
        assert t.utcoffset() == timedelta(0) and t == datetime(2026, 8, 4, 19, 59, tzinfo=UTC)
    finally:
        monkeypatch.undo()
        _time.tzset()
