"""R1-ENGINE-1 (audit loop, Dec 2026): three daily stops in 14 days pause the run "until you resume". The Resume was
undone at the next session start and at every restart: the same three stops were counted again, for up to 14 days.

Now the stops a pause already named never pause the run again by themselves; one NEW daily stop with three or more
still inside the window does. The Resume goes through the command table here, as the pages send it."""

from __future__ import annotations

from datetime import date

import pytest
from test_failsafe_drills import Account
from test_m9_commands import _cmd, _events, _row

from kaibot.engine.core import Engine
from kaibot.engine.journal import JSEQ_TABLES, Journal, JournalStore
from kaibot.risk.profiles import load_profiles

DAY1, DAY2 = date(2026, 8, 3), date(2026, 8, 4)  # the drills' sessions
OLD = ("2026-07-27", "2026-07-29", "2026-07-31")


def _stop(a, day):
    """As `_risk_halts` writes it."""
    a.eng.store.insert("halt", {"run_id": a.rid, "kind": "daily_stop", "reason": "day P&L reached -1.5%",
                                "session": str(day)}, returning=False)


def _pauses(a):
    return [h for h in a.eng.store.select("halt", {"kind": "eq.three_stops"})]


def _resume(a, key):
    _cmd(a, "resume", {"expected_run": a.rid}, key)
    a.eng.apply_commands()
    assert _row(a, key)["applied_at"] and a.eng.run["status"] == "running"


@pytest.fixture
def a(tmp_path):
    a = Account(tmp_path)
    a.eng._set_run_status("running")
    for d in OLD:
        _stop(a, d)
    a.ticks(a.open1, 0, 3)
    assert a.eng.run["status"] == "paused" and len(_pauses(a)) == 1
    return a


def test_a_resume_holds_over_a_restart_and_the_next_sessions(a):
    _resume(a, "r1")
    a.restart()
    a.ticks(a.open1, 3, 6)  # the session start runs again
    assert a.eng.run["status"] == "running"
    a.after_close(a.open1)
    a.ticks(a.open2, 0, 3)
    assert a.eng.day.day == DAY2 and a.eng.run["status"] == "running"
    for d in (date(2026, 8, 5), date(2026, 8, 10)):
        a.eng._check_recent_stops(d)
        assert a.eng.run["status"] == "running"
    assert len(_pauses(a)) == 1 and len(_events(a, "run_paused")) == 1


def test_one_new_stop_after_the_resume_pauses_again_and_a_second_resume_holds(a):
    _resume(a, "r1")
    _stop(a, DAY1)  # the same session, after the Resume
    a.eng._check_recent_stops(DAY2)
    assert a.eng.run["status"] == "paused" and len(_pauses(a)) == 2 and "4 daily stops" in _pauses(a)[-1]["reason"]
    _resume(a, "r2")
    a.restart()
    a.eng._check_recent_stops(DAY2)
    assert a.eng.run["status"] == "running" and len(_pauses(a)) == 2
    _stop(a, DAY2)
    a.eng._check_recent_stops(date(2026, 8, 5))
    assert a.eng.run["status"] == "paused" and len(_pauses(a)) == 3


def test_a_new_stop_with_fewer_than_three_in_the_window_does_not_pause(a):
    _resume(a, "r1")
    _stop(a, "2026-08-12")
    a.eng._check_recent_stops(date(2026, 8, 13))  # 31 July and 12 August are left
    assert a.eng.run["status"] == "running" and len(_pauses(a)) == 1


def test_a_stop_the_same_day_before_the_pause_is_answered_too(tmp_path):
    """The third stop fires today, a restart pauses the run on it: the Resume answers that one as well."""
    a = Account(tmp_path)
    a.eng._set_run_status("running")
    for d in (*OLD[:2], str(DAY1)):
        _stop(a, d)
    a.eng._check_recent_stops(DAY1)
    assert a.eng.run["status"] == "paused"
    _resume(a, "r1")
    a.eng._check_recent_stops(DAY1)
    a.eng._check_recent_stops(DAY2)
    assert a.eng.run["status"] == "running" and len(_pauses(a)) == 1


def test_a_crash_inside_the_pause_never_loses_it(tmp_path):
    a = Account(tmp_path)
    a.eng._set_run_status("running")
    for d in OLD:
        _stop(a, d)
    real = a.store.insert

    def dies(table, row, returning=True):
        if table == "halt":
            raise RuntimeError("killed")
        return real(table, row, returning)

    a.store.insert = dies
    with pytest.raises(RuntimeError):
        a.eng._check_recent_stops(DAY1)
    a.store.insert = real
    a.restart()
    assert a.eng.run["status"] == "paused" and _pauses(a) == []  # paused all the same
    a.eng._check_recent_stops(DAY1)
    assert len(_pauses(a)) == 1  # and its record is written now
    _resume(a, "r1")
    a.eng._check_recent_stops(DAY2)
    assert a.eng.run["status"] == "running"


@pytest.mark.parametrize("epochs", [(9, 5), (5, 9)])
def test_a_resume_holds_on_another_machine_with_a_new_journal(tmp_path, epochs):
    """A takeover: the halts and the run are copied from Supabase. Row ids of two journals say nothing about their
    order (each journal has its own random range), so the times decide."""
    a = Account(tmp_path)
    a.eng._set_run_status("running")

    def engine_on(name, epoch):
        for t in JSEQ_TABLES - {"halt"}:
            a.store.tables[t] = []  # the fake's rows have no journal numbers, which a bootstrap reads
        j = Journal(tmp_path / name)
        j.epoch, j.id_base = epoch, epoch << 32
        st = JournalStore(j, a.store, live=True)
        st.bootstrap()
        eng = Engine(a.broker, a.eng.market, st, load_profiles(), set(), now=a.clock, journal=j)
        eng.run = st.active_run()
        return eng

    def replicate():  # what the replicator sends, with the times the rows were written
        for t in ("halt", "run"):
            have = {r["id"]: r for r in a.store.tables.setdefault(t, [])}
            for r in a.eng.store.tables.get(t, []):
                if r["id"] in have:
                    have[r["id"]].update(r)
                else:
                    a.store.tables[t].append({**dict(r), "jseq": r["id"]})

    def command(kind, key):
        _cmd(a, kind, {"expected_run": a.rid}, key)
        a.eng.apply_commands()

    a.eng = engine_on("one.sqlite", epochs[0])
    for d in OLD:
        _stop(a, d)
    a.eng._check_recent_stops(DAY1)
    assert a.eng.run["status"] == "paused"
    command("resume", "r1")
    assert a.eng.run["status"] == "running"
    replicate()
    a.eng = engine_on("two.sqlite", epochs[1])
    a.eng._check_recent_stops(DAY1)
    a.eng._check_recent_stops(DAY2)
    assert a.eng.run["status"] == "running"
    _stop(a, DAY1)  # the same day as the pause, by the second machine
    a.eng._check_recent_stops(DAY2)
    assert a.eng.run["status"] == "paused"
    command("resume", "r2")
    replicate()
    a.eng = engine_on("three.sqlite", 7)
    a.eng._check_recent_stops(DAY2)
    assert a.eng.run["status"] == "running"
