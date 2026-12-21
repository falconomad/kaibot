"""Audit 3 E-7 (#855, M24 10D.4): every fail-safe sale is booked, under one shared record.

Before: only a watchdog `close_position` whose answer named the order was booked (#693, the close record). The
watchdog's sale of PART of a position (kbdm-intraday-<symbol>-<session>-x.g<n>) and every sale of the database
dead-man (the same id since 0044, #585) stayed fills on unknown orders, for the owner to accept. A booking was
tried only inside the daily path's sync, which reads nothing while the path has no open order. Two sleeves were
booked in two journal entries under one activity id: a kill between them left the second unbooked for good (the
fold marks the activity seen).

Now: the watchdog records its partial sales too (with their fail-safe id); the engine books a foreign sale by the
close record or, failing that, by the sale's own fail-safe id, read from the venue once per order; every entry of a
booking names all its sleeves, so one written entry is enough to complete the rest after a restart
(`OrderManager.finish_failsafe_sales`); the reconciliation's read of the fills books them too."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from test_order_manager import DAY, et, manager, run, venue

from kaibot.broker.protocol import OrderRequest
from kaibot.engine import failsafe
from kaibot.engine.journal import Journal
from kaibot.engine.live_daily import LiveDaily
from kaibot.engine.watchdog import Watchdog, failsafe_coid

SALE = failsafe_coid("intraday", "A", et(DAY, "15:55"), "x", 0)  # kbdm-intraday-A-20260915-x.g0


def test_the_shared_sale_id_is_recognised_and_nothing_else_is():
    assert SALE == "kbdm-intraday-A-20260915-x.g0"
    assert failsafe.is_failsafe_sale(SALE, "A")
    assert failsafe.is_failsafe_sale("kbdm-intraday-A-20260915-x.g12", "A")
    assert failsafe.is_failsafe_sale("kbdm-intraday-A-20260915153000-x", "A")  # 0019-0030's form
    assert failsafe.is_failsafe_sale("kbwd-intraday-A-20260915-x.g0", "A")
    assert not failsafe.is_failsafe_sale(SALE, "B")  # another symbol's sale
    assert not failsafe.is_failsafe_sale("kbdm-trend_momentum-A-20260915-dmstop.g0", "A")  # a stop
    assert not failsafe.is_failsafe_sale("kb1-rule-A-20260915-sell-1", "A")  # the engine's own
    assert not failsafe.is_failsafe_sale("8d1c6f0e-owner-order", "A") and not failsafe.is_failsafe_sale(None, "A")


def test_the_watchdog_records_its_partial_sale_with_the_shared_id(tmp_path, intraday_on):
    # #1713 (audit 6, E36-7 #1544): the watchdog sells shares no sleeve explains only with the intraday path on;
    # this test is about how such a sale is recorded, so it runs with the path on (tests/conftest.py). The stub plan
    # carries the field failsafe.Plan gained in the same change (`unexplained`, empty: everything is explained)
    b, clock = venue()
    b.submit(OrderRequest("A", "buy", 100, "market", "day"))
    run(b, clock, 30, 32)
    dog = Watchdog(b, store=None, now=clock, cancel_log=tmp_path / failsafe.CANCELS_FILE)
    dog._plan = lambda flatten, orders=None: SimpleNamespace(multi_day={"A": 60.0}, close=[],
                                                             sell=[("A", 40.0, [])], unexplained={})
    out = {"closed": []}
    dog._flatten(et(DAY, "15:55").date(), 1, out)
    assert out["closed"] == ["A"] and out["flatten_failed"] == {}
    lines = [json.loads(x) for x in (tmp_path / failsafe.CLOSES_FILE).read_text().splitlines()]
    assert len(lines) == 1 and lines[0]["symbol"] == "A" and lines[0]["order_id"]
    assert failsafe.is_failsafe_sale(lines[0]["client_order_id"], "A")
    rec = failsafe.watchdog_closes(tmp_path / failsafe.CLOSES_FILE)
    assert rec[lines[0]["order_id"]]["client_order_id"] == lines[0]["client_order_id"]


def _sold(coid: str | None, qty: int = 100):
    """A buy and a sale of `qty` A under `coid`, both on orders the manager does not know."""
    b, clock = venue()
    b.submit(OrderRequest("A", "buy", 100, "market", "day"))
    run(b, clock, 30, 32)
    sale = b.submit(OrderRequest("A", "sell", qty, "market", "day", coid))
    run(b, clock, 33, 35)
    return b, clock, sale


def _daily(b, clock, held, closes=None):
    """The daily path's booking step over a real venue and order manager, with a ledger of `held` sleeves."""
    booked: list = []
    events: list = []
    me = SimpleNamespace(_watchdog_closes=lambda: dict(closes or {}), now=clock, broker=b, _failsafe_ids={},
                         account=SimpleNamespace(holders=lambda s: list(held), book_fill=booked.append),
                         event=lambda name, body: events.append((name, body)))
    me._failsafe_sale_id = lambda oid, sym: LiveDaily._failsafe_sale_id(me, oid, sym)
    return me, booked, events


def _book(me, om):
    return LiveDaily._book_failsafe_closes(me, om)


def test_a_dead_man_sale_is_booked_by_its_shared_id_without_any_record():
    b, clock, sale = _sold(SALE, 40)
    om, journal, _ = manager(b, clock, run_id=1)
    om.read_fills()
    aid = next(k for k, a in om.foreign.items() if a["side"] == "sell")
    me, booked, events = _daily(b, clock, [("rule", 100.0)])
    assert _book(me, om) == [aid] and aid not in om.foreign
    assert [(x["strategy"], x["qty"], x["by"], x["client_order_id"]) for x in booked] == [
        ("rule", 40.0, "failsafe", SALE)]
    assert [n for n, _ in events] == ["watchdog_close_booked"] and events[0][1]["by"] == "failsafe"
    again, _, _ = manager(b, clock, journal=journal, run_id=1)  # a restart: read once, booked once
    again.read_fills()
    assert aid not in again.foreign and again.finish_failsafe_sales() == []


def test_a_partial_watchdog_sale_is_booked_from_its_close_record():
    b, clock, sale = _sold(SALE, 40)
    om, _, _ = manager(b, clock, run_id=1)
    om.read_fills()
    aid = next(k for k, a in om.foreign.items() if a["side"] == "sell")
    me, booked, _ = _daily(b, clock, [("rule", 100.0)], {sale["id"]: {"symbol": "A", "client_order_id": SALE}})
    me._failsafe_sale_id = lambda oid, sym: pytest.fail("the record names it: the venue is not asked")
    assert _book(me, om) == [aid]
    assert [(x["by"], x["qty"], x["client_order_id"]) for x in booked] == [("watchdog", 40.0, SALE)]


@pytest.mark.parametrize("coid", [None, "kbdm-trend_momentum-A-20260915-dmstop.g0", "kbdm-intraday-B-20260915-x.g0"])
def test_a_sale_without_the_shared_sale_id_stays_the_owners(coid):
    b, clock, _ = _sold(coid, 40)
    om, _, _ = manager(b, clock, run_id=1)
    om.read_fills()
    aid = next(k for k, a in om.foreign.items() if a["side"] == "sell")
    me, booked, _ = _daily(b, clock, [("rule", 100.0)])
    assert _book(me, om) == [] and aid in om.foreign and booked == []


def test_the_venue_is_asked_once_per_order_and_a_failed_read_is_asked_again():
    b, clock, sale = _sold(SALE, 40)
    om, _, _ = manager(b, clock, run_id=1)
    om.read_fills()
    me, booked, _ = _daily(b, clock, [])  # nothing in the ledger yet: the sale waits
    calls: list = []
    real = b.order

    def order(oid):
        calls.append(oid)
        if len(calls) == 1:
            raise RuntimeError("timeout")
        return real(oid)

    me.broker = SimpleNamespace(order=order)
    assert _book(me, om) == [] and _book(me, om) == [] and _book(me, om) == []
    assert calls == [sale["id"], sale["id"]]  # failed, then read and kept


def test_two_sleeves_after_a_kill_between_their_entries_end_equal_to_the_venue(tmp_path):
    """The kill between the two sleeves' entries: the first entry names both sleeves, so the restart books the
    second from it, and the ledger ends with what the venue holds (100 bought, 100 sold: nothing)."""
    b, clock, _ = _sold(SALE, 100)
    path = tmp_path / "journal.sqlite"
    om, journal, _ = manager(b, clock, journal=Journal(path, now=clock), run_id=1)
    om.read_fills()
    aid = next(k for k, a in om.foreign.items() if a["side"] == "sell")
    real, n = journal.append, []

    def append(kind, body):
        if kind == "fill" and n:
            raise SystemExit("killed between the two sleeves")
        n.append(kind)
        return real(kind, body)

    journal.append = append
    with pytest.raises(SystemExit):
        om.book_failsafe_sale(aid, [("other", 40.0), ("rule", 60.0)], session=DAY, reason="x", by="failsafe")
    journal.close()

    j2 = Journal(path, now=clock)
    again, _, _ = manager(b, clock, journal=j2, run_id=1)
    again.read_fills()
    assert aid not in again.foreign  # seen: never foreign again, so only the first entry could complete it
    me, booked, _ = _daily(b, clock, [("rule", 60.0)])  # the ledger after the restart: "other" sold, "rule" not
    assert _book(me, again) == []
    assert [(x["strategy"], x["qty"], x["activity"]) for x in booked] == [("rule", 60.0, aid)]
    fills = [body for _, _, k, body in j2.entries(kinds=("fill",)) if body.get("activity") == aid]
    assert sorted((f["strategy"], f["qty"]) for f in fills) == [("other", 40.0), ("rule", 60.0)]
    assert sum(f["qty"] for f in fills) == 100 and "A" not in b.positions()  # books equal to the venue
    per_share = {f["strategy"]: f.get("fees", 0.0) / f["qty"] for f in fills}
    assert per_share["rule"] == pytest.approx(per_share["other"])  # the sale's fee, shared by shares
    third, _, _ = manager(b, clock, journal=j2, run_id=1)  # and once complete, nothing more
    assert third.finish_failsafe_sales() == []


def test_the_reconciliation_read_books_a_fail_safe_sale_while_no_order_is_open():
    """E-7: the booking ran only in the sync, which reads nothing while the path has no open order; the
    reconciliation's read of the fills (`recon_view`) now books too."""
    import inspect

    src = inspect.getsource(LiveDaily.recon_view)
    assert src.index("self._book_failsafe_closes(om)") < src.index("self._prune()")
