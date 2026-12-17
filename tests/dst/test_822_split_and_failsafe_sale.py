"""#822 / #831 (audit 3, 10A.7), classes 3 and 4: hand-written minimal cases of the nightly soak's failing seeds.

3. A 2-for-1 split while a watchdog stop rests on the name (seeds 796779451, 796779001, 796863339). The stop, at
   its pre-split price, sells part of the position at the first post-split bar; the ledger then inferred the
   split's ratio from the broker's shares over its own (1, or 1.5 for 3-for-1 after a partial sale) and kept the
   wrong count. The split is now booked at the ratio Alpaca's corporate-actions record announces
   (`corp_guard.RecentActions`, forward and reverse splits; `ledger.actions_from_activities(announced=...)`).
   (Alpaca adjusts the price and quantity of a resting GTC sell stop at a forward split, so the simulator's stop
   is harsher than the paper account's: the inference is wrong whenever anything else moves the venue's shares.)
4. A buy whose activity is hidden 1500 minutes; the watchdog closes the position it cannot attribute; #807 books
   the sale; the decision still wants the name and no decision follows (seed 796779455). The pre-registration says
   such a name "is not bought back before the next decision" (trend_momentum, Amendment 11 item 2, Amendment 13
   item 3), so the end-state check's demand to hold it was the oracle's mistake. It now excuses exactly a name a
   fail-safe sold at the venue since the latest decision, that the venue holds none of, and it adds the other half
   of that rule: such a name must not be bought again before the next decision.
"""

from __future__ import annotations

import pytest
from scenarios import quiet
from world import D1, D2, Outage, et, run_scenario

from kaibot.broker.faulty import Forced
from kaibot.engine import corp_guard
from kaibot.engine import live_daily as ld
from kaibot.engine.corporate import CorporateActions
from kaibot.engine.ledger import actions_from_activities, announced_split

# Audit 6 (E36-2 #1539, E36-7 #1544): these seeds' story is a fail-safe stop on the live rule, which the fail-safes no
# longer place (and the engine now cancels at its next sync): the world they were found in (tests/conftest.py)
pytestmark = pytest.mark.usefixtures("failsafes_before_audit6")

# D1 buys B; the engine is silent from 15:51 for 400 minutes, so the watchdog rests an emergency stop on B (10% below
# the last price); B splits 2-for-1 before D2's open; the stop, still at the old price, sells 23 of the 46 shares
SPLIT_UNDER_STOP = quiet({D1: ("B",)}, watchdog=True, book_loop=True,
                         outages=(Outage(et(D1, "15:51"), 400, kill=False),),
                         forced=(Forced("ca_split", f"B|{D2}", 2),))
# D1 buys B, its activity hidden 1500 minutes; the engine pauses over D2's close and the watchdog closes the venue's
# B, which the ledger does not have yet; D1's decision wants B and no decision follows
FAILSAFE_CLOSE = quiet({D1: ("B",)}, watchdog=True, outages=(Outage(et(D2, "15:58"), 2, kill=False),),
                       forced=(Forced("fill_dropped", "|B|buy", 1500),))


def test_a_split_under_a_resting_stop_is_booked_at_its_announced_ratio():
    res = run_scenario(SPLIT_UNDER_STOP)
    assert res.ok, res.report()
    assert any("fault ca_split B 2" in t for t in res.trace)
    assert any(" fill " in t and "dmstop" in t and "side=sell qty=23.0" in t for t in res.trace), res.report()


def test_with_the_ratio_inferred_from_share_counts_the_ledger_loses_the_shares(monkeypatch):
    """The teeth: the same scenario with the record left out (the ratio inferred, as before)."""
    monkeypatch.setattr(CorporateActions, "_announced_splits", lambda self, today, rows: None)
    # and the late retry's split credit on a flat book (seeds 2797239635 / 2797244405) taken away: from Alpaca's
    # record it adopts the 23 new shares left after the stop's sale and heals the planted defect by another path
    monkeypatch.setattr(CorporateActions, "_late_credits_flat", lambda self, b: None)
    res = run_scenario(SPLIT_UNDER_STOP)
    assert any("are not the venue's" in v for v in res.violations), res.report()


def test_a_name_a_fail_safe_sold_is_not_bought_back_before_the_next_decision():
    res = run_scenario(FAILSAFE_CLOSE)
    assert res.ok, res.report()
    assert any('"closed": ["B"]' in t for t in res.trace), res.report()
    assert not any(" om_intent " in t and "side=buy" in t and "-carry-" in t for t in res.trace), res.report()


def test_buying_it_back_is_a_violation(monkeypatch):
    """The teeth of the new half: the carry-over planted to forget that the name was sold buys B again on D3."""
    real = ld.ended_buys
    monkeypatch.setattr(ld, "ended_buys", lambda *a, **k: {s: v for s, v in real(*a, **k).items() if v != "sold"})
    res = run_scenario(FAILSAFE_CLOSE)
    assert any("sold by a fail-safe" in v and "bought again" in v for v in res.violations), res.report()


# ---------------------------------------------------------------- the record and the decoder
def test_alpaca_split_records_give_the_announced_ratio():
    payload = {"corporate_actions": {
        "forward_splits": [{"id": "f1", "symbol": "nvda", "cusip": "x", "new_rate": 10, "old_rate": 1,
                            "process_date": "2026-11-10", "ex_date": "2026-11-10"}],
        "reverse_splits": [{"id": "r1", "symbol": "ABC", "old_cusip": "a", "new_cusip": "b", "new_rate": "1",
                            "old_rate": "4", "process_date": "2026-11-09", "ex_date": "2026-11-09"}],
        "spin_offs": []}}
    links = {x.symbol: x for x in corp_guard.parse_links(payload)}
    assert (links["NVDA"].kind, links["NVDA"].ratio, links["NVDA"].on, links["NVDA"].ref) == (
        "split", 10.0, "2026-11-10", "alpaca-ca:f1")
    assert links["ABC"].ratio == pytest.approx(0.25)
    bad = {"corporate_actions": {"forward_splits": [{"symbol": "X", "new_rate": 0, "old_rate": 1,
                                                     "ex_date": "2026-11-10"}]}}
    assert corp_guard.parse_links(bad) == []  # no usable rate: no record (the split is then not booked)
    assert "forward_split" in corp_guard.RecentActions.TYPES and "reverse_split" in corp_guard.RecentActions.TYPES


ROW = {"activity_type": "SPLIT", "id": "20261110::c", "date": "2026-11-10", "symbol": "NVDA", "qty": "27"}


def test_a_split_is_booked_at_the_announced_ratio_whatever_the_share_counts_say():
    # the venue holds 15 after a stop sold part: the counts would say 5, the record says 10
    (a,) = actions_from_activities([ROW], {"NVDA": 3}, {"NVDA": 15}, announced={"NVDA": [("2026-11-10", 10.0)]})
    assert (a.kind, a.symbol, a.ratio, a.ref, a.row_ref) == ("split", "NVDA", 10.0, "split:NVDA:2026-11-10:10",
                                                             "alpaca:20261110::c")  # audit v1 #2: keyed by the split


def test_a_split_the_record_does_not_name_is_not_booked_and_said():
    unbooked: list = []
    got = actions_from_activities([ROW], {"NVDA": 3}, {"NVDA": 30}, announced={}, unbooked=unbooked)
    assert got == [] and [u[:2] for u in unbooked] == [("NVDA", "2026-11-10")]
    # a record of another split far from this row does not count
    assert actions_from_activities([ROW], {"NVDA": 3}, {"NVDA": 30}, announced={"NVDA": [("2026-09-01", 2.0)]}) == []


def test_without_a_record_wired_the_ratio_is_inferred_as_before():
    (a,) = actions_from_activities([ROW], {"NVDA": 3}, {"NVDA": 30})
    assert a.ratio == 10.0


def test_the_nearest_announced_split_wins():
    rec = {"NVDA": [("2026-11-08", 3.0), ("2026-11-10", 2.0), ("not a date", 9.0)]}
    assert announced_split(rec, "NVDA", "2026-11-10") == 2.0
    assert announced_split(rec, "NVDA", "2026-11-30") is None
    assert announced_split(rec, "AAPL", "2026-11-10") is None
