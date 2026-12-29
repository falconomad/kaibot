"""R6-ENGINE-1. Written before the fix. An engine started after the close finalises the day the run traded
(`_finalize_missed`). It marked the day as looked at before it read the session's hours, so one failed calendar read
lost that day's close, or only its ledger close, until the next restart: the day was missing in Results and the
next day's result counted two days. The mark is made now once the hours are known, and a failed read is answered by
the local calendar."""

from __future__ import annotations

from datetime import timedelta

import pytest
from test_engine import synth_frames
from test_ledger_engine import D2, build, calm, offer, open_utc, rows, session

from kaibot.broker.protocol import BrokerError
from kaibot.engine import live_daily
from kaibot.engine.journal import Journal, JournalStore


def _restarted(tmp_path, monkeypatch, only_ledger: bool):
    """The engine after a restart at 18:30 ET: D2 was traded and nobody finalised it, or only its ledger close is
    missing."""
    path, frames = tmp_path / "journal.sqlite", calm(synth_frames())
    eng, broker, clock, store = build(tmp_path, frames, D2, store=JournalStore(Journal(path)))
    offer(eng, D2)

    def killed(*a):
        raise RuntimeError("killed at the close")

    monkeypatch.setattr(eng, "_close_ledger" if only_ledger else "_finalize_day", killed)
    if only_ledger:
        session(eng, broker, clock, D2)
    else:
        with pytest.raises(RuntimeError):
            session(eng, broker, clock, D2)
    assert len(rows(store, "daily_result")) == only_ledger and not rows(store, "ledger_day")
    store.journal.close()
    clock.t = open_utc(D2) + timedelta(hours=9)
    store2 = JournalStore(Journal(path))
    eng2, *_ = build(tmp_path, frames, D2, store=store2, clock=clock, broker=broker, new_run=False)
    return eng2, broker, store2


def _fail(monkeypatch, broker, fails):
    """Reads of the calendar from the second on, counted within `_finalize_missed`: the first says which session
    closed last, the second is the one for its hours."""
    real, n = broker.calendar, {"n": 0}

    def calendar(day):
        n["n"] += 1
        if fails(n["n"]):
            raise BrokerError(0, "no answer")
        return real(day)

    monkeypatch.setattr(broker, "calendar", calendar)


@pytest.mark.parametrize("local", [True, False], ids=["local calendar", "no local calendar"])
@pytest.mark.parametrize("only_ledger", [False, True], ids=["whole close", "ledger close"])
def test_one_failed_calendar_read_does_not_lose_the_close(tmp_path, monkeypatch, only_ledger, local):
    eng, broker, store = _restarted(tmp_path, monkeypatch, only_ledger)
    if not local:  # a day outside the local calendar's years: the read is tried again at the next pass
        monkeypatch.setattr(live_daily, "local_hours", lambda day: None)
    else:
        monkeypatch.setattr(live_daily, "local_hours", lambda day: (open_utc(str(day)), 390))
    _fail(monkeypatch, broker, lambda n: n == 2)
    now = eng.now()
    if local:
        eng._finalize_missed(now)
    else:
        with pytest.raises(BrokerError):
            eng._finalize_missed(now)
        eng._finalize_missed(now)
    assert [r["session"] for r in rows(store, "ledger_day")] == [D2] and len(rows(store, "daily_result")) == 1
    assert eng.day.finalized and eng.day.n_min == 390
    late = [e for e in rows(store, "event") if e["type"] == "session_finalized_late"]
    assert len(late) == 1
    store.journal.close()


def test_a_calendar_that_stays_down_writes_nothing_at_every_pass(tmp_path, monkeypatch):
    eng, broker, store = _restarted(tmp_path, monkeypatch, False)
    monkeypatch.setattr(live_daily, "local_hours", lambda day: None)
    _fail(monkeypatch, broker, lambda n: n % 2 == 0)
    before = len(rows(store, "event"))
    for _ in range(5):
        with pytest.raises(BrokerError):
            eng._finalize_missed(eng.now())
    assert len(rows(store, "event")) == before and eng.day is None and not rows(store, "daily_result")
    store.journal.close()


def test_a_day_with_nothing_missing_is_looked_at_once(tmp_path, monkeypatch):
    eng, _, store = _restarted(tmp_path, monkeypatch, False)
    eng._finalize_missed(eng.now())
    eng.day, eng._finalize_checked = None, None  # the next start, all written
    asked = []
    real = store.select
    monkeypatch.setattr(store, "select", lambda t, *a, **k: (asked.append(t), real(t, *a, **k))[1])
    for _ in range(3):
        eng._finalize_missed(eng.now())
    assert asked == ["daily_result"] and eng.day is None and len(rows(store, "daily_result")) == 1
    store.journal.close()
