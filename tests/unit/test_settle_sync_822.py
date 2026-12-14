"""#822 (soak 3 Dec, seed 797259961, march_gap, the book loop): "Flatten and stop" at 15:52, right after the 15:50
send. Its cancel found the buy of D filled at the venue (`settling`: finished, its fill not booked) and no order of
the path was open any more. `LiveDaily._sync` let the `settle` read through every SETTLE_EVERY (1 min), but the
next check held every sync before the auction to POLL_EVERY (15 min): the fill was booked only at 15:59, the
flatten's sale missed the close and the run waited for the next session (invariant 14)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from kaibot.engine import live_daily
from kaibot.engine.orders import OrderRecord, St

T0 = datetime(2026, 3, 10, 19, 52, 7, tzinfo=UTC)  # 15:52 ET


def _path(now, *, live=(), settling=()):
    om = SimpleNamespace(live={r.coid: r for r in live}, settling={r.coid: r for r in settling}, syncs=0,
                         watching=lambda: False)
    om.sync = lambda: setattr(om, "syncs", om.syncs + 1) or []
    noop = lambda *a, **k: None  # noqa: E731
    me = SimpleNamespace(_manager=lambda: om, now=lambda: now[0], _synced=T0, _report_unfilled=noop,
                         _report_refused=noop, _adopt_filled_stops=noop, _book_failsafe_closes=noop, _prune=noop,
                         _cancel_due=noop, _retry_gone=noop)
    return me, om


def _filled_unbooked():
    return OrderRecord(coid="kb1-trend_momentum-D-20260310-buy-1", strategy="trend_momentum", symbol="D", side="buy",
                       qty=15, state=St.FILLED, cum=15.0, booked=0.0, created=(T0 - timedelta(minutes=1)).isoformat())


def test_a_finished_order_whose_fill_is_not_booked_is_read_every_minute_before_the_auction():
    now = [T0 + timedelta(minutes=1)]
    me, om = _path(now, settling=[_filled_unbooked()])
    live_daily.LiveDaily._sync(me, False)
    assert om.syncs == 1, "the settle read waited for POLL_EVERY (15 min): the fill was booked at 15:59"
    now[0] += timedelta(seconds=30)
    live_daily.LiveDaily._sync(me, False)
    assert om.syncs == 1  # still at most every SETTLE_EVERY


def test_nothing_open_and_nothing_settling_reads_nothing():
    now = [T0 + timedelta(minutes=1)]
    me, om = _path(now)
    live_daily.LiveDaily._sync(me, False)
    assert om.syncs == 0
