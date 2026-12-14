"""10,000-seed run of 14 Dec 2026, seed 2797256256 (october_gap, book loop): B split 3-for-2 (23 -> 34.5) and the
venue kept the fraction. Its 0.5-share `split_fraction` sale was refused all morning (403: the fail-safe stop held the
shares) and sold only at 15:57. Meanwhile the due full sale of B asked the execution policy for 34.5 shares, which it
refuses ("whole shares only"), so the sleeve's real 34 shares were not sold in the window (invariant 12a) and waited
a whole session.

Rule: a SALE of a sleeve that holds a split's fraction goes out for its whole shares; the fraction is left to its own
`split_fraction` sale (corporate.CorporateActions._sell_split_fractions). A sale of only a fraction sends nothing and
says why; a buy is unchanged."""

from __future__ import annotations

from test_order_manager import DAY, manager, venue

from kaibot.engine.execution import ExecutionPolicy
from kaibot.engine.targets import Target, reconcile_targets

POL, Q = ExecutionPolicy("marketable_limit"), {"B": (64.9, 65.0)}


def _loop(held: float, shares: int):
    b, clock = venue()
    om, _, _ = manager(b, clock)
    res = reconcile_targets(om, POL, [Target("rule", "B", shares, "sell")], {("rule", "B"): held}, now=clock(),
                            session=DAY, quotes=Q)
    return res


def test_a_full_exit_of_a_sleeve_with_a_split_fraction_sells_its_whole_shares():
    res = _loop(34.5, 0)
    (r,) = res.sent
    assert (r.side, r.qty) == ("sell", 34) and not res.skipped


def test_a_partial_sale_of_a_sleeve_with_a_split_fraction_sells_whole_shares():
    res = _loop(34.5, 20)
    (r,) = res.sent
    assert (r.side, r.qty) == ("sell", 14)


def test_only_a_fraction_left_sends_nothing_and_says_why():
    res = _loop(0.5, 0)
    assert not res.sent and res.skipped and "split_fraction" in res.skipped[0][1]


def test_whole_holdings_are_unchanged():
    res = _loop(34.0, 0)
    (r,) = res.sent
    assert (r.side, r.qty) == ("sell", 34)
