# ruff: noqa: F811
"""The owner, 24 Dec 2026: backups only in iCloud Drive, none on the Mac, 10 days. The day before, 9 whole copies there
had kept the name `.part` (macOS refused the rename), so neither the drill nor the clean-up found them; and a full disk
had cut one short."""

from __future__ import annotations

import importlib.util
import os
import sys
import time
from pathlib import Path

import pytest
from test_backup_restore import SCRIPTS, age_key, drill, mac, sh  # noqa: F401  (fixtures)

BACKUP = ["bash", "scripts/backup_local.sh"]


@pytest.fixture
def cloud(mac):
    r, env, home = mac
    age_key(home)
    icloud = home / "Library" / "Mobile Documents" / "com~apple~CloudDocs" / "kaibot-backups"
    icloud.mkdir(parents=True)
    local = home / "Projects" / "kaibot-backups"
    local.mkdir(parents=True, exist_ok=True)
    return r, {**env, "KAIBOT_BACKUP_RETRY_S": "0"}, icloud, local


def aged(p: Path, days: float) -> Path:
    p.write_text("x")
    os.utime(p, (time.time() - days * 86400,) * 2)
    return p


def fake(env: dict, tmp_path: Path, name: str, body: str) -> dict:
    d = tmp_path / f"fake-{name}"
    d.mkdir()
    (d / name).write_text("#!/bin/bash\n" + body)
    (d / name).chmod(0o755)
    return {**env, "PATH": f"{d}{os.pathsep}{env['PATH']}"}


def test_nothing_stays_on_the_mac_once_the_copy_is_written(cloud):
    r, env, icloud, local = cloud
    aged(local / "kaibot-20261223-031500.tar.gz", 1)
    x = sh(BACKUP, r, env, check=True)
    assert not list(local.glob("kaibot-*")) and "local archives deleted" in x.stdout
    (enc,) = icloud.glob("kaibot-*.age")
    ident = env["HOME"] + "/../usb/kaibot-backup.agekey"
    assert drill(r, env, "--offbox", "--offbox-dir", str(icloud), "--identity", ident, "--no-code").returncode == 0
    assert "--offbox" in drill(r, env).stderr  # the plain drill says where the backups are
    sh(BACKUP, r, {**env, "KAIBOT_BACKUP_KEEP_DAYS": "3"}, check=True)
    assert len(list(local.glob("kaibot-*.tar.gz"))) == 1


def test_no_copy_means_the_local_archives_stay(cloud, tmp_path):
    r, env, icloud, local = cloud
    old = aged(local / "kaibot-20261223-031500.tar.gz", 1)
    x = sh(BACKUP, r, fake(env, tmp_path, "age", "exit 1\n"))
    assert x.returncode == 1 and old.exists() and len(list(local.glob("kaibot-*.tar.gz"))) == 2


def test_ten_days_and_no_unfinished_copies(cloud):
    r, env, icloud, _ = cloud
    keep = [aged(icloud / f"kaibot-2026122{i}-031500.tar.gz.age", 4 - i) for i in range(1, 4)]
    old = aged(icloud / "kaibot-20261212-031500.tar.gz.age", 11)
    part = aged(icloud / "kaibot-20261213-031500.tar.gz.age.part", 2)
    now = aged(icloud / "kaibot-20261224-031500.tar.gz.age.part", 0)  # another run may be writing it
    sh(BACKUP, r, env, check=True)
    assert all(p.exists() for p in [*keep, now]) and not old.exists() and not part.exists()


@pytest.mark.parametrize("refusals, copied", [(1, False), (9, True)])
def test_a_refused_rename_is_tried_again_then_copied(cloud, tmp_path, refusals, copied):
    r, env, icloud, local = cloud
    n = tmp_path / "n"
    env = fake(env, tmp_path, "mv", f'case "$*" in *.age.part*) echo x >> {n}; [ "$(wc -l < {n})" -gt {refusals} ] || '
               '{ echo "mv: Operation not permitted" >&2; exit 1; } ;; esac\nexec /bin/mv "$@"\n')
    x = sh(BACKUP, r, env, check=True)
    (enc,) = icloud.iterdir()
    assert enc.name.endswith(".tar.gz.age") and ("so it was copied" in x.stdout) is copied
    assert not list(local.glob("kaibot-*"))


def test_a_nearly_full_disk_is_said_before_anything_is_written(cloud, tmp_path):
    r, env, icloud, local = cloud
    old = aged(local / "kaibot-20261101-031500.tar.gz", 50)
    why = tmp_path / "why"
    env = fake(env, tmp_path, "df", 'echo "Filesystem 1024-blocks Used Available Capacity Mounted"\n'
                                    'echo "/dev/x 200000000 199000000 500000 99% /"\n')
    x = sh(BACKUP, r, {**env, "KAIBOT_BACKUP_WHY_FILE": str(why)})
    assert x.returncode == 1 and "0 GB free on this disk, 5 are needed" in x.stderr
    assert why.read_text().split() == ["archive"] and old.exists() and not list(icloud.iterdir())


def test_the_drill_wants_a_postgres_with_a_server(tmp_path, monkeypatch):
    """Homebrew's libpq has initdb and pg_ctl but no server: the drill of 24 Dec 2026 failed on it."""
    spec = importlib.util.spec_from_file_location("restore_drill_pg", SCRIPTS / "restore_drill.py")
    rd = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, rd)
    spec.loader.exec_module(rd)
    bins = {}
    for name, files in (("libpq", ("initdb", "pg_ctl")), ("pg17", ("initdb", "pg_ctl", "postgres"))):
        bins[name] = tmp_path / name
        bins[name].mkdir()
        for f in files:
            (bins[name] / f).write_text("")
    monkeypatch.setattr(rd.shutil, "which", lambda n: str(bins["libpq"] / n))
    monkeypatch.setattr(rd.glob, "glob", lambda p: [str(bins["pg17"] / "initdb")] if "homebrew" in p else [])
    assert rd.pg_bindir() == bins["pg17"]
