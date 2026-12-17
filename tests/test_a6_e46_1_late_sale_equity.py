"""Audit 6, E46-1 (#1545): a multi-day sale booked after the day was closed (or at start-up, or before a mid-session
restart) never reached the reported equity, and the run-end check could then sell the whole book.

The realised result of a multi-day sale reached `Book.days` only through the session's `Day` object, which the `mark`
entry copied once. A fill booked with no day (start-up), into a finalised day (a closing-auction fill read one tick
after the first closed tick) or before a restart (the day is rebuilt from the `trade` table) was lost: the ledger's
cash was right, `close_equity` was not, and `eq - book_pnl` showed a false loss. Now the ledger keeps every rule's
realised result since the last close itself (restart-safe: it is folded from the journal), the `mark` entry names the
multi-day rules, and the close (and the minute's equity) take their result from the ledger. A late fill counts at the
next close."""

from __future__ import annotations

import math

from test_failsafe_drills import MD
from test_live_daily_engine import DailyAccount, _book_b

from kaibot.engine.ledger import Ledger
from kaibot.risk.gate import intraday_equity, run_drawdown_reached

R = "rule_md"


def _ledger():
    led = Ledger()
    led.apply("run", {"run_id": 1, "amount": 10_000.0})
    led.apply("fill", {"run_id": 1, "strategy": R, "symbol": "AAA", "side": "buy", "qty": 10, "px": 100.0,
                       "fees": 0.0, "session": "2026-12-01"})
    led.apply("mark", {"run_id": 1, "session": "2026-12-01", "prices": {f"{R}|AAA": 100.0}, "pnl_venue": 0.0,
                       "pnl_shadow": 0.0, "md": [R]})
    return led


def test_e46_1_a_sale_booked_after_the_close_counts_at_the_next_close():
    led = _ledger()
    led.apply("mark", {"run_id": 1, "session": "2026-12-02", "prices": {f"{R}|AAA": 140.0}, "pnl_venue": 0.0,
                       "pnl_shadow": 0.0, "md": [R]})
    led.apply("fill", {"run_id": 1, "strategy": R, "symbol": "AAA", "side": "sell", "qty": 10, "px": 140.0,
                       "fees": 0.0, "session": "2026-12-02"})  # booked after the day was closed
    b = led.book(1)
    assert b.day_by == {R: 400.0} and b.day_mark_by == {R: 0.0}
    led.apply("mark", {"run_id": 1, "session": "2026-12-03", "prices": {}, "pnl_venue": 0.0, "pnl_shadow": 0.0,
                       "md": [R]})
    c = b.closes[-1]
    assert c.close_equity == c.close_equity_venue == 10_400.0  # before: 10,000 against 10,400
    assert c.pnl_venue == c.pnl_shadow == 400.0  # the sale's result against cost (its gain to the mark leaves
    # the open term at the same time)
    assert b.day_by == {} and b.day_mark_by == {}


def test_e46_1_a_sale_booked_the_same_day_is_reported_once():
    led = _ledger()
    led.apply("fill", {"run_id": 1, "strategy": R, "symbol": "AAA", "side": "sell", "qty": 10, "px": 140.0,
                       "fees": 1.0, "session": "2026-12-02"})
    b = led.book(1)
    assert b.day_mark_by == {R: 399.0}  # the day's move against the last close mark
    led.apply("mark", {"run_id": 1, "session": "2026-12-02", "prices": {}, "pnl_venue": 0.0, "pnl_shadow": 0.0,
                       "md": [R]})
    c = b.closes[-1]
    assert c.close_equity == c.close_equity_venue == 10_399.0
    assert c.pnl_venue == c.pnl_shadow == 399.0


def test_e46_1_an_old_mark_without_the_rules_is_folded_as_before():
    led = _ledger()
    led.apply("fill", {"run_id": 1, "strategy": R, "symbol": "AAA", "side": "sell", "qty": 10, "px": 140.0,
                       "fees": 0.0, "session": "2026-12-02"})
    led.apply("mark", {"run_id": 1, "session": "2026-12-02", "prices": {}, "pnl_venue": 400.0,
                       "pnl_shadow": 400.0})  # an older release: the Day carried the result
    c = led.book(1).closes[-1]
    assert c.close_equity == 10_400.0 and led.book(1).day_by == {}


def test_e46_1_a_multi_day_sale_booked_after_the_close_reaches_the_equity_and_ends_nothing(tmp_path, monkeypatch):
    a = DailyAccount(tmp_path, monkeypatch)
    px0 = _book_b(a)
    a.ticks(a.open1, 30, 390)
    a.after_close(a.open1)  # DAY1 closed with B held at its close mark
    b = a.eng.ledger.book(a.rid)
    sl = b.sleeves[(MD, "B")]
    mark, qty = sl.mark, sl.qty
    sale_px = mark * 1.4
    # the closing-auction sale's activity is read only now, after the day was finalised
    a.broker.pos.pop("B", None)
    a.eng._book("fill", {"run_id": a.rid, "strategy": MD, "symbol": "B", "side": "sell", "qty": qty, "px": sale_px,
                         "fees": 0.0, "coid": f"kb{a.rid}-{MD}-B-20260803-sell-1", "session": "2026-08-03"})
    a.ticks(a.open2, 0, 1)  # the next session starts from DAY1's close
    venue = b.cash + sum(s.qty * (s.mark or s.avg_cost) for s in b.sleeves.values() if s.qty > 1e-9)
    assert math.isclose(venue, b.amount + qty * (sale_px - px0), abs_tol=0.01)
    eq, _ = a.eng.equity_now()  # before: short by qty x (sale - mark)
    assert math.isclose(eq, venue, abs_tol=0.01), (eq, venue)
    eq_i = intraday_equity(eq, a.eng._book_pnl())
    assert math.isclose(eq_i, b.amount, abs_tol=0.01)  # the run's own (intraday) equity: no false loss
    assert not run_drawdown_reached(b.amount, eq_i, 4.0)


def test_e46_1_a_sale_booked_at_start_up_with_no_day_reaches_the_next_close():
    led = _ledger()  # the day of the sale was never opened by this process (a restart before the fill was read)
    led.apply("fill", {"run_id": 1, "strategy": R, "symbol": "AAA", "side": "sell", "qty": 10, "px": 140.0,
                       "fees": 0.0, "session": "2026-12-02"})
    led.apply("mark", {"run_id": 1, "session": "2026-12-02", "prices": {}, "pnl_venue": 0.0, "pnl_shadow": 0.0,
                       "md": [R]})  # `_finalize_missed`: the Day has no result, the ledger has
    c = led.book(1).closes[-1]
    assert c.close_equity == c.close_equity_venue == 10_400.0
