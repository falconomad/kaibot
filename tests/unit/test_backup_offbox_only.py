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


def test_a_refused_delete_is_a_note_not_the_end(cloud, tmp_path):
    r, env, icloud, local = cloud
    part = aged(icloud / "kaibot-20261213-031500.tar.gz.age.part", 2)
    env = fake(env, tmp_path, "rm", 'case "$*" in *20261213*) exit 1 ;; esac\nexec /bin/rm "$@"\n')
    x = sh(BACKUP, r, env, check=True)
    assert part.exists() and "note: cannot delete" in x.stdout and not list(local.glob("kaibot-*"))


def test_a_nearly_full_icloud_is_cleaned_before_it_is_said(cloud, tmp_path):
    r, env, icloud, local = cloud
    old = [aged(icloud / f"kaibot-202612{i}-031500.tar.gz.age", 24 - i) for i in range(1, 9)]
    x = sh(BACKUP, r, fake(env, tmp_path, "brctl", '[ "$1" != quota ] || echo "9 bytes of quota remaining"\n'))
    assert x.returncode == 1 and "iCloud Drive has 0 MB left" in x.stderr and list(local.glob("kaibot-*.tar.gz"))
    assert sum(p.exists() for p in old) == 2  # with the new one: the newest three


def test_without_a_database_dump_no_earlier_copy_goes(cloud):
    r, env, icloud, _ = cloud
    old = [aged(icloud / f"kaibot-202612{i}-031500.tar.gz.age", 24 - i) for i in range(1, 9)]
    x = sh(BACKUP, r, {**env, "KAIBOT_BACKUP_DB": "1", "KAIBOT_BACKUP_PGSERVICE": "none", "PGCONNECT_TIMEOUT": "1"})
    assert x.returncode == 1 and "database dump FAILED" in x.stderr and all(p.exists() for p in old)


def test_without_a_database_dump_an_earlier_local_archive_stays(cloud):
    """It may hold the newest dump: the night before, the dump worked and the copy to iCloud did not."""
    r, env, icloud, local = cloud
    old = [aged(local / f"kaibot-202612{d}-031500.tar.gz", n) for d, n in ((23, 1), (16, 8))]
    x = sh(BACKUP, r, {**env, "KAIBOT_BACKUP_DB": "1", "KAIBOT_BACKUP_PGSERVICE": "none", "PGCONNECT_TIMEOUT": "1"})
    assert x.returncode == 1 and len(list(icloud.glob("kaibot-*.age"))) == 1
    assert sorted(local.glob("kaibot-*.tar.gz")) == sorted(old)


def test_a_lost_database_setting_is_a_failure_once_a_dump_has_worked(cloud, tmp_path):
    """Not "never set up": behind a nightly warning the copies that hold a dump would age out."""
    r, env, icloud, local = cloud
    env = fake(fake(env, tmp_path, "pg_dump", 'echo "-- dump"\n'), tmp_path, "psql", 'echo "select 1;"\n')
    x = sh(BACKUP, r, {**env, "KAIBOT_BACKUP_DB": "1", "KAIBOT_BACKUP_PGSERVICE": "kaibot"})
    assert x.returncode == 0 and (local / ".db-ok").exists(), x.stdout + x.stderr
    old = [aged(icloud / f"kaibot-202612{i:02d}-031500.tar.gz.age", 24 - i) for i in range(1, 9)]
    part = aged(icloud / "kaibot-20261209-031500.tar.gz.age.part", 15)
    here = aged(local / "kaibot-20261223-031500.tar.gz", 1)
    x = sh(BACKUP, r, {**env, "KAIBOT_BACKUP_DB": "1"})
    assert x.returncode == 1 and "it worked until" in x.stderr
    assert all(p.exists() for p in [*old, part, here])


def test_a_dump_that_never_reached_the_offbox_folder_is_kept_too(cloud, tmp_path):
    r, env, icloud, local = cloud
    env = {**env, "KAIBOT_BACKUP_DB": "1"}
    good = fake(fake(env, tmp_path, "pg_dump", 'echo "-- dump"\n'), tmp_path, "psql", 'echo "select 1;"\n')
    bad = tmp_path / "gone" / "x"
    bad.parent.write_text("a file, no folder")
    x = sh(BACKUP, r, {**good, "KAIBOT_BACKUP_PGSERVICE": "kaibot", "KAIBOT_BACKUP_OFFBOX_DIR": str(bad)})
    (dump,) = local.glob("kaibot-*.tar.gz")
    assert x.returncode == 1 and (local / ".db-ok").exists()
    dump = aged(dump.rename(local / "kaibot-20261223-031500.tar.gz"), 1)  # last night's, never the same second
    x = sh(BACKUP, r, env)
    assert x.returncode == 1 and dump.exists() and list(icloud.glob("kaibot-*.age")), x.stdout + x.stderr


def test_a_linked_backup_folder_is_cleaned_too(cloud, tmp_path):
    r, env, icloud, local = cloud
    real = tmp_path / "real"
    local.rename(real) if local.exists() else real.mkdir()
    local.parent.mkdir(parents=True, exist_ok=True)
    local.symlink_to(real)
    old = aged(real / "kaibot-20261101-031500.tar.gz", 50)
    x = sh(BACKUP, r, env)
    assert x.returncode == 0 and not old.exists() and not list(real.glob("kaibot-*.tar.gz")), x.stdout + x.stderr


def test_a_short_copy_is_no_copy(cloud, tmp_path):
    r, env, icloud, local = cloud
    x = sh(BACKUP, r, fake(env, tmp_path, "age", 'echo age1 > "$4"\n'))
    assert x.returncode == 1 and "reads back as" in x.stderr and len(list(local.glob("kaibot-*.tar.gz"))) == 1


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


def test_a_mark_that_cannot_be_written_does_not_stop_the_offbox_copy(cloud, tmp_path):
    r, env, icloud, local = cloud
    env = fake(fake(env, tmp_path, "pg_dump", 'echo "-- dump"\n'), tmp_path, "psql", 'echo "select 1;"\n')
    (local / ".db-ok").mkdir(parents=True)
    x = sh(BACKUP, r, {**env, "KAIBOT_BACKUP_DB": "1", "KAIBOT_BACKUP_PGSERVICE": "kaibot"})
    assert "cannot write" in x.stdout and list(icloud.glob("kaibot-*.age")), x.stdout + x.stderr


def test_a_dump_that_dies_without_a_word_or_an_unreadable_mark_does_not_stop_the_offbox_copy(cloud, tmp_path):
    r, env, icloud, local = cloud
    dead = fake(fake(env, tmp_path, "pg_dump", "exit 1\n"), tmp_path, "psql", 'echo "select 1;"\n')
    x = sh(BACKUP, r, {**dead, "KAIBOT_BACKUP_DB": "1", "KAIBOT_BACKUP_PGSERVICE": "kaibot"})
    assert x.returncode == 1 and "pg_dump failed" in x.stderr and list(icloud.glob("kaibot-*.age")), x.stdout + x.stderr
    for p in icloud.glob("kaibot-*.age"):
        p.unlink()
    (local / ".db-ok" / "x").mkdir(parents=True)  # not empty, and not readable as a file
    x = sh(BACKUP, r, {**env, "KAIBOT_BACKUP_DB": "1"})
    assert "an unknown day" in x.stderr and list(icloud.glob("kaibot-*.age")), x.stdout + x.stderr
