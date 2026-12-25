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
