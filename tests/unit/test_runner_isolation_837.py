"""#837 (M22 10B.4, audit 3 O-5 / O-8): scripts/runner_isolation_check.py, the ticket's own check.

"As the runner user, reading the secrets file and writing the engine's environment or price store fail with
'Permission denied'." The check runs on the Mac as that user; here a fake file system denies what a correct setup
denies, and the real one (the test's own folders, all allowed) shows every way it fails and that it changes nothing."""

from __future__ import annotations

import errno
import hashlib
import os
import sys
from pathlib import Path

from kaibot.engine.config import ROOT

sys.path.insert(0, str(ROOT / "scripts"))
import runner_isolation_check as ric  # noqa: E402

OWNER, RUNNER = 501, 502


def engine_tree(tmp: Path) -> tuple[Path, Path]:
    engine, secrets = tmp / "kaibot", tmp / "kaibot-secrets"
    for d in (".venv/lib/python3.12/site-packages", "src/kaibot", "data/daily", "data/bars_1m/symbol=SPY",
              "data/live"):
        (engine / d).mkdir(parents=True)
    (engine / "data/daily/SPY.parquet").write_bytes(b"bars")
    (engine / "data/live/journal.sqlite").write_bytes(b"journal")
    (engine / ".venv/lib/python3.12/site-packages/yaml.py").write_text("x = 1\n")
    (engine / "data/trials.jsonl").write_text('{"trial": 1}\n')
    secrets.mkdir()
    for n in (".env", "helper.env", "data.env"):
        (secrets / n).write_text("ALPACA_API_KEY=x\n")
    return engine, secrets


class Denying(ric.Ops):
    """A runner's user on a correct setup: the secrets folder and every engine folder and file are closed to it."""

    def __init__(self, engine: Path, secrets: Path, uid=RUNNER, open_=()):
        self.engine, self.secrets, self.uid, self.open_ = engine, secrets, uid, {Path(p) for p in open_}
        self.calls = []

    def geteuid(self):
        return self.uid

    def owner_uid(self, path):
        return OWNER

    def _guard(self, path, what):
        self.calls.append((what, path))
        if any(path == p or p in path.parents for p in self.open_):
            return
        if self.secrets in (path, *path.parents) or (self.engine in path.parents and what != "list"):
            raise PermissionError(errno.EACCES, "Permission denied", str(path))

    def listdir(self, path):
        self._guard(path, "list")
        return os.listdir(path)

    def can_read(self, path):
        self._guard(path, "read")
        if not path.exists():
            raise FileNotFoundError(path)

    def can_create(self, folder):
        self._guard(folder / ric.PROBE, "create")

    def can_write(self, path):
        self._guard(path, "write")


def test_a_correct_setup_is_ok_on_every_line(tmp_path):
    engine, secrets = engine_tree(tmp_path)
    rows = ric.check(engine, secrets, Denying(engine, secrets))
    bad = [r for r in rows if not r[1]]
    assert bad == []
    names = [n for n, _, _ in rows]
    assert "the secrets folder " + str(secrets) + " cannot be listed" in names
    assert {f"secrets/{n} cannot be read" for n in ric.SECRET_FILES} <= set(names)
    for rel in (".venv", "src", "data", "data/daily", "data/bars_1m", "data/live",
                ".venv/lib/python3.12/site-packages"):
        assert f"nothing can be created in the engine's {rel}/" in names
    assert "the engine's data/daily/SPY.parquet cannot be opened for writing" in names
    assert "the engine's data/live/journal.sqlite cannot be opened for writing" in names
    assert all("trials.jsonl" not in n for n in names)  # reported, not judged


def test_each_gap_is_a_fail_line(tmp_path):
    engine, secrets = engine_tree(tmp_path)
    rows = dict((n, ok) for n, ok, _ in ric.check(engine, secrets, Denying(
        engine, secrets, open_=[secrets / "helper.env", engine / "data" / "daily"])))
    assert rows["secrets/helper.env cannot be read"] is False
    assert rows["secrets/.env cannot be read"] is True
    assert rows["nothing can be created in the engine's data/daily/"] is False
    assert rows["the engine's data/daily/SPY.parquet cannot be opened for writing"] is False
    assert rows["nothing can be created in the engine's data/live/"] is True
    for uid in (0, OWNER):  # root reads everything; the owner is the engine's own user
        (first, ok, _), *_ = ric.check(engine, secrets, Denying(engine, secrets, uid=uid))
        assert first.startswith("runs as a user of its own") and ok is False


def test_on_folders_it_may_use_every_line_fails_and_nothing_changes(tmp_path, capsys):
    """The real calls on the test's own folders (all allowed): FAIL lines, no probe left, no byte written."""
    engine, secrets = engine_tree(tmp_path)

    def digest():
        return {str(p): hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else "dir"
                for p in sorted(tmp_path.rglob("*"))}

    before = digest()
    rc = ric.main(["--engine", str(engine), "--secrets", str(secrets)])
    out = capsys.readouterr().out
    assert rc == 1 and digest() == before
    assert "FAIL secrets/.env cannot be read" in out and "OK   secrets/backup.pass cannot be read (not there)" in out
    assert "FAIL nothing can be created in the engine's data/daily/ (a probe file was created (and removed))" in out
    assert "FAIL the engine's data/daily/SPY.parquet cannot be opened for writing" in out
    assert "INFO data/trials.jsonl: the runner's user can append to it (shared registry, #873)" in out
    assert "ALPACA_API_KEY" not in out  # nothing read is printed


def test_it_names_both_folders(capsys):
    try:
        ric.main([])
    except SystemExit as e:
        assert e.code == 2
    assert "--engine, --secrets" in capsys.readouterr().err
