"""#868 follow-up (Alpaca support, 12 Dec 2026): a PAPER account does not apply a split to the position like live; the
position can keep its OLD share count until support corrects it by hand. The ledger booked the split, the venue
still shows the pre-split count: the reconciliation names it `split_not_applied_at_venue` (not a trade nobody
explains), says it once as a critical event with the stock, the ratio and both counts, stops buys in that stock only,
caps its sales at the smaller count, and heals by itself when the venue shows the post-split count. The protective
stops cover at most the venue's shares meanwhile and are re-armed from the ledger once it matches."""

from __future__ import annotations

import pytest
from test_ledger_engine import carried, rows

from kaibot.engine.reconcile import (
    SPLIT_UNAPPLIED,
    Reconciler,
    compare,
    resolve_last,
    split_not_applied,
    splits_booked,
)


def pos(**q):
    return {s: {"qty": v} for s, v in q.items()}


# ---------------------------------------------------------------- the classification (pure)
def test_the_venue_at_the_pre_split_count_is_a_split_not_applied_not_a_share_difference():
    r = compare({"NVDA": 200.0, "KO": 10.0}, pos(NVDA=100, KO=10), splits={"NVDA": 2.0})
    [d] = r.diffs
    assert d.kind == SPLIT_UNAPPLIED and d.symbol == "NVDA"
    assert (d.detail["ledger"], d.detail["broker"], d.detail["ratio"]) == (200.0, 100.0, 2.0)
    assert "Alpaca support" in d.detail["action"]
    assert d.offset is None, "it cannot be accepted: it heals when the venue applies the split"


def test_it_heals_by_itself_when_the_venue_shows_the_post_split_count():
    assert compare({"NVDA": 200.0}, pos(NVDA=200), splits={"NVDA": 2.0}).ok


def test_any_other_count_stays_a_share_difference():
    assert [d.kind for d in compare({"NVDA": 200.0}, pos(NVDA=90), splits={"NVDA": 2.0}).diffs] == ["quantity"]
    assert [d.kind for d in compare({"NVDA": 200.0}, pos(NVDA=100)).diffs] == ["quantity"], "no split booked"


@pytest.mark.parametrize("ledger,broker,ratio,want", [
    (200, 100, 2.0, True), (33, 11, 3.0, True), (10, 20, 0.5, True),  # forward, 3-for-1, a 1-for-2 reverse split
    (7, 15, 0.5, True),  # a reverse split with a fraction paid in cash: floor(15 x 0.5) = 7
    (200, 100, 1.0, False), (200, 0, 2.0, False), (200, 200, 2.0, False), (201, 100, 2.0, False),
    (200, 100, float("nan"), False), (200, 100, None, False)])
def test_split_not_applied(ledger, broker, ratio, want):
    assert split_not_applied(ledger, broker, ratio) is want


def test_buys_stop_in_that_stock_only_and_its_sales_are_capped_at_the_venue_count():
    rec = Reconciler(lambda: {"ledger_qty": {"NVDA": 200.0}, "broker_positions": pos(NVDA=100),
                              "splits": {"NVDA": 2.0}})
    rec.check("startup")
    assert not rec.blocks_every_buy()
    assert rec.allows("NVDA", "buy") == f"unresolved {SPLIT_UNAPPLIED} difference in NVDA"
    assert rec.allows("KO", "buy") is None
    assert rec.allows("NVDA", "sell", qty=100) is None and rec.allows("NVDA", "sell", qty=101) is not None
    assert rec.allows("NVDA", "sell", "stop", qty=200) is None and rec.allows("NVDA", "sell", "exit") is None


class J:
    def __init__(self, entries=()):
        self.e = [(i, "ts", k, b) for i, (k, b) in enumerate(entries)]

    def entries(self, kinds=None, **_):
        return [x for x in self.e if kinds is None or x[2] in kinds]

    def append(self, kind, body):
        self.e.append((len(self.e), "ts", kind, body))


def test_splits_booked_takes_the_runs_latest_split_per_symbol():
    j = J([("split", {"run_id": 1, "symbol": "A", "ratio": 2.0}), ("split", {"run_id": 2, "symbol": "B", "ratio": 3}),
           ("split", {"run_id": 1, "symbol": "A", "ratio": 4.0}), ("split", {"run_id": 1, "symbol": "C"})])
    assert splits_booked(j, 1) == {"A": 4.0} and splits_booked(j, None) == {} and splits_booked(None, 1) == {}


def test_the_owner_cannot_accept_it_from_the_command_line():
    j = J([("reconcile", {"diffs": [{"kind": SPLIT_UNAPPLIED, "symbol": "NVDA", "ledger": 200.0, "broker": 100.0,
                                     "ratio": 2.0}]})])
    with pytest.raises(ValueError, match="heal only when the books agree"):
        resolve_last(j, "ok")


# ---------------------------------------------------------------- the engine: one critical event, no halt of every buy
def test_the_engine_says_it_once_names_stock_ratio_and_counts_and_buys_elsewhere_go_on(tmp_path):
    eng, broker, clock, store = carried(tmp_path)
    venue_qty = {"NVDA": 100}
    eng._recon_inputs = lambda: {"ledger_qty": {"NVDA": 200.0}, "broker_positions": pos(**venue_qty),
                                 "splits": {"NVDA": 2.0}}
    eng.startup()
    eng._recheck_reconcile(force=True)
    eng._recheck_reconcile(force=True)
    said = [e for e in rows(store, "event") if e["type"] == "reconcile_blocked"]
    assert len(said) == 1, "one critical event, not one per recheck"
    pl = said[0]["payload"]
    assert pl["split_not_applied_at_venue"] == [{"symbol": "NVDA", "ratio": 2.0, "ledger": 200.0, "broker": 100.0}]
    assert "NVDA" in pl["action"] and "2-for-1" in pl["action"] and "Alpaca support" in pl["action"]
    assert not eng.recon.blocks_every_buy() and eng.recon.allows("NVDA", "buy") and not eng.recon.allows("KO", "buy")
    venue_qty["NVDA"] = 200  # support corrected the paper position
    eng._recheck_reconcile(force=True)
    assert eng._reconciled()


def test_a_changed_venue_count_is_said_again(tmp_path):
    eng, broker, clock, store = carried(tmp_path)
    led = {"NVDA": 200.0}
    eng._recon_inputs = lambda: {"ledger_qty": dict(led), "broker_positions": pos(NVDA=100), "splits": {"NVDA": 2.0}}
    eng.startup()
    led["NVDA"] = 202.0  # not the pre-split count any more: a share difference, said as before
    eng._recheck_reconcile(force=True)
    said = [e["payload"] for e in rows(store, "event") if e["type"] == "reconcile_blocked"]
    assert len(said) == 2 and "split_not_applied_at_venue" not in said[1]
