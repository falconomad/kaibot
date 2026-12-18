"""#1590 E16-5 (audit 6). Written before the fix.

`_finalize_day` writes `daily_result` first, then `_close_ledger` (the `mark`). A kill or an exception between the
two (the close's broker reads) left the session with no ledger close, and `_finalize_missed` returned as soon as it
found the `daily_result` row: the hole stayed for good (next day's sizing equity and the daily stop's base one
session old, `ledger_day` missing). A restart after the close now writes the missing close."""

from __future__ import annotations

from datetime import timedelta

from test_engine import synth_frames
from test_ledger_engine import D2, build, calm, offer, open_utc, rows, session

from kaibot.engine.journal import Journal, JournalStore


def test_e16_5_a_session_whose_ledger_close_failed_is_closed_at_the_next_start(tmp_path, monkeypatch):
    path = tmp_path / "journal.sqlite"
    frames = calm(synth_frames())
    eng, broker, clock, store = build(tmp_path, frames, D2, store=JournalStore(Journal(path)))
    offer(eng, D2)

    def killed(d):
        raise RuntimeError("killed during the close's broker reads")

    monkeypatch.setattr(eng, "_close_ledger", killed)
    session(eng, broker, clock, D2)
    assert len(rows(store, "daily_result")) == 1, "the day's result was written"
    assert rows(store, "ledger_day") == [] and not store.journal.entries(kinds=("mark",))
    store.journal.close()

    clock.t = open_utc(D2) + timedelta(hours=9)  # 18:30 ET, market closed
    store2 = JournalStore(Journal(path))
    eng2, *_ = build(tmp_path, frames, D2, store=store2, clock=clock, broker=broker, new_run=False)
    eng2.tick()
    eng2.tick()
    marks = [b for *_, b in store2.journal.entries(kinds=("mark",))]
    assert [m["session"] for m in marks] == [D2]
    ld = rows(store2, "ledger_day")
    assert [r["session"] for r in ld] == [D2]
    b = eng2.ledger.book(eng2.run["id"])
    assert b.closes and b.closes[-1].session == D2
    assert len(rows(store2, "daily_result")) == 1
    store2.journal.close()
