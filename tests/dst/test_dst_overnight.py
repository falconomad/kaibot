"""23/5 overnight trading (owner, 6 Dec 2026; hardening loop "23/5 overnight trading", item 4 of the brief): the
deterministic simulation with the prints the SIP carries outside the regular session since Sun 6 Dec 2026 21:00 ET
(Nasdaq, NYSE Arca, Cboe EDGX, MEMX and 24X: Sunday to Thursday, 21:00-04:00 ET), plus the pre-market and the
after-hours, in the minute bars the engine and the venue read (`world.with_extended_prints`).

Each extended print is several percent away from the session (an overnight slump, a pre-market and after-hours jump)
and heavy, so a reader that takes one for a session's price is caught: the session's official close and SPY return
(invariant 13: the daily bar's close is the regular session's last print), an order that trades outside its window
(invariant 9), the ledger against the venue (invariants 1, 7, 7b). The weeks: the summer one, Thanksgiving (an early
close: its after-hours start at 13:00) and the two in which New York changes its clocks (the overnight session's
21:00 ET moves against UTC inside the run; its Sunday-evening prints carry a date that has no session).
"""

from __future__ import annotations

import shutil
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest
from world import (
    MARCH_GAP,
    NY,
    OCTOBER_GAP,
    SUMMER,
    THANKSGIVING,
    Scenario,
    Venue,
    daily_from,
    minute_frames,
    regular_only,
    run_scenario,
    trading_days,
    with_extended_prints,
)

from kaibot.engine.clock import SimClock
from kaibot.engine.official_close import DailyCloses
from kaibot.replay.history import BarHistory, HistoricalData

WEEKS = (SUMMER, THANKSGIVING, MARCH_GAP, OCTOBER_GAP)


def test_extended_prints_leave_the_regular_minutes_alone():
    """The overnight, pre-market and after-hours prints are added around the session; the session's own minutes are
    exactly the plain world's, and a Monday's overnight prints start on Sunday evening (a date with no session)."""
    plain = minute_frames(3, MARCH_GAP)
    ext = with_extended_prints(plain, MARCH_GAP)
    for s in plain:
        want = plain[s].reset_index(drop=True)
        pd.testing.assert_frame_equal(regular_only(ext[s], MARCH_GAP), want, check_dtype=False)
        assert len(ext[s]) > len(plain[s])
    wall = pd.to_datetime(ext["SPY"]["ts"], utc=True).dt.tz_convert(NY)
    assert (wall.dt.day_of_week == 6).any()  # Sunday 21:00 ET onwards: the overnight session before Monday
    assert ((wall.dt.hour >= 21) | (wall.dt.hour < 4)).any()
    # 8 Mar 2026: New York moves to summer time, so Sunday 21:00 ET is 01:00 UTC on Monday, not 02:00
    assert pd.Timestamp("2026-03-09 01:00", tz="UTC") in set(pd.to_datetime(ext["SPY"]["ts"], utc=True))


@pytest.mark.parametrize("week", WEEKS, ids=lambda w: w.name)
def test_daily_bars_and_official_closes_ignore_extended_prints(week):
    """The simulated feed's daily bar (what `DailyCloses`, the previous close and the ticker checks read) is the
    regular session's: its close is the session's last regular print, never an after-hours or overnight one, and no
    daily bar is made for a date with only overnight prints (Sunday)."""
    plain = minute_frames(5, week)
    ext = with_extended_prints(plain, week)
    days = trading_days(week)
    end = pd.Timestamp(f"{days[-1]} 23:59", tz=NY).tz_convert("UTC").to_pydatetime()
    start = pd.Timestamp(f"{days[0]}", tz=NY).tz_convert("UTC").to_pydatetime() - pd.Timedelta(days=3)
    clock = SimClock(end)
    closes = dict(week.closes)
    a = HistoricalData(plain, clock, closes=closes).bars(["SPY", "B"], start, end, feed="sip", timeframe="1Day")
    b = HistoricalData(ext, clock, closes=closes).bars(["SPY", "B"], start, end, feed="sip", timeframe="1Day")
    for s in ("SPY", "B"):
        pd.testing.assert_frame_equal(a[s], b[s], check_dtype=False)
        got = {str(pd.Timestamp(t).tz_convert(NY).date()) for t in b[s]["ts"]}
        assert got == set(days)
    want = daily_from(plain, week)
    got = DailyCloses(HistoricalData(ext, clock, closes=closes))(["SPY"], pd.Timestamp(days[0]).date(),
                                                      pd.Timestamp(days[-1]).date(), end)["SPY"]
    spy = want.col("SPY")
    for d, px in got.items():
        assert px == pytest.approx(float(want.raw_c[want.index_of(d), spy]), rel=1e-12)
    np.testing.assert_allclose(daily_from(ext, week).raw_c, want.raw_c)


@pytest.mark.parametrize("seed", (1, 2, 3, 7))
@pytest.mark.parametrize("week", WEEKS, ids=lambda w: w.name)
def test_seed_with_overnight_prints(seed, week, tmp_path):
    """Whole engine sessions (the live process's engine) on minute bars with 23/5 prints: every invariant holds."""
    s = replace(Scenario.from_seed(seed, week=week), overnight=True)
    res = run_scenario(s, tmp_path / "w")
    shutil.rmtree(tmp_path / "w", ignore_errors=True)
    assert res.ok, res.report()


@pytest.mark.parametrize("week", WEEKS, ids=lambda w: w.name)
def test_the_venue_marks_positions_at_the_regular_session_only(week):
    """23/5: between two sessions the simulated account is marked at the last session's last regular print, as
    with no extended prints at all, whatever the pre-market, after-hours and overnight print (6-8% away)."""
    plain = minute_frames(5, week)
    ext = with_extended_prints(plain, week)
    days = trading_days(week)
    calendar = {d: ("09:30", week.close(d)) for d in days}
    seen = []
    for d in days[-3:]:
        for hhmm in ("03:00", "08:00", "12:00", "17:30", "23:00"):
            now = pd.Timestamp(f"{d} {hhmm}", tz=NY).tz_convert("UTC").to_pydatetime()
            got = []
            for frames in (plain, ext):
                v = Venue(BarHistory(frames), SimClock(now), calendar=calendar)
                v.pos["B"] = {"symbol": "B", "qty": "10", "avg_entry_price": "1.0"}
                got.append((v.account()["equity"], v.positions()["B"]["current_price"]))
            assert got[0] == got[1], (d, hhmm, got)
            seen.append(got[1])
    assert len(set(seen)) > 1  # the marks move with the sessions
