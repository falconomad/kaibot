"""R1-DATABASE-1 (audit loop, Dec 2026), the engine's half: a level change saved while a new run of its profile waits is
meant for that new run. When the engine refused the new run (it had waited too long, another run was current) or it
failed, the level change was carried out on the run that went on instead, whose owner had asked for nothing.

Now it names the waiting command (`after_new_run`: its idempotency key) and ends with it; a level change from an older
database, which names neither, ends with a new run closed as not made in the same pass."""

from __future__ import annotations

from datetime import timedelta

import pytest
from test_failsafe_drills import Account
from test_m9_commands import _cmd, _events, _row
from test_old_commands import OLD, dead_clock, send

NOW = timedelta(minutes=5)


def _segments(a):
    return [(s["run_id"], s["level"]) for s in a.store.tables["segment"]]


def _refused(a, key="l"):
    p = _row(a, key)["payload"]
    assert _row(a, key)["applied_at"] and "new run that was not started" in p["error"]
    assert any(e["kind"] == "set_level" and "new run" in e["reason"] for e in _events(a, "command_rejected"))
    assert _events(a, "command_set_level") == []
    return p["refused"] == "other"  # a reason the pages have words for (runrefusal.ts)


@pytest.mark.parametrize("named", [{"after_new_run": "n"}, {}])
@pytest.mark.parametrize("end", ["too_old", "run_changed", "invalid", "failed"])
def test_a_level_change_ends_with_the_new_run_it_was_for(tmp_path, monkeypatch, named, end):
    a = Account(tmp_path)
    before = _segments(a)
    more = {"run_changed": {"expected_run": a.rid + 7}, "invalid": {"amount_usd": 1}}.get(end, {})
    send(a, "new_run", "n", OLD if end == "too_old" else NOW, **more)
    send(a, "set_level", "l", NOW, level="conservative", **named)
    if end == "failed":
        monkeypatch.setattr(a.eng, "_new_run", lambda *_: 1 / 0)
    a.eng.apply_commands()
    assert _segments(a) == before and a.eng.run["id"] == a.rid and _refused(a)
    a.eng.apply_commands()
    assert _segments(a) == before


@pytest.mark.parametrize("named", [{"after_new_run": "n"}, {}])
def test_a_level_change_for_a_new_run_that_was_made_reaches_it(tmp_path, named):
    a = Account(tmp_path)
    send(a, "new_run", "n", NOW)
    send(a, "set_level", "l", NOW, level="conservative", **named)
    a.eng.apply_commands()
    assert a.eng.run["id"] != a.rid and _segments(a)[-1] == (a.eng.run["id"], "conservative")
    assert _events(a, "command_rejected") == []


@pytest.mark.parametrize("restarted", [False, True])
@pytest.mark.parametrize("made", [False, True])
def test_the_new_run_was_closed_in_an_earlier_pass(tmp_path, restarted, made):
    a = Account(tmp_path)
    send(a, "new_run", "n", NOW if made else OLD)
    a.eng.apply_commands()
    before = _segments(a)
    if restarted:
        a.restart()
    send(a, "set_level", "l", NOW, level="conservative", after_new_run="n")
    a.eng.apply_commands()
    assert _segments(a) == (before + [(a.eng.run["id"], "conservative")] if made else before)
    assert made or _refused(a)


@pytest.mark.parametrize("key", ["never", None, "", 7, {"k": 1}])
def test_an_unknown_new_run_refuses_it(tmp_path, key):
    a = Account(tmp_path)
    before = _segments(a)
    _cmd(a, "set_level", {"level": "conservative", "after_new_run": key}, "l")
    a.eng.apply_commands()
    assert _segments(a) == before and _refused(a)


def test_it_waits_while_the_new_run_waits_or_cannot_be_read(tmp_path, monkeypatch):
    a = Account(tmp_path)
    before = _segments(a)
    _cmd(a, "set_level", {"level": "conservative", "after_new_run": "n"}, "l")
    real = a.eng.store.select

    def down(table, params):
        if table == "command":
            raise RuntimeError("supabase unreachable")
        return real(table, params)

    with monkeypatch.context() as m:
        m.setattr(a.eng.store, "select", down)
        a.eng.apply_commands()
        assert _row(a, "l")["applied_at"] is None and _segments(a) == before
    # the row does not show its end yet (written before a restart, on its way to Supabase)
    n = send(a, "new_run", "n", NOW)
    monkeypatch.setattr(a.eng.store, "pending_commands", lambda: [_row(a, "l")])
    a.eng.apply_commands()
    assert _row(a, "l")["applied_at"] is None and _segments(a) == before
    n["applied_at"] = "2026-08-03T14:00:00+00:00"
    a.eng.apply_commands()
    assert _segments(a) == [*before, (a.rid, "conservative")]


def test_a_level_change_that_names_its_run_or_came_first_is_carried_out(tmp_path):
    a = Account(tmp_path)
    send(a, "set_level", "first", NOW, level="aggressive")
    send(a, "new_run", "n", OLD)
    send(a, "set_level", "l", NOW, level="conservative", expected_run=a.rid)
    a.eng.apply_commands()
    assert _segments(a)[-2:] == [(a.rid, "aggressive"), (a.rid, "conservative")]


@pytest.mark.parametrize("named", [{"after_new_run": "n"}, {}])
def test_a_pause_that_refuses_a_doubtful_new_run_ends_its_level_change_too(tmp_path, monkeypatch, named):
    a = Account(tmp_path)
    before = _segments(a)
    a.eng.now = lambda: a.clock() + timedelta(days=3)
    send(a, "new_run", "n", NOW)
    send(a, "set_level", "l", NOW, level="conservative", **named)
    send(a, "pause", "p", NOW)
    with monkeypatch.context() as m:
        dead_clock(a, m)
        a.eng.apply_commands()
    a.eng.apply_commands()
    assert a.eng.run["status"] == "paused" and _segments(a) == before and _refused(a)


def _unknown_once(a, monkeypatch, how):
    """The first pass cannot decide the level change: its new run cannot be read, or the broker's clock."""
    n = [0]
    obj, name = (a.eng.store, "select") if how == "new_run" else (a.eng, "_next_session_date")
    real = getattr(obj, name)

    def once(*args):
        if (how == "clock" or args[0] == "command") and n[0] == 0:
            n[0] += 1
            raise RuntimeError("503 once")
        return real(*args)

    monkeypatch.setattr(obj, name, once)


def _made_then_restarted(tmp_path, how):
    a = Account(tmp_path)
    send(a, "new_run", "n", NOW)
    a.eng.apply_commands()
    a.restart()  # the process that knew the new run was made is gone
    send(a, "set_level", "l1", NOW, level="aggressive", **({"after_new_run": "n"} if how == "new_run" else {}))
    return a, a.eng.run["id"]


@pytest.mark.parametrize("how", ["new_run", "clock"])
@pytest.mark.parametrize("named", [{"after_new_run": "n"}, {}])
def test_a_later_level_change_never_overtakes_one_that_waits(tmp_path, monkeypatch, named, how):
    a, rid = _made_then_restarted(tmp_path, how)
    before = _segments(a)
    send(a, "set_level", "l2", NOW, level="conservative", **named)
    _unknown_once(a, monkeypatch, how)
    a.eng.apply_commands()
    assert _segments(a) == before and _row(a, "l2")["applied_at"] is None
    a.eng.apply_commands()
    assert _segments(a) == [*before, (rid, "aggressive"), (rid, "conservative")]  # the owner's last word


@pytest.mark.parametrize("how", ["new_run", "clock"])
def test_a_later_new_run_never_overtakes_a_level_change_that_waits(tmp_path, monkeypatch, how):
    a, rid = _made_then_restarted(tmp_path, how)
    send(a, "new_run", "n2", NOW, level="conservative")
    _unknown_once(a, monkeypatch, how)
    a.eng.apply_commands()
    assert a.eng.run["id"] == rid
    a.eng.apply_commands()
    assert a.eng.run["id"] != rid
    assert _segments(a)[-2:] == [(rid, "aggressive"), (a.eng.run["id"], "conservative")]


@pytest.mark.parametrize("how", ["new_run", "clock"])
@pytest.mark.parametrize("kind", ["pause", "flatten_and_stop"])
@pytest.mark.parametrize("between", [None, "resume", "new_run"])
def test_a_pause_or_sale_passes_a_level_change_that_waits_and_stays(tmp_path, monkeypatch, how, kind, between):
    a, rid = _made_then_restarted(tmp_path, how)
    if between:
        send(a, between, "b", NOW)
    send(a, kind, "p", NOW)
    _unknown_once(a, monkeypatch, how)
    a.eng.apply_commands()
    assert _row(a, "p")["applied_at"]
    row = next(r for r in a.store.tables["run"] if r["id"] == rid)
    status = "paused" if kind == "pause" else "stopped"
    assert row["status"] == status
    a.eng.apply_commands()
    a.eng.apply_commands()
    assert row["status"] == status and len(a.store.tables["run"]) == 2  # nothing older undid it, no run was started
    assert all(r["applied_at"] for r in a.store.tables["command"])
    if between:
        assert "a later" in _row(a, "b")["payload"]["error"]


def test_a_resume_behind_a_doubtful_command_does_not_undo_a_later_pause(tmp_path, monkeypatch):
    a = Account(tmp_path)
    a.eng.now = lambda: a.clock() + timedelta(days=3)
    send(a, "set_level", "l", OLD, level="conservative")
    monkeypatch.setattr(a.eng, "_too_old", lambda c, kind: None if c["idempotency_key"] == "l" and first[0] else False)
    first = [True]
    send(a, "resume", "r", NOW)
    send(a, "pause", "p", NOW)
    a.eng.apply_commands()
    first[0] = False
    a.eng.apply_commands()
    assert a.eng.run["status"] == "paused" and "a later pause" in _row(a, "r")["payload"]["error"]


def test_a_new_run_is_never_kept_waiting_by_the_level_change_that_waits_for_it(tmp_path):
    a = Account(tmp_path)
    send(a, "set_level", "l", NOW, level="conservative", after_new_run="n")  # its row was written first
    send(a, "new_run", "n", NOW)
    a.eng.apply_commands()
    a.eng.apply_commands()
    assert a.eng.run["id"] != a.rid and _segments(a)[-1] == (a.eng.run["id"], "conservative")
