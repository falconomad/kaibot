"""Soak of 5 Dec 2026 (run 47512922743, seed 797469145; also at f672068 and 691fbc5): a spin-off the engine never
adopted (the ledger did not hold the parent at any check while the new shares were at the venue) and whose new
shares a fail-safe then sold. The sale stayed a fill on an unknown order (`foreign_fill`) and its proceeds a cash
difference, so the reconciliation blocked every buy for good. Now the spin-off is adopted from the fail-safe's sale
and Alpaca's record (the ratio checked against the parent's shares held over the ex-date) and the sale is booked."""

from __future__ import annotations

from test_corporate_actions_engine import SPIN, Feed, Held
from test_failsafe_drills import DAY2, MD, QTY

from kaibot.broker.protocol import OrderRequest


def _sold_by_the_failsafe(tmp_path, monkeypatch):
    feed = Feed({})  # Alpaca's record does not name the spin-off yet: nothing is adopted at the open
    a = Held(tmp_path, monkeypatch, feed)
    a.hold()
    a.broker.cash = 10_000.0 - QTY * a.b_px  # a cash book, so the reconciliation compares cash too
    a.broker.spin_off("B", "BN", ratio=0.5, basis_share=0.25, day=DAY2)  # Alpaca, before DAY2's open
    f = a.broker.bars.frames["B"]  # BN trades at half of B's prints (the venue fills its sale)
    a.broker.bars.frames["BN"] = f.assign(**{c: f[c] * 0.5 for c in ("o", "h", "l", "c", "vw") if c in f})
    a.ticks(a.open2, 0, 3)
    assert (MD, "BN") not in a.eng.ledger.book(a.rid).sleeves
    for sym, q in (("B", QTY), ("BN", 20)):  # a fail-safe closes both positions
        a.broker.submit(OrderRequest(sym, "sell", q, "market", "day", f"kbdm-intraday-{sym}-20260804-x.g0"))
    a.ticks(a.open2, 3, 6)
    return a, feed


def test_a_spin_off_whose_new_shares_a_failsafe_sold_is_adopted_and_the_sale_booked(tmp_path, monkeypatch):
    a, feed = _sold_by_the_failsafe(tmp_path, monkeypatch)
    feed.block = SPIN  # the record names the spin-off now
    a.ticks(a.open2, 6, 30)
    b = a.eng.ledger.book(a.rid)
    assert (MD, "B") not in b.sleeves or b.sleeves[(MD, "B")].qty == 0
    assert (MD, "BN") not in b.sleeves or b.sleeves[(MD, "BN")].qty == 0
    (sp,) = [x for *_, x in a.eng.journal.entries(kinds=("spinoff",))]
    assert sp["new_symbol"] == "BN" and sp["qty"] == 20 and sp["sleeves"] == {MD: QTY}
    sold = [x for *_, x in a.eng.journal.entries(kinds=("fill",)) if x["symbol"] == "BN"]
    assert len(sold) == 1 and sold[0]["side"] == "sell" and sold[0]["qty"] == 20
    a.eng._startup_reconcile("recheck")
    assert a.eng.recon.last.diffs == [], a.eng.recon.last.diffs


def test_the_sale_is_not_booked_when_the_record_s_ratio_does_not_match(tmp_path, monkeypatch):
    a, feed = _sold_by_the_failsafe(tmp_path, monkeypatch)
    feed.block = {"spin_offs": [{**SPIN["spin_offs"][0], "new_rate": 1, "source_rate": 1}]}  # 40 shares, not 20
    a.ticks(a.open2, 6, 30)
    assert not list(a.eng.journal.entries(kinds=("spinoff",)))
    assert not [x for *_, x in a.eng.journal.entries(kinds=("fill",)) if x["symbol"] == "BN"]
    assert any(e["type"] == "corporate_action_not_adopted" for e in a.store.tables["event"])
