"""Audit 3 T-11 (#867): the host's own faults, which the fault model lacked (the reach table had no row for them).

The simulation's faults were all at the engine's outside boundaries: the venue, the market data, Supabase. Three
things go wrong on the Mac itself, or at the exchange, that none of them is:

    a failing journal write   the journal's disk fails (full, or an I/O error): every append raises sqlite's
                              "disk I/O error" for a spell, nothing is written
    a backward clock step     the Mac's wall clock steps back (an NTP correction) and the engine lives the same
                              minutes again; the venue's clock and the monotonic clock do not step
    a halted symbol           the exchange halts one stock: no print for a spell, so no fill and a stale quote

`Scenario.host` names them (tests/dst/world.py; hand-written scenarios here, and since audit 6 T-3 (#1684) a share of
the seeds too, `world.seed_events`). Each scenario below runs the live process's loop (book loop, lease, fence) in
the March week, a regular week of four sessions, and must hold every invariant the world checks after every pass
(`Checker`): one working order per decision (3), no buy beyond the target (5), every venue order journalled first (8),
no order outside its window (9), due sales and buys in their window (12), and at the end the book the latest decision
wanted.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from scenarios import quiet_in
from world import MARCH_GAP, World, et

W = MARCH_GAP
_, D1, D2, D3, _ = W.days


def run(plan: dict, host: tuple, tmp_path) -> tuple:
    w = World(quiet_in(W, plan, lease=True, host=host), tmp_path / "w")
    res = w.run()
    return res, w


def orders(w: World, symbol: str, side: str) -> list[dict]:
    return [o for o in w.sim.orders.values() if o["symbol"] == symbol and o["side"] == side]


def filled(w: World, symbol: str, side: str) -> float:
    return sum(float(o.get("filled_qty") or 0) for o in orders(w, symbol, side))


# ---------------------------------------------------------------- a failing journal write
@pytest.mark.parametrize(("start", "end", "why"), [
    ("15:49", "15:53", "the disk fails over the window's first minutes: the buy goes out once it works again"),
    ("15:45", "16:20", "the disk fails over the whole window and the close: the buy waits for the next session"),
    ("16:00", "16:45", "the disk fails while the fills are booked: they are booked when it works again"),
])
def test_a_failing_journal_write(start, end, why, tmp_path):
    res, w = run({D1: ("B",), D2: ("B", "C")}, (("journal_fail", et(D1, start), et(D1, end)),), tmp_path)
    assert res.ok, f"{why}\n{res.report()}"
    assert w.stats.get("journal_write_fails", 0) > 0, "the disk's fault was reached"
    assert len({o["client_order_id"].rsplit("-", 1)[0] for o in orders(w, "B", "buy")}) == 1, "one buy decision"
    assert filled(w, "B", "buy") > 0 and filled(w, "C", "buy") > 0


# ---------------------------------------------------------------- a backward clock step
# The Mac's clock ran fast and NTP steps it back: the engine lives the same minutes again. Outside the send window
# (a clock fast INTO the window sends before the venue's 15:50, which invariant 9 forbids by the venue's clock:
# that is the clock's fault, not a step's)
@pytest.mark.parametrize(("day", "since", "at", "fast", "why"), [
    (D1, "16:05", "16:25", 300, "over the evening decision: the same minutes again, one decision, the same one"),
    (D1, "16:20", "16:40", 600, "over the official close's booking (close + 30 minutes)"),
    (D1, "09:00", "10:15", 3600, "an hour fast in the morning, stepped back an hour: the session goes on"),
    (D2, "23:30", "23:59", 900, "back over midnight: the new day once, then the old one again"),
])
def test_a_backward_clock_step(day, since, at, fast, why, tmp_path):
    res, w = run({D1: ("B",), D2: ("C",)}, (("clock_back", et(day, at), fast, et(day, since)),), tmp_path)
    assert res.ok, f"{why}\n{res.report()}"
    for sym in ("B", "C"):
        buys = {o["client_order_id"].rsplit("-", 1)[0] for o in orders(w, sym, "buy")}
        assert len(buys) == 1, f"one buy decision for {sym}: {sorted(buys)}"
    assert filled(w, "C", "buy") > 0 and filled(w, "B", "sell") == filled(w, "B", "buy")


def test_a_clock_that_stays_slow(tmp_path):
    """#994 (found here, #867): the Mac's clock steps back 150 s inside D1's window and stays slow. The engine keeps
    time by the venue's clock (the monotonic clock confirms it, `Engine._broker_clock`): the next sessions' windows
    and every official close are met, by the venue's clock."""
    res, w = run({D1: ("B",), D2: ("C",)}, (("clock_back", et(D1, "15:52"), 150, None),), tmp_path)
    assert res.ok, res.report()
    assert filled(w, "C", "buy") > 0 and filled(w, "B", "sell") == filled(w, "B", "buy")
    for sym in ("B", "C"):
        buys = {o["client_order_id"].rsplit("-", 1)[0] for o in orders(w, sym, "buy")}
        assert len(buys) == 1, f"one buy decision for {sym}: {sorted(buys)}"


# ---------------------------------------------------------------- a halted symbol
def test_a_halted_stock_that_is_due_for_sale(tmp_path):
    """B is halted from 15:40 on the session its sale is due until the next morning: the sale goes out in its
    window (a sale is never withheld), gets nothing (no print), and goes out again in the next session's window."""
    res, w = run({D1: ("B",), D2: ("C",)}, (("halt", "B", et(D2, "15:40"), et(D3, "09:45")),), tmp_path)
    assert res.ok, res.report()
    sales = orders(w, "B", "sell")
    seen = [(o["client_order_id"], o["status"]) for o in sales]
    assert len(sales) >= 2, f"sent in D2's window and again in D3's: {seen}"
    assert filled(w, "B", "sell") == filled(w, "B", "buy"), "B is sold whole in the end"


def test_a_halted_stock_that_is_due_for_purchase(tmp_path):
    """C is halted over the window of the session it is to be bought in: the pre-send gate withholds the buy (its
    quote is stale), and the next session buys it."""
    res, w = run({D1: ("B", "C")}, (("halt", "C", et(D1, "15:30"), et(D1, "16:00") + timedelta(minutes=30)),),
                 tmp_path)
    assert res.ok, res.report()
    assert filled(w, "B", "buy") > 0
    assert filled(w, "C", "buy") > 0, "bought on a later session"


# ---------------------------------------------------------------- #1201: the trade-halt feed on the send
def test_the_halt_feed_holds_a_due_sale_until_it_resumes_and_skips_a_halted_buy(tmp_path):
    """#1201 (audit 4, E-5), with the engine reading the trade-halt feed (`halt_feed`: the real HaltFeed over a fake
    fetch of the world's halts, never the network). B, held, is halted from 15:49 to 15:53 on D2, the session its
    sale is due: no sale goes out while it is halted, it goes out once B trades again (in the same window) and
    fills. C, to be bought on D2, is halted over D2's whole window: its buy is skipped (one `buy_skipped_halted`)
    and C is bought at a later session."""
    halts = (("halt", "B", et(D2, "15:49"), et(D2, "15:53")),
             ("halt", "C", et(D2, "15:30"), et(D2, "16:00") + timedelta(minutes=30)))
    w = World(quiet_in(W, {D1: ("B",), D2: ("C",)}, lease=True, host=halts, halt_feed=True), tmp_path / "w")
    res = w.run()
    assert res.ok, res.report()
    assert w.halt_fetches, "the engine read the (fake) feed"
    from kaibot.ingest.trade_halts import in_window

    assert all(in_window(t) for t in w.halt_fetches), "only inside the source's window"
    sales = orders(w, "B", "sell")
    assert len(sales) == 1, [(o["client_order_id"], o["submitted_at"]) for o in sales]
    sent = datetime.fromisoformat(sales[0]["submitted_at"])
    assert et(D2, "15:53") <= sent < et(D2, "16:00"), f"sent after B resumed, in D2's window: {sent}"
    assert filled(w, "B", "sell") == filled(w, "B", "buy") > 0, "B is sold whole"
    c = orders(w, "C", "buy")
    assert not [o for o in c if datetime.fromisoformat(o["submitted_at"]) < et(D2, "16:30")], "no buy into the halt"
    assert filled(w, "C", "buy") > 0, "bought at a later session"
    ev = lambda kind: [r["payload"] for r in w.replica.tables.get("event", []) if r.get("type") == kind]  # noqa: E731
    assert [(e["symbol"], e["session"]) for e in ev("sale_held_halted")] == [("B", D2)]
    assert [(e["symbol"], e["session"]) for e in ev("buy_skipped_halted")] == [("C", D2)]


def test_without_the_halt_feed_nothing_reads_it(tmp_path):
    """The default world (and every seed) has no feed: the halt is seen only by its stale quote, as before."""
    res, w = run({D1: ("B",), D2: ("C",)}, (("halt", "B", et(D2, "15:49"), et(D2, "15:53")),), tmp_path)
    assert res.ok, res.report()
    assert not getattr(w, "halt_fetches", [])
    ev = [r for r in w.replica.tables.get("event", []) if r.get("type") in ("sale_held_halted", "buy_skipped_halted")]
    assert not ev
