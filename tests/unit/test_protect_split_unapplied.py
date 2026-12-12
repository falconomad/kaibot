"""#868 follow-up (Alpaca support, 12 Dec 2026): while the paper venue keeps the pre-split count of a split the
ledger booked (`ProtectiveStops.venue_hold`, set from the reconciliation), a protective stop covers at most the
venue's shares, at the split-adjusted price; once the venue shows the post-split count the stop is re-armed from
the ledger."""

from __future__ import annotations

from test_order_manager import DAY, manager, venue

from kaibot.broker.protocol import BrokerError
from kaibot.engine.protect import ProtectiveStops


def stops(qty):
    b, clock = venue()
    om, _, _ = manager(b, clock)
    b.pos["A"] = {"qty": qty, "avg_entry_price": 50.0}
    return b, clock, om, ProtectiveStops(om, run="1")


def resting(ps, key=("rule", "A")):
    return int(sum(r.qty - r.cum for r in ps.stops_of(key)))


def test_no_stop_for_more_shares_than_the_venue_holds_even_with_its_position_unread():
    b, clock, om, ps = stops(100)
    ps.venue_hold = {"A": 100}

    def down():
        raise BrokerError(503, "positions down")

    b.positions = down
    ps.ensure({("rule", "A"): 200.0}, {("rule", "A"): 45.0}, clock(), DAY)
    assert resting(ps) == 100 and ps.stops_of(("rule", "A"))[0].stop == 45.0


def test_the_stop_is_re_armed_from_the_ledger_once_the_venue_shows_the_post_split_count():
    b, clock, om, ps = stops(100)
    key, px = ("rule", "A"), {("rule", "A"): 45.0}
    ps.venue_hold = {"A": 100}
    ps.ensure({key: 200.0}, px, clock(), DAY)
    assert resting(ps) == 100
    b.pos["A"]["qty"] = 200  # support's correction
    ps.venue_hold = {}
    ps.ensure({key: 200.0}, px, clock(), DAY)
    om.sync()
    assert resting(ps) == 200
