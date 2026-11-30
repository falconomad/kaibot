"""#832 (third engine audit, ticket 10A.8, finding O-4): `./scripts/run_engine.sh --check` is read-only.

Until #832 a check pulled `main` into the engine's checkout (through `release.sh --apply`), rewrote the record of the
running commit (`data/live/running_commit`) and ran `pip install` into the live `.venv`, under an engine that imports
about 33 modules lazily. The owner ran it three minutes after an engine start on 27 Nov 2026.

The acceptance test runs `--check` in a clone that is one commit behind its remote and finds the checked-out commit,
the running-commit record and the Python environment unchanged; it goes further and compares every file of the
checkout (`.git`, `.venv`, `data/` and `src/` included) before and after. The engine's own part of the check is a
stand-in here (`python -m kaibot.engine --check` needs the broker and Supabase): what it does to `data/live` is its
own and is not measured by these tests.

#904 found the check "changing" `.git/objects` now and then: git's automatic maintenance (git 2.47+ runs it detached,
in the background) took `.git/objects/maintenance.lock` while the check ran. It came from a `git fetch` of these tests'
own set-up, run just before the "before" snapshot. So the set-up's own git calls never start maintenance or gc, the
clone is set to run them at once and in the foreground at any command that asks for them (so a look-only git call that
starts them writes, every time), and every git call of the look-only modes must carry `maintenance.auto=false` and
`gc.auto=0` (a recording `git` checks that, whichever git version runs the tests).

Real git, a real virtual environment (made without pip; `pip` is a recording stand-in that "installs" by writing
into `.venv`), a recording stand-in for docker. No network."""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")

G = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t",
     "GIT_COMMITTER_EMAIL": "t@example.invalid", "GIT_CONFIG_GLOBAL": "/dev/null"}
NO_MAINTENANCE = "'maintenance.auto'='false' 'gc.auto'='0'"  # as `git -c maintenance.auto=false -c gc.auto=0`
SETUP = {**G, "GIT_CONFIG_PARAMETERS": NO_MAINTENANCE}  # the tests' own git: nothing left running in the background
# the clone: any command that asks for automatic maintenance gets it, with a gc, before it returns (#904)
EAGER_MAINTENANCE = {"maintenance.auto": "true", "maintenance.autoDetach": "false", "gc.auto": "1",
                     "gc.autoPackLimit": "1", "gc.autoDetach": "false"}
# the engine's own check, as far as run_engine.sh is concerned: one report, ALL GOOD, exit 0. Started without
# --check it would be an engine: it leaves a mark the tests look for
STUB_ENGINE = """import json, os, sys
if "--check" not in sys.argv:
    open(os.environ["STUB_STARTED"], "a").write("started\\n")
    sys.exit(0)
print(json.dumps({"stub": "the engine's own check"}))
print("ALL GOOD")
"""
# engine_guard.sh asks the whole machine (ps, docker ps); a stand-in keeps these tests apart from every other test
FAKE_GUARD = """#!/usr/bin/env bash
[ -n "${FAKE_ENGINE:-}" ] || exit 0
echo "A Kaibot engine is already running on this machine:" >&2
exit 1
"""


def sh(args, cwd, env, check=False):
    """A child with none of this process's KAIBOT_ settings and without the two variables the check must set itself."""
    drop = ("KAIBOT_", "HEALTHCHECKS_", "GIT_OPTIONAL_LOCKS", "GIT_CONFIG_PARAMETERS", "GIT_CONFIG_COUNT",
            "GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_", "PYTHONDONTWRITEBYTECODE", "PYTHONPYCACHEPREFIX")
    e = {k: v for k, v in os.environ.items() if not k.startswith(drop)}
    e.update(env)
    r = subprocess.run(args, cwd=cwd, env=e, capture_output=True, text=True, timeout=120)
    if check:
        assert r.returncode == 0, r.stdout + r.stderr
    return r


def git(cwd, *args):
    return sh(["git", *args], cwd, SETUP, check=True).stdout.strip()


def snapshot(root: Path) -> dict[str, tuple]:
    """Every folder, file and link under `root`: kind, size, modification time and content (a link: its target)."""
    out: dict[str, tuple] = {".": ("dir", root.lstat().st_mtime_ns)}
    for where, dirs, files in os.walk(root):
        for name in (*dirs, *files):
            p = Path(where) / name
            st = p.lstat()
            if p.is_symlink():
                out[str(p.relative_to(root))] = ("link", os.readlink(p))
            elif p.is_dir():
                out[str(p.relative_to(root))] = ("dir", st.st_mtime_ns)
            else:
                out[str(p.relative_to(root))] = ("file", st.st_size, st.st_mtime_ns,
                                                 hashlib.sha256(p.read_bytes()).hexdigest())
    return out


def changed(before: dict, after: dict) -> list[str]:
    return sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))


class Checkout:
    """The engine's folder as on the Mac: a clone of a remote with an engine start on record and a `.venv`."""

    def __init__(self, tmp: Path):
        self.tmp, self.origin, self.seed, self.dir = tmp, tmp / "origin.git", tmp / "seed", tmp / "kaibot"
        self.pip_calls, self.docker_calls, self.started = tmp / "pip.calls", tmp / "docker.calls", tmp / "started"
        bin_ = tmp / "bin"
        bin_.mkdir()
        # docker: records its calls; `image inspect` fails with FAKE_NO_IMAGE (no kaibot-engine image yet)
        (bin_ / "docker").write_text(
            f'#!/bin/sh\necho "$@" >> {self.docker_calls}\n'
            '[ "$1 $2" = "image inspect" ] && [ -n "${FAKE_NO_IMAGE:-}" ] && exit 1\nexit 0\n')
        (bin_ / "docker").chmod(0o755)
        env_file = tmp / "secret.env"
        env_file.write_text("ALPACA_API_KEY=a\nALPACA_SECRET=b\nFRED_API_KEY=c\nSUPABASE_SERVICE_KEY=d\n")
        env_file.chmod(0o600)  # #842: run_engine.sh refuses a secrets file others can read
        self.env = {**G, "PATH": f"{bin_}:{os.environ['PATH']}", "HOME": str(tmp), "KAIBOT_ENV_FILE": str(env_file),
                    "STUB_STARTED": str(self.started), "SSL_CERT_FILE": "/dev/null",
                    # #841: the default is pinned; these cases are an unpinned engine that follows main
                    "KAIBOT_FOLLOW_MAIN": "1"}
        git(tmp, "init", "-q", "--bare", "-b", "main", str(self.origin))
        s = self.seed
        (s / "scripts").mkdir(parents=True)
        for n in ("run_engine.sh", "release.sh", "checkout_drift.sh", "service.sh"):
            shutil.copy(SCRIPTS / n, s / "scripts" / n)
        (s / "scripts" / "engine_guard.sh").write_text(FAKE_GUARD)
        (s / "scripts" / "engine_guard.sh").chmod(0o755)
        (s / "src" / "kaibot" / "engine").mkdir(parents=True)
        (s / "src" / "kaibot" / "__init__.py").write_text("")
        (s / "src" / "kaibot" / "engine" / "__init__.py").write_text("")
        (s / "src" / "kaibot" / "engine" / "__main__.py").write_text(STUB_ENGINE)
        (s / "requirements-engine.txt").write_text("# the locked set\n")
        (s / ".gitignore").write_text("data/\nlogs/\n.venv/\n__pycache__/\n")
        git(s, "init", "-q", "-b", "main")
        git(s, "add", "-A")
        git(s, "commit", "-qm", "one")
        git(s, "remote", "add", "origin", str(self.origin))
        git(s, "push", "-q", "origin", "main")
        git(tmp, "clone", "-q", str(self.origin), str(self.dir))
        for k, v in EAGER_MAINTENANCE.items():
            git(self.dir, "config", k, v)
        self.first = self.head()

    def head(self) -> str:
        return git(self.dir, "rev-parse", "HEAD")

    def record(self) -> Path:
        return self.dir / "data" / "live" / "running_commit"

    def started_once(self) -> None:
        """What an engine start leaves behind (run_engine.sh): the two records, and the environment."""
        (self.dir / "data" / "live").mkdir(parents=True, exist_ok=True)
        self.record().write_text(self.head() + "\n")
        (self.dir / "data" / "live" / "running_release").write_text(f"{self.head()[:7]} 2026-11-27T09:59:35Z\n")
        self.venv()

    def venv(self) -> None:
        sh([sys.executable, "-m", "venv", "--without-pip", str(self.dir / ".venv")], self.tmp, self.env, check=True)
        pip = self.dir / ".venv" / "bin" / "pip"
        pip.write_text(f'#!/bin/sh\necho "$@" >> {self.pip_calls}\n'
                       'd="$(dirname "$0")/../lib/installed-by-pip"; mkdir -p "$d" && date +%s%N > "$d/marker"\n')
        pip.chmod(0o755)

    def remote_commit(self, tag: str | None = None) -> str:
        """One more commit on the remote's main (optionally an annotated release tag on it), not fetched here."""
        n = len(list(self.seed.glob("merged_*.txt"))) + 1
        (self.seed / f"merged_{n}.txt").write_text("merged after the engine started\n")
        git(self.seed, "add", "-A")
        git(self.seed, "commit", "-qm", f"merge {n}")
        git(self.seed, "push", "-q", "origin", "main")
        if tag:
            sha = git(self.seed, "rev-parse", "HEAD")  # #841: a release carries CI's record of a green soak
            git(self.seed, "tag", "-a", tag, "-m", f"{tag}\n\ncommit: {sha}\nsoak-run: 9\nsoak-seeds: 150 (0 failed)\n")
            git(self.seed, "push", "-q", "origin", tag)
        return git(self.seed, "rev-parse", "HEAD")

    def run(self, *args, **env):
        return sh(["bash", "scripts/run_engine.sh", *args], self.dir, {**self.env, **env})

    def calls(self, f: Path) -> list[str]:
        return f.read_text().splitlines() if f.exists() else []


@pytest.fixture
def co(tmp_path):
    return Checkout(tmp_path)


# ---------------------------------------------------------------- the acceptance test of #832
@pytest.mark.parametrize("case", ["behind its remote, not fetched", "behind origin/main as fetched",
                                  "a newer pinned release on disk", "a pinned release not fetched yet"])
def test_check_in_a_clone_one_commit_behind_changes_nothing(co, case):
    """The checked-out commit, the running-commit record and the Python environment are unchanged, and so is every
    other file of the checkout. What the check says about being behind comes from what is on disk."""
    co.started_once()
    newest = co.remote_commit(tag="rel-20261201-1" if "pinned" in case else None)
    assert newest != co.first  # the clone is one commit behind its remote
    if case == "behind origin/main as fetched":
        git(co.dir, "fetch", "-q", "origin")
    if "pinned" in case:
        (co.dir / "data" / "RELEASE").write_text("rel-20261201-1\n")
    if case == "a newer pinned release on disk":
        git(co.dir, "fetch", "-q", "--tags", "origin")
    record_before, env_before = co.record().stat().st_mtime_ns, snapshot(co.dir / ".venv")
    before = snapshot(co.dir)

    x = co.run("--check", "--python")

    assert x.returncode == 0, x.stdout + x.stderr
    broken = []  # every one of them, so a failure names all that the check changed
    if co.head() != co.first:
        broken.append(f"the checked-out commit moved: {co.first[:7]} -> {co.head()[:7]}")
    if co.record().read_text().strip() != co.first or co.record().stat().st_mtime_ns != record_before:
        broken.append(f"the running-commit record was rewritten: now {co.record().read_text().strip()[:7]}")
    if co.calls(co.pip_calls):
        broken.append(f"pip ran in the live .venv: {co.calls(co.pip_calls)}")
    if changed(env_before, snapshot(co.dir / ".venv")):
        broken.append(f"the Python environment changed: {changed(env_before, snapshot(co.dir / '.venv'))}")
    rest = [f for f in changed(before, snapshot(co.dir))  # nothing else either: .git, data/, no .pyc under src/
            if not f.startswith(".venv") and f != "data/live/running_commit"]
    if rest:
        broken.append(f"{len(rest)} other path(s) of the checkout changed: {rest[:12]}")
    assert broken == [], "\n".join(["--check is not read-only:", *broken])
    assert not co.started.exists() and co.calls(co.docker_calls) == []
    # the engine's own check ran, on the code and packages as they are
    assert '"stub": "the engine\'s own check"' in x.stdout and "ALL GOOD" in x.stdout
    assert "code on disk (--check fetches, pulls, checks out and installs nothing):" in x.stdout
    assert f"last start:  {co.first[:7]} ({co.first[:7]} 2026-11-27T09:59:35Z): the checkout has not moved since: ok" \
        in x.stdout
    assert "WARNING: the checkout has moved" not in x.stdout
    if case == "behind its remote, not fetched":  # nothing on disk knows of the newer commit, and nobody is asked
        assert "behind" not in x.stdout and "pinned:      nothing: the next engine start pulls main" in x.stdout
    elif case == "behind origin/main as fetched":
        assert "1 commit(s) behind origin/main" in x.stdout
    elif case == "a newer pinned release on disk":
        assert (f"pinned:      rel-20261201-1 ({newest[:7]}): not checked out (the checkout is 1 commit(s) behind it "
                "and 0 ahead); the next engine start switches to it") in x.stdout
    else:
        assert "pinned:      rel-20261201-1: not among the tags on disk (nothing is fetched here)" in x.stdout
        assert sh(["git", "rev-parse", "-q", "--verify", "refs/tags/rel-20261201-1"], co.dir, G).returncode != 0


def test_check_says_when_the_checkout_moved_under_the_last_start_and_still_changes_nothing(co):
    """A hand `git pull` after the engine started: the record names the commit the engine loaded, the folder holds
    newer files. The check says so first and again last, keeps its own exit code, and repairs nothing."""
    co.started_once()
    newest = co.remote_commit()
    git(co.dir, "pull", "-q", "--ff-only")  # what the Alpha Vantage runbook told the owner to do
    before = snapshot(co.dir)
    x = co.run("--check", "--python")
    assert x.returncode == 0, x.stdout + x.stderr
    assert changed(before, snapshot(co.dir)) == [] and co.head() == newest
    assert co.record().read_text().strip() == co.first  # still the commit the engine started on
    assert (f"WARNING: the checkout has moved since that start: it is at {newest[:7]}, the start ran {co.first[:7]}."
            in x.stdout)
    assert "./scripts/service.sh restart" in x.stdout
    assert x.stdout.rstrip().splitlines()[-1].startswith("Read the WARNING under 'code on disk' above")
    assert x.stdout.index("ALL GOOD") < x.stdout.index("Read the WARNING under")


def test_check_without_an_environment_builds_none(co):
    """No .venv yet: until #832 the check made one and installed into it. Now it stops and names --prepare."""
    before = snapshot(co.dir)
    x = co.run("--check", "--python")
    assert x.returncode == 1 and "--check installs nothing" in x.stdout and "--prepare" in x.stdout
    assert not (co.dir / ".venv").exists() and changed(before, snapshot(co.dir)) == []


def test_the_docker_check_builds_no_image_and_runs_the_one_that_is_there(co):
    co.started_once()
    co.remote_commit()
    before = snapshot(co.dir)
    x = co.run("--check", "--docker")
    assert x.returncode == 0, x.stdout + x.stderr
    calls = co.calls(co.docker_calls)
    assert not [c for c in calls if c.startswith("build")], "the check built an image"
    assert "image inspect kaibot-engine" in calls
    (run,) = [c for c in calls if c.startswith("run ")]
    assert run.endswith("sh /app/scripts/engine_entry.sh --check") and f"{co.dir}/data/live:/data" in run
    assert "kaibot-watchdog" not in run and "nothing is built" in x.stdout
    assert changed(before, snapshot(co.dir)) == [] and co.head() == co.first


def test_the_docker_check_without_an_image_stops_and_creates_nothing(co):
    """A checkout that never started an engine: no image, no data/live. Nothing is built, and no folder is made
    (Docker creates a missing folder it is asked to mount)."""
    before = snapshot(co.dir)
    x = co.run("--check", "--docker", FAKE_NO_IMAGE="1")
    assert x.returncode == 1 and "--check builds nothing" in x.stdout and "--prepare --docker" in x.stdout
    assert co.calls(co.docker_calls) == ["image inspect kaibot-engine"]
    x = co.run("--check", "--docker")  # an image, still no data/live: it is not mounted, so Docker cannot create it
    assert x.returncode == 0, x.stdout + x.stderr
    (run,) = [c for c in co.calls(co.docker_calls) if c.startswith("run ")]
    assert ":/data" not in run and not (co.dir / "data").exists()
    assert changed(before, snapshot(co.dir)) == []


# ---------------------------------------------------------------- --prepare: the one way to change the code by hand
def test_prepare_gets_the_code_and_the_packages_and_starts_nothing(co):
    """What the check used to do on the side is a command of its own, for when no engine runs (a first setup, the
    go-live): the pull (nothing is pinned), the install; no engine, no watchdog, no record of a running commit."""
    co.started_once()
    release_before = (co.dir / "data/live/running_release").read_text()
    newest = co.remote_commit()
    x = co.run("--prepare", "--python")
    assert x.returncode == 0, x.stdout + x.stderr
    assert co.head() == newest and "nothing was started" in x.stdout and "Preparing with Python" in x.stdout
    (pip,) = co.calls(co.pip_calls)
    assert pip.startswith("install ") and pip.endswith("--require-hashes -r requirements-engine.txt")
    assert not co.started.exists() and not (co.dir / "data/live/watchdog.pid").exists()
    # the record named a commit that is no longer checked out, and no engine runs: it is gone, the history line stays
    assert not co.record().exists()
    assert (co.dir / "data/live/running_release").read_text() == release_before
    x = co.run("--check", "--python")
    assert x.returncode == 0 and "last start:  none recorded here" in x.stdout and "WARNING" not in x.stdout


def test_prepare_keeps_the_record_when_the_code_did_not_move(co):
    co.started_once()
    x = co.run("--prepare", "--python")
    assert x.returncode == 0 and co.record().read_text().strip() == co.first == co.head()


@pytest.mark.parametrize("args", [["--prepare", "--python"], ["--python"], ["--prepare", "--docker"]])
def test_while_an_engine_runs_nothing_touches_the_checkout(co, args):
    """A --prepare, or a start by hand, beside a running engine is refused before the pull. (Until #832 the start
    pulled first and was refused afterwards: new code under the engine that runs.)"""
    co.started_once()
    co.remote_commit()
    before = snapshot(co.dir)
    x = co.run(*args, FAKE_ENGINE="1")
    assert x.returncode == 1 and "already running on this machine" in x.stderr
    assert changed(before, snapshot(co.dir)) == [] and co.head() == co.first
    assert co.calls(co.pip_calls) == [] and not co.started.exists()
    assert not [c for c in co.calls(co.docker_calls) if c.startswith(("build", "run"))]


def test_prepare_is_refused_while_the_service_runs(co):
    co.started_once()
    co.remote_commit()
    holder = subprocess.Popen(["bash", "-c", "exec -a service_run_fake sleep 30"])
    try:
        (co.dir / "data/live/service.pid").write_text(str(holder.pid))
        before = snapshot(co.dir)
        x = co.run("--prepare", "--python")
        assert x.returncode == 1 and "./scripts/service.sh restart" in x.stderr
        assert changed(before, snapshot(co.dir)) == [] and co.calls(co.pip_calls) == []
        x = co.run("--check", "--python")  # the check is always allowed beside the service, and changes nothing
        assert x.returncode == 0 and changed(before, snapshot(co.dir)) == []
    finally:
        holder.kill()
        holder.wait()


def test_check_and_prepare_do_not_go_together(co):
    co.started_once()
    before = snapshot(co.dir)
    x = co.run("--check", "--prepare", "--python")
    assert x.returncode == 2 and "do not go together" in x.stderr and changed(before, snapshot(co.dir)) == []


# ---------------------------------------------------------------- the other look-only modes
@pytest.mark.parametrize("args", [["--show"], ["--status"], ["--verify", "rel-20261201-1"], ["--verify", "main"]])
def test_the_look_only_modes_of_release_sh_change_nothing(co, args):
    """`release.sh --verify` used to fetch tags when it did not find the one it was asked about."""
    co.started_once()
    co.remote_commit(tag="rel-20261201-1")  # on the remote only
    (co.dir / "data" / "RELEASE").write_text("rel-20261201-1\n")
    before = snapshot(co.dir)
    x = sh(["bash", "scripts/release.sh", *args], co.dir, co.env)
    assert changed(before, snapshot(co.dir)) == []
    if args[0] == "--verify":
        assert x.returncode == 1 and "no tag" in x.stdout  # not on disk, and not fetched to answer the question
    else:
        assert x.returncode == 0 and "rel-20261201-1" in x.stdout


def test_service_status_changes_nothing(co):
    """`./scripts/service.sh status`: launchd's word, the pid files, the release lines, the last log lines."""
    co.started_once()
    co.remote_commit()
    launchctl = co.tmp / "bin" / "launchctl"  # only here: run_engine.sh asks launchd too (#613)
    launchctl.write_text('#!/bin/sh\n[ "$1" = print ] && printf "\tstate = running\n\tpid = 4242\n"\nexit 0\n')
    launchctl.chmod(0o755)
    logs = co.tmp / "logs"
    logs.mkdir()
    (logs / "engine.log").write_text("2026-11-27 10:00:00 INFO tick\n")
    before = snapshot(co.dir)
    x = sh(["bash", "scripts/service.sh", "status"], co.dir, {**co.env, "KAIBOT_LOG_DIR": str(logs)})
    assert x.returncode == 0, x.stdout + x.stderr
    assert "engine service: running (pid 4242)" in x.stdout and "INFO tick" in x.stdout
    assert changed(before, snapshot(co.dir)) == [] and co.head() == co.first


def test_checkout_drift_reads_without_refreshing_gits_index(co):
    """`git status` rewrites .git/index to refresh it unless it is told not to: the drift line is for reading only."""
    co.started_once()
    tracked = co.dir / "requirements-engine.txt"
    os.utime(tracked, ns=(tracked.stat().st_atime_ns, tracked.stat().st_mtime_ns + 5_000_000_000))  # stale stat
    before = snapshot(co.dir)
    x = sh(["bash", "scripts/checkout_drift.sh", str(co.dir)], co.dir, co.env)
    assert x.returncode == 0 and changed(before, snapshot(co.dir)) == []


# ---------------------------------------------------------------- #904: no git maintenance from a look-only mode
def test_every_git_call_of_the_look_only_modes_starts_no_maintenance_or_gc(co):
    """A `git` on the PATH that records each call's GIT_CONFIG_PARAMETERS before it runs the real git: every git call of
    --check, release.sh --show/--status/--verify, checkout_drift.sh and service.sh status is told not to start git's
    automatic maintenance or gc, which write `.git/objects` (`maintenance.lock`, packs) even beside a read."""
    co.started_once()
    co.remote_commit(tag="rel-20261201-1")
    git(co.dir, "fetch", "-q", "--tags", "origin")
    (co.dir / "data" / "RELEASE").write_text("rel-20261201-1\n")
    rec, log = co.tmp / "gitrec", co.tmp / "git.calls"
    rec.mkdir()
    (rec / "git").write_text(f'#!/bin/sh\nprintf "%s|%s\\n" "$GIT_CONFIG_PARAMETERS" "$*" >> {log}\n'
                             f'exec {shutil.which("git")} "$@"\n')
    (rec / "git").chmod(0o755)
    (co.tmp / "bin" / "launchctl").write_text('#!/bin/sh\n[ "$1" = print ] && printf "\tstate = running\n"\nexit 0\n')
    (co.tmp / "bin" / "launchctl").chmod(0o755)
    (co.tmp / "engine.log").write_text("2026-11-27 10:00:00 INFO tick\n")
    env = {**co.env, "PATH": f"{rec}:{co.env['PATH']}", "KAIBOT_LOG_DIR": str(co.tmp)}
    before = snapshot(co.dir)
    for args in (["scripts/run_engine.sh", "--check", "--python"], ["scripts/release.sh", "--show"],
                 ["scripts/release.sh", "--status"], ["scripts/release.sh", "--verify", "rel-20261201-1"],
                 ["scripts/checkout_drift.sh", str(co.dir)], ["scripts/service.sh", "status"]):
        x = sh(["bash", *args], co.dir, env)
        assert x.returncode == 0, f"{args}: {x.stdout}{x.stderr}"
    calls = log.read_text().splitlines()
    assert len(calls) > 20  # each mode asked git something
    bare = [c for c in calls if "'maintenance.auto'='false'" not in c.split("|")[0]
            or "'gc.auto'='0'" not in c.split("|")[0]]
    assert bare == [], f"{len(bare)} git call(s) of a look-only mode may start maintenance or gc: {bare[:8]}"
    assert changed(before, snapshot(co.dir)) == []


def test_the_clone_runs_git_maintenance_at_once_when_a_command_asks_for_it(co):
    """The trap is set: in the clone, a git command that asks for automatic maintenance (a commit here) gets it before
    it returns, with a gc (`.git/objects/pack` changes), unless it is told not to, as the look-only modes are."""
    def commit_once(env):
        (co.dir / "local.txt").write_text(f"{len(env)}\n")
        sh(["git", "add", "local.txt"], co.dir, env, check=True)
        before = snapshot(co.dir / ".git" / "objects" / "pack")
        sh(["git", "commit", "-qm", "local"], co.dir, env, check=True)
        return changed(before, snapshot(co.dir / ".git" / "objects" / "pack"))

    git(co.dir, "repack", "-dq")  # one pack ...
    co.remote_commit()
    git(co.dir, "-c", "transfer.unpackLimit=1", "fetch", "-q", "origin")  # ... and a second: over gc.autoPackLimit
    assert commit_once({**co.env, "GIT_CONFIG_PARAMETERS": NO_MAINTENANCE}) == []
    assert commit_once(co.env) != [], "no gc ran: the clone no longer forces git's automatic maintenance"


# ---------------------------------------------------------------- the runbooks
PULL_IN_THE_ENGINES_FOLDER = ("cd ~/Projects/kaibot && git pull", "cd ~/Projects/kaibot; git pull")


def _fenced_commands(text: str) -> list[str]:
    """The lines inside ``` blocks: what the owner copies into Terminal."""
    out, inside = [], False
    for line in text.splitlines():
        if line.strip().startswith("```"):
            inside = not inside
        elif inside:
            out.append(line.strip())
    return out


def test_no_runbook_tells_the_owner_to_pull_in_the_engines_folder():
    """`~/Projects/kaibot` is the folder the running engine imports from. No page under docs/ gives a `git pull`
    (or a hand `pip install`) to copy there; the research runner's own checkout is `~/Projects/kaibot-runner`."""
    bad = set()
    for page in sorted((ROOT / "docs").rglob("*.md")):
        text = page.read_text()
        if any(p in text for p in PULL_IN_THE_ENGINES_FOLDER):
            bad.add(f"{page.relative_to(ROOT)}: cd ~/Projects/kaibot && git pull")
        if "~/Projects/kaibot-runner" in text:
            continue  # a page about the runner's own checkout may pull there
        bad |= {f"{page.relative_to(ROOT)}: {c}" for c in _fenced_commands(text)
                if c.split("#")[0].strip().startswith("git pull") or "&& git pull" in c}
    assert not bad, "runbooks that tell the owner to git pull (docs/ops/always_on.md, 'New code reaches ...'):\n" \
        + "\n".join(sorted(bad))


def test_the_runbook_says_how_new_code_reaches_the_engines_folder():
    doc = (ROOT / "docs" / "ops" / "always_on.md").read_text()
    assert "## New code reaches the engine's folder only at a start (#832)" in doc
    assert "`./scripts/run_engine.sh --check` is read-only" in doc and "./scripts/run_engine.sh --prepare" in doc
    av = (ROOT / "docs" / "ops" / "alphavantage.md").read_text()
    assert "cd ~/Projects/kaibot && ./scripts/fetch_av_earnings.sh --check-key" in av and "&& git pull" not in av
