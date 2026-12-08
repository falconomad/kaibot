"""Audit 3 E-6 / D-15 (#854, M24 10D.3): the engine asks for a fetch when its data is late, says when its own fetch
is not set up, and the Docker image ships the fetch.

Before: the engine's fetch (#692) ran only at the start and on waking. A night job that failed twice (21:15 and
01:45 ET) left an awake engine waiting for a person: `multi_day_data_late` at 03:30 ET and no fetch. In the image
(no scripts/) nothing could be started at all.

The drill of the ticket's "done when": engine awake, the store without the session, the night job never runs: a
`daily_fetch` event appears after the deadline and the bars (so the decision) are in before 15:50 ET. The fetch is a
stand-in command (no network in tests), run as the real one is (engine/fetch.py polls a background process)."""

from __future__ import annotations

import inspect
import re
import subprocess
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from kaibot.engine import fetch as ef

ET = ZoneInfo("America/New_York")
ROOT = Path(__file__).resolve().parents[1]
MON, TUE, WED = date(2026, 8, 3), date(2026, 8, 4), date(2026, 8, 5)


def prev(d):
    d -= timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def nxt(d):
    d += timedelta(days=1)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


class World:
    def __init__(self, tmp_path, at):
        self.t, self.store, self.events = at, tmp_path / "store", []
        self.store.mkdir()
        (self.store / str(MON)).write_text("bars")  # Monday's bars came with Monday night's job

    def now(self):
        return self.t

    def missing(self, k, now, full=True):
        return None if (self.store / str(k)).exists() else f"the daily store has no SPY bar for {k}"

    def fetch(self, tmp_path, fails=False):
        script = tmp_path / "fake_fetch.py"
        script.write_text("import sys, pathlib\n"
                          + ("raise SystemExit(1)\n" if fails else "")
                          + "pathlib.Path(sys.argv[1], sys.argv[2]).write_text('bars')\n")
        return ef.EngineFetch(self.missing, prev, nxt, lambda d: time(15, 50),
                              event=lambda k, b: self.events.append((self.t, k, b)), now=self.now,
                              cmd=[sys.executable, str(script), str(self.store), str(TUE)], cwd=tmp_path,
                              log_path=tmp_path / "logs" / "fetch_daily.log")


def _loop(f, w, until, step=timedelta(minutes=1)):
    """The engine's loop, awake the whole time: one pass a minute (no pass is an hour after the last: no wake)."""
    while w.t < until:
        f.step()
        if f.proc is not None:
            f.proc.wait(timeout=20)
        w.t += step


def test_drill_engine_awake_no_night_job_fetches_after_the_deadline_and_has_the_bars_before_1550(tmp_path):
    w = World(tmp_path, datetime(2026, 8, 4, 20, 0, tzinfo=ET))  # Tuesday 20:00 ET, the engine running
    f = w.fetch(tmp_path)
    f.wake("start")
    _loop(f, w, datetime(2026, 8, 5, 3, 29, tzinfo=ET))
    assert not w.events  # before the deadline Tuesday's bars are not due: the night job's time
    _loop(f, w, datetime(2026, 8, 5, 15, 50, tzinfo=ET))
    started = [(t, b) for t, k, b in w.events if k == "daily_fetch" and b["state"] == "started"]
    assert started and started[0][1]["session"] == str(TUE) and started[0][1]["asked"] == "deadline"
    assert datetime(2026, 8, 5, 3, 30, tzinfo=ET) <= started[0][0] < datetime(2026, 8, 5, 3, 32, tzinfo=ET)
    assert w.missing(TUE, w.now()) is None  # the bars are in, so the decision is taken before the 15:50 send
    assert len(started) == 1  # and once they are, nothing more is started


def test_a_failed_fetch_is_started_again_every_30_minutes_up_to_its_bound(tmp_path, caplog):
    w = World(tmp_path, datetime(2026, 8, 5, 3, 0, tzinfo=ET))
    f = w.fetch(tmp_path, fails=True)
    f.wake("start")
    with caplog.at_level("ERROR", logger="kaibot.engine"):
        _loop(f, w, datetime(2026, 8, 5, 15, 50, tzinfo=ET))
    started = [t for t, k, b in w.events if k == "daily_fetch" and b["state"] == "started"]
    failed = [t for t, k, b in w.events if k == "daily_fetch_failed"]
    assert len(started) == ef.MAX_STARTS == len(failed)
    gaps = [(b - a) for a, b in zip(started, started[1:], strict=False)]
    assert all(timedelta(minutes=30) <= g <= timedelta(minutes=32) for g in gaps), gaps
    said = [r for r in caplog.records if "fetches by the engine: none started again" in r.getMessage()]
    assert len(said) == 1  # the bound is said once


def test_nothing_is_asked_alone_before_the_first_check(tmp_path):
    """The loop's ordinary passes still start nothing until the start has made the first check (#692's rule)."""
    w = World(tmp_path, datetime(2026, 8, 5, 9, 0, tzinfo=ET))
    f = w.fetch(tmp_path)
    _loop(f, w, datetime(2026, 8, 5, 11, 0, tzinfo=ET))
    assert not w.events


def test_without_fetch_daily_sh_the_image_runs_the_downloader_under_the_lock_then_its_check(monkeypatch, tmp_path):
    monkeypatch.setattr(ef, "SCRIPT", tmp_path / "no_such.sh")
    (tmp_path / "universe").mkdir()
    (tmp_path / "universe" / "former_members.csv").write_text("symbol,asof_date\n")
    cmd = ef.default_cmd(tmp_path)
    assert cmd[:4] == [sys.executable, str(ef.LOCK_SCRIPT), str(tmp_path / "fetch_daily.lock"), "--"]
    assert cmd[4:6] == ["/bin/sh", "-c"]
    assert f"--data {tmp_path} --per-min 40 --lock-held --symbols-file {tmp_path / 'universe' / 'former_members.csv'}" \
           " && " in cmd[6] and f"--data {tmp_path} --check; rc=$?" in cmd[6]
    (tmp_path / "universe" / "former_members.csv").unlink()  # #848: as fetch_daily.sh, the membership's own members
    assert "--per-min 40 --lock-held --pit-universe && " in ef.default_cmd(tmp_path)[6]
    monkeypatch.setattr(ef, "SCRIPT", ROOT / "scripts" / "fetch_daily.sh")
    assert ef.default_cmd(tmp_path) == ["/bin/bash", str(ROOT / "scripts" / "fetch_daily.sh")]  # the Mac: as before


def test_the_dockerfile_ships_every_script_the_image_fetch_runs():
    text = (ROOT / "Dockerfile").read_text()
    copied = {Path(x).name for line in re.findall(r"^COPY (.+)$", text, re.M) for x in line.split()[:-1]}
    assert {ef.PY_SCRIPT.name, ef.LOCK_SCRIPT.name, "fetch_history.py"} <= copied
    assert "fetch_daily.sh" not in copied  # the Mac script (pip into .venv, caffeinate) stays out of the image
    assert re.search(r"chown 1000:1000 /app/logs /app/data", text)  # the engine user writes its log and store


BLOCKED_PROGRAM = """
import importlib.abc, runpy, sys
BLOCKED = {blocked!r}
class Block(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] in BLOCKED:
            raise ModuleNotFoundError(name + " is not installed in the engine image", name=name)
        return None
sys.meta_path.insert(0, Block())
sys.argv = [{script!r}, "--status", "--data", {data!r}]
runpy.run_path({script!r}, run_name="__main__")
"""


def test_the_downloader_runs_with_the_engine_requirements_only(tmp_path):
    import importlib.util

    spec = importlib.util.spec_from_file_location("engine_imports", ROOT / "tests" / "unit" / "test_engine_imports.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    NOT_IN_THE_IMAGE = mod.NOT_IN_THE_IMAGE

    code = BLOCKED_PROGRAM.format(blocked=set(NOT_IN_THE_IMAGE), script=str(ef.PY_SCRIPT), data=str(tmp_path))
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120,
                       env={"PYTHONPATH": str(ROOT / "src"), "PATH": "/usr/bin:/bin"})
    assert r.returncode == 0 and "Daily bar store" in r.stdout, (r.stdout[-1000:], r.stderr[-2000:])


def test_fetch_daily_takes_the_keys_from_the_environment_without_an_env_file(monkeypatch, tmp_path):
    """Decision 11 (env-only settings): the image may run without a mounted .env."""
    sys.path.insert(0, str(ROOT / "scripts"))
    import fetch_daily

    got = {}

    class Stop(Exception):
        pass

    def alpaca(key, secret, per_min):
        got.update(key=key, secret=secret, per_min=per_min)
        raise Stop

    monkeypatch.setattr(fetch_daily, "Alpaca", alpaca)
    monkeypatch.setattr(fetch_daily, "ensure_ca_bundle", lambda: None)
    monkeypatch.setenv("ALPACA_API_KEY", "k-test")
    monkeypatch.setenv("ALPACA_API_SECRET", "s-test")
    with pytest.raises(Stop):
        fetch_daily.main(["--env", str(tmp_path / "none.env"), "--data", str(tmp_path), "--per-min", "40",
                          "--symbols", "AAPL"])
    assert got == {"key": "k-test", "secret": "s-test", "per_min": 40}
    monkeypatch.delenv("ALPACA_API_KEY")
    assert fetch_daily.main(["--env", str(tmp_path / "none.env"), "--data", str(tmp_path), "--symbols", "AAPL"]) == 2


def test_the_engine_says_when_its_own_fetch_is_not_set_up():
    from kaibot.engine import __main__ as m

    src = inspect.getsource(m.main)
    i = src.index("engine_fetch.for_engine(eng)")
    assert "log.exception(" in src[i:i + 400] and "contextlib.suppress" not in src[i - 80:i]
