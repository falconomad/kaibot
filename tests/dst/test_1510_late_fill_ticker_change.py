"""#1510 (nightly soak 18-21 Dec; seeds 760524406, 934843238, 966654434): a ticker change (a stock merger or a
rename) the venue applied to a buy whose fill the ledger booked only later (its account activity came a day late).

1. Merger, then a fail-safe sale (seeds 760524406, 934843238): B is bought at D1's close, its activity hidden for
   1500 minutes; before D2's open the venue swaps B for BQ (0.5 a share); the engine pauses over D2's close and the
   watchdog closes the venue's BQ, which the ledger never held. On D3 the late B is booked, but the venue holds
   neither B nor BQ, so the merger was never adopted and the watchdog's sale of BQ stayed a fill on an unknown
   order: ledger B 23 against a flat venue, every buy blocked for good. Now the merger is adopted from the
   fail-safe's sale and Alpaca's record (as a spin-off already was, soak of 5 Dec), and the sale is booked to it
   (tests/test_1510_sold_ticker_change.py). Since #1867 (E36-7) the watchdog sells nothing with the intraday path
   off, so here the venue keeps BQ: the merger is adopted from the venue's BQ (`_adopt_actions`), and the carry's
   room no longer waits on BQ's price (none in the daily view) when the send sells BQ in full.
2. Rename (seed 966654434): B is bought at D1's close, its activity hidden; D2's decision wants nothing; the venue
   renames B to BN before D2's open. On D3 the late B is booked and the rename adopted (BN), but `_booked_late`
   (#529) looked for a late buy of BN and found only one of B: the book kept BN although the decision in force
   wants nothing. A late buy is now followed through the ledger's ticker changes."""

from __future__ import annotations

from scenarios import quiet_in
from world import D1, D2, D3, SUMMER, Outage, et
from world import run_scenario as run

from kaibot.broker.faulty import Forced

LATE = Forced("fill_dropped", "|B|buy", 1500)


def merger_then_watchdog(plan2):
    return quiet_in(SUMMER, {D1: ("B",), D2: plan2}, watchdog=True,
                    outages=(Outage(et(D2, "15:58"), 2, kill=False),),
                    forced=(LATE, Forced("ca_stock_merger", f"B|{D2}", "BQ:0.5")))


def test_a_merger_of_a_late_booked_buy_is_adopted_and_the_new_ticker_kept_as_decided():
    """D2's decision wants B: on D3 the book holds BQ, the merger's new ticker, until the next decision."""
    res = run(merger_then_watchdog(("B",)))
    assert res.ok, res.report()
    adopted = [t for t in res.trace if " stock_merger " in t and "new_symbol=BQ" in t]
    assert len(adopted) == 1 and "qty=11.0" in adopted[0], res.report()  # 23 x 0.5: 11 whole shares
    assert not any(" om_intent " in t and "side=sell" in t for t in res.trace), res.report()
    assert not any(" om_intent " in t and "-B-" in t and "carry" in t for t in res.trace), \
        "the old ticker is not carried (it no longer trades)"


def test_the_merger_adopted_from_the_venue_with_another_plan_buys_it():
    """D2's decision wants C. Since #1867 (E36-7) the watchdog sells nothing with the intraday path off: the venue
    keeps BQ. On D3 the late B is booked, the merger adopted from the venue's BQ (`_adopt_actions`), BQ sold as a
    late buy the decision does not want, and C, short since the blocked D2, is carried: the carry's room no longer
    waits on BQ's price, which the daily view has none of, because this send sells BQ in full."""
    res = run(merger_then_watchdog(("C",)))
    assert res.ok, res.report()
    assert any(" om_intent " in t and "-C-" in t and "side=buy" in t for t in res.trace), res.report()


def test_a_ratio_that_does_not_match_the_venues_new_shares_is_not_adopted(monkeypatch):
    """The teeth of the check: the record's ratio gives 6 shares (0.3 x 23), the venue credited 11: nothing is
    adopted, the books stay apart from the venue (entries blocked) and it is said."""
    from kaibot.engine import corporate
    from kaibot.engine.corp_guard import Link

    real = corporate.CorporateActions._adopt_actions

    def adopt(self, b, today):
        rec = self.recent_actions
        self.recent_actions = lambda day, syms: [
            Link(x.kind, x.symbol, x.new_symbol, x.on, 0.3 if x.kind == "stock_merger" else x.ratio, x.ref)
            for x in rec(day, syms)]
        try:
            return real(self, b, today)
        finally:
            self.recent_actions = rec

    monkeypatch.setattr(corporate.CorporateActions, "_adopt_actions", adopt)
    res = run(merger_then_watchdog(("C",)))
    assert not res.ok, res.report()
    assert not [t for t in res.trace if " stock_merger " in t and "new_symbol=BQ" in t], res.report()


def test_without_selling_room_the_carry_waits_on_the_unpriced_new_ticker(monkeypatch):
    """The teeth of the carry's room: valuing BQ (no column in the daily view, never marked) holds C's carry."""
    from kaibot.engine import live_daily as ld

    real = ld.LiveDaily._carry_room
    monkeypatch.setattr(ld.LiveDaily, "_carry_room",
                        lambda self, r, prev, carry, held, selling=(): real(self, r, prev, carry, held))
    res = run(merger_then_watchdog(("C",)))
    assert any("the latest decision wanted ('C',)" in v for v in res.violations), res.report()


def test_a_rename_of_a_late_booked_buy_the_decision_does_not_want_is_sold():
    res = run(quiet_in(SUMMER, {D1: ("B",), D2: ()}, forced=(LATE, Forced("ca_rename", f"B|{D2}", "BN"))))
    assert res.ok, res.report()
    sells = [t for t in res.trace if " om_intent " in t and "side=sell" in t and "-BN-" in t]
    assert len(sells) == 1 and D3.replace("-", "") in sells[0], res.report()


def test_a_rename_of_a_late_booked_buy_the_decision_wants_is_kept():
    res = run(quiet_in(SUMMER, {D1: ("B",), D2: ("B",)}, forced=(LATE, Forced("ca_rename", f"B|{D2}", "BN"))))
    assert res.ok, res.report()
    assert not any(" om_intent " in t and "side=sell" in t for t in res.trace), res.report()


def test_without_following_the_rename_the_late_buy_is_kept(monkeypatch):
    """The teeth: `_booked_late` without the ticker changes ends holding BN (the soak's seed 966654434)."""
    from kaibot.engine import live_daily as ld

    real = ld.LiveDaily._entries
    monkeypatch.setattr(ld.LiveDaily, "_entries", lambda self, kind: [] if kind in ("symbol_change", "stock_merger")
                        else real(self, kind))
    res = run(quiet_in(SUMMER, {D1: ("B",), D2: ()}, forced=(LATE, Forced("ca_rename", f"B|{D2}", "BN"))))
    assert any("the book holds ('BN',)" in v for v in res.violations), res.report()
