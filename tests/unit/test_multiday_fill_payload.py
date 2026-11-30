"""Audit 3, W-7 (#884): the `multi_day_fill` event carries the broker's own fill time (`ts`, the activity's
transaction_time) and the order's purpose, so Activity shows when the broker filled a stock (not when the engine booked
it) and names a fail-safe stop's fill as one (kb_tape, migration 0056). Display only: the ledger's `fill` entry is
unchanged, and an absent time is left out rather than sent as null."""

from __future__ import annotations

from types import SimpleNamespace

from kaibot.engine.live_daily import LiveDaily
from kaibot.engine.orders import Fill


def _on_fill(f: Fill) -> tuple[list[dict], list[tuple[str, dict]]]:
    booked: list[dict] = []
    events: list[tuple[str, dict]] = []
    me = SimpleNamespace(om=SimpleNamespace(run_id=7), account=SimpleNamespace(book_fill=booked.append),
                         event=lambda name, body: events.append((name, body)))
    LiveDaily._on_fill(me, f, SimpleNamespace(session="2026-11-18"))
    return booked, events


def test_the_fill_event_carries_the_brokers_time_and_the_purpose():
    f = Fill(coid="kb7-trend_momentum-APA-20261118-target-1", activity="20261118::a1", strategy="trend_momentum",
             symbol="APA", side="buy", qty=26.0, px=45.54, fees=0.0, ts="2026-11-18T20:59:55Z", purpose="target")
    booked, events = _on_fill(f)
    assert events == [("multi_day_fill", {"strategy": "trend_momentum", "symbol": "APA", "side": "buy", "qty": 26.0,
                                          "px": 45.54, "coid": f.coid, "ts": "2026-11-18T20:59:55Z",
                                          "purpose": "target"})]
    assert booked[0]["ts"] == "2026-11-18T20:59:55Z" and booked[0]["purpose"] == "target"  # the ledger as before


def test_a_fail_safe_stops_fill_says_stop_and_a_missing_time_is_left_out():
    f = Fill(coid="kbdm-trend_momentum-TMO-20261130-dmstop.g1", activity="a2", strategy="trend_momentum",
             symbol="TMO", side="sell", qty=4.0, px=615.1, fees=0.01, ts=None, purpose="stop")
    _, events = _on_fill(f)
    (_, body), = events
    assert body["purpose"] == "stop" and "ts" not in body
