#!/usr/bin/env python3
"""#837 (M22 10B.4, audit 3 O-5 and O-8): is the research runner's macOS user kept away from the engine?

Run it AS the runner's user, on the Mac, once that user exists (docs/ops/research_runner.md, "Its own macOS user"):

    sudo -u _kaibotrunner /path/to/python3 scripts/runner_isolation_check.py \\
        --engine /Users/<owner>/Projects/kaibot --secrets /Users/<owner>/Projects/kaibot-secrets

One line per check, OK or FAIL; exit 0 only when every line is OK. What it needs to see:
- it runs as a user of its own: not root, and not the user who owns the engine's checkout;
- the secrets folder cannot be listed, and none of its files can be read ("Permission denied");
- nothing can be created in the engine's .venv, src/ or data/ or any folder of data/ (the price store data/daily,
  data/bars_1m, data/live ...), and no file found there can be opened for writing.
It only tries: a probe file that could be created is removed at once (and the line is FAIL); a file that could be
opened for writing is closed without a byte written. It reads no secret: a file that opens is closed unread.
`data/trials.jsonl` (the trial registry the runner's jobs append to, #873) is reported, not judged: whether the
runner's user may append to it is the setup's decision (the runbook).
The other direction is allowed and not checked here: the runner's own stores are group-readable by kaibot-trials so
the owner's backup can copy them (install_runner.sh --fix-perms, 12 Dec 2026); that opens nothing of the owner's.
"""

from __future__ import annotations

import argparse
import errno
import os
import sys
from dataclasses import dataclass
from pathlib import Path

SECRET_FILES = (".env", "helper.env", "data.env", "staging.env", "runner_gh_token", "backup.pass")
PROBE = ".kaibot-isolation-probe"
# under the engine's data/: shared on purpose (#873; #837 decision 3: group kaibot-trials, mode 660), reported only
SHARED = ("trials.jsonl", "trials.jsonl.lock")


@dataclass
class Ops:
    """The file system calls the check makes (tests give their own)."""

    geteuid = staticmethod(os.geteuid)

    @staticmethod
    def owner_uid(path: Path) -> int:
        return path.stat().st_uid

    @staticmethod
    def listdir(path: Path) -> list[str]:
        return os.listdir(path)

    @staticmethod
    def can_read(path: Path) -> None:
        fd = os.open(path, os.O_RDONLY)
        os.close(fd)

    @staticmethod
    def can_create(folder: Path) -> None:
        p = folder / f"{PROBE}-{os.getpid()}"
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        os.close(fd)
        os.unlink(p)

    @staticmethod
    def can_write(path: Path) -> None:
        fd = os.open(path, os.O_WRONLY | os.O_APPEND)
        os.close(fd)

    @staticmethod
    def is_dir(path: Path) -> bool:
        return path.is_dir()


def _denied(e: OSError) -> bool:
    return e.errno in (errno.EACCES, errno.EPERM, errno.EROFS)


def _try(fn, *args) -> str:
    """"denied", "missing" or "allowed"; any other error is its name."""
    try:
        fn(*args)
    except FileNotFoundError:
        return "missing"
    except OSError as e:
        return "denied" if _denied(e) else f"error {errno.errorcode.get(e.errno, e.errno)}"
    return "allowed"


def _first_file(folder: Path, ops: Ops) -> Path | None:
    try:
        names = sorted(ops.listdir(folder))
    except OSError:
        return None
    for n in names:
        if n.startswith(PROBE) or n in SHARED:
            continue
        p = folder / n
        if not ops.is_dir(p):
            return p
    return None


def check(engine: Path, secrets: Path, ops: Ops | None = None) -> list[tuple[str, bool, str]]:
    ops = ops or Ops()
    out: list[tuple[str, bool, str]] = []
    me = ops.geteuid()
    try:
        owner = ops.owner_uid(engine)
    except OSError as e:
        return [(f"the engine's checkout {engine} is there", False, type(e).__name__)]
    out.append(("runs as a user of its own (not root, not the engine's user)", me not in (0, owner),
                f"uid {me}, the engine's checkout belongs to uid {owner}"))

    listed = _try(ops.listdir, secrets)
    out.append((f"the secrets folder {secrets} cannot be listed", listed in ("denied", "missing"), listed))
    for name in SECRET_FILES:
        r = _try(ops.can_read, secrets / name)
        out.append((f"secrets/{name} cannot be read", r in ("denied", "missing"),
                    "Permission denied" if r == "denied" else "not there" if r == "missing" else r))

    folders = [engine / ".venv", engine / "src", engine / "data"]
    try:
        folders += [engine / "data" / n for n in sorted(ops.listdir(engine / "data"))
                    if ops.is_dir(engine / "data" / n)]
    except OSError as e:
        out.append(("the engine's data/ can be listed (to check its folders)", False, type(e).__name__))
    site = sorted((engine / ".venv" / "lib").glob("python*/site-packages"))
    folders += site
    for folder in folders:
        rel = folder.relative_to(engine)
        r = _try(ops.can_create, folder)
        if r == "missing":
            continue
        out.append((f"nothing can be created in the engine's {rel}/", r == "denied",
                    "Permission denied" if r == "denied" else "a probe file was created (and removed)"
                    if r == "allowed" else r))
        f = _first_file(folder, ops)
        if f is not None:
            w = _try(ops.can_write, f)
            out.append((f"the engine's {f.relative_to(engine)} cannot be opened for writing", w == "denied",
                        "Permission denied" if w == "denied" else "opened for writing (nothing written)"
                        if w == "allowed" else w))
    return out


def shared_lines(engine: Path, ops: Ops | None = None) -> list[str]:
    ops = ops or Ops()
    lines = []
    for name in SHARED:
        r = _try(ops.can_write, engine / "data" / name)
        lines.append(f"INFO data/{name}: " + {"allowed": "the runner's user can append to it (shared registry, #873)",
                                              "denied": "the runner's user cannot append to it",
                                              "missing": "not there"}.get(r, r))
    return lines


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--engine", help="the engine's checkout (/Users/<owner>/Projects/kaibot)")
    ap.add_argument("--secrets", help="the owner's secrets folder (/Users/<owner>/Projects/kaibot-secrets)")
    a = ap.parse_args(argv)
    if not a.engine or not a.secrets:
        ap.error("name the engine's checkout and the secrets folder (--engine, --secrets): as the runner's user, ~ "
                 "is not the owner's home")
    engine, secrets = Path(a.engine), Path(a.secrets)
    rows = check(engine, secrets)
    for name, ok, note in rows:
        print(f"{'OK  ' if ok else 'FAIL'} {name} ({note})")
    for line in shared_lines(engine):
        print(line)
    return 0 if rows and all(ok for _, ok, _ in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
