"""The 10,000-seed run on main 6a053e9 (dst.yml run 49248654489): two seeds where the ledger and the venue disagree,
both under #1179's `paper_split_unapplied` (Alpaca's paper venue keeps the pre-split count until support corrects
it).

1. Seed 2797239635 (over-buy): the session start's corporate-actions read failed on D's ex-date (positions
   unreadable), and nothing read it again: on the paper venue a split leaves the share count unchanged, so no
   difference showed and the late retry never ran. The guard the read's failure relied on (decision 15: "the
   share-count check stops entries on any difference") sees nothing there. The carry-over then bought the plan's
   pre-split shares (15 - 3 = 12) on the ex-date, and the split could no longer be booked (#1181: shares bought on the
   ex-date). Now a buy that adds to a stock the run holds waits while the session's read has failed (or names a split
   it could not book), and the late retry reads again until it succeeds.
2. Seed 2797244405: a buy's fill and the watchdog's sale were both booked after the session start's read, so the
   book was flat at every later check; `_late_actions` skipped a flat book, and support's split credit at the venue
   was never adopted (a difference for the rest of the run, every buy stopped). The late retry now looks for a
   credit on a flat book too."""

from __future__ import annotations

from test_corporate_actions_engine import SPLIT, Feed, Held
from test_failsafe_drills import DAY1, DAY2, MD

from kaibot.engine.ledger import split_key
from kaibot.engine.reconcile import SPLIT_UNAPPLIED


def _split_row(a):
    # the paper venue: Alpaca posts the SPLIT row and the record, the position keeps its old count (#1179)
    a.broker.non_trade.append({"activity_type": "SPLIT", "id": "ssp1", "date": DAY2, "symbol": "B", "qty": "0"})


def _fail_reads(a, until: list[bool]):
    """The session's read of the venue's corporate activities raises while until[0] is True."""
    real = a.eng._corporate_activities

    def read(today):
        if until[0]:
            raise RuntimeError("activities unreadable")
        return real(today)

    a.eng._corporate_activities = read


def test_no_add_to_a_held_stock_while_the_session_s_corporate_actions_are_unread(tmp_path, monkeypatch):
    a = Held(tmp_path, monkeypatch, Feed(SPLIT))
    a.hold()
    _split_row(a)
    _fail_reads(a, [True])
    a.ticks(a.open2, 0, 30)
    acc = a.eng.daily.account
    assert a.eng.ledger.book(a.rid).sleeves[(MD, "B")].qty == 40.0  # the split could not be read
    assert a.eng.recon.check("test").diffs == []  # the paper venue shows no difference: the share check is blind
    why = acc.allows("B", "buy", "carry", 5.0)
    assert why is not None and "corporate actions" in why
    assert acc.allows("B", "sell", "target", 5.0) is None  # sales never wait for it
    assert acc.allows("A", "buy", "target", 5.0) is None  # a stock the run does not hold has no split to miss


def test_a_failed_read_is_read_again_and_the_split_booked_before_any_buy(tmp_path, monkeypatch):
    a = Held(tmp_path, monkeypatch, Feed(SPLIT))
    a.hold()
    _split_row(a)
    failing = [True]
    _fail_reads(a, failing)
    a.ticks(a.open2, 0, 3)
    assert a.eng.ledger.book(a.rid).sleeves[(MD, "B")].qty == 40.0
    failing[0] = False  # the venue answers again; the paper venue still shows the pre-split 40
    a.ticks(a.open2, 3, 20)
    b = a.eng.ledger.book(a.rid)
    assert b.sleeves[(MD, "B")].qty == 80.0  # booked by the late retry, as of the ex-date
    assert split_key("B", DAY2, 2.0) in b.booked
    kinds = {d.kind for d in a.eng.recon.check("test").diffs if d.symbol == "B"}
    assert kinds == {SPLIT_UNAPPLIED}  # buys in B now stop on the paper venue's known gap
    assert a.eng.daily.account.allows("B", "buy", "carry", 5.0) is not None


def test_a_successful_read_lets_the_buys_go_again(tmp_path, monkeypatch):
    """No split anywhere: a read that failed and then works leaves nothing blocked."""
    a = Held(tmp_path, monkeypatch, Feed({}))
    a.hold()
    failing = [True]
    _fail_reads(a, failing)
    a.ticks(a.open2, 0, 3)
    assert a.eng.daily.account.allows("B", "buy", "carry", 5.0) is not None
    failing[0] = False
    a.ticks(a.open2, 3, 20)
    assert a.eng.daily.account.allows("B", "buy", "carry", 5.0) is None


def test_a_split_credit_is_adopted_when_late_fills_leave_the_book_flat(tmp_path, monkeypatch):
    """Seed 2797244405: B bought in DAY1 (its fill late), split on DAY2, the paper venue kept 10; a fail-safe sold
    the 10 in DAY2 and support then credited the 10 new shares. Both fills are booked after DAY2's session start,
    so the book is flat at every later check: the credit is still adopted in the session."""
    a = Held(tmp_path, monkeypatch, Feed(SPLIT))
    a.ticks(a.open1, 0, 30)
    pb = float(a.eng.market.last_close("B"))
    a.broker.pos["B"] = {"qty": 10.0, "avg_entry_price": pb}  # filled at the venue; its fill is late
    a.ticks(a.open1, 30, 390)
    a.after_close(a.open1)
    _split_row(a)
    a.ticks(a.open2, 0, 2)  # the session start: the run holds nothing and has no trade of B yet
    assert not a.eng.ledger.book(a.rid).sleeves
    a.broker.pos["B"] = {"qty": 10.0, "avg_entry_price": pb / 2}  # sold by a fail-safe, then support's credit
    a.eng._book("fill", {"run_id": a.rid, "strategy": MD, "symbol": "B", "side": "buy", "qty": 10.0, "px": pb,
                         "fees": 0.0, "coid": f"kb{a.rid}-{MD}-B-20260803-target-1", "session": DAY1,
                         "ts": f"{DAY1}T19:50:00Z"})
    a.eng._book("fill", {"run_id": a.rid, "strategy": MD, "symbol": "B", "side": "sell", "qty": 10.0, "px": pb / 2,
                         "fees": 0.0, "coid": f"kb{a.rid}-{MD}-B-20260804-sell-1", "session": DAY2,
                         "ts": f"{DAY2}T13:31:00Z"})
    assert not a.eng.ledger.book(a.rid).sleeves
    a.ticks(a.open2, 2, 20)
    s = a.eng.ledger.book(a.rid).sleeves[(MD, "B")]
    assert s.qty == 10.0 and s.origin == "split_credit:B"
    assert a.eng.recon.check("test").diffs == []
