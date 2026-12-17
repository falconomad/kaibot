"""Audit 6 O6-11 (#1594): the service's weekday start was 15:00 Berlin, which is 10:00 New York, half an hour into the
session, in the weeks the US has changed its clocks and Europe has not (mid to late March, around 1 November); the
planned stop's end (start + 30 min) fell at 10:30 New York. The start is now 13:00 Berlin: 07:00 or 08:00 New York."""

from __future__ import annotations

import importlib.util
import os
import plistlib
import subprocess
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
BERLIN, NY = ZoneInfo("Europe/Berlin"), ZoneInfo("America/New_York")


def plist_hours(tmp_path) -> set[int]:
    out, home = tmp_path / "out", tmp_path / "home"
    subprocess.run(["bash", str(SCRIPTS / "install_service.sh"), "--dry-run", "--python", "--out", str(out)], cwd=ROOT,
                   env={"HOME": str(home), "PATH": os.environ["PATH"]}, check=True, capture_output=True, text=True)
    p = plistlib.loads((out / "com.kaibot.engine.plist").read_bytes())
    return {d["Hour"] for d in p["StartCalendarInterval"]}


@pytest.mark.parametrize("day", [date(2027, 3, 16), date(2027, 3, 26), date(2027, 11, 2), date(2027, 1, 12),
                                 date(2027, 7, 14), date(2026, 12, 17)])
def test_o6_11_the_weekday_start_and_the_planned_stops_end_are_before_the_open(tmp_path, day):
    (hour,) = plist_hours(tmp_path)
    start = datetime.combine(day, time(hour, 0), BERLIN).astimezone(NY)
    assert start.time() < time(9, 0), start  # before the engine's day (09:00 New York) and the 09:30 open
    _spec = importlib.util.spec_from_file_location("kaibot_planned_stop_o6_11", SCRIPTS / "planned_stop.py")
    ps = importlib.util.module_from_spec(_spec)
    sys.modules["kaibot_planned_stop_o6_11"] = ps
    _spec.loader.exec_module(ps)
    end = ps.next_start(datetime.combine(day - timedelta(days=1), time(20, 0), BERLIN), hour).astimezone(NY)
    assert end.time() < time(9, 30), end


def test_o6_11_every_default_names_the_same_hour():
    hour = "13"
    assert f'ENGINE_HOUR="${{KAIBOT_START_HOUR:-{hour}}}"' in (SCRIPTS / "install_service.sh").read_text()
    assert f'--start-hour "${{KAIBOT_START_HOUR:-{hour}}}"' in (SCRIPTS / "service.sh").read_text()
    assert f'"--start-hour", type=int, default={hour},' in (SCRIPTS / "planned_stop.py").read_text()
