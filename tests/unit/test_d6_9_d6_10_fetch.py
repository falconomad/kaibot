"""#1589 (audit 6, P3 checklist), offline.

D6-9: a current index member stored under a SYMBOL@ASOF key whose last bar is more than 10 days old was "an ended
series, fresh for good": after a long suspension no night fetch asked for it again, and the session check counted it
as ended. Now a member's key is asked each night (once) and counts as lagging; a former member's key still ends.

D6-10: fetch_daily.sh picks its pace (120/min, or 40 while the engine runs) once, at the start. An engine that started
during a long fetch added its own 150 a minute (Alpaca allows 200). Now the fetch looks again every 30 s and slows to
40 a minute for the rest of the run once an engine runs.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest
import yaml
from daily_helpers import NOW, FakeAlpaca, FakeClock, bars, load_script, sessions
from daily_helpers import api as api_

from kaibot.common.ratelimit import Budget, BudgetSpec
from kaibot.ingest import daily_bars as db

EARLIER = datetime(2026, 11, 5, 3, 0, tzinfo=UTC)  # 22:00 ET on Wed 4 Nov
DAYS = sessions("2026-09-01")
BEFORE = [d for d in DAYS if d <= date(2026, 10, 15)]  # SUSP trades until 15 Oct, then is suspended
AFTER = [d for d in DAYS if d <= date(2026, 10, 15) or d >= date(2026, 11, 9)]  # and trades again from 9 Nov
KEY = "SUSP@2026-09-01"


@pytest.fixture
def alpaca(monkeypatch):
    fake = FakeAlpaca()
    monkeypatch.setattr("urllib.request.urlopen", fake)
    for s in ("SPY", "XLK", "AAA"):
        fake.add(s, bars(DAYS, [100.0] * len(DAYS)))
    fake.add("SUSP", bars(BEFORE, [30.0] * len(BEFORE)), asof="2026-09-01")
    return fake


def _script(monkeypatch, keys):
    """The fetch script with today's members' dated keys = `keys` (the real membership has no SUSP)."""
    fd = load_script()
    monkeypatch.setattr(fd, "member_keys", lambda root, today: set(keys))
    return fd


def _run(fd, tmp_path, *args, now=NOW):
    return fd.main(["--data", str(tmp_path / "data"), "--start", "2026-09-01", *args], api=api_(), now=now)


def _files(tmp_path):
    uni = tmp_path / "universe.yaml"
    uni.write_text(yaml.safe_dump({"market": "SPY", "sectors": {"XLK": ["AAA"]}}))
    f = tmp_path / "former.csv"
    f.write_text("symbol,asof_date\nSUSP,2026-09-01\n")
    return ["--universe", str(uni), "--symbols-file", str(f), "--no-actions"]


def _night(tmp_path, alpaca, monkeypatch, members):
    fd = _script(monkeypatch, members)
    args = _files(tmp_path)
    assert _run(fd, tmp_path, *args, now=EARLIER) == 0
    p = db.bars_path(tmp_path / "data" / "daily", KEY)
    assert db.read_meta(p)["last"] == "2026-10-15"  # 20 days without a bar on 4 Nov
    alpaca.add("SUSP", bars(AFTER, [30.0] * len(AFTER)), asof="2026-09-01")  # trading resumes on 9 Nov
    alpaca.requests.clear()
    _run(fd, tmp_path, *args)  # the night of 11 Nov
    return p, {sym for sym, _ in alpaca.bar_requests()}


def test_d6_9_a_suspended_member_is_asked_again_and_its_bars_resume(tmp_path, alpaca, monkeypatch):
    p, asked = _night(tmp_path, alpaca, monkeypatch, [KEY])
    assert "SUSP" in asked
    assert db.read_meta(p)["last"] == "2026-11-11"


def test_d6_9_a_former_members_ended_key_is_still_never_revived(tmp_path, alpaca, monkeypatch):
    p, asked = _night(tmp_path, alpaca, monkeypatch, [])
    assert "SUSP" not in asked
    assert db.read_meta(p)["last"] == "2026-10-15"


def test_d6_9_is_fresh_ends_a_dated_series_only_for_a_non_member():
    start, k = date(2026, 9, 1), date(2026, 12, 22)
    meta = {"schema": db.SCHEMA_VERSION, "start": "2026-09-01", "asof": "2026-09-01", "through": "2026-12-15",
            "last": "2026-11-02"}
    req = db.Request("SUSP", date(2026, 9, 1))
    assert db.is_fresh(meta, req, start, k)  # a former member: ended for good
    assert not db.is_fresh(meta, req, start, k, member=True)  # a member: asked again
    assert db.is_fresh({**meta, "through": k.isoformat()}, req, start, k, member=True)  # but once a night


def test_d6_9_a_member_still_suspended_counts_as_lagging_not_ended(tmp_path, alpaca, monkeypatch, capsys):
    fd = _script(monkeypatch, [KEY])
    args = _files(tmp_path)
    assert _run(fd, tmp_path, *args, now=EARLIER) == 0
    capsys.readouterr()
    _run(fd, tmp_path, *args)  # still suspended on 11 Nov
    assert f"lack session 2026-11-11: {KEY}" in capsys.readouterr().out
    cov = db.session_coverage(tmp_path / "data" / "daily", [KEY], date(2026, 11, 11), [], EARLIER, [KEY])
    assert cov["lagging"] == [KEY] and cov["ended"] == 0
    cov = db.session_coverage(tmp_path / "data" / "daily", [KEY], date(2026, 11, 11), [], EARLIER)
    assert cov["lagging"] == [] and cov["ended"] == 1


# ---------------- D6-10

class _Api:
    def __init__(self, clock):
        self.budget = Budget("alpaca", BudgetSpec(((120, 60.0),)), clock)


def test_d6_10_an_engine_that_starts_mid_fetch_slows_the_rest_to_40_a_minute(monkeypatch):
    fd = load_script()
    clock = FakeClock()
    api = _Api(clock)
    for _ in range(100):  # the fetch has sent 100 requests in the last minute
        api.budget.acquire()
    running = {"engine": False}
    probes = []

    def probe():
        probes.append(clock.t)
        return running["engine"]

    from kaibot.common.ratelimit import REGISTRY
    monkeypatch.setattr(REGISTRY, "_clock", clock)
    REGISTRY.reset()
    try:
        w = fd.EngineWatch(api, 120, probe=probe, clock=clock.monotonic)
        assert w.check() is False and len(probes) == 1
        running["engine"] = True
        clock.t += 10
        assert w.check() is False and len(probes) == 1  # not due yet: at most one probe every 30 s
        clock.t += 25
        assert w.check() is True and w.slowed
        assert w.check() is False and len(probes) == 2  # slowed for good: no more probes
        b = api.budget
        assert any(cap == fd.ENGINE_PER_MIN and per == 60.0 for cap, per in b.spec.windows)
        t0 = clock.t
        for _ in range(fd.ENGINE_PER_MIN + 1):
            b.acquire()
        # the old minute runs out first, then at most 40 in any minute: never 100 + 40 in one minute
        assert clock.t - t0 >= 60.0
    finally:
        REGISTRY.reset()
        monkeypatch.setattr(REGISTRY, "_clock", None)
        REGISTRY.reset()


def test_d6_10_a_run_started_slow_is_never_probed():
    fd = load_script()
    calls = []
    w = fd.EngineWatch(_Api(FakeClock()), 40, probe=lambda: calls.append(1) or True)
    assert w.check() is False and calls == []


def test_d6_10_only_a_run_with_its_own_alpaca_client_watches_for_the_engine(tmp_path, alpaca, monkeypatch):
    fd = _script(monkeypatch, [])
    seen = []
    monkeypatch.setattr(fd, "EngineWatch", lambda *a, **k: seen.append(1))
    assert _run(fd, tmp_path, *_files(tmp_path), now=EARLIER) == 0
    assert seen == []  # a test's (or a caller's) client is left alone
