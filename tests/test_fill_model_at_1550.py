"""Engine audit E1: the research fill model reaches the fill the gate judges (the 15:50 bar, a plain market order).

Before, `FillModel` was drawn only at a print (`opg`, `cls`, near-close), and `run_daily` could not take one: a
non-fill or partial-fill stress of the judged `at_1550` run changed nothing. Default off stays byte for byte.
Made-up prices and the committed fixture only: no trial, no hold-out.
"""

from __future__ import annotations

import json
from dataclasses import asdict

import pytest
from test_sim_fill_model_1249 import SYMS, et, run, venue

from kaibot.broker import OrderRequest
from kaibot.broker.sim import FillModel
from kaibot.engine import daily_report as dr
from kaibot.engine.daily import DailyData, run_daily, sessions_window
from kaibot.risk.profiles import load_profiles
from kaibot.strategies import momentum as mom

DAY = "2026-09-15"


def batch(model: FillModel | None, side: str = "buy", qty: float = 10, **kw):
    """40 market orders at 15:50 on a venue with no near-close print: they trade the minute bars."""
    b, clock = venue(start="15:49", fill_model=model, **kw)
    b.near_close = None
    if side == "sell":
        b.pos.update({s: {"qty": qty, "avg_entry_price": 90.0} for s in SYMS})
    orders = [b.submit(OrderRequest(s, side, qty, "market", "day", client_order_id=f"kb-{s}")) for s in SYMS]
    run(b, clock, 380, 389)
    clock.set(et(DAY, "16:01"))
    b.open_orders()
    return b, [b.orders[o["id"]] for o in orders]


def test_no_fill_means_no_fill_for_a_market_order_in_the_session():
    b, orders = batch(FillModel(p_full=0.0, p_part=0.0))
    assert {o["status"] for o in orders} == {"expired"} and not b.pos
    assert all(float(o.get("filled_qty") or 0) == 0 for o in orders)


@pytest.mark.parametrize("side", ["buy", "sell"])
def test_a_part_fills_once_and_the_rest_expires(side):
    _, orders = batch(FillModel(p_full=0.4, p_part=0.4, seed=3), side)
    got = [float(o.get("filled_qty") or 0) for o in orders]
    assert 0.0 in got and 10.0 in got and any(0 < q < 10 for q in got)
    assert all(q == int(q) for q in got)
    for o, q in zip(orders, got, strict=True):  # ten more bars never topped a part up to the whole order
        assert o["status"] == ("filled" if q == 10 else "expired")
    again = batch(FillModel(p_full=0.4, p_part=0.4, seed=3), side)[1]
    assert [float(o.get("filled_qty") or 0) for o in again] == got
    other = batch(FillModel(p_full=0.4, p_part=0.4, seed=4), side)[1]
    assert [float(o.get("filled_qty") or 0) for o in other] != got


def test_a_neutral_model_is_the_venue_without_one():
    a, b = batch(None)[0], batch(FillModel())[0]
    strip = lambda v: json.dumps([{k: x for k, x in o.items() if k != "id"} for o in v.orders.values()],  # noqa: E731
                                 sort_keys=True, default=str)
    assert strip(a) == strip(b) and a.pos == b.pos and a.cash == b.cash


def test_a_buy_the_cash_no_longer_pays_for_is_cut_and_ends():
    b, clock = venue(start="15:49", fill_model=FillModel(slip_bp=1.0), cash=1000.0, cash_at="fill")
    b.near_close = None
    o = b.submit(OrderRequest("S0", "buy", 10, "market", "day", client_order_id="kb-x"))
    run(b, clock, 380, 382)
    got = b.orders[o["id"]]
    assert float(got["filled_qty"]) == 9 and got["status"] == "canceled" and b.cash >= 0


# ---------------------------------------------------------------- the engine's judged execution
@pytest.fixture(scope="module")
def fx():
    market, info = dr.load_fixture(dr.FIXTURE)
    data = DailyData.from_market(market)
    return data.with_1550(data.raw_c * 0.999, data.v_last), *sessions_window(data, *info["window"][:2])


def _run(fx, model="absent", execution="at_1550", **kw):
    data, i0, i1 = fx
    kw |= {} if model == "absent" else {"fill_model": model}
    return run_daily(mom.VERSIONS["trend_momentum"], data, load_profiles()["balanced"], i0, i1, cost_model="v2",
                     execution=execution, **kw)


def _digest(r) -> str:
    return json.dumps([r.fills, r.orders, r.carried, r.book.daily, r.book.trades], default=str,
                      sort_keys=True)


@pytest.mark.parametrize("execution", ["at_1550", "near_close"])
def test_the_default_run_is_unchanged_to_the_byte(fx, execution):
    base = _digest(_run(fx, execution=execution))
    for m in (None, FillModel()):
        r = _run(fx, m, execution)
        assert _digest(r) == base and r.fill_model is None


@pytest.mark.parametrize("execution", ["at_1550", "near_close"])
def test_the_stress_reaches_the_run_and_the_book_still_adds_up(fx, execution):
    model = FillModel(p_full=0.7, p_part=0.2, slip_bp=5.0, seed=11)
    base, r = _run(fx, execution=execution), _run(fx, model, execution)
    assert r.fill_model == model and asdict(r.fill_model)["p_full"] == 0.7
    assert r.fills and _digest(r) != _digest(base)
    assert not r.refused
    assert r.cash_gap == pytest.approx(0.0, abs=1e-6)
    assert _digest(_run(fx, model, execution)) == _digest(r)


def test_a_venue_where_nothing_fills_buys_nothing(fx):
    r = _run(fx, FillModel(p_full=0.0))
    assert r.fills == [] and _run(fx).fills
