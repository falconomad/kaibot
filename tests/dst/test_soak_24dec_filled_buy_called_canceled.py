"""Nightly soak of 24 Dec 2026 (run 51553869277), seed 74969467: a buy filled at 15:50, its fill came 45 minutes late,
the single-order read was down and the owner pressed "Flatten and stop". The buy was called canceled with nothing
filled, and its shares stayed held and unbooked. Now the venue's position is compared for a buy too
(tests/unit/test_cancel_without_order_read.py has the case without chance)."""

from __future__ import annotations

import world


def test_a_filled_buy_is_not_called_canceled_while_its_fill_is_late():
    res = world.run_seed(74969467, store=True, book_loop=True)
    assert res.ok, res.report()
