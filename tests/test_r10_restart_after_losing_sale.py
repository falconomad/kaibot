"""R10-ENGINE-1: a restart after losing sales set the run's peak too high and ended the run.

The run's own (intraday) end is measured on the equity less the multi-day book's P&L (`gate.intraday_equity`). The
session start took the equity of the last close less the book's P&L of the moment, so a start after a losing sale of
the same day added that loss to the peak: "drawdown 8% from peak", the run ended and the rest of the book was sold.
Now both figures are of the last close, and what was booked since (dividends) is in the day's equity after a restart
too. The property: the same day with and without restarts has the same peaks and the same ends at every check."""

from __future__ import annotations

import os
import random
from dataclasses import replace

import pytest
from test_failsafe_drills import DAY1, DAY2, MD
from test_live_daily_engine import DailyAccount, WantsB
from test_m9_book_end import Feed

from kaibot.engine import live_daily as ld
from kaibot.risk.gate import CUSTOM_PAPER_CEILINGS


class Account(DailyAccount):
    """The daily account with its book's end at `line` % (over the hard 27%: a Custom profile's on paper)."""

    def __init__(self, tmp_path, monkeypatch, line=None, **kw):
        self.line = line
        super().__init__(tmp_path, monkeypatch, **kw)

    def engine(self, journal=None):
        if self.line is not None:
            lim = replace(self.rule.builder.limits, run_drawdown_end_pct=self.line)
            self.rule = ld.Rule(WantsB(), ld.live_builder(WantsB(), lim, CUSTOM_PAPER_CEILINGS))
        return super().engine(journal)


def _trade(a, sym, side, qty, n, day):
    """A fill of the daily path: at the venue, and booked as the order manager books it."""
    px = float(a.broker.positions()[sym]["current_price"]) if sym in a.broker.pos else \
        float(a.eng.market.last_close(sym))
    held = float((a.broker.pos.get(sym) or {}).get("qty") or 0)
    left = held + (qty if side == "buy" else -qty)
    if left > 0:
        a.broker.pos[sym] = {"qty": left, "avg_entry_price": px}
    else:
        a.broker.pos.pop(sym, None)
    a.eng._book("fill", {"run_id": a.rid, "strategy": MD, "symbol": sym, "side": side, "qty": qty, "px": px,
                         "fees": 0.5, "coid": f"kb{a.rid}-{MD}-{sym}-{day.replace('-', '')}-{side}-{n}",
                         "session": day})


def _halts(a):
    return [(h["kind"], h["reason"]) for h in a.store.tables.get("halt", [])]


def _hold_b(a, part=0.8):
    a.ticks(a.open1, 0, 30)
    _trade(a, "B", "buy", int(part * 10_000 // float(a.eng.market.last_close("B"))), 1, DAY1)
    a.ticks(a.open1, 30, 32)
    a.ticks(a.open1, 388, 390)
    a.after_close(a.open1)


def test_a_restart_after_the_books_own_end_does_not_end_the_run(tmp_path, monkeypatch):
    """The engine sells the book at its own line itself (a 30% gap, Balanced's 21%); then it is restarted."""
    a = Account(tmp_path, monkeypatch, gap_b=0.7)
    _hold_b(a)
    a.ticks(a.open2, 0, 4)
    assert [k for k, _ in _halts(a) if k == "book_drawdown"] and "B" not in a.broker.pos
    before, peak = _halts(a), a.eng.peak
    a.restart()
    a.ticks(a.open2, 4, 8)
    assert _halts(a) == before and a.eng.run is not None and a.eng.run["status"] == "running"
    assert a.eng.peak == pytest.approx(peak, abs=0.01)


def test_a_restart_after_an_ordinary_losing_sale_keeps_the_rest_of_the_book(tmp_path, monkeypatch):
    a = Account(tmp_path, monkeypatch, gap_b=0.7, line=50.0)
    _hold_b(a)
    a.ticks(a.open2, 0, 2)
    _trade(a, "B", "sell", int(a.broker.pos["B"]["qty"]) // 2, 1, DAY2)
    a.ticks(a.open2, 2, 4)
    left = a.broker.pos["B"]["qty"]
    a.restart()
    a.ticks(a.open2, 4, 8)
    assert a.eng.run is not None and a.broker.pos["B"]["qty"] == left
    assert not [k for k, _ in _halts(a) if k == "run_drawdown"]


def test_a_sale_of_the_first_day_is_not_a_peak_either(tmp_path, monkeypatch):
    """No close yet: the start equity is the pot."""
    a = Account(tmp_path, monkeypatch, line=50.0)
    f = Feed(a)
    a.ticks(a.open1, 0, 30)
    _trade(a, "B", "buy", int(8_000 // float(a.eng.market.last_close("B"))), 1, DAY1)
    a.ticks(a.open1, 30, 32)
    f.bar = f.broker = 0.8
    _trade(a, "B", "sell", a.broker.pos["B"]["qty"], 1, DAY1)
    f.undo()
    a.ticks(a.open1, 32, 34)
    a.restart()
    a.ticks(a.open1, 34, 38)
    assert a.eng.run is not None and a.eng.peak == pytest.approx(10_000.0, abs=0.01)


# ---------------------------------------------------------------- the property

N = int(os.environ.get("KAIBOT_RESTART_SEEDS", "8"))
LEVELS = ("conservative", "balanced", "aggressive")


class Prices:
    """Both names at the case's prices, in the minute bars and at the broker, until the case moves them: a new peak of
    the book needs two equal readings (M9 1.1), and a restart begins that pair again. A new process reads the same."""

    def __init__(self, a):
        self.a, self.px = a, {}
        pos = a.broker.positions
        a.broker.positions = lambda: {s: {**p, "current_price": str(self.px[s])} if s in self.px else p
                                      for s, p in pos().items()}
        self.attach()

    def attach(self):
        m = self.a.eng.market
        close = m.last_close
        m.last_close = lambda s: self.px.get(s) or close(s)


def _state(a):
    e, rid = a.eng, a.rid
    b = e.ledger.book(rid)
    on = e.run is not None  # a run that ended has no day and no peak in a new process
    return {"peak": round(e.peak, 1) if on else None, "running": on,
            "book_peak": round(e._book_peak(rid) or 0, 1), "book_ended": e.daily.account.book_ended(),
            "held": {k[1]: s.qty for k, s in b.sleeves.items()}, "halts": sorted(k for k, _ in _halts(a)),
            "blocked": e.day.halted if on else None}


def _case(seed, tmp_path, monkeypatch, restarts: bool):
    """One drawn case; with `restarts` the engine is killed at drawn moments (also between a fill and the next check).
    The states after every step's checks, and the start equity less the book's P&L as each start saw them."""
    r, kill = random.Random(seed), random.Random(-seed)
    level = LEVELS[seed % 3]
    # the level's own line, an owner's line, or every net off (100: `gate.CUSTOM_PAPER_CEILINGS`)
    line = {0: {"conservative": 13.0, "balanced": 21.0, "aggressive": 27.0}[level], 1: r.choice((5.0, 9.0, 50.0)),
            2: 100.0, 3: 100.0}[seed // 3 % 4]
    a = Account(tmp_path, monkeypatch, line=line)
    a.eng.run["level"] = level
    a.store.tables["run"][0]["level"] = level
    for s in a.store.tables["segment"]:
        s["level"] = level
    p, n, out = Prices(a), 1, []
    k = 0

    def step(open_utc, day):
        nonlocal k, n
        for s in ("A", "B"):
            if r.random() < 0.6:
                p.px[s] = round(p.px[s] * r.choice((0.6, 0.75, 0.9, 0.97, 1.0, 1.03, 1.1, 1.3)), 2)
        ops = []
        for s in ("A", "B"):
            x = r.random()
            if x < 0.55:
                ops.append((s, "sell", r.choice((0.3, 0.5, 1.0))))
            elif x < 0.75:
                ops.append((s, "buy", r.choice((0.1, 0.3))))
            elif x < 0.85:
                ops.append((s, "dividend", r.choice((40.0, 300.0))))
        at = kill.randrange(4) if restarts and kill.random() < 0.6 else None
        for i in range(4):
            if i == 1 and a.eng.run is not None and not a.eng.daily.account.book_ended():
                for s, what, x in ops:
                    n += 1
                    held = float((a.broker.pos.get(s) or {}).get("qty") or 0)
                    if what == "sell" and held:
                        _trade(a, s, "sell", max(1, int(held * x)), n, day)
                    elif what == "buy":
                        px = float(a.eng.market.last_close(s))
                        if a.eng.ledger.book(a.rid).cash > x * 10_000:
                            _trade(a, s, "buy", max(1, int(x * 10_000 // px)), n, day)
                    elif what == "dividend" and held:
                        a.eng._book_dividend_by(a.eng.ledger.book(a.rid), s, day, x, {MD: 1.0}, f"d{n}")
            if at == i:
                a.restart()
                p.attach()
            a.ticks(open_utc, k, k + 1)
            k += 1
        # the book's peak needs two readings a minute apart (M9 1.1): a restart begins that pair again
        a.ticks(open_utc, k, k + 2)
        k += 2
        out.append(_state(a))

    a.ticks(a.open1, 0, 30)
    k = 30
    p.px = {s: round(float(a.eng.market.last_close(s)), 2) for s in ("A", "B")}
    for s in ("A", "B"):
        n += 1
        _trade(a, s, "buy", int(r.choice((0.2, 0.45)) * 10_000 // float(a.eng.market.last_close(s))), n, DAY1)
    for _ in range(2):
        step(a.open1, DAY1)
    a.ticks(a.open1, 388, 390)
    a.after_close(a.open1)
    out.append(_state(a))
    k = 0
    for _ in range(5):
        step(a.open2, DAY2)
    a.ticks(a.open2, 388, 390)
    a.after_close(a.open2)
    out.append(_state(a))
    return out


@pytest.mark.parametrize("seed", range(N))
def test_the_peaks_and_the_ends_are_the_same_with_and_without_restarts(seed, tmp_path, monkeypatch):
    (tmp_path / "u").mkdir()
    (tmp_path / "r").mkdir()
    quiet = _case(seed, tmp_path / "u", monkeypatch, False)
    killed = _case(seed, tmp_path / "r", monkeypatch, True)
    for i, (u, x) in enumerate(zip(quiet, killed, strict=True)):
        assert x == u, (seed, i)
