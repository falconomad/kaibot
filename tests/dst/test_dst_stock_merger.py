"""Audit 3 E-9 (#856, M24 10D.5): a held company acquired for the acquirer's shares (a stock-for-stock merger).

Before: `_adopt_actions` adopted spin-offs, symbol changes and cash mergers only. After a share-for-share merger
the venue held the acquirer and the ledger the old name: drift and the reconciliation blocked every buy until the
owner accepted the difference. Now the sourced record (Alpaca's `stock_mergers`: acquirer, acquiree, the two rates)
lets the engine adopt the venue's swap: the acquirer's whole shares in place of the old ones, the cost kept, the
cash in lieu of a fraction booked as its sale. The acquirer is then a holding the rule's next decision keeps or
sells as decided. No sale on the announcement: trend_momentum.md Amendment 6, item 3 registers that held stocks are
never sold because of an announced action (see the PR).

The venue's merger is FaultyBroker's `ca_stock_merger`, only in hand-written scenarios (never drawn by a seed)."""

from __future__ import annotations

import pandas as pd
import pytest
from scenarios import quiet_in
from world import D1, D2, D3, SUMMER, Venue, et, minute_frames
from world import run_scenario as run

from kaibot.broker.faulty import CA_FAULTS, DEFAULT_FAULTS, NO_FAULTS, FaultyBroker, Forced
from kaibot.broker.protocol import BrokerError, OrderRequest
from kaibot.engine.clock import SimClock
from kaibot.engine.corp_guard import Link, parse_links
from kaibot.replay.history import HistoricalData


def venue(*forced: Forced, qty: int = 10):
    frames = dict(minute_frames(1))
    clock = SimClock(et(D1, "09:40", 7))
    data = HistoricalData(frames, clock)
    sim = Venue(data.history, clock)
    b = FaultyBroker(sim, 1, NO_FAULTS, forced=forced)
    seen: list[dict] = []
    b.on_action = seen.append
    b.advance(pd.Timestamp(et(D1, "09:39")))
    b.submit(OrderRequest("B", "buy", qty, "market", "day", "kb1-s-B-20260803-buy-1"))
    b.advance(pd.Timestamp(et(D1, "09:40")))
    clock.set(et(D2, "09:30", 7))
    b.advance(pd.Timestamp(et(D2, "09:30")))
    return b, sim, data, seen


def test_the_venue_swaps_the_shares_at_the_ratio_and_pays_the_fraction_in_cash():
    b, sim, data, seen = venue(Forced("ca_stock_merger", f"B|{D2}", "BQ:0.35"))
    assert "B" not in sim.pos and sim.pos["BQ"]["qty"] == 3  # 10 x 0.35 = 3.5: three whole shares
    assert [(a["kind"], a["symbol"], a["new_symbol"], a["ratio"]) for a in seen] == [("stock_merger", "B", "BQ", 0.35)]
    cash = [a for a in sim.non_trade if a["activity_type"] == "MA" and a["qty"] == "0"]
    assert len(cash) == 1 and float(cash[0]["net_amount"]) > 0
    assert data.history.last_close("BQ", et(D2, "09:40")) is not None, "the venue trades the acquirer"
    with pytest.raises(BrokerError):
        b.submit(OrderRequest("B", "buy", 1, "market", "day", "kb1-s-B-20260804-buy-1"))
    assert "ca_stock_merger" not in CA_FAULTS and not hasattr(DEFAULT_FAULTS, "ca_stock_merger")  # never drawn


def test_alpacas_stock_merger_record_is_read_with_its_share_ratio():
    rows = {"corporate_actions": {"stock_mergers": [
        {"id": "m1", "acquirer_symbol": "bq", "acquirer_rate": "0.35", "acquiree_symbol": "b", "acquiree_rate": "1",
         "effective_date": "2026-08-04"},
        {"id": "m2", "acquirer_symbol": "X", "acquiree_symbol": "Y", "effective_date": "2026-08-04"}]}}
    assert parse_links(rows) == [Link("stock_merger", "B", "BQ", "2026-08-04", 0.35, "alpaca-ca:m1"),
                                 Link("stock_merger", "Y", "X", "2026-08-04", None, "alpaca-ca:m2")]


SCENARIO = quiet_in(SUMMER, {D1: ("B",), D3: ("C",)}, forced=(Forced("ca_stock_merger", f"B|{D2}", "BQ:0.35"),))


def test_a_share_for_share_merger_ends_with_the_books_equal_to_the_venue():
    """B is bought on D1 and acquired for BQ shares before D2's open. The ledger adopts the swap (and the cash in
    lieu), every invariant holds on every pass (the books equal the venue, no foreign position, no drift halt), and
    D3's decision (C only) sells the BQ shares in its window as decided."""
    res = run(SCENARIO)
    assert res.ok, res.report()
    assert res.stats["corporate_actions"] == ["stock_merger"] and res.stats["tick_errors"] == 0
    adopted = [t for t in res.trace if " stock_merger " in t and "new_symbol=BQ" in t]
    assert len(adopted) == 1 and "qty=8.0" in adopted[0], res.report()  # 23 x 0.35 = 8.05: eight whole shares
    assert float(adopted[0].split("cash=")[1]) > 0  # and the 0.05 share's cash in lieu
    day = D3.replace("-", "")
    sold = [t for t in res.trace if "om_intent" in t and "-BQ-" in t and "side=sell" in t]
    assert len(sold) == 1 and day in sold[0], sold
    assert any("om_intent" in t and "-C-" in t and "side=buy" in t and day in t for t in res.trace)


def test_without_the_adoption_the_merger_leaves_the_books_apart_from_the_venue(monkeypatch):
    """The teeth: the same scenario with the adoption switched off breaks an invariant."""
    from kaibot.engine import corporate

    monkeypatch.setattr(corporate.CorporateActions, "_book_stock_merger", lambda self, *a, **k: False)
    res = run(SCENARIO)
    assert not res.ok and res.stats["corporate_actions"] == ["stock_merger"], res.report()
