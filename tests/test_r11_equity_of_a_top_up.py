"""R11-ENGINE-1 (audit loop, round 11): a buy of a held stock gave the run a false profit or loss until the close.

The day's equity counted every held share from the last close mark, also those bought today at today's price: wrong by
(price paid - last close) x the new shares. The daily stop, the run's own end, the saved peak and the minute row all
read it. The same fault sat in every other booking that changes a marked sleeve: a split's fraction paid in cash, a
ticker change or a merger into a held stock, shares credited late; and the venue's own fees were missing until the
close. Now the ledger measures what each entry changed against the last close, whatever its kind.

The property: at every moment the equity is the cash and the shares of an independent account at the prices the engine
uses, and without the book's own P&L it is the pot less the venue's fees."""

from __future__ import annotations

import math
import os
import random
from datetime import timedelta

import pytest
from test_e26_2_takeover import _take_over
from test_failsafe_drills import DAY1, DAY2, MD
from test_r10_restart_after_losing_sale import Account, Prices, _halts, _trade

from kaibot.engine.bookkeeping import Bookkeeping, price_key
from kaibot.engine.ledger import Ledger

N = int(os.environ.get("KAIBOT_EQUITY_SEEDS", "12"))
OWN = "own_rule"
POT = 10_000.0


class Quotes(Prices):
    """Every name at the case's price, read this minute."""

    def attach(self):
        super().attach()
        eng = self.a.eng
        end = eng.market.last_bar_end
        eng.market.last_bar_end = lambda s: eng.now() if s in self.px else end(s)


class Venue:
    """What the account really has: cash and shares, by its own arithmetic."""

    def __init__(self, a, q, r):
        self.a, self.q, self.r = a, q, r
        self.cash, self.fees, self.sh, self.n, self.day = POT, 0.0, {}, 0, DAY1
        self.split_today: dict[str, int] = {}
        self.tol = 1e-6

    # ---------------------------------------------------------------- the check
    def check(self, what):
        eng, b = self.a.eng, self.a.eng.ledger.book(self.a.rid)
        now = eng.now()
        px = {}
        for (_, s), sl in b.sleeves.items():
            px[s] = eng._md_live(s, sl.mark if sl.mark is not None else sl.avg_cost, now)[0]
        true = self.cash + sum(n * px[s] for s, n in self.sh.items() if n > 1e-9)
        eq = eng.equity_now(now)[0]
        assert eq == pytest.approx(true, abs=self.tol), what
        assert eq - eng._book_pnl(now=now) == pytest.approx(POT + self.fees, abs=self.tol), what
        assert b.cash == pytest.approx(self.cash, abs=self.tol), what
        eng._ledger(eq, now)
        row = self.a.store.tables["ledger"][-1]
        md = row["multi_day"]
        assert round(100 * row["cash"]) + round(100 * md["invested"]) == round(100 * row["equity_venue"]), what
        assert row["cash"] == pytest.approx(md["cash_ledger"], abs=0.0101 * (len(md["positions"]) + 1) + self.tol)

    # ---------------------------------------------------------------- what can be booked
    def book(self, kind, **body):
        self.a.eng._book(kind, {"run_id": self.a.rid, **body})

    def fill(self, side, sym, qty, strategy=MD, px=None, day=None):
        self.n += 1
        px, day, fees = px or self.q.px[sym], day or self.day, self.r.choice((0.0, 0.37))
        ts = f"{day}T19:51:00+00:00"
        self.book("fill", strategy=strategy, symbol=sym, side=side, qty=float(qty), px=px, fees=fees, session=day,
                  ts=ts, coid=f"kb{self.a.rid}-{strategy}-{sym}-{day.replace('-', '')}-{side}-{self.n}")
        sign = 1 if side == "buy" else -1
        later = self.split_today.get(sym, 1) if day < self.day else 1  # a trade of before a split booked meanwhile
        self.sh[sym] = self.sh.get(sym, 0.0) + sign * qty * later
        self.cash -= sign * qty * px + fees

    def buy(self, day=None):
        s = self.r.choice([x for x in self.q.px if not self._late_over_a_fraction(x, day)])
        px = self.q.px[s]
        q = int(self.r.choice((0.03, 0.1, 0.25)) * POT // px)
        if q >= 1 and self.cash > q * px + 5:
            self.fill("buy", s, q, self.r.choice((MD, MD, OWN)), day=day)

    def _late_over_a_fraction(self, s, day):
        """A late trade across a split whose fraction was paid in cash (T-3: tests/test_ledger_late_fill_split.py)."""
        return day is not None and day < self.day and self.split_today.get(s) == 0

    def _held(self):
        return [(k, sl) for k, sl in self.a.eng.ledger.book(self.a.rid).sleeves.items() if sl.qty >= 1]

    def sell(self, day=None):
        if held := [x for x in self._held() if not self._late_over_a_fraction(x[0][1], day)]:
            (st, s), sl = self.r.choice(held)
            later = self.split_today.get(s, 1) if day is not None and day < self.day else 1
            q = sl.qty if self.r.random() < 0.4 else max(1, int(sl.qty * self.r.choice((0.3, 0.5))))
            if later > 1:
                q = int(q // later)
            if q >= 1:
                self.fill("sell", s, q, st, day=day)

    def buy_back(self):
        if held := self._held():
            (st, s), sl = self.r.choice(held)
            q = sl.qty
            self.fill("sell", s, q, st)
            self.check("sold out")
            self.q.px[s] = round(self.q.px[s] * self.r.choice((0.97, 1.02)), 2)
            self.fill("buy", s, max(1, int(q // 2)), st)

    def dividend(self):
        if held := self._held():
            (_, s), _ = self.r.choice(held)
            x, self.n = self.r.choice((12.5, 80.0)), self.n + 1
            self.a.eng._book_dividend_by(self.a.eng.ledger.book(self.a.rid), s, self.day, x, {MD: 0.5, OWN: 0.5},
                                         f"d{self.n}")
            self.cash += x

    def fee(self):
        x, self.n = -self.r.choice((0.02, 1.7)), self.n + 1
        self.book("fee", amount=x, date=self.day, ref=f"fee{self.n}")
        self.cash += x
        self.fees += x

    def split(self):
        free = [s for s in self._names() if s not in self.split_today]
        if not free or self.day == DAY1:
            return
        s, ratio = self.r.choice(free), self.r.choice((2, 3, 1.5, 0.5))
        new = round(self.q.px[s] / ratio, 2)
        body = {"symbol": s, "ex_date": self.day, "ratio": float(ratio), "ref": f"split:{s}:{self.day}:{ratio:g}"}
        exact = self.sh[s] * ratio
        if ratio in (2, 3):
            self.split_today[s] = ratio
            self.sh[s] = exact
        else:  # the fraction of the account's holding paid in cash
            body |= {"price": new, "whole": True, "kept": False}
            self.sh[s] = float(math.floor(exact + 1e-9))
            self.cash += (exact - self.sh[s]) * new
            self.split_today[s] = 0
        self.book("split", **body)
        self.q.px[s] = new

    def _names(self):
        return sorted(s for s, n in self.sh.items() if n >= 1)

    def spin_off(self):
        if names := self._names():
            s, self.n = self.r.choice(names), self.n + 1
            new = self.r.choice([f"S{self.n}", *[x for x in names if x != s]])
            qty = max(1.0, float(self.sh[s] // 4))
            cost = 0.2 * sum(sl.cost for (_, x), sl in self._held() if x == s)
            self.q.px.setdefault(new, 31.0)
            self.book("spinoff", symbol=s, new_symbol=new, ex_date=self.day, qty=qty, cost=cost, ref=f"sp{self.n}")
            self.sh[new] = self.sh.get(new, 0.0) + qty
            self.q.px[s] = round(self.q.px[s] * 0.8, 2)

    def _into(self, s):
        self.n += 1
        new = self.r.choice([f"T{self.n}", *[x for x in self._names() if x != s]])
        self.q.px.setdefault(new, self.q.px[s])
        return new

    def ticker(self):
        if names := self._names():
            s = self.r.choice(names)
            new = self._into(s)
            self.book("symbol_change", symbol=s, new_symbol=new, ex_date=self.day, ref=f"tc{self.n}")
            self.sh[new] = self.sh.get(new, 0.0) + self.sh.pop(s)

    def merger(self):
        if names := self._names():
            s = self.r.choice(names)
            new, exact = self._into(s), self.sh.pop(s) * 0.75
            qty, cash = float(math.floor(exact)), round((exact - math.floor(exact)) * 40, 2)
            if qty < 1:
                self.sh[s] = exact / 0.75
                return
            self.book("stock_merger", symbol=s, new_symbol=new, ex_date=self.day, ratio=0.75, qty=qty, cash=cash,
                      ref=f"m{self.n}")
            self.sh[new] = self.sh.get(new, 0.0) + qty
            self.cash += cash

    def credit(self):
        if names := self._names():
            s, self.n = self.r.choice(names), self.n + 1
            self.book("split_credit", symbol=s, ex_date=self.day, qty=5.0, cost=0.0, sleeves={MD: 1.0, OWN: 2.0},
                      ref=f"c{self.n}")
            self.sh[s] += 5.0


def _play(seed, tmp_path, monkeypatch):
    r = random.Random(seed)
    a = Account(tmp_path, monkeypatch, line=100.0)
    a.eng.daily_loss_cap = lambda: None
    q = Quotes(a)
    a.ticks(a.open1, 0, 2)
    v = Venue(a, q, r)
    q.px.update({s: round(p, 2) for s, p in (("A", float(a.eng.market.last_close("A"))),
                                             ("B", float(a.eng.market.last_close("B"))), ("C", 47.5), ("D", 212.0))})

    # which price a holding counts at is not the subject (R1-ENGINE-2: a move that looks like a split: the mark)
    monkeypatch.setattr(Bookkeeping, "_split_unbooked", lambda *x: False)

    def start():
        a.eng._start_day(a.eng.now())
        a.eng.daily_loss_cap = lambda: None

    def restart(open_now=True):
        a.restart()
        q.attach()
        if open_now:
            start()

    def move():
        for s in q.px:
            if r.random() < 0.7:
                q.px[s] = round(q.px[s] * r.choice((0.9, 0.96, 0.99, 1.01, 1.05, 1.12)), 2)

    ops = [v.buy] * 5 + [v.sell] * 3 + [v.buy_back, v.dividend, v.fee, v.spin_off, v.ticker, v.merger, v.credit]

    def session(k):
        for i in range(k):
            move()
            v.check((i, "prices"))
            op = r.choice(ops)
            op()
            v.check((i, op.__name__))
            if r.random() < 0.25:
                restart()
                v.check((i, "restart"))

    for _ in range(3):
        v.buy()
    session(5)
    a.eng.day.last_m = 389
    a.clock.t = a.open1 + timedelta(minutes=391)
    a.eng._finalize_day()
    b = a.eng.ledger.book(a.rid)
    assert b.closes[-1].close_equity == pytest.approx(v.cash + b.closes[-1].invested, abs=1e-6)

    # the night: a restart or another host, fills of the day before read late, the close corrected before or after
    way = r.choice(("on", "restart", "takeover"))
    a.clock.t = a.open1 + timedelta(hours=9)
    if way == "takeover":
        _take_over(a, tmp_path)
        q.attach()
        v.tol = 0.05  # its rows are in cents
    elif way == "restart":
        restart(open_now=False)

    def official():
        c = a.eng.ledger.book(a.rid).closes[-1]
        a.eng._book("official_close", {"run_id": a.rid, "session": DAY1, "prices": {
            price_key(p["strategy"], p["symbol"]): round(p["mark"] * r.choice((0.99, 1.0, 1.01)), 2)
            for p in c.positions}})

    night = [lambda: v.buy(DAY1), lambda: v.sell(DAY1), v.fee, official]
    r.shuffle(night)
    for f in night:
        f()
    a.clock.t = a.open2 + timedelta(minutes=1, seconds=7)
    if r.random() < 0.5:
        restart(open_now=False)
    start()
    v.day = DAY2
    v.check("the next morning")
    v.split()
    v.check("split")
    if r.random() < 0.5:
        v.buy(DAY1)
        v.check("a late buy after the start")
        v.sell(DAY1)
        v.check("a late sale after the start")
    session(6)
    a.clock.t = a.open2 + timedelta(minutes=391)
    a.eng._finalize_day()
    b = a.eng.ledger.book(a.rid)
    assert b.closes[-1].close_equity == pytest.approx(v.cash + b.closes[-1].invested, abs=v.tol)
    return a


@pytest.mark.parametrize("seed", range(N))
def test_the_equity_is_what_the_account_really_has_at_every_moment(seed, tmp_path, monkeypatch):
    a = _play(seed, tmp_path, monkeypatch)
    # the run without its book never moved, so its peak is the pot, in the engine and as saved
    assert a.eng.peak == pytest.approx(POT, abs=0.06)
    assert float(a.eng.run["peak_equity"]) == pytest.approx(POT, abs=0.06)
    again = Ledger.fold(a.eng.journal.entries()).book(a.rid)
    assert again.day_mark_by == a.eng.ledger.book(a.rid).day_mark_by
    assert [c.close_equity for c in again.closes] == [c.close_equity for c in a.eng.ledger.book(a.rid).closes]


# ---------------------------------------------------------------- the limits that read it

def _held_over_a_close(tmp_path, monkeypatch, part=0.45, **kw):
    a = Account(tmp_path, monkeypatch, line=100.0, **kw)
    a.ticks(a.open1, 0, 30)
    px = float(a.eng.market.last_close("B"))
    _trade(a, "B", "buy", int(part * POT // px), 1, DAY1)
    a.ticks(a.open1, 30, 32)
    a.ticks(a.open1, 388, 390)
    a.after_close(a.open1)
    a.ticks(a.open2, 0, 1)
    q = Quotes(a)
    q.px["B"] = float(a.eng.ledger.book(a.rid).sleeves[(MD, "B")].mark)
    return a, q


def _top_up(a, q, factor, part, minute=1):
    q.px["B"] = round(q.px["B"] * factor, 2)
    _trade(a, "B", "buy", int(part * POT // q.px["B"]), 2, DAY2)
    a.ticks(a.open2, minute, minute + 3)


@pytest.mark.parametrize("factor", [1.09, 0.95])
def test_a_large_top_up_ends_and_halts_nothing_and_leaves_the_peak(factor, tmp_path, monkeypatch):
    a, q = _held_over_a_close(tmp_path, monkeypatch, part=0.2)
    a.eng.daily_loss_cap = lambda: 1.5
    _top_up(a, q, factor, 0.75)
    assert _halts(a) == [] and a.eng.run["status"] == "running" and not a.eng.day.halted
    assert a.eng.peak == pytest.approx(POT, abs=0.01) and a.eng.run["peak_equity"] == pytest.approx(POT, abs=0.01)
    b, row = a.eng.ledger.book(a.rid), a.store.tables["ledger"][-1]
    assert row["equity_venue"] == pytest.approx(b.cash + b.sleeves[(MD, "B")].qty * q.px["B"], abs=0.01)
    assert row["cash"] == pytest.approx(row["multi_day"]["cash_ledger"], abs=0.02)


def test_a_loss_after_a_top_up_on_an_up_day_is_not_hidden_from_the_daily_stop(tmp_path, monkeypatch):
    """Up 10%, more bought there, then down again: a real loss of 4.5%. The false profit of the buy hid it."""
    a, q = _held_over_a_close(tmp_path, monkeypatch)
    a.eng.daily_loss_cap = lambda: 3.0
    _top_up(a, q, 1.10, 0.45)
    assert not a.eng.day.halted
    q.px["B"] = round(q.px["B"] / 1.10, 2)
    a.ticks(a.open2, 4, 5)
    assert [k for k, _ in _halts(a)] == ["daily_stop"]


def test_a_ticker_change_into_a_held_stock_keeps_the_equity():
    """The held stock's mark became the mark of the other's shares too (the finding's second remark)."""
    led = Ledger()
    led.apply("run", {"run_id": 1, "amount": POT})
    for s, px in (("OLD", 100.0), ("NEW", 50.0)):
        led.apply("fill", {"run_id": 1, "strategy": MD, "symbol": s, "side": "buy", "qty": 10, "px": px,
                           "session": DAY1})
    led.apply("mark", {"run_id": 1, "session": DAY1, "prices": {f"{MD}|OLD": 90.0, f"{MD}|NEW": 60.0}, "md": [MD]})
    led.apply("symbol_change", {"run_id": 1, "symbol": "OLD", "new_symbol": "NEW", "ex_date": DAY2, "ref": "x"})
    b = led.book(1)
    assert b.day_mark_by == {MD: -300.0} and b.sleeves[(MD, "NEW")].mark == 60.0
    assert b.day_by.get(MD, 0.0) == 0.0  # nothing was sold: the close reports no result


def test_a_restart_on_the_first_day_measures_from_the_pot(tmp_path, monkeypatch):
    """Before the first close the start equity was the pot with everything booked so far (dividends, fees)."""
    a = Account(tmp_path, monkeypatch, line=100.0)
    a.ticks(a.open1, 0, 2)
    b = a.eng.ledger.book(a.rid)
    _trade(a, "B", "buy", 20, 1, DAY1)
    a.eng._book_dividend_by(b, "B", DAY1, 200.0, {MD: 1.0}, "d1")
    a.eng._book("fee", {"run_id": a.rid, "amount": -3.0, "date": DAY1, "ref": "f1"})
    eq = a.eng.equity_now()[0]
    a.restart()
    a.ticks(a.open1, 2, 3)
    assert a.eng.day.start_equity == POT
    b = a.eng.ledger.book(a.rid)
    px = float(a.eng.market.last_close("B"))
    assert a.eng.equity_now()[0] == pytest.approx(b.cash + 20 * px, abs=1e-6)
    assert eq == pytest.approx(POT + 200.0 - 3.0 - 0.5, abs=1e-6)
