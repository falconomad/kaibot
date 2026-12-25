"""R3-ENGINE-1 (audit loop 3). Written before the fix.

A run that was replaced during a session, or stopped with a restart or a new run before that day's close, had no Day
any more, so its last session was never closed: no `ledger_day`, `ledger_position` or `daily_result`. For good, its
page showed the sold stocks as held and its result ended a session early. Harness: test_w1_official_close.World (the
live process's engine on the simulated venue)."""

from __future__ import annotations

from datetime import timedelta

import pandas as pd
import pytest
from test_failsafe_drills import DAY1, DAY2, frames
from test_w1_official_close import D0, REGULAR, World, et, official

NEW = {"amount_usd": 5000, "level": "balanced"}
COLS = ("start_equity", "close_equity", "close_equity_venue", "cash", "invested", "realized_venue", "pnl_venue",
        "pnl_shadow", "positions")


def world(path, monkeypatch) -> World:
    """A run that bought B on the first day; its first close is official."""
    path.mkdir(exist_ok=True)
    f = frames()
    daily = {"SPY": {d: official(f, "SPY", d) for d in (D0, DAY1, DAY2)}, "B": {d: official(f, "B", d)
                                                                             for d in (DAY1, DAY2)}}
    w = World(path, monkeypatch, f, daily, {DAY1: REGULAR, DAY2: REGULAR}, start=et(DAY1, "09:00"), journalled=True)
    w.hold_b()
    for t in ("16:01", "16:31", "20:30"):
        w.at(DAY1, t)
    return w


def send(w: World, kind: str, payload: dict | None = None) -> None:
    w.n = getattr(w, "n", 0) + 1
    w.store.insert("command", {"kind": kind, "payload": payload or {}, "idempotency_key": f"c{w.n}",
                               "applied_at": None})


def minutes(w: World, k0: int, k1: int) -> None:
    """The live loop's passes of the second session: the commands, then the tick (engine/__main__.py)."""
    for k in range(k0, k1):
        bar = et(DAY2, "09:30") + timedelta(minutes=k)
        w.broker.advance(pd.Timestamp(bar))
        w.clock.t = bar + timedelta(minutes=1, seconds=7)
        w.eng.apply_commands()
        w.eng.tick()


def evening(w: World) -> None:
    for t in ("16:01", "16:02", "16:31", "16:32", "20:30"):
        w.clock.t = et(DAY2, t, 7)
        w.eng.apply_commands()
        w.eng.tick()


def rows(w: World, table: str, rid, session: str = DAY2) -> list[dict]:
    return [r for r in w.store.tables.get(table, []) if r["run_id"] == rid and r["session"] == session]


def figures(w: World, rid) -> tuple:
    (d,), (r,) = rows(w, "ledger_day", rid), rows(w, "daily_result", rid)
    return {k: d[k] for k in COLS}, (r["pnl_venue"], r["pnl_shadow"], r["trades"], r["spy_ret"])


def stopped(path, monkeypatch) -> World:
    w = world(path, monkeypatch)
    minutes(w, 0, 90)
    send(w, "flatten_and_stop")
    minutes(w, 90, 95)
    assert w.eng.run is None and not w.eng.ledger.book(w.rid).sleeves
    return w


@pytest.fixture
def want(tmp_path, monkeypatch) -> tuple:
    """What the close of the last day says when the engine stays up (this case was always right)."""
    w = stopped(tmp_path / "up", monkeypatch)
    minutes(w, 95, 389)
    evening(w)
    got = figures(w, w.rid)
    assert got[0]["positions"] == 0 and got[0]["cash"] == round(w.eng.ledger.book(w.rid).cash, 2)
    return got


def check(w: World, want: tuple) -> None:
    rid = w.rid
    marks = [b for *_, b in w.eng.journal.entries(kinds=("mark",)) if b["run_id"] == rid]
    assert [m["session"] for m in marks] == [DAY1, DAY2]  # one close each, of the sessions it traded in
    assert figures(w, rid) == want  # the same figures as an engine that stayed up, to the cent
    assert all(float(r["qty"]) == 0 for r in rows(w, "ledger_position", rid))
    assert w.eng.ledger.book(rid).closes[-1].official
    assert not [e for e in w.events("ledger_mismatch")] and not w.events("engine_error")
    late = [e for e in w.store.tables["event"] if e["type"] == "session_finalized_late" and e["run_id"] == rid]
    assert [e["payload"]["day"] for e in late] == [DAY2]


def test_a_stopped_run_is_closed_after_a_restart(tmp_path, monkeypatch, want):
    w = stopped(tmp_path / "b2", monkeypatch)
    w.restart()
    minutes(w, 95, 389)
    assert rows(w, "ledger_day", w.rid) == []  # never before the bell
    evening(w)
    check(w, want)
    w.restart()
    evening(w)
    check(w, want)


def test_a_run_replaced_during_a_session_is_closed_and_the_new_run_has_its_own_day(tmp_path, monkeypatch):
    w = world(tmp_path / "c", monkeypatch)
    send(w, "new_run", NEW)
    minutes(w, 0, 389)
    new = w.eng.run["id"]
    assert new != w.rid
    evening(w)
    cash = w.eng.ledger.book(w.rid).cash
    d, r = figures(w, w.rid)
    assert d["positions"] == 0 and d["cash"] == d["close_equity_venue"] == round(cash, 2)
    assert r[0] == pytest.approx(d["close_equity"] - 10_000, abs=0.01)  # against cost, all realised today
    check(w, (d, r))
    n, _ = figures(w, new)
    assert (n["start_equity"], n["close_equity"], n["cash"]) == (5000, 5000, 5000)
    assert w.eng.ledger.book(new).closes[-1].official and w.eng.account_clean and w.eng.entry_reason() is None
    assert r[3] == figures(w, new)[1][3]  # the official return of the fund, for both


def test_a_stopped_run_is_closed_when_a_new_run_starts_the_same_day(tmp_path, monkeypatch, want):
    w = stopped(tmp_path / "d", monkeypatch)
    send(w, "new_run", NEW)
    minutes(w, 95, 389)
    evening(w)
    check(w, want)
    assert len(rows(w, "ledger_day", w.eng.run["id"])) == 1


def test_a_stopped_run_is_closed_when_the_engine_is_off_until_the_next_morning(tmp_path, monkeypatch, want):
    """The engine is off until the next morning: the close is still that day's, once."""
    w = stopped(tmp_path / "late", monkeypatch)
    send(w, "new_run", NEW)
    minutes(w, 95, 96)
    w.clock.t = et("2026-08-05", "08:00")
    w.restart()
    for _ in range(3):
        w.eng.apply_commands()
        w.eng.tick()
    check(w, want)


def test_a_kill_between_the_close_and_its_rows_leaves_no_hole(tmp_path, monkeypatch, want):
    w = stopped(tmp_path / "kill", monkeypatch)
    w.restart()
    monkeypatch.setattr(w.eng, "_ended_rows", lambda *a: (_ for _ in ()).throw(KeyboardInterrupt()))
    w.clock.t = et(DAY2, "16:01")
    with pytest.raises(KeyboardInterrupt):
        w.eng.tick()
    w.restart()
    evening(w)
    (d,) = rows(w, "ledger_day", w.rid)
    assert {k: d[k] for k in COLS} == want[0]
    assert len([1 for *_, b in w.eng.journal.entries(kinds=("mark",)) if b["session"] == DAY2]) == 1


def test_a_run_the_store_does_not_call_over_is_never_closed(tmp_path, monkeypatch):
    w = stopped(tmp_path / "over", monkeypatch)
    w.restart()
    monkeypatch.setattr(w.eng, "_run_over", lambda rid: None)
    evening(w)
    assert rows(w, "ledger_day", w.rid) == [] and rows(w, "daily_result", w.rid) == []
