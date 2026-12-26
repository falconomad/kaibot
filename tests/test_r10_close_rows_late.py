"""R10-ENGINE-2: a stop, or one failed write, between the close's journal entry and its rows lost that session for good.

At 16:00 the close is journalled; then the engine asks the broker three things and writes `ledger_position` and
`ledger_day`. Gone in between, the next start saw the close in the journal and wrote nothing: the results, the
statement and a takeover missed that day. Now the rows are written at the next session start or closed tick, once,
with the figures of an engine that stayed up. Harness: the live process's engine on the simulated venue, its rows in
the journal."""

from __future__ import annotations

import sqlite3

import pytest
from test_ended_run_last_close import COLS, evening, minutes, send, stopped, world
from test_failsafe_drills import DAY1, DAY2, MD
from test_w1_official_close import World, et

POS = ("strategy", "symbol", "qty", "avg_cost", "mark", "priced", "opened_session", "dividends", "stop_px",
       "stop_state")
STEPS = ("positions read", "multi_day_close_state", "ledger_position", "ledger_day")


def book(w: World) -> dict:
    """Every row of the run's two closes, without the time it was written."""
    days = [r for r in w.store.tables.get("ledger_day", []) if r["run_id"] == w.rid and r["session"] <= DAY2]
    pos = [r for r in w.store.tables.get("ledger_position", []) if r["run_id"] == w.rid and r["session"] <= DAY2]
    states = [e["payload"] for e in w.store.tables["event"] if e["type"] == "multi_day_close_state"
              and e["run_id"] == w.rid and e["payload"]["session"] <= DAY2]
    return {"days": sorted((r["session"], *(r[c] for c in COLS)) for r in days),
            "positions": sorted((r["session"], *map(str, (r[c] for c in POS))) for r in pos),
            "states": sorted(states, key=lambda s: s["session"])}


def strike(w: World, step: str, error: type[BaseException]) -> list:
    """The next close is journalled; its `step` then fails, once."""
    hit: list = []

    def once(real, when):
        def call(*a, **k):
            marked = [b for *_, b in w.eng.journal.entries(kinds=("mark",))]
            if not hit and len(marked) > n and when(*a):
                hit.append(step)
                raise error("struck")
            return real(*a, **k)
        return call

    n = len(w.eng.journal.entries(kinds=("mark",)))
    if step == "positions read":  # inside `_md_stops` and `_reconcile`: only a kill gets through
        w.broker.positions = once(w.broker.positions, lambda *a: True)
    elif step == "multi_day_close_state":
        w.store.event = once(w.store.event, lambda kind, *a: kind == step)
    else:
        w.store.upsert = once(w.store.upsert, lambda table, *a: table == step)
    return hit


def closed(w: World, day: str) -> None:
    for t in ("16:01", "16:02", "16:31", "16:32", "20:30"):
        w.at(day, t)


@pytest.fixture
def held(tmp_path, monkeypatch):
    """A run that holds B since the first day; its first close is there and official."""
    n = iter(range(9))
    return lambda: world(tmp_path / str(next(n)), monkeypatch)


@pytest.fixture
def want(held) -> dict:
    w = held()
    w.session(DAY2)
    closed(w, DAY2)
    got = book(w)
    assert [d[0] for d in got["days"]] == [DAY1, DAY2] and len(got["states"]) == 2
    return got


def late(w: World) -> list[str]:
    return [e["day"] for e in w.events("session_finalized_late") if e.get("only") == "rows"]


@pytest.mark.parametrize("step, back", [
    *((s, "2026-08-04 16:40") for s in STEPS), ("ledger_position", "2026-08-05 08:00"),
    ("ledger_day", "2026-08-08 12:00")])
def test_a_stop_after_the_closes_entry_loses_no_rows(held, want, step, back):
    """The engine is back the same evening, the next morning, or on Saturday, with sessions missed."""
    w = held()
    w.session(DAY2)
    hit = strike(w, step, KeyboardInterrupt)
    with pytest.raises(KeyboardInterrupt):
        w.at(DAY2, "16:01")
    assert hit and [d[0] for d in book(w)["days"]] == [DAY1]
    w.clock.t = et(*back.split())
    w.broker.__dict__.pop("positions", None)
    w.restart()
    for _ in range(3):
        w.eng.tick()
    assert book(w) == want and late(w) == [DAY2]
    w.restart()
    w.eng.tick()
    assert book(w) == want and late(w) == [DAY2]  # once
    marks = [b["session"] for *_, b in w.eng.journal.entries(kinds=("mark",))]
    assert marks == [DAY1, DAY2] + ["2026-08-07"] * back.startswith("2026-08-08")


@pytest.mark.parametrize("step", STEPS[1:])
def test_a_failed_write_is_made_good_at_the_next_tick(held, want, step):
    w = held()
    w.session(DAY2)
    hit = strike(w, step, sqlite3.OperationalError)
    closed(w, DAY2)
    assert hit and book(w) == want and late(w) == [DAY2] and w.events("engine_error") == []


@pytest.mark.parametrize("sold", [False, True])
def test_rows_written_in_the_next_session_are_those_of_the_close(held, want, sold):
    """The first close has no rows: they are written at the next session start, or later, after B was sold in it."""
    w = held()  # its first close is whole: take the rows away, as if the write had never been made
    for t in ("ledger_day", "ledger_position"):
        w.store.tables[t][:] = [r for r in w.store.tables[t] if r["session"] != DAY1]
    first = {k: [x for x in v if (x["session"] if k == "states" else x[0]) == DAY1] for k, v in want.items()}
    if sold:
        w.session(DAY2, 0, 30)
        assert not [d for d in book(w)["days"] if d[0] == DAY1]  # this process wrote them once: it does not look again
        px = float(w.feed.history.last_close("B", w.clock()))
        w.eng._book("fill", {"run_id": w.rid, "strategy": MD, "symbol": "B", "side": "sell", "px": px, "fees": 0.0,
                             "qty": w.broker.pos.pop("B")["qty"], "session": DAY2,
                             "coid": f"kb{w.rid}-{MD}-B-20260804-sell-1"})
    w.eng._rows_seen.clear()  # as in a new process
    w.eng.day = None
    w.session(DAY2, 30 if sold else 0, 31)
    got = book(w)
    assert [d for d in got["days"] if d[0] == DAY1] == first["days"]
    assert [p for p in got["positions"] if p[0] == DAY1] == first["positions"] and got["states"] == first["states"]
    (d,) = [r for r in w.store.tables["ledger_day"] if r["session"] == DAY1]
    assert d["reconciled"]["ok"] is (None if sold else True)  # today's broker says nothing about it
    w.session(DAY2, 31)
    closed(w, DAY2)
    assert [d[0] for d in book(w)["days"]] == [DAY1, DAY2] and book(w)["days"][0] == first["days"][0]


@pytest.mark.parametrize("restart", [False, True])
def test_the_last_day_of_a_run_that_was_stopped(tmp_path, monkeypatch, restart):
    up = stopped(tmp_path / "up", monkeypatch)
    minutes(up, 95, 389)
    evening(up)
    w = stopped(tmp_path / "down", monkeypatch)
    minutes(w, 95, 389)
    hit = strike(w, "ledger_day", KeyboardInterrupt if restart else sqlite3.OperationalError)
    if restart:
        with pytest.raises(KeyboardInterrupt):
            w.at(DAY2, "16:01")
        send(w, "new_run", {"amount_usd": 5000, "level": "balanced"})
        w.restart()
    evening(w)
    assert hit and book(w) == book(up)


def test_a_write_that_keeps_failing_is_said_once_and_the_session_goes_on(held, want):
    w = held()
    w.session(DAY2)
    real = w.store.upsert

    def full(table, *a, **k):
        if table == "ledger_day":
            raise sqlite3.OperationalError("disk full")
        return real(table, *a, **k)

    w.store.upsert = full
    for t in ("16:01", "16:02", "16:03"):
        w.at(DAY2, t)
    assert [e["step"] for e in w.events("engine_error")] == ["close_rows"]
    w.store.upsert = real
    closed(w, DAY2)
    assert book(w) == want
