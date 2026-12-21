"""Audit 6, E36-2 (#1539) and E36-7 (#1544): the fail-safes' protection matches the rule, and no fail-safe sells the
multi-day book because the book cannot be read.

E36-2: the live rule (trend_momentum) is pre-registered without a protective stop, yet whenever the heartbeat was
older than 90 s the watchdog put a GTC stop 10% below the last price on every holding, and the engine cancelled such
stops only inside the 15:50-15:57 send window (and only before that session's send was done): a stop placed during a
two-minute stall at 15:53 rested overnight or over a weekend. Now (backend-quant's choice, see the PR) a fail-safe
places a stop only on a sleeve whose rule has one (`failsafe.wants_stop`), and the engine cancels a fail-safe stop on
a rule without stops at its first sync after it ticks again, at any time of day.

E36-7: with the intraday path off, the watchdog's close-minus-5 pass sold every position no multi-day sleeve
explained, and with the book unreadable that was the whole multi-day book. Now it sells nothing then and lists the
shares in its alarm.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from test_live_daily_engine import DailyAccount, SellsB, _book_b

from kaibot.engine import failsafe
from kaibot.engine import live_daily as ld
from kaibot.engine.watchdog import Watchdog

NOW = datetime(2026, 12, 17, 15, 0, tzinfo=UTC)  # 10:00 ET, the market open
FLATTEN = datetime(2026, 12, 17, 20, 55, 30, tzinfo=UTC)  # 15:55:30 ET, the close minus 5 minutes
POSITIONS = {"AAPL": {"qty": "40", "current_price": "200"}, "MSFT": {"qty": "20", "current_price": "400"}}


class Broker:
    def __init__(self):
        self.sent, self.closed = [], []

    def clock(self):
        return {"is_open": True, "next_close": "2026-12-17T21:00:00+00:00", "next_open": None}

    def positions(self):
        return {k: dict(v) for k, v in POSITIONS.items() if k not in self.closed}

    def open_orders(self):
        return []

    def calendar(self, d):
        return {"close": "16:00"}

    def order_by_client_id(self, c):
        return None

    def activities(self, after=None, types=()):
        return []

    def submit(self, req):
        self.sent.append(req)
        return {"id": f"o{len(self.sent)}"}

    def close_position(self, sym):
        self.closed.append(sym)
        return {"id": f"c-{sym}"}


class Store:
    def __init__(self, ts="2026-12-17T14:57:00+00:00"):
        self.events, self.ts = [], ts

    def select(self, t, p):
        return [{"ts": self.ts}]

    def heartbeat(self, *a):
        pass

    def event(self, k, d):
        self.events.append((k, d))

    def insert(self, *a, **k):
        pass


def _book(*sleeves, source="journal"):
    return lambda: failsafe.BookView([failsafe.SleeveView(*s) for s in sleeves], source, 7)


TM_BOOK = (("trend_momentum", "AAPL", 40), ("trend_momentum", "MSFT", 20))


# ---------------------------------------------------------------- E36-2: protection matches the rule


def test_e36_2_a_stale_heartbeat_places_no_stop_on_a_rule_without_stops():
    b = Broker()
    out = Watchdog(b, Store(), now=lambda: NOW, book=_book(*TM_BOOK), intraday=False).step()
    assert out["state"] == "engine_stale"
    assert b.sent == [], "trend_momentum's pre-registration has no stop: the watchdog places none"
    assert out["multi_day"] == {"AAPL": 40.0, "MSFT": 20.0}, "its shares still count as multi-day"


def test_e36_2_the_plan_has_no_stop_and_no_alarm_for_a_rule_without_stops():
    p = failsafe.plan(POSITIONS, [], _book(*TM_BOOK)(), flatten=False)
    assert p.stops == [] and p.unprotected == {} and p.alarms == []
    assert ld.exit_kind("trend_momentum") == "target_list" and not failsafe.wants_stop("trend_momentum~reg60")


def test_e36_2_a_rule_with_a_pre_registered_stop_still_gets_its_emergency_stop(monkeypatch):
    monkeypatch.setitem(failsafe.PREREG_STOP_ATR, "trend_momentum", 3.0)
    assert ld.PREREG_STOP_ATR is failsafe.PREREG_STOP_ATR, "one table: live_daily re-exports the fail-safes'"
    p = failsafe.plan(POSITIONS, [], _book(*TM_BOOK)(), flatten=False)
    assert sorted((s.symbol, s.qty, s.stop) for s in p.stops) == [("AAPL", 40, 180.0), ("MSFT", 20, 360.0)]


def daily_account(tmp_path, monkeypatch):
    a = DailyAccount(tmp_path, monkeypatch)
    a.rule = type(a.rule)(SellsB(), a.rule.builder)
    a.eng.daily._rules = lambda r=[a.rule]: r
    return a


@pytest.mark.parametrize("closed", [False, True], ids=["next_open", "after_close"])
def test_e36_2_the_engine_cancels_a_failsafe_stop_of_a_rule_without_stops_outside_the_send_window(
        tmp_path, monkeypatch, closed):
    """A stop the watchdog or the dead-man left on B (the engine stalled after its send) is cancelled at the next
    sync: after the close, or in the first minutes of the next session, not only at 15:50."""
    from kaibot.broker.protocol import OrderRequest

    a = daily_account(tmp_path, monkeypatch)
    px = _book_b(a)
    a.ticks(a.open1, 30, 390)
    a.after_close(a.open1)
    wd = a.broker.submit(OrderRequest("B", "sell", 40, "stop", "gtc", "kbdm-trend_momentum-B-20260803-dmstop.g0",
                                      stop_price=round(px * 0.9, 2)))
    if closed:  # the engine's next closed tick, two minutes later (16:02 ET)
        from datetime import timedelta

        a.clock.t = a.clock.t + timedelta(minutes=2)
        a.eng.tick()
    else:
        a.ticks(a.open2, 0, 3)
    assert a.broker.orders[wd["id"]]["status"] == "canceled", "released at once, any time of day"
    assert any(b["coid"] == wd["client_order_id"] for *_, b in a.eng.journal.entries(kinds=("stop_adopted",)))


# ---------------------------------------------------------------- E36-7: no sale because of an unreadable book


def test_e36_7_the_plan_sells_nothing_when_the_book_is_unknown():
    p = failsafe.plan(POSITIONS, [], None, flatten=True)
    assert p.close == [] and p.sell == []
    assert p.unexplained == {"AAPL": 40.0, "MSFT": 20.0}
    assert any("NOT sold" in a and "book is unknown" in a for a in p.alarms)


def test_e36_7_the_watchdog_flatten_sells_nothing_with_the_book_unreadable():
    def unreadable():
        raise OSError("journal damaged and Supabase unreachable")

    b, st = Broker(), Store(ts="2026-12-17T20:50:00+00:00")
    out = Watchdog(b, st, now=lambda: FLATTEN, book=unreadable, intraday=True).step()
    assert b.closed == [] and b.sent == [], "an unreadable book is never a reason to sell"
    assert out["unexplained"] == {"AAPL": 40.0, "MSFT": 20.0}
    (flat,) = [d for k, d in st.events if k == "watchdog_flatten"]
    assert flat["unexplained"] == {"AAPL": 40.0, "MSFT": 20.0} and flat["closed"] == []


def test_e36_7_with_the_intraday_path_off_shares_the_book_does_not_show_are_kept():
    """The book shows AAPL only; MSFT's 20 shares (a buy the book has not booked yet) are not sold."""
    b, st = Broker(), Store(ts="2026-12-17T20:50:00+00:00")
    out = Watchdog(b, st, now=lambda: FLATTEN, book=_book(TM_BOOK[0]), intraday=False).step()
    assert b.closed == [] and b.sent == []
    assert out["unexplained"] == {"MSFT": 20.0} and out["kept"] == {"AAPL": 40.0}


def test_e36_7_the_intraday_switch_is_read_from_the_profiles_file(monkeypatch):
    import kaibot.risk.profiles as prof

    monkeypatch.setattr(prof, "intraday_enabled", lambda: False)
    assert Watchdog(Broker(), Store()).intraday is False

    def broken():
        raise OSError("no profiles file")

    monkeypatch.setattr(prof, "intraday_enabled", broken)
    assert Watchdog(Broker(), Store()).intraday is False, "unreadable: off (the flatten keeps the shares)"


def test_e36_7_with_the_intraday_path_on_and_the_book_known_the_flatten_is_as_before():
    b, st = Broker(), Store(ts="2026-12-17T20:50:00+00:00")
    out = Watchdog(b, st, now=lambda: FLATTEN, book=_book(TM_BOOK[0]), intraday=True).step()
    assert b.closed == ["MSFT"] and out["kept"] == {"AAPL": 40.0} and "unexplained" not in out
