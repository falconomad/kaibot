"""The sessions' days and hours for the daily path: NYSE's close times from a local table and its session days by rule,
used while the broker's calendar cannot be read, and the reading of the broker's own calendar rows. Functions of a date
(and of the `calendar` they are given): no engine state. Moved out of engine/live_daily.py unchanged, which imports the
names it uses and re-exports the rest; this module never imports live_daily."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta

from kaibot.engine.execution import NY, REGULAR_CLOSE

log = logging.getLogger("kaibot.engine.daily")

# QA-Ops audit (25 Nov 2026): the send window's fallback when the broker's calendar cannot be read. NYSE's early
# closes (13:00 ET) as NYSE Group announced them for 2026-2028 (23 Dec 2025), the same rows as the dead-man's table
# (migrations/0017_deadman_early_close.sql; tests check the two agree and match kaibot.ingest.nyse_sessions). A day
# in LOCAL_CLOSE_YEARS that is not listed closes at 16:00. Extend it every year with that table and
# config/macro_calendar.yaml. A day outside those years, with the calendar unreadable, is taken as a possible early
# close: the send window is UNKNOWN_CLOSE's (12:50-12:57 ET), so nothing is ever sent after an early close, and a
# `multi_day_close_unknown` event says so once per session.
LOCAL_EARLY_CLOSES: dict[date, time] = {
    date(2026, 11, 27): time(13, 0),  # the day after Thanksgiving
    date(2026, 12, 24): time(13, 0),  # Christmas Eve
    date(2027, 11, 26): time(13, 0),  # the day after Thanksgiving (24 Dec 2027 is the Christmas holiday)
    date(2028, 7, 3): time(13, 0),    # the day before Independence Day
    date(2028, 11, 24): time(13, 0),  # the day after Thanksgiving
}
LOCAL_CLOSE_YEARS = range(2026, 2029)
UNKNOWN_CLOSE = time(13, 0)  # the earliest close a regular session has


def local_close(day: date) -> time | None:
    """The session's close from the local table (LOCAL_EARLY_CLOSES), or None for a day outside its years."""
    if day.year not in LOCAL_CLOSE_YEARS:
        return None
    return LOCAL_EARLY_CLOSES.get(day, REGULAR_CLOSE)


# #746: the local session calendar beside LOCAL_EARLY_CLOSES, for the two other reads of the broker's calendar that
# stopped a session's send while it was down: the sessions around the day (`sessions_from_calendar`: the plan's
# previous session) and the day's start (`Engine._start_day`: its open and length). The days are NYSE's rules
# (kaibot.ingest.nyse_sessions, offline), only for LOCAL_CLOSE_YEARS, the years whose closes the local table holds:
# outside them there is no local calendar and a failed read raises as before (nothing is sent). It is used only when
# the broker's read raises; an answer of the broker (also "closed") always wins, and a local answer is never cached.
LOCAL_OPEN = time(9, 30)


def local_session(day: date) -> bool | None:
    """Whether `day` is a regular NYSE session by the local calendar, or None outside LOCAL_CLOSE_YEARS."""
    if day.year not in LOCAL_CLOSE_YEARS:
        return None
    from kaibot.ingest import nyse_sessions

    return nyse_sessions.is_session(day)


def local_hours(day: date) -> tuple[datetime, int] | None:
    """(the open as a UTC datetime, the regular session's minutes) of `day` by the local calendar, as
    engine/clock.session_minutes gives them from a broker's row; None when the local calendar has no session that
    day (closed, or outside LOCAL_CLOSE_YEARS)."""
    close = local_close(day)
    if not local_session(day) or close is None:
        return None
    o, c = datetime.combine(day, LOCAL_OPEN, NY), datetime.combine(day, close, NY)
    return o.astimezone(UTC), int((c - o).total_seconds() // 60)


def sessions_from_calendar(calendar: Callable[[str], dict | None],
                           on_local: Callable[[date, str], None] | None = None) -> tuple[Callable[[date], date],
                                                                                         Callable[[date], date]]:
    """next_session / prev_session from the broker's calendar (Alpaca: GET /v2/calendar), cached.
    #746: a day whose read raises is answered by the local calendar (`local_session`), not cached (the broker is read
    again at the next call), and `on_local(day, error)` is told (the engine journals it once per session); a day
    outside the local calendar's years raises as before."""
    cache: dict[str, bool] = {}

    def trades(d: date) -> bool:
        k = str(d)
        if k in cache:
            return cache[k]
        try:
            ans = calendar(k) is not None
        except Exception as e:
            local = local_session(d)
            if local is None:
                raise
            if on_local is not None:
                try:  # the note must never be what stops the send
                    on_local(d, f"{type(e).__name__}: {e}"[:160])
                except Exception:
                    log.exception("calendar fallback note not written")
            return local
        cache[k] = ans
        return ans

    def step(d: date, sign: int) -> date:
        for n in range(1, 11):
            x = d + timedelta(days=sign * n)
            if trades(x):
                return x
        raise RuntimeError(f"no session within ten days of {d}")

    return (lambda d: step(d, 1)), (lambda d: step(d, -1))


def calendar_close(cal: dict | None) -> time | None:
    """The close of a session from the broker's calendar row (Alpaca: "16:00" or "13:00")."""
    v = str((cal or {}).get("close") or "")
    try:
        hh, mm = v.replace(":", "")[:2], v.replace(":", "")[2:4]
        return time(int(hh), int(mm))
    except ValueError:
        return None


def engine_close(cal: dict | None, day: date) -> time:
    """The live engine's session close: the broker's calendar row's close. QA-Ops audit (25 Nov 2026): a missing row
    or close is a failed read (it raises), so LiveDaily falls back to its local calendar instead of 16:00."""
    close = calendar_close(cal)
    if close is None:
        raise ValueError(f"the broker's calendar has no close for {day}")
    return close
