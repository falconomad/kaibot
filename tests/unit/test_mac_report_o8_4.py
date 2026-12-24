# ruff: noqa: F811
"""Audit 8 O8-4 (#2042): the owner hears that the Mac's alarms are off or the nightly job failed.

Without HEALTHCHECKS_PING_URL each alarm was one line in a log on the Mac. The service leaves two small files, the
engine's main loop puts them into its heartbeat and writes one health event per change (engine/mac_report.py)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest
from test_backup_restore import daily, mac, sh  # noqa: F401  (mac: a fixture)

from kaibot.engine.mac_report import MacReport

OFF = {"at": "2026-12-23T01:00:00Z", "engine": False, "daily": False, "release": False}
FAILED = {"at": "2026-12-23T02:20:00Z", "failed": ["backup", "fetch_daily"], "why": ["offbox_permission", "runner"]}


def report(tmp_path, alarms=None, job=None):
    for name, d in (("mac_alarms.json", alarms), ("daily_job.json", job)):
        if d is not None:
            (tmp_path / name).write_text(d if isinstance(d, str) else json.dumps(d))
    got = []
    return MacReport(tmp_path, lambda k, d: got.append((k, d))), got


def test_one_event_per_change_also_across_a_restart_and_the_report_on_every_beat(tmp_path):
    m, got = report(tmp_path, OFF, FAILED)
    want = {"alarms_off": ["engine", "daily", "release"], "daily": FAILED}
    assert m.step() == want == m.step()
    assert got == [("mac_alarms_off", {"checks": want["alarms_off"]}), ("daily_job_failed", FAILED)]
    m, got = report(tmp_path)  # the engine starts again
    assert m.step() == want and got == []
    m, got = report(tmp_path, {**OFF, "engine": True, "daily": True, "release": True},
                    {"at": "2026-12-24T02:20:00Z", "failed": [], "why": []})
    assert m.step()["alarms_off"] == [] and got == []  # mended: said by the report, no event
    m, got = report(tmp_path, OFF, {**FAILED, "at": "2026-12-25T02:20:00Z"})
    m.step()
    assert [k for k, _ in got] == ["mac_alarms_off", "daily_job_failed"]  # off again, and another failed night


def test_alarms_that_stay_off_are_said_again_each_week_on_a_new_york_day(tmp_path):
    """The push came with a later migration (0112): what was said once, before it, never reached the phone."""
    m, got = report(tmp_path, OFF, FAILED)
    t = datetime(2026, 12, 23, 22, 0, tzinfo=UTC)  # 17:00 in New York
    while t < datetime(2027, 1, 7, 12, 0, tzinfo=UTC):
        before = len(got)
        m.step(t)
        if len(got) > before:
            assert (t.day, t.hour) in ((23, 22), (30, 5), (6, 5)), t  # New York's midnight, seven days on
        t += timedelta(minutes=30)
        m = MacReport(tmp_path, m.event)  # a restart changes nothing
    assert [k for k, _ in got] == ["mac_alarms_off", "daily_job_failed", "mac_alarms_off", "mac_alarms_off"]


def test_a_note_without_the_day_or_with_an_odd_one_is_said_once_more(tmp_path):
    t = datetime(2026, 12, 24, 15, 0, tzinfo=UTC)
    for day in (None, "x", 5, "2027-03-01"):  # the notes of before; a clock that was wrong
        m, got = report(tmp_path, OFF)
        note = {"alarms_off": ["engine", "daily", "release"], "daily": None, "alarms_day": day}
        (tmp_path / "mac_said.json").write_text(json.dumps(note))
        m.step(t), m.step(t)
        assert len(got) == 1, day


def test_no_word_from_the_service_repeats_nothing(tmp_path):
    m, got = report(tmp_path, OFF, FAILED)
    m.step(datetime(2026, 12, 1, tzinfo=UTC))
    (tmp_path / "mac_alarms.json").unlink()
    m.step(datetime(2026, 12, 24, tzinfo=UTC))
    assert len(got) == 2


@pytest.mark.parametrize("alarms, job", [
    (None, None), ("", "{"), ("[]", "3"), ({"engine": "no"}, {"at": 5, "failed": []}),
    ({"engine": False}, {"failed": ["x"]})])
def test_no_file_or_an_odd_one_says_nothing(tmp_path, alarms, job):
    m, got = report(tmp_path, alarms, job)
    assert m.step() == {} and got == []


def test_only_plain_words_leave_the_mac(tmp_path):
    m, _ = report(tmp_path, None, {**FAILED, "failed": ["backup", "https://hc-ping.com/x", 3], "why": "runner"})
    assert m.step()["daily"] == {"at": FAILED["at"], "failed": ["backup"], "why": []}


def test_a_disk_that_keeps_no_note_gets_no_event_every_pass(tmp_path):
    m, got = report(tmp_path, OFF)
    (tmp_path / "mac_said.json.tmp").mkdir()
    assert m.step() == {"alarms_off": ["engine", "daily", "release"]} == m.step() and got == []


# ---------------------------------------------------------------- the service's half
def _live(r, name):
    return json.loads((r / "data" / "live" / name).read_text())


def test_the_nightly_job_leaves_its_result_and_whether_alarms_are_on_never_an_address(mac, tmp_path):
    r, env, home = mac
    (home / "Projects" / "kaibot-secrets" / "backup.pass").write_text("pw\n")
    blocker = tmp_path / "not-a-disk"
    blocker.write_text("x")
    x = daily(r, env, "", KAIBOT_BACKUP_OFFBOX_DIR=str(blocker / "kb"))
    assert x.returncode == 1, x.stdout + x.stderr
    d = _live(r, "daily_job.json")
    assert d["failed"] == ["backup"] and d["why"] == ["offbox"] and d["at"].endswith("Z")
    assert {k: v for k, v in _live(r, "mac_alarms.json").items() if k != "at"} == {
        "engine": False, "daily": False, "release": False}
    url = "http://127.0.0.1:9/never"
    x = daily(r, env, "", KAIBOT_BACKUP_OFFBOX_DIR=str(tmp_path / "disk"), HEALTHCHECKS_DAILY_URL=url)
    assert x.returncode == 0, x.stdout + x.stderr
    assert _live(r, "daily_job.json")["failed"] == [] == _live(r, "daily_job.json")["why"]
    assert _live(r, "mac_alarms.json")["daily"] is True and _live(r, "mac_alarms.json")["engine"] is False
    assert not [p for p in (r / "data" / "live").glob("*.json") if url in p.read_text()]
    m = MacReport(r / "data" / "live", lambda k, d: None)
    assert m.read()["alarms_off"] == ["engine", "release"]


def test_macos_refusing_icloud_is_said_with_the_steps(mac, tmp_path):
    """"Operation not permitted" is EPERM, which no chmod gives: bash's own message is stood in for."""
    r, env, home = mac
    (home / "Projects" / "kaibot-secrets" / "backup.pass").write_text("pw\n")
    s = (r / "scripts" / "backup_local.sh").read_text()
    probe = 'err="$( { : > "$PROBE"; } 2>&1)"'
    assert s.count(probe) == 1
    (r / "scripts" / "backup_local.sh").write_text(s.replace(
        probe, 'err="$(echo "bash: $PROBE: Operation not permitted"; exit 1)"'))
    why = tmp_path / "why"
    x = sh(["bash", "scripts/backup_local.sh"], r, {**env, "KAIBOT_BACKUP_OFFBOX_DIR": str(tmp_path / "disk"),
                                                    "KAIBOT_BACKUP_WHY_FILE": str(why)})
    assert x.returncode == 1 and why.read_text().split() == ["offbox_permission"]
    for words in ("Full Disk Access", "Cmd+Shift+G", "/bin/bash", "launchctl kickstart gui/", "com.kaibot.daily"):
        assert words in x.stderr, x.stderr
    assert list((home / "Projects" / "kaibot-backups").glob("kaibot-*.tar.gz"))  # the archive is kept


def test_a_good_copy_leaves_no_probe_file(mac, tmp_path):
    r, env, home = mac
    (home / "Projects" / "kaibot-secrets" / "backup.pass").write_text("pw\n")
    x = sh(["bash", "scripts/backup_local.sh"], r, {**env, "KAIBOT_BACKUP_OFFBOX_DIR": str(tmp_path / "disk")})
    assert x.returncode == 0, x.stdout + x.stderr
    assert [p.suffix for p in (tmp_path / "disk").iterdir()] == [".enc"]


@pytest.mark.parametrize("clock, code, failed, why", [
    ("0315", 1, [], []),  # a late price: the 07:45 run asks again
    ("0315", 4, ["fetch_daily"], ["prices_held"]),  # a hold needs a person now
    ("1010", 1, ["fetch_daily"], [])])  # the day's first run after a login: no second run comes
def test_o9_2_the_first_night_run_with_a_late_price_is_no_failure(mac, tmp_path, clock, code, failed, why):
    r, env, home = mac
    b = tmp_path / "clock"
    b.mkdir()
    (b / "date").write_text(f'#!/bin/sh\n[ "$1" = +%H%M ] && {{ echo {clock}; exit 0; }}\nexec /bin/date "$@"\n')
    (b / "date").chmod(0o755)
    f = r / "scripts" / "fetch_daily.sh"
    f.write_text(f"#!/bin/bash\nexit {code}\n")
    f.chmod(0o755)
    (home / "Projects" / "kaibot-secrets" / "backup.pass").write_text("pw\n")
    env = {**env, "PATH": f"{b}:{env['PATH']}"}
    more = {"KAIBOT_BACKUP_OFFBOX_DIR": str(tmp_path / "disk"), "KAIBOT_DAILY_FETCH": "1", "KAIBOT_CUSTOM_HISTORY": "0"}
    x = daily(r, env, "", **more)
    assert (x.returncode, _live(r, "daily_job.json")["failed"], _live(r, "daily_job.json")["why"]) == (
        1 if failed else 0, failed, why), x.stdout + x.stderr
    if clock == "0315" and code == 1:
        assert "asked again at 07:45" in x.stdout and "FAILED" not in x.stdout
        x = daily(r, env, "", **more)  # the second run of the night, and the price is still missing
        assert x.returncode == 1 and _live(r, "daily_job.json")["failed"] == ["fetch_daily"], x.stdout
