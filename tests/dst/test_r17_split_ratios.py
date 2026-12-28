"""R17-ENGINE-1 in the deterministic world: B splits by a ratio a float cannot hold (11 for 10, 1 for 10, 1 for 3, 6
for 5) or by one the broker rounded (1.3333); the venue pays the fraction or keeps it. The sale due the day after goes
out and fills, no order is refused as "whole shares only", and the books are the venue's.

The test world drew only 2, 3, 1.5 and 0.5, all exact in binary, so no seed had met it. The new ratios are not in
`SPLIT_RATIOS` (a longer list would change every seed's draws): they are named here (`Forced`) or drawn from hash keys
of their own with `Scenario.inexact_splits`, which no seed sets."""

from __future__ import annotations

from dataclasses import replace

import pytest
from scenarios import quiet_in
from world import D1, D2, D3, SUMMER, THANKSGIVING, Scenario, World, et

from kaibot.broker import faulty
from kaibot.broker.faulty import INEXACT_SPLIT_RATIOS, NO_FAULTS, Forced
from kaibot.engine.journal import Journal


def refused(w) -> list:
    return [e["payload"] for e in w.replica.tables["event"] if "whole shares only" in str(e["payload"])
            or (e["payload"] or {}).get("step") == "sale_unsent"]


def run(s):
    w = World(s)
    return w, w.run()


@pytest.mark.parametrize("mode", ["cash_in_lieu", "kept"])
@pytest.mark.parametrize("ratio", INEXACT_SPLIT_RATIOS)
def test_a_holding_split_by_an_inexact_ratio_is_sold_when_it_is_due(ratio, mode):
    w, res = run(quiet_in(SUMMER, {D1: ("B",), D2: ("B",), D3: ()},
                          forced=(Forced("ca_split", f"B|{D2}", ratio), Forced("ca_split_fraction", f"B|{D2}", mode))))
    assert res.ok, res.report()
    assert any(f"fault ca_split B {ratio}"[:22] in t for t in res.trace), res.report()
    assert refused(w) == []
    assert "B" not in w.sim.pos
    sold = [float(o["filled_qty"]) for o in w.sim.orders.values() if o["symbol"] == "B" and o["side"] == "sell"
            and float(o.get("filled_qty") or 0) >= 1]
    assert sold and all(q == int(q) for q in sold)


@pytest.mark.parametrize("ratio", (1.1, 1 / 3))
def test_the_owners_sell_everything_leaves_nothing_of_such_a_holding(ratio):
    w, res = run(quiet_in(SUMMER, {D1: ("B",), D2: ("B",), D3: ("B",)}, flatten=et(D3, "11:00"),
                          forced=(Forced("ca_split", f"B|{D2}", ratio),
                                  Forced("ca_split_fraction", f"B|{D2}", "kept"))))
    assert res.ok, res.report()
    assert not w.sim.pos and refused(w) == []


# seeds whose world splits a holding once a split is likely, all five ratios among them
SEEDS = {5: {1.1, 1.3333}, 8: {1 / 3}, 10: {0.1}, 32: {1.2}, 38: {1 / 3, 1.3333}}


@pytest.mark.parametrize("seed", SEEDS)
def test_drawn_inexact_splits_keep_every_invariant(seed):
    s = replace(Scenario.from_seed(seed, week=THANKSGIVING), inexact_splits=True, paper_split=None, flatten=None,
                outages=(), profile=replace(NO_FAULTS, ca_split=0.6))
    w, res = run(s)
    assert res.ok, res.report()
    assert refused(w) == []
    assert {a["ratio"] for a in w.faulty.actions if a["kind"] == "split"} == SEEDS[seed]


def test_the_recorded_seeds_draw_what_they_drew():
    assert faulty.SPLIT_RATIOS == (2, 3, 1.5)
    assert not any(Scenario.from_seed(seed, week=THANKSGIVING).inexact_splits for seed in range(50))
    assert not World(quiet_in(SUMMER, {D1: ("B",)})).faulty.inexact_splits


def test_without_the_repair_the_alarm_names_the_policys_refusal_and_the_replay_repairs_the_journal(monkeypatch):
    """The engine as it was (no repair of the count): the due sale is refused all window. The alarm says so in the
    policy's own words, not "down or slow"; and the journal that run left folds, with the repair, to whole shares."""
    from kaibot.engine import ledger, targets

    rows, close = [], Journal.close

    def kept(self):
        rows[:] = [x for x in self.entries() if x[2] in ledger.LEDGER_KINDS ]
        close(self)

    with monkeypatch.context() as m:
        m.setattr(Journal, "close", kept)
        m.setattr(ledger, "whole_count", lambda q: q)
        m.setattr(targets, "whole_count", lambda q: q)
        w, _ = run(quiet_in(SUMMER, {D1: ("B",), D2: ("B",), D3: ()},
                            forced=(Forced("ca_split", f"B|{D2}", 0.1),
                                    Forced("ca_split_fraction", f"B|{D2}", "kept"))))
        (old,) = [s.qty for b in ledger.Ledger.fold(rows).books.values() for s in b.sleeves.values()]
    (said,) = [p for p in refused(w) if p.get("step") == "sale_unsent"]
    assert said["held_back"] == [["trend_momentum", "B", "B: whole shares only (2)"]]
    assert "B: whole shares only (2)" in said["action"] and "down or slow" not in said["action"]
    (new,) = [s.qty for b in ledger.Ledger.fold(rows).books.values() for s in b.sleeves.values()]
    assert old == 2.0000000000000004 and new == 2.0
