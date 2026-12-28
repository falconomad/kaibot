"""Long test of 28 Dec 2026 (run 52392189645 on main 04299cf7): two failing seeds of 1,476. Both also fail on the
release before it (ac7bbf64), so neither came with that merge.

1. Seed 913289748, an engine fault: a buy whose submit had no answer was called lost; the venue had it, filled it and
   listed the fill a day late, after a newer fill was booked. The read of the fills begins ten minutes before the last
   booked one, so the late fill was never read and the shares stayed out of the book (`OrderManager._late_lost`; the
   unit tests are in tests/unit/test_lost_order_late_fill.py).
2. Seed 913389801, the checker's: "Flatten and stop" at 15:54 while the journal's disk failed from 15:50 to 16:00. No
   order goes out before its intent is journalled, so no pass could sell by the close. Excused only when one failure
   covers every minute from the press to the close (`Checker.disk_failed_through`); the next open must sell it.
"""

from __future__ import annotations

from datetime import timedelta

from scenarios import quiet_in
from world import MARCH_GAP, SUMMER, Checker, World, et, run_seed

from kaibot.engine.orders import OrderManager

_, D1, D2, _, _ = MARCH_GAP.days


def test_a_lost_buys_fill_listed_a_day_late_is_booked():
    res = run_seed(913289748, week=SUMMER, book_loop=True, liveness=True)
    assert res.ok, res.report()


def test_without_the_longer_read_the_fill_stays_unbooked(monkeypatch):
    """The teeth: old fills of a watched order left out again, as before."""
    monkeypatch.setattr(OrderManager, "_late_lost", lambda self, rows, before: (
        [a for a in rows if a["transaction_time"] >= before.isoformat() or str(a.get("order_id")) in self.by_id],
        set()))
    res = run_seed(913289748, week=SUMMER, book_loop=True, liveness=True)
    assert any("executions are not booked" in v for v in res.violations), res.report()


def test_a_flatten_whose_every_minute_the_disk_failed_waits():
    res = run_seed(913389801, book_loop=True)
    assert res.ok, res.report()


def test_not_excused_it_fails_invariant_14(monkeypatch):
    monkeypatch.setattr(Checker, "disk_failed_through", lambda self, start, until: False)
    res = run_seed(913389801, book_loop=True)
    assert any(v.startswith("invariant 14:") for v in res.violations), res.report()


def test_the_next_open_sells_what_the_disk_held(tmp_path):
    """The disk fails from before the press to the close: the run stays open that night and ends the next session with
    nothing held (the end state is judged there, no excuse)."""
    close = et(D2, "16:00")
    w = World(quiet_in(MARCH_GAP, {D1: ("B",)}, lease=True, flatten=close - timedelta(minutes=8),
                       host=(("journal_fail", close - timedelta(minutes=12), close),)), tmp_path / "w")
    res = w.run()
    assert res.ok, res.report()
    assert any("the journal's disk failed from press to close" in t for t in res.trace), res.report()
    assert not {s for s, p in w.sim.pos.items() if abs(float(p.get("qty") or 0.0)) > 1e-9}


def test_a_minute_with_a_working_disk_is_judged():
    class W:
        journal_fails = [(et(D2, "15:50"), et(D2, "15:59"))]
    c = Checker.__new__(Checker)
    c.w = W()
    assert not c.disk_failed_through(et(D2, "15:54"), et(D2, "16:00"))
    assert not c.disk_failed_through(et(D2, "15:49"), et(D2, "15:59"))
    assert c.disk_failed_through(et(D2, "15:50"), et(D2, "15:59"))
