# ruff: noqa: F811
"""Audit 8, round 11: a disk that fills while the archive is written. `tar && mv` does not stop a `set -e` script,
so the backup went on: it named an archive that was not there and deleted the old ones."""

from __future__ import annotations

import os
import time

from test_backup_restore import mac, sh  # noqa: F401  (fixtures)


def test_an_archive_that_cannot_be_written_is_a_failure_and_deletes_nothing(mac, tmp_path):
    r, env, home = mac
    dest = home / "Projects" / "kaibot-backups"
    dest.mkdir(parents=True, exist_ok=True)
    olds = [dest / f"kaibot-2026010{i}-030000.tar.gz" for i in range(1, 5)]
    for i, p in enumerate(olds):
        p.write_text("old")
        os.utime(p, (time.time() - (90 - i) * 86400,) * 2)
    b = tmp_path / "fullbin"
    b.mkdir()
    (b / "tar").write_text('#!/bin/sh\necho half > "$2"\necho "tar: Write error" >&2\nexit 1\n')
    (b / "tar").chmod(0o755)
    why = tmp_path / "why"
    x = sh(["bash", "scripts/backup_local.sh"], r,
           {**env, "PATH": f"{b}{os.pathsep}{env['PATH']}", "KAIBOT_BACKUP_WHY_FILE": str(why)})
    out = x.stdout + x.stderr
    assert x.returncode == 1 and "backup FAILED: the archive could not be written" in out and " kept" not in out
    assert why.read_text().split() == ["archive"]
    assert sorted(dest.glob("kaibot-2*")) == olds
    stale = dest / "kaibot-20260105-030000.tar.gz.part"  # a try the Mac cut short
    stale.write_text("half")
    os.utime(stale, (time.time() - 86400,) * 2)
    assert sh(["bash", "scripts/backup_local.sh"], r, env).returncode in (0, 3)
    left = sorted(dest.glob("kaibot-2*"))  # the new one and, however old, the newest two before it
    assert len(left) == 3 and left[:2] == olds[2:] and not stale.exists()
