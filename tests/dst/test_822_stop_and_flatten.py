"""#822 / #831 (audit 3, 10A.7), classes 1 and 2: hand-written minimal cases of the nightly soak's failing seeds.

1. One fail-safe stop whose cancel the venue keeps losing held back the rule's whole 15:50 send (`LiveDaily.send`
   skipped the rule while any fail-safe stop was still being cancelled). Seeds 796778659, 796778852, 796863045 and
   796779796. Now only that name waits for its stop's cancel; the rest of the send goes out in its window.
2. "Flatten and stop" at 15:51, right after the 15:50 send, with no fault at all: the cancel's own poll saw the
   orders filled before a sync had read their fills, and with no order of the path open any more nothing read the
   account activities again that day. The fills were booked, and the just-bought shares sold, at 09:31 the next
   session; on the last simulated session the run never ended. Seed 796779069. Now the flatten completes the same
   session: the fills are booked at once and the sale goes out at the next pass.

Both fail on main before the fix (the flatten on D2 is "OK" there to every invariant: the checks below add the
same-session completion the invariants do not have, audit 3 T-6)."""

from __future__ import annotations

from datetime import datetime

import pytest
from scenarios import quiet
from world import D1, D2, D3, NY, Outage, World, et

from kaibot.broker.faulty import Forced

# Audit 6 (E36-2 #1539, E36-7 #1544): many of these worlds rest a fail-safe stop on the live rule, which the
# fail-safes no longer place (and the engine now cancels at its next sync): they run in the world they were written
# for (tests/conftest.py `failsafes_before_audit6`); the new behaviour: tests/test_audit6_e36_2_e36_7_failsafe_rule.py
pytestmark = pytest.mark.usefixtures("failsafes_before_audit6")

# the deterministic venue ids of `stuck_stop_world`: o1 buy B, o2 buy C (D1), o3 B's and o4 C's fail-safe stop
C_STOP = "o4"


def stuck_stop_world(plan_d2: tuple, book_loop: bool) -> World:
    """D1 buys B and C; a 5-minute silence on D2 makes the watchdog stop both; the venue loses every cancel of C's
    stop on D2 (99 requests), while B's cancel works. The world heals before D3."""
    return World(quiet({D1: ("B", "C"), D2: plan_d2}, watchdog=True, book_loop=book_loop,
                       outages=(Outage(et(D2, "10:00"), 5, kill=False),),
                       forced=(Forced("cancel_lost", C_STOP, 99),)))


def market_orders(w: World, day: str):
    """(symbol, side, New York time) of the run's market orders created on `day`."""
    out = []
    for o in w.sim.orders.values():
        if o["type"] != "market" or not str(o.get("client_order_id") or "").startswith("kb"):
            continue
        t = datetime.fromisoformat(str(o["created_at"])).astimezone(NY)
        if f"{t:%Y-%m-%d}" == day:
            out.append((o["symbol"], o["side"], f"{t:%H:%M}"))
    return sorted(out)


@pytest.mark.parametrize("book_loop", [True, False], ids=["book_loop", "intraday"])
def test_one_stuck_fail_safe_stop_holds_only_its_own_name(book_loop):
    w = stuck_stop_world(("C", "D"), book_loop)  # D2: sell B, keep C, buy D
    res = w.run()
    assert res.ok, res.report()
    assert w.sim.orders[C_STOP]["symbol"] == "C" and w.sim.orders[C_STOP]["type"] == "stop"
    assert any("fault cancel_lost o4" in t for t in res.trace)  # the stop on C really stayed at the venue
    sent = market_orders(w, D2)
    assert ("B", "sell") in {(s, side) for s, side, _ in sent}, sent
    assert ("D", "buy") in {(s, side) for s, side, _ in sent}, sent
    assert all("15:50" <= t < "15:57" for _, _, t in sent), sent  # in the window, not a session late


@pytest.mark.parametrize("book_loop", [True, False], ids=["book_loop", "intraday"])
def test_a_name_whose_stop_cannot_be_cancelled_waits_and_the_rest_of_the_send_goes_out(book_loop):
    w = stuck_stop_world(("D",), book_loop)  # D2: sell B and C, buy D; C's shares are held by its stop
    res = w.run()
    assert res.ok, res.report()
    sent = market_orders(w, D2)
    assert ("B", "sell") in {(s, side) for s, side, _ in sent} and ("D", "buy") in {(s, side) for s, side, _ in sent}
    assert ("C", "sell") not in {(s, side) for s, side, _ in sent}, sent  # never sent against its own stop
    assert ("C", "sell") in {(s, side) for s, side, _ in market_orders(w, D3)}  # sold once the cancel works


def record(w: World) -> list:
    """(New York time, run still open, the venue's positions) after every pass."""
    seen: list = []
    after = w.check.after_pass

    def spy(clean: bool = False) -> None:
        after(clean=clean)
        eng = w.eng
        pos = {s: float(p.get("qty") or 0) for s, p in w.sim.positions().items() if float(p.get("qty") or 0)}
        seen.append((w.clock().astimezone(NY), eng is not None and eng.run is not None, pos))

    w.check.after_pass = spy
    return seen


@pytest.mark.parametrize("book_loop", [True, False], ids=["book_loop", "intraday"])
@pytest.mark.parametrize("day", [D2, D3], ids=["a_session_follows", "last_session"])
def test_flatten_and_stop_a_minute_after_the_send_completes_the_same_session(day, book_loop):
    plan = {D1: ("B",), day: ("C",)}  # the send of `day`: sell B, buy C; the owner flattens at 15:51
    w = World(quiet(plan, flatten=et(day, "15:51"), book_loop=book_loop))
    seen = record(w)
    res = w.run()
    assert res.ok, res.report()
    at_close = [(t, running, pos) for t, running, pos in seen if f"{t:%Y-%m-%d}" == day and f"{t:%H:%M}" >= "16:00"]
    assert at_close, "no pass after the close"
    t, running, pos = at_close[0]
    assert pos == {}, f"the venue still holds {pos} at {t:%m-%d %H:%M}: the flatten did not finish that session"
    assert not running, f"the run is still open at {t:%m-%d %H:%M}"
