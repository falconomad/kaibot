"""#1510 (nightly soak 18-21 Dec, seeds 760524406, 934843238): a ticker change of a held stock that no read adopted
while the new shares were at the venue, whose new shares a fail-safe then sold. The ledger kept the old ticker
against a flat venue and the sale stayed a fill on an unknown order (every buy blocked). Now the change is adopted
from the fail-safe's sale and Alpaca's record (`CorporateActions._adopt_sold_ticker_change`), checked against the
shares held over the ex-date, and the sale is booked to the new ticker. Here a rename (the DST file
tests/dst/test_1510_late_fill_ticker_change.py has the merger, with the venue keeping its new shares)."""

from __future__ import annotations

from test_corporate_actions_engine import RENAME, Feed, Held
from test_failsafe_drills import DAY2, MD, QTY

from kaibot.broker.protocol import OrderRequest


def _sold_by_the_failsafe(tmp_path, monkeypatch, sold: int = QTY):
    feed = Feed({})  # Alpaca's record does not name the rename yet: nothing is adopted at the open
    a = Held(tmp_path, monkeypatch, feed)
    a.hold()
    a.broker.cash = 10_000.0 - QTY * a.b_px  # a cash book, so the reconciliation compares cash too
    a.broker.symbol_change("B", "B2", day=DAY2)  # Alpaca, before DAY2's open
    a.broker.bars.frames["B2"] = a.broker.bars.frames["B"]  # the venue trades the company as B2
    a.ticks(a.open2, 0, 3)
    assert (MD, "B2") not in a.eng.ledger.book(a.rid).sleeves
    a.broker.submit(OrderRequest("B2", "sell", sold, "market", "day", "kbdm-intraday-B2-20260804-x.g0"))
    a.ticks(a.open2, 3, 6)
    return a, feed


def test_a_rename_whose_new_shares_a_failsafe_sold_is_adopted_and_the_sale_booked(tmp_path, monkeypatch):
    a, feed = _sold_by_the_failsafe(tmp_path, monkeypatch)
    feed.block = RENAME  # the record names the rename now
    a.ticks(a.open2, 6, 30)
    b = a.eng.ledger.book(a.rid)
    assert not b.holders("B") and not b.holders("B2")
    (sc,) = [x for *_, x in a.eng.journal.entries(kinds=("symbol_change",))]
    assert sc["symbol"] == "B" and sc["new_symbol"] == "B2"
    sold = [x for *_, x in a.eng.journal.entries(kinds=("fill",)) if x["symbol"] == "B2"]
    assert len(sold) == 1 and sold[0]["side"] == "sell" and sold[0]["qty"] == QTY
    a.eng._startup_reconcile("recheck")
    assert a.eng.recon.last.diffs == [], a.eng.recon.last.diffs


def test_a_sale_that_does_not_match_the_ledgers_shares_adopts_nothing(tmp_path, monkeypatch):
    """The fail-safe sold 30 of B2 and the ledger holds 40 of B: the counts disagree, nothing is adopted or booked."""
    a, feed = _sold_by_the_failsafe(tmp_path, monkeypatch, sold=QTY - 10)
    feed.block = RENAME
    a.ticks(a.open2, 6, 30)
    assert not list(a.eng.journal.entries(kinds=("symbol_change",)))
    assert not [x for *_, x in a.eng.journal.entries(kinds=("fill",)) if x["symbol"] == "B2"]
    assert any(e["type"] == "corporate_action_not_adopted" for e in a.store.tables["event"])
