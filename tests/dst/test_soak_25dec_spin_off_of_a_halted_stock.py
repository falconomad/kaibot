"""Nightly soak of 25 Dec 2026 (run 51763002525), seed 284302649: B spins off BW on 27 Nov, and B is halted in the last
session's send window. The engine sends BW's sale and holds B's, as it must: they are two stocks, and only B is halted.
The world made BW's minutes from B's feed, which lacks the minutes of B's halt, so BW had no price to trade at. Its sale
rested and expired, and the checker called the held BW a violation. The new stock now keeps its own minutes, so the
checker still demands that its shares are sold."""

from __future__ import annotations

import world


def test_the_new_stock_trades_while_its_parent_is_halted():
    res = world.run_seed(284302649, book_loop=True)
    assert res.ok, res.report()
    held = "\n".join(str(x) for x in res.trace)
    assert "the end state of ['B'] is not judged" in held  # the parent is still halted, and only the parent excused
    sold = [x for x in held.splitlines() if "-BW-20261130-sell-1" in x and "state=filled" in x]
    assert sold, held[-3000:]
