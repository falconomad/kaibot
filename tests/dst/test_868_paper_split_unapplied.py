"""#868 follow-up (Alpaca support, 12 Dec 2026): a PAPER account does not apply a split to the position like live; the
position keeps its OLD share count until support corrects it by hand. FaultyBroker's mode `paper_split_unapplied`
(N sessions until the correction): the SPLIT row, the record and the split-adjusted bars come as at a split, the
position keeps its pre-split count and cost per share, and N sessions later (or at the heal) support's correction
applies the split. The DST world draws the mode in its new weeks only (its own stream: no other draw moves)."""

from __future__ import annotations

import pandas as pd
import pytest
import world
from test_dst_corporate_actions import venue
from world import D2, D3, D4, SUMMER, Scenario, et

from kaibot.broker import faulty
from kaibot.broker.faulty import Forced


def paper(n):
    real = faulty.FaultyBroker.__init__

    def init(self, *a, **k):
        real(self, *a, **k)
        self.paper_split_unapplied = n

    return init


def test_the_paper_venue_keeps_the_old_count_and_support_corrects_it_n_sessions_later(monkeypatch):
    monkeypatch.setattr(faulty.FaultyBroker, "__init__", paper(2))
    b, sim, data, seen = venue(Forced("ca_split", f"B|{D2}", 2))
    p = sim.pos["B"]
    cost = float(p["avg_entry_price"])
    assert p["qty"] == 10, "the paper venue did not apply the split"
    assert [(a["kind"], a["ratio"]) for a in seen] == [("split", 2)], "the record names the split"
    assert [a for a in sim.non_trade if a["activity_type"] == "SPLIT"], "the SPLIT row is posted"
    assert [f for _, f, _ in b.log] == ["paper_split_unapplied", "ca_split"]
    b.advance(pd.Timestamp(et(D3, "09:30")))  # one session later: not yet
    assert sim.pos["B"]["qty"] == 10 and "B" in b.split_pending
    b.advance(pd.Timestamp(et(D4, "09:30")))  # two sessions later: support's correction
    assert sim.pos["B"]["qty"] == 20 and float(sim.pos["B"]["avg_entry_price"]) == pytest.approx(cost / 2)
    assert b.log[-1][1] == "paper_split_corrected" and not b.split_pending


def test_the_heal_brings_supports_pending_correction(monkeypatch):
    monkeypatch.setattr(faulty.FaultyBroker, "__init__", paper(3))
    b, sim, _, _ = venue(Forced("ca_split", f"B|{D2}", 3))
    assert sim.pos["B"]["qty"] == 10
    b.heal()
    assert sim.pos["B"]["qty"] == 30 and not b.split_pending


def test_off_by_default_the_venue_applies_the_split_as_live():
    b, sim, _, _ = venue(Forced("ca_split", f"B|{D2}", 2))
    assert b.paper_split_unapplied is None and sim.pos["B"]["qty"] == 20 and not b.split_pending


def test_the_world_draws_the_mode_in_the_new_weeks_only_from_its_own_stream():
    drawn = {s: Scenario.from_seed(s) for s in range(1, 120)}
    assert all(sc.paper_split is None for sc in drawn.values() if sc.week is SUMMER)
    on = [sc for sc in drawn.values() if sc.paper_split is not None]
    assert on and all(sc.paper_split in faulty.SUPPORT_SESSIONS and sc.week is not SUMMER and not sc.book
                      for sc in on)
    assert 0 < world.PAPER_SPLIT_SHARE < 1
