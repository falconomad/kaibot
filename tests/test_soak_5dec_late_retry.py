"""Soak of 5 Dec 2026 (run 47512922743, seed 797469109; also at f672068 and 691fbc5): the late corporate-actions
retry (#266, #285) waited `LATE_RETRY_MIN` minutes from the last time it saw the same difference, counted in the
minute of the session. A difference last seen at the previous session's close (minute 385) held the retry for the
whole next session, since every minute there is below 390: a split credited to a buy whose fill came after the
session start was never booked, and the engine sold half of the shares it held."""

from __future__ import annotations

from test_corporate_actions_engine import SPLIT, Feed, Held
from test_failsafe_drills import DAY1, DAY2, MD, QTY


def test_a_difference_seen_at_yesterday_s_close_does_not_hold_today_s_late_retry(tmp_path, monkeypatch):
    """A is held. Ten shares of B are bought at DAY1's close, but their fill reaches the engine only after DAY2's
    session start (the seed's dropped fill), so the late retry sees the venue's B from minute 383 to the close.
    Before DAY2's open Alpaca splits B 2-for-1: the session start's corporate-actions step finds no B in the
    ledger and books nothing. Once the late fill is booked, the retry must book the split within minutes; before
    the fix it waited for minute 390 of DAY2 (yesterday's minute 385 plus 5) and the split was never booked."""
    a = Held(tmp_path, monkeypatch, Feed(SPLIT))
    a.ticks(a.open1, 0, 30)
    px = float(a.eng.market.last_close("A"))
    a.broker.pos["A"] = {"qty": QTY, "avg_entry_price": px}
    a.eng._book("fill", {"run_id": a.rid, "strategy": MD, "symbol": "A", "side": "buy", "qty": QTY, "px": px,
                         "fees": 0.0, "coid": f"kb{a.rid}-{MD}-A-20260803-target-1", "session": DAY1})
    a.ticks(a.open1, 30, 383)
    pb = float(a.eng.market.last_close("B"))
    a.broker.pos["B"] = {"qty": 10.0, "avg_entry_price": pb}  # filled at the venue; its fill is late
    a.ticks(a.open1, 383, 390)
    assert a.eng._late_seen is not None  # the retry saw the difference at the close
    a.after_close(a.open1)
    a.broker.pos["B"]["qty"] = 20.0  # Alpaca's 2-for-1 split before DAY2's open, with its SPLIT row
    a.broker.non_trade.append({"activity_type": "SPLIT", "id": "ssp1", "date": DAY2, "symbol": "B", "qty": "10"})
    a.ticks(a.open2, 0, 1)  # the session start: no B in the ledger, so no split booked
    assert not list(a.eng.journal.entries(kinds=("split",)))
    a.eng._book("fill", {"run_id": a.rid, "strategy": MD, "symbol": "B", "side": "buy", "qty": 10.0, "px": pb,
                         "fees": 0.0, "coid": f"kb{a.rid}-{MD}-B-20260803-target-1", "session": DAY1})
    a.ticks(a.open2, 1, 12)
    assert a.eng.ledger.book(a.rid).sleeves[(MD, "B")].qty == 20.0
    assert len([x for *_, x in a.eng.journal.entries(kinds=("split",))]) == 1
