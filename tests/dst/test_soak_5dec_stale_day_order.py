"""Soak of 5 Dec 2026 (run 47560236263 on main 1556804; seed 797499980, summer, book loop, liveness mode): "invariant
12d: the due buy of D on 2026-08-05 (15 shares, 7 held) did not reach the venue in its window, with 7 passes that
could have sent it".

D2's buy of D (15 shares, a DAY market order at 15:50) filled 7; the engine was killed a minute later for 400
minutes. The venue expired the rest at D2's close. In the liveness mode the order lookup by id stays down all of D3
(the kept read, one a buy does not wait for: `world.BUYS_WITHOUT`), so the order manager's record of D2's order stayed
`partially_filled`. D3's carry-over wanted D at 15, but the target loop counted the 8 unfilled shares of D2's order as
working (15 - 7 held - 8 = 0): nothing sent, nothing skipped, the send closed. An engine fault in
`targets.reconcile_targets`: a DAY order of an earlier session can trade nothing today
(`targets.ended_with_session`). Not a lost buy held by #959/#967 (the order was confirmed), not the oracle's.
"""

from __future__ import annotations

from world import D3, run_seed

import kaibot.engine.targets as targets

SEED = 797499980


def test_the_carry_tops_up_a_partly_filled_buy_whose_day_order_ended_unseen():
    res = run_seed(SEED, liveness=True)
    assert res.ok, res.report()
    assert any(t.startswith(D3[5:]) and " om_intent " in t and "-D-" + D3.replace("-", "") + "-carry-" in t
               and "side=buy qty=8 " in t for t in res.trace), res.report()


def test_counting_the_ended_order_as_working_withholds_the_top_up(monkeypatch):
    """The teeth: an earlier session's DAY order counted as working again, as before: 12d fails for D."""
    monkeypatch.setattr(targets, "ended_with_session", lambda r, session: False)
    res = run_seed(SEED, liveness=True)
    assert any("invariant 12d: the due buy of D on " + D3 in v for v in res.violations), res.report()
