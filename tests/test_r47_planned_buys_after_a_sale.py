"""R47-WEB-1: the day's planned buys after the whole book was sold in the same session. Written before the fix.

At 15:50 the engine keeps each planned buy at its target shares for the fail-safes (`_md_plan`, #333, #342). After
"Sell everything", a new run or the book's own end line, minutes later, the plan still counted: the row of a stock
just sold was written again as a holding opened today at the last price, and the close zeroed it with that cost and
day, so the closed list showed a second, wrong holding.

The rows are the dead-man's safety net: a buy the venue may still fill, or has filled unbooked, keeps its row."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

import pandas as pd
import pytest
from test_failsafe_drills import DAY1, DAY2, MD
from test_live_daily_engine import SEND, DailyAccount, WantsB

from kaibot.engine import live_daily as ld
from kaibot.engine.orders import LOST_UNANSWERED, St
from kaibot.strategies.base import TargetList

HELD = 2


@dataclass(frozen=True)
class WantsMoreB(WantsB):
    """Also when B is held: its full weight again (a top-up)."""

    def on_event(self, ctx):
        return TargetList(self.name, ctx.fill_session, {"B": 1.0}, features={"keep": [], "buy": ["B"], "sell": {}},
                          resize=True)


def _account(tmp_path, monkeypatch, held=HELD) -> DailyAccount:
    """DAY2 before the send: `held` shares of B since DAY1, and a decision to have more of it."""
    a = DailyAccount(tmp_path, monkeypatch)
    s = WantsMoreB()
    a.rule = ld.Rule(s, ld.live_builder(s, a.rule.builder.limits))
    a.eng.journal.close()
    a.eng = a.engine()
    a.quiet(a.eng)
    a.eng.startup()
    a.ticks(a.open1, 0, 3)
    if held:
        px = float(a.eng.market.last_close("B"))
        a.broker.pos["B"] = {"qty": held, "avg_entry_price": px}
        a.eng._book("fill", {"run_id": a.rid, "strategy": MD, "symbol": "B", "side": "buy", "qty": held, "px": px,
                             "fees": 0.0, "coid": f"kb{a.rid}-{MD}-B-20260803-buy-1", "session": DAY1})
    a.ticks(a.open1, 386, 390)
    a.after_close(a.open1)
    a.ticks(a.open2, SEND - 3, SEND)
    return a


def _command(a, kind="flatten_and_stop", payload=None):
    a.store.insert("command", {"kind": kind, "payload": payload or {}, "idempotency_key": f"k-{kind}",
                               "applied_at": None})


def _loop(a, k0, k1):
    """As the main loop: the commands, then the tick, minute by minute of DAY2."""
    for k in range(k0, k1):
        a.broker.advance(pd.Timestamp(a.open2 + timedelta(minutes=k)))
        a.clock.t = a.open2 + timedelta(minutes=k + 1, seconds=7)
        a.eng.apply_commands()
        a.eng.tick()


def _row(a, rid=None) -> dict | None:
    rows = [r for r in a.store.tables.get("ledger_position", [])
            if str(r["session"]) == DAY2 and r["symbol"] == "B" and r["run_id"] == (rid or a.rid)]
    assert len(rows) < 2
    return rows[0] if rows else None


def _orders(a, side):
    return [o for o in a.broker.orders.values() if o["symbol"] == "B" and o["side"] == side]


@pytest.mark.parametrize("kind,payload", [("flatten_and_stop", {}),
                                          ("new_run", {"amount_usd": 9_000.0, "level": "balanced"})])
def test_a_top_up_sold_again_minutes_later_stays_one_holding(tmp_path, monkeypatch, kind, payload):
    a = _account(tmp_path, monkeypatch)
    _loop(a, SEND, SEND + 2)  # sent 15:50, booked 15:51
    (buy,) = _orders(a, "buy")
    target = HELD + float(buy["qty"])
    assert a.eng.ledger.book(a.rid).sleeves[(MD, "B")].qty == target and float(_row(a)["qty"]) == target
    cost = _row(a)["avg_cost"]
    _command(a, kind, payload)
    _loop(a, SEND + 2, SEND + 5)
    assert "B" not in a.broker.pos or kind == "new_run"
    r = _row(a)
    assert (float(r["qty"]), str(r["opened_session"]), r["avg_cost"]) == (0.0, DAY1, cost)
    a.ticks(a.open2, SEND + 5, 390)
    a.after_close(a.open2)
    r = _row(a)
    assert (float(r["qty"]), str(r["opened_session"]), r["avg_cost"]) == (0.0, DAY1, cost)


def test_a_restart_while_everything_is_being_sold_does_not_bring_the_stock_back(tmp_path, monkeypatch):
    """The new process does not know the plan; an unfinished send gives it again, with every stock sold since."""
    a = _account(tmp_path, monkeypatch)
    _loop(a, SEND, SEND + 2)
    cost = _row(a)["avg_cost"]
    a.broker.script.fills("B", [2.0, 1000.0])  # sold in two parts, the restart between them
    _command(a)
    a.eng.apply_commands()
    _loop(a, SEND + 2, SEND + 3)
    a.restart()
    assert a.eng._cmd_waiting and a.eng.run is not None
    a.eng._md_positions_planned(date.fromisoformat(DAY2), MD, {"B": 99})  # the send step of the new process
    left = a.eng.ledger.book(a.rid).sleeves
    assert float(_row(a)["qty"]) == (left[(MD, "B")].qty if (MD, "B") in left else 0.0)
    _loop(a, SEND + 3, SEND + 7)
    assert "B" not in a.broker.pos
    a.ticks(a.open2, SEND + 7, 390)
    a.after_close(a.open2)
    r = _row(a)
    assert (float(r["qty"]), str(r["opened_session"]), r["avg_cost"]) == (0.0, DAY1, cost)


def test_a_partly_filled_sale_keeps_the_rest_as_the_holding_it_is(tmp_path, monkeypatch):
    a = _account(tmp_path, monkeypatch)
    _loop(a, SEND, SEND + 2)
    cost, had = _row(a)["avg_cost"], float(_row(a)["qty"])
    a.broker.script.fills("B", [2.0])
    _command(a)
    a.eng.apply_commands()
    seen = []
    for k in range(SEND + 2, SEND + 6):
        _loop(a, k, k + 1)
        seen.append((float(_row(a)["qty"]), str(_row(a)["opened_session"]), _row(a)["avg_cost"]))
    assert (had - 2.0, DAY1, cost) in seen and {s[1:] for s in seen} == {(DAY1, cost)}


def test_a_refused_sale_keeps_the_row_of_the_whole_holding(tmp_path, monkeypatch):
    a = _account(tmp_path, monkeypatch)
    _loop(a, SEND, SEND + 2)
    had = float(_row(a)["qty"])
    a.broker.script.reject("B", times=50)
    _command(a)
    a.eng.apply_commands()
    a.eng._md_filled = True  # another stock's sale was booked
    _loop(a, SEND + 2, SEND + 4)
    assert a.broker.pos["B"]["qty"] == had and a.eng.run is not None
    assert (float(_row(a)["qty"]), str(_row(a)["opened_session"])) == (had, DAY1)


def test_the_books_own_end_line_after_the_send_leaves_one_holding(tmp_path, monkeypatch):
    a = _account(tmp_path, monkeypatch)
    _loop(a, SEND, SEND + 2)
    cost = _row(a)["avg_cost"]
    a.eng._book_end(a.rid, 10_000.0, 7_000.0, 21.0, [MD])
    _loop(a, SEND + 2, SEND + 5)
    assert "B" not in a.broker.pos and a.eng.run is not None
    r = _row(a)
    assert (float(r["qty"]), str(r["opened_session"]), r["avg_cost"]) == (0.0, DAY1, cost)


# ------------------------------------------------------------------ what the fail-safes still need


def test_a_buy_still_working_when_the_sale_begins_keeps_its_row_and_its_late_fill(tmp_path, monkeypatch):
    """The buy rests at the venue, its cancel comes too late and it fills: after every pass the row covers what the
    venue holds or may still fill (what the dead-man keeps), until the shares are sold."""
    a = _account(tmp_path, monkeypatch, held=0)
    a.broker.script.hold("B", bars=3)
    _loop(a, SEND, SEND + 1)
    (buy,) = _orders(a, "buy")
    q, real, calls = float(buy["qty"]), a.broker.cancel, []
    a.broker.cancel = lambda oid, *x, **k: calls.append(oid)  # the venue does not act on the cancel in time
    _command(a)
    a.eng.apply_commands()
    assert calls and a.eng._cmd_waiting and buy["status"] in ("new", "accepted")
    seen = []
    for k in range(SEND + 1, SEND + 8):
        a.eng._md_filled = True  # another stock's sale was booked: today's rows are written again
        _loop(a, k, k + 1)
        may = q if buy["status"] in ("new", "accepted") else float((a.broker.pos.get("B") or {}).get("qty") or 0)
        seen.append((buy["status"], float(_row(a)["qty"]) if a.eng.run else 0.0, may))
        assert seen[-1][1] >= may, seen
    a.broker.cancel = real
    assert seen[0][:2] == (seen[0][0], q) and seen[0][0] != "filled" and ("filled", q, q) in seen, seen
    assert "B" not in a.broker.pos and a.eng.run is None  # sold once the fill was booked; the run ended
    assert float(_row(a)["qty"]) == 0.0


def test_a_filled_buy_not_booked_yet_keeps_its_row_while_everything_is_sold(tmp_path, monkeypatch):
    a = _account(tmp_path, monkeypatch, held=0)
    a.broker.script.hold("B", bars=None)
    _loop(a, SEND, SEND + 1)
    (r,) = [x for x in a.eng.daily.om.orders.values() if x.side == "buy" and x.session == DAY2]
    r.state, r.cum = St.FILLED, r.qty  # the venue: filled; its activity is not here yet
    a.eng._cmd_waiting["9"] = "flatten and stop pending"
    a.eng._md_rows(date.fromisoformat(DAY2), "test")
    assert float(_row(a)["qty"]) == r.qty


def test_a_buy_called_lost_keeps_its_row_while_everything_is_sold(tmp_path, monkeypatch):
    a = _account(tmp_path, monkeypatch, held=0)
    a.broker.script.hold("B", bars=None)
    _loop(a, SEND, SEND + 1)
    (r,) = [x for x in a.eng.daily.om.orders.values() if x.side == "buy" and x.session == DAY2]
    r.state, r.reason = St.REJECTED, LOST_UNANSWERED
    a.eng._cmd_waiting["9"] = "flatten and stop pending"
    a.eng._md_rows(date.fromisoformat(DAY2), "test")
    assert float(_row(a)["qty"]) == r.qty


def test_without_a_sale_of_everything_the_plan_counts_as_before(tmp_path, monkeypatch):
    """A daily stop, a pause or another stock's fill: the planned buy not sent yet keeps its row (#342)."""
    a = _account(tmp_path, monkeypatch, held=0)
    day = date.fromisoformat(DAY2)
    a.eng._md_positions_planned(day, MD, {"B": 7})
    a.eng._md_rows(day, "daily-path fills booked")
    assert float(_row(a)["qty"]) == 7.0


def test_a_new_run_of_the_same_session_has_its_own_plan(tmp_path, monkeypatch):
    """The old run's planned buys are no holding of the new run, and the new run's own reach the fail-safes even when
    the old run had planned as many."""
    a = _account(tmp_path, monkeypatch, held=0)
    day, old = date.fromisoformat(DAY2), a.rid
    daily = a.eng.daily
    t = [ld.Target(MD, "B", 7, 10.0, {})]
    daily._before_send(MD, day, t, {})
    assert float(_row(a)["qty"]) == 7.0
    a.eng._cmd_waiting.clear()
    _command(a, "new_run", {"amount_usd": 9_000.0, "level": "balanced"})
    a.eng.apply_commands()
    new = a.eng.run["id"]
    assert new != old
    a.eng._md_rows(day, "daily-path fills booked")
    assert _row(a, new) is None or float(_row(a, new)["qty"]) == 0.0
    daily._manager()
    daily._before_send(MD, day, t, {})
    assert float(_row(a, new)["qty"]) == 7.0
