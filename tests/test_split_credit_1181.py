"""#1181 (found by #1179's `paper_split_unapplied`, regression seed 797469109): a buy filled before a split's ex-date,
its fill booked only after the session start. The paper venue keeps the pre-split count, so the late retry saw no
share difference and the split was never booked; the stock was sold, and support's later correction credited the
split's new shares to an account whose ledger held none: an unexplained difference for ever.

1. A late-booked fill over an ex-date: the split is booked against the shares held as of the ex-date once the fill
   is known (the late retry runs again when the ledger gains a holding the session's read did not see). Never
   against shares bought on or after the ex-date (point-in-time): those are said once and not booked.
2. Support's correction on a sold position: venue shares of a stock the ledger no longer holds that are exactly the
   new shares of an announced split the ledger never booked, for the shares the run held over the ex-date, are
   adopted as a split credit (booked once under the split's key, #1158), one `split_booked` event names them, and
   the daily path sells them at the next closing auction. Any other count is not adopted (said once)."""

from __future__ import annotations

from test_corporate_actions_engine import SPLIT, Feed, Held
from test_failsafe_drills import DAY1, DAY2, MD
from test_live_daily_engine import SEND

from kaibot.engine.ledger import split_key
from kaibot.engine.reconcile import SPLIT_UNAPPLIED


def _splits(a):
    return [x for *_, x in a.eng.journal.entries(kinds=("split",))]


def _events(a, kind):
    return [e for e in a.store.tables["event"] if e["type"] == kind]


def _late_fill(a, qty=10.0, session=DAY1):
    a.ticks(a.open1, 0, 30)
    pa = float(a.eng.market.last_close("A"))
    a.broker.pos["A"] = {"qty": 40.0, "avg_entry_price": pa}
    a.eng._book("fill", {"run_id": a.rid, "strategy": MD, "symbol": "A", "side": "buy", "qty": 40.0, "px": pa,
                         "fees": 0.0, "coid": f"kb{a.rid}-{MD}-A-20260803-target-1", "session": DAY1})
    a.ticks(a.open1, 30, 383)
    pb = float(a.eng.market.last_close("B"))
    a.broker.pos["B"] = {"qty": qty, "avg_entry_price": pb}  # filled at the venue; its fill is late
    a.ticks(a.open1, 383, 390)
    a.after_close(a.open1)
    # the paper venue: Alpaca posts the SPLIT row and the record, the position keeps its old count (#1179)
    a.broker.non_trade.append({"activity_type": "SPLIT", "id": "ssp1", "date": DAY2, "symbol": "B", "qty": "0"})
    a.ticks(a.open2, 0, 1)  # the session start: no B in the ledger, so no split booked
    assert not _splits(a)
    return pb


def test_a_late_fill_over_the_ex_date_gets_the_split_the_paper_venue_did_not_apply(tmp_path, monkeypatch):
    a = Held(tmp_path, monkeypatch, Feed(SPLIT))
    pb = _late_fill(a)
    a.eng._book("fill", {"run_id": a.rid, "strategy": MD, "symbol": "B", "side": "buy", "qty": 10.0, "px": pb,
                         "fees": 0.0, "coid": f"kb{a.rid}-{MD}-B-20260803-target-1", "session": DAY1,
                         "ts": f"{DAY1}T19:50:00Z"})
    a.ticks(a.open2, 1, 12)
    b = a.eng.ledger.book(a.rid)
    assert b.sleeves[(MD, "B")].qty == 20.0  # the split is the ledger's, as of the ex-date
    (sp,) = _splits(a)
    assert sp["ref"] == split_key("B", DAY2, 2.0)
    kinds = {d.kind for d in a.eng.recon.check("test").diffs if d.symbol == "B"}
    assert kinds == {SPLIT_UNAPPLIED}  # the paper venue's known gap, not an unexplained count
    a.ticks(a.open2, 12, 30)
    assert len(_splits(a)) == 1  # booked once


def test_shares_bought_on_the_ex_date_never_get_the_split(tmp_path, monkeypatch):
    """Point-in-time: the SPLIT row of DAY2 must not double shares bought in DAY2's session."""
    a = Held(tmp_path, monkeypatch, Feed(SPLIT))
    pb = _late_fill(a)
    a.eng._book("fill", {"run_id": a.rid, "strategy": MD, "symbol": "B", "side": "buy", "qty": 10.0, "px": pb,
                         "fees": 0.0, "coid": f"kb{a.rid}-{MD}-B-20260804-target-1", "session": DAY2,
                         "ts": f"{DAY2}T14:31:00Z"})
    a.ticks(a.open2, 1, 30)
    assert a.eng.ledger.book(a.rid).sleeves[(MD, "B")].qty == 10.0
    assert not _splits(a)
    said = [e for e in _events(a, "corporate_action_not_adopted") if e["payload"].get("symbol") == "B"]
    assert len(said) == 1 and "on or after the ex-date" in said[0]["payload"]["why"]


def _sold_then_credited(a, credit, held=10.0):
    """B held `held` over DAY2's ex-date, the split never booked (no SPLIT row reached the engine), B sold in DAY2;
    then support credits `credit` shares of B."""
    a.ticks(a.open1, 0, 30)
    pb = float(a.eng.market.last_close("B"))
    pa = float(a.eng.market.last_close("A"))
    a.broker.pos["A"] = {"qty": 40.0, "avg_entry_price": pa}
    a.broker.pos["B"] = {"qty": held, "avg_entry_price": pb}
    for sym, q, px in (("A", 40.0, pa), ("B", held, pb)):
        a.eng._book("fill", {"run_id": a.rid, "strategy": MD, "symbol": sym, "side": "buy", "qty": q, "px": px,
                             "fees": 0.0, "coid": f"kb{a.rid}-{MD}-{sym}-20260803-target-1", "session": DAY1})
    a.ticks(a.open1, 30, 390)
    a.after_close(a.open1)
    a.ticks(a.open2, 0, 2)
    a.broker.pos.pop("B")
    a.eng._book("fill", {"run_id": a.rid, "strategy": MD, "symbol": "B", "side": "sell", "qty": held, "px": pb / 2,
                         "fees": 0.0, "coid": f"kb{a.rid}-{MD}-B-20260804-sell-1", "session": DAY2})
    a.ticks(a.open2, 2, 10)
    assert a.eng.recon.check("test").diffs == []
    a.broker.pos["B"] = {"qty": credit, "avg_entry_price": pb / 2}  # support's correction
    a.ticks(a.open2, 10, 30)


def test_support_s_credit_on_a_sold_position_is_adopted_as_the_split_and_sold(tmp_path, monkeypatch):
    a = Held(tmp_path, monkeypatch, Feed(SPLIT))
    _sold_then_credited(a, 10.0)
    b = a.eng.ledger.book(a.rid)
    s = b.sleeves[(MD, "B")]
    assert s.qty == 10.0 and s.cost == 0.0 and s.origin == "split_credit:B"
    assert split_key("B", DAY2, 2.0) in b.booked  # #1158: the split's key, so no SPLIT row books it again
    assert a.eng.recon.check("test").diffs == []
    said = [e for e in _events(a, "split_booked") if e["payload"].get("symbol") == "B"]
    assert len(said) == 1 and said[0]["payload"]["credited"] == 10.0
    assert not [e for e in _events(a, "corporate_action_not_adopted") if e["payload"].get("symbol") == "B"]
    a.ticks(a.open2, 30, SEND + 2)
    sells = [o for o in a.md_orders() if o["symbol"] == "B" and o["side"] == "sell"]
    assert len(sells) == 1 and float(sells[0]["qty"]) == 10.0  # sold at the closing auction
    a.ticks(a.open2, SEND + 2, 390)
    assert len(_events(a, "split_booked")) == 1


def test_a_credit_that_is_not_the_split_s_new_shares_is_not_adopted(tmp_path, monkeypatch):
    a = Held(tmp_path, monkeypatch, Feed(SPLIT))
    _sold_then_credited(a, 7.0)
    b = a.eng.ledger.book(a.rid)
    assert (MD, "B") not in b.sleeves
    assert split_key("B", DAY2, 2.0) not in b.booked
    said = [e for e in _events(a, "corporate_action_not_adopted") if e["payload"].get("symbol") == "B"]
    assert len(said) == 1 and "7" in said[0]["payload"]["why"]


def test_a_credit_after_the_book_went_flat_is_adopted_at_the_session_start(tmp_path, monkeypatch):
    """The run held only B (bought before DAY1, the ex-date), sold it in DAY1's session; support's credit comes in
    the evening. The run holds nothing at DAY2's start, and the credit is still adopted then."""
    early = {"forward_splits": [{"id": "f0", "symbol": "B", "cusip": "c", "new_rate": 2, "old_rate": 1,
                                 "process_date": DAY1, "ex_date": DAY1}]}
    a = Held(tmp_path, monkeypatch, Feed(early))
    a.ticks(a.open1, 0, 30)
    pb = float(a.eng.market.last_close("B"))
    a.eng._book("fill", {"run_id": a.rid, "strategy": MD, "symbol": "B", "side": "buy", "qty": 10.0, "px": pb,
                         "fees": 0.0, "coid": f"kb{a.rid}-{MD}-B-20260731-target-1", "session": "2026-07-31"})
    a.eng._book("fill", {"run_id": a.rid, "strategy": MD, "symbol": "B", "side": "sell", "qty": 10.0, "px": pb,
                         "fees": 0.0, "coid": f"kb{a.rid}-{MD}-B-20260803-sell-1", "session": DAY1})
    a.ticks(a.open1, 30, 390)
    a.after_close(a.open1)
    assert not a.eng.ledger.book(a.rid).sleeves
    a.broker.pos["B"] = {"qty": 10.0, "avg_entry_price": pb}  # support's correction, in the evening
    a.ticks(a.open2, 0, 3)
    s = a.eng.ledger.book(a.rid).sleeves[(MD, "B")]
    assert s.qty == 10.0 and s.origin == "split_credit:B"
    assert len([e for e in _events(a, "split_booked") if e["payload"].get("symbol") == "B"]) == 1


def test_r17_qa_2_a_credit_of_a_ratio_alpaca_rounded_is_adopted_too(tmp_path, monkeypatch):
    """8 for 7 sent as 1.142857: 14 shares become 16, the credit is 2 and not the 1 that 15.999998 gives."""
    rounded = {"forward_splits": [{**SPLIT["forward_splits"][0], "new_rate": 1.142857}]}
    a = Held(tmp_path, monkeypatch, Feed(rounded))
    _sold_then_credited(a, 2.0, held=14.0)
    assert a.eng.ledger.book(a.rid).sleeves[(MD, "B")].qty == 2.0
    assert a.eng.recon.check("test").diffs == []
