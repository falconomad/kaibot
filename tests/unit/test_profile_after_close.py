"""M38 (#1907, #1906, #1908): the evening's decision uses the run's own profile, also when this process has not
started a session of the run: a restart after the close (`day` is None), or a new run started in the evening while
`day` still belongs to the run before. Before, both decided with Kaibo default's rules (the market filter on, the
level's limits), which a Flexible or Custom run never asked for."""

from __future__ import annotations

from datetime import timedelta

from test_engine_reads_run_profile import _account, _answer

from kaibot.engine import live_daily as ld


def _off(rid, version=1):
    return {**_answer(rid, version=version, settings={"market_filter": False, "max_name_pct": 9, "pass_cap": False},
                      nets_off=("pass_cap",)),
            "effective": {"level": "balanced", "market_filter": False}}


def _evening(a):
    a.ticks(a.open1, 0, 2)
    a.after_close(a.open1)
    a.rpc_calls.clear()


def _is_off(a):
    (r,) = ld.for_engine(a.eng, a.load).rules
    return (r.strategy.market_filter, r.builder.limits.max_name_pct, r.nets_off)


def test_a_restart_after_the_close_decides_with_the_profile_of_the_session_that_closed(tmp_path, monkeypatch):
    a = _account(tmp_path, monkeypatch)
    a.answer = _off(a.rid)
    _evening(a)
    open_utc = a.eng.day.open_utc
    a.eng.day = None  # a new process: no session started yet
    a.eng._closed_cache = None
    a.eng._daily_after_close(a.eng.now())
    assert _is_off(a) == (False, 9.0, frozenset({"pass_cap"}))
    assert a.rpc_calls[-1]["p_as_of"] == open_utc.isoformat()  # not a version saved since that open
    n = len(a.rpc_calls)
    a.eng._daily_after_close(a.eng.now() + timedelta(minutes=1))
    assert len(a.rpc_calls) == n  # read once
    a.eng._halt_entries("calendar_stale", "x")  # with no day: applied or skipped, never an error


def test_a_new_run_in_the_evening_never_decides_with_the_profile_of_the_run_before(tmp_path, monkeypatch):
    a = _account(tmp_path, monkeypatch)
    a.answer = _off(a.rid)
    _evening(a)
    new = a.rid + 1
    a.eng.run = {**a.eng.run, "id": new, "profile_id": None, "started_on": None}
    a.eng._daily_step("x", lambda: a.eng._profile_off_session(a.eng.now()))
    assert _is_off(a) == (True, 15.0, frozenset())  # a run without a profile: today's rules
    a.eng.run["profile_id"] = 7
    a.answer = _off(new)
    now = a.eng.now()
    a.eng._profile_off_session(now)
    assert _is_off(a) == (False, 9.0, frozenset({"pass_cap"}))
    assert a.rpc_calls[-1] == {"p_run": new, "p_as_of": now.isoformat()}  # not started: its version now


def test_an_unreadable_profile_makes_no_evening_decision(tmp_path, monkeypatch):
    a = _account(tmp_path, monkeypatch)
    a.answer = _off(a.rid)
    _evening(a)
    a.eng.day, a.eng._closed_cache = None, None
    asked = []
    a.eng.daily.after_close = asked.append
    a.fail = ConnectionError("down")
    a.eng._daily_step("after_close", lambda: a.eng._daily_after_close(a.eng.now()))  # contained, as in the tick
    assert asked == []
    a.fail = None
    a.eng._daily_after_close(a.eng.now())
    assert len(asked) == 1


def test_a_refused_profile_decides_with_the_levels_book(tmp_path, monkeypatch):
    a = _account(tmp_path, monkeypatch, base="https://broker.example.invalid")
    a.answer = _off(a.rid)
    a.ticks(a.open1, 0, 2)
    a.after_close(a.open1)
    a.eng.day, a.eng._closed_cache = None, None
    a.eng._daily_after_close(a.eng.now())
    (r,) = ld.for_engine(a.eng, a.load).rules
    assert r.nets_off == frozenset() and r.builder.limits.max_name_pct == 15.0
