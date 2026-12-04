"""Issue #118 (S78): the order manager's state machine, its journal and reconciliation, against `SimBroker` scripts:
partial fill, reject, timeout then late fill, duplicate events, the auction window, replace and cancel, a
replaced bracket leg in both shapes Alpaca may list it in (issue #11), and the outage drills (process killed
mid-order, network cut) with zero duplicate orders at the venue."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from kaibot.broker.protocol import BrokerError, OrderRequest
from kaibot.broker.sim import NY, SimBroker
from kaibot.engine.clock import SimClock
from kaibot.engine.journal import Journal
from kaibot.engine.orders import (
    COID_MAX,
    LOST,
    OM_KINDS,
    OrderBlocked,
    OrderManager,
    St,
    client_order_id,
)
from kaibot.engine.reconcile import Reconciler, compare
from kaibot.replay.history import BarHistory

DAY, NEXT = "2026-09-15", "2026-09-16"


def et(day: str, hhmm: str, sec: int = 0) -> datetime:
    return (pd.Timestamp(f"{day} {hhmm}", tz=NY) + pd.Timedelta(seconds=sec)).tz_convert(UTC).to_pydatetime()


def bar(m: int, day: str = DAY) -> datetime:
    return et(day, "09:30") + timedelta(minutes=m)


def flat(day: str, px: float = 100.0, edits: dict | None = None) -> pd.DataFrame:
    ts = pd.Timestamp(f"{day} 09:30", tz=NY).tz_convert(UTC) + pd.to_timedelta(np.arange(390), unit="m")
    f = pd.DataFrame({"ts": ts, "o": px, "h": px + 0.05, "l": px - 0.05, "c": px, "v": 10_000.0, "vw": px})
    for m, kv in (edits or {}).items():
        for k, v in kv.items():
            f.loc[m, k] = v
    return f


def venue(edits: dict | None = None, **kw) -> tuple[SimBroker, SimClock]:
    clock = SimClock(et(DAY, "10:00", 7))
    frames = {s: pd.concat([flat(DAY, edits=edits if s == "A" else None), flat(NEXT)], ignore_index=True)
              for s in ("A", "B")}
    kw.setdefault("costs", None)
    return SimBroker(BarHistory(frames), clock, **kw), clock


def run(b: SimBroker, clock: SimClock, m0: int, m1: int, day: str = DAY) -> None:
    for m in range(m0, m1 + 1):
        b.advance(bar(m, day))
        clock.set(max(clock(), bar(m, day) + timedelta(minutes=1, seconds=7)))


def manager(b, clock, journal=None, **kw) -> tuple[OrderManager, Journal, list]:
    journal = journal or Journal(now=clock)
    booked: list = []
    om = OrderManager(b, journal, clock, on_fill=lambda f, r: booked.append(f), **kw)
    return om, journal, booked


def mkt(symbol="A", side="buy", qty=100, purpose="buy", attempt=1, tif="day", **kw) -> OrderRequest:
    return OrderRequest(symbol, side, qty, "market", tif, client_order_id("1", "rule", symbol, DAY, purpose, attempt),
                        **kw)


# ---------------------------------------------------------------- ids and the journal


def test_client_order_ids_are_deterministic_short_and_per_attempt():
    a = client_order_id(7, "trend_momentum", "BRK.B", "2026-09-15", "buy")
    assert a == client_order_id(7, "trend_momentum", "BRK.B", "2026-09-15", "buy") == "kb7-trend_momentum-BRK.B-" \
        "20260915-buy-1"
    assert client_order_id(7, "x" * 300, "A", DAY, "buy", 2).endswith("-2")
    assert len(client_order_id(7, "x" * 300, "Y" * 50, DAY, "p" * 50, 99)) <= COID_MAX


def test_the_intent_is_journalled_before_the_venue_is_called():
    b, clock = venue()
    journal = Journal(now=clock)
    seen = []
    real = b.submit

    def spy(req):
        seen.append([k for _, _, k, _ in journal.entries(kinds=OM_KINDS)])
        return real(req)

    b.submit = spy
    om, _, _ = manager(b, clock, journal)
    r = om.submit(mkt(), strategy="rule", purpose="buy", session=DAY)
    assert seen == [["om_intent"]] and r.state is St.ACCEPTED and r.order_id


def test_the_same_decision_twice_is_one_order_at_the_venue():
    b, clock = venue()
    om, _, _ = manager(b, clock)
    r1 = om.submit(mkt(), strategy="rule", purpose="buy", session=DAY)
    r2 = om.submit(mkt(), strategy="rule", purpose="buy", session=DAY)
    assert r1 is r2 and len(b.orders) == 1 and b.calls.count(f"submit {r1.coid}") == 1
    assert om.next_coid("1", "rule", "A", DAY, "buy") == r1.coid  # an open order of the decision is reused


def test_a_restart_folds_the_journal_back_to_the_same_book():
    b, clock = venue()
    b.script.fills("A", [30, 20])
    om, journal, _ = manager(b, clock)
    om.submit(mkt(), strategy="rule", purpose="buy", session=DAY)
    run(b, clock, 30, 32)
    om.sync()
    again = OrderManager(b, journal, clock)
    assert again.snapshot() == om.snapshot() and again.seen == om.seen


# ---------------------------------------------------------------- SimBroker scripts


def test_a_partial_fill_is_booked_at_the_filled_quantity_and_kept_when_the_rest_ends():
    b, clock = venue()
    b.script.fills("A", [30, 20])
    om, _, booked = manager(b, clock)
    r = om.submit(mkt(), strategy="rule", purpose="buy", session=DAY)
    run(b, clock, 30, 30)
    om.sync()
    assert r.state is St.PARTIAL and r.booked == 30 and [f.qty for f in booked] == [30]
    run(b, clock, 31, 40)
    om.sync()
    assert r.booked == 50 and r.left == 50 and [f.qty for f in booked] == [30, 20]
    clock.set(et(DAY, "16:01"))
    om.sync()  # the day order expires at the close: the 50 shares stay booked
    assert r.state is St.EXPIRED and r.booked == 50 and r.left == 0 and b.pos["A"]["qty"] == 50


def test_a_reject_ends_that_order_only():
    b, clock = venue()
    b.script.reject("A", status=403, message='{"message":"insufficient buying power"}')
    om, _, _ = manager(b, clock)
    r = om.submit(mkt(), strategy="rule", purpose="buy", session=DAY)
    other = om.submit(mkt("B"), strategy="rule", purpose="buy", session=DAY)
    assert r.state is St.REJECTED and "buying power" in r.reason and other.state is St.ACCEPTED
    assert om.blocked("A") is None  # a refusal is an answer: nothing is unknown
    nxt = om.next_coid("1", "rule", "A", DAY, "buy")
    assert nxt.endswith("-2") and om.submit(mkt(attempt=2), strategy="rule", purpose="buy",
                                            session=DAY).state is St.ACCEPTED


def test_a_timeout_then_a_late_fill_blocks_the_symbol_until_the_lookup_and_sends_nothing_twice():
    b, clock = venue()
    b.script.timeout("A", accepted=True)
    b.script.hold("A", bars=2)
    om, _, booked = manager(b, clock)
    r = om.submit(mkt(), strategy="rule", purpose="buy", session=DAY)
    assert r.state is St.UNKNOWN and om.blocked("A") and om.blocked("B") is None
    with pytest.raises(OrderBlocked):
        om.submit(mkt(attempt=2), strategy="rule", purpose="buy", session=DAY)
    assert om.submit(mkt(), strategy="rule", purpose="buy", session=DAY) is r  # same id: not re-sent
    om.sync()  # the lookup by client order id finds it
    assert r.state is St.ACCEPTED and om.blocked("A") is None
    run(b, clock, 30, 33)
    om.sync()
    assert r.state is St.FILLED and r.booked == 100 and len(booked) == 1
    assert len(b.orders) == 1 and sum(c.startswith("submit") for c in b.calls) == 1


def test_an_order_that_never_arrived_is_lost_only_after_two_lookups_and_the_lag_window():
    b, clock = venue()
    b.script.timeout("A", accepted=False)
    om, _, _ = manager(b, clock)
    r = om.submit(mkt(), strategy="rule", purpose="buy", session=DAY)
    om.resolve()
    om.resolve()  # a moment later: does not count
    assert r.state is St.UNKNOWN and r.misses == 1
    clock.advance(seconds=31)
    om.resolve()
    assert r.state is St.UNKNOWN and r.misses == 2  # two misses, but inside the lag window
    clock.advance(seconds=30)
    om.resolve()
    assert r.state is St.UNKNOWN  # a minute: still inside the lag window (#944: 120 s)
    clock.advance(seconds=60)
    om.resolve()
    assert r.state is St.REJECTED and r.reason.startswith("lost") and om.blocked("A") is None
    # #944 and the double-buy fix (soak seed 797035261): a buy called lost is not sent again in its session
    assert om.next_coid("1", "rule", "A", DAY, "buy") == r.coid and om.lost_today("A", "rule", "buy", clock()) is r
    with pytest.raises(OrderBlocked, match="not sent again on its day"):
        om.submit(mkt(), strategy="rule", purpose="buy", session=DAY)
    assert not b.orders


def _held(b, qty: float = 100.0) -> None:
    b.pos["A"] = {"qty": str(qty), "avg_entry_price": 100.0, "cost_basis": str(100.0 * qty)}


def test_a_sale_that_never_arrived_goes_again_under_its_own_client_id_once_lost():
    b, clock = venue()
    _held(b)
    b.script.timeout("A", accepted=False)
    om, _, _ = manager(b, clock)
    sale = mkt(side="sell", purpose="sell")
    r = om.submit(sale, strategy="rule", purpose="sell", session=DAY)
    for _ in range(3):
        om.resolve()
        clock.advance(seconds=61)
    assert r.state is St.REJECTED and r.reason.startswith("lost") and not b.orders
    assert om.next_coid("1", "rule", "A", DAY, "sell") == r.coid  # never a -2
    again = om.submit(sale, strategy="rule", purpose="sell", session=DAY)
    assert again is r and r.state is St.ACCEPTED and len(b.orders) == 1


def _lost_but_taken(readback: bool):
    """A SALE the venue TOOK, whose answer was lost, and every lookup since lags (by client id, the open orders):
    the manager calls it lost. `readback`: the venue's duplicate refusal comes back with the order (Alpaca: the
    paper adapter reads it back) or without it (the read-back lags too: 422)."""
    b, clock = venue()
    _held(b)
    b.script.timeout("A", accepted=True)
    b.script.hold("A", None)  # never trades: no fill, no position change to give it away
    om, _, _ = manager(b, clock)
    sale = mkt(side="sell", purpose="sell")
    r = om.submit(sale, strategy="rule", purpose="sell", session=DAY)
    real_lookup, real_open, real_submit = b.order_by_client_id, b.open_orders, b.submit
    b.order_by_client_id = lambda coid: None
    b.open_orders = lambda: []
    for _ in range(3):
        om.resolve()
        clock.advance(seconds=61)
    assert r.state is St.REJECTED and r.reason.startswith("lost") and len(b.orders) == 1
    b.order_by_client_id = real_lookup  # the venue's own one-order-per-client-id rule never lags
    if not readback:
        def refuse(req):  # the duplicate refused, and the paper adapter's read-back finds nothing yet
            if real_lookup(req.client_order_id) is not None:
                raise BrokerError(422, '{"code":40010001,"message":"client_order_id must be unique"}')
            return real_submit(req)
        b.submit = refuse
    coid = om.next_coid("1", "rule", "A", DAY, "sell")
    again = om.submit(sale, strategy="rule", purpose="sell", session=DAY)
    assert coid == r.coid and again is r and len(b.orders) == 1  # never a second order
    b.order_by_client_id, b.open_orders, b.submit = real_lookup, real_open, real_submit
    return om, r, b, clock


def test_a_sale_called_lost_that_the_venue_had_is_adopted_from_the_duplicate_refusal():
    om, r, b, _ = _lost_but_taken(readback=True)
    assert r.state is St.ACCEPTED and r.order_id == next(iter(b.orders))


def test_a_duplicate_refusal_without_the_order_keeps_it_unknown_until_a_lookup_finds_it():
    om, r, b, clock = _lost_but_taken(readback=False)
    assert r.state is St.UNKNOWN and om.blocked("A")
    clock.advance(seconds=31)
    om.resolve()  # the lookup by client id answers
    assert r.state is St.ACCEPTED and len(b.orders) == 1


def test_a_duplicate_fill_event_is_booked_once():
    b, clock = venue()
    b.script.duplicate("A")
    om, _, booked = manager(b, clock)
    r = om.submit(mkt(), strategy="rule", purpose="buy", session=DAY)
    run(b, clock, 30, 31)
    assert len(b.activities()) == 2 and b.activities()[0]["id"] == b.activities()[1]["id"]
    om.sync()
    om.sync()
    assert len(booked) == 1 and r.booked == 100 and not om.foreign


def test_a_closing_auction_order_after_1550_is_rejected_by_the_venue():
    b, clock = venue()
    clock.set(et(DAY, "15:51"))
    om, _, _ = manager(b, clock)
    r = om.submit(mkt(tif="cls"), strategy="rule", purpose="buy", session=DAY)
    assert r.state is St.REJECTED and "cls orders" in r.reason
    clock.set(et(DAY, "19:00"))  # queued from 19:00 for the next session's close: accepted
    ok = om.submit(mkt(tif="cls", attempt=2), strategy="rule", purpose="buy", session=DAY)
    assert ok.state is St.ACCEPTED


def test_cancel_and_replace_are_state_transitions_and_follow_a_new_order_id():
    b, clock = venue(replace_new_id=True)
    om, _, _ = manager(b, clock)
    req = OrderRequest("A", "buy", 10, "limit", "day", client_order_id("1", "rule", "A", DAY, "buy"), limit_price=90)
    r = om.submit(req, strategy="rule", purpose="buy", session=DAY)
    first = r.order_id
    om.replace(r.coid, limit=95.0)
    assert r.order_id != first and first in r.ids and r.limit == 95.0 and r.state is St.ACCEPTED
    assert b.orders[first]["status"] == "replaced"
    om.cancel(r.coid)
    assert r.state is St.CANCELED and b.orders[r.order_id]["status"] == "canceled"
    again = OrderManager(b, om.journal, clock)
    assert again.get(r.coid).limit == 95.0 and again.get(r.coid).state is St.CANCELED


def test_a_cancel_the_venue_has_not_confirmed_stays_pending():
    b, clock = venue()
    om, _, _ = manager(b, clock)
    req = OrderRequest("A", "buy", 10, "limit", "day", client_order_id("1", "rule", "A", DAY, "buy"), limit_price=90)
    r = om.submit(req, strategy="rule", purpose="buy", session=DAY)
    b.cancel = lambda oid: None  # accepted (204), not done yet
    om.cancel(r.coid)
    assert r.state is St.PENDING_CANCEL
    b.orders[r.order_id]["status"] = "canceled"
    om.sync()
    assert r.state is St.CANCELED


@pytest.mark.parametrize("shape", ["nested", "detached"])
def test_a_fill_on_a_replaced_stop_leg_is_found_whichever_way_alpaca_lists_it(shape):
    """Issue #11: does a replaced stop leg appear under its parent? Alpaca's documentation does not say and no
    recorded paper response exists yet. The manager books fills from the account activities by every id an
    order ever had, so it finds the stop's fill in both shapes; the old engine looked only at the parent's legs,
    which in the detached shape never shows the fill (audit D11)."""
    b, clock = venue(edits={m: {"l": 97.0} for m in range(40, 45)}, replace_new_id=True, replaced_leg=shape)
    om, _, booked = manager(b, clock)
    req = OrderRequest("A", "buy", 10, "market", "gtc", client_order_id("1", "dip", "A", DAY, "entry"),
                       order_class="bracket", take_profit=110.0, stop_loss=95.0)
    r = om.submit(req, strategy="dip", purpose="entry", session=DAY)
    run(b, clock, 30, 31)
    om.sync()
    leg = next(x["id"] for x in b.order(r.order_id)["legs"] if x["type"] == "stop")
    new = om.replace_leg(r.coid, leg, stop=98.0)
    assert new and new != leg and new in r.ids
    run(b, clock, 32, 41)
    om.sync()
    assert [(f.side, f.qty, f.px) for f in booked] == [("buy", 10, 100.0), ("sell", 10, 98.0)]
    assert "A" not in b.pos and not om.foreign
    parent_legs = b.order(r.order_id)["legs"]
    assert any(x["status"] == "filled" for x in parent_legs) is (shape == "nested")


# ---------------------------------------------------------------- outage drills: zero duplicate orders


class Killed(BaseException):
    """The process dies (not an Exception: nothing in the manager catches it)."""


def test_drill_process_killed_after_the_intent_before_the_venue_call():
    b, clock = venue()
    journal = Journal(now=clock)
    real = b.submit
    b.submit = lambda req: (_ for _ in ()).throw(Killed())
    om, _, _ = manager(b, clock, journal)
    with pytest.raises(Killed):
        om.submit(mkt(), strategy="rule", purpose="buy", session=DAY)
    b.submit = real
    om2, _, _ = manager(b, clock, journal)  # restart from the journal
    om2.recover()
    assert om2.blocked("A") and not b.orders  # the intent is unresolved: nothing new in A
    clock.advance(seconds=121)  # past the lag window (#944)
    om2.recover()
    r = om2.get(client_order_id("1", "rule", "A", DAY, "buy"))
    assert r.state is St.REJECTED and r.reason.startswith("lost")
    coid = om2.next_coid("1", "rule", "A", DAY, "buy")
    # an orphaned intent (#775's case, not a submit of this process without an answer: the double-buy fix #959 holds
    # only that one): #944 sends it again under its OWN client id, so even a kill after the venue call is one order
    assert coid == r.coid and r.reason == LOST
    om2.submit(OrderRequest("A", "buy", 100, "market", "day", coid), strategy="rule", purpose="buy", session=DAY)
    assert len(b.orders) == 1 and r.state is St.ACCEPTED


def test_drill_process_killed_after_the_venue_accepted_before_the_answer_was_written():
    b, clock = venue()
    journal = Journal(now=clock)
    real = b.submit

    def accept_then_die(req):
        real(req)
        raise Killed()

    b.submit = accept_then_die
    om, _, _ = manager(b, clock, journal)
    with pytest.raises(Killed):
        om.submit(mkt(), strategy="rule", purpose="buy", session=DAY)
    b.submit = real
    om2, _, booked = manager(b, clock, journal)
    om2.recover()
    r = om2.get(client_order_id("1", "rule", "A", DAY, "buy"))
    assert r.state is St.ACCEPTED and om2.blocked("A") is None
    assert om2.submit(mkt(), strategy="rule", purpose="buy", session=DAY) is r
    run(b, clock, 30, 31)
    om2.sync()
    assert len(b.orders) == 1 and r.booked == 100 and len(booked) == 1


def test_drill_network_cut_mid_order_and_through_the_sync():
    b, clock = venue()
    om, _, booked = manager(b, clock)
    real = b.submit

    def cut_after_send(req):
        real(req)
        b.down = True  # the answer is lost on the way back
        raise BrokerError(0, "connection reset")

    b.submit = cut_after_send
    r = om.submit(mkt(), strategy="rule", purpose="buy", session=DAY)
    b.submit = real
    assert r.state is St.UNKNOWN
    run(b, clock, 30, 31)  # the venue fills it while we cannot see
    om.sync()  # every read fails: nothing changes, nothing is sent, the errors are kept
    assert r.state is St.UNKNOWN and om.errors and om.blocked("A")
    b.down = False
    om.sync()
    om.sync()
    assert r.state is St.FILLED and r.booked == 100 and len(booked) == 1 and len(b.orders) == 1


def test_a_submit_the_rate_limit_answered_is_rejected_as_not_taken_and_a_new_attempt_goes_out():
    """Soak of 30 Nov 2026 (audit 3, T-5): a 429 is the venue's rate limit refusing the request before it is
    processed. The record is rejected as not taken (`fence.unproved`: the send stays open and tries again), never
    `unknown` (its shares would count as working and the send closed on it); the next attempt is a new client id."""
    from kaibot.engine.fence import unproved

    b, clock = venue()
    om, _, _ = manager(b, clock)
    real = b.submit

    def limited(req):
        raise BrokerError(429, '{"code":42910000,"message":"rate limit exceeded"}')

    b.submit = limited
    r = om.submit(mkt(symbol="A", side="buy", purpose="buy"), strategy="rule", purpose="buy", session=DAY)
    b.submit = real
    assert r.state is St.REJECTED and unproved(r.reason) and not om.blocked("A") and not b.orders
    again = om.submit(mkt(symbol="A", side="buy", purpose="buy", attempt=2), strategy="rule", purpose="buy",
                      session=DAY)
    assert again.state is not St.REJECTED and len(b.orders) == 1
    assert not unproved("0: faulty: no answer") and not unproved("403: forbidden")


def test_a_resent_orphan_answered_429_stays_unknown():
    """The orphan of a dead process (#775): a 429 on the resend says nothing of the dead process's own call, which
    may have reached the venue, so it is not "not taken"."""
    b, clock = venue()
    om, _, _ = manager(b, clock)
    r = om.submit(mkt(), strategy="rule", purpose="buy", session=DAY)
    om._state(r, St.INTENT, reason="test: an orphan")
    r.state = St.INTENT
    real = b.submit
    b.submit = lambda req: (_ for _ in ()).throw(BrokerError(429, "rate limit exceeded"))
    om.resendable = lambda rec: True
    om.resend(r.coid)
    b.submit = real
    assert r.state is St.UNKNOWN


# ---------------------------------------------------------------- reconciliation


def test_reconciliation_finds_quantity_foreign_fill_unbooked_and_cash_differences():
    b, clock = venue()
    om, _, _ = manager(b, clock)
    b.submit(OrderRequest("A", "buy", 5, "market", "day", "someone-else"))  # not through the manager
    run(b, clock, 30, 31)
    om.sync()
    rec = compare({"A": 0.0}, b.positions(), om=om, ledger_cash=100_000.0, ledger_cash0=100_000.0,
                  broker_cash=float(b.cash), broker_cash0=100_000.0, equity=100_000.0)
    assert {d.kind for d in rec.diffs} == {"quantity", "foreign_fill", "cash"}
    assert compare({"A": 5.0}, b.positions(), ledger_cash=b.cash, ledger_cash0=1, broker_cash=b.cash,
                   broker_cash0=1).ok


def test_the_reconciler_refuses_trades_on_differences_but_never_protective_stops():
    state = {"ledger": {"A": 10.0}, "broker": {"A": {"qty": "12"}}}
    rc = Reconciler(lambda: {"ledger_qty": state["ledger"], "broker_positions": state["broker"]})
    assert rc.allows("A", "buy") == "not reconciled yet"
    rc.check("startup")
    assert "quantity" in rc.allows("A", "buy") and rc.allows("B", "buy") is None
    assert rc.allows("A", "sell", purpose="stop") is None
    state["ledger"]["A"] = 12.0  # the late activity arrived
    rc.check()
    assert rc.allows("A", "buy") is None
    cash = Reconciler(lambda: {"ledger_qty": {}, "broker_positions": {}, "ledger_cash": 90.0, "ledger_cash0": 100.0,
                               "broker_cash": 100.0, "broker_cash0": 100.0, "receivable": 0.0})
    cash.check()
    assert "cash" in cash.allows("B", "buy") and cash.allows("B", "sell") is None


def test_the_paper_adapter_sends_qty_only_when_a_replace_asks_for_it():
    from kaibot.broker.alpaca import AlpacaPaper

    a = AlpacaPaper("k", "s")
    sent = []
    a._t = lambda method, path, params=None, body=None: sent.append((method, path, body)) or {"id": "n1"}
    a.replace_stop("o1s", 98.5)
    a.replace("o2", stop_price=90.0, qty=7)
    assert sent == [("PATCH", "/v2/orders/o1s", {"stop_price": "98.50"}),
                    ("PATCH", "/v2/orders/o2", {"qty": "7", "stop_price": "90.00"})]


# ---------------------------------------------------------------- QA-Ops review of #172


def cash_reader(state):
    return lambda: {"ledger_qty": {}, "broker_positions": {}, "ledger_cash": 100_000.0, "ledger_cash0": 100_000.0,
                    "broker_cash": 100_000.0 + state["drift"], "broker_cash0": 100_000.0, "equity": 100_000.0}


def test_r1_an_owner_resolution_of_a_real_cash_drift_persists_until_the_difference_changes():
    """Review R1: $100 drift at $100k (tolerance $50), resolve, check again: buys were refused forever."""
    journal = Journal()
    state = {"drift": -100.0}
    rc = Reconciler(cash_reader(state), journal)
    rc.check()
    assert "cash" in rc.allows("X", "buy")
    with pytest.raises(ValueError, match="reason"):
        rc.resolve("")
    rc.resolve("regulatory fees the ledger does not model", by="owner")
    assert rc.check().ok and rc.allows("X", "buy") is None
    again = Reconciler(cash_reader(state), journal)  # a restart folds the resolution back
    assert again.check().ok
    state["drift"] = -130.0  # within the tolerance of the accepted difference: still fine
    assert again.check().ok
    state["drift"] = -200.0  # the difference changed: a new one, buys refused again
    assert not again.check().ok and "cash" in again.allows("X", "buy")
    kinds = [k for _, _, k, _ in journal.entries(kinds=("reconcile", "reconcile_resolved"))]
    assert "reconcile_resolved" in kinds


def test_r1_the_owner_command_clears_the_last_difference_from_the_journal(capsys):
    from kaibot.engine import reconcile

    journal = Journal()
    state = {"drift": -100.0}
    Reconciler(cash_reader(state), journal).check()
    assert reconcile.main(["--accept", "fees", "--journal", ":memory:"], journal=journal) == 0
    assert Reconciler(cash_reader(state), journal).check().ok
    assert reconcile.main(["--accept", "", "--journal", ":memory:"], journal=journal) == 2
    assert reconcile.ACCEPT_COMMAND == "accept_reconcile"


def test_r2_a_sell_that_reduces_exposure_is_allowed_in_a_symbol_whose_shares_differ():
    rc = Reconciler(lambda: {"ledger_qty": {"A": 10.0}, "broker_positions": {"A": {"qty": "12"}}})
    rc.check()
    assert rc.allows("A", "sell", "target", qty=10) is None  # <= min(ledger, broker): takes risk off
    assert "quantity" in rc.allows("A", "sell", "target", qty=11)
    assert "quantity" in rc.allows("A", "buy", "target", qty=1)
    for purpose in ("exit", "stop", "cancel", "flatten"):
        assert rc.allows("A", "sell", purpose, qty=99) is None


def test_lost_needs_two_lookups_with_real_time_between_them():
    """Review: recover() looked twice within milliseconds; the second miss must be >= 30 s after the first."""
    b, clock = venue()
    b.script.timeout("A", accepted=False)
    om, _, _ = manager(b, clock)
    r = om.submit(mkt(), strategy="rule", purpose="buy", session=DAY)
    clock.advance(minutes=10)
    om.recover()
    assert r.state is St.UNKNOWN and r.misses == 1
    clock.advance(seconds=31)
    om.resolve()
    assert r.state is St.REJECTED and r.misses == 2


def test_adopt_takes_the_venues_terms_after_a_restart_mid_replace():
    b, clock = venue(replace_new_id=True)
    om, journal, _ = manager(b, clock)
    req = OrderRequest("A", "buy", 10, "limit", "day", client_order_id("1", "rule", "A", DAY, "buy"), limit_price=90)
    r = om.submit(req, strategy="rule", purpose="buy", session=DAY)
    b.replace(r.order_id, limit_price=95.0)  # applied at the venue, the answer lost
    om2 = OrderManager(b, journal, clock)
    om2.sync()
    r2 = om2.get(r.coid)
    assert r2.limit == 95.0 and r2.order_id != r.order_id


# ---------------------------------------------------------------- issue #179: accept-command edge cases


def test_179_accept_refuses_a_difference_that_has_already_healed(capsys):
    from kaibot.engine import reconcile

    journal = Journal()
    state = {"drift": -100.0}
    rc = Reconciler(cash_reader(state), journal)
    assert not rc.check().ok
    state["drift"] = 0.0  # a late activity: the difference heals at the next check
    assert rc.check().ok
    assert reconcile.main(["--accept", "fees", "--journal", ":memory:"], journal=journal) == 2
    assert "healed" in capsys.readouterr().err
    assert journal.entries(kinds=("reconcile_resolved",)) == []
    state["drift"] = -100.0  # the same amount again later: NOT silently accepted
    assert not rc.check().ok


def test_179_the_engine_command_re_reads_and_refuses_a_difference_healed_since_the_last_check():
    journal = Journal()
    state = {"drift": -100.0}
    rc = Reconciler(cash_reader(state), journal)
    rc.check()
    state["drift"] = 0.0  # healed after the owner was shown it, before the command is applied
    with pytest.raises(ValueError, match="healed"):
        rc.resolve("fees")
    assert journal.entries(kinds=("reconcile_resolved",)) == [] and rc.last.ok
    state["drift"] = -100.0
    assert not rc.check().ok
    mem = Reconciler(cash_reader({"drift": -100.0}))  # without a journal: the same rule
    mem.check()
    mem.read = cash_reader({"drift": 0.0})
    with pytest.raises(ValueError, match="healed"):
        mem.resolve("fees")


def test_179_the_engine_command_accepts_only_what_is_still_there_at_the_value_shown():
    journal = Journal()
    state = {"drift": -100.0}
    rc = Reconciler(cash_reader(state), journal)
    rc.check()
    state["drift"] = -400.0  # changed since the owner looked: not what was accepted
    with pytest.raises(ValueError, match="changed"):
        rc.resolve("fees")
    assert not rc.last.ok and journal.entries(kinds=("reconcile_resolved",)) == []
    rc.check()
    rc.resolve("fees, looked again")  # accepts the value now shown
    assert rc.check().ok


def test_179_an_accepted_offset_expires_at_the_next_session_start_unless_the_difference_is_still_there():
    journal = Journal()
    state = {"drift": -100.0}
    rc = Reconciler(cash_reader(state), journal)
    rc.check("startup")
    rc.resolve("fees")
    assert rc.check().ok
    # still there at the next session start, at the accepted value: carried into the new session
    assert rc.check("session_start").ok and rc.accepted
    # healed during the session: the offset still stands until the next session start ...
    state["drift"] = 0.0
    assert rc.check().ok and rc.accepted
    # ... where it is re-evaluated, found healed, and expires (journalled)
    assert rc.check("session_start").ok and rc.accepted == {}
    (exp,) = [b for _, _, k, b in journal.entries(kinds=("reconcile_expired",))]
    assert exp["offsets"] == [{"kind": "cash", "symbol": None, "offset": -100.0}] and exp["when"] == "session_start"
    # the same amount again: a new difference, blocked, also after a restart
    state["drift"] = -100.0
    assert not rc.check().ok
    assert not Reconciler(cash_reader(state), journal).check("startup").ok


def test_179_a_changed_difference_at_the_session_start_expires_the_old_offset_and_blocks():
    journal = Journal()
    state = {"drift": -100.0}
    rc = Reconciler(cash_reader(state), journal)
    rc.check()
    rc.resolve("fees")
    state["drift"] = -400.0
    assert not rc.check("session_start").ok and rc.accepted == {}
    state["drift"] = -100.0  # back to the old value: the expired offset does not cover it
    assert not rc.check().ok


def test_179_a_failed_read_at_the_session_start_expires_nothing():
    journal = Journal()
    state = {"drift": -100.0}
    rc = Reconciler(cash_reader(state), journal)
    rc.check()
    rc.resolve("fees")

    def down():
        raise RuntimeError("broker unreachable")

    rc.read = down
    with pytest.raises(RuntimeError):
        rc.check("session_start")
    assert rc.accepted


# ---------------------------------------------------------------- #507: an old order's unbooked fill
def test_507_an_unbooked_fill_older_than_the_last_booked_one_is_still_read_and_booked():
    """The activities are read from a little before the last booked fill. A finished order whose fill is still
    unbooked (its activity came late) must pull that start back, or its fill is never read again once a later
    fill of another order has been booked."""
    b, clock = venue()
    om, _, booked = manager(b, clock)
    first = om.submit(mkt("A", qty=10), strategy="rule", purpose="buy", session=DAY)
    run(b, clock, 30, 31)
    real = b.activities
    b.activities = lambda after=None, types=("FILL",): [a for a in real(after, types)
                                                         if a.get("order_id") != first.order_id]  # A's is late
    om.sync()
    assert first.state is St.FILLED and om.unbooked("A", "rule") == 10 and not booked
    clock.advance(minutes=45)
    second = om.submit(mkt("B", qty=5), strategy="rule", purpose="buy", session=DAY)
    run(b, clock, 80, 81)
    om.sync()
    assert second.state is St.FILLED and [f.symbol for f in booked] == ["B"]  # the last fill is now B's, 45 min on
    b.activities = real
    om.sync()
    assert [f.symbol for f in booked] == ["B", "A"] and om.unbooked("A") == 0 and first.booked == 10
# ---------------------------------------------------------------- #491: a cancel the venue never got is sent again
def _resting(b, clock):
    om, journal, _ = manager(b, clock)
    r = om.submit(OrderRequest("A", "buy", 10, "limit", "day", client_order_id("1", "rule", "A", DAY, "buy"),
                               limit_price=90), strategy="rule", purpose="buy", session=DAY)
    return om, journal, r


def _cancels(b):
    return [c for c in b.calls if c.startswith("cancel ")]


def test_491_a_cancel_lost_to_the_network_is_sent_again_by_a_later_sync():
    from kaibot.engine.orders import CANCEL_RESEND_S

    b, clock = venue()
    om, _, r = _resting(b, clock)
    b.down = True
    om.cancel(r.coid)
    assert r.state is St.PENDING_CANCEL and _cancels(b) == [] and any("cancel: 0" in e for _, e in om.errors)
    b.down = False
    om.sync()  # too soon after the request: a request in flight is not doubled
    assert _cancels(b) == [] and r.state is St.PENDING_CANCEL
    clock.advance(seconds=CANCEL_RESEND_S)
    om.sync()
    assert len(_cancels(b)) == 1 and b.orders[r.order_id]["status"] == "canceled" and r.state is St.CANCELED
    clock.advance(minutes=5)
    om.sync()
    assert len(_cancels(b)) == 1  # ended: nothing more is asked


def test_491_a_restart_asks_again_at_once():
    b, clock = venue()
    om, journal, r = _resting(b, clock)
    om._state(r, St.PENDING_CANCEL)  # the journal entry of a cancel whose venue call the kill prevented
    om2 = OrderManager(b, journal, clock, run_id="1")
    assert om2.get(r.coid).state is St.PENDING_CANCEL and _cancels(b) == []
    om2.recover()
    assert len(_cancels(b)) == 1 and om2.get(r.coid).state is St.CANCELED


def test_491_a_venue_that_shows_pending_cancel_is_not_asked_again():
    b, clock = venue()
    om, _, r = _resting(b, clock)
    real = b.cancel

    def slow(order_id):  # the venue takes the request and has not finished it (Alpaca's `pending_cancel`)
        b.calls.append(f"cancel {order_id}")
        b.orders[order_id]["status"] = "pending_cancel"

    b.cancel = slow
    om.cancel(r.coid)
    for _ in range(3):
        clock.advance(minutes=1)
        om.sync()
    assert len(_cancels(b)) == 1 and r.state is St.PENDING_CANCEL
    b.orders[r.order_id]["status"] = "new"  # (only so the simulated venue's own cancel accepts it)
    b.cancel = real
    clock.advance(minutes=1)
    om.sync()
    assert r.state is St.CANCELED


def test_491_a_fill_that_beat_the_lost_cancel_is_booked_and_nothing_is_cancelled():
    b, clock = venue()
    om, _, r = _resting(b, clock)
    b.down = True
    om.cancel(r.coid)
    b.down = False
    b.orders[r.order_id]["limit_price"] = 1000.0  # the order fills at the venue before the cancel is asked again
    clock.advance(minutes=2)
    b.advance(clock())
    om.sync()
    if r.state is not St.FILLED:
        clock.advance(minutes=1)
        b.advance(clock())
        om.sync()
    assert r.state is St.FILLED and r.booked == 10 and b.orders[r.order_id]["status"] == "filled"


def test_491_a_venue_that_never_acts_on_the_cancel_is_asked_less_and_less_often():
    """QA-Ops second key on #521: the repeat is bounded. The venue reads the order (still `new`) and ignores every
    cancel: the wait doubles from CANCEL_RESEND_S to CANCEL_RESEND_MAX_S, so an hour of this is about 15 requests
    for the order, not 240, and every repeat is noted for the caller."""
    from kaibot.engine.orders import CANCEL_RESEND_MAX_S, CANCEL_RESEND_S

    b, clock = venue()
    om, _, r = _resting(b, clock)
    b.cancel = lambda order_id: b.calls.append(f"cancel {order_id}")  # taken, never acted on
    om.cancel(r.coid)
    at = []
    for k in range(360):  # an hour of syncs ten seconds apart
        clock.advance(seconds=10)
        n = len(_cancels(b))
        om.sync()
        if len(_cancels(b)) > n:
            at.append(k * 10 + 10)
    gaps = [b_ - a_ for a_, b_ in zip(at, at[1:], strict=False)]
    assert at[0] <= CANCEL_RESEND_S + 10 and gaps[:3] == [30, 60, 120]
    assert max(gaps) <= CANCEL_RESEND_MAX_S + 10 and 10 <= len(at) <= 20, at
    assert r.state is St.PENDING_CANCEL and any("cancel sent again" in e for _, e in om.errors)
