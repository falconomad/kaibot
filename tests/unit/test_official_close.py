"""Third audit, findings W-1 and W-5: the official close (engine/official_close.py) and its ledger entry
(engine/ledger.py `official_close`). The engine's side is tests/test_w1_official_close.py.

The dashboard showed "SPY, same start $89,563 -5.7%" and "Ahead of the S&P 500 by $5,645.53" after the close of
27 Nov 2026. From SPY's official closes the figures are $91,719.45, -3.45% and $3,489.30.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pandas as pd
import pytest
from w1_fixture import (
    ENGINE_ROWS,
    NY,
    OFFICIAL_PCT,
    POT_27_NOV,
    SESSIONS,
    SPY_17_SEPT_ADJUSTED,
    SPY_CLOSES,
    SPY_DIVIDENDS,
    SPY_SEPT,
    START_CASH,
    Feed,
    et,
)

from kaibot.engine import official_close as oc
from kaibot.engine.clock import SimClock
from kaibot.engine.ledger import LEDGER_KINDS, Ledger

DAYS = {date.fromisoformat(d): c for d, c in SPY_CLOSES.items()}


# ---------------------------------------------------------------- the nine sessions (W-1)
def test_the_nine_sessions_returns_are_the_official_close_to_close_returns():
    """Each session's SPY return from the recorded SIP daily closes, pinned to the audit's table (percent, four
    decimals); none of them is the row the engine had written."""
    got = {s: oc.spy_part("SPY", DAYS, date.fromisoformat(s)) for s in SESSIONS}
    assert {s: round(p["ret"] * 100, 4) for s, p in got.items()} == OFFICIAL_PCT
    assert [p["prev_session"] for p in got.values()] == sorted(SPY_CLOSES)[:-1]  # 27 Nov is measured from 25 Nov
    assert got["2026-11-27"] == {"symbol": "SPY", "close": 728.32, "prev_session": "2026-11-25",
                                 "prev_close": 716.70, "ret": 728.32 / 716.70 - 1}
    for s in SESSIONS:  # the engine's rows were off by 0.07 to 1.11 points a session
        assert 0.06 < abs(ENGINE_ROWS[s] - OFFICIAL_PCT[s]) < 1.12, s


def test_same_start_compounds_to_start_cash_times_last_close_over_first_close_within_a_cent():
    rets = [oc.spy_part("SPY", DAYS, date.fromisoformat(s))["ret"] for s in SESSIONS]
    official = oc.same_start(START_CASH, rets)
    assert abs(official - START_CASH * 728.32 / 754.37) < 0.01
    assert round(official, 2) == 91_719.45 and round((official / START_CASH - 1) * 100, 2) == -3.45
    assert round(POT_27_NOV - official, 2) == 3_489.30  # "Ahead of the S&P 500 by", with the pot as booked
    # what the dashboard showed: the same compounding over the engine's rows (recorded to four decimals of a percent)
    shown = oc.same_start(START_CASH, [ENGINE_ROWS[s] / 100 for s in SESSIONS])
    assert abs(shown - 89_563.22) < 0.5 and abs((POT_27_NOV - shown) - 5_645.53) < 0.5
    assert round(official - shown) == 2_156  # the false statement: 2.27 points of the pot


def test_a_session_without_its_bar_or_the_one_before_it_has_no_return():
    assert oc.spy_part("SPY", DAYS, date(2026, 11, 26)) is None  # Thanksgiving: no session, no bar
    assert oc.spy_part("SPY", DAYS, date(2026, 11, 30)) is None  # not in yet
    assert oc.spy_part("SPY", {date(2026, 11, 16): 739.95}, date(2026, 11, 16)) is None  # nothing to measure from
    assert oc.same_start(100.0, [0.1, None, -0.5]) == pytest.approx(55.0)  # a missing return counts as 0


# ---------------------------------------------------------------- the fund's dividend (ticket 13.1, S-4)
SEPT = {date.fromisoformat(d): c for d, c in SPY_SEPT.items()}


def test_the_funds_dividend_counts_on_its_ex_date():
    """SPY went ex-dividend on 18 Sep 2026 ($1.888834): its price return that day was -0.12%, its return +0.13%."""
    ex = date(2026, 9, 18)
    plain = oc.spy_part("SPY", SEPT, ex)
    assert round(plain["ret"] * 100, 4) == -0.1193 and "dividend" not in plain
    paid = oc.spy_part("SPY", SEPT, ex, 1.888834)
    assert paid["dividend"] == 1.888834 and paid["ret"] == (761.69 + 1.888834) / 762.60 - 1
    assert round(paid["ret"] * 100, 4) == 0.1284 and (paid["close"], paid["prev_close"]) == (761.69, 762.60)
    # Alpaca's own dividend-adjusted closes of the two sessions give the same return within 0.01 points
    assert abs(paid["ret"] - (761.69 / SPY_17_SEPT_ADJUSTED - 1)) * 100 < 0.01
    after = oc.spy_part("SPY", SEPT, date(2026, 9, 21), 0.0)
    assert after["ret"] == 773.50 / 761.69 - 1 and "dividend" not in after


def test_dividends_are_asked_for_by_pay_date_and_read_by_ex_date():
    """Alpaca files a dividend under its pay date and filters on it: a request for the ex-date alone finds nothing
    (18 Sep 2026: paid 30 Oct). The request runs 120 days past the last session; the ex-date is read from the row."""
    class Actions:
        def __init__(self):
            self.asked = []

        def get(self, path, params):
            self.asked.append((path, params))
            return SPY_DIVIDENDS

    data = Actions()
    src = oc.DailyCloses(data)
    assert src.dividends("SPY", date(2026, 9, 14), date(2026, 9, 18)) == {date(2026, 9, 18): 1.888834}
    assert data.asked == [("/v1/corporate-actions", {"symbols": "SPY", "types": "cash_dividend",
                                                     "start": "2026-09-14", "end": "2027-01-16", "limit": 1000})]
    assert src.dividends("SPY", date(2026, 6, 1), date(2026, 9, 30)) == {date(2026, 6, 18): 1.903516,
                                                                        date(2026, 9, 18): 1.888834}
    assert src.dividends("SPY", date(2026, 11, 13), date(2026, 11, 27)) == {}  # none in the audit's nine sessions
    assert src.dividends("QQQ", date(2026, 9, 14), date(2026, 9, 18)) == {}  # another fund's rows are not this one's
    assert oc.DailyCloses(object()).dividends("SPY", date(2026, 9, 14), date(2026, 9, 18)) == {}  # a simulation

    class Unbounded:  # engine/alpaca.AlpacaData has `_d`
        def _d(self, path, params):
            return {"corporate_actions": {"cash_dividends": [
                {"symbol": "SPY", "ex_date": "2026-09-18", "rate": 1.5}, {"symbol": "SPY", "ex_date": "2026-09-18",
                                                                         "rate": 0.25, "special": True}]}}

    assert oc.DailyCloses(Unbounded()).dividends("SPY", date(2026, 9, 18), date(2026, 9, 18)) == {
        date(2026, 9, 18): 1.75}  # a regular and a special dividend on one ex-date


# ---------------------------------------------------------------- when the daily bar may be read
def test_a_regular_and_an_early_close_are_read_thirty_minutes_after_the_close_and_again_at_20_15():
    for day, close in (("2026-11-25", "16:00"), ("2026-11-27", "13:00")):
        at = et(day, close)
        assert not oc.due(at, at) and not oc.due(at, at + timedelta(minutes=29, seconds=59))
        assert oc.due(at, at + timedelta(minutes=30))
        d = date.fromisoformat(day)
        assert not oc.final(d, et(day, "20:14", 59)) and oc.final(d, et(day, "20:15"))
    assert oc.DELAY > oc.SIP_DELAY >= timedelta(minutes=16)  # the request's end lies after the close


def test_the_complete_bar_time_is_the_daily_stores():
    from kaibot.ingest.daily_bars import COMPLETE_AT

    assert oc.FINAL_AT == COMPLETE_AT


def test_a_daily_bar_belongs_to_its_new_york_day_whatever_stamps_it():
    assert oc.session_of(pd.Timestamp("2026-11-27T05:00:00Z")) == date(2026, 11, 27)  # Alpaca, winter time
    assert oc.session_of(pd.Timestamp("2026-08-03T04:00:00Z")) == date(2026, 8, 3)  # Alpaca, summer time
    assert oc.session_of(datetime(2026, 8, 3, 13, 30, tzinfo=UTC)) == date(2026, 8, 3)  # a bar built from minutes


# ---------------------------------------------------------------- the source: SIP daily bars, raw
def _feed(now: datetime, daily=None) -> Feed:
    return Feed({}, SimClock(now), daily if daily is not None else {"SPY": dict(SPY_CLOSES)}, {"2026-11-27": "13:00"})


def test_the_source_asks_for_raw_sip_daily_bars_that_ended_at_least_16_minutes_ago():
    now = et("2026-11-27", "13:30", 7)
    feed = _feed(now)
    got = oc.DailyCloses(feed)(["SPY", "SPY"], date(2026, 11, 27), date(2026, 11, 27), now)
    (q,) = feed.asked
    assert (q["feed"], q["adjustment"], q["symbols"]) == ("sip", "raw", ["SPY"])
    assert q["end"] == now - timedelta(minutes=16) and q["end"] > et("2026-11-27", "13:00")
    assert q["start"] == et("2026-11-17", "00:00")  # ten days back: the session before is in there
    assert got["SPY"][date(2026, 11, 27)] == 728.32 and got["SPY"][date(2026, 11, 25)] == 716.70
    assert date(2026, 11, 13) not in got["SPY"]


def test_the_source_never_returns_a_bar_after_the_last_session_asked_for():
    """History repaired on a later day: the request ends at the last session's midnight, and a later bar (a session
    still running would be a bar in the making) is dropped even if the client returns one."""
    now = et("2026-11-27", "11:00")  # Friday's session is running
    feed = _feed(now)
    got = oc.DailyCloses(feed)(["SPY"], date(2026, 11, 16), date(2026, 11, 25), now)
    assert feed.asked[0]["end"] == et("2026-11-26", "00:00") - timedelta(seconds=1)
    assert max(got["SPY"]) == date(2026, 11, 25) and got["SPY"][date(2026, 11, 13)] == 754.37

    class Loose:  # a client that ignores `end`
        def bars(self, symbols, start, end, feed, timeframe, adjustment):
            return {"SPY": pd.DataFrame({"ts": [pd.Timestamp(et(d, "00:00")) for d in SPY_CLOSES],
                                         "c": list(SPY_CLOSES.values())})}

    got = oc.DailyCloses(Loose())(["SPY"], date(2026, 11, 16), date(2026, 11, 25), now)
    assert max(got["SPY"]) == date(2026, 11, 25)


def test_the_source_drops_a_price_that_is_not_a_positive_number_and_a_symbol_without_bars():
    now = et("2026-11-28", "10:00")
    feed = _feed(now, {"SPY": {"2026-11-25": 716.70, "2026-11-27": 0.0}, "X": {"2026-11-27": float("nan")}, "Y": {},
                       "Z": {"2026-11-27": float("inf")}})
    got = oc.DailyCloses(feed)(["SPY", "X", "Y", "Z"], date(2026, 11, 27), date(2026, 11, 27), now)
    assert got == {"SPY": {date(2026, 11, 25): 716.70}}


def test_the_previous_close_is_never_the_bar_of_the_session_itself():
    """A daily bar is stamped with its midnight in New York: a read after the open returns the session's own bar,
    still in the making. It is not the close the day's return is measured from."""
    daily = pd.DataFrame({"ts": [pd.Timestamp(et(d, "00:00")) for d in ("2026-11-24", "2026-11-25")],
                          "c": [718.78, 703.50]})
    assert oc.last_close_before(daily, et("2026-11-25", "09:30")) == 718.78
    assert oc.last_close_before(daily, et("2026-11-27", "09:30")) == 703.50
    assert oc.last_close_before(daily, et("2026-11-24", "09:30")) is None
    assert oc.last_close_before(None, et("2026-11-24", "09:30")) is None
    assert oc.last_close_before(daily.iloc[:0], et("2026-11-24", "09:30")) is None
    assert NY.key == "America/New_York"


# ---------------------------------------------------------------- the ledger's entry (W-5)
RID = 7


def _book(two_closes: bool = False) -> Ledger:
    lg = Ledger()
    lg.apply("run", {"run_id": RID, "amount": 10_000.0})
    lg.apply("fill", {"run_id": RID, "strategy": "trend_momentum", "symbol": "B", "side": "buy", "qty": 40,
                      "px": 50.0, "fees": 0.0, "session": "2026-11-24"})
    lg.apply("fill", {"run_id": RID, "strategy": "trend_momentum", "symbol": "C", "side": "buy", "qty": 10,
                      "px": 100.0, "fees": 0.0, "session": "2026-11-24"})
    lg.apply("mark", {"run_id": RID, "session": "2026-11-24", "pnl_venue": 0.0, "pnl_shadow": 0.0,
                      "prices": {"trend_momentum|B": 51.0, "trend_momentum|C": 99.0}})
    if two_closes:
        lg.apply("mark", {"run_id": RID, "session": "2026-11-25", "pnl_venue": 0.0, "pnl_shadow": 0.0,
                          "prices": {"trend_momentum|B": 52.0, "trend_momentum|C": 98.0}})
    return lg


def test_official_close_is_a_ledger_entry():
    assert "official_close" in LEDGER_KINDS  # folded at every start, and by the fail-safes' own fold


def test_the_last_close_is_marked_again_and_the_sleeves_follow():
    lg = _book()
    b = lg.book(RID)
    c = b.closes[-1]
    assert not c.official and (c.invested, c.close_equity, c.close_equity_venue) == (3_030.0, 10_030.0, 10_030.0)
    cash = b.cash
    lg.apply("official_close", {"run_id": RID, "session": "2026-11-24", "prices": {"trend_momentum|B": 51.25}})
    assert c.official and c.invested == 3_040.0 and c.close_equity == 10_040.0 and c.close_equity_venue == 10_040.0
    assert c.change == 40.0 and lg.start_equity(RID) == 10_040.0  # what the next session starts and sizes on
    marks = {p["symbol"]: (p["mark"], p["priced"], p["qty"]) for p in c.positions}
    assert marks == {"B": (51.25, True, 40.0), "C": (99.0, True, 10.0)}  # C had no price in the entry: as it was
    assert b.sleeves[("trend_momentum", "B")].mark == 51.25 and b.sleeves[("trend_momentum", "C")].mark == 99.0
    assert b.cash == cash and b.sleeves[("trend_momentum", "B")].qty == 40 and b.days == [0.0]
    assert b.equity({}) == 10_040.0


def test_an_earlier_close_moves_the_next_sessions_start_and_nothing_else():
    lg = _book(two_closes=True)
    b = lg.book(RID)
    first, last = b.closes
    assert (first.close_equity, last.start_equity, last.close_equity) == (10_030.0, 10_030.0, 10_060.0)
    lg.apply("official_close", {"run_id": RID, "session": "2026-11-24",
                                "prices": {"trend_momentum|B": 51.25, "trend_momentum|C": 99.5}})
    assert first.official and not last.official
    assert first.close_equity == 10_045.0 and last.start_equity == 10_045.0  # the day change of both days moves
    assert last.close_equity == 10_060.0 and last.invested == 3_060.0  # the later close has its own marks
    assert b.sleeves[("trend_momentum", "B")].mark == 52.0  # the sleeves stand at the LAST close's marks
    assert lg.start_equity(RID) == 10_060.0


def test_a_split_booked_since_the_close_stays_applied_to_the_new_mark():
    lg = _book()
    b = lg.book(RID)
    lg.apply("split", {"run_id": RID, "symbol": "B", "ex_date": "2026-11-25", "ratio": 2.0, "ref": "s1"})
    assert b.sleeves[("trend_momentum", "B")].mark == 25.5 and b.sleeves[("trend_momentum", "B")].qty == 80
    lg.apply("official_close", {"run_id": RID, "session": "2026-11-24", "prices": {"trend_momentum|B": 51.25}})
    assert b.sleeves[("trend_momentum", "B")].mark == pytest.approx(25.625)  # 51.25 in today's shares
    assert b.closes[-1].invested == 3_040.0  # the close itself is in the shares of its day


def test_a_second_entry_corrects_the_first_and_a_bad_entry_changes_nothing():
    lg = _book()
    b = lg.book(RID)
    c = b.closes[-1]
    for body in ({"session": "2026-11-20", "prices": {"trend_momentum|B": 60.0}},  # a session never closed
                 {"session": "2026-11-24", "prices": {"trend_momentum|B": 0.0}},
                 {"session": "2026-11-24", "prices": {"trend_momentum|B": float("nan")}},
                 {"session": "2026-11-24", "prices": {"trend_momentum|B": None, "other|B": 60.0, "bad": 1.0}}):
        lg.apply("official_close", {"run_id": RID, **body})
        assert c.invested == 3_030.0 and b.sleeves[("trend_momentum", "B")].mark == 51.0, body
    lg.apply("official_close", {"run_id": RID, "session": "2026-11-24", "prices": {"trend_momentum|B": 51.25}})
    lg.apply("official_close", {"run_id": RID, "session": "2026-11-24", "prices": {"trend_momentum|B": 51.5}})
    assert c.invested == 3_050.0 and c.close_equity == 10_050.0 and b.sleeves[("trend_momentum", "B")].mark == 51.5
    lg.apply("official_close", {"run_id": RID, "session": "2026-11-24", "prices": {}})  # a confirming read
    assert c.invested == 3_050.0 and c.official
    lg.apply("official_close", {"run_id": 99, "session": "2026-11-24", "prices": {"trend_momentum|B": 1.0}})
    assert c.invested == 3_050.0  # another run's entry


def test_the_fold_of_the_journal_gives_the_same_book_as_applying_the_entries_live():
    entries = [("run", {"run_id": RID, "amount": 10_000.0}),
               ("fill", {"run_id": RID, "strategy": "trend_momentum", "symbol": "B", "side": "buy", "qty": 40,
                         "px": 50.0, "fees": 0.0, "session": "2026-11-24"}),
               ("mark", {"run_id": RID, "session": "2026-11-24", "pnl_venue": 0.0, "pnl_shadow": 0.0,
                         "prices": {"trend_momentum|B": 51.0}}),
               ("official_close", {"run_id": RID, "session": "2026-11-24", "prices": {"trend_momentum|B": 51.25}}),
               ("mark", {"run_id": RID, "session": "2026-11-25", "pnl_venue": 0.0, "pnl_shadow": 0.0,
                         "prices": {"trend_momentum|B": 52.0}})]
    b = Ledger.fold(entries).book(RID)
    assert [(c.session, c.start_equity, c.close_equity, c.official) for c in b.closes] == [
        ("2026-11-24", 10_000.0, 10_050.0, True), ("2026-11-25", 10_050.0, 10_080.0, False)]


def test_879_the_return_is_measured_from_the_runs_previous_booked_close():
    """A session the run did not book (the engine down all day) is inside the next booked session's return."""
    days = {date(2026, 12, 1): 739.05, date(2026, 12, 2): 738.86, date(2026, 12, 3): 739.18}
    assert oc.booked_before(["2026-12-03", "2026-12-01", "2026-11-30"]) == {
        "2026-11-30": None, "2026-12-01": "2026-11-30", "2026-12-03": "2026-12-01"}
    part = oc.spy_part("SPY", days, date(2026, 12, 3), since=date(2026, 12, 1))
    assert part["prev_session"] == "2026-12-01" and part["ret"] == 739.18 / 739.05 - 1
    assert oc.spy_part("SPY", days, date(2026, 12, 3))["prev_session"] == "2026-12-02"  # no booked session given
    # the base not in the read: nothing is measured from another close (asked again)
    assert oc.spy_part("SPY", days, date(2026, 12, 3), since=date(2026, 11, 30)) is None


def test_879_a_dividend_on_a_missed_session_counts_in_the_next_booked_return():
    paid = {date(2026, 9, 18): 1.888834}
    base, day = date(2026, 9, 17), date(2026, 9, 21)  # 18 Sep, the ex-date, not booked
    div = oc.dividends_between(paid, base, day)
    assert div == 1.888834 and oc.dividends_between(paid, date(2026, 9, 18), day) == 0.0
    days = {date.fromisoformat(k): v for k, v in SPY_SEPT.items()}
    part = oc.spy_part("SPY", days, day, div, base)
    assert part["ret"] == (773.50 + 1.888834) / 762.60 - 1 and part["dividend"] == 1.888834
