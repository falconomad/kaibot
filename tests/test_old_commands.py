"""Owner's audit of Dec 2026: a command that waited more than 24 hours for the engine (the Mac was off) is refused with
a reason, not carried out days later. Pause and "Sell everything" are never refused for their age, and a wrong clock
on this machine never refuses a fresh command."""

from __future__ import annotations

from datetime import timedelta

import pytest
from test_failsafe_drills import Account
from test_m9_commands import _events, _row

from kaibot.engine.commands import AGING_COMMANDS, COMMAND_MAX_AGE
from kaibot.engine.core_common import COMMAND_KINDS

PAY = {"new_run": {"amount_usd": 8000, "level": "aggressive"}, "resume": {}, "set_level": {"level": "conservative"},
       "accept_reconcile": {"reason": "seen", "shown": []}, "pause": {}, "flatten_and_stop": {}}
OLD = COMMAND_MAX_AGE + timedelta(minutes=1)


def send(a, kind, key, age, **more):
    """A row as Postgres writes it: `ts` by the database's clock, which is the broker's here."""
    ts = (a.broker.clk() - age).isoformat()
    return a.store.insert("command", {"kind": kind, "payload": {**PAY[kind], **more}, "idempotency_key": key,
                                      "ts": ts, "applied_at": None})


def state(a):
    return (a.eng.run and (a.eng.run["id"], a.eng.run["status"]), len(a.store.tables["segment"]),
            len(a.store.tables["run"]), len(a.broker.orders))


def dead_clock(a, monkeypatch):
    def clock():
        raise RuntimeError("no answer")
    monkeypatch.setattr(a.broker, "clock", clock)


def test_every_kind_was_decided_on():
    assert set(COMMAND_KINDS) - set(AGING_COMMANDS) == {"pause", "flatten_and_stop"}
    assert timedelta(hours=24) == COMMAND_MAX_AGE


@pytest.mark.parametrize("kind", AGING_COMMANDS)
def test_an_old_command_is_closed_with_its_reason_and_does_nothing(tmp_path, kind):
    a = Account(tmp_path)
    if kind == "resume":
        a.eng._set_run_status("paused")
    before, had = state(a), len(_events(a, f"command_{kind}"))
    send(a, kind, "k", OLD)
    a.eng.apply_commands()
    a.eng.apply_commands()
    row = _row(a, "k")
    assert state(a) == before and row["applied_at"] and row["payload"]["refused"] == "too_old"
    assert "24 hours" in row["payload"]["error"]
    (e,) = _events(a, "command_rejected")
    assert e["code"] == "too_old" and e["kind"] == kind and "expected_run" not in e
    assert len(_events(a, f"command_{kind}")) == had and a.eng._cmd_waiting == {}


@pytest.mark.parametrize("kind", ["new_run", "resume", "set_level"])
def test_one_of_just_under_a_day_is_carried_out(tmp_path, kind):
    a = Account(tmp_path)
    send(a, kind, "k", COMMAND_MAX_AGE)
    a.eng.apply_commands()
    assert _row(a, "k")["applied_at"] and "refused" not in _row(a, "k")["payload"]
    assert len(_events(a, f"command_{kind}")) == (2 if kind == "new_run" else 1)


def test_an_old_pause_and_an_old_sell_everything_are_carried_out(tmp_path):
    a = Account(tmp_path)
    send(a, "pause", "p", timedelta(days=9))
    a.eng.apply_commands()
    assert a.eng.run["status"] == "paused"
    send(a, "flatten_and_stop", "f", timedelta(days=9))
    a.eng.apply_commands()
    assert a.eng.run is None and _events(a, "command_rejected") == []


@pytest.mark.parametrize("ts", [None, "", "soon", "2020-01-01T00:00:00"])
def test_a_row_without_a_readable_time_is_treated_as_before(tmp_path, ts):
    a = Account(tmp_path)
    send(a, "set_level", "k", timedelta(0))
    _row(a, "k")["ts"] = ts
    a.eng.apply_commands()
    assert len(_events(a, "command_set_level")) == 1


@pytest.mark.parametrize("off", [timedelta(days=3), timedelta(days=-3), timedelta(minutes=5)])
def test_a_wrong_clock_here_never_refuses_a_fresh_command(tmp_path, off):
    a = Account(tmp_path)
    a.eng._set_run_status("paused")
    a.eng.now = lambda: a.clock() + off
    send(a, "resume", "k", timedelta(seconds=20))
    a.eng.apply_commands()
    assert a.eng.run["status"] == "running" and _events(a, "command_rejected") == []


def test_the_brokers_clock_is_not_asked_for_a_fresh_one(tmp_path, monkeypatch):
    a = Account(tmp_path)
    dead_clock(a, monkeypatch)
    send(a, "resume", "k", timedelta(hours=2))
    a.eng.apply_commands()
    assert len(_events(a, "command_resume")) == 1


@pytest.mark.parametrize("fresh", [True, False])
def test_unconfirmed_it_is_neither_done_nor_refused_until_the_broker_answers(tmp_path, monkeypatch, fresh):
    a = Account(tmp_path)
    a.eng._set_run_status("paused")
    a.eng.now = lambda: a.clock() + timedelta(days=3)
    send(a, "resume", "k", timedelta(seconds=20) if fresh else OLD)
    send(a, "set_level", "later", timedelta(0))  # the owner's order is kept
    with monkeypatch.context() as m:
        dead_clock(a, m)
        a.eng.apply_commands()
        assert a.eng.run["status"] == "paused"
        assert _row(a, "k")["applied_at"] is None and _row(a, "later")["applied_at"] is None
    a.eng.apply_commands()
    assert a.eng.run["status"] == ("running" if fresh else "paused")
    assert _row(a, "k")["payload"].get("refused") == (None if fresh else "too_old")
    assert _row(a, "later")["applied_at"]


@pytest.mark.parametrize("kind", ["pause", "flatten_and_stop"])
def test_a_later_pause_or_sale_never_waits_for_the_doubt_and_is_not_undone(tmp_path, monkeypatch, kind):
    a = Account(tmp_path)
    a.eng.now = lambda: a.clock() + timedelta(days=3)
    send(a, "resume", "r", timedelta(seconds=20))
    send(a, "new_run", "n", timedelta(seconds=15))
    send(a, kind, "p", timedelta(seconds=10))
    with monkeypatch.context() as m:
        dead_clock(a, m)
        a.eng.apply_commands()
    done = {"status": "paused"} if kind == "pause" else None
    for _ in range(2):
        assert (a.eng.run and {"status": a.eng.run["status"]}) == done
        assert _row(a, "p")["applied_at"] and _row(a, "r")["payload"]["refused"] == "too_old"
        assert _row(a, "n")["payload"]["refused"] == "too_old" and len(a.store.tables["run"]) == 1
        a.eng.apply_commands()


def test_a_new_run_seen_in_time_may_wait_for_the_open_longer_than_a_day(tmp_path, monkeypatch):
    a = Account(tmp_path)
    monkeypatch.setattr(a.eng, "_nothing_to_sell", lambda: False)
    monkeypatch.setattr(a.eng, "_flatten_step", lambda *_: None)
    send(a, "new_run", "k", timedelta(minutes=1))
    a.eng.apply_commands()
    _row(a, "k")["ts"] = (a.broker.clk() - timedelta(days=3)).isoformat()  # Friday evening to Monday
    for restarted in (False, True):
        a.eng.__dict__.pop("_cmd_in_time", None)
        if restarted:
            a.eng._restore_cmd_waiting()
        a.eng.apply_commands()
        assert _row(a, "k")["applied_at"] is None and "refused" not in _row(a, "k")["payload"]
    monkeypatch.undo()
    a.eng.apply_commands()
    assert _row(a, "k")["applied_at"] and len(a.store.tables["run"]) == 2


def test_one_that_was_begun_before_a_crash_is_finished_not_refused(tmp_path):
    a = Account(tmp_path)
    c = send(a, "new_run", "k", OLD)
    a.eng._cmd_started(c, "new_run")
    a.eng.apply_commands()
    assert len(a.store.tables["run"]) == 2 and "refused" not in _row(a, "k")["payload"]


@pytest.mark.parametrize("answers", [True, False])
def test_the_brokers_clock_is_read_once_a_pass_a_failure_included(tmp_path, monkeypatch, answers):
    """Four old commands with a broker that hangs would hold the loop for four time-outs."""
    a = Account(tmp_path)
    a.eng._set_run_status("paused")
    for i in range(4):
        send(a, "accept_reconcile", f"k{i}", OLD)
    n, real = [], a.broker.clock

    def clock():
        n.append(1)
        if not answers:
            raise RuntimeError("no answer")
        return real()
    monkeypatch.setattr(a.broker, "clock", clock)
    a.eng.apply_commands()
    assert len(n) == 1
    assert [bool(c["applied_at"]) for c in a.store.tables["command"]][-4:] == [answers] * 4
    if not answers:
        a.eng.apply_commands()  # asked again on the next pass
        assert len(n) == 2


@pytest.mark.parametrize("restart", [False, True])
def test_a_refusal_that_could_not_be_saved_stays_a_refusal(tmp_path, monkeypatch, restart):
    """This machine's clock is days ahead and the broker's cannot be read: the resume is refused for the later pause.
    Supabase does not take the refusal, then the broker's clock says the resume was fresh: the pause must stay."""
    a = Account(tmp_path)
    a.eng.now = lambda: a.clock() + timedelta(days=3)
    c = send(a, "resume", "r", timedelta(seconds=20))
    send(a, "pause", "p", timedelta(seconds=10))
    real = a.store.mark_applied

    def mark(cid, payload=None):
        if cid == c["id"]:
            raise OSError("supabase down")
        return real(cid, payload)
    with monkeypatch.context() as m:
        dead_clock(a, m)
        m.setattr(a.store, "mark_applied", mark)
        a.eng.apply_commands()
        assert a.eng.run["status"] == "paused" and _row(a, "r")["applied_at"] is None
    if restart:
        a.eng.__dict__.pop("_cmd_refused", None)  # a new process knows only its journal
    a.eng.apply_commands()
    assert a.eng.run["status"] == "paused" and _events(a, "command_resume") == []
    assert _row(a, "r")["applied_at"] and _row(a, "r")["payload"]["refused"] == "too_old"
    assert len(_events(a, "command_rejected")) == 1
