"""#546 (weekly mutation testing), target `decision` (engine/daily.py), third pass: the research runner `run_daily`
and the venue's stand-in corporate actions `_venue_actions`, on a small synthetic market (three stocks and SPY,
40 sessions) and a scripted strategy, so each run takes a few hundredths of a second. Each test states what the run
must do: the orders, the fills and where they price, the ledger's entries, the daily rows, the corporate actions,
the stops, and the argument checks. Written for the survivors left after #1072."""

from __future__ import annotations

import math
from types import SimpleNamespace

import numpy as np
import pytest

from kaibot.engine import daily as dmod
from kaibot.engine.daily import CARRY, DailyData, _venue_actions, run_daily
from kaibot.engine.orders import St
from kaibot.risk.profiles import load_profiles
from kaibot.strategies.base import TargetList

POL = load_profiles()["balanced"]
SYMS = ["A", "B", "C", "SPY"]
N = 40
I0, I1 = 25, 35


class Scripted:
    """A multi-day rule whose target lists are given: after the close of session k, `plan[k]` (weights), else
    nothing. Its limits are those of a momentum rule (`momentum_builder` reads them)."""

    name, rule, atr_risk, max_names, market_filter = "scr", "scr-rule", 0.002, 10, False

    def __init__(self, plan, resize=True, buyable=()):
        self.plan, self.resize, self.seen, self.buyable = plan, resize, [], set(buyable)

    def signals(self, v):
        """What the carry reads (#363): every stock scored, in the universe only if `buyable`."""
        ok = np.array([s in self.buyable for s in v.symbols])
        return np.ones(len(v.symbols)), ok, lambda j: None

    def on_event(self, ctx):
        self.seen.append((ctx.view.k, str(ctx.session), str(ctx.fill_session), dict(ctx.held)))
        w = self.plan.get(ctx.view.k)
        if w is None:
            return None
        return TargetList(self.name, ctx.fill_session, dict(w), resize=self.resize)


def market(n=N, base=(100.0, 50.0, 20.0, 400.0), **kw) -> DailyData:
    dates = np.busday_offset(np.datetime64("2026-01-02"), np.arange(n), roll="forward").astype("datetime64[D]")
    base = np.array(base)
    t = np.arange(n)[:, None]
    c = base[None, :] * (1 + 0.001 * t) + np.where(t % 2, 0.5, -0.5)
    h = c + 1.0 + 0.02 * t  # the range widens: ATR(20) and ATR(14) differ from one session to the next
    v = 2e6 * (1 + 0.05 * t) * np.ones((1, len(SYMS)))  # and so do the volumes and the ADV
    a = dict(dates=dates, symbols=list(SYMS), sig_c=c.copy(), sig_h=h, sig_l=c - 1.0, raw_o=c - 0.2,
             raw_c=c.copy(), raw_h=h.copy(), raw_l=c - 1.0, v_first=v / 10, v_last=v / 10, raw_v=v,
             stocks=np.array([0, 1, 2]), spy=3, sig_unfilled_c=c.copy())
    a.update(kw)
    return DailyData(**a)


def arr(value=np.nan, n=N):
    return np.full((n, len(SYMS)), value, dtype=float)


BUY_AB = {I0 - 1: {"A": 1.0, "B": 0.5}}


def kinds(run, kind):
    return [b for k, b in run.ledger.entries if k == kind]


# ------------------------------------------------------------------ _venue_actions
def broker_with(**pos):
    return SimpleNamespace(pos={s: dict(p) for s, p in pos.items()})


def test_venue_actions_leaves_a_symbol_not_held_alone():
    b = broker_with(A={"qty": 10, "avg_entry_price": 100.0})
    _venue_actions(b, "B", split=2.0)
    _venue_actions(b, "B", delist=True)
    assert b.pos == {"A": {"qty": 10, "avg_entry_price": 100.0}}


def test_venue_actions_delists_only_that_position():
    b = broker_with(A={"qty": 10, "avg_entry_price": 100.0}, B={"qty": 5, "avg_entry_price": 50.0})
    _venue_actions(b, "A", split=2.0, delist=True)  # a delisting ignores the ratio
    assert b.pos == {"B": {"qty": 5, "avg_entry_price": 50.0}}


def test_venue_actions_split_multiplies_the_shares_and_divides_the_price():
    b = broker_with(A={"qty": "10", "avg_entry_price": "100"}, B={"qty": 5, "avg_entry_price": 50.0})
    _venue_actions(b, "A", split=2.0)
    assert b.pos["A"] == {"qty": 20, "avg_entry_price": 50.0}
    assert type(b.pos["A"]["qty"]) is int and type(b.pos["A"]["avg_entry_price"]) is float
    assert b.pos["B"] == {"qty": 5, "avg_entry_price": 50.0}


def test_venue_actions_keeps_a_fraction_of_a_share_as_a_float():
    b = broker_with(A={"qty": 3, "avg_entry_price": 90.0})
    _venue_actions(b, "A", split=1.5)
    assert b.pos["A"] == {"qty": 4.5, "avg_entry_price": 60.0} and type(b.pos["A"]["qty"]) is float
    b = broker_with(A={"qty": 3, "avg_entry_price": 90.0})
    _venue_actions(b, "A", split=0.5)  # a reverse split
    assert b.pos["A"] == {"qty": 1.5, "avg_entry_price": 180.0}


def test_venue_actions_default_is_no_split():
    b = broker_with(A={"qty": 7.0, "avg_entry_price": 30.0})
    _venue_actions(b, "A")
    assert b.pos["A"] == {"qty": 7, "avg_entry_price": 30.0} and type(b.pos["A"]["qty"]) is int


# ------------------------------------------------------------------ run_daily: the argument checks
@pytest.mark.parametrize("kw, msg", [
    ({"execution": "open"}, "execution is near_close, close or at_1550"),
    ({"execution": "at_1550"}, "execution at_1550 needs the 15:50 prices"),
    ({"cost_model": "v3"}, "cost_model is one of"),
])
def test_run_daily_refuses_bad_arguments(kw, msg):
    with pytest.raises(ValueError, match=msg):
        run_daily(Scripted({}), market(), POL, I0, I1, **kw)


def test_run_daily_at_1550_is_for_the_base_fill_only():
    d = market().with_1550(arr(1.0), arr(1.0))
    with pytest.raises(ValueError, match="execution at_1550 is for the base fill only"):
        run_daily(Scripted({}), d, POL, I0, I1, execution="at_1550", fill="stress")


@pytest.mark.parametrize("i0, i1", [(0, 5), (5, N), (6, 5), (-1, 5)])
def test_run_daily_sessions_must_lie_inside_the_data(i0, i1):
    with pytest.raises(ValueError, match=r"sessions i0..i1 must lie inside the data, with i0 >= 1"):
        run_daily(Scripted({}), market(), POL, i0, i1)


@pytest.mark.parametrize("i0, i1", [(1, 1), (N - 1, N - 1), (1, N - 1)])
def test_run_daily_takes_the_edges_of_the_data(i0, i1):
    run = run_daily(Scripted({}), market(), POL, i0, i1)
    assert (run.i0, run.i1) == (i0, i1) and len(run.book.daily) == i1 - i0 + 1


# ------------------------------------------------------------------ run_daily: an ordinary run
def test_a_flat_run_decides_after_every_close_and_marks_every_session():
    s = Scripted({})
    seen = []
    run = run_daily(s, market(), POL, I0, I1, on_session=seen.append)
    assert seen == list(range(I0, I1 + 1))
    d = market()
    # the decision after the close of i0 - 1, then after every close but the last
    assert [k for k, *_ in s.seen] == list(range(I0 - 1, I1))
    assert all(sess == str(d.day(k)) and fill == str(d.day(k + 1)) for k, sess, fill, _ in s.seen)
    assert run.orders == [] and run.fills == [] and run.targets == {} and run.rejected == []
    assert run.book.equity == 100_000.0 and run.ledger.cash == 100_000.0
    assert [r["date"] for r in run.book.daily] == list(d.dates[I0:I1 + 1])
    assert all(r["start"] == r["end"] == 100_000.0 and r["pnl"] == 0.0 and r["positions"] == 0 for r in run.book.daily)
    assert kinds(run, "run") == [{"amount": 100_000.0, "run_id": 1, "strategy": "scr"}]
    assert run.strategy == "scr" and run.cost_model == "v1" and run.om is not None


def test_equity0_is_the_starting_cash_of_the_venue_and_the_ledger():
    run = run_daily(Scripted(BUY_AB), market(), POL, I0, I1, equity0=50_000.0)
    assert kinds(run, "run")[0]["amount"] == 50_000.0
    assert 0 <= run.cash_gap < 1e-6  # the venue's cash and the ledger's agree at every close
    buy = [f for f in run.fills if f["side"] == "buy" and f["symbol"] == "A"][0]
    assert buy["qty"] == math.floor(50_000.0 * 0.002 * 1.0 / float(market().atr20[I0 - 1, 0]))


def test_a_buy_is_sized_on_the_close_before_and_filled_at_the_next_close():
    d = market()
    s = Scripted(BUY_AB)
    run = run_daily(s, d, POL, I0, I1)
    want_a = math.floor(100_000 * 0.002 * 1.0 / d.atr20[I0 - 1, 0])
    want_b = math.floor(100_000 * 0.002 * 0.5 / d.atr20[I0 - 1, 1])
    assert run.orders == [(I0, "buy", "A", float(want_a)), (I0, "buy", "B", float(want_b))]
    assert list(run.targets) == [I0] and run.targets[I0].weights == {"A": 1.0, "B": 0.5}
    buys = [f for f in run.fills if f["side"] == "buy"]
    assert [(f["i"], f["symbol"], f["qty"], f["fees"]) for f in buys] == [(I0, "A", want_a, 0.0),
                                                                        (I0, "B", want_b, 0.0)]
    for f in buys:  # the closing print plus the cost of a buy
        j = d.col(f["symbol"])
        assert d.raw_c[I0, j] < f["px"] < d.raw_c[I0, j] * 1.01
    fills = kinds(run, "fill")
    assert [(e["symbol"], e["side"], e["reason"], e["at"], e["session"], e["i"]) for e in fills[:2]] == [
        ("A", "buy", float(want_a), "close", str(d.day(I0)), I0), ("B", "buy", float(want_b), "close", str(d.day(I0)),
                                                                   I0)]
    assert fills[0]["mid"] == d.raw_c[I0, 0] and fills[0]["ref"] == d.px[I0 - 1, 0]
    assert fills[0]["equity"] == 100_000.0 and fills[0]["coid"].startswith("kb")
    # the positions it opened, as a share of the equity at the decision
    assert run.opened == [(I0, 0, want_a * d.px[I0 - 1, 0] / 100_000.0), (I0, 1, want_b * d.px[I0 - 1, 1] / 100_000.0)]
    assert run.entries == {I0: 2}
    # held after the first fill: the strategy sees its own shares at the next decision
    assert s.seen[1][3] == {"A": float(want_a), "B": float(want_b)}


def test_every_order_goes_out_as_a_near_close_day_market_order_by_default():
    run = run_daily(Scripted(BUY_AB), market(), POL, I0, I1)
    recs = list(run.om.orders.values())
    assert recs and all((r.type, r.tif) == ("market", "day") for r in recs)
    assert all(r.state is St.FILLED for r in recs)


def test_close_execution_sends_cls_orders_with_the_same_fills():
    a = run_daily(Scripted(BUY_AB), market(), POL, I0, I1)
    b = run_daily(Scripted(BUY_AB), market(), POL, I0, I1, execution="close")
    assert [(f["symbol"], f["qty"]) for f in a.fills] == [(f["symbol"], f["qty"]) for f in b.fills]
    assert [f["px"] for f in a.fills] == pytest.approx([f["px"] for f in b.fills])
    assert b.book.equity == pytest.approx(a.book.equity)
    recs = list(b.om.orders.values())
    assert recs and all(r.tif == "cls" for r in recs)


def test_the_stress_fill_trades_at_the_open_at_twice_the_cost():
    d = market()
    base = run_daily(Scripted(BUY_AB), d, POL, I0, I1)
    st = run_daily(Scripted(BUY_AB), d, POL, I0, I1, fill="stress")
    buys = [f for f in st.fills if f["side"] == "buy"]
    for f in buys:
        j = d.col(f["symbol"])
        assert d.raw_o[I0, j] < f["px"] < d.raw_o[I0, j] * 1.01
    fills = kinds(st, "fill")
    assert all(e["at"] == "open" and e["mid"] == d.raw_o[I0, d.col(e["symbol"])] for e in fills[:2])
    assert st.ledger.mult == 2.0 and base.ledger.mult == 1.0
    cost = [f["px"] / d.raw_o[I0, d.col(f["symbol"])] - 1 for f in buys]
    plain = [f["px"] / d.raw_c[I0, d.col(f["symbol"])] - 1 for f in base.fills if f["side"] == "buy"]
    assert all(c > p for c, p in zip(cost, plain, strict=True))
    recs = list(st.om.orders.values())
    assert recs and all(r.tif == "opg" for r in recs)


def test_cost_scales_the_cost_model():
    a = run_daily(Scripted(BUY_AB), market(), POL, I0, I1, cost=0.0)
    b = run_daily(Scripted(BUY_AB), market(), POL, I0, I1, cost=3.0)
    assert a.ledger.mult == 0.0 and b.ledger.mult == 3.0
    d = market()
    assert [f["px"] for f in a.fills if f["side"] == "buy"] == [d.raw_c[I0, 0], d.raw_c[I0, 1]]
    assert b.book.equity < a.book.equity


def test_cost_model_v2_prices_the_fills_its_own_way():
    v1 = run_daily(Scripted(BUY_AB), market(), POL, I0, I1)
    v2 = run_daily(Scripted(BUY_AB), market(), POL, I0, I1, cost_model="v2")
    assert v2.cost_model == "v2" and v1.cost_model == "v1"
    assert [f["qty"] for f in v1.fills] == [f["qty"] for f in v2.fills]
    assert [f["px"] for f in v1.fills] != pytest.approx([f["px"] for f in v2.fills])
    assert v2.cash_gap < 1e-6
    st = run_daily(Scripted(BUY_AB), market(), POL, I0, I1, cost_model="v2", fill="stress")
    assert st.ledger.mult == 1.0  # v2's open venue already charges twice the half-spread


def test_exposure_pct_caps_what_the_run_buys():
    d = market()
    w = {I0 - 1: {"A": 1.0, "B": 1.0, "C": 1.0}}
    run = run_daily(Scripted(w), d, POL, I0, I1, exposure_pct=10.0)
    spent = sum(f["qty"] * d.px[I0 - 1, d.col(f["symbol"])] for f in run.fills if f["side"] == "buy")
    assert 0 < spent <= 10_000.0


def test_a_sale_and_a_resize_after_the_next_decision():
    d = market()
    run = run_daily(Scripted({I0 - 1: {"A": 1.0, "B": 0.5}, 30: {"B": 1.0}}), d, POL, I0, I1)
    a, b = run.orders[0][3], run.orders[1][3]
    assert run.orders[2:] == [(31, "sell", "A", "rank"), (31, "resize", "B", pytest.approx(run.orders[3][3]))]
    assert run.orders[3][3] > b
    sale = [f for f in run.fills if f["i"] == 31 and f["side"] == "sell"]
    assert [(f["symbol"], f["qty"], f["reason"]) for f in sale] == [("A", a, "rank")] and sale[0]["fees"] > 0
    more = [f for f in run.fills if f["i"] == 31 and f["side"] == "buy"]
    assert [(f["symbol"], f["qty"], f["reason"]) for f in more] == [("B", run.orders[3][3] - b, "resize")]
    assert run.resized == [(31, 1, run.orders[3][3] * d.px[30, 1] / kinds(run, "fill")[2]["equity"])]
    tr = [t for t in run.book.trades if t.reason == "rank"]
    assert len(tr) == 1 and tr[0].symbol == "A" and tr[0].qty == a and tr[0].hold_days == 31 - I0
    assert tr[0].rule == "scr-rule" and tr[0].config == "scr" and tr[0].entry_at == "close"


def test_what_is_held_at_the_end_is_sold_at_the_last_mark_less_the_cost():
    d = market()
    run = run_daily(Scripted(BUY_AB), d, POL, I0, I1)
    end = [f for f in run.fills if f["reason"] == "end_of_data"]
    assert [(f["i"], f["symbol"], f["side"]) for f in end] == [(I1, "A", "sell"), (I1, "B", "sell")]
    for f in end:
        j = d.col(f["symbol"])
        assert d.raw_c[I1, j] * 0.99 < f["px"] < d.raw_c[I1, j] and f["fees"] > 0
    led = [e for e in kinds(run, "fill") if e["reason"] == "end_of_data"]
    assert [e["session"] for e in led] == [str(d.day(I1))] * 2 and all(e["at"] == "close" for e in led)
    assert [e["mid"] for e in led] == [d.raw_c[I1, 0], d.raw_c[I1, 1]]
    row = run.book.daily[-1]
    assert row["end"] == run.book.equity == run.ledger.cash and row["positions"] == 0 and row["exposure"] == 0.0
    assert row["pnl"] == pytest.approx(row["end"] - row["start"]) and row["trades"] == 2
    assert row["cost"] > 0 and row["traded"] > 0
    assert run.ledger.equity == run.ledger.cash
    assert sum(t.pnl for t in run.book.trades) == pytest.approx(run.book.equity - 100_000.0)


def test_the_daily_rows_carry_positions_exposure_and_costs():
    run = run_daily(Scripted(BUY_AB), market(), POL, I0, I1)
    first = run.book.daily[0]
    assert first["positions"] == 2 and 0 < first["exposure"] < 1 and first["cost"] > 0 and first["traded"] > 0
    assert first["trades"] == 0 and first["dividends"] == 0.0
    assert all(r["cost"] == 0 and r["traded"] == 0 for r in run.book.daily[1:-1])


# ------------------------------------------------------------------ corporate actions
def test_a_dividend_is_paid_by_the_venue_and_booked_by_the_ledger():
    div = arr(0.0)
    div[28, 0] = 1.25
    div[29, 1] = math.nan  # not a dividend
    div[29, 2] = 5.0  # not held: nothing
    run = run_daily(Scripted(BUY_AB), market(div=div), POL, I0, I1)
    a = run.orders[0][3]
    got = kinds(run, "dividend")
    assert [(e["symbol"], e["per_share"], e["i"], e["ex_date"]) for e in got] == [
        ("A", 1.25, 28, str(market().day(28)))]
    assert run.book.dividends == pytest.approx(a * 1.25) and run.cash_gap < 1e-6
    assert run.book.daily[28 - I0]["dividends"] == pytest.approx(a * 1.25)
    assert run.book.trades[0].dividends == pytest.approx(a * 1.25) if run.book.trades[0].symbol == "A" else True


def test_a_split_doubles_the_shares_at_the_venue_and_in_the_ledger():
    d0 = market()
    split = arr(1.0)
    split[28, 0] = 2.0
    d = market(split=split)
    run = run_daily(Scripted(BUY_AB), d, POL, I0, I1, protect_atr=3.0)
    a = run.orders[0][3]
    sp = kinds(run, "split")
    assert [(e["symbol"], e["ratio"], e["i"], e["ex_date"]) for e in sp] == [("A", 2.0, 28, str(d.day(28)))]
    assert sp[0]["price"] == pytest.approx(run.book.daily[27 - I0]["end"] * 0 + d0.raw_c[27, 0] / 2)
    assert run.cash_gap < 1e-6
    end = [f for f in run.fills if f["reason"] == "end_of_data" and f["symbol"] == "A"]
    assert end[0]["qty"] == 2 * a
    assert not [f for f in run.fills if f["reason"] == "cash_in_lieu"]


def test_a_split_with_a_fraction_pays_it_in_cash():
    split = arr(1.0)
    split[28, 0] = 1.5
    d = market(split=split)
    run = run_daily(Scripted(BUY_AB), d, POL, I0, I1)
    a = run.orders[0][3]
    assert a % 2 == 1, "the test needs an odd number of shares"
    cil = [f for f in run.fills if f["reason"] == "cash_in_lieu"]
    px = market().raw_c[27, 0] / 1.5
    assert [(f["i"], f["symbol"], f["side"], f["qty"], f["fees"]) for f in cil] == [(28, "A", "sell", 0.5, 0.0)]
    assert cil[0]["px"] == pytest.approx(px)
    assert run.broker.pos["A"]["qty"] == math.floor(a * 1.5)  # the venue keeps the whole shares
    assert run.refused == []
    assert run.cash_gap < 1e-6
    assert [t.reason for t in run.book.trades if t.symbol == "A"][0] == "cash_in_lieu"
    end = [f for f in run.fills if f["reason"] == "end_of_data" and f["symbol"] == "A"]
    assert end[0]["qty"] == math.floor(a * 1.5)


def test_a_split_rescales_the_protective_stop():
    split = arr(1.0)
    split[28, 0] = 2.0
    d = market(split=split)
    run = run_daily(Scripted(BUY_AB), d, POL, I0, 30, protect_atr=3.0)
    plain = run_daily(Scripted(BUY_AB), market(), POL, I0, 27, protect_atr=3.0)
    assert run.stops[("scr", "A")] == round(plain.stops[("scr", "A")] / 2, 2)
    assert run.stops[("scr", "B")] == plain.stops[("scr", "B")]


def test_protect_atr_keeps_a_stop_that_far_below_the_entry():
    d = market()
    run = run_daily(Scripted(BUY_AB), d, POL, I0, I1, protect_atr=3.0)
    for s in ("A", "B"):
        j = d.col(s)
        assert run.stops[("scr", s)] == round(d.px[I0 - 1, j] - 3.0 * d.atr20[I0 - 1, j], 2)
    stops = [r for r in run.om.orders.values() if r.purpose == "stop"]
    assert stops and {r.symbol for r in stops} == {"A", "B"}
    off = run_daily(Scripted(BUY_AB), d, POL, I0, I1)
    assert off.stops == {}


def test_a_sold_position_drops_its_stop():
    run = run_daily(Scripted({I0 - 1: {"A": 1.0, "B": 0.5}, 30: {"B": 1.0}}), market(), POL, I0, 33,
                    protect_atr=3.0)
    assert set(run.stops) == {("scr", "B")}


def test_a_stock_whose_bars_stop_is_closed_at_its_terminal_return():
    d0 = market()
    d = market(terminal={0: (29, -0.4)})
    run = run_daily(Scripted(BUY_AB), d, POL, I0, I1)
    a = run.orders[0][3]
    gone = [f for f in run.fills if f["reason"] == "delisted"]
    px = d0.raw_c[29, 0] * 0.6
    assert [(f["i"], f["symbol"], f["side"], f["qty"], f["fees"]) for f in gone] == [(29, "A", "sell", a, 0.0)]
    assert gone[0]["px"] == pytest.approx(px)
    assert "A" not in run.broker.pos and "A" not in run.ledger.pos and run.cash_gap < 1e-6
    led = [e for e in kinds(run, "fill") if e["reason"] == "delisted"]
    assert led[0]["mid"] == led[0]["px"] and led[0]["at"] == "close" and led[0]["session"] == str(d.day(29))


# A terminal return of -100% or lower (a price of 0) is not pinned here: the ledger refuses the fill and the run
# fails (#1078).


def test_a_terminal_return_of_another_session_does_nothing_yet():
    run = run_daily(Scripted(BUY_AB), market(terminal={0: (I1 + 2, 0.0)}), POL, I0, I1)
    assert not [f for f in run.fills if f["reason"] == "delisted"]


def test_a_disputed_split_sells_the_name_at_the_close():
    d = market(exits={0: [29]})
    run = run_daily(Scripted(BUY_AB), d, POL, I0, I1)
    a = run.orders[0][3]
    sale = [f for f in run.fills if f["symbol"] == "A" and f["side"] == "sell" and f["i"] == 29]
    assert [(f["qty"], f["reason"]) for f in sale] == [(a, "split_dispute")]
    assert [e["at"] for e in kinds(run, "fill") if e["reason"] == "split_dispute"] == ["close"]


def test_a_disputed_split_of_a_name_not_held_sells_nothing():
    run = run_daily(Scripted(BUY_AB), market(exits={2: [29]}), POL, I0, I1)
    assert not [f for f in run.fills if f["reason"] == "split_dispute"]


def test_a_sale_without_a_bar_waits_for_the_next_session_with_one():
    c = market().raw_c.copy()
    c[31, 0] = np.nan  # A has no bar on the session its sale goes out
    d = market(raw_c=c)
    run = run_daily(Scripted({I0 - 1: {"A": 1.0, "B": 0.5}, 30: {"B": 0.5}}, resize=False), d, POL, I0, I1)
    a = run.orders[0][3]
    sale = [f for f in run.fills if f["symbol"] == "A" and f["side"] == "sell"]
    assert [(f["i"], f["qty"], f["reason"]) for f in sale] == [(32, a, "rank")]


def test_the_15_50_execution_fills_at_the_15_50_price():
    d0 = market()
    p5 = d0.raw_c + 0.75
    p5[I0, 1] = np.nan  # no 15:50 price for B that session: its closing print
    d = d0.with_1550(p5, arr(1e5))
    run = run_daily(Scripted(BUY_AB), d, POL, I0, I1, execution="at_1550")
    fills = kinds(run, "fill")[:2]
    assert [(e["symbol"], e["at"]) for e in fills] == [("A", "continuous"), ("B", "continuous")]
    assert fills[0]["mid"] == p5[I0, 0] and fills[1]["mid"] == d0.raw_c[I0, 1]
    assert run.fills[0]["px"] > p5[I0, 0]


def test_carry_off_runs_the_same_on_this_venue():
    a = run_daily(Scripted(BUY_AB), market(), POL, I0, I1)
    b = run_daily(Scripted(BUY_AB), market(), POL, I0, I1, carry=False)
    assert a.fills == b.fills and a.carried == b.carried == []
    assert CARRY == "carry"


def test_a_builder_given_is_the_one_that_sizes():
    from kaibot.engine.daily import momentum_builder

    b = momentum_builder(Scripted({}), POL, 100.0)
    small = dmod.replace(b, k=0.001)
    run = run_daily(Scripted(BUY_AB), market(), POL, I0, I1, builder=small)
    full = run_daily(Scripted(BUY_AB), market(), POL, I0, I1)
    assert run.orders[0][3] == math.floor(full.orders[0][3] / 2) or run.orders[0][3] < full.orders[0][3]


def test_a_reverse_split_of_a_single_share_pays_it_all_in_cash_and_closes_it_at_the_venue():
    split = arr(1.0)
    split[28, 0] = 0.5
    run = run_daily(Scripted({I0 - 1: {"A": 0.015, "B": 0.5}}), market(split=split), POL, I0, I1)
    assert run.orders[0] == (I0, "buy", "A", 1.0)
    cil = [f for f in run.fills if f["reason"] == "cash_in_lieu"]
    assert [(f["i"], f["symbol"], f["qty"]) for f in cil] == [(28, "A", 0.5)]
    assert cil[0]["px"] == pytest.approx(market().raw_c[27, 0] / 0.5)
    assert "A" not in run.broker.pos and "B" in run.broker.pos and run.cash_gap < 1e-6


def test_a_negative_or_missing_dividend_is_no_dividend():
    div = arr(0.0)
    div[28, 0] = -1.0
    div[29, 0] = math.nan
    run = run_daily(Scripted(BUY_AB), market(div=div), POL, I0, I1)
    assert kinds(run, "dividend") == [] and run.book.dividends == 0.0 and run.cash_gap < 1e-6


def test_the_session_start_reconciliation_refuses_while_the_venue_and_the_ledger_differ():
    brokers = []
    real = dmod.SimBroker.__init__

    def init(self, *a, **k):
        real(self, *a, **k)
        brokers.append(self)

    def tamper(i):
        if i == 27:  # shares the ledger does not know appear at the venue
            brokers[0].pos["C"] = {"qty": 5, "avg_entry_price": 20.0, "cost_basis": "100"}

    dmod.SimBroker.__init__ = init
    try:
        run = run_daily(Scripted({I0 - 1: {"A": 1.0}}), market(), POL, I0, 30, on_session=tamper)
    finally:
        dmod.SimBroker.__init__ = real
    diff = [{"kind": "quantity", "symbol": "C", "ledger": 0.0, "broker": 5.0}]
    assert run.refused == [(28, diff), (29, diff), (30, diff)]
    clean = run_daily(Scripted({I0 - 1: {"A": 1.0}}), market(), POL, I0, 30)
    assert clean.refused == []


def test_the_reconciliation_compares_the_venue_cash_with_the_ledger_cash():
    brokers = []
    real = dmod.SimBroker.__init__

    def init(self, *a, **k):
        real(self, *a, **k)
        brokers.append(self)

    def tamper(i):
        if i == 27:
            brokers[0].cash += 5_000.0

    dmod.SimBroker.__init__ = init
    try:
        run = run_daily(Scripted({I0 - 1: {"A": 1.0}}), market(), POL, I0, 29, on_session=tamper)
    finally:
        dmod.SimBroker.__init__ = real
    assert [i for i, _ in run.refused] == [28, 29]
    assert all(d[0]["kind"] == "cash" for _, d in run.refused)
    assert run.cash_gap == pytest.approx(5_000.0)


def _crash(at=29, sym=0, by=0.8):
    m = market()
    c, lo, o = m.raw_c.copy(), m.raw_l.copy(), m.raw_o.copy()
    c[at:, sym] *= by
    lo[at:, sym] = c[at:, sym] - 1
    o[at:, sym] = c[at:, sym]
    return market(raw_c=c, raw_l=lo, raw_o=o, sig_c=c.copy(), sig_l=lo, sig_unfilled_c=c.copy())


def test_a_protective_stop_that_fires_is_a_sale_like_any_other():
    d = _crash()
    run = run_daily(Scripted(BUY_AB), d, POL, I0, I1, protect_atr=2.0)
    a = run.orders[0][3]
    fired = [f for f in run.fills if f["reason"] == "protective_stop"]
    assert [(f["i"], f["symbol"], f["side"], f["qty"]) for f in fired] == [(29, "A", "sell", a)]
    led = [e for e in kinds(run, "fill") if e["reason"] == "protective_stop"]
    # under v1 a stop's no-cost price is where it filled: the open (a market order after the gap)
    assert led[0]["at"] == "open" and led[0]["mid"] == d.raw_o[29, 0]
    assert set(run.stops) == {("scr", "B")} and "A" not in run.ledger.pos
    assert [t.reason for t in run.book.trades if t.symbol == "A"] == ["protective_stop"]
    assert run.cash_gap < 1e-6


def test_under_v2_a_stop_that_gapped_is_priced_at_the_open_and_one_hit_inside_the_session_at_its_level():
    d = _crash()
    run = run_daily(Scripted(BUY_AB), d, POL, I0, I1, protect_atr=2.0, cost_model="v2")
    led = [e for e in kinds(run, "fill") if e["reason"] == "protective_stop"]
    assert [(e["symbol"], e["at"], e["mid"]) for e in led] == [("A", "open", d.raw_o[29, 0])]
    # a slide inside the session: the open is above the stop, the low below it
    m = market()
    lo = m.raw_l.copy()
    lo[29, 0] = m.raw_c[29, 0] - 15.0
    d2 = market(raw_l=lo, sig_l=lo)
    run = run_daily(Scripted(BUY_AB), d2, POL, I0, I1, protect_atr=2.0, cost_model="v2")
    led = [e for e in kinds(run, "fill") if e["reason"] == "protective_stop"]
    level = run_daily(Scripted(BUY_AB), d2, POL, I0, 28, protect_atr=2.0).stops[("scr", "A")]
    assert [(e["symbol"], e["at"]) for e in led] == [("A", "continuous")] and led[0]["mid"] == pytest.approx(level)


def test_a_buy_below_one_share_is_counted_as_skipped():
    run = run_daily(Scripted({I0 - 1: {"A": 0.004, "B": 0.01, "C": 1.0}}), market(), POL, I0, I1)
    assert run.skipped == 2 and [o[2] for o in run.orders] == ["C"]


def test_the_end_of_data_sale_without_a_last_minute_volume_prices_on_one_share_of_volume():
    m = market()
    vl = m.v_last.copy()
    vl[I1, 0] = np.nan
    vl[I1, 1] = 0.0
    thin = run_daily(Scripted(BUY_AB), market(v_last=vl), POL, I0, I1)
    full = run_daily(Scripted(BUY_AB), m, POL, I0, I1)
    end = lambda r: [f["px"] for f in r.fills if f["reason"] == "end_of_data"]  # noqa: E731
    assert all(t < f for t, f in zip(end(thin), end(full), strict=True))  # a bigger impact on almost no volume
    v1 = vl.copy()
    v1[I1, 0] = v1[I1, 1] = 1.0
    assert end(run_daily(Scripted(BUY_AB), market(v_last=v1), POL, I0, I1)) == pytest.approx(end(thin))


def test_the_clock_and_the_journal_follow_the_session():
    d = market()
    run = run_daily(Scripted(BUY_AB), d, POL, I0, I1)
    marks = kinds(run, "mark")
    assert [m["session"] for m in marks] == [str(d.day(i)) for i in range(I0, I1 + 1)]
    assert [m["i"] for m in marks] == list(range(I0, I1 + 1))
    assert marks[0]["prices"] == {"scr|A": d.raw_c[I0, 0], "scr|B": d.raw_c[I0, 1]}
    run = run_daily(Scripted({I0 - 1: {"A": 1.0, "B": 0.5}, 30: {"B": 1.0}}), d, POL, I0, I1)
    got = sorted((r.coid, r.session, r.purpose, r.side, r.qty, r.created) for r in run.om.orders.values())
    a, b, rb = run.orders[0][3], run.orders[1][3], run.orders[3][3]
    assert got == [  # sent at 15:50 ET (20:50 UTC in February) of the fill session, purposes from the plan
        ("kb0-scr-A-20260206-buy-1", "2026-02-06", "buy", "buy", a, "2026-02-06T20:50:00+00:00"),
        ("kb0-scr-A-20260216-sell-1", "2026-02-16", "sell", "sell", a, "2026-02-16T20:50:00+00:00"),
        ("kb0-scr-B-20260206-buy-1", "2026-02-06", "buy", "buy", b, "2026-02-06T20:50:00+00:00"),
        ("kb0-scr-B-20260216-resize-1", "2026-02-16", "resize", "buy", rb - b, "2026-02-16T20:50:00+00:00")]
    assert str(d.dates[I0]) == "2026-02-06" and str(d.dates[31]) == "2026-02-16"
    cls = run_daily(Scripted(BUY_AB), d, POL, I0, I1, execution="close")
    assert {r.created for r in cls.om.orders.values()} == {"2026-02-06T14:00:00+00:00"}  # 09:00 ET
    st = run_daily(Scripted(BUY_AB), d, POL, I0, I1, fill="stress")
    assert {r.created for r in st.om.orders.values()} == {"2026-02-06T14:00:00+00:00"}


# ------------------------------------------------------------------ the cost models' inputs, exactly
def _v1_price(side, mid, qty, sigma, vol, mult=1.0):
    from kaibot.broker.shadow_costs import buy_px, sell_px

    px = (buy_px if side == "buy" else sell_px)(mid, qty, sigma, vol)
    return px if mult == 1.0 else mid + (px - mid) * mult


def _v2(side, mid, qty, sigma, vol, adv, venue, symbol):
    from kaibot.broker.costs_v2 import CostV2, FillCtx

    return CostV2().fill(side, FillCtx(mid, qty, sigma, vol, adv, venue, raw_mid=mid, symbol=symbol)).price


def test_v1_prices_a_closing_fill_on_the_20_returns_before_it_and_the_last_minutes_volume():
    d = market()
    run = run_daily(Scripted(BUY_AB), d, POL, I0, I1)
    for f in run.fills[:2]:
        j = d.col(f["symbol"])
        want = _v1_price("buy", d.raw_c[I0, j], f["qty"], d.sigma_at(I0, j), d.v_last[I0, j])
        assert f["px"] == pytest.approx(want, rel=1e-12)
    st = run_daily(Scripted(BUY_AB), d, POL, I0, I1, fill="stress")
    for f in st.fills[:2]:
        j = d.col(f["symbol"])
        want = _v1_price("buy", d.raw_o[I0, j], f["qty"], d.sigma_at(I0, j), d.v_first[I0, j], mult=2.0)
        assert f["px"] == pytest.approx(want, rel=1e-12)
    for f in [f for f in run.fills if f["reason"] == "end_of_data"]:
        j = d.col(f["symbol"])
        want = _v1_price("sell", d.raw_c[I1, j], f["qty"], d.sigma_at(I1, j), d.v_last[I1, j])
        assert f["px"] == pytest.approx(want, rel=1e-12)


def test_v2_prices_a_closing_fill_at_the_adv_of_the_session_before_and_its_sigma():
    d = market()
    run = run_daily(Scripted(BUY_AB), d, POL, I0, I1, cost_model="v2")
    for f in run.fills[:2]:
        j = d.col(f["symbol"])
        want = _v2("buy", d.raw_c[I0, j], f["qty"], d.sigma_at(I0, j), d.v_last[I0, j], d.adv[I0 - 1, j], "close",
                   f["symbol"])
        assert f["px"] == pytest.approx(want, rel=1e-12)
    for f in [f for f in run.fills if f["reason"] == "end_of_data"]:
        j = d.col(f["symbol"])
        want = _v2("sell", d.raw_c[I1, j], f["qty"], d.sigma_at(I1, j), d.v_last[I1, j], d.adv[I1 - 1, j], "close",
                   f["symbol"])
        assert f["px"] == pytest.approx(want, rel=1e-12)


def _half_v2(mid, symbol, d, i, venue):
    from kaibot.broker.costs_v2 import CostV2, FillCtx

    j = d.col(symbol)
    return CostV2().half_spread(FillCtx(mid, 1.0, d.sigma_at(i, j), 1.0, d.adv[i - 1, j], venue, raw_mid=mid,
                                        symbol=symbol))


@pytest.mark.parametrize("kw, venue, price", [({}, "close", "raw_c"), ({"fill": "stress"}, "open", "raw_o")])
def test_under_v2_the_trade_rows_split_the_spread_at_the_venue_of_each_fill(kw, venue, price):
    d = market()
    run = run_daily(Scripted({I0 - 1: {"A": 1.0}, 30: {}}), d, POL, I0, I1, cost_model="v2", **kw)
    (tr,) = [t for t in run.book.trades if t.symbol == "A"]
    entry = _half_v2(getattr(d, price)[I0, 0], "A", d, I0, venue)
    exit_ = _half_v2(getattr(d, price)[31, 0], "A", d, 31, venue)
    assert tr.cost_spread == pytest.approx((entry + exit_) * tr.qty, rel=1e-12)


def test_under_v2_at_1550_the_trade_rows_split_the_spread_at_the_continuous_venue():
    d0 = market()
    p5 = d0.raw_c + 0.3
    d = d0.with_1550(p5, arr(1e5))
    run = run_daily(Scripted({I0 - 1: {"A": 1.0}, 30: {}}), d, POL, I0, I1, cost_model="v2", execution="at_1550")
    (tr,) = [t for t in run.book.trades if t.symbol == "A"]
    want = (_half_v2(p5[I0, 0], "A", d, I0, "continuous") + _half_v2(p5[31, 0], "A", d, 31, "continuous")) * tr.qty
    assert tr.cost_spread == pytest.approx(want, rel=1e-12)


# ------------------------------------------------------------------ the argument checks, word for word
@pytest.mark.parametrize("kw, msg", [
    ({"execution": "open"}, "execution is near_close, close or at_1550"),
    ({"execution": "at_1550"}, "execution at_1550 needs the 15:50 prices (DailyData.with_1550)"),
])
def test_run_daily_says_exactly_why(kw, msg):
    with pytest.raises(ValueError) as e:
        run_daily(Scripted({}), market(), POL, I0, I1, **kw)
    assert str(e.value) == msg


def test_run_daily_says_exactly_why_for_the_fill_and_the_sessions():
    with pytest.raises(ValueError) as e:
        run_daily(Scripted({}), market().with_1550(arr(1.0), arr(1.0)), POL, I0, I1, execution="at_1550",
                  fill="stress")
    assert str(e.value) == "execution at_1550 is for the base fill only"
    with pytest.raises(ValueError) as e:
        run_daily(Scripted({}), market(), POL, 0, 5)
    assert str(e.value) == "sessions i0..i1 must lie inside the data, with i0 >= 1"


# ------------------------------------------------------------------ the journal: the ledger's entries and the checks
def test_the_ledger_and_the_reconciliation_write_to_the_runs_journal():
    run = run_daily(Scripted(BUY_AB), market(), POL, I0, I1)
    j = run.om.journal
    kinds_ = [k for _, _, k, _ in j.entries()]
    assert kinds_.count("mark") == I1 - I0 + 1 and kinds_.count("run") == 1
    assert [b for *_, b in j.entries(kinds=("fill",)) if b.get("run_id") == 1] == kinds(run, "fill")
    checks = [b["when"] for *_, b in j.entries(kinds=("reconcile",))]
    assert checks == ["startup"]  # clean afterwards: only the first check is written


def test_a_difference_at_the_session_start_is_journalled_as_such():
    brokers = []
    real = dmod.SimBroker.__init__

    def init(self, *a, **k):
        real(self, *a, **k)
        brokers.append(self)

    def tamper(i):
        if i == I0:
            brokers[0].pos["C"] = {"qty": 5, "avg_entry_price": 20.0, "cost_basis": "100"}

    dmod.SimBroker.__init__ = init
    try:
        run = run_daily(Scripted({I0 - 1: {"A": 1.0}}), market(), POL, I0, I0 + 2, on_session=tamper)
    finally:
        dmod.SimBroker.__init__ = real
    checks = [b["when"] for *_, b in run.om.journal.entries(kinds=("reconcile",))]
    assert checks == ["startup", "session_start", "session_start"]


def test_the_reconciliation_refuses_a_buy_of_a_name_the_venue_and_the_ledger_disagree_on():
    brokers = []
    real = dmod.SimBroker.__init__

    def init(self, *a, **k):
        real(self, *a, **k)
        brokers.append(self)

    def tamper(i):
        if i == 27:
            brokers[0].pos["C"] = {"qty": 5, "avg_entry_price": 20.0, "cost_basis": "100"}

    dmod.SimBroker.__init__ = init
    try:
        run = run_daily(Scripted({I0 - 1: {"A": 1.0}, 27: {"A": 1.0, "C": 1.0}}), market(), POL, I0, 30,
                        on_session=tamper)
    finally:
        dmod.SimBroker.__init__ = real
    assert [(i, s) for i, s, _ in run.rejected] == [(28, "C")]
    assert not [f for f in run.fills if f["symbol"] == "C"]


def test_the_venue_cuts_a_buy_to_the_cash_at_its_print():
    """Prices quadruple between the decision and the fill: the last buy is cut to the whole shares the cash still
    pays at the print (`SimBroker(cash_at="fill")`), the rest is cancelled and never carried, and the cash never
    goes below zero."""
    base = (100.0, 100.0, 100.0, 400.0)
    c = market(base=base).raw_c.copy()
    c[I0, :3] *= 4.0

    class Big(Scripted):
        atr_risk = 0.0025

    run = run_daily(Big({I0 - 1: {"A": 1.0, "B": 1.0, "C": 1.0}}, buyable="ABC"), market(base=base, raw_c=c), POL,
                    I0, I1)
    want = [o[3] for o in run.orders]
    got = [f["qty"] for f in run.fills if f["i"] == I0]
    assert got[:2] == want[:2] and 0 < got[2] < want[2]
    assert run.ledger.overdrafts == [] and run.cash_gap < 1e-6 and run.carried == []
    assert run.book.daily[0]["end"] > 0 and kinds(run, "mark")[0]["pnl_venue"] < 0


# ------------------------------------------------------------------ the carry's wiring (#363)
def test_the_carry_is_asked_between_decisions_and_its_targets_are_sent(monkeypatch):
    """On this venue the carry never finds a target (the cash cut cancels the rest, a missing bar drops it): its
    wiring is pinned with a stand-in that returns one."""
    d = market()
    asked, ended_args = [], []
    real_ended = dmod.ended_buys

    def ended(om, strategy, since, before, *, base=None, held=None):
        ended_args.append((strategy, since, before, dict(base), dict(held)))
        return real_ended(om, strategy, since, before, base=base, held=held)

    def carry(strategy, name, plan, held, data, fill_i, k, ended_):
        asked.append((name, list(plan), dict(held), fill_i, k, dict(ended_)))
        if k == I0:  # once, the session after the fill: C, not bought by the decision
            return [dmod.Target(name, "C", 7, CARRY, {"why": CARRY})], {}
        return [], {}

    monkeypatch.setattr(dmod, "ended_buys", ended)
    monkeypatch.setattr(dmod, "carry_targets", carry)
    s = Scripted({I0 - 1: {"A": 1.0, "B": 0.5}, I0 + 3: {"A": 1.0, "B": 0.5, "C": 1.0}})
    run = run_daily(s, d, POL, I0, I0 + 5, carry=True)
    a, b = run.orders[0][3], run.orders[1][3]
    held = {"A": a, "B": b}
    plan = [("A", int(a), "buy"), ("B", int(b), "buy")]
    # asked on the sessions after the fill session that have no new decision, never on a decision's own session
    assert [(x[3], x[4]) for x in asked] == [(I0, I0), (I0, I0 + 1), (I0, I0 + 2), (I0 + 4, I0 + 4)]
    assert all(x[0] == "scr" and x[1] == plan and x[2] == {**held, **({"C": 7.0} if x[4] > I0 else {})}
               for x in asked[:3])
    # base: the shares held when the plan was made (none), held: now
    assert ended_args[0] == ("scr", str(d.dates[I0]), str(d.dates[I0 + 1]), {}, held)
    assert ended_args[3][3] == {"A": float(a), "B": float(b), "C": 7.0}  # the second decision's base
    assert run.carried == [(I0 + 1, "C", 7)]
    c = [f for f in run.fills if f["symbol"] == "C" and f["side"] == "buy"]
    assert [(f["i"], f["qty"], f["reason"]) for f in c][:1] == [(I0 + 1, 7.0, CARRY)]
    assert (I0 + 1, 2, 7.0 * d.px[I0, 2] / kinds(run, "fill")[2]["equity"]) in run.opened
    off = run_daily(Scripted(dict(s.plan)), d, POL, I0, I0 + 5, carry=False)
    assert off.carried == [] and len(asked) == 4  # carry=False never asks


def test_the_carry_is_on_by_default(monkeypatch):
    asked = []
    monkeypatch.setattr(dmod, "carry_targets", lambda *a: asked.append(a) or ([], {}))
    run_daily(Scripted(BUY_AB), market(), POL, I0, I0 + 2)
    assert len(asked) == 2


def test_a_carried_name_sold_or_disputed_that_session_is_not_carried(monkeypatch):
    def carry(strategy, name, plan, held, data, fill_i, k, ended_):
        return [dmod.Target(name, s, 3, CARRY, {"why": CARRY}) for s in ("A", "B", "C")], {}

    monkeypatch.setattr(dmod, "carry_targets", carry)
    c = market().raw_c.copy()
    c[I0 + 1, 1] = np.nan  # B's sale (decided after the close of I0) finds no bar and waits
    d = market(raw_c=c, exits={2: [I0 + 2]})
    run = run_daily(Scripted({I0 - 1: {"A": 1.0, "B": 0.5, "C": 0.5}, I0: {"A": 1.0, "C": 0.5}}), d, POL, I0, I0 + 2)
    # I0 + 1: a decision (no carry); I0 + 2: B still pending sale, C disputed: only A is carried
    assert [x[1] for x in run.carried] == ["A"] and run.carried[0][0] == I0 + 2


# ------------------------------------------------------------------ the split's stops, the dispute, the pending sales
def stop_records(run):
    return sorted(((r.coid, r.symbol, r.qty, r.stop, r.state, r.session, r.created) for r in run.om.orders.values()
                   if r.purpose == "stop"), key=lambda x: (x[6], x[0]))


def test_a_split_replaces_only_its_own_stop_before_the_open():
    split = arr(1.0)
    split[28, 0] = 2.0
    d = market(split=split)
    run = run_daily(Scripted(BUY_AB), d, POL, I0, 30, protect_atr=3.0)
    a, b = run.orders[0][3], run.orders[1][3]
    sa, sb = run_daily(Scripted(BUY_AB), market(), POL, I0, 27, protect_atr=3.0).stops.values()
    day0, day28 = str(d.dates[I0]), str(d.dates[28])
    assert stop_records(run) == [
        (f"kb0-scr-A-{day0.replace('-', '')}-stop-1", "A", a, sa, St.CANCELED, day0, "2026-02-06T21:30:00+00:00"),
        (f"kb0-scr-B-{day0.replace('-', '')}-stop-1", "B", b, sb, St.ACCEPTED, day0, "2026-02-06T21:30:00+00:00"),
        # 08:00 ET of the split day: the stop again, for twice the shares at half the price
        (f"kb0-scr-A-{day28.replace('-', '')}-stop-1", "A", 2 * a, round(sa / 2, 2), St.ACCEPTED, day28,
         "2026-02-11T13:00:00+00:00")]


def test_the_stops_after_the_close_are_of_that_session():
    d = market()
    run = run_daily(Scripted({I0 - 1: {"A": 1.0}, 27: {"A": 1.0, "B": 0.5}}), d, POL, I0, 30, protect_atr=3.0)
    recs = stop_records(run)
    assert [(x[1], x[5]) for x in recs] == [("A", str(d.dates[I0])), ("B", str(d.dates[28]))]


def test_a_dividend_below_one_dollar_is_paid_too():
    div = arr(0.0)
    div[28, 0] = 0.4
    run = run_daily(Scripted(BUY_AB), market(div=div), POL, I0, I1)
    assert [(e["symbol"], e["per_share"]) for e in kinds(run, "dividend")] == [("A", 0.4)]


def test_a_buy_filled_on_a_split_day_is_referenced_on_the_new_basis():
    split = arr(1.0)
    split[I0, 0] = 2.0
    d = market(split=split)
    run = run_daily(Scripted(BUY_AB), d, POL, I0, I1, protect_atr=3.0)
    fill = kinds(run, "fill")[0]
    assert fill["symbol"] == "A" and fill["ref"] == pytest.approx(d.px[I0 - 1, 0] / 2)
    assert run.stops[("scr", "A")] == round(d.px[I0 - 1, 0] / 2 - 3.0 * d.atr20[I0 - 1, 0] / 2, 2)
    assert run.opened[0] == (I0, 0, fill["qty"] * d.px[I0 - 1, 0] / 2 / 100_000.0)


def test_a_disputed_name_is_not_resized_that_session_and_sold_at_the_close():
    d = market(exits={0: [28]})
    run = run_daily(Scripted({I0 - 1: {"A": 0.5, "B": 0.5}, 27: {"A": 1.0, "B": 0.5}}), d, POL, I0, I1)
    a = run.orders[0][3]
    assert (28, "resize", "A", pytest.approx(run.orders[2][3])) in run.orders  # the plan has it,
    a_fills = [(f["i"], f["side"], f["qty"], f["reason"]) for f in run.fills if f["symbol"] == "A"]
    assert a_fills == [(I0, "buy", a, a), (28, "sell", a, "split_dispute")]  # the venue never gets it
    recs = [r for r in run.om.orders.values() if r.purpose == "split_dispute"]
    assert [(r.symbol, r.side, r.qty, r.session, r.tif) for r in recs] == [("A", "sell", a, str(d.dates[28]), "day")]


def test_a_disputed_name_the_plan_sells_anyway_is_sold_once():
    d = market(exits={0: [28]})
    run = run_daily(Scripted({I0 - 1: {"A": 1.0, "B": 0.5}, 27: {"B": 0.5}}), d, POL, I0, I1)
    a_orders = [r for r in run.om.orders.values() if r.symbol == "A" and r.side == "sell"]
    assert [(r.purpose, r.state) for r in a_orders] == [("sell", St.FILLED)]


@pytest.mark.parametrize("kw, tif", [({"execution": "close"}, "cls"), ({"fill": "stress"}, "cls")])
def test_a_disputed_name_is_sold_in_the_closing_auction_whatever_the_execution(kw, tif):
    d = market(exits={0: [28]})
    run = run_daily(Scripted(BUY_AB), d, POL, I0, I1, **kw)
    recs = [r for r in run.om.orders.values() if r.purpose == "split_dispute"]
    assert [(r.symbol, r.tif) for r in recs] == [("A", tif)]
    led = [e for e in kinds(run, "fill") if e["reason"] == "split_dispute"]
    assert [(e["at"], e["mid"]) for e in led] == [("close", d.raw_c[28, 0])]


def test_close_execution_books_its_fills_at_the_closing_print():
    d = market()
    run = run_daily(Scripted(BUY_AB), d, POL, I0, I1, execution="close")
    led = kinds(run, "fill")[:2]
    assert [(e["at"], e["mid"]) for e in led] == [("close", d.raw_c[I0, 0]), ("close", d.raw_c[I0, 1])]


def test_a_disputed_sale_without_a_bar_waits_for_the_next_bar():
    c = market().raw_c.copy()
    c[28, 0] = np.nan
    run = run_daily(Scripted(BUY_AB), market(raw_c=c, exits={0: [28]}), POL, I0, I1)
    a = run.orders[0][3]
    sale = [(f["i"], f["qty"], f["reason"]) for f in run.fills if f["symbol"] == "A" and f["side"] == "sell"]
    assert sale == [(29, a, "split_dispute")]


def test_an_unfilled_resize_is_not_a_pending_sale():
    c = market().raw_c.copy()
    c[28, 0] = np.nan  # A has no bar on the session its resize goes out
    run = run_daily(Scripted({I0 - 1: {"A": 0.5}, 27: {"A": 1.0}}), market(raw_c=c), POL, I0, I1)
    a_sales = [f for f in run.fills if f["symbol"] == "A" and f["side"] == "sell"]
    assert [f["reason"] for f in a_sales] == ["end_of_data"]


def test_several_decisions_add_up_their_skipped_buys():
    run = run_daily(Scripted({I0 - 1: {"A": 0.004, "B": 0.01}, 28: {"A": 0.004, "C": 0.001}}), market(), POL, I0,
                    I1)
    assert run.skipped == 4


def test_the_15_50_price_falls_back_to_the_close_when_it_is_not_a_positive_number():
    d0 = market()
    p5 = d0.raw_c + 0.75
    p5[I0, 0], p5[I0, 1], p5[I0, 2] = np.inf, 0.0, 0.5
    d = d0.with_1550(p5, arr(1e5))
    run = run_daily(Scripted({I0 - 1: {"A": 1.0, "B": 0.5, "C": 0.5}}), d, POL, I0, I1, execution="at_1550")
    mids = {e["symbol"]: e["mid"] for e in kinds(run, "fill")[:3]}
    assert mids == {"A": d0.raw_c[I0, 0], "B": d0.raw_c[I0, 1], "C": 0.5}


def test_under_v1_a_stop_hit_inside_the_session_is_booked_at_the_open():
    m = market()
    lo = m.raw_l.copy()
    lo[29, 0] = m.raw_c[29, 0] - 15.0
    d = market(raw_l=lo, sig_l=lo)
    run = run_daily(Scripted(BUY_AB), d, POL, I0, I1, protect_atr=2.0)
    led = [e for e in kinds(run, "fill") if e["reason"] == "protective_stop"]
    assert [(e["symbol"], e["at"], e["mid"]) for e in led] == [("A", "open", d.raw_o[29, 0])]


def test_under_v2_a_stop_opened_exactly_at_its_level_gapped():
    level = run_daily(Scripted(BUY_AB), market(), POL, I0, 28, protect_atr=2.0).stops[("scr", "A")]
    m = market()
    o, lo = m.raw_o.copy(), m.raw_l.copy()
    o[29, 0], lo[29, 0] = level, level - 5.0
    d = market(raw_o=o, raw_l=lo, sig_l=lo)
    run = run_daily(Scripted(BUY_AB), d, POL, I0, I1, protect_atr=2.0, cost_model="v2")
    led = [e for e in kinds(run, "fill") if e["reason"] == "protective_stop"]
    assert [(e["symbol"], e["at"], e["mid"]) for e in led] == [("A", "open", level)]


def test_a_delisting_at_nearly_a_total_loss_is_priced_below_a_dollar():
    d0 = market()
    run = run_daily(Scripted({I0 - 1: {"C": 1.0}}), market(terminal={2: (29, -0.99)}), POL, I0, I1)
    gone = [f for f in run.fills if f["reason"] == "delisted"]
    assert gone[0]["px"] == pytest.approx(d0.raw_c[29, 2] * 0.01) and gone[0]["px"] < 1.0
    (e,) = [e for e in kinds(run, "fill") if e["reason"] == "delisted"]
    assert e["fees"] == 0.0


def test_the_end_of_data_entries_carry_their_fees():
    run = run_daily(Scripted(BUY_AB), market(), POL, I0, I1)
    led = [e for e in kinds(run, "fill") if e["reason"] == "end_of_data"]
    fills = [f for f in run.fills if f["reason"] == "end_of_data"]
    assert [e["fees"] for e in led] == [f["fees"] for f in fills] and all(f > 0 for f in [e["fees"] for e in led])


def test_under_v2_the_end_of_data_sale_reads_a_volume_below_one_share():
    m = market()
    half, one = m.v_last.copy(), m.v_last.copy()
    half[I1, 0], one[I1, 0] = 0.5, 1.0
    end = lambda r: [f["px"] for f in r.fills if f["reason"] == "end_of_data"][0]  # noqa: E731
    assert end(run_daily(Scripted(BUY_AB), market(v_last=half), POL, I0, I1, cost_model="v2")) != end(
        run_daily(Scripted(BUY_AB), market(v_last=one), POL, I0, I1, cost_model="v2"))


def test_the_last_daily_row_adds_the_end_of_data_sale_to_the_last_sessions_trading():
    d = market()
    run = run_daily(Scripted({I0 - 1: {"A": 1.0, "B": 0.5}, I1 - 1: {"B": 0.5}}), d, POL, I0, I1)
    last = [f for f in run.fills if f["i"] == I1]
    sold = [f for f in last if f["reason"] == "rank"]
    assert len(sold) == 1 and sold[0]["symbol"] == "A"
    row = run.book.daily[-1]
    assert row["traded"] == pytest.approx(sum(f["px"] * f["qty"] for f in last))
    cost = sum((d.raw_c[I1, d.col(f["symbol"])] - f["px"]) * f["qty"] + f["fees"] for f in last)
    assert row["cost"] == pytest.approx(cost)
    # row["trades"] is not pinned here: it drops the session's own exits (#1081)


def test_the_journal_starts_a_minute_before_the_first_decision():
    run = run_daily(Scripted({}), market(), POL, I0, I1)
    first = run.om.journal.entries()[0]
    assert first[2] == "run" and first[1] == "2026-02-05T21:29:00+00:00"  # 16:29 ET of session i0 - 1


def test_an_infinite_last_minute_volume_is_no_volume():
    m = market()
    inf, one = m.v_last.copy(), m.v_last.copy()
    inf[I1, 0], one[I1, 0] = np.inf, 1.0
    end = lambda r: [f["px"] for f in r.fills if f["reason"] == "end_of_data"][0]  # noqa: E731
    assert end(run_daily(Scripted(BUY_AB), market(v_last=inf), POL, I0, I1)) == end(
        run_daily(Scripted(BUY_AB), market(v_last=one), POL, I0, I1))


def test_a_split_rounds_the_rescaled_stop_to_the_cent():
    split = arr(1.0)
    split[28, 0] = 2.0
    plain = run_daily(Scripted(BUY_AB), market(), POL, I0, 27, protect_atr=2.5).stops[("scr", "A")]
    run = run_daily(Scripted(BUY_AB), market(split=split), POL, I0, 28, protect_atr=2.5)
    assert run.stops[("scr", "A")] == round(plain / 2, 2) and round(plain / 2, 2) != plain / 2


def test_a_skip_reason_is_kept_to_120_characters(monkeypatch):
    real = dmod.reconcile_targets

    def loop(*a, **k):
        res = real(*a, **k)
        res.skipped.append((("scr", "C"), "y" * 200))
        return res

    monkeypatch.setattr(dmod, "reconcile_targets", loop)
    run = run_daily(Scripted({}), market(), POL, I0, I0)
    assert run.rejected == [(I0, "C", "y" * 120)] * 2  # the plan's send and the dispute's send


def test_under_v2_the_cost_multiple_scales_the_fills():
    d = market()
    one = run_daily(Scripted(BUY_AB), d, POL, I0, I1, cost_model="v2")
    two = run_daily(Scripted(BUY_AB), d, POL, I0, I1, cost_model="v2", cost=2.0)
    for f1, f2 in zip(one.fills[:2], two.fills[:2], strict=True):
        mid = d.raw_c[I0, d.col(f1["symbol"])]
        assert f2["px"] - mid == pytest.approx(2 * (f1["px"] - mid), rel=1e-9)


def test_the_guards_and_the_basis_gaps_of_every_decision_are_kept(monkeypatch):
    """The ranked fill's outer guards and the basis gaps need books this small market does not make: the plan is
    given them, and the run must keep those of every decision."""
    real = dmod.plan_session

    def plan_session(*a, **k):
        plan, targets = real(*a, **k)
        if plan is not None:
            i = a[6]
            plan.guarded = {f"G{i}": "gap"}
            plan.basis_gaps = [f"H{i}"]
        return plan, targets

    monkeypatch.setattr(dmod, "plan_session", plan_session)
    run = run_daily(Scripted({I0 - 1: {"A": 1.0}, 28: {"A": 1.0}}), market(), POL, I0, I1)
    assert run.guards == [(I0, f"G{I0}", "gap"), (29, "G29", "gap")]
    assert run.basis_gaps == [(I0, f"H{I0}"), (29, "H29")]
