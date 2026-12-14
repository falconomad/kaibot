"""#1394 and #1395 (found by the #1215 dividend venue in the DST world). Written before the fixes.

#1394: one read of the account activities that lists the same DIV row twice (one activity id) matched the first copy
to its ex-date accrual (`div_paid`) and booked the second copy as a new dividend: the ledger held it twice.

#1395: the ex-date accrual took every share the book held when it ran, also shares bought in the ex-date session
itself (the late corporate-actions re-run for a fresh holding, a restart in the session). Those shares are not
entitled (the dividend belongs to the shares held over the last close): the venue never pays it and the accrual
stayed open as a receivable, the ledger's cash too high for good."""

from __future__ import annotations

import pytest
from test_engine import synth_frames
from test_ledger_engine import D2, build, calm, carried, offer, rows, session

from kaibot.engine.dividends import ExDividend, receivable


def _ex_today(eng, per_share=0.5, pay="2026-08-20"):
    eng.ex_dividends = lambda day, syms: [ExDividend("A", str(day), per_share, pay)] if "A" in syms else []


# ---------------------------------------------------------------- the book: one rule held over, one bought today
HELD = 10.0


def _bought_today(tmp_path, held_over=True):
    """A fresh run on D2 (A's ex-date): the dip rule buys A at 10:26; with `held_over`, a second rule's 10 shares of
    A were filled on D1 (journalled as the engine books a fill: held over D1's close). Stopped at minute 100."""
    eng, broker, clock, store = build(tmp_path, calm(synth_frames()), D2)
    offer(eng, D2)
    session(eng, broker, clock, D2, until=100, after_close=False)
    b = eng.ledger.book(eng._rid())
    assert [s.strategy for s in b.holders("A")] == ["dip_reversal"], "the run bought A in the session"
    if held_over:
        eng._book("fill", {"run_id": b.run_id, "strategy": "toy_rule", "symbol": "A", "side": "buy", "qty": HELD,
                           "px": 10.0, "fees": 0.0, "coid": "toy-d1", "ts": "2026-08-03T19:00:00+00:00",
                           "session": "2026-08-03"})
    return eng, broker, clock, store, b


def _div_row(net, aid="20260820::1", sym="A"):
    return {"activity_type": "DIV", "id": aid, "date": "2026-08-20", "net_amount": str(net), "symbol": sym,
            "qty": "1"}


# ---------------------------------------------------------------- #1394
def _accrued(tmp_path):
    eng, broker, clock, store, b = _bought_today(tmp_path)
    _ex_today(eng)
    eng._corporate_actions(clock().date())
    (acc,) = [x for *_, x in eng.journal.entries(kinds=("div_accrual",))]
    return eng, broker, clock, store, b, acc


def test_a_div_row_listed_twice_in_one_read_is_booked_once(tmp_path):
    eng, broker, clock, store, b, acc = _accrued(tmp_path)
    assert b.holders("A"), "still held at the payment (else a second booking finds no holder)"
    cash0, div0 = b.cash, b.dividends_total
    broker.non_trade += [_div_row(acc["amount"]), _div_row(acc["amount"])]  # the same row, twice in one read
    eng._corporate_actions(clock().date())
    eng._corporate_actions(clock().date())  # and the next read lists it twice again
    paid = [x for *_, x in eng.journal.entries(kinds=("div_paid",))]
    assert len(paid) == 1 and paid[0]["ref"] == acc["ref"]
    assert not [x for *_, x in eng.journal.entries(kinds=("dividend",)) if str(x.get("ref")).startswith("alpaca:")]
    assert b.cash == pytest.approx(cash0) and b.dividends_total == pytest.approx(div0)
    assert receivable(eng.journal.entries(kinds=("div_accrual", "div_paid"))) == 0.0


def test_the_match_drops_a_repeated_row_in_the_same_read(tmp_path):
    """The unit: one read, one accrual, the row twice: one `div_paid`, nothing passed on to be booked."""
    eng, broker, clock, store, b, acc = _accrued(tmp_path)
    out = eng._match_dividend_payments([_div_row(acc["amount"]), _div_row(acc["amount"])])
    assert out == []
    assert len(eng.journal.entries(kinds=("div_paid",))) == 1


def test_an_unmatched_div_row_listed_twice_is_passed_on_once(tmp_path):
    """A payment without an accrual is booked when paid; listed twice in one read it is passed on once."""
    eng, broker, clock, store, b, acc = _accrued(tmp_path)
    other = _div_row(3.0, aid="20260821::9", sym="Z")
    assert eng._match_dividend_payments([other, other]) == [other]


# ---------------------------------------------------------------- #1395
def test_shares_bought_in_the_ex_date_session_accrue_nothing(tmp_path):
    """The run bought A at 10:26 on D2, A's ex-date; the corporate-actions step runs again in the session (the late
    re-run for the fresh holding, or a restart): no accrual, no dividend, no receivable."""
    eng, broker, clock, store, b = _bought_today(tmp_path, held_over=False)
    cash0 = b.cash
    _ex_today(eng)
    eng._corporate_actions(clock().date())
    eng._corporate_actions(clock().date())
    assert not eng.journal.entries(kinds=("div_accrual",))
    assert not eng.journal.entries(kinds=("dividend",))
    assert b.dividends_total == 0.0 and b.cash == pytest.approx(cash0)
    assert not any(e["type"] == "dividend_booked" for e in rows(store, "event"))


def test_only_the_shares_held_over_the_close_accrue_when_a_rule_bought_in_the_ex_date_session(tmp_path):
    """toy_rule held 10 shares over D1's close; the dip rule bought A on D2 (the ex-date): the accrual is the
    per-share amount on the 10 held-over shares, all to toy_rule, and a fold of the journal books the same."""
    eng, broker, clock, store, b = _bought_today(tmp_path)
    _ex_today(eng)
    div0 = b.dividends_total
    eng._corporate_actions(clock().date())
    (acc,) = [x for *_, x in eng.journal.entries(kinds=("div_accrual",))]
    assert acc["amount"] == pytest.approx(0.5 * HELD)
    assert b.dividends_total - div0 == pytest.approx(0.5 * HELD)
    assert b.dividends_by.get("toy_rule") == pytest.approx(0.5 * HELD) and not b.dividends_by.get("dip_reversal")
    from kaibot.engine.ledger import Ledger

    led = Ledger()
    for _, _, kind, body in eng.journal.entries():
        led.apply(kind, body)
    again = led.book(eng._rid())
    assert again.dividends_by.get("toy_rule") == pytest.approx(0.5 * HELD)
    assert not again.dividends_by.get("dip_reversal")
    assert again.cash == pytest.approx(b.cash)


def test_a_book_held_over_the_close_accrues_as_before(tmp_path):
    """No trade in the ex-date session: the accrual and its journal entry are exactly as before (per share)."""
    eng, broker, clock, store = carried(tmp_path)
    held = float(rows(store, "trade")[0]["qty"])
    _ex_today(eng)
    offer(eng, D2, at=())
    session(eng, broker, clock, D2)
    (acc,) = [x for *_, x in eng.journal.entries(kinds=("div_accrual",))]
    assert acc["amount"] == pytest.approx(0.5 * held)
    (d,) = [x for *_, x in eng.journal.entries(kinds=("dividend",))]
    assert d.get("per_share") == 0.5 and "by" not in d
