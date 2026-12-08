"""#1069 (23/5 overnight trading, follow-up to #1068): the Docker image's fetch (engine/fetch.py) runs the same
regular-session range check as the Mac's fetch_daily.sh (scripts/check_session_envelope.py over
src/kaibot/ingest/session_envelope.py), and the engine turns a FAIL into the critical event `daily_bars_off_session`.

The numbers are SPY's of Mon 7 Dec 2026 (Alpaca SIP, raw): daily o 724.86, h 725.64, l 718.92, c 721.14. The open
and close are the official auction prints: 5 cents off the 09:30 minute's open (724.81) and 9 cents off the 15:59
minute's close (721.05), but inside the session's minute range, which is all the check asks of them. Offline: a
fake Alpaca, and the fetch is a stand-in command run as the real one is (a background process the loop polls)."""

from __future__ import annotations

import json
import logging
import shlex
import subprocess
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import pyarrow.parquet as pq

from kaibot.engine import event_names as en
from kaibot.engine import fetch as ef
from kaibot.ingest import daily_bars as db
from kaibot.ingest import session_envelope as se

ET = ZoneInfo("America/New_York")
ROOT = Path(__file__).resolve().parents[2]
DAY = date(2026, 12, 7)
SPY_DAILY = {"o": 724.86, "h": 725.64, "l": 718.92, "c": 721.14}  # 7 Dec 2026
SPY_MINUTES = (725.64, 718.92)  # the regular session's highest high and lowest low (09:30 through 16:00)
AAPL_DAILY = {"o": 348.84, "h": 352.16, "l": 345.33, "c": 349.46}
AAPL_MINUTES = (352.16, 345.33)


def _store(data: Path, bars: dict[str, dict]) -> Path:
    root = data / db.STORE
    t = pd.Timestamp("2026-12-07 00:00", tz="America/New_York").tz_convert("UTC").isoformat().replace("+00:00", "Z")
    for key, b in bars.items():
        p = db.bars_path(root, key)
        p.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(db.bars_table([{"t": t, **b, "v": 4e7, "n": 9, "vw": (b["h"] + b["l"]) / 2}], through=DAY), p)
    return root


FAKE_FETCH = """
import json, sys
sys.path.insert(0, {src!r}); sys.path.insert(0, {scripts!r})
import check_session_envelope as cli

class Api:
    def __init__(self, ranges):
        self.ranges = ranges
    def get(self, path, params):
        return {{"bars": {{s: [{{"h": h, "l": h - 0.5}}, {{"h": lo + 0.5, "l": lo}}]
                          for s, (h, lo) in self.ranges.items() if s in params["symbols"].split(",")}}}}

if {fails!r}:
    raise SystemExit(1)
rc = cli.main(["--data", sys.argv[1]], api=Api(json.loads(sys.argv[2])))
print("envelope exit", rc)  # the image's command never lets this change its own exit code
"""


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


def _engine_fetch(tmp_path, data: Path, minutes: dict, events: list, fails: bool = False) -> ef.EngineFetch:
    script = tmp_path / "fake_fetch.py"
    script.write_text(FAKE_FETCH.format(src=str(ROOT / "src"), scripts=str(ROOT / "scripts"), fails=fails))
    now = datetime(2026, 12, 8, 5, 0, tzinfo=ET)  # Monday's bars due (03:30 ET), before Tuesday's send window
    return ef.EngineFetch(lambda k, at, full=True: f"no bars for {k}", prev, nxt, lambda d: time(15, 50),
                          event=lambda kind, body: events.append((kind, body)), now=lambda: now,
                          cmd=[sys.executable, str(script), str(data), json.dumps(minutes)], cwd=tmp_path,
                          log_path=tmp_path / "logs" / "fetch_daily.log", envelope=data / ef.ENVELOPE_REPORT)


def _run(f: ef.EngineFetch) -> None:
    f.wake("start")
    f.step()
    assert f.proc is not None
    f.proc.wait(timeout=60)
    f.step()
    assert f.proc is None


# --- the check itself (#1068's function), on 7 Dec's numbers ---------------------------------------------------------
def test_the_official_auction_prints_are_not_a_finding():
    """o and c are the auction prints, a few cents off the first and last minute's own open and close: held to the
    session's range they are inside it, with no tolerance needed."""
    assert se.outside(SPY_DAILY["h"], SPY_DAILY["l"], *SPY_MINUTES, SPY_DAILY["o"], SPY_DAILY["c"]) == []
    # even an auction print the minutes' range missed by those 5 cents (0.7 bp of SPY) is within the tolerance
    assert se.outside(724.86, 718.92, 724.81, 718.92, 724.86, 721.14) == []
    # a $20 stock: one cent beyond the range is rounding, three cents is a finding
    assert se.outside(20.01, 19.0, 20.0, 19.0, 20.01, 19.5) == []
    assert se.outside(20.0, 19.0, 20.0, 19.0, 20.03, 19.5) == ["open"]


def test_an_open_or_close_from_outside_the_session_is_a_finding():
    """A 24/5 bar would open with the overnight session's first print (and close with the last after-hours one)."""
    assert se.outside(725.64, 718.92, *SPY_MINUTES, 717.10, 726.40) == ["open", "close"]
    rep = se.judge({"SPY": (725.64, 718.92, 717.10, 721.14)}, {"SPY": SPY_MINUTES}, DAY)
    assert rep["verdict"] == "FAIL" and rep["findings"] == [
        "SPY: daily open 717.1 below the session's minute range (bound 718.92)"]
    assert se.judge({"SPY": (725.64, 718.92)}, {"SPY": SPY_MINUTES}, DAY)["verdict"] == "OK"  # #1068's (h, l) form


def test_the_store_check_reads_open_and_close(tmp_path):
    root = _store(tmp_path, {"SPY": SPY_DAILY})
    assert se.stored_bars(root, DAY, ["SPY"]) == {"SPY": (725.64, 718.92, 724.86, 721.14)}


# --- the image's command ------------------------------------------------------------------------------------------
def _stub(path: Path, code: int, mark: Path) -> Path:
    path.write_text(f"import pathlib, sys\npathlib.Path({str(mark)!r}).open('a').write(' '.join(sys.argv[1:]) + "
                    f"'\\n')\nraise SystemExit({code})\n")
    return path


def _image_cmd(monkeypatch, tmp_path, fetch_rc: int, envelope_rc: int):
    mark = tmp_path / "ran.txt"
    monkeypatch.setattr(ef, "SCRIPT", tmp_path / "no_fetch_daily.sh")
    monkeypatch.setattr(ef, "PY_SCRIPT", _stub(tmp_path / "fetch_daily.py", fetch_rc, mark))
    monkeypatch.setattr(ef, "ENVELOPE_SCRIPT", _stub(tmp_path / "check_session_envelope.py", envelope_rc, mark))
    data = tmp_path / "data"
    data.mkdir()
    r = subprocess.run(ef.default_cmd(data), capture_output=True, text=True, timeout=60)
    return r.returncode, (mark.read_text().splitlines() if mark.exists() else [])


def test_the_image_command_runs_the_check_after_a_good_fetch_and_keeps_its_exit_code(monkeypatch, tmp_path):
    rc, ran = _image_cmd(monkeypatch, tmp_path, fetch_rc=0, envelope_rc=1)  # the check FAILs: the fetch did not
    data = tmp_path / "data"
    assert rc == 0 and len(ran) == 3
    assert ran[1] == f"--data {data} --check" and ran[2] == f"--data {data} --per-min {ef.ENGINE_PER_MIN}"


def test_the_image_command_skips_the_check_when_the_fetch_failed(monkeypatch, tmp_path):
    rc, ran = _image_cmd(monkeypatch, tmp_path, fetch_rc=1, envelope_rc=0)
    assert rc == 1 and len(ran) == 1  # the download only: no offline check, no range check, its failure kept


def test_the_image_ships_the_check():
    text = (ROOT / "Dockerfile").read_text()
    assert ef.ENVELOPE_SCRIPT.name in text and ef.ENVELOPE_SCRIPT.exists()


def test_the_image_command_names_the_check(monkeypatch):
    monkeypatch.setattr(ef, "SCRIPT", Path("/nowhere/fetch_daily.sh"))
    assert shlex.quote(str(ef.ENVELOPE_SCRIPT)) in ef.default_cmd(Path("/nowhere"))[-1]


def test_the_check_runs_with_the_engine_requirements_only(tmp_path):
    """In the image (requirements-engine.txt only) the script imports and answers: no store here, exit 2."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("engine_imports", ROOT / "tests" / "unit" / "test_engine_imports.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    code = ("import importlib.abc, runpy, sys\n"
            f"BLOCKED = {set(mod.NOT_IN_THE_IMAGE)!r}\n"
            "class Block(importlib.abc.MetaPathFinder):\n"
            "    def find_spec(self, name, path=None, target=None):\n"
            "        if name.split('.')[0] in BLOCKED:\n"
            "            raise ModuleNotFoundError(name, name=name)\n"
            "sys.meta_path.insert(0, Block())\n"
            f"sys.argv = [{str(ef.ENVELOPE_SCRIPT)!r}, '--data', {str(tmp_path)!r}]\n"
            f"runpy.run_path({str(ef.ENVELOPE_SCRIPT)!r}, run_name='__main__')\n")
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120,
                       env={"PYTHONPATH": str(ROOT / "src"), "PATH": "/usr/bin:/bin"})
    assert r.returncode == 2 and "no daily bars" in r.stdout, (r.stdout[-1000:], r.stderr[-2000:])


# --- the engine reads the verdict ---------------------------------------------------------------------------------
def test_a_normal_day_passes(tmp_path, caplog):
    data = tmp_path / "data"
    _store(data, {"SPY": SPY_DAILY, "AAPL": AAPL_DAILY})
    events: list = []
    with caplog.at_level(logging.ERROR, logger="kaibot.engine"):
        _run(_engine_fetch(tmp_path, data, {"SPY": SPY_MINUTES, "AAPL": AAPL_MINUTES}, events))
    kinds = [k for k, _ in events]
    assert kinds == ["daily_fetch", "daily_fetch"]
    assert events[-1][1]["state"] == "finished" and events[-1][1]["envelope"] == "OK"
    assert not caplog.records


def test_an_overnight_contaminated_bar_is_a_critical_event(tmp_path, caplog):
    """7 Dec's AAPL overnight low (344.51) taken into a 24/5 daily bar, on SPY's shape too: below the session."""
    data = tmp_path / "data"
    _store(data, {"SPY": {**SPY_DAILY, "l": 717.10, "o": 717.10}, "AAPL": {**AAPL_DAILY, "l": 344.51}})
    events: list = []
    with caplog.at_level(logging.ERROR, logger="kaibot.engine"):
        _run(_engine_fetch(tmp_path, data, {"SPY": SPY_MINUTES, "AAPL": AAPL_MINUTES}, events))
    assert [k for k, _ in events] == ["daily_fetch", "daily_fetch", "daily_bars_off_session"]
    assert events[1][1]["envelope"] == "FAIL"
    body = events[2][1]
    assert body["session"] == "2026-12-07" and body["keys_outside"] == ["AAPL", "SPY"] and body["compared"] == 2
    assert any("daily low 344.51 below" in x for x in body["findings"])
    assert en.severity("daily_bars_off_session") == "critical"
    assert any("outside the regular session" in r.getMessage() for r in caplog.records)


def test_an_older_report_or_a_failed_fetch_is_not_read(tmp_path):
    data = tmp_path / "data"
    _store(data, {"SPY": {**SPY_DAILY, "l": 717.10}})
    report = data / ef.ENVELOPE_REPORT
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps({"verdict": "FAIL", "session": "2026-12-04"}))  # an earlier night's
    events: list = []
    _run(_engine_fetch(tmp_path, data, {"SPY": SPY_MINUTES}, events, fails=True))
    assert [k for k, _ in events] == ["daily_fetch", "daily_fetch_failed"]
    assert json.loads(report.read_text())["session"] == "2026-12-04"  # nothing ran after the failed download
