"""#837 follow-up (12 Dec 2026): since the research runner is a macOS user of its own, the owner's nightly backup
(backup_local.sh, as the owner) met `cp: .../data/runner/done.json: Permission denied` and stopped.

- backup_local.sh copies what it can read of the runner's checkout and, for what it cannot, prints a WARNING naming
  the paths and the fix (install_runner.sh --fix-perms) and ends with exit 3 (a Healthchecks /log), never aborting;
- install_runner.sh --fix-perms (and --daemon at its end) makes the runner's stores readable, never writable, by the
  group kaibot-trials, and leaves the runner's private files (healthchecks_url, gh/) as they were;
- the `--setup` "Now:" line names the libpq service once (it printed `kaibot-prodkaibot-prod`), and a name set twice
  in the .env is read as its last value.
"""

from __future__ import annotations

import grp
import os
import re
import shutil
import stat
import subprocess
import tarfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
ROOT_USER = os.geteuid() == 0  # root reads every file: the "cannot read" cases need an ordinary user (CI's)


def sh(args, cwd, env):
    e = {k: v for k, v in os.environ.items() if not k.startswith(("KAIBOT_", "HEALTHCHECKS_"))}
    e.update(env)
    return subprocess.run(args, cwd=cwd, env=e, capture_output=True, text=True, timeout=120)


@pytest.fixture
def mac(tmp_path):
    home = tmp_path / "home"
    r = home / "Projects" / "kaibot"
    (r / "scripts").mkdir(parents=True)
    for n in ("backup_local.sh", "install_runner.sh"):
        shutil.copy(SCRIPTS / n, r / "scripts")
    (r / "data" / "reports").mkdir(parents=True)
    (r / "data" / "reports" / "r.md").write_text("engine report")
    (r / "data" / "trials.jsonl").write_text('{"id": "a"}\n')
    rd = home / "Projects" / "kaibot-runner" / "data"
    (rd / "runner" / "gh").mkdir(parents=True)
    (rd / "runner" / "done.json").write_text('{"job-1": {"ok": true}}')
    (rd / "runner" / "runner.log").write_text("tick\n")
    (rd / "runner" / "healthchecks_url").write_text("https://hc-ping.com/secret\n")
    (rd / "runner" / "gh" / "hosts.yml").write_text("oauth_token: secret\n")
    (rd / "reports" / "gate" / "private").mkdir(parents=True)
    (rd / "reports" / "gate" / "after812.md").write_text("runner report")
    (rd / "reports" / "gate" / "private" / "x.md").write_text("in a folder the owner cannot list")
    (rd / "alarm").mkdir()
    (rd / "alarm" / "top10.csv").write_text("month,rank\n")
    (rd / "trials.jsonl").write_text('{"id": "a"}\n{"id": "c"}\n')
    for f in (rd / "runner" / "done.json", rd / "runner" / "healthchecks_url", rd / "runner" / "gh" / "hosts.yml",
              rd / "reports" / "gate" / "after812.md"):
        f.chmod(0o600)  # as the runner writes them (done.json through mkstemp)
    (home / "Projects" / "kaibot-secrets").mkdir()
    env = {"HOME": str(home), "KAIBOT_LOG_DIR": str(tmp_path / "svc"), "KAIBOT_BACKUP_DB": "0"}
    yield r, env, home, rd
    for p in rd.rglob("*"):  # let pytest clean up what a test made unreadable
        if p.is_dir() and not p.is_symlink():
            p.chmod(0o755)


def archive_names(home: Path) -> list[str]:
    (arch,) = (home / "Projects" / "kaibot-backups").glob("kaibot-*.tar.gz")
    with tarfile.open(arch) as t:
        return t.getnames()


# ---------------------------------------------------------------- backup_local.sh: copy what it can, warn the rest


@pytest.mark.skipif(ROOT_USER, reason="root reads every file; CI runs this as an ordinary user")
def test_an_unreadable_runner_file_is_a_warning_with_the_fix_not_an_abort(mac, tmp_path):
    r, env, home, rd = mac
    (rd / "runner" / "done.json").chmod(0o000)  # as the owner sees the runner's 600 file
    (rd / "reports" / "gate" / "private").chmod(0o000)
    passfile = home / "Projects" / "kaibot-secrets" / "backup.pass"
    passfile.write_text("pass\n")
    offbox = tmp_path / "offbox"
    x = sh(["bash", "scripts/backup_local.sh"], r, {**env, "KAIBOT_BACKUP_OFFBOX_DIR": str(offbox),
                                                      "KAIBOT_BACKUP_KEEP_DAYS": "30"})
    out = x.stdout + x.stderr
    assert x.returncode == 3, out  # a Healthchecks /log, not /fail
    assert "Permission denied" not in x.stderr.replace("find:", ""), out  # no cp error, no abort
    warn = next(ln for ln in x.stdout.splitlines() if "of the runner's checkout" in ln)
    assert warn.startswith("backup: WARNING 2 path(s)"), warn
    assert "data/runner/done.json" in warn and "data/reports/gate/private/" in warn
    assert "sudo ./scripts/install_runner.sh --fix-perms --user " in warn
    names = archive_names(home)
    for want in ("kaibot/runner/data/reports/gate/after812.md", "kaibot/runner/data/alarm/top10.csv",
                 "kaibot/runner/data/trials.jsonl", "kaibot/data/reports/r.md", "kaibot/data/trials.jsonl"):
        assert want in names, want
    assert "kaibot/runner/data/runner/done.json" not in names
    assert len(list(offbox.glob("kaibot-*.tar.gz.enc"))) == 1  # the off-box copy is still written


@pytest.mark.skipif(ROOT_USER, reason="root reads every file; CI runs this as an ordinary user")
def test_an_unenterable_runner_state_folder_is_named(mac):
    r, env, home, rd = mac
    (rd / "runner").chmod(0o600)
    x = sh(["bash", "scripts/backup_local.sh"], r, env)
    assert x.returncode == 3, x.stdout + x.stderr
    assert re.search(r"WARNING 1 path\(s\) of the runner's checkout .* data/runner/ ", x.stdout), x.stdout


def test_a_readable_runner_checkout_gives_no_runner_warning(mac, tmp_path):
    r, env, home, rd = mac
    for f in rd.rglob("*"):
        f.chmod(0o755 if f.is_dir() else 0o644)
    (home / "Projects" / "kaibot-secrets" / "backup.pass").write_text("pass\n")
    x = sh(["bash", "scripts/backup_local.sh"], r, {**env, "KAIBOT_BACKUP_OFFBOX_DIR": str(tmp_path / "offbox"),
                                                              "KAIBOT_BACKUP_KEEP_DAYS": "1"})
    assert x.returncode == 0, x.stdout + x.stderr
    assert "runner's checkout" not in x.stdout
    names = archive_names(home)
    assert "kaibot/runner/data/runner/done.json" in names
    assert not any(s in n for n in names for s in ("healthchecks_url", "hosts.yml"))


# ---------------------------------------------------------------- the "Now:" line and a name set twice


def test_the_now_line_names_the_service_once_and_a_doubled_name_is_its_last_value(mac):
    r, env, home, _ = mac
    env_file = home / "Projects" / "kaibot-secrets" / ".env"
    env_file.write_text("KAIBOT_MIGRATIONS_PGSERVICE=old-svc\nX=1\nexport KAIBOT_MIGRATIONS_PGSERVICE=kaibot-prod\n")
    x = sh(["bash", "scripts/backup_local.sh", "--setup"], r, env)
    assert x.returncode == 0, x.stderr
    assert "database dump through libpq service kaibot-prod;" in x.stdout, x.stdout
    assert "kaibot-prodkaibot-prod" not in x.stdout and "old-svc" not in x.stdout
    env_file.write_text("X=1\n")
    x = sh(["bash", "scripts/backup_local.sh", "--setup"], r, env)
    assert "database dump not set up;" in x.stdout, x.stdout


# ---------------------------------------------------------------- install_runner.sh --fix-perms


def _mode(p: Path) -> int:
    return stat.S_IMODE(p.lstat().st_mode)


def test_fix_perms_makes_the_runners_stores_group_readable_and_nothing_else(mac):
    r, env, home, rd = mac
    me, group = subprocess.run(["id", "-un"], capture_output=True, text=True).stdout.strip(), \
        grp.getgrgid(os.getegid()).gr_name
    x = sh(["bash", "scripts/install_runner.sh", "--fix-perms", "--user", me], r,
           {**env, "KAIBOT_RUNNER_CHECKOUT": str(rd.parent), "KAIBOT_RUNNER_HOME": str(home),
            "KAIBOT_ENGINE_CHECKOUT": str(r), "KAIBOT_RUNNER_GROUP": group})
    assert x.returncode == 0, x.stdout + x.stderr
    assert f"readable by the group {group}" in x.stdout
    for f in (rd / "runner" / "done.json", rd / "runner" / "runner.log", rd / "reports" / "gate" / "after812.md",
              rd / "reports" / "gate" / "private" / "x.md", rd / "alarm" / "top10.csv", rd / "trials.jsonl"):
        assert _mode(f) & stat.S_IRGRP, f
        assert not _mode(f) & stat.S_IWGRP or f.name == "trials.jsonl", f  # never made writable
    for dd in (rd / "reports", rd / "reports" / "gate" / "private", rd / "runner"):
        assert _mode(dd) & stat.S_IXGRP, dd
    # the runner's private files and its gh config stay its own
    assert _mode(rd / "runner" / "healthchecks_url") == 0o600
    assert _mode(rd / "runner" / "gh" / "hosts.yml") == 0o600


def test_fix_perms_refuses_a_checkout_of_another_user(mac):
    r, env, home, rd = mac
    x = sh(["bash", "scripts/install_runner.sh", "--fix-perms", "--user", "nobody-else-837"], r,
           {**env, "KAIBOT_RUNNER_CHECKOUT": str(rd.parent), "KAIBOT_RUNNER_HOME": str(home),
            "KAIBOT_ENGINE_CHECKOUT": str(r)})
    assert x.returncode != 0 and "nothing changed" in x.stderr, x.stdout + x.stderr
    assert _mode(rd / "runner" / "done.json") == 0o600


def test_fix_perms_needs_a_user():
    x = subprocess.run(["bash", str(SCRIPTS / "install_runner.sh"), "--fix-perms"], capture_output=True, text=True)
    assert x.returncode == 2 and "--user NAME" in x.stderr


def test_the_daemon_install_ends_with_the_store_permissions_and_its_acl_never_grants_writing():
    src = (SCRIPTS / "install_runner.sh").read_text()
    body = src[src.index("daemon_install() {"):]
    assert "runner_perms ||" in body[:body.index("\n}\n")]
    acl = re.findall(r'acl_set "group:\$GROUP allow ([^"]+)"', src)
    assert acl and all(not re.search(r"write|append|delete|chown|writesecurity|add_", a) for a in acl), acl
    assert any("file_inherit" in a for a in acl) and any("directory_inherit" in a for a in acl)
    # data/runner: the files right in it only, never its folders (gh/)
    assert any("file_inherit,limit_inherit" in a and "directory_inherit" not in a for a in acl)


# ---------------------------------------------------------------- O-12 (#1271): the third day in a row fails
@pytest.mark.skipif(ROOT_USER, reason="root enters every folder; CI runs this as an ordinary user")
def test_unreadable_runner_paths_fail_on_the_third_day_in_a_row_and_a_clean_run_resets(mac):
    """A warning every night for ever is no warning: day 1 and 2 warn (exit 3), day 3 fails (exit 1)."""
    r, env, home, rd = mac
    days = home / "Projects" / "kaibot-backups" / ".runner-unreadable-days"
    (rd / "runner").chmod(0o600)  # unenterable: the warning of test_an_unenterable_runner_state_folder_is_named
    x = sh(["bash", "scripts/backup_local.sh"], r, env)
    assert x.returncode == 3, x.stdout + x.stderr
    assert len(days.read_text().split()) == 1
    x = sh(["bash", "scripts/backup_local.sh"], r, env)  # the same day again: still one day
    assert x.returncode == 3 and len(days.read_text().split()) == 1, x.stdout + x.stderr
    days.write_text("2026-12-01\n2026-12-02\n")  # two earlier nights with the same warning
    x = sh(["bash", "scripts/backup_local.sh"], r, env)
    assert x.returncode == 1, x.stdout + x.stderr
    assert "unreadable paths on 3 days in a row (since 2026-12-01)" in x.stderr
    assert list((home / "Projects" / "kaibot-backups").glob("kaibot-*.tar.gz"))  # the archive is still written
    (rd / "runner").chmod(0o755)
    for f in rd.rglob("*"):
        f.chmod(0o755 if f.is_dir() else 0o644)
    (home / "Projects" / "kaibot-secrets" / "backup.pass").write_text("pass\n")
    x = sh(["bash", "scripts/backup_local.sh"], r, {**env, "KAIBOT_BACKUP_OFFBOX_DIR": str(home / "offbox")})
    assert x.returncode == 0, x.stdout + x.stderr
    assert not days.exists()


@pytest.mark.parametrize("unread", [True, False])
def test_a_days_file_that_cannot_be_changed_is_a_note_and_the_backup_goes_on(mac, tmp_path, unread):
    """A folder of that name stands for a file this user cannot write or delete (also as root)."""
    r, env, home, rd = mac
    days = home / "Projects" / "kaibot-backups" / ".runner-unreadable-days"
    days.mkdir(parents=True)
    b = tmp_path / "bin"
    b.mkdir()
    real = shutil.which("cp")
    (b / "cp").write_text(f'#!/bin/sh\ncase "$*" in *after812*) exit {int(unread)} ;; esac\nexec {real} "$@"\n')
    (b / "cp").chmod(0o755)
    if not ROOT_USER:
        for f in rd.rglob("*"):
            f.chmod(0o755 if f.is_dir() else 0o644)
    x = sh(["bash", "scripts/backup_local.sh"], r, {**env, "PATH": f"{b}{os.pathsep}{os.environ['PATH']}"})
    assert x.returncode == 3 and "backup: note: cannot" in x.stdout and str(days) in x.stdout, x.stdout + x.stderr
    assert ("path(s) of the runner's checkout" in x.stdout) == unread and "integer" not in x.stderr
    assert archive_names(home)


@pytest.mark.skipif(ROOT_USER, reason="root writes every file; CI runs this as an ordinary user")
def test_the_third_day_still_fails_when_it_cannot_be_written_down(mac):
    r, env, home, rd = mac
    days = home / "Projects" / "kaibot-backups" / ".runner-unreadable-days"
    days.parent.mkdir(parents=True)
    days.write_text("2026-12-01\n2026-12-02\n")
    days.chmod(0o444)
    (rd / "runner").chmod(0o600)
    x = sh(["bash", "scripts/backup_local.sh"], r, env)
    assert x.returncode == 1 and "unreadable paths on 3 days in a row" in x.stderr, x.stdout + x.stderr
