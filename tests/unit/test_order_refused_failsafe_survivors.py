"""#546 (weekly mutation testing), target `orders` (engine/orders.py), last pass: the 8 survivors of the trial of
main @ 03d6f09 (48263966043, named by the scratch-branch trial 48265815675), and the 63 that the first version of
this file uncovered (trial 48270807713: `book_failsafe_sale` had been reached by none of the target's tests).
`_refused` logs a refused payload once per key and reason, naming what it was and why; `finish_failsafe_sales`
completes a cut fail-safe sale only within a run, from its first entry's facts; `book_failsafe_sale` books a sale
one entry per sleeve, with every fact of the activity, the watchdog as the seller unless told otherwise, and refuses
what it cannot book. On a manager over the fake journal of test_order_lost_evidence_survivors.py."""

from __future__ import annotations

import logging

import pytest
from test_order_lost_evidence_survivors import NOW, Journal, Venue

from kaibot.engine.orders import OrderManager

LOGGER = "kaibot.engine.orders"


def mgr(journal=None, run_id=7):
    return OrderManager(Venue(), journal or Journal(), lambda: NOW, run_id=run_id)


def errors(caplog):
    return [r.getMessage() for r in caplog.records if r.name == LOGGER and r.levelno == logging.ERROR]


# ------------------------------------------------------------------ _refused
def test_a_refused_payload_is_logged_once_per_key_and_reason_with_what_and_why(caplog):
    m = mgr()
    caplog.set_level(logging.ERROR, logger=LOGGER)
    m._refused("order:a", "no fill price", "order view")
    assert errors(caplog) == ["broker payload refused (order view): no fill price"]
    m._refused("order:a", "no fill price", "order view")  # the same again: counted and kept, not logged again
    assert len(errors(caplog)) == 1
    m._refused("order:b", "no fill price", "fill activity")  # another key, the same reason: logged
    m._refused("order:a", "qty -1", "order view")  # the same key, a new reason: logged
    assert errors(caplog)[1:] == ["broker payload refused (fill activity): no fill price",
                                  "broker payload refused (order view): qty -1"]
    assert m.invalid_count == 4 and m.invalid == {"order:a": "qty -1", "order:b": "no fill price"}


# ------------------------------------------------------------------ finish_failsafe_sales
FIRST = {"run_id": 7, "activity": "act-1", "strategy": "rule", "symbol": "A", "side": "sell", "qty": 40.0,
         "px": 10.0, "fees": 0.4, "ts": "2026-08-03T19:50:00Z", "purpose": "flatten", "session": "s",
         "order_id": "o1", "by": "watchdog", "reason": "stop", "client_order_id": None,
         "sleeves": [["rule", 40.0], ["mom", 60.0]]}


def journal_cut_after_first_sleeve():
    """A fail-safe sale of 100 shares over two sleeves whose booking a kill cut after the first sleeve's entry."""
    j = Journal()
    j.append("fill", FIRST)
    return j


def test_a_cut_fail_safe_sale_is_finished_within_a_run():
    j = journal_cut_after_first_sleeve()
    m = mgr(j)
    out = m.finish_failsafe_sales()
    assert len(out) == 1
    fees = out[0].pop("fees")
    assert abs(fees - 0.6) < 1e-12  # the first sleeve's fee per share (0.01) times the second's 60 shares
    want = {k: v for k, v in FIRST.items() if v is not None and k != "fees"}
    assert out[0] == {**want, "strategy": "mom", "qty": 60.0}
    assert [(kind, b["strategy"], b["qty"]) for _, _, kind, b in j.rows] == [("fill", "rule", 40.0),
                                                                            ("fill", "mom", 60.0)]
    assert mgr(j).finish_failsafe_sales() == []  # both sleeves journalled: nothing left


def test_without_a_run_a_cut_fail_safe_sale_is_not_written():
    j = journal_cut_after_first_sleeve()
    m = mgr(j, run_id=None)
    assert m.finish_failsafe_sales() == []
    assert len(j.rows) == 1


# ------------------------------------------------------------------ finish_failsafe_sales: the first entry's facts
def cut(**first):
    j = Journal()
    j.append("fill", {**FIRST, **first})
    return mgr(j), j


@pytest.mark.parametrize("qty", [0.0, 1e-9])
def test_a_first_entry_of_no_shares_is_not_finished(qty):
    m, j = cut(qty=qty)  # nothing to share a fee by: skipped (0 or None would divide by zero)
    assert m.finish_failsafe_sales() == [] and len(j.rows) == 1


def test_a_sale_of_no_shares_does_not_stop_the_next_one_being_finished():
    j = Journal()
    j.append("fill", {**FIRST, "activity": "act-0", "qty": 0.0})
    j.append("fill", FIRST)
    assert [(b["activity"], b["strategy"]) for b in mgr(j).finish_failsafe_sales()] == [("act-1", "mom")]


def test_a_first_entry_without_a_qty_is_not_finished():
    m, j = cut(qty=None)
    assert m.finish_failsafe_sales() == [] and len(j.rows) == 1


def test_a_one_share_first_entry_is_finished_with_its_fee_share():
    m, _ = cut(qty=1.0, fees=0.02)
    assert [(b["strategy"], b["qty"], b["fees"]) for b in m.finish_failsafe_sales()] == [("mom", 60.0, 1.2)]


@pytest.mark.parametrize("fees", [None, 0.0])
def test_a_sale_without_a_fee_is_finished_without_one(fees):
    m, _ = cut(fees=fees)
    assert [(b["strategy"], b["fees"]) for b in m.finish_failsafe_sales()] == [("mom", 0.0)]


# ------------------------------------------------------------------ book_failsafe_sale
SALE = {"id": "act-2", "symbol": "A", "side": "sell", "qty": "100", "price": "5.5", "fees": "0.4",
        "transaction_time": "2026-08-03T19:50:00Z", "order_id": "o2"}


def booked(sale=None, parts=(("rule", 40.0), ("mom", 60.0)), run_id=7, **kw):
    m = mgr(run_id=run_id)
    m.foreign["act-2"] = dict(SALE if sale is None else sale)
    m.foreign["act-3"] = {**SALE, "id": "act-3"}  # another foreign fill: left where it is
    out = m.book_failsafe_sale("act-2", list(parts), session="s", reason=kw.pop("reason", "stop"), **kw)
    return m, out


def test_a_fail_safe_sale_is_booked_as_the_watchdogs_unless_told_otherwise():
    m, out = booked(parts=[("rule", 100.0)])
    assert [(b["by"], b["strategy"], b["qty"]) for b in out] == [("watchdog", "rule", 100.0)]
    assert [b["by"] for _, _, kind, b in m.journal.rows if kind == "fill"] == ["watchdog"]


def test_a_fail_safe_sale_is_booked_one_entry_per_sleeve_with_every_fact():
    m, out = booked(by="deadman", client_order_id="kbfs-A-1", reason="r" * 250)
    common = {"run_id": 7, "activity": "act-2", "symbol": "A", "side": "sell", "px": 5.5,
              "ts": "2026-08-03T19:50:00Z", "purpose": "flatten", "session": "s", "order_id": "o2",
              "by": "deadman", "reason": "r" * 200, "client_order_id": "kbfs-A-1",
              "sleeves": [["rule", 40.0], ["mom", 60.0]]}
    fees = [b.pop("fees") for b in out]
    assert out == [{**common, "strategy": "rule", "qty": 40.0}, {**common, "strategy": "mom", "qty": 60.0}]
    assert fees == pytest.approx([0.16, 0.24], abs=1e-12)  # the activity's fee, shared by shares
    rows = [b for _, _, kind, b in m.journal.rows if kind == "fill"]
    assert [{k: v for k, v in b.items() if k != "fees"} for b in rows] == out
    assert set(m.foreign) == {"act-3"} and "act-2" in m.seen


def test_a_fail_safe_sale_without_a_fee_is_booked_without_one():
    _, out = booked({k: v for k, v in SALE.items() if k != "fees"})
    assert [b["fees"] for b in out] == [0.0, 0.0]


def test_a_one_share_sale_is_booked():
    _, out = booked({**SALE, "qty": "1"}, parts=[("rule", 1.0)])
    assert [(b["strategy"], b["qty"]) for b in out] == [("rule", 1.0)]


def test_the_sleeves_may_differ_from_the_sale_by_the_tolerance_only():
    # 2e-9 - 1e-9 is exactly 1e-9 in floats: within the tolerance (`> 1e-9` refuses)
    _, out = booked({**SALE, "qty": "1e-9"}, parts=[("rule", 2e-9)])
    assert [b["qty"] for b in out] == [2e-9]


@pytest.mark.parametrize("sale, parts, run_id", [
    ({**SALE, "_invalid": "no price"}, [("rule", 100.0)], 7),  # refused by broker/payloads: never booked
    ({**SALE, "side": "buy"}, [("rule", 100.0)], 7),  # not a sale
    (SALE, [("rule", 100.0)], None),  # no run to book it in
    (SALE, [("rule", 40.0), ("mom", 50.0)], 7),  # the sleeves' shares are not the sale's
    (SALE, [("rule", 100.5)], 7),
    ({**SALE, "qty": "1e-9"}, [("rule", 1e-9)], 7),  # no shares
])
def test_a_sale_that_cannot_be_booked_is_left_as_it_was(sale, parts, run_id):
    m, out = booked(sale, parts, run_id=run_id)
    assert out == [] and m.journal.rows == [] and set(m.foreign) == {"act-2", "act-3"}
