"""#1510 (soak run 50838854175 on 0d5e201, seed 349954244, liveness mode): a buy booked late across a split's
ex-date, sold while the venue's positions read is down. B is bought at D1's close (its activity hidden for 1500
minutes), split 2-for-1 before D2's open; D2's decision wants nothing. On D3 the positions read answers 503 all
session (the liveness mode keeps it down): the corporate-actions read raised on that read and booked nothing, and
the late retry gave up on it every minute, so the late B (23) was never split and D3's send sold 23 of the
venue's 46. Now a failed positions read no longer stops a split Alpaca's record names (the announced ratio does
not need the venue's count), so the buy held over the ex-date is split before the sale is sized: 46 are sold."""

from __future__ import annotations

from scenarios import quiet_in
from world import D1, D2, D3, SUMMER
from world import run_scenario as run

from kaibot.broker.faulty import Forced

LATE = Forced("fill_dropped", "|B|buy", 1500)


def scenario(plan2=()):
    return quiet_in(SUMMER, {D1: ("B",), D2: plan2}, keep=(("endpoint", "positions"),),
                    forced=(LATE, Forced("ca_split", f"B|{D2}", 2)))


def test_a_late_buy_held_over_a_split_is_split_before_its_sale_with_the_positions_read_down():
    res = run(scenario())
    assert res.ok, res.report()
    sells = [t for t in res.trace if " om_intent " in t and "side=sell" in t and "-B-" in t]
    assert len(sells) == 1 and "qty=46" in sells[0] and D3.replace("-", "") in sells[0], res.report()


def test_a_late_buy_held_over_a_split_the_decision_wants_is_split_and_kept():
    res = run(scenario(("B",)))
    assert res.ok, res.report()
    assert not any(" om_intent " in t and "side=sell" in t for t in res.trace), res.report()


def test_without_the_split_read_on_a_down_positions_read_the_pre_split_count_is_sold(monkeypatch):
    """The teeth: the late retry giving up on a down positions read, as before, sells 23 and keeps B."""
    from kaibot.engine import corporate

    real = corporate.CorporateActions._late_actions

    def late(self, m):
        try:
            self.broker.positions()
        except Exception:
            return None
        return real(self, m)

    monkeypatch.setattr(corporate.CorporateActions, "_late_actions", late)
    res = run(scenario())
    assert any("the book holds ('B',)" in v for v in res.violations), res.report()
