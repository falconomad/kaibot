# ruff: noqa: F811
"""Audit 6 O-3 (#1551) and O-10 (#1558): the off-box backup cannot stop without an alarm, and its alarm is not turned
green by the engine watcher.

- An off-box copy that worked once leaves a mark; after that, "not set up" (iCloud Drive signed out, the key gone) is
  a failure (exit 1), not a nightly note (exit 3).
- The copy is read back; with iCloud Drive, `brctl quota` below two copies is a failure (a full iCloud uploads
  nothing and the copy still looked written).
- The newest 3 off-box copies are never pruned by age.
- A failed backup runs again at the 07:45 catch-up (the day's mark was written even when it failed).
- With HEALTHCHECKS_DAILY_URL the nightly job pings a check of its own: success only after a verified off-box copy,
  /fail otherwise (also for "not set up"); the engine's check gets a /log line only. auto_release pings
  HEALTHCHECKS_RELEASE_URL. Unset: as before (the engine's check).
No network: Healthchecks is a local stand-in (test_backup_restore's `pings`)."""

from __future__ import annotations

import importlib.util
import os
import time
from pathlib import Path

import pytest
from test_backup_restore import SCRIPTS, daily, mac, pings, sh  # noqa: F401  (fixtures)

ICLOUD = ("Library", "Mobile Documents", "com~apple~CloudDocs")


def _icloud(home: Path) -> Path:
    p = home.joinpath(*ICLOUD)
    p.mkdir(parents=True, exist_ok=True)
    return p


def _next_second() -> None:
    """The archive is named by the second (kaibot-YYYYMMDD-HHMMSS.tar.gz): a second run in the same second writes the
    same name, and the tests that count two archives were flaky on fast runners. Wait for the next second."""
    time.sleep(1.05 - time.time() % 1)


def _backup(r, env, **extra):
    return sh(["bash", "scripts/backup_local.sh"], r, {**env, **extra})


def _brctl(tmp_path: Path, env: dict, left: int) -> dict:
    b = tmp_path / "brctlbin"
    b.mkdir(exist_ok=True)
    (b / "brctl").write_text(f"#!/bin/sh\n[ \"$1\" = quota ] && echo '{left} bytes of quota remaining'\n")
    (b / "brctl").chmod(0o755)
    return {**env, "PATH": f"{b}{os.pathsep}{env['PATH']}"}


def test_o6_3_icloud_lost_after_a_copy_worked_is_a_failure(mac):
    r, env, home = mac
    icloud = _icloud(home)
    (home / "Projects" / "kaibot-secrets" / "backup.pass").write_text("pw\n")
    assert _backup(r, env).returncode == 0
    mark = home / "Projects" / "kaibot-backups" / ".offbox-ok"
    assert mark.read_text().split(" ", 1)[1].strip().endswith("kaibot-backups")
    for p in sorted(icloud.rglob("*"), reverse=True):
        p.unlink() if p.is_file() else p.rmdir()
    icloud.rmdir()  # iCloud Drive signed out
    _next_second()
    x = _backup(r, env)
    assert x.returncode == 1, x.stdout + x.stderr
    assert "off-box copy FAILED: it was written until" in x.stderr and "no iCloud Drive" in x.stderr
    assert "WARNING no off-box copy" not in x.stdout
    assert len(list((home / "Projects" / "kaibot-backups").glob("kaibot-*.tar.gz"))) == 1  # kept


def test_o6_3_key_removed_after_a_copy_worked_is_a_failure(mac):
    r, env, home = mac
    _icloud(home)
    key = home / "Projects" / "kaibot-secrets" / "backup.pass"
    key.write_text("pw\n")
    assert _backup(r, env).returncode == 0
    key.unlink()
    x = _backup(r, env)
    assert x.returncode == 1 and "no key for iCloud Drive" in x.stderr, x.stdout + x.stderr


def test_o6_3_never_set_up_stays_a_warning(mac):
    r, env, home = mac
    x = _backup(r, env)
    assert x.returncode == 3 and "WARNING no off-box copy, not set up" in x.stdout
    assert not (home / "Projects" / "kaibot-backups" / ".offbox-ok").exists()


def test_o6_3_a_full_icloud_is_a_failure(mac, tmp_path):
    r, env, home = mac
    icloud = _icloud(home)
    (home / "Projects" / "kaibot-secrets" / "backup.pass").write_text("pw\n")
    x = _backup(r, _brctl(tmp_path, env, 1000))
    assert x.returncode == 1 and "iCloud Drive has 0 MB left" in x.stderr, x.stdout + x.stderr
    assert not (home / "Projects" / "kaibot-backups" / ".offbox-ok").exists()
    assert list((icloud / "kaibot-backups").glob("*.enc"))  # written, but not counted as off the box
    y = _backup(r, _brctl(tmp_path, env, 50 * 2**30))
    assert y.returncode == 0, y.stdout + y.stderr


def test_o6_3_the_newest_three_copies_are_never_pruned(mac, tmp_path):
    r, env, home = mac
    (home / "Projects" / "kaibot-secrets" / "backup.pass").write_text("pw\n")
    off = tmp_path / "disk" / "kaibot-backups"
    off.mkdir(parents=True)
    old = time.time() - 40 * 86400
    for i in range(5):  # five copies of 40+ days ago (the last ones before syncing stopped)
        f = off / f"kaibot-2026010{i}-000000.tar.gz.enc"
        f.write_text("x")
        os.utime(f, (old + i, old + i))
    assert _backup(r, env, KAIBOT_BACKUP_OFFBOX_DIR=str(off)).returncode == 0
    left = sorted(p.name for p in off.glob("kaibot-*.enc"))
    assert len(left) == 3
    assert {"kaibot-20260104-000000.tar.gz.enc", "kaibot-20260103-000000.tar.gz.enc"} <= set(left)


def test_o6_3_a_failed_backup_runs_again_at_the_catch_up(mac, pings, tmp_path):
    r, env, home = mac
    url, got = pings
    (home / "Projects" / "kaibot-secrets" / "backup.pass").write_text("pw\n")
    blocker = tmp_path / "not-a-disk"
    blocker.write_text("x")
    x = daily(r, env, url, KAIBOT_BACKUP_OFFBOX_DIR=str(blocker / "kb"))
    assert x.returncode == 1 and "daily job FAILED: backup" in x.stdout
    off = tmp_path / "disk" / "kaibot-backups"
    _next_second()
    y = daily(r, env, url, KAIBOT_BACKUP_OFFBOX_DIR=str(off))  # the 07:45 catch-up, the disk back
    assert y.returncode == 0 and "again: it failed with code 1 earlier today" in y.stdout, y.stdout + y.stderr
    assert list(off.glob("kaibot-*.enc"))
    z = daily(r, env, url, KAIBOT_BACKUP_OFFBOX_DIR=str(off))
    assert "daily job: backup" not in z.stdout  # done for today
    assert not list((home / "Projects" / "kaibot-backups").glob("kaibot-*.tar.gz"))  # copied off (24 Dec 2026)


# ---------------------------------------------------------------- O-10: checks of their own
def test_o6_10_the_daily_job_pings_its_own_check(mac, pings, tmp_path):
    r, env, home = mac
    url, got = pings
    own = url + "-daily"
    (home / "Projects" / "kaibot-secrets" / "backup.pass").write_text("pw\n")
    off = tmp_path / "disk" / "kaibot-backups"
    x = daily(r, env, url, KAIBOT_BACKUP_OFFBOX_DIR=str(off), HEALTHCHECKS_DAILY_URL=own)
    assert x.returncode == 0, x.stdout + x.stderr
    assert [p for p, _ in got] == ["/uuid-daily"], got  # success on its own check; nothing on the engine's


def test_o6_10_not_set_up_is_red_on_the_daily_check_and_a_log_on_the_engines(mac, pings):
    r, env, home = mac
    url, got = pings
    x = daily(r, env, url, HEALTHCHECKS_DAILY_URL=url + "-daily")
    assert x.returncode == 0, x.stdout + x.stderr  # not a failed job: nothing to retry
    assert sorted(p for p, _ in got) == ["/uuid-daily/fail", "/uuid/log"], got
    assert "backup without its off-box copy" in dict(got)["/uuid-daily/fail"]


def test_o6_10_a_failed_backup_is_red_on_the_daily_check_only(mac, pings, tmp_path):
    r, env, home = mac
    url, got = pings
    (home / "Projects" / "kaibot-secrets" / "backup.pass").write_text("pw\n")
    blocker = tmp_path / "not-a-disk"
    blocker.write_text("x")
    x = daily(r, env, url, KAIBOT_BACKUP_OFFBOX_DIR=str(blocker / "kb"), HEALTHCHECKS_DAILY_URL=url + "-daily")
    assert x.returncode == 1
    assert sorted(p for p, _ in got) == ["/uuid-daily/fail", "/uuid/log"], got  # never /fail on the engine's


def _hc():
    spec = importlib.util.spec_from_file_location("healthcheck_o610", SCRIPTS / "healthcheck.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_o6_10_check_urls_fall_back_to_the_engines(tmp_path):
    hc = _hc()
    env_file = tmp_path / ".env"
    env_file.write_text("HEALTHCHECKS_PING_URL=https://hc-ping.com/engine\nHEALTHCHECKS_RELEASE_URL='https://hc-ping.com/rel'\n")
    assert hc.check_url({}, str(env_file), "release") == "https://hc-ping.com/rel"
    assert hc.check_url({}, str(env_file), "daily") == "https://hc-ping.com/engine"
    assert hc.check_url({"HEALTHCHECKS_DAILY_URL": "https://hc-ping.com/d/"}, str(env_file), "daily") == \
        "https://hc-ping.com/d"
    assert hc.check_url({}, str(env_file)) == "https://hc-ping.com/engine"


def test_o6_10_auto_release_pings_its_own_check():
    src = (SCRIPTS / "auto_release.py").read_text()
    assert '"--check", "release"' in src


@pytest.mark.parametrize("check", ["release", "daily"])
def test_o6_10_healthcheck_cli_takes_the_check(check, tmp_path):
    hc = _hc()
    sent = []

    class P:
        def __init__(self, url, *a):
            sent.append(url)

        def send(self, *a):
            pass

        def wait(self):
            pass

    hc.Pinger = P
    key = hc.CHECK_KEYS[check]
    os.environ[key] = f"https://hc-ping.com/{check}"
    try:
        assert hc.main(["--check", check, "fail", "x"]) == 0
    finally:
        del os.environ[key]
    assert sent == [f"https://hc-ping.com/{check}"]
