#!/usr/bin/env python3
"""#1104 (#837 decision 2): a read-only copy of the engine journal for the research runner's own macOS user.

    python3 scripts/share_journal.py            the owner's daily job (scripts/service_run.sh), after the backup
    python3 scripts/share_journal.py --check    say whether a copy is there and how old it is (changes nothing)

The weekly Gate C job (scripts/tracking_report.py) reads the paper record from the engine journal, never from
Supabase. Under the runner's own user (`install_runner.sh --daemon`) it opens data/live/journal.sqlite read only;
when that user cannot (the install prints `journal read as <user>: WARNING`: data/live is the engine's, and the
runner never gets write access to it), it reads this copy instead:

    <engine checkout>/data/journal_share/journal.sqlite    folder 750, file 640, group kaibot-trials

Only the owner's user writes it (the folder and the file are not writable by the group), and only the owner and the
runner's user (the group kaibot-trials of #837 decision 3) can read it. Without that group (no runner of its own yet)
nothing is written: nobody else needs the copy. It is made with SQLite's backup API from a read-only open of the
journal, written next to the old copy and moved over it, so a reader sees the old copy or the new one, never half.
It holds what the journal holds (the engine's own rows: no key, no password, no token). Never fails the daily job:
it prints one line and exits 0 (a WARNING line when the copy could not be written).
"""

from __future__ import annotations

import argparse
import grp
import os
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GROUP = "kaibot-trials"
SHARE = Path("journal_share") / "journal.sqlite"


def group_id(name: str = GROUP) -> int | None:
    try:
        return grp.getgrnam(name).gr_gid
    except KeyError:
        return None


def share(data: Path, gid: int | None) -> str:
    """Write <data>/journal_share/journal.sqlite from <data>/live/journal.sqlite; one line saying what was done."""
    return share_from(data / "live" / "journal.sqlite", data, gid)


def share_from(src_path: Path, data: Path, gid: int | None) -> str:
    out = data / SHARE
    if gid is None:
        return f"journal copy: not written (no group {GROUP}: the runner has no user of its own yet)"
    if not src_path.is_file():
        return f"journal copy: WARNING not written: no {src_path}"
    folder = out.parent
    folder.mkdir(mode=0o750, exist_ok=True)
    os.chown(folder, -1, gid)
    os.chmod(folder, 0o750)
    tmp = folder / f".journal.sqlite.{os.getpid()}"
    try:
        src = sqlite3.connect(f"file:{src_path}?mode=ro", uri=True)
        try:
            dst = sqlite3.connect(tmp)
            try:
                src.backup(dst)
                dst.execute("pragma journal_mode=delete")  # one file: the reader needs no -wal or -shm
            finally:
                dst.close()
        finally:
            src.close()
        os.chown(tmp, -1, gid)
        os.chmod(tmp, 0o640)
        os.replace(tmp, out)
    except (sqlite3.Error, OSError) as e:
        tmp.unlink(missing_ok=True)
        return f"journal copy: WARNING not written: {type(e).__name__}: {str(e)[:120]}"
    return f"journal copy: {out} written (group {GROUP}, mode 640)"


def check(data: Path, now: float | None = None) -> str:
    out = data / SHARE
    if not out.is_file():
        return f"journal copy: none at {out}"
    age_h = ((time.time() if now is None else now) - out.stat().st_mtime) / 3600
    return f"journal copy: {out}, {age_h:.0f} h old, mode {oct(out.stat().st_mode & 0o777)}"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", default=str(ROOT / "data"), help="the engine checkout's data/ (default: this one's)")
    ap.add_argument("--check", action="store_true", help="only say whether a copy is there")
    a = ap.parse_args(argv)
    data = Path(a.data)
    print(check(data) if a.check else share(data, group_id()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
