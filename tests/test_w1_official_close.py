"""Third audit, findings W-1 and W-5: the engine books a session's OFFICIAL close.

W-1: Home showed "SPY, same start $89,563 -5.7%" and "Ahead of the S&P 500 by $5,645.53"; from SPY's official closes
the figures are $91,719.45, -3.45% and $3,489.30. The engine's `daily_result.spy_ret` rows were measured to the last
minute bar it held when the market closed (the IEX bar of 15:58, of 12:58 on a 13:00 close), and until 23 Nov from the
evening before's last after-hours print. W-5: the same minute bar was booked as every holding's close.

Here the live process's engine (`Engine(intraday=False)` on `BookMarket`, engine/__main__.build) runs on a market
whose minute bars and official closes differ, as they do in the world (tests/w1_fixture.Feed): the session is closed
at once on provisional marks, and is marked again from its daily bars once they can be read (engine/official_close.py,
`Bookkeeping._official_closes`). The pure parts are tests/unit/test_official_close.py.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest
from fakes import Clock, FakeBroker, FakeStore
from test_failsafe_drills import DAY1, DAY2, MD, frames
from test_live_daily_engine import POL, WantsB
from w1_fixture import (
    AFTER_HOURS_20_NOV,
    DEC_ROWS,
    EARLY_CLOSES,
    ENGINE_ROWS,
    LAST_MINUTE_23_NOV,
    NOV_27_MINUTES,
    OFFICIAL_PCT,
    POT_27_NOV,
    SESSIONS,
    SPY_CLOSES,
    SPY_DEC,
    SPY_DIVIDENDS,
    SPY_SEPT,
    START_CASH,
    Feed,
    et,
    minute_frame,
)

from kaibot.broker.sim import SimBroker
from kaibot.engine import live_daily as ld
from kaibot.engine import official_close as oc
from kaibot.engine.book_market import BookMarket
from kaibot.engine.core import Engine
from kaibot.engine.journal import Journal, JournalStore
from kaibot.engine.market import LiveMarket
from kaibot.risk.profiles import load_profiles, rule_book_limits

ROOT = Path(__file__).resolve().parents[1]
D0 = "2026-07-31"  # the session before DAY1
QTY = 40
NO_INTRADAY = {level: [] for level in load_profiles()}
REGULAR = ("09:30", "16:00")
KEY = f"{MD}|B"


class Kill(BaseException):
    """The process dies here (not an Exception: nothing in the engine may catch it)."""


class Venue(FakeBroker):
    """The simulated venue with a calendar (an early close has its own hours) and Alpaca's `current_price`."""

    def __init__(self, data, clk, hours: dict[str, tuple[str, str]], holidays=("2026-11-26",)):
        super().__init__(data, clk, sorted(hours)[0])
        self.hours, self.holidays, self.skew = dict(hours), set(holidays), timedelta(0)

    def _days(self):
        return sorted(self.hours)

    def _hours(self, day):
        """The sessions the test names; any other weekday that is no holiday is a regular session (the calendar
        the daily path walks back through)."""
        if day in self.hours:
            return self.hours[day]
        return None if day in self.holidays or date.fromisoformat(day).weekday() >= 5 else REGULAR

    def clock(self):
        c = SimBroker.clock(self)
        if self.skew:  # the broker's clock and this machine's disagree (M9 1.10)
            c = {**c, "timestamp": (datetime.fromisoformat(c["timestamp"]) + self.skew).isoformat()}
        return c

    def positions(self):
        now = self.clk()
        out = {}
        for s, p in {**self.foreign, **self.pos}.items():
            px = self.bars.last_close(s, now) if s in self.bars.frames else None
            out[s] = {**p, "current_price": None if px is None else str(px)}
        return out


class World:
    """One paper run on the live process's engine. `source=False`: an engine without the official-close source."""

    def __init__(self, tmp_path, monkeypatch, minute_frames, daily, hours, *, start: datetime, amount=10_000.0,
                 source=True, universe=("A", "B", "XLK"), journalled=False):
        """`journalled`: the engine's rows live in the journal (`JournalStore`, as in the live process), so a
        restart folds them from the file; else in the tests' in-memory store."""
        monkeypatch.setenv("KAIBOT_MULTIDAY", "on")
        self.clock = Clock(start)
        self.hours = dict(hours)
        self.feed = Feed(minute_frames, self.clock, daily, {d: h[1] for d, h in hours.items()})
        self.broker = Venue(self.feed, self.clock, hours)
        self.jpath, self.source, self.universe = tmp_path / "journal.sqlite", source, list(universe)
        self.journalled = journalled
        self.store = JournalStore(Journal(self.jpath)) if journalled else FakeStore()
        s = WantsB()
        self.rule = ld.Rule(s, ld.live_builder(s, ld.live_limits(s, POL, rule_book_limits(MD, "balanced",
                                                                                           research=True))))
        self.eng = self.engine()
        self.store.insert("command", {"kind": "new_run", "payload": {"amount_usd": amount, "level": "balanced"},
                                      "idempotency_key": "k1", "applied_at": None})
        self.eng.startup()
        self.eng.apply_commands()
        self.rid = self.eng.run["id"]

    def engine(self) -> Engine:
        market = BookMarket(self.feed, self.universe, "SPY")
        eng = Engine(self.broker, market, self.store, load_profiles(), set(), now=self.clock,
                     journal=self.store.journal if self.journalled else Journal(self.jpath),
                     strategies=NO_INTRADAY, intraday=False,
                     official_closes=oc.DailyCloses(self.feed) if self.source else None)  # as __main__.build wires it
        market.holdings = eng._md_symbols
        eng.daily = ld.for_engine(eng, self.no_view, rules=[self.rule])
        return eng

    @staticmethod
    def no_view(k: date, now):
        raise ld.DataNotReady(f"the daily store has no SPY bar for {k}")  # no evening decision: the book stays

    def restart(self) -> Engine:
        self.eng.journal.close()
        if self.journalled:
            self.store = JournalStore(Journal(self.jpath))  # a new process: its tables are the journal's fold
        self.eng = self.engine()
        self.eng.startup()
        return self.eng

    def minutes(self, day: str) -> int:
        o, c = self.hours[day]
        return int((et(day, c) - et(day, o)).total_seconds() // 60)

    def session(self, day: str, k0: int = 0, k1: int | None = None) -> None:
        """The session's ticks, one a minute, up to the last one before the close (15:59:07 on a regular day)."""
        o = et(day, self.hours[day][0])
        for k in range(k0, self.minutes(day) - 1 if k1 is None else k1):
            bar = o + timedelta(minutes=k)
            self.broker.advance(pd.Timestamp(bar))
            self.clock.t = bar + timedelta(minutes=1, seconds=7)
            self.eng.tick()

    def at(self, day: str, hhmm: str, seconds: int = 7) -> dict:
        self.clock.t = et(day, hhmm, seconds)
        return self.eng.tick()

    def hold_b(self, day: str = DAY1, k: int = 30) -> float:
        """The book buys QTY shares of B on `day` (booked as the order manager's daily path books a fill)."""
        self.session(day, 0, k)
        px = float(self.feed.history.last_close("B", self.clock()))
        self.broker.pos["B"] = {"qty": QTY, "avg_entry_price": px}
        self.eng._book("fill", {"run_id": self.rid, "strategy": MD, "symbol": "B", "side": "buy", "qty": QTY,
                                "px": px, "fees": 0.0, "coid": f"kb{self.rid}-{MD}-B-{day.replace('-', '')}-buy-1",
                                "session": day})
        self.session(day, k)
        return px

    # ---- what was booked
    def bar(self, symbol: str, day: str, hhmm: str) -> float:
        return float(self.feed.history.bar(symbol, et(day, hhmm)).c)

    def entries(self) -> list[dict]:
        return [b for *_, b in self.eng.journal.entries(kinds=("official_close",))]

    def events(self, kind: str = "official_close") -> list[dict]:
        return [e["payload"] for e in self.store.tables.get("event", []) if e["type"] == kind]

    def day_row(self, day: str) -> dict:
        (r,) = [r for r in self.store.tables["daily_result"] if r["session"] == day]
        return r

    def ledger_day(self, day: str) -> dict:
        (r,) = [r for r in self.store.tables["ledger_day"] if r["session"] == day]
        return r

    def position(self, day: str, symbol: str = "B") -> dict:
        (r,) = [r for r in self.store.tables["ledger_position"] if r["session"] == day and r["symbol"] == symbol]
        return r

    def daily_requests(self) -> list[dict]:
        """The requests for official closes (raw daily bars); the market's own read of the previous close is not one."""
        return [q for q in self.feed.asked if q["adjustment"] == "raw"]


def test_a_note_written_before_the_official_close_follows_the_ledger_once_it_is_official(two_days):
    """Production, 4 Dec 2026: the note said "Book: equity $95,789.76 at the last close" (written at 16:13 New York
    from the provisional close), `ledger_day` says $95,777.90 (the official close, -$11.86). The engine's stop writes
    the note as the close stands; once the close is official, one corrected note follows the ledger's figures, the
    ones `ledger_day` holds, and nothing is written twice."""
    from kaibot.agents.daily_note import KIND, NoteDesk

    w = two_days()
    w.eng.daily.note = NoteDesk(None, inline=True)  # no model: the template, written by code
    w.hold_b()
    w.eng.journal.append("md_send", {"session": DAY1, "strategy": MD, "targets": [["B", QTY, "buy", "rank 1"]]})
    w.at(DAY1, "16:01")
    assert w.eng.daily.account.close_provisional()
    w.eng.daily.note_final()  # the engine stops at 16:01: the note is written on the provisional close
    (first,) = [b for *_, b in w.eng.journal.entries(kinds=(KIND,))]
    provisional = w.eng.ledger.book(w.rid).closes[-1].close_equity_venue
    assert first["facts"]["book"]["equity_at_last_close_usd"] == round(provisional, 2)
    assert f"${round(provisional, 2):,.2f}" in first["text"]

    w.restart()
    w.eng.daily.note = NoteDesk(None, inline=True)
    w.at(DAY1, "16:31")  # the next start books the official close
    w.at(DAY1, "16:32")  # and the note follows it
    notes = [b for *_, b in w.eng.journal.entries(kinds=(KIND,))]
    assert len(notes) == 2
    new, row = notes[-1], w.ledger_day(DAY1)
    assert new["facts"]["book"] == {"equity_at_last_close_usd": row["close_equity_venue"], "cash_usd": row["cash"]}
    assert row["close_equity_venue"] != round(provisional, 2)  # the official marks moved it
    assert f"${row['close_equity_venue']:,.2f}" in new["text"]
    assert f"${round(provisional, 2):,.2f}" not in new["text"]
    assert new["corrected"] and new["why"].startswith("corrected:")
    ev = [e for e in w.events("daily_note")]
    assert ev[-1]["corrected"] == new["corrected"] and ev[-1]["text"] == new["text"]
    assert w.eng.daily.status()["daily_note"]["text"] == new["text"]  # the heartbeat shows the corrected one

    for hhmm in ("16:40", "17:00", "20:20"):  # the second read confirms the close: nothing more
        w.at(DAY1, hhmm)
    w.restart()
    w.eng.daily.note = NoteDesk(None, inline=True)
    w.at(DAY1, "20:30")
    assert len([b for *_, b in w.eng.journal.entries(kinds=(KIND,))]) == 2 and len(w.events("daily_note")) == 2


def official(frames_: dict, symbol: str, day: str) -> float:
    """An official close for the tests: seven basis points above the session's last minute bar, in whole cents: the
    closing auction's print, which is no minute bar's close."""
    f = frames_[symbol]
    c = f[(f["ts"] >= pd.Timestamp(et(day, "09:30"))) & (f["ts"] < pd.Timestamp(et(day, "16:00")))]["c"]
    px = round(float(c.iloc[-1]) * 1.0007, 2)
    assert px not in set(c.round(6)) and len(c) == 390
    return px


@pytest.fixture
def two_days(tmp_path, monkeypatch):
    def make(source=True) -> World:
        f = frames()
        daily = {"SPY": {d: official(f, "SPY", d) for d in (D0, DAY1, DAY2)},
                 "B": {d: official(f, "B", d) for d in (DAY1, DAY2)}}
        return World(tmp_path, monkeypatch, f, daily, {DAY1: REGULAR, DAY2: REGULAR},
                     start=et(DAY1, "09:00"), source=source)

    return make


# ---------------------------------------------------------------- provisional, then corrected (W-1 and W-5)
def test_the_close_is_booked_provisional_and_then_marked_at_the_official_close(two_days):
    w = two_days()
    spy0, spy1, b1 = (w.feed.daily["SPY"][D0], w.feed.daily["SPY"][DAY1], w.feed.daily["B"][DAY1])
    w.hold_b()
    cash = w.eng.ledger.book(w.rid).cash

    # 16:01: the session is closed at once, on the last minute bars the engine holds (those of 15:58)
    st = w.at(DAY1, "16:01")
    provisional_ret = w.bar("SPY", DAY1, "15:58") / spy0 - 1
    provisional_mark = w.bar("B", DAY1, "15:58")
    assert st["closes_provisional"] == [DAY1]  # the heartbeat says which closes wait for their daily bar
    assert w.day_row(DAY1)["spy_ret"] == pytest.approx(provisional_ret, abs=1e-12)
    assert w.position(DAY1)["mark"] == round(provisional_mark, 4)
    assert w.ledger_day(DAY1)["invested"] == round(QTY * provisional_mark, 2)
    c = w.eng.ledger.book(w.rid).closes[-1]
    assert not c.official and w.entries() == [] and w.events() == []
    before = dict(w.position(DAY1)), dict(w.ledger_day(DAY1))

    # until half an hour after the close nothing is read: a daily bar asked for too early is a bar in the making
    assert w.at(DAY1, "16:29")["closes_provisional"] == [DAY1]
    assert w.daily_requests() == [] and w.entries() == []

    # 16:30: one journal entry marks the session again, and keeps what it replaces
    st = w.at(DAY1, "16:30")
    assert "closes_provisional" not in st
    (e,) = w.entries()
    official_ret = spy1 / spy0 - 1
    assert (e["session"], e["prices"], e["was"]) == (DAY1, {KEY: b1}, {KEY: provisional_mark})
    assert e["spy"] == {"symbol": "SPY", "close": spy1, "prev_session": D0, "prev_close": spy0, "ret": official_ret,
                        "was": pytest.approx(provisional_ret, abs=1e-12)}
    assert e["moved"] == round(QTY * (b1 - provisional_mark), 2) and e["final"] is False
    assert e["source"] == oc.SOURCE and e["ts"] == et(DAY1, "16:30", 7).isoformat()
    (q,) = w.daily_requests()  # one request: raw SIP daily bars that ended at least 16 minutes ago
    assert (q["feed"], q["symbols"]) == ("sip", ["B", "SPY"]) and q["end"] == et(DAY1, "16:14", 7)

    # the rows follow: the official figures, none of them a minute bar's
    assert w.day_row(DAY1)["spy_ret"] == official_ret != pytest.approx(provisional_ret, abs=1e-6)
    assert w.position(DAY1)["mark"] == b1 and w.position(DAY1)["priced"] is True
    ld_ = w.ledger_day(DAY1)
    assert ld_["invested"] == round(QTY * b1, 2)
    assert ld_["close_equity"] == ld_["close_equity_venue"] == round(cash + QTY * b1, 2)
    assert ld_["gross"] == round(QTY * b1 / (cash + QTY * b1), 6) == ld_["overnight"]
    # ... and nothing else of a row changed: shares, cost, the stop, the cash, the day's result
    changed = {k for k in before[0] if before[0][k] != w.position(DAY1)[k]}
    assert changed == {"mark"}
    assert {k for k in before[1] if before[1][k] != ld_[k]} == {"invested", "close_equity", "close_equity_venue",
                                                                "gross", "overnight"}

    # the correction is an event that keeps the old and the new figures
    (ev,) = w.events()
    assert ev["session"] == DAY1 and ev["marks"] == {KEY: {"was": provisional_mark, "now": b1}}
    assert ev["spy"]["ret"] == official_ret and ev["spy"]["was"] == pytest.approx(provisional_ret, abs=1e-12)
    assert ev["moved"] == e["moved"] and ev["read_at"] == e["ts"] and ev["source"] == oc.SOURCE

    # the books: the close and the sleeve at the official mark; cash and shares untouched
    b = w.eng.ledger.book(w.rid)
    assert c.official and c.invested == pytest.approx(QTY * b1) and b.cash == cash
    assert b.sleeves[(MD, "B")].mark == b1 and b.sleeves[(MD, "B")].qty == QTY
    assert w.eng.daily.account.equity() == pytest.approx(cash + QTY * b1)  # what the next send sizes on

    # the next session starts from the official close
    w.session(DAY2, 0, 2)
    start = [e["payload"] for e in w.store.tables["event"] if e["type"] == "session_start"][-1]
    assert start["day"] == DAY2 and start["start_equity"] == pytest.approx(cash + QTY * b1)
    assert w.eng.day.start_equity == pytest.approx(cash + QTY * b1)


def test_a_13_00_close_is_booked_at_its_closing_print_never_at_a_minute_bar(tmp_path, monkeypatch):
    """Fri 27 Nov 2026, as recorded: SPY's last minutes before the 13:00 close, the after-hours prints behind them,
    and the daily bar's close of 728.32 (25 Nov: 716.70). The engine's row was +1.4427%, from the 12:58 bar."""
    day = "2026-11-27"
    rising = [725.86 + 0.0035 * k for k in range(205)]  # 09:30 to 12:54
    spy = pd.concat([minute_frame(day, rising), minute_frame(day, NOV_27_MINUTES)], ignore_index=True)
    w = World(tmp_path, monkeypatch, {"SPY": spy}, {"SPY": {"2026-11-25": 716.70, day: 728.32}},
              {day: ("09:30", EARLY_CLOSES[day])}, start=et(day, "09:00"), amount=START_CASH, universe=())
    w.session(day)
    assert w.eng.day.n_min == 210  # the engine knows the session ends at 13:00

    st = w.at(day, "13:01")
    held = NOV_27_MINUTES["17:58"]  # the bar of 12:58 New York: the last one the engine holds
    assert w.day_row(day)["spy_ret"] == pytest.approx(held / 716.70 - 1, abs=1e-12)
    assert st["closes_provisional"] == [day]
    assert w.at(day, "13:29")["closes_provisional"] == [day] and w.daily_requests() == []

    st = w.at(day, "13:30")  # thirty minutes after the 13:00 close, not after 16:00
    assert "closes_provisional" not in st
    booked = w.day_row(day)["spy_ret"]
    assert booked == 728.32 / 716.70 - 1 and round(booked * 100, 4) == OFFICIAL_PCT[day]
    wrong = {round((px / 716.70 - 1) * 100, 4) for px in NOV_27_MINUTES.values()}  # every minute bar, after hours too
    assert OFFICIAL_PCT[day] not in wrong and round(held / 716.70 - 1, 6) != round(booked, 6)
    (e,) = w.entries()
    assert e["spy"]["close"] == 728.32 and e["spy"]["prev_session"] == "2026-11-25" and e["prices"] == {}
    assert w.daily_requests()[0]["end"] == et(day, "13:14", 7)


def test_the_funds_dividend_is_in_the_days_return_on_its_ex_date(tmp_path, monkeypatch):
    """Fri 18 Sep 2026, as recorded: SPY closed at 761.69 after 762.60 and went ex-dividend ($1.888834, paid on
    30 Oct). The pot counts the dividends it receives, so the benchmark's day is +0.13%, not -0.12%."""
    day = "2026-09-18"
    spy = minute_frame(day, [762.0 - 0.001 * k for k in range(390)])
    w = World(tmp_path, monkeypatch, {"SPY": spy}, {"SPY": dict(SPY_SEPT)}, {day: REGULAR}, start=et(day, "09:00"),
              amount=START_CASH, universe=())
    w.feed.actions = SPY_DIVIDENDS
    w.session(day)
    w.at(day, "16:01")
    assert w.day_row(day)["spy_ret"] == pytest.approx(w.bar("SPY", day, "15:58") / 762.60 - 1, abs=1e-12)
    assert w.feed.actions_asked == []  # the provisional figure is the price's; nothing was read yet
    w.at(day, "16:30")
    (e,) = w.entries()
    assert e["spy"]["dividend"] == 1.888834 and e["spy"]["close"] == 761.69 and e["spy"]["prev_close"] == 762.60
    assert w.day_row(day)["spy_ret"] == e["spy"]["ret"] == (761.69 + 1.888834) / 762.60 - 1
    assert round(w.day_row(day)["spy_ret"] * 100, 4) == 0.1284 and w.events()[0]["spy"]["dividend"] == 1.888834
    assert w.feed.actions_asked == [("/v1/corporate-actions", {"symbols": "SPY", "types": "cash_dividend",
                                                               "start": day, "end": "2027-01-16", "limit": 1000})]

    # a day without the corporate actions is not booked on the price alone
    w2 = World(tmp_path / "2", monkeypatch, {"SPY": spy}, {"SPY": dict(SPY_SEPT)}, {day: REGULAR},
               start=et(day, "09:00"), amount=START_CASH, universe=())
    w2.feed.actions_fail = RuntimeError("GET /v1/corporate-actions -> 503")
    w2.session(day)
    w2.at(day, "16:01")
    st = w2.at(day, "16:30")
    assert st["closes_provisional"] == [day] and w2.entries() == []
    assert w2.events("engine_error")[0]["step"] == "official_close"
    w2.feed.actions_fail, w2.feed.actions = None, SPY_DIVIDENDS
    w2.at(day, "16:36")
    assert w2.day_row(day)["spy_ret"] == (761.69 + 1.888834) / 762.60 - 1


# ---------------------------------------------------------------- the history (the nine rows of 16-27 Nov)
@pytest.fixture
def november(tmp_path, monkeypatch):
    """The run as production holds it on Sat 28 Nov 2026: $95,000 since 16 Nov, the nine `daily_result` rows the
    engine wrote (the audit's table), and the market's recorded official closes."""
    def make(source=True, journalled=False) -> World:
        hours = {d: ("09:30", EARLY_CLOSES.get(d, "16:00")) for d in SPY_CLOSES}
        w = World(tmp_path, monkeypatch, {}, {"SPY": dict(SPY_CLOSES)}, hours, start=et("2026-11-28", "10:00"),
                  amount=START_CASH, source=source, universe=(), journalled=journalled)
        w.feed.actions = SPY_DIVIDENDS  # as Alpaca lists them: none went ex in these sessions
        w.store.update("run", {"id": w.rid}, {"status": "running", "started_on": SESSIONS[0]})
        w.eng.run = w.store.active_run()
        for s in SESSIONS:
            w.store.upsert("daily_result", {"run_id": w.rid, "session": s, "pnl_venue": 0.0, "pnl_shadow": 0.0,
                                            "spy_ret": ENGINE_ROWS[s] / 100, "trades": 0, "config_version": 0},
                           "run_id,session")
        return w

    return make


def same_start(w: World) -> float:
    """"SPY, same start" as the dashboard computes it from the rows (apps/web/src/lib/book.ts mtmCurve)."""
    rows = sorted(w.store.tables["daily_result"], key=lambda r: r["session"])
    return oc.same_start(START_CASH, [r["spy_ret"] for r in rows])


def test_the_nine_recorded_sessions_are_repaired_from_the_official_closes(november):
    w = november()
    assert abs(same_start(w) - 89_563.22) < 0.5  # what Home showed: -5.72%, "ahead by $5,645.53"
    assert abs(POT_27_NOV - same_start(w) - 5_645.53) < 0.5

    st = w.eng.tick()  # the first tick with the market closed after the deploy

    rows = {r["session"]: r["spy_ret"] for r in w.store.tables["daily_result"]}
    assert {s: round(r * 100, 4) for s, r in rows.items()} == OFFICIAL_PCT
    days = sorted(SPY_CLOSES)
    for prev, s in zip(days, days[1:], strict=False):  # each row is that session's close over the close before it
        assert rows[s] == SPY_CLOSES[s] / SPY_CLOSES[prev] - 1
    # the compounded "same start" is start cash x last close / first close, to the cent
    assert abs(same_start(w) - START_CASH * 728.32 / 754.37) < 0.01
    assert round(same_start(w), 2) == 91_719.45 and round(POT_27_NOV - same_start(w), 2) == 3_489.30
    assert "closes_provisional" not in st

    # one request for the bars and one for the fund's dividends (none in these sessions: price and return agree);
    # nine entries and nine events; each keeps the row it replaced
    assert len(w.daily_requests()) == 1
    assert [(p["start"], p["end"]) for _, p in w.feed.actions_asked] == [("2026-11-16", "2027-03-27")]
    assert not any("dividend" in e["spy"] for e in w.entries())
    entries = w.entries()
    assert [e["session"] for e in entries] == SESSIONS and all(e["final"] for e in entries)
    assert {e["session"]: round(e["spy"]["was"] * 100, 4) for e in entries} == ENGINE_ROWS
    assert {e["session"]: round(e["spy"]["was"] * 100, 4) for e in w.events()} == ENGINE_ROWS
    assert [e["spy"]["close"] for e in entries] == [SPY_CLOSES[s] for s in SESSIONS]
    assert entries[0]["spy"]["prev_session"] == "2026-11-13" and entries[-1]["spy"]["prev_session"] == "2026-11-25"


@pytest.mark.parametrize("journalled", [False, True])
def test_the_repair_runs_once(november, journalled):
    w = november(journalled=journalled)
    w.eng.tick()
    before = json.dumps([w.entries(), w.events(), w.store.tables["daily_result"]], default=str, sort_keys=True)
    seq = w.eng.journal.last_seq()
    for _ in range(3):
        w.clock.t += timedelta(minutes=10)
        w.eng.tick()
    w.restart()  # a new process on the same journal and replica
    w.clock.t += timedelta(minutes=10)
    w.eng.tick()
    assert json.dumps([w.entries(), w.events(), w.store.tables["daily_result"]], default=str, sort_keys=True) == before
    assert len(w.daily_requests()) == 1
    kinds = {k for _, _, k, _ in w.eng.journal.entries(after=seq)}
    assert "official_close" not in kinds


def test_an_engine_without_the_source_leaves_the_rows_as_they_are(november):
    """No source (a replay, SimBroker research, every engine built before this fix): nothing is read or booked."""
    w = november(source=False)
    st = w.eng.tick()
    assert abs(same_start(w) - 89_563.22) < 0.5 and w.entries() == [] and w.feed.asked == []
    assert "closes_provisional" not in st and w.eng.closes_provisional() == []


# ---------------------------------------------------------------- #879: a session the engine was down for
@pytest.fixture
def december(tmp_path, monkeypatch):
    """The run as production holds it on Sat 5 Dec 2026: the nine November rows at their official returns and the
    four rows of 30 Nov - 4 Dec, with none for Wed 2 Dec (the engine was down all day)."""
    def make(journalled=False, rows=None) -> World:
        closes = {**SPY_CLOSES, **SPY_DEC}
        hours = {d: ("09:30", EARLY_CLOSES.get(d, "16:00")) for d in closes}
        w = World(tmp_path, monkeypatch, {}, {"SPY": closes}, hours, start=et("2026-12-05", "12:00"),
                  amount=START_CASH, universe=(), journalled=journalled)
        w.feed.actions = SPY_DIVIDENDS
        w.store.update("run", {"id": w.rid}, {"status": "running", "started_on": SESSIONS[0]})
        w.eng.run = w.store.active_run()
        booked = rows if rows is not None else {**{s: OFFICIAL_PCT[s] / 100 for s in SESSIONS}, **DEC_ROWS}
        for s, r in booked.items():
            w.store.upsert("daily_result", {"run_id": w.rid, "session": s, "pnl_venue": 0.0, "pnl_shadow": 0.0,
                                            "spy_ret": r, "trades": 0, "config_version": 0}, "run_id,session")
        return w

    return make


def test_a_session_the_engine_missed_is_inside_the_next_rows_return(december):
    """#879's check on production's rows: Home compounds the rows to last close over the run's first close. With 3 Dec
    measured from 2 Dec (a session without a row) it read -3.4603% against the index's -3.4850%."""
    w = december()
    assert abs(same_start(w) / START_CASH - 1 - (-0.034603)) < 1e-6  # what production's rows gave on 5 Dec

    w.eng.tick()

    rows = {r["session"]: r["spy_ret"] for r in w.store.tables["daily_result"]}
    assert rows["2026-12-03"] == SPY_DEC["2026-12-03"] / SPY_DEC["2026-12-01"] - 1  # from the run's 1 Dec close
    assert rows["2026-12-04"] == SPY_DEC["2026-12-04"] / SPY_DEC["2026-12-03"] - 1
    assert "2026-12-02" not in rows
    assert abs(same_start(w) - START_CASH * 728.08 / 754.37) < 0.01  # the done-when, to the cent
    (e,) = [e for e in w.entries() if e["session"] == "2026-12-03"]
    assert e["spy"]["prev_session"] == "2026-12-01" and e["spy"]["prev_close"] == 739.05


def test_entries_measured_across_a_missed_session_are_read_again_once(december, monkeypatch):
    """The rows production holds were booked before the fix: 3 Dec's entry says prev_session 2 Dec. The first start
    of the fixed engine reads that session again from 1 Dec, with one entry and one event; nothing else moves, and
    later ticks and restarts book nothing more."""
    w = december(journalled=True)
    with monkeypatch.context() as m:  # the engine as it was: every return from the market's previous close
        m.setattr(oc, "booked_before", lambda sessions: dict.fromkeys(sessions))
        w.eng.tick()
    old = {e["session"]: e for e in w.entries()}
    assert old["2026-12-03"]["spy"]["prev_session"] == "2026-12-02"
    assert abs(same_start(w) / START_CASH - 1 - (-0.034603)) < 1e-6
    n = len(w.entries())

    w.restart()
    w.clock.t += timedelta(minutes=10)
    w.eng.tick()

    new = w.entries()[n:]
    assert [e["session"] for e in new] == ["2026-12-03"]
    assert new[0]["spy"]["was"] == old["2026-12-03"]["spy"]["ret"] and new[0]["spy"]["prev_session"] == "2026-12-01"
    assert [e["session"] for e in w.events()][-1] == "2026-12-03"
    assert abs(same_start(w) - START_CASH * 728.08 / 754.37) < 0.01
    after = json.dumps([w.entries(), w.store.tables["daily_result"]], default=str, sort_keys=True)
    for _ in range(3):
        w.clock.t += timedelta(minutes=10)
        w.eng.tick()
    w.restart()
    w.clock.t += timedelta(minutes=10)
    w.eng.tick()
    assert json.dumps([w.entries(), w.store.tables["daily_result"]], default=str, sort_keys=True) == after


# ---------------------------------------------------------------- the read-only preview of the repair
def _preview():
    spec = importlib.util.spec_from_file_location("preview_official_closes",
                                                  ROOT / "scripts" / "preview_official_closes.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _digest(w: World) -> list:
    """The journal on disk (SQLite's lock table aside: every reader marks its place there; it holds no entry)."""
    files = sorted(f for f in w.jpath.parent.iterdir()
                   if f.name.startswith(w.jpath.name) and not f.name.endswith("-shm"))
    return [(f.name, hashlib.sha256(f.read_bytes()).hexdigest()) for f in files]


def test_the_preview_shows_what_the_engine_then_books_and_writes_nothing(november, tmp_path, capsys):
    """scripts/preview_official_closes.py on the journal of a running engine, before its first pass with the fix."""
    w = november(journalled=True)
    pv = _preview()
    disk, seq = _digest(w), w.eng.journal.last_seq()
    p = pv.preview(w.jpath, oc.DailyCloses(w.feed), now=w.clock())
    csv_file = tmp_path / "closes.csv"
    csv_file.write_text("symbol,session,close\n" + "".join(f"SPY,{d},{c}\n" for d, c in SPY_CLOSES.items()))
    assert pv.main(["--journal", str(w.jpath), "--closes", str(csv_file), "--now", "2026-11-28T10:00:00-05:00"]) == 0
    text = capsys.readouterr().out
    assert _digest(w) == disk and w.eng.journal.last_seq() == seq and w.entries() == []  # nothing was written

    assert abs(p["same_start"]["before"] - 89_563.22) < 0.5 and round(p["same_start"]["after"], 2) == 91_719.45
    assert [e["session"] for e in p["sessions"]] == SESSIONS and p["waiting"] == [] and p["booked"] == []
    assert "2026-11-23: SPY +3.5943% booked -> +4.7085% official (+1.114 points); close 722.29 over 689.81" in text
    assert "$91,719.45 (-3.45%)" in text and "(-5.72%)" in text and "Nothing is written." in text

    w.eng.tick()  # the engine's own pass books exactly what was previewed

    def figures(e: dict) -> dict:
        return {k: v for k, v in e.items() if k != "ts"}

    assert [figures(e) for e in p["sessions"]] == [figures(e) for e in w.entries()]
    after = pv.preview(w.jpath, oc.DailyCloses(w.feed), now=w.clock())
    assert after["sessions"] == [] and after["booked"] == SESSIONS and after["second_read"] == []
    assert round(after["same_start"]["before"], 2) == round(after["same_start"]["after"], 2) == 91_719.45
    assert "books nothing" in pv.render(after)


# ---------------------------------------------------------------- the marks of past sessions (W-5)
def test_past_sessions_marks_and_the_equity_chain_are_repaired_in_one_pass(two_days):
    """Two sessions closed by an engine without the source (as every session before the fix), then the engine with
    it: both closes are marked at their official prices, and DAY2 starts where DAY1 officially closed."""
    w = two_days(source=False)
    w.hold_b()
    w.at(DAY1, "16:01")
    w.at(DAY1, "16:30")
    w.session(DAY2)
    w.at(DAY2, "16:01")
    assert w.entries() == [] and not any(c.official for c in w.eng.ledger.book(w.rid).closes)
    b1, b2 = w.feed.daily["B"][DAY1], w.feed.daily["B"][DAY2]
    m1, m2 = w.bar("B", DAY1, "15:58"), w.bar("B", DAY2, "15:58")
    cash = w.eng.ledger.book(w.rid).cash
    assert w.ledger_day(DAY2)["start_equity"] == round(cash + QTY * m1, 2)
    assert w.ledger_day(DAY2)["close_equity"] == round(cash + QTY * m2, 2)
    rows_before = {d: dict(w.position(d)) for d in (DAY1, DAY2)}

    w.source = True
    w.restart()
    w.at(DAY2, "20:30")

    assert [(e["session"], e["prices"], e["was"], e["final"]) for e in w.entries()] == [
        (DAY1, {KEY: b1}, {KEY: m1}, True), (DAY2, {KEY: b2}, {KEY: m2}, True)]
    assert len(w.daily_requests()) == 1
    d1, d2 = w.ledger_day(DAY1), w.ledger_day(DAY2)
    assert d1["close_equity"] == round(cash + QTY * b1, 2) == d2["start_equity"]
    assert d2["close_equity"] == round(cash + QTY * b2, 2) and d2["invested"] == round(QTY * b2, 2)
    # the day change the dashboard shows for DAY2 (close - previous close) is the official one
    assert d2["close_equity"] - d2["start_equity"] == pytest.approx(QTY * (b2 - b1), abs=0.011)
    for d, px in ((DAY1, b1), (DAY2, b2)):
        row = w.position(d)
        assert row["mark"] == px and {k for k in row if row[k] != rows_before[d][k]} == {"mark"}
    b = w.eng.ledger.book(w.rid)
    assert all(c.official for c in b.closes) and b.sleeves[(MD, "B")].mark == b2 and b.cash == cash
    assert w.day_row(DAY2)["spy_ret"] == w.feed.daily["SPY"][DAY2] / w.feed.daily["SPY"][DAY1] - 1
    assert [e["session"] for e in w.events()] == [DAY1, DAY2]


def test_a_machine_asleep_over_the_close_books_the_official_close_at_its_next_tick(two_days):
    """The Mac sleeps from 14:30 on DAY1 to the next morning (as on 24 Nov 2026). The first tick closes the session
    on the bars it holds, those of 14:29, and in the same pass marks it at the official close: the stale bar is
    never the booked close."""
    w = two_days()
    spy0, spy1, b1 = w.feed.daily["SPY"][D0], w.feed.daily["SPY"][DAY1], w.feed.daily["B"][DAY1]
    w.session(DAY1, 0, 30)
    px = float(w.feed.history.last_close("B", w.clock()))
    w.broker.pos["B"] = {"qty": QTY, "avg_entry_price": px}
    w.eng._book("fill", {"run_id": w.rid, "strategy": MD, "symbol": "B", "side": "buy", "qty": QTY, "px": px,
                         "fees": 0.0, "coid": f"kb{w.rid}-{MD}-B-20260803-buy-1", "session": DAY1})
    w.session(DAY1, 30, 300)  # the last tick before the sleep: 14:30:07
    stale = w.bar("B", DAY1, "14:29")
    assert w.eng.market.last_close("B") == stale and not w.eng.day.finalized

    st = w.at(DAY2, "08:00")  # awake again, before DAY2's open

    first, = w.entries()
    assert first["session"] == DAY1 and first["final"] is True  # read after 20:15 of its day: no second read
    assert first["was"] == {KEY: stale} and first["prices"] == {KEY: b1}
    assert first["spy"]["was"] == pytest.approx(w.bar("SPY", DAY1, "14:29") / spy0 - 1, abs=1e-12)
    assert w.day_row(DAY1)["spy_ret"] == spy1 / spy0 - 1
    assert w.position(DAY1)["mark"] == b1 and w.ledger_day(DAY1)["invested"] == round(QTY * b1, 2)
    assert "closes_provisional" not in st
    w.session(DAY2, 0, 2)
    assert w.eng.day.start_equity == pytest.approx(w.eng.ledger.book(w.rid).cash + QTY * b1)


# ---------------------------------------------------------------- a kill between the entry and what follows it
@pytest.mark.parametrize("dies_at", ["_official_event", "_official_rows"])
def test_a_kill_after_the_journal_entry_is_repaired_at_the_next_start(two_days, dies_at):
    w = two_days()
    w.hold_b()
    w.at(DAY1, "16:01")
    provisional = dict(w.position(DAY1))

    def die(*a, **kw):
        raise Kill(dies_at)

    setattr(w.eng, dies_at, die)
    with pytest.raises(Kill):
        w.at(DAY1, "16:30")
    assert len(w.entries()) == 1  # the entry is in the journal
    assert w.position(DAY1) == provisional  # ... its rows are not written
    assert len(w.events()) == (0 if dies_at == "_official_event" else 1)

    w.restart()
    st = w.at(DAY1, "16:31")
    assert "closes_provisional" not in st
    assert len(w.entries()) == 1 and len(w.events()) == 1  # nothing booked twice, the event written once
    assert w.position(DAY1)["mark"] == w.feed.daily["B"][DAY1]
    assert w.day_row(DAY1)["spy_ret"] == w.feed.daily["SPY"][DAY1] / w.feed.daily["SPY"][D0] - 1
    assert w.ledger_day(DAY1)["invested"] == round(QTY * w.feed.daily["B"][DAY1], 2)
    assert w.events()[0]["read_at"] == w.entries()[0]["ts"]
    assert len(w.daily_requests()) == 1  # the restart read nothing again


# ---------------------------------------------------------------- the second read, of the complete bar
def test_the_complete_bar_confirms_the_evenings_read(two_days):
    w = two_days()
    w.hold_b()
    w.at(DAY1, "16:01")
    w.at(DAY1, "16:30")
    w.at(DAY1, "20:14")
    assert len(w.entries()) == 1 and len(w.daily_requests()) == 1
    rows = json.dumps([w.day_row(DAY1), w.position(DAY1), w.ledger_day(DAY1)], default=str, sort_keys=True)
    w.at(DAY1, "20:15")  # the daily store's own time for a complete bar
    first, second = w.entries()
    assert second["confirmed"] is True and second["final"] is True and second["prices"] == {}
    assert second["spy"]["ret"] == first["spy"]["ret"] == second["spy"]["was"]
    assert len(w.events()) == 1  # a read that confirms is no correction
    assert json.dumps([w.day_row(DAY1), w.position(DAY1), w.ledger_day(DAY1)], default=str, sort_keys=True) == rows
    for hhmm in ("20:16", "21:00", "23:00"):
        w.at(DAY1, hhmm)
    assert len(w.entries()) == 2 and len(w.daily_requests()) == 2  # read twice, never again


def test_the_complete_bar_corrects_an_evening_read_that_was_not_final(two_days):
    w = two_days()
    spy0 = w.feed.daily["SPY"][D0]
    w.hold_b()
    cash = w.eng.ledger.book(w.rid).cash
    w.at(DAY1, "16:01")
    w.at(DAY1, "16:30")
    early_b, early_spy = w.feed.daily["B"][DAY1], w.feed.daily["SPY"][DAY1]
    w.feed.daily["B"][DAY1], w.feed.daily["SPY"][DAY1] = early_b + 0.25, early_spy - 0.5  # a late closing print
    w.at(DAY1, "20:15")
    second = w.entries()[1]
    assert "confirmed" not in second and second["final"] is True
    assert second["prices"] == {KEY: early_b + 0.25} and second["was"] == {KEY: early_b}
    assert second["spy"]["was"] == early_spy / spy0 - 1 and second["spy"]["close"] == early_spy - 0.5
    assert w.position(DAY1)["mark"] == early_b + 0.25
    assert w.day_row(DAY1)["spy_ret"] == (early_spy - 0.5) / spy0 - 1
    assert w.ledger_day(DAY1)["close_equity"] == round(cash + QTY * (early_b + 0.25), 2)
    assert [e["marks"][KEY]["now"] for e in w.events()] == [early_b, early_b + 0.25]  # both corrections are events
    w.at(DAY1, "21:00")
    assert len(w.entries()) == 2


# ---------------------------------------------------------------- when nothing may be booked
def test_nothing_is_read_while_this_machines_clock_and_the_brokers_disagree(two_days):
    """"Half an hour after the close" is read off this machine's clock (M9 1.10)."""
    w = two_days()
    w.hold_b()
    w.at(DAY1, "16:01")
    w.broker.skew = timedelta(minutes=20)
    st = w.at(DAY1, "16:30")
    assert w.eng.clock_skew is not None and st["closes_provisional"] == [DAY1]
    assert w.daily_requests() == [] and w.entries() == []
    w.broker.skew = timedelta(0)
    assert "closes_provisional" not in w.at(DAY1, "16:31") and len(w.entries()) == 1


def test_a_failed_read_leaves_the_close_provisional_and_is_tried_again_five_minutes_later(two_days):
    w = two_days()
    w.hold_b()
    w.at(DAY1, "16:01")
    w.feed.fail = RuntimeError("GET /v2/stocks/bars -> 503")
    st = w.at(DAY1, "16:30")
    assert st["closes_provisional"] == [DAY1] and w.entries() == []
    (err,) = w.events("engine_error")
    assert err["step"] == "official_close" and "503" in err["error"]
    for hhmm in ("16:31", "16:34"):  # not asked again before five minutes have passed
        w.at(DAY1, hhmm)
    assert len(w.daily_requests()) == 1
    w.at(DAY1, "16:35", 8)  # the same failure again: no second event
    assert len(w.daily_requests()) == 2 and len(w.events("engine_error")) == 1
    w.feed.fail = None
    st = w.at(DAY1, "16:41")
    assert "closes_provisional" not in st and len(w.entries()) == 1
    assert w.position(DAY1)["mark"] == w.feed.daily["B"][DAY1]


def test_a_session_whose_daily_bar_is_not_in_stays_provisional(two_days):
    w = two_days()
    spy1 = w.feed.daily["SPY"].pop(DAY1)  # the vendor has no bar of the session yet
    w.hold_b()
    w.at(DAY1, "16:01")
    st = w.at(DAY1, "16:30")
    assert st["closes_provisional"] == [DAY1] and w.entries() == [] and w.events("engine_error") == []
    assert w.position(DAY1)["mark"] == round(w.bar("B", DAY1, "15:58"), 4)  # never a guess
    w.feed.daily["SPY"][DAY1] = spy1
    w.at(DAY1, "16:34")
    assert w.entries() == []  # asked again after five minutes, not every tick
    st = w.at(DAY1, "16:35", 8)
    assert "closes_provisional" not in st and len(w.entries()) == 1


def test_a_stock_without_a_daily_bar_keeps_its_mark_and_the_entry_names_it(two_days):
    w = two_days()
    del w.feed.daily["B"][DAY1]  # B did not trade (a halt): no daily bar
    w.hold_b()
    w.at(DAY1, "16:01")
    mark = w.position(DAY1)["mark"]
    w.at(DAY1, "16:30")
    (e,) = w.entries()
    assert e["unpriced"] == ["B"] and e["prices"] == {} and e["moved"] == 0.0
    assert w.position(DAY1)["mark"] == mark and w.events()[0]["unpriced"] == ["B"]
    assert w.day_row(DAY1)["spy_ret"] == w.feed.daily["SPY"][DAY1] / w.feed.daily["SPY"][D0] - 1


def test_an_engine_without_the_source_books_what_it_always_did(two_days):
    w = two_days(source=False)
    w.hold_b()
    st = w.at(DAY1, "16:01")
    for hhmm in ("16:30", "20:15"):
        st = w.at(DAY1, hhmm)
    assert "closes_provisional" not in st and w.entries() == [] and w.feed.asked[1:] == []
    assert w.position(DAY1)["mark"] == round(w.bar("B", DAY1, "15:58"), 4)
    assert not w.eng.ledger.book(w.rid).closes[-1].official


# ---------------------------------------------------------------- the daily note (a reader of the last close)
def test_the_daily_note_waits_for_the_official_close(two_days):
    """agents/daily_note writes "equity at the last close" from 16:10 New York. Until the close is official that
    figure would be the provisional one: the note waits (the engine's stop still writes it as it is)."""
    w = two_days()
    asked = []

    class Desk:  # agents/daily_note.NoteDesk as the daily path calls it
        def tick(self, live, *, final=False):
            asked.append((live.now(), final, live.account.equity(), dict(live.account.held(MD))))
            return []

    w.eng.daily.note = Desk()
    b1 = w.feed.daily["B"][DAY1]
    w.hold_b()
    cash = w.eng.ledger.book(w.rid).cash
    during = len(asked)
    assert during > 300  # every tick of the session asks the desk (it starts the note itself, from 16:10)
    w.at(DAY1, "16:01")
    assert w.eng.daily.account.close_provisional()
    for hhmm in ("16:10", "16:11", "16:20", "16:30"):  # 16:30: the tick that books the official close
        w.at(DAY1, hhmm)
    assert [a for a in asked if a[0] > et(DAY1, "16:01", 7)] == []
    assert not w.eng.daily.account.close_provisional()
    w.at(DAY1, "16:31")
    at, final, equity, held = asked[-1]
    assert at == et(DAY1, "16:31", 7) and not final
    assert equity == pytest.approx(cash + QTY * b1) and held == {"B": (QTY, b1)}  # the note's facts are official

    # the engine's stop writes the note whatever the close stands on
    w2 = two_days(source=True)
    w2.eng.daily.note = Desk()
    w2.session(DAY2, 0, 5)
    n = len(asked)
    w2.eng.daily.note_final()
    assert len(asked) == n + 1 and asked[-1][1] is True


# ---------------------------------------------------------------- the reference of the day's provisional return
def test_the_book_markets_previous_close_is_never_todays_own_bar(tmp_path, monkeypatch):
    """A start after the open (the Mac asleep until 10:48 on 25 Nov): the daily bars read then include the session's
    own bar, still in the making. The reference stays the last official close."""
    day = "2026-11-25"
    spy = minute_frame(day, [703.2 + 0.02 * k for k in range(390)])
    clock = Clock(et(day, "10:48"))
    feed = Feed({"SPY": spy}, clock, {"SPY": {"2026-11-24": 718.78, day: 716.70}})
    m = BookMarket(feed, [], "SPY")
    m.prepare_day(date.fromisoformat(day), et(day, "09:30"))
    assert m._spy_prev == 718.78
    assert oc.last_close_before(feed.bars(["SPY"], et(day, "09:30") - timedelta(days=10), et(day, "10:30"), "sip",
                                          timeframe="1Day")["SPY"], et(day, "09:30")) == 718.78


def test_the_intraday_markets_return_is_never_measured_from_an_after_hours_bar(tmp_path):
    """W-1, cause A, on the recorded figures of Mon 23 Nov 2026: the row was +3.5943%, the last minute bar (722.56)
    over Friday's last after-hours print (697.49). Friday closed at 689.81."""
    fri, mon = "2026-11-20", "2026-11-23"
    regular = minute_frame(fri, [713.56 - 0.06 * k for k in range(390)])
    after = minute_frame(fri, [697.0, 697.2, AFTER_HOURS_20_NOV], first="19:57")
    today = minute_frame(mon, [724.33] * 388 + [LAST_MINUTE_23_NOV])
    frames_ = {"SPY": pd.concat([regular, after, today], ignore_index=True)}
    clock = Clock(et(mon, "09:00"))

    def market(daily) -> LiveMarket:
        feed = Feed(frames_, clock, daily)
        m = LiveMarket(feed, [], {}, "SPY", tmp_path / f"hist{len(daily)}",
                       lambda: pd.Series(18.0, index=pd.date_range("2025-01-01", "2026-12-31")))
        clock.t = et(mon, "09:00")
        m.prepare_day(date.fromisoformat(mon), et(mon, "09:30"))
        clock.t = et(mon, "15:59", 7)
        m.update(clock())
        return m

    m = market({"SPY": {fri: 689.81, mon: 722.29}})
    assert float(m.history["SPY"]["c"].iloc[-1]) == AFTER_HOURS_20_NOV  # the history does end after hours
    assert m.last_close("SPY") == LAST_MINUTE_23_NOV
    assert round((LAST_MINUTE_23_NOV / AFTER_HOURS_20_NOV - 1) * 100, 4) == ENGINE_ROWS[mon]  # the recorded row
    assert m.spy_return() == LAST_MINUTE_23_NOV / 689.81 - 1  # from the official close (provisional until 16:30)
    # without the daily bar: the last bar of regular hours, never the after-hours one
    m = market({})
    assert m.spy_return() == LAST_MINUTE_23_NOV / float(regular["c"].iloc[-1]) - 1
    assert round(m.spy_return() * 100, 4) != ENGINE_ROWS[mon]


# ---------------------------------------------------------------- the live process
def test_the_live_process_reads_the_official_closes_with_the_bounded_client():
    """engine/__main__.build wires the SIP daily bars, read inside the loop with the minute read's deadline."""
    src = (ROOT / "src" / "kaibot" / "engine" / "__main__.py").read_text()
    assert "official_closes=DailyCloses(bounded_data(data))" in src
    assert "from kaibot.engine.official_close import DailyCloses" in src
    loop = (ROOT / "src" / "kaibot" / "engine" / "core.py").read_text()
    closed = loop[loop.index("def _tick_closed"):loop.index("def _roomflow")]
    assert closed.index("self._finalize_missed(now)") < closed.index("self._official_closes(now)") < closed.index(
        '"after_close"')  # after the session is closed, before the rules decide for the next one
