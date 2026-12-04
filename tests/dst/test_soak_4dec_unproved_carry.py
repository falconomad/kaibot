"""Soak of 4 Dec 2026 (run 47377580681 on main 4cc1d58; seeds 797402395 and 797403181, march_gap, book loop): "at the
end the book holds X; the latest decision wanted Y".

A buy that never reached the venue, refused by the lease's fence for a failed renewal ("403: fenced: lease not proved",
audit 2 5.8) or answered 429 by the venue's rate limit ("429: not taken (rate limit)", soak of 30 Nov), keeps its own
session's send open for a new attempt (`fence.unproved`). When the session closed before an attempt got through, the
next session's carry-over read the refusal as the venue's ("rejected") and never sent the name again, so the book
ended without a name the latest decision wanted. An engine fault in `daily.ended_buys`, also on the live release
rel-20261204-1 (f672068 fails both seeds). Such a refusal now counts as a lost one does: the buy is carried.

The case by hand: every submit of D1's send window (15:50 to 15:59) is answered 429.
"""

from __future__ import annotations

import pytest
from scenarios import quiet
from world import D1, D2, run_scenario

import kaibot.engine.live_daily as ld
from kaibot.broker.faulty import Forced
from kaibot.engine import daily
from kaibot.engine.orders import St

NOT_TAKEN_AT_D1 = Forced("rate_limit", "submit|" + D1.replace("-", "") + "T195")


@pytest.mark.parametrize("book_loop", [True, False])
def test_a_buy_the_rate_limit_never_took_is_carried_at_the_next_session(book_loop):
    res = run_scenario(quiet({D1: ("B",)}, book_loop=book_loop, forced=(NOT_TAKEN_AT_D1,)))
    assert res.ok, res.report()
    assert any(" om_state " in t and "not taken (rate limit)" in t for t in res.trace), res.report()
    assert any(t.startswith(D2[5:]) and " om_intent " in t and "-B-" in t and "side=buy" in t
               for t in res.trace), res.report()  # carried at D2's send


def test_counting_it_as_the_venue_s_refusal_leaves_the_name_unbought(monkeypatch):
    """The teeth: `ended_buys` with the refusal counted as the venue's ("rejected"), as before."""
    real = daily.ended_buys

    def old(om, *a, **k):
        got = real(om, *a, **k)
        for r in om.orders.values():
            if r.side == "buy" and r.state is St.REJECTED and "not taken" in str(r.reason or "") \
                    and r.symbol not in got:
                got[r.symbol] = str(r.state)
        return got

    monkeypatch.setattr(daily, "ended_buys", old)
    monkeypatch.setattr(ld, "ended_buys", old)  # the live path's own name for it
    res = run_scenario(quiet({D1: ("B",)}, book_loop=True, forced=(NOT_TAKEN_AT_D1,)))
    assert any("the latest decision wanted ('B',)" in v for v in res.violations), res.report()
