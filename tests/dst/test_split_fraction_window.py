"""10,000-seed run of 14 Dec 2026 (run 49280849688, main 90737204), the split and order-path shapes:

- 2797258628 (thanksgiving, liveness) and 2797258759 (thanksgiving_no_calendar): the after-close read of the late
  corporate actions (#822, `_late_actions_closed`; since #1445 also the retry of an unread session) ran
  `_sell_split_fractions`, which sent its fractional market sale with the market closed (16:45, and 13:00 after the
  half day: the resend of an attempt called lost). A split's fraction is sold only while the session is open; the
  next open sells it.
- 2797251351 (march_gap): the fraction sale was killed before its submit and called lost at 09:33; nothing sold it
  again that session, so the sleeve kept 22.5 shares and the due full sale was refused all window ("whole shares
  only"): invariant 12a. The open-market late retry now sells a fraction the venue still keeps (at most every
  `LATE_RETRY_MIN`; the attempt called lost is sent again under its own client id, an open one is reused).
- 2797257242 (summer): a buy called lost, then found at the venue part filled (27 of 37) and expired: the manager
  adopted the venue's final state `expired` and booked the fill. The checker allowed lost -> accepted / filled /
  partially_filled only; now lost -> expired or canceled too, but only when adopted AND the venue's own record of
  that client id says exactly that state (a lost order left as it is still fails)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import world

from kaibot.engine.corporate import CorporateActions
from kaibot.engine.ledger import Action, Ledger

D = date(2026, 3, 10)
T0 = datetime(2026, 3, 10, 13, 35, tzinfo=UTC)


class Store:
    def __init__(self):
        self.events = []

    def event(self, kind, body, rid=None):
        self.events.append((kind, body))


class OM:
    def __init__(self):
        self.sent = []

    def next_coid(self, run, strategy, symbol, session, purpose, side=None):
        return f"kb{run}-{strategy}-{symbol}-{session}-{purpose}-1"

    def submit(self, req, **kw):
        self.sent.append((req, kw))

    def working(self, symbol=None, strategy=None, purposes=()):  # #1203: an open fraction sale is reused
        return [r for r, _ in self.sent if r.symbol == symbol] if self.reuse else []

    reuse = False


class Day:
    def __init__(self, finalized=False):
        self.day, self.finalized = D, finalized
        # #1203: the regular session of D (EDT since 8 Mar): 09:30-16:00 ET
        self.open_utc, self.n_min = datetime(2026, 3, 10, 13, 30, tzinfo=UTC), 390


class Eng(CorporateActions):
    def __init__(self, finalized=False):
        self.store, self.om, self.day, self.t = Store(), OM(), Day(finalized), T0

    def _rid(self):
        return 1

    def _md_om(self, rid):
        return self.om

    def now(self):
        return self.t


def fold(*extra, qty=15):
    led = Ledger()
    led.apply("run", {"run_id": 1, "amount": 10000.0})
    led.apply("fill", {"run_id": 1, "strategy": "s", "symbol": "B", "side": "buy", "qty": qty, "px": 30.0,
                       "fees": 0.0})
    for kind, body in extra:
        led.apply(kind, body)
    return led.book(1)


def kept_book():
    """One sleeve of B: 15 shares, a 3-for-2 split whose fraction the venue kept (22.5 in the sleeve)."""
    return fold(Action("B", "2026-03-10", "split", ratio=1.5, ref="split:B:2026-03-10:1.5", row_ref="alpaca:r1",
                       whole=True, kept=True, price=20.0).entry(1))


def test_the_fraction_is_not_sold_once_the_session_is_closed():
    b = kept_book()
    assert abs(b.qty_by_symbol()["B"] - 22.5) < 1e-9
    e = Eng(finalized=True)
    e._sell_split_fractions(b, D, {"B": {"qty": "22.5"}})
    assert e.om.sent == [], "a market sale sent with the market closed (seeds 2797258628, 2797258759)"
    e = Eng(finalized=False)
    e._sell_split_fractions(b, D, {"B": {"qty": "22.5"}})
    assert [(r.symbol, r.side, r.qty) for r, _ in e.om.sent] == [("B", "sell", 0.5)]


def test_the_open_session_sells_a_kept_fraction_again_at_most_every_late_retry():
    b = kept_book()
    e = Eng()
    e._retry_split_fractions(b, {"B": {"qty": "22.5"}})
    assert len(e.om.sent) == 1, "the fraction the venue still keeps is sold again (seed 2797251351)"
    e.t = T0 + timedelta(minutes=1)
    e._retry_split_fractions(b, {"B": {"qty": "22.5"}})
    assert len(e.om.sent) == 1, "not every minute"
    e.t = T0 + timedelta(minutes=CorporateActions.LATE_RETRY_MIN)
    e._retry_split_fractions(b, {"B": {"qty": "22.5"}})
    assert len(e.om.sent) == 2
    e.t += timedelta(minutes=CorporateActions.LATE_RETRY_MIN)
    e._retry_split_fractions(b, {"B": {"qty": "22"}})  # the venue's count is whole: nothing left to sell
    assert len(e.om.sent) == 2


def test_the_retry_sends_nothing_after_the_close():
    e = Eng(finalized=True)
    e._retry_split_fractions(kept_book(), {"B": {"qty": "22.5"}})
    assert e.om.sent == []


def test_the_retry_before_the_regular_session_sends_nothing():
    """#1203 with the 14 Dec retry: a session not yet finalized but not open (before 09:30 ET) sends nothing either."""
    e = Eng()
    e.t = datetime(2026, 3, 10, 13, 0, tzinfo=UTC)
    e._retry_split_fractions(kept_book(), {"B": {"qty": "22.5"}})
    assert e.om.sent == []


def test_the_retry_reuses_an_open_fraction_sale():
    """#1203 with the 14 Dec retry: an open `split_fraction` sale is reused, never a second one."""
    b = kept_book()
    e = Eng()
    e.om.reuse = True
    e._retry_split_fractions(b, {"B": {"qty": "22.5"}})
    e.t = T0 + timedelta(minutes=CorporateActions.LATE_RETRY_MIN)
    e._retry_split_fractions(b, {"B": {"qty": "22.5"}})
    assert len(e.om.sent) == 1


def test_the_retry_without_a_fraction_reads_nothing():
    e = Eng()
    e._retry_split_fractions(fold(), {"B": {"qty": "15"}})
    assert e.om.sent == [] and getattr(e, "_frac_at", None) is None


# ---------------------------------------------------------------- the checker's rule (seed 2797257242)
ADOPTED = "adopted: the venue filled order o1, called lost before"


def test_a_lost_order_adopted_in_the_venues_final_state_is_not_a_violation():
    assert not world.left_final_state("rejected", "expired", ADOPTED, lost=True, venue="expired")
    assert not world.left_final_state("rejected", "canceled", ADOPTED, lost=True, venue="canceled")
    assert not world.left_final_state("rejected", "filled", ADOPTED, lost=True, venue="filled")


def test_the_rule_keeps_its_teeth():
    # the venue's record says something else, or nothing: still a violation
    assert world.left_final_state("rejected", "expired", ADOPTED, lost=True, venue="filled")
    assert world.left_final_state("rejected", "expired", ADOPTED, lost=True, venue=None)
    # not adopted from the venue (the manager's own word): still a violation
    assert world.left_final_state("rejected", "expired", "day order ended", lost=True, venue="expired")
    # a venue refusal (not "lost") does not become expired
    assert world.left_final_state("rejected", "expired", ADOPTED, lost=False, venue="expired")
    # the other final states never move
    assert world.left_final_state("filled", "canceled", ADOPTED, lost=False, venue="canceled")
    assert world.left_final_state("expired", "filled", ADOPTED, lost=False, venue="filled")
    # as before: a resend of an attempt called lost, and a rejected order the venue took after all
    assert not world.left_final_state("rejected", "intent", "resent: called lost; sent again", lost=True, venue=None)
    assert world.left_final_state("rejected", "intent", "resent: called lost; sent again", lost=False, venue=None)
    assert not world.left_final_state("rejected", "partially_filled", "", lost=False, venue=None)
    assert not world.left_final_state("accepted", "filled", "", lost=False, venue=None)
