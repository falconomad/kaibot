"""#1249 (audit 4 R-10): SimBroker's research-only fill model (fill share and slippage at the prints).

Default off: a venue without `fill_model`, or with the neutral model, keeps every book byte for byte. With a model,
an order worked at a print fills in full, in part (the rest expires at the close, as `md_unfilled` sees it) or not
at all, by a seeded draw per order, so a replay stays deterministic; slippage moves every modelled market price
against the order by `slip_bp`, never a limit's price.
"""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta

import numpy as np
import pandas as pd
import pytest

from kaibot.broker import OrderRequest
from kaibot.broker.sim import COSTS_V1, FillModel, SimBroker, fill_key
from kaibot.engine.clock import SimClock
from kaibot.replay.data import ET
from kaibot.replay.history import BarHistory

DAY, NEXT = "2026-09-15", "2026-09-16"


def et(day: str, hhmm: str, sec: int = 0) -> datetime:
    return (pd.Timestamp(f"{day} {hhmm}", tz=ET) + pd.Timedelta(seconds=sec)).tz_convert(UTC).to_pydatetime()


def bar(m: int, day: str = DAY) -> datetime:
    return et(day, "09:30") + timedelta(minutes=m)


def flat(day: str, px: float = 100.0) -> pd.DataFrame:
    ts = pd.Timestamp(f"{day} 09:30", tz=ET).tz_convert(UTC) + pd.to_timedelta(np.arange(390), unit="m")
    f = pd.DataFrame({"ts": ts, "o": px, "h": px + 0.05, "l": px - 0.05, "c": px, "v": 10_000.0, "vw": px})
    f.loc[389, ["c", "h"]] = [101.0, 101.05]  # the closing print is not the last bar's open
    return f


SYMS = [f"S{i}" for i in range(40)]


def venue(start: str = "15:52", **kw) -> tuple[SimBroker, SimClock]:
    frames = {s: pd.concat([flat(DAY), flat(NEXT)], ignore_index=True) for s in SYMS}
    clock = SimClock(et(DAY, start, 7))
    kw.setdefault("costs", None)
    return SimBroker(BarHistory(frames), clock, near_close=time(15, 50), **kw), clock


def run(b: SimBroker, clock: SimClock, m0: int, m1: int, day: str = DAY) -> None:
    for m in range(m0, m1 + 1):
        b.advance(bar(m, day))
        clock.set(max(clock(), bar(m, day) + timedelta(minutes=1, seconds=7)))


def batch(model: FillModel | None, n: int = 40, qty: float = 10, **kw):
    b, clock = venue(fill_model=model, **kw)
    orders = [b.submit(OrderRequest(s, "buy", qty, "market", "day", client_order_id=f"kb-{s}"))
              for s in SYMS[:n]]
    run(b, clock, 382, 389)
    clock.set(et(DAY, "16:01"))
    b.open_orders()  # the close has passed: what did not fill expires
    return b, orders


# ================================================================ the model itself
def test_the_model_checks_its_parameters():
    for bad in ({"p_full": -0.1}, {"p_full": 0.8, "p_part": 0.3}, {"p_part": 1.2}, {"slip_bp": -1.0},
                {"slip_bp": float("nan")}, {"p_full": float("nan")}):
        with pytest.raises(ValueError):
            FillModel(**bad)
    assert FillModel().neutral and not FillModel(slip_bp=1.0).neutral and not FillModel(p_full=0.9).neutral


def test_the_draw_is_seeded_per_order_and_needs_no_randomness():
    m = FillModel(p_full=0.5, p_part=0.3, seed=7)
    key = fill_key("AAA", "2026-12-04", "kb-1", "buy")
    assert m.share(key) == m.share(key)  # same order, same run: same draw
    shares = [m.share(fill_key(f"S{i}", "2026-12-04", f"kb-{i}", "buy")) for i in range(4000)]
    full = sum(s == 1.0 for s in shares) / len(shares)
    none = sum(s == 0.0 for s in shares) / len(shares)
    assert full == pytest.approx(0.5, abs=0.03) and none == pytest.approx(0.2, abs=0.03)
    assert all(0.0 <= s <= 1.0 for s in shares)
    other = FillModel(p_full=0.5, p_part=0.3, seed=8)
    assert [other.share(fill_key(f"S{i}", "2026-12-04", f"kb-{i}", "buy")) for i in range(50)] != shares[:50]
    assert m.expected_share() == pytest.approx(0.5 + 0.3 / 2)


def test_slippage_moves_the_price_against_the_order():
    m = FillModel(slip_bp=10.0)
    assert m.slip("buy", 100.0) == pytest.approx(100.10)
    assert m.slip("sell", 100.0) == pytest.approx(99.90)
    assert FillModel().slip("buy", 100.0) == 100.0


# ================================================================ default off: nothing moves
def test_no_model_and_the_neutral_model_keep_the_book_byte_for_byte():
    a, _ = batch(None, costs=COSTS_V1)
    b, _ = batch(FillModel(), costs=COSTS_V1)
    assert a.orders == b.orders and a.fills == b.fills and a.account() == b.account()
    assert all(o["status"] == "filled" for o in a.orders.values())


# ================================================================ fill share at the prints
def test_near_close_orders_fill_in_full_in_part_or_not_at_all_and_the_rest_expires():
    model = FillModel(p_full=0.4, p_part=0.3, seed=3)
    b, orders = batch(model, n=40)
    states = {"filled": 0, "expired": 0}
    part = 0
    for o in orders:
        want = model.share(fill_key(o["symbol"], DAY, o["client_order_id"], "buy"))
        got = float(o["filled_qty"]) / float(o["qty"])
        assert got == pytest.approx(np.floor(10 * want) / 10)  # whole shares of the drawn share
        if got == 1.0:
            assert o["status"] == "filled"
        else:
            assert o["status"] == "expired"  # at the close, as an unfilled day order of the paper venue
            part += got > 0
        states[o["status"]] = states.get(o["status"], 0) + 1
    assert states["filled"] and states["expired"] and part, states
    # the book holds exactly what filled, and cash paid exactly for it
    held = sum(float(p["qty"]) for p in b.positions().values())
    assert held == pytest.approx(sum(float(o["filled_qty"]) for o in orders))
    assert float(b.account()["cash"]) == pytest.approx(100_000.0 - 101.0 * held)


def test_the_same_seed_gives_the_same_book_twice():
    m = FillModel(p_full=0.5, p_part=0.25, slip_bp=3.0, seed=11)
    a, _ = batch(m, costs=COSTS_V1)
    b, _ = batch(m, costs=COSTS_V1)
    assert a.orders == b.orders and a.fills == b.fills and a.account() == b.account()


def test_a_scripted_partial_fill_still_wins_over_the_model():
    b, clock = venue(fill_model=FillModel(p_full=0.0, p_part=0.0))  # the model alone would fill nothing
    b.script.fills("S0", [4])
    o = b.submit(OrderRequest("S0", "buy", 10, "market", "day", client_order_id="kb-x"))
    run(b, clock, 382, 389)
    assert float(o["filled_qty"]) == 4.0


def test_sales_are_drawn_too_and_never_sell_more_than_held():
    b, clock = venue(fill_model=FillModel(p_full=0.0, p_part=1.0, seed=5), start="15:30")
    b.pos["S0"] = {"qty": 10, "avg_entry_price": 100.0}
    o = b.submit(OrderRequest("S0", "sell", 10, "market", "day", client_order_id="kb-s"))
    clock.set(et(DAY, "15:52", 7))
    run(b, clock, 382, 389)
    share = FillModel(p_full=0.0, p_part=1.0, seed=5).share(fill_key("S0", DAY, "kb-s", "sell"))
    assert float(o["filled_qty"]) == np.floor(10 * share)
    assert float(b.positions().get("S0", {"qty": 0})["qty"]) == 10 - np.floor(10 * share)


def test_a_cut_buy_still_fits_the_cash_with_the_model():
    b, clock = venue(fill_model=FillModel(slip_bp=50.0), cash=10_000.0, cash_at="fill")
    o = b.submit(OrderRequest("S0", "buy", 1000, "market", "day"))
    run(b, clock, 382, 389)
    assert float(b.account()["cash"]) >= 0
    assert float(o["filled_qty"]) == np.floor(10_000.0 / (101.0 * 1.005))


# ================================================================ slippage
def test_slippage_is_on_top_of_the_cost_model_at_the_print_and_in_the_session():
    plain, _ = batch(None, n=1, costs=COSTS_V1)
    slipped, _ = batch(FillModel(slip_bp=8.0), n=1, costs=COSTS_V1)
    p0 = float(next(iter(plain.orders.values()))["filled_avg_price"])
    p1 = float(next(iter(slipped.orders.values()))["filled_avg_price"])
    assert p1 == pytest.approx(p0 * 1.0008)
    # a plain market order in the session: the minute-bar rule, slipped the same way
    b, clock = venue(start="10:00", fill_model=FillModel(slip_bp=8.0))
    o = b.submit(OrderRequest("S0", "buy", 10, "market", "day"))
    run(b, clock, 30, 31)
    assert o["status"] == "filled" and float(o["filled_avg_price"]) == pytest.approx(100.0 * 1.0008)


def test_a_limit_order_fills_at_its_limit_with_or_without_slippage():
    b, clock = venue(start="10:00", fill_model=FillModel(slip_bp=8.0, p_full=0.0))
    b.bars.frames["S0"].loc[40, "l"] = 99.90  # one bar trades through the limit
    o = b.submit(OrderRequest("S0", "buy", 10, "limit", "day", limit_price=99.99))
    run(b, clock, 30, 45)
    assert o["status"] == "filled" and float(o["filled_avg_price"]) == 99.99
