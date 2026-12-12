"""Fourth audit E-2 (#1193) and E-11 (#1195) in the deterministic world (tests/dst): a send pass that a slow venue
stretches past the window stops at the window's end, says so once, and carries what it did not send; a due sale
that never went out in the window raises one alarm. The planted-bug proof of E-2 is the scenario
"slow venue at the window's end" in tests/dst/scenarios.py (FINDINGS)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "dst"))

from scenarios import FINDINGS, quiet  # noqa: E402
from world import D1, D2, NY, Outage, World, et  # noqa: E402


def events(w, name, step=None):
    return [r for r in w.replica.tables.get("event", []) if r.get("type") == name
            and (step is None or (r.get("detail") or r.get("payload") or {}).get("step") == step)]


def detail(r):
    return r.get("detail") or r.get("payload") or {}


def kb_orders(w, side=None):
    return [o for o in w.sim.orders.values() if str(o.get("client_order_id") or "").startswith("kb")
            and (side is None or o["side"] == side) and o.get("type") == "market"]


def test_a_slow_pass_stops_at_the_window_says_so_once_and_carries_the_buy():
    scenario = FINDINGS["slow venue at the window's end"][0]
    w = World(scenario)
    res = w.run()
    assert res.ok, res.report()
    for o in kb_orders(w):
        t = o["submitted_at"] if not isinstance(o["submitted_at"], str) else None
        assert t is None or t.astimezone(NY).strftime("%H:%M:%S") < "15:57:00" or t.astimezone(NY).day != 3
    said = events(w, "multi_day_error", "send_window_over")
    assert len(said) == 1 and detail(said[0])["buys"] == 1 and detail(said[0])["symbols"] == ["D"]
    d_buys = [o for o in kb_orders(w, "buy") if o["symbol"] == "D"]
    assert d_buys and all(f"-{D1.replace('-', '')}-" not in o["client_order_id"] for o in d_buys), \
        "D's buy left on D1 after the window, or was never carried"


def test_a_due_sale_the_engine_never_sent_raises_one_alarm():
    """E-11: D1 buys B, D2's decision sells it, and the engine is paused over D2's whole window."""
    w = World(quiet({D1: ("B",), D2: ()}, outages=(Outage(et(D2, "15:45"), 20, kill=False),)))
    res = w.run()
    assert res.ok, res.report()
    alarm = events(w, "multi_day_error", "sale_unsent")
    assert len(alarm) == 1 and detail(alarm[0])["session"] == D2
    assert [x[1] for x in detail(alarm[0])["sales"]] == ["B"]


def test_no_alarm_when_the_sale_went_out():
    w = World(quiet({D1: ("B",), D2: ()}))
    res = w.run()
    assert res.ok, res.report()
    assert not events(w, "multi_day_error", "sale_unsent")
    assert not events(w, "multi_day_error", "send_window_over")
