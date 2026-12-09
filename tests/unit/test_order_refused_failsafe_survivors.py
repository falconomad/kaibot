"""#546 (weekly mutation testing), target `orders` (engine/orders.py), last pass: the 8 survivors of the trial of
main @ 03d6f09 (48263966043, named by the scratch-branch trial 48265815675). `_refused` logs a refused payload once
per key and reason, naming what it was and why; `finish_failsafe_sales` books only within a run;
`book_failsafe_sale` names the watchdog as the seller unless told otherwise. On a manager over the fake journal of
test_order_lost_evidence_survivors.py."""

from __future__ import annotations

import logging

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


# ------------------------------------------------------------------ book_failsafe_sale
def test_a_fail_safe_sale_is_booked_as_the_watchdogs_unless_told_otherwise():
    m = mgr()
    m.foreign["act-2"] = {"id": "act-2", "symbol": "A", "side": "sell", "qty": "10", "price": "5",
                          "transaction_time": "2026-08-03T19:50:00Z", "order_id": "o2"}
    out = m.book_failsafe_sale("act-2", [("rule", 10.0)], session="s", reason="stop")
    assert [(b["by"], b["strategy"], b["qty"]) for b in out] == [("watchdog", "rule", 10.0)]
    assert [b["by"] for _, _, kind, b in m.journal.rows if kind == "fill"] == ["watchdog"]
