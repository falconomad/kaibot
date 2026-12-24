# ruff: noqa: F811
"""The owner's restore drill of 23 Dec 2026 failed twice (docs/ops/backup_restore.md, "The backup key").

A. "runner: trials.jsonl ... is not the start of ~/Projects/kaibot-runner/data/trials.jsonl (893 rows)": since #837 the
   runner lives in the home of its own user. backup_local.sh asks its daemon's plist where; the drill did not, and
   compared the archive with the copy left behind in the owner's home. That copy holds rows no backup had: it is kept
   now (runner-old/).
B. Nobody had the private key: backup_new_key.sh makes one that is proven saved before it is used, and the drill takes
   it from a hidden prompt (--ask-key), so that it is never in a file.

No Mac here: plutil, pbcopy and (when the binaries are missing) age are stand-ins; the terminal is a real pty."""

from __future__ import annotations

import fcntl
import os
import pty
import re
import select
import shutil
import signal
import subprocess
import sys
import tarfile
import termios
import time
from pathlib import Path

import pytest
from test_backup_restore import SCRIPTS, age_key, backup, drill, mac, names, sh  # noqa: F401 (mac: a fixture)

PLUTIL = """#!/bin/bash
sed -n "s/^$2 = //p" "${@: -1}"
"""
OLD_ROWS = '{"id": "a", "n_trials": 3}\n{"id": "lost-1"}\n{"id": "lost-2"}\n{"id": "lost-3"}\n'


@pytest.fixture
def moved(mac, tmp_path):
    """The Mac since #837: the runner in its own user's home (its registry a link to the engine's), an old copy with a
    registry of its own in the owner's home, and the daemon's plist that says where the runner is."""
    r, env, home = mac
    old = home / "Projects" / "kaibot-runner"
    new = tmp_path / "runner-home" / "Projects" / "kaibot-runner"
    shutil.copytree(old, new, symlinks=True)
    (new / "data" / "trials.jsonl").unlink()
    (new / "data" / "trials.jsonl").symlink_to(r / "data" / "trials.jsonl")
    (old / "data" / "trials.jsonl").write_text(OLD_ROWS)
    plist = tmp_path / "daemon.plist"
    plist.write_text(f"WorkingDirectory = {new}\n")
    bin_ = Path(env["PATH"].split(os.pathsep)[0])
    (bin_ / "plutil").write_text(PLUTIL)
    (bin_ / "plutil").chmod(0o755)
    (r / "scripts" / "restore_drill.py").symlink_to(SCRIPTS / "restore_drill.py")
    (r / ".venv" / "bin").mkdir(parents=True)
    (r / ".venv" / "bin" / "python").write_text(f'#!/bin/bash\nexec "{sys.executable}" "$@"\n')
    (r / ".venv" / "bin" / "python").chmod(0o755)
    return r, {**env, "KAIBOT_RUNNER_DAEMON_PLIST": str(plist)}, home, old, new


def archive(home: Path) -> Path:
    (a,) = (home / "Projects" / "kaibot-backups").glob("kaibot-*.tar.gz")
    return a


# ---------------------------------------------------------------- A: which registry


def test_the_drill_compares_with_the_runner_the_backup_read(moved):
    r, env, home, old, new = moved
    backup(r, env)
    y = sh(["bash", "scripts/restore_drill.sh", "--no-code"], r, env)
    assert y.returncode == 0, y.stdout + y.stderr
    assert re.search(rf"ok    runner: trials.jsonl: 2 rows, .*the same as {new}/data/trials.jsonl", y.stdout), y.stdout


def test_the_registry_left_in_the_owners_home_is_in_the_backup(moved):
    r, env, home, old, new = moved
    x = backup(r, env)
    assert "(4 rows) is not the live one: kept as runner-old/" in x.stdout
    with tarfile.open(archive(home)) as t:
        assert t.extractfile("kaibot/runner-old/data/trials.jsonl").read().decode() == OLD_ROWS
        assert t.extractfile("kaibot/runner/data/trials.jsonl").read().decode().count("\n") == 2  # the live one
    y = sh(["bash", "scripts/restore_drill.sh", "--no-code"], r, env)
    assert "ok    runner's old registry: 4 rows kept" in y.stdout, y.stdout


def test_an_archive_without_the_old_registrys_trials_fails(moved):
    """An archive as the release of 22 Dec writes it: the old file is its rows' only copy; the drill says so."""
    r, env, home, old, new = moved
    (old / "data" / "trials.jsonl").rename(old / "aside")
    backup(r, env)
    (old / "aside").rename(old / "data" / "trials.jsonl")
    y = sh(["bash", "scripts/restore_drill.sh", "--no-code"], r, env)
    assert y.returncode == 1 and "FAIL  runner's old registry: 3 trials of" in y.stdout, y.stdout


@pytest.mark.parametrize("how", ["a link", "the same file content", "gone"])
def test_an_old_registry_with_nothing_of_its_own_is_not_packed(moved, how):
    r, env, home, old, new = moved
    f = old / "data" / "trials.jsonl"
    f.unlink()
    if how == "a link":
        f.symlink_to(r / "data" / "trials.jsonl")
    elif how == "the same file content":
        shutil.copy(r / "data" / "trials.jsonl", f)
    backup(r, env)
    assert not [n for n in names(archive(home)) if "runner-old" in n]
    y = sh(["bash", "scripts/restore_drill.sh", "--no-code"], r, env)
    assert y.returncode == 0 and "old registry" not in y.stdout, y.stdout


def test_another_copy_of_the_repository_backs_up_and_drills_the_engines_checkout(moved, tmp_path):
    """The engine's checkout is pinned to its release: a newer main elsewhere works for it, and writes nothing in it."""
    r, env, home, old, new = moved
    tools = tmp_path / "tools"
    (tools / "scripts").mkdir(parents=True)
    for n in ("backup_local.sh", "restore_drill.sh"):
        shutil.copy(SCRIPTS / n, tools / "scripts")
    (tools / "scripts" / "restore_drill.py").symlink_to(SCRIPTS / "restore_drill.py")
    before = sorted(p for p in r.rglob("*"))
    x = sh(["bash", "scripts/backup_local.sh"], tools, {**env, "KAIBOT_ENGINE_CHECKOUT": str(r)})
    assert x.returncode in (0, 3), x.stdout + x.stderr
    assert "kaibot/data/live/journal.sqlite" in names(archive(home))
    y = sh(["bash", "scripts/restore_drill.sh", "--no-code"], tools, env)  # finds ~/Projects/kaibot by itself
    assert y.returncode == 0, y.stdout + y.stderr
    assert f"the same as {r}/data/trials.jsonl" in y.stdout
    assert sorted(p for p in r.rglob("*")) == before


@pytest.fixture
def clone(moved, tmp_path):
    tools = tmp_path / "tools"
    (tools / "scripts").mkdir(parents=True)
    for n in ("backup_local.sh", "restore_drill.sh"):
        shutil.copy(SCRIPTS / n, tools / "scripts")
    (tools / "scripts" / "restore_drill.py").symlink_to(SCRIPTS / "restore_drill.py")
    return tools


@pytest.mark.parametrize("place", ["Projects/kaibot", "Library/Kaibo/engine"])
def test_a_backup_from_a_clone_that_does_not_name_the_engine_is_refused_with_the_command(moved, clone, place):
    r, env, home, old, new = moved
    if place != "Projects/kaibot":
        (home / "Library/Kaibo").mkdir(parents=True)
        r.rename(home / place)
    (clone / "data" / "live").mkdir(parents=True)  # a data folder alone does not make it the engine's
    x = sh(["bash", "scripts/backup_local.sh"], clone, env)
    assert x.returncode == 1 and "REFUSED" in x.stderr, x.stdout + x.stderr
    assert not (home / "Projects" / "kaibot-backups").exists()
    command = x.stderr.splitlines()[-1]
    assert command == f"KAIBOT_ENGINE_CHECKOUT=~/{place} ./scripts/backup_local.sh"
    x = sh(["bash", "-c", command.replace("./scripts", "bash ./scripts")], clone, env)
    assert x.returncode == 3 and "kaibot/data/live/journal.sqlite" in names(archive(home)), x.stdout + x.stderr


def test_an_offbox_drill_looks_where_the_backup_wrote_when_no_folder_is_named(moved):
    r, env, home, old, new = moved
    x = sh(["bash", "scripts/restore_drill.sh", "--no-code", "--offbox"], r, env)
    assert x.returncode == 2 and "no iCloud Drive" in x.stderr
    (home / "Library/Mobile Documents/com~apple~CloudDocs").mkdir(parents=True)
    (home / "Projects/kaibot-secrets/backup.pass").write_text("a passphrase\n")
    x = sh(["bash", "scripts/backup_local.sh"], r, env, check=True)
    assert "iCloud Drive (the default)" in x.stdout
    y = sh(["bash", "scripts/restore_drill.sh", "--no-code", "--offbox"], r, env)
    assert y.returncode == 0 and "ok    decrypted .enc copy" in y.stdout, y.stdout + y.stderr


def test_the_old_registry_is_found_after_the_move_to_one_folder_too(moved):
    r, env, home, old, new = moved
    backup(r, env)
    archive(home).unlink()
    (home / "Library/Kaibo").mkdir(parents=True)
    old.rename(home / "Library/Kaibo/runner")
    x = backup(r, env)
    assert "kept as runner-old/data/trials.jsonl" in x.stdout and "GONE" not in x.stdout
    assert "kaibot/runner-old/data/trials.jsonl" in names(archive(home))
    y = sh(["bash", "scripts/restore_drill.sh", "--no-code"], r, env)
    assert y.returncode == 0 and "ok    runner's old registry: 4 rows kept" in y.stdout, y.stdout
    # and an archive without it fails while the file is there
    f = home / "Library/Kaibo/runner/data/trials.jsonl"
    f.rename(f.with_name("aside"))
    archive(home).unlink()
    backup(r, env)
    f.with_name("aside").rename(f)
    y = sh(["bash", "scripts/restore_drill.sh", "--no-code"], r, env)
    assert y.returncode == 1 and "FAIL  runner's old registry: 3 trials of" in y.stdout, y.stdout


def test_two_old_registries_are_both_kept(moved):
    r, env, home, old, new = moved
    (home / "Library/Kaibo/runner/data").mkdir(parents=True)
    (home / "Library/Kaibo/runner/data/trials.jsonl").write_text('{"id": "another"}\n')
    backup(r, env)
    assert {f"kaibot/runner-old/data/{n}" for n in ("trials.jsonl", "trials-2.jsonl")} <= set(names(archive(home)))
    y = sh(["bash", "scripts/restore_drill.sh", "--no-code"], r, env)
    assert y.returncode == 0 and "4 rows kept" in y.stdout and "1 rows kept" in y.stdout, y.stdout


def test_an_old_registry_that_was_kept_and_is_gone_is_said_every_night(moved):
    r, env, home, old, new = moved
    env = {**env, "KAIBOT_BACKUP_KEEP_DAYS": "1"}  # the drill below reads the local archive
    (home / "Library/Mobile Documents/com~apple~CloudDocs").mkdir(parents=True)
    (home / "Projects/kaibot-secrets/backup.pass").write_text("a passphrase\n")
    assert sh(["bash", "scripts/backup_local.sh"], r, env).returncode == 0
    archive(home).unlink()
    (old / "data" / "trials.jsonl").unlink()
    for _ in range(2):
        for a in (home / "Projects" / "kaibot-backups").glob("*.tar.gz"):
            a.unlink()
        x = sh(["bash", "scripts/backup_local.sh"], r, env)
        assert x.returncode == 3 and "WARNING the runner's old registry is GONE" in x.stdout, x.stdout + x.stderr
        assert f"{old}/data/trials.jsonl (4 rows)" in x.stdout and "off-box copy: " in x.stdout
    y = sh(["bash", "scripts/restore_drill.sh", "--no-code"], r, env)
    assert y.returncode == 1 and "FAIL  runner's old registry: earlier archives had it" in y.stdout, y.stdout
    (home / "Projects/kaibot-backups/.runner-old-kept").unlink()  # merged on purpose
    assert sh(["bash", "scripts/backup_local.sh"], r, env).returncode == 0


@pytest.mark.parametrize("page", ["backup_restore.md", "owner_steps_dec.md"])
def test_no_command_to_copy_has_a_comment(page):
    """zsh, the Mac's shell, takes `# ...` typed at its prompt as arguments."""
    text = (SCRIPTS.parent / "docs" / "ops" / page).read_text()
    blocks = re.findall(r"^ *```bash\n(.*?)^ *```", text, re.S | re.M)
    assert len(blocks) > 5
    assert [ln for b in blocks for ln in b.splitlines() if re.search(r"(^|\s)#", ln)] == []


# ---------------------------------------------------------------- B: a terminal, as the owner has one


class Term:
    """A program on a pty: what it prints, and what is typed or pasted into it."""

    def __init__(self, args, cwd, env):
        e = {k: v for k, v in os.environ.items() if not k.startswith(("KAIBOT_", "HEALTHCHECKS_"))}
        self.master, slave = pty.openpty()
        self.slave = slave
        self.p = subprocess.Popen(args, cwd=cwd, env={**e, **env}, stdin=slave, stdout=slave, stderr=slave,
                                  start_new_session=True,
                                  preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0))
        self.out, self.seen = "", 0

    def expect(self, text: str, timeout: float = 60) -> None:
        end = time.time() + timeout
        while text not in self.out[self.seen:]:
            assert time.time() < end, f"no {text!r} in: {self.out}"
            self._read(0.2)
        self.seen = self.out.index(text, self.seen) + len(text)

    def _read(self, wait: float) -> bool:
        if select.select([self.master], [], [], wait)[0]:
            self.out += os.read(self.master, 65536).decode(errors="replace")
            return True
        return False

    def hidden(self) -> bool:
        return not termios.tcgetattr(self.slave)[3] & termios.ECHO

    def send(self, text: str) -> None:
        end = time.time() + 20
        while not self.hidden():  # every prompt of the script is an unseen one
            assert time.time() < end, "the terminal shows what is typed: " + self.out
            time.sleep(0.02)
        os.write(self.master, text.encode())

    def ctrl_c(self) -> None:
        """Until it ends: bash lets one pass that comes just as a program it waited for ends well."""
        end = time.time() + 20
        while self.p.poll() is None:
            assert time.time() < end, "Ctrl-C does nothing: " + self.out
            self.send("\x03")
            time.sleep(1.5)

    def end(self) -> int:
        rc = self.p.wait(60)
        while self._read(0.2):
            pass
        return rc


# stand-ins with the real behaviour that counts: a key opens only what was encrypted to its own public key
AGE = r"""#!/bin/bash
set -e
pub() { printf 'age1%s\n' "$(tr -d '[:space:]' | sha256sum | cut -c1-58)"; }
if [ "$1" = -d ]; then
  [ "$3" = - ] && [ "$5" = - ]
  [ "$(pub)" = "$(head -n 1 "$6")" ] || { echo "age: error: no identity matched any of the recipients" >&2; exit 1; }
  tail -n +2 "$6"
else { cat "$2"; cat "${5:--}"; } > "$4"; fi
"""
KEYGEN = r"""#!/bin/bash
if [ "$1" = -y ]; then printf 'age1%s\n' "$(tr -d '[:space:]' | sha256sum | cut -c1-58)"
else echo "# created: now"; echo "# public key: age1x"
  echo "AGE-SECRET-KEY-1$(head -c 200 /dev/urandom | sha256sum | cut -c1-58 | tr a-f A-F)"; fi
"""
KEY = re.compile(r"AGE-SECRET-KEY-1[0-9A-Z]{20,}")


@pytest.fixture(params=["stand-in", "real age"])
def desk(request, tmp_path):
    """The owner's home with an old public key, a clipboard, and age."""
    if request.param == "real age" and not (shutil.which("age") and shutil.which("age-keygen")):
        pytest.skip("age is not installed here: the stand-in case runs")
    home, bin_, tmp = tmp_path / "home", tmp_path / "bin", tmp_path / "tmp"
    sec = home / "Projects" / "kaibot-secrets"
    for d in (sec, bin_, tmp):
        d.mkdir(parents=True)
    (sec / "backup_age_recipients.txt").write_text("age1theoldpublickey\n")
    clip = tmp_path / "clipboard"
    clip.write_text("")
    (bin_ / "pbcopy").write_text(f'#!/bin/bash\ncat > "{clip}.n"; mv "{clip}.n" "{clip}"\n')
    (bin_ / "pbpaste").write_text(f'#!/bin/bash\ncat "{clip}"\n')
    if request.param == "stand-in":
        (bin_ / "age").write_text(AGE)
        (bin_ / "age-keygen").write_text(KEYGEN)
    for f in bin_.iterdir():
        f.chmod(0o755)
    env = {"HOME": str(home), "TMPDIR": str(tmp), "PATH": f"{bin_}{os.pathsep}{os.environ['PATH']}"}
    return env, home, sec / "backup_age_recipients.txt", clip, tmp


def new_key(env, home, *bash):
    return Term(["bash", *bash, str(SCRIPTS / "backup_new_key.sh")], home, env)


def assert_no_key_anywhere(key: str, t: Term, clip: Path, *folders: Path) -> None:
    assert key not in t.out and not KEY.search(t.out)
    assert clip.read_text() == ""
    for folder in folders:
        for p in folder.rglob("*"):
            if p.is_file():
                assert key.encode() not in p.read_bytes(), p


def test_a_new_key_is_used_only_after_it_came_back_from_where_it_was_saved(desk):
    env, home, rcpt, clip, tmp = desk
    t = new_key(env, home)
    t.expect("press Return.")
    key = clip.read_text()
    assert KEY.fullmatch(key)
    assert rcpt.read_text() == "age1theoldpublickey\n"
    on_disk = [p for f in (home, tmp) for p in f.rglob("*") if p.is_file() and key.encode() in p.read_bytes()]
    assert on_disk == []  # not even while it waits
    ps = subprocess.run(["ps", "axeww", "-o", "command"], capture_output=True, text=True).stdout
    assert key not in ps  # neither an argument nor an environment variable
    t.send("\n")
    t.expect("Step 2 of 2")
    assert clip.read_text() == ""  # so the key has to come from the Passwords app
    t.send("something else\n")
    t.expect("That is not the key.")
    clip.write_text(key)  # copied in Passwords
    t.send(f"  {key} \n")
    t.expect("Done. The saved key works")
    assert t.end() == 0, t.out
    assert_no_key_anywhere(key, t, clip, home, tmp)
    assert rcpt.read_text().startswith("age1") and "oldpublic" not in rcpt.read_text()
    (old,) = rcpt.parent.glob("backup_age_recipients.txt.until-*")
    assert old.read_text() == "age1theoldpublickey\n"
    assert sorted(p.name for p in rcpt.parent.iterdir()) == sorted([rcpt.name, old.name]) and not list(tmp.iterdir())
    assert not t.hidden()  # the terminal shows typing again


@pytest.mark.parametrize("how", ["three wrong answers", "ctrl-c while saving", "ctrl-c at the proof"])
def test_a_key_that_did_not_come_back_changes_nothing(desk, how):
    env, home, rcpt, clip, tmp = desk
    t = new_key(env, home)
    t.expect("press Return.")
    key = clip.read_text()
    if how == "ctrl-c while saving":
        t.ctrl_c()
    else:
        t.send("\n")
        t.expect("Step 2 of 2")
        for _ in range(3 if how == "three wrong answers" else 0):
            t.send(key[:-1] + "\n")  # a cut-off copy
            time.sleep(0.3)
        if how == "ctrl-c at the proof":
            clip.write_text(key)
            t.ctrl_c()
    assert t.end() != 0
    assert_no_key_anywhere(key, t, clip, home, tmp)
    assert [p.name for p in rcpt.parent.iterdir()] == [rcpt.name] and rcpt.read_text() == "age1theoldpublickey\n"
    assert not list(tmp.iterdir()) and not t.hidden()


@pytest.mark.parametrize("how", ["pbcopy fails", "pbcopy does nothing"])
def test_a_clipboard_that_cannot_be_emptied_stops_it_before_the_proof(desk, how):
    """The key was never saved, and it could be pasted back from the clipboard that was said to be empty."""
    env, home, rcpt, clip, tmp = desk
    pbcopy = Path(env["PATH"].split(os.pathsep)[0]) / "pbcopy"
    t = new_key(env, home)
    t.expect("press Return.")
    key = clip.read_text()
    pbcopy.write_text(f"#!/bin/bash\ncat >/dev/null\nexit {int(how == 'pbcopy fails')}\n")
    t.send("\n")
    os.write(t.master, (key + "\n").encode())  # what the owner would paste at step 2
    assert t.end() == 1, t.out
    assert "The clipboard could not be emptied" in t.out and "is empty" not in t.out and "Step 2" not in t.out
    assert "may hold the key: copy any other text now" in t.out and key not in t.out
    assert [p.name for p in rcpt.parent.iterdir()] == [rcpt.name] and rcpt.read_text() == "age1theoldpublickey\n"


def test_a_key_pasted_before_the_clipboard_was_empty_is_no_proof(desk):
    env, home, rcpt, clip, tmp = desk
    t = new_key(env, home)
    t.expect("press Return.")
    key = clip.read_text()
    t.send(f"{key}\n{key}\n")  # not saved, pasted here twice
    t.expect("Step 2 of 2")
    time.sleep(0.5)
    t.ctrl_c()
    assert t.end() != 0 and "Done" not in t.out and rcpt.read_text() == "age1theoldpublickey\n"
    assert key not in t.out


@pytest.mark.parametrize("ending", ["\n", ""])
def test_a_key_pasted_twice_does_not_reach_the_shell(desk, ending):
    """The script runs inside a shell here, as in Terminal: what it leaves unread, that shell would run and show."""
    env, home, rcpt, clip, tmp = desk
    t = Term(["bash", "-c", f'bash "{SCRIPTS / "backup_new_key.sh"}"; echo BACK IN THE SHELL; '
              'while IFS= read -r -t 3 line; do echo "the shell got: $line"; done; echo OVER'], home, env)
    t.expect("press Return.")
    key = clip.read_text()
    t.send("\n")
    t.expect("Step 2 of 2")
    t.send(f"{key}\n{key}{ending}")
    t.expect("BACK IN THE SHELL")
    os.write(t.master, b"\n")
    t.expect("OVER")
    assert t.end() == 0 and "Done. The saved key works" in t.out
    assert "the shell got: \r\n" in t.out and key not in t.out and not t.hidden()


def test_no_terminal_or_bash_x_makes_no_key(desk):
    env, home, rcpt, clip, tmp = desk
    x = sh(["bash", str(SCRIPTS / "backup_new_key.sh")], home, env)
    assert x.returncode == 1 and "in Terminal" in x.stderr
    t = new_key(env, home, "-x")
    assert t.end() == 1 and "it would print the key" in t.out and not KEY.search(t.out)
    assert clip.read_text() == "" and rcpt.read_text() == "age1theoldpublickey\n"


def test_the_first_key_makes_the_folder_and_the_env_files_place_counts(desk):
    env, home, rcpt, clip, tmp = desk
    (rcpt.parent / ".env").write_text('KAIBOT_BACKUP_AGE_RECIPIENTS="~/other keys/r.txt"  # elsewhere\n')
    t = new_key(env, home)
    t.expect("press Return.")
    key = clip.read_text()
    t.send("\n")
    t.expect("Step 2 of 2")
    t.send(key + "\n")
    assert t.end() == 0, t.out
    assert (home / "other keys" / "r.txt").read_text().startswith("age1")
    assert rcpt.read_text() == "age1theoldpublickey\n"


def test_the_script_keeps_to_bash_3_2_and_never_puts_the_key_in_a_here_text():
    s = (SCRIPTS / "backup_new_key.sh").read_text()
    code = "\n".join(ln for ln in s.splitlines() if not ln.lstrip().startswith("#"))
    assert "<<<" not in code  # bash writes a here-string to a temporary file
    for body in re.findall(r"<<'?EOT'?\n(.*?)\nEOT", code, re.S):
        assert "$KEY" not in body and "$BACK" not in body
    for new in ("mapfile", "readarray", "declare -A", "${KEY@", ",,}", "^^}", "|&", "&>>", "local -n"):
        assert new not in code, new


# ---------------------------------------------------------------- B: the drill's hidden prompt


@pytest.fixture
def encrypted(mac, tmp_path):
    r, env, home = mac
    ident = age_key(home)
    off = tmp_path / "off"
    sh(["bash", "scripts/backup_local.sh"], r, {**env, "KAIBOT_BACKUP_OFFBOX_DIR": str(off)}, check=True)
    key = next(ln for ln in ident.read_text().splitlines() if ln.startswith("AGE-SECRET-KEY-"))
    ident.unlink()
    args = [sys.executable, str(SCRIPTS / "restore_drill.py"), "--offbox", "--offbox-dir", str(off), "--ask-key",
            "--no-code", "--runner-checkout", str(home / "Projects" / "kaibot-runner"), "--engine-checkout", str(r)]
    return args, r, env, home, key, tmp_path


def stand_in(env, name: str, body: str) -> None:
    """`name` on the PATH runs `body`; $REAL is the program itself."""
    f = Path(env["PATH"].split(os.pathsep)[0]) / name
    real = shutil.which(name, path=env["PATH"])
    if real == str(f):
        real = str(f.rename(f.with_name(name + "-real")))
    f.write_text(f'#!/bin/bash\nREAL="{real}"\n{body}\n')
    f.chmod(0o755)


def test_the_drill_takes_the_key_from_a_hidden_prompt_and_writes_it_nowhere(encrypted):
    args, r, env, home, key, tmp = encrypted
    into, rec = tmp / "restored", tmp / "record.md"
    t = Term([*args, "--keep", "--into", str(into), "--record", str(rec)], r, env)
    t.expect("you will see nothing")
    t.send(key + "\n")
    assert t.end() == 0, t.out
    assert "ok    decrypted .age copy" in t.out and "PASSED" in t.out
    assert key not in t.out and "--ask-key" in rec.read_text()
    for p in tmp.rglob("*"):
        if p.is_file() and not p.is_symlink():
            assert key.encode() not in p.read_bytes(), p


def test_a_key_pasted_twice_at_the_drill_is_not_shown_and_does_not_reach_the_shell(encrypted):
    args, r, env, home, key, tmp = encrypted
    stand_in(env, "age", 'sleep 1.5; exec "$REAL" "$@"')  # a drill takes minutes
    t = Term(["bash", "-c", '"$@"; echo BACK IN THE SHELL; '
              'while IFS= read -r -t 3 line; do echo "the shell got: $line"; done; echo OVER', "x", *args], r, env)
    t.expect("you will see nothing")
    t.send(key + "\n")
    time.sleep(0.3)  # nothing is seen, so it is pasted once more while the drill works
    os.write(t.master, (key + "\n").encode())
    t.expect("BACK IN THE SHELL")
    os.write(t.master, b"\n")
    t.expect("OVER")
    assert t.end() == 0 and "PASSED" in t.out
    assert "the shell got: \r\n" in t.out and key not in t.out and not t.hidden()


@pytest.mark.parametrize("sig", ["HUP", "INT", "TERM"])
@pytest.mark.parametrize("where", ["age", "git"])
def test_a_drill_that_is_stopped_leaves_nothing_decrypted(encrypted, sig, where):
    """A closed window is a HUP. age: while it decrypts; git: later, with everything unpacked."""
    args, r, env, home, key, tmp = encrypted
    temp = tmp / "temp"
    temp.mkdir()
    stand_in(env, where, f'"$REAL" "$@"; : > "{tmp}/waiting"; exec sleep 30')
    args = [a for a in args if a != "--no-code"]  # the clone uses git
    t = Term(args, r, {**env, "TMPDIR": str(temp)})
    t.expect("you will see nothing")
    t.send(key + "\n")
    end = time.time() + 30
    while not (tmp / "waiting").exists():
        assert time.time() < end, t.out
        time.sleep(0.05)
    assert [p for p in temp.rglob("*") if p.is_file()], "nothing was decrypted yet"
    t.p.send_signal(getattr(signal, f"SIG{sig}"))
    rc = t.end()
    assert not list(temp.iterdir()), rc
    assert rc == 128 + getattr(signal, f"SIG{sig}") and "nothing decrypted is left" in t.out and not t.hidden()


def test_a_wrong_answer_at_the_prompt_is_never_repeated(encrypted):
    args, r, env, home, key, tmp = encrypted
    t = Term(args, r, env)
    t.expect("you will see nothing")
    t.send("my-other-password\n")
    assert t.end() == 2 and "not an age private key" in t.out and "my-other-password" not in t.out


@pytest.mark.skipif(not shutil.which("age-keygen"), reason="the stand-in age accepts every key")
def test_another_key_is_named_as_such(encrypted):
    args, r, env, home, key, tmp = encrypted
    other = subprocess.run(["age-keygen"], capture_output=True, text=True).stdout.splitlines()[-1]
    t = Term(args, r, env)
    t.expect("you will see nothing")
    t.send(other + "\n")
    assert t.end() == 1 and "made for another key" in t.out and other not in t.out


def test_every_database_part_is_opened_with_the_typed_key(encrypted, monkeypatch):
    """The four parts inside the archive go through the same call; auth and Vault come back in memory; only
    loading them into the scratch Postgres writes them."""
    import gzip
    import importlib.util

    args, r, env, home, key, tmp = encrypted
    spec = importlib.util.spec_from_file_location("restore_drill_dec23", SCRIPTS / "restore_drill.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    monkeypatch.setenv("PATH", env["PATH"])
    folder = tmp / "supabase"
    folder.mkdir()
    rcpt = home / "Projects" / "kaibot-secrets" / "backup_age_recipients.txt"
    for n in ("auth", "vault", "cron"):
        subprocess.run(["age", "-R", str(rcpt), "-o", str(folder / f"{n}.sql.gz.age")], check=True,
                       input=gzip.compress(f"select '{n}';".encode()))
    typed, d = m.TypedKey(f" {key}\n"), m.Drill()
    before = sorted(tmp.rglob("*"))
    assert [m.read_part(folder, n, typed, d) for n in ("auth", "vault", "cron")] == [
        "select 'auth';", "select 'vault';", "select 'cron';"]
    assert sorted(tmp.rglob("*")) == before and d.lines == []
    assert key not in repr(typed)
