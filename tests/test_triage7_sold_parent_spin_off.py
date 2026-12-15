"""#1487 (DST seed 2797259890, christmas_no_calendar, book loop, liveness; triage 7): a spin-off whose parent was
sold before the engine could adopt it. The run held D over the ex-date; the engine slept through that session, the
venue's positions read was down at the next session start (the corporate-actions read failed), and the parent was
sold that session. Nothing adopted the new shares afterwards: `_adopt_actions` wanted the parent held now, the flat
book's retry looked only for split credits (and only after a session read that succeeded), and the fail-safe path
(`_adopt_sold_spin_off`) only books a fail-safe's sale of the new shares. The venue kept 7 DW, the ledger none:
every buy blocked by the share check until the owner stepped in.

Now the new shares are adopted from the venue's positions and Alpaca's record, never guessed: the record names the
parent as a stock the run held over the ex-date (its fills before that session) and the venue's count matches the
record's ratio (whole shares, +-1). They are booked to the parent's sleeves at no cost (the parent's sale realised
its whole cost) with the spin-off origin, so the daily path sells them at the next closing auction. A parent sold
before the ex-date, or a count that does not match, adopts nothing (fail closed, said once)."""

from __future__ import annotations

from test_corporate_actions_engine import SPIN, Feed, Held, _kinds
from test_failsafe_drills import DAY2, MD, QTY

from kaibot.broker.protocol import BrokerError


def _down(a, monkeypatch):
    """The venue's positions read fails until `up()` is called (the kept `endpoint_down positions` of the seed)."""
    real = a.broker.positions
    state = {"down": True}

    def positions():
        if state["down"]:
            raise BrokerError(503, "faulty: service unavailable (this endpoint only)")
        return real()

    monkeypatch.setattr(a.broker, "positions", positions)
    return lambda: state.update(down=False)


def _sell_parent(a, session=DAY2, qty=QTY):
    """The run sells its B (the late send of the seed): booked from its fill, gone at the venue, cash paid."""
    px = a.b_px
    a.eng._book("fill", {"run_id": a.rid, "strategy": MD, "symbol": "B", "side": "sell", "qty": float(qty),
                         "px": px, "fees": 0.0, "coid": f"kb{a.rid}-{MD}-B-20260804-sell-1", "session": session})
    left = float(a.broker.pos["B"]["qty"]) - qty
    if left > 1e-9:
        a.broker.pos["B"]["qty"] = left
    else:
        a.broker.pos.pop("B")
    if a.broker.cash is not None:
        a.broker.cash += qty * px


def _fails_closed(a):
    """Nothing adopted: the reconciliation reports the venue's BN and the account guard blocks entries."""
    assert ("quantity", "BN") in {(d.kind, d.symbol) for d in a.eng.recon.check("test").diffs}
    a.eng.check_account()
    assert not a.eng.account_clean


def _spun_unread_sold(tmp_path, monkeypatch, *, ratio=0.5, feed=SPIN):
    a = Held(tmp_path, monkeypatch, Feed(feed))
    a.hold()
    a.broker.spin_off("B", "BN", ratio=ratio, basis_share=0.25, day=DAY2)  # Alpaca, before DAY2's open
    up = _down(a, monkeypatch)
    a.ticks(a.open2, 0, 30, catch=True)  # the session start's corporate-actions read fails: nothing adopted
    assert (MD, "BN") not in a.eng.ledger.book(a.rid).sleeves
    _sell_parent(a)
    return a, up


def test_1487_a_spin_off_of_a_parent_sold_before_the_adoption_is_adopted_on_a_flat_book(tmp_path, monkeypatch):
    a, up = _spun_unread_sold(tmp_path, monkeypatch)
    a.ticks(a.open2, 30, 40, catch=True)
    b = a.eng.ledger.book(a.rid)
    assert (MD, "BN") not in b.sleeves  # positions still unreadable: nothing is guessed
    up()
    a.ticks(a.open2, 40, 60)
    b = a.eng.ledger.book(a.rid)
    n = b.sleeves[(MD, "BN")]
    assert n.qty == 20 and abs(n.cost) < 1e-9 and n.origin == "spin_off:B"
    assert (MD, "B") not in b.sleeves or b.sleeves[(MD, "B")].qty < 1e-9
    assert a.eng.account_clean and a.eng.recon.check("test").diffs == []
    (sp,) = [x for *_, x in a.eng.journal.entries(kinds=("spinoff",))]
    assert sp["new_symbol"] == "BN" and sp["ref"] == "alpaca-ca:s1" and sp["sleeves"] == {MD: float(QTY)}
    assert "spin_off_adopted" in _kinds(a)
    a.ticks(a.open2, 60, 120)
    assert len(list(a.eng.journal.entries(kinds=("spinoff",)))) == 1  # booked once


def test_1487_the_adopted_shares_are_sold_at_the_next_closing_auction(tmp_path, monkeypatch):
    from test_live_daily_engine import SEND

    a, up = _spun_unread_sold(tmp_path, monkeypatch)
    up()
    a.ticks(a.open2, 30, SEND + 2)
    sells = [o for o in a.md_orders() if o["symbol"] == "BN" and o["side"] == "sell"]
    assert len(sells) == 1 and float(sells[0]["qty"]) == 20


def test_1487_a_spin_off_of_a_sold_parent_is_adopted_while_another_stock_is_held(tmp_path, monkeypatch):
    a = Held(tmp_path, monkeypatch, Feed(SPIN))
    a.hold()
    px = float(a.eng.market.last_close("XLK"))
    a.broker.pos["XLK"] = {"qty": 5, "avg_entry_price": px}
    a.eng._book("fill", {"run_id": a.rid, "strategy": MD, "symbol": "XLK", "side": "buy", "qty": 5.0, "px": px,
                         "fees": 0.0, "coid": f"kb{a.rid}-{MD}-XLK-20260803-target-1", "session": "2026-08-03"})
    a.broker.spin_off("B", "BN", ratio=0.5, basis_share=0.25, day=DAY2)
    up = _down(a, monkeypatch)
    a.ticks(a.open2, 0, 30, catch=True)
    _sell_parent(a)
    up()
    a.ticks(a.open2, 30, 60)
    b = a.eng.ledger.book(a.rid)
    assert b.sleeves[(MD, "BN")].qty == 20 and b.sleeves[(MD, "XLK")].qty == 5
    assert a.eng.account_clean and a.eng.recon.check("test").diffs == []


def test_1487_a_parent_sold_before_the_ex_date_adopts_nothing(tmp_path, monkeypatch):
    a = Held(tmp_path, monkeypatch, Feed(SPIN))
    a.hold()
    a.broker.spin_off("B", "BN", ratio=0.5, basis_share=0.25, day=DAY2)
    up = _down(a, monkeypatch)
    a.ticks(a.open2, 0, 30, catch=True)
    _sell_parent(a, session="2026-08-03")  # booked as a sale of the session before the ex-date
    up()
    a.ticks(a.open2, 30, 60)
    assert (MD, "BN") not in a.eng.ledger.book(a.rid).sleeves
    assert not list(a.eng.journal.entries(kinds=("spinoff",)))
    _fails_closed(a)  # the venue's BN stays a difference: entries blocked


def test_1487_a_count_that_does_not_match_the_record_adopts_nothing(tmp_path, monkeypatch):
    a, up = _spun_unread_sold(tmp_path, monkeypatch, ratio=1.0)  # the record says 1 per 2, the venue credits 40
    up()
    a.ticks(a.open2, 30, 60)
    assert (MD, "BN") not in a.eng.ledger.book(a.rid).sleeves
    assert not list(a.eng.journal.entries(kinds=("spinoff",)))
    evs = [e for e in a.store.tables["event"] if e["type"] == "corporate_action_not_adopted"]
    assert len(evs) == 1 and "BN" in str(evs[0])
    _fails_closed(a)


def test_1487_without_a_sourced_record_nothing_is_adopted(tmp_path, monkeypatch):
    a, up = _spun_unread_sold(tmp_path, monkeypatch, feed={})
    up()
    a.ticks(a.open2, 30, 60)
    assert (MD, "BN") not in a.eng.ledger.book(a.rid).sleeves
    _fails_closed(a)
