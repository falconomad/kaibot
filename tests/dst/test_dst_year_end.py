"""Audit 3, T-11 (M25 11.6, #863): the year-end weeks in the deterministic simulation.

    christmas              Mon 21 Dec 2026 the evening; Tue 22, Wed 23 regular; Thu 24 Dec closes at 13:00 ET (send
                           window 12:50-12:57); Fri 25 Dec closed; the next session Mon 28 Dec
    christmas_no_calendar  the same, and on 24 Dec the broker's calendar is down from 09:31 to 16:30 ET: the day's
                           close comes from the engine's local table (live_daily.LOCAL_EARLY_CLOSES, #733)
    new_year               Tue 29 Dec the evening; Wed 30, Thu 31 Dec regular; Fri 1 Jan 2027 closed; Mon 4 Jan 2027
                           the last session (the evening of 31 Dec decides for a session of the next year); its
                           minute and daily history crosses 24 and 25 Dec

A quarter of the non-summer seeds draw one of them (`world.week_of`, their own draw: a summer seed stays).
"""

from __future__ import annotations

from datetime import datetime

import pytest
from scenarios import calendar_fallback_regular_close, quiet_in
from world import CHRISTMAS, CHRISTMAS_NO_CALENDAR, NEW_YEAR, NY, World, run_seed, trading_days, week_of


def market_orders(w: World) -> list[tuple[str, str, str]]:
    """(symbol, side, New York "YYYY-MM-DD HH:MM") of the run's market orders."""
    out = []
    for o in w.sim.orders.values():
        if o["type"] == "market" and str(o.get("client_order_id") or "").startswith("kb"):
            t = datetime.fromisoformat(str(o["created_at"])).astimezone(NY)
            out.append((o["symbol"], o["side"], f"{t:%Y-%m-%d %H:%M}"))
    return sorted(out, key=lambda x: x[2])


@pytest.mark.parametrize("week", [CHRISTMAS, CHRISTMAS_NO_CALENDAR], ids=lambda w: w.name)
def test_christmas_eve_sends_inside_its_1250_to_1257_window(week):
    """23 Dec buys B; the decision for 24 Dec sells B and buys C: both orders leave inside 12:50-12:57 ET, before the
    13:00 close, also with the calendar unreadable that day; nothing is sent on 25 Dec."""
    w = World(quiet_in(week, {"2026-12-23": ("B",), "2026-12-24": ("C",)}))
    res = w.run()
    assert res.ok, res.report()
    eve = [(s, side, t) for s, side, t in market_orders(w) if t.startswith("2026-12-24")]
    assert {(s, side) for s, side, _ in eve} == {("B", "sell"), ("C", "buy")}, eve
    assert all("12:50" <= t[11:] < "12:57" for _, _, t in eve), eve
    assert not any(t.startswith("2026-12-25") for _, _, t in market_orders(w))
    if week is CHRISTMAS_NO_CALENDAR:
        assert any("calendar goes down" in t for t in res.trace)


def test_christmas_eve_with_the_regular_close_taken_misses_its_window(monkeypatch):
    """The teeth: #733's fallback taken away. With the calendar down on 24 Dec the engine takes 16:00 for the close,
    waits for 15:50, and the decision misses the 12:50-12:57 window (invariant 11)."""
    calendar_fallback_regular_close(monkeypatch)
    res = World(quiet_in(CHRISTMAS_NO_CALENDAR, {"2026-12-23": ("B",), "2026-12-24": ("C",)})).run()
    assert any("invariant 11: the decision for 2026-12-24 was not sent in its window (12:50-12:57 ET; the session "
               "closes at 13:00)" in v for v in res.violations), res.report()


def test_the_year_change_trades_on_31_december_and_4_january():
    """30 Dec buys B; the evening of 31 Dec decides for 4 Jan 2027 (sell B, buy C): nothing on the holiday of 1 Jan,
    the orders of 4 Jan inside 15:50-15:57."""
    w = World(quiet_in(NEW_YEAR, {"2026-12-30": ("B",), "2027-01-04": ("C",)}))
    res = w.run()
    assert res.ok, res.report()
    orders = market_orders(w)
    assert ("B", "buy") in {(s, side) for s, side, t in orders if t.startswith("2026-12-30")}, orders
    jan4 = [(s, side, t) for s, side, t in orders if t.startswith("2027-01-04")]
    assert {(s, side) for s, side, _ in jan4} == {("B", "sell"), ("C", "buy")}, orders
    assert all("15:50" <= t[11:] < "15:57" for _, _, t in jan4), jan4
    assert not any(t.startswith("2027-01-01") for _, _, t in orders), orders
    assert any(" md_decision " in t and "fill_session=2027-01-04" in t for t in res.trace), res.report()


def test_the_year_end_calendars():
    assert "2026-12-25" not in trading_days(CHRISTMAS) and "2027-01-01" not in trading_days(NEW_YEAR)
    assert "2026-12-25" not in trading_days(NEW_YEAR) and "2026-12-24" in trading_days(NEW_YEAR)
    w = World(quiet_in(NEW_YEAR, {}))
    try:
        assert w.sim.calendar("2026-12-24")["close"] == "13:00" and w.sim.calendar("2027-01-01") is None
    finally:
        import shutil

        shutil.rmtree(w.root, ignore_errors=True)


@pytest.mark.parametrize("week", [CHRISTMAS, CHRISTMAS_NO_CALENDAR, NEW_YEAR], ids=lambda w: w.name)
def test_seeds_reach_each_year_end_week(week):
    """The done-when: seeds reach each week (of the dst workflow's 200 per-PR seeds), and the first such seed holds
    every invariant."""
    seeds = [s for s in range(1, 201) if week_of(s) is week]
    assert len(seeds) >= 5, seeds
    res = run_seed(seeds[0])
    assert res.scenario.week is week and res.scenario.book_loop
    assert res.ok, res.report()
