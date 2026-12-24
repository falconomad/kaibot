"""DST seed 611082 (new_year): "Flatten and stop" ended the run before a merger was booked.

The chain, with no crash needed: the only stock left is taken from the venue before the open (a cash merger, a
share-for-share merger or a ticker change) and the owner's "Flatten and stop" is applied before a session start has
booked it. `_nothing_to_sell` saw a venue without the stock and ended the run; every step that books a corporate action
needs a run, so the ledger kept the shares and missed the cash for good, and an acquirer's or renamed shares stayed at
the venue unsold. (In the seed the one session start in between had the positions read down.)"""

from __future__ import annotations

import pytest
from scenarios import quiet
from world import D1, D2, NEW_YEAR, et, run_scenario, run_seed

from kaibot.broker.faulty import Forced


def _pressed_before_the_session_start(fault: str, param):
    return quiet({D1: ("B",)}, flatten=et(D2, "09:27"), book_loop=True, forced=(Forced(fault, f"B|{D2}", param),))


@pytest.mark.parametrize("fault, param", [("ca_merger", 1.05), ("ca_stock_merger", "BQ:0.35"), ("ca_rename", "BN")])
def test_the_action_is_booked_and_its_shares_sold_before_the_run_ends(fault, param):
    res = run_scenario(_pressed_before_the_session_start(fault, param))
    assert res.stats["corporate_actions"], res.report()
    assert res.ok, res.report()


def test_an_unreadable_record_keeps_the_command_pending_until_it_reads(monkeypatch):
    """The record fails until 09:50: the run is not ended without it, then the merger is booked and the run ends."""
    from world import World

    real, asked = World.recent_actions, []

    def recent_actions(self, today, symbols):
        if et(D2, "00:00") <= self.clock() < et(D2, "09:50"):
            asked.append(self.clock())
            raise RuntimeError("data api down")
        return real(self, today, symbols)

    monkeypatch.setattr(World, "recent_actions", recent_actions)
    res = run_scenario(_pressed_before_the_session_start("ca_merger", 1.05))
    assert asked, res.report()
    assert res.ok, res.report()


def test_seed_611082():
    res = run_seed(611082, week=NEW_YEAR)
    assert res.ok, res.report()
