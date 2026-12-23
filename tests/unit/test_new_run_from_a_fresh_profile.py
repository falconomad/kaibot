"""Audit 8, E8-1 and E8-2: a run started from a profile of today, and a run started after another run decided.

- E8-1: the version a run was started from is in force for it from its first minute, also when it was saved after the
  session's open. Before, no version was "in force", so the session start and the evening decision failed all day; for
  an edited profile the older version was read while the run row named the newer one. A version saved after the run
  started still waits for the next session.
- E8-2: the daily view is narrowed to the stocks of the run that asks, not of the run that asked first that evening."""

from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from test_engine_reads_run_profile import _account, _ev
from test_m9_commands import _cmd, _row

from kaibot.engine import live_daily as ld
from kaibot.engine import run_profile as rp

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dst"))
from profiles import answer  # noqa: E402


def _saved(a, *versions):
    """The database's answer (tests/dst/profiles.py `answer`, held to the SQL by test_dst_profile_answer_sql.py) for
    (created_at, settings) in order; the run row says what the run was started from."""
    rows = [{"version": i, "settings": s, "created_at": at} for i, (at, s) in enumerate(versions, 1)]
    a.answer = lambda args: answer(next(r for r in a.store.tables["run"] if r["id"] == args["p_run"]), rows,
                                   datetime.fromisoformat(args["p_as_of"]))


def _start(a, version, key="nr"):
    _cmd(a, "new_run", {"amount_usd": 5000, "level": "balanced", "profile_id": 7, "profile_version": version}, key)
    a.eng.apply_commands()
    assert _row(a, key)["applied_at"] and "error" not in (_row(a, key)["payload"])


def _plain(tmp_path, monkeypatch):
    a = _account(tmp_path, monkeypatch)
    a.eng.run["profile_id"] = None
    return a


def test_e8_1_a_run_from_a_profile_made_after_the_open_starts_its_session_at_once(tmp_path, monkeypatch):
    a = _plain(tmp_path, monkeypatch)
    a.ticks(a.open1, 0, 60)
    _saved(a, (a.open1 + timedelta(minutes=55), {"max_exposure_pct": 60}))
    _start(a, 1)
    a.ticks(a.open1, 60, 390)
    a.after_close(a.open1)
    assert _ev(a, "engine_error") == [] and _ev(a, "multi_day_error") == []
    start = _ev(a, "session_start")[-1]
    assert start["profile"] == {"id": 7, "kind": "custom", "version": 1}
    assert len(_ev(a, "multi_day_decision")) == 1  # the evening's decision was taken


def test_e8_1_a_run_from_a_profile_edited_today_reads_what_it_was_started_from(tmp_path, monkeypatch):
    a = _plain(tmp_path, monkeypatch)
    _saved(a, (a.open1 - timedelta(days=3), {"max_exposure_pct": 60}),
           (a.open1 + timedelta(minutes=50), {"max_exposure_pct": 40}),
           (a.open1 + timedelta(minutes=70), {"max_exposure_pct": 20}))  # saved after the start: the next session
    a.ticks(a.open1, 0, 60)
    _start(a, 2)
    a.ticks(a.open1, 60, 120)
    assert a.eng.day.profile.version == 2 and a.eng.day.profile.settings == {"max_exposure_pct": 40}
    a.ticks(a.open2, 0, 3)
    assert a.eng.day.profile.version == 3


NEVER_B = {"universe_exclude": ["B"]}


def _buys_of_b(a):
    return [o for o in a.broker.orders.values() if o["symbol"] == "B" and o["side"] == "buy"]


def test_e8_2_a_new_run_decides_on_its_own_stocks_not_on_the_last_runs(tmp_path, monkeypatch):
    """The evening's view was read for a run that may hold everything; the new run never holds B."""
    a = _plain(tmp_path, monkeypatch)
    a.ticks(a.open1, 0, 390)
    a.after_close(a.open1)
    assert _ev(a, "multi_day_decision")[-1]["buy"] == ["B"]
    _saved(a, (a.open1 - timedelta(days=1), NEVER_B))
    _start(a, 1)
    a.ticks(a.open2, 0, 390)
    assert _ev(a, "session_start")[-1]["custom"]["universe_exclude"] == ["B"]
    assert _buys_of_b(a) == [] and len(_ev(a, "multi_day_decision")) == 1
    assert any("leaves no stock" in str(e) for e in _ev(a, "multi_day_error"))  # and it says so


def test_e8_2_a_default_run_after_a_custom_one_may_hold_everything(tmp_path, monkeypatch):
    a = _account(tmp_path, monkeypatch)
    _saved(a, (a.open1 - timedelta(days=1), NEVER_B))
    a.store.tables["run"][-1]["profile_id"] = 7
    a.ticks(a.open1, 0, 390)
    a.after_close(a.open1)
    assert _ev(a, "multi_day_decision") == []
    _cmd(a, "new_run", {"amount_usd": 5000, "level": "balanced"}, "nr")
    a.eng.apply_commands()
    a.ticks(a.open2, 0, 390)
    assert _buys_of_b(a)


def test_e8_2_the_prices_are_read_once_and_a_version_has_one_view(tmp_path, monkeypatch):
    a = _plain(tmp_path, monkeypatch)
    reads, narrowed, d = [], [], a.eng.daily
    load, narrow, who = d.load, d.profile_view, [None]
    d.load = lambda k, now: reads.append(k) or load(k, now)
    d.profile_view = lambda data: narrowed.append(who[0]) or narrow(data)
    monkeypatch.setattr(a.eng, "session_profile", lambda: (who[0], True))
    k = a.open1.date()

    def prof(version, never):
        return rp.RunProfile(1, 7, "custom", version, {"universe_exclude": [never]})

    a.clock.t = a.open1 + timedelta(hours=8)
    whole = d._view(k, a.eng.now())
    assert d._view(k, a.eng.now()) is whole and len(narrowed) == 1
    who[0] = prof(1, "ZZZ")
    one = d._view(k, a.eng.now())
    assert one is not whole and d._view(k, a.eng.now()) is one and len(narrowed) == 2
    who[0] = prof(2, "B")
    with pytest.raises(ValueError, match="leaves no stock"):
        d._view(k, a.eng.now())
    who[0] = None
    assert d._view(k, a.eng.now()) is whole and reads == [k]
    assert isinstance(whole, ld.DailyData)
