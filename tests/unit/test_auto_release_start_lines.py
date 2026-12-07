"""QA-Ops, 5 Dec 2026: the auto-release job rolled back rel-20261205-1 (engine_start 18:04:05 UTC on
rel-20261205-1@691fbc52, engine_stop 18:13:48, engine_start 18:14:27 on rel-20261204-1@f6720680).

Root cause: the installed job (scripts/auto_release.py as on rel-20261204-1) called a start healthy only when
engine.log said `engine lease confirmed and journal verified`. Only a DEGRADED start's confirmation (`confirm_lease`)
said that; a normal start says `engine lease taken (host ...)` and verifies its journal silently. So no normal start
could pass, whatever the release. `Release: <tag>@<sha>`, `engine up (code ...)` and data/live/running_commit were
all there (run_engine.sh writes them on a switch too: tested below with the real script).

The fix has to pass the job that is INSTALLED on the Mac (it only changes when it is replaced): the engine now says
the line at every normal start, the job accepts the real lines, and the job replaces its own installed copy from the
release the engine runs steadily (after a healthy promotion, at a steady run, and from the daily job).

- the owner's real engine.log text of 4 Dec 2026: the 4 Dec copy finds no "lease confirmed" (the bug); today's job
  calls it healthy;
- the 4 Dec copy (tests/fixtures/auto_release_rel-20261204-1.py.txt, byte for byte the installed file: its git blob
  id is checked) against the start of the next release, made of the real run_engine.sh switching between two tags
  and the real engine start (`start_with_lease` on a journal) with the engine's log format: healthy;
- the self-update (refresh_install, `--refresh-install`, after a healthy promotion).
"""

from __future__ import annotations

import hashlib
import importlib.util
import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
OLD_JOB = ROOT / "tests/fixtures/auto_release_rel-20261204-1.py.txt"
OLD_JOB_BLOB = "74ffa878ea3598d23d7bb9097578de85ece451c9"  # git rev-parse rel-20261204-1:scripts/auto_release.py
G = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@x", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@x"}

# The owner's engine.log of 4 Dec 2026 (the switch to rel-20261204-1), as she sent it
REAL_4_DEC = """\
2026-12-04 23:18:39 service starting the engine (mode python)
Switched to release rel-20261204-1 (f6720680).
2026-12-04 23:21:45,176 INFO engine lease taken (host Appus-Mac-mini.local, 90 s, renewed with every heartbeat)
2026-12-04 23:22:10,434 INFO engine up (code rel-20261204-1@f6720680). Ctrl-C to stop; broker-held stops stay in place.
"""
COMMIT_4_DEC = "f6720680db3fcf00db27074e9116984c4a87caa8"
ENGINE_FORMAT = "%(asctime)s %(levelname)s %(message)s"  # engine/__main__.py main(): logging.basicConfig


def load(path: Path, name: str):
    spec = importlib.util.spec_from_loader(name, loader=None)
    mod = importlib.util.module_from_spec(spec)
    from kaibot.ingest import nyse_sessions

    sys.modules.setdefault("nyse_sessions", nyse_sessions)  # the installed copy has the calendar beside it
    mod.__file__ = str(path)
    sys.modules[name] = mod  # dataclasses look their module up
    exec(compile(path.read_text(), str(path), "exec"), mod.__dict__)  # noqa: S102 (our own file)
    return mod


def load_new():
    spec = importlib.util.spec_from_file_location("kaibot_auto_release_new", SCRIPTS / "auto_release.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["kaibot_auto_release_new"] = mod
    spec.loader.exec_module(mod)
    return mod


new = load_new()
old = load(OLD_JOB, "kaibot_auto_release_rel_20261204_1")


def sh(args, cwd, env=None, check=False):
    e = {k: v for k, v in os.environ.items() if not k.startswith(("KAIBOT_", "HEALTHCHECKS_"))}
    e.update(G)
    e.update(env or {})
    r = subprocess.run(args, cwd=cwd, env=e, capture_output=True, text=True, timeout=120)
    if check:
        assert r.returncode == 0, r.stdout + r.stderr
    return r


def git(repo, *args):
    return sh(["git", *args], repo, check=True).stdout.strip()


def ci_message(name: str, sha: str) -> str:
    return (f"kaibot release {name}\n\ncommit: {sha}\nsoak-run: 777 (https://x/runs/777)\n"
            "soak-seeds: 1302 (0 failed)\nchecks: every required check passed\nmade-by: release workflow run 1\n")


def health(mod, repo: Path, logs: Path, tag: str, commit: str, monkeypatch) -> tuple[bool, str]:
    """`mod`'s Job.wait_healthy over logs/engine.log from its start, the service running."""
    monkeypatch.setattr(mod, "service_running", lambda: True)
    job = mod.Job(repo, False, None, logs, mod.datetime.now(mod.UTC), health_min=0.002, settle_s=0, poll_s=0.01)
    return job.wait_healthy(tag, commit, 0)


def test_the_vendored_copy_is_the_installed_job_byte_for_byte():
    data = OLD_JOB.read_bytes()
    assert hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest() == OLD_JOB_BLOB  # noqa: S324 (git's id)


# ---------------------------------------------------------------- the real log of 4 Dec
@pytest.fixture
def real_4_dec(tmp_path):
    repo, logs = tmp_path / "kaibot", tmp_path / "logs"
    (repo / "data/live").mkdir(parents=True)
    logs.mkdir()
    (repo / "data/live/running_commit").write_text(COMMIT_4_DEC + "\n")
    (logs / "engine.log").write_text(REAL_4_DEC)
    return repo, logs


def test_root_cause_the_installed_job_never_calls_a_normal_start_healthy(real_4_dec, monkeypatch):
    ok, why = health(old, *real_4_dec, "rel-20261204-1", COMMIT_4_DEC, monkeypatch)
    assert not ok
    assert "missing: Release line, lease confirmed" in why, why  # no `Release:` line in her excerpt, no confirmation


def test_the_job_now_reads_the_real_start_lines(real_4_dec, monkeypatch):
    ev = new.health_evidence(REAL_4_DEC, "rel-20261204-1", COMMIT_4_DEC)
    assert ev == {"Release line": True, "engine up": True, "lease taken": True}  # the `Switched to` line counts
    ok, why = health(new, *real_4_dec, "rel-20261204-1", COMMIT_4_DEC, monkeypatch)
    assert ok, why


def test_the_real_lines_of_another_release_or_commit_do_not_count():
    assert not all(new.health_evidence(REAL_4_DEC, "rel-20261205-1", COMMIT_4_DEC).values())
    assert not all(new.health_evidence(REAL_4_DEC, "rel-20261204-1", "691fbc52" + "0" * 32).values())
    # a degraded engine's "lease taken, journal not verified yet" is not a lease taken
    degraded = REAL_4_DEC.replace("engine lease taken (host Appus-Mac-mini.local, 90 s, renewed with every heartbeat)",
                                  "lease taken, journal not verified yet (timeout): still reducing only")
    assert not new.health_evidence(degraded, "rel-20261204-1", COMMIT_4_DEC)["lease taken"]


# ---------------------------------------------------------------- the next release's start, made by the real code
@pytest.fixture
def mac(tmp_path):
    """origin (as GitHub) with two CI releases, the engine's checkout on the older one with the newer one pinned
    (as the job leaves it after release.sh <tag>), the .env and a Python that is not there (run_engine.sh stops
    right before the engine: everything it writes or says before that is real)."""
    origin, work, eng = tmp_path / "origin.git", tmp_path / "work", tmp_path / "kaibot"
    sh(["git", "init", "-q", "--bare", "-b", "main", str(origin)], tmp_path, check=True)
    sh(["git", "init", "-q", "-b", "main", str(work)], tmp_path, check=True)
    for rel in ("scripts/run_engine.sh", "scripts/release.sh", "scripts/engine_guard.sh", "scripts/checkout_drift.sh",
                "scripts/auto_release.py", "scripts/healthcheck.py", "src/kaibot/ingest/nyse_sessions.py"):
        (work / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / rel, work / rel)
    (work / ".gitignore").write_text("data/\n.venv/\n")
    shas = {}
    for name, tag in (("c1", "rel-20261204-1"), ("c2", "rel-20261206-1")):
        (work / "f.txt").write_text(name + "\n")
        git(work, "add", "-A")
        git(work, "commit", "-qm", name)
        shas[tag] = git(work, "rev-parse", "HEAD")
        git(work, "tag", "-a", tag, "-m", ci_message(tag, shas[tag]))
    git(work, "push", "-q", str(origin), "main", "--tags")
    sh(["git", "clone", "-q", str(origin), str(eng)], tmp_path, check=True)
    git(eng, "-c", "advice.detachedHead=false", "checkout", "-q", "--detach", "rel-20261204-1")
    (eng / "data").mkdir()
    (eng / "data/RELEASE").write_text("rel-20261206-1\n")
    secrets = tmp_path / "secrets"
    secrets.mkdir(mode=0o700)
    env_file = secrets / ".env"
    env_file.write_text("ALPACA_API_KEY=x\nALPACA_SECRET=x\nFRED_API_KEY=x\nSUPABASE_SERVICE_KEY=x\n"
                        "KAIBOT_FOLLOW_MAIN=0\n")
    env_file.chmod(0o600)
    fake = tmp_path / "bin"
    fake.mkdir()
    for p in ("python3", "python3.12", "python3.13", "docker", "launchctl"):
        (fake / p).write_text("#!/bin/sh\nexit 1\n")
        (fake / p).chmod(0o755)
    logs = tmp_path / "logs"
    logs.mkdir()
    env = {"PATH": f"{fake}:{os.environ['PATH']}", "KAIBOT_ENV_FILE": str(env_file), "HOME": str(tmp_path / "home"),
           "KAIBOT_LOG_DIR": str(logs)}
    return {"eng": eng, "shas": shas, "env": env, "logs": logs, "tmp": tmp_path}


def switch_start(m) -> str:
    """run_engine.sh's switch from rel-20261204-1 to the pinned rel-20261206-1, as the service runs it."""
    r = sh(["bash", "scripts/run_engine.sh", "--python"], m["eng"], m["env"])
    assert "Needs Python 3.12+" in r.stdout + r.stderr, r.stdout + r.stderr  # stopped right before the engine
    return r.stdout + r.stderr


def engine_start_lines(tmp_path, code: str) -> str:
    """The real engine start (`start_with_lease`: lease, journal bootstrap and identity) on a journal and a stand-in
    Supabase, in the engine's log format, and main()'s `engine up` line with the code run_engine.sh passes."""
    sys.path.insert(0, str(ROOT / "tests"))
    from test_degraded_start import World

    from kaibot.engine import __main__ as engine_main

    w = World(tmp_path)
    eng = w.engine()
    stream = __import__("io").StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(logging.Formatter(ENGINE_FORMAT))
    logger = logging.getLogger("kaibot.engine")
    logger.addHandler(handler)
    level = logger.level
    logger.setLevel(logging.INFO)
    try:
        assert engine_main.start_with_lease(eng, w.lease(eng)) == "active"
        up = 'log.info("engine up (code %s). Ctrl-C to stop; broker-held stops stay in place.", eng.code)'
        assert up in Path(engine_main.__file__).read_text()  # main()'s own words
        logger.info("engine up (code %s). Ctrl-C to stop; broker-held stops stay in place.", code)
    finally:
        logger.removeHandler(handler)
        logger.setLevel(level)
        eng.journal.close()
    return stream.getvalue()


def test_the_installed_4_dec_job_calls_the_next_release_healthy(mac, monkeypatch):
    eng, tag, commit = mac["eng"], "rel-20261206-1", mac["shas"]["rel-20261206-1"]
    said = switch_start(mac)
    label = f"{tag}@{git(eng, 'rev-parse', '--short', 'HEAD')}"
    # run_engine.sh on a switch: release.sh says it switched, the re-executed script says the Release line, and the
    # commit is recorded
    assert f"Switched to release {tag} (" in said and f"Release: {label}" in said
    assert (eng / "data/live/running_commit").read_text().strip() == commit
    assert (eng / "data/live/running_release").read_text().startswith(label + " ")
    lines = engine_start_lines(mac["tmp"], label)
    assert "engine lease taken (host host-mac, " in lines
    assert "engine lease confirmed and journal verified at start (host host-mac)" in lines
    (mac["logs"] / "engine.log").write_text("2026-12-06 12:00:01 service starting the engine (mode python)\n"
                                            + said + lines)
    ok, why = health(old, eng, mac["logs"], tag, commit, monkeypatch)
    assert ok, why
    ok, why = health(new, eng, mac["logs"], tag, commit, monkeypatch)
    assert ok, why


def test_without_the_engine_line_the_installed_job_would_roll_it_back_again(mac, monkeypatch):
    eng, tag, commit = mac["eng"], "rel-20261206-1", mac["shas"]["rel-20261206-1"]
    said = switch_start(mac)
    lines = engine_start_lines(mac["tmp"], f"{tag}@{git(eng, 'rev-parse', '--short', 'HEAD')}")
    before = "".join(ln for ln in lines.splitlines(True) if "lease confirmed" not in ln)  # a release before 6 Dec
    (mac["logs"] / "engine.log").write_text(said + before)
    ok, why = health(old, eng, mac["logs"], tag, commit, monkeypatch)
    assert not ok and "lease confirmed" in why, why
    ok, why = health(new, eng, mac["logs"], tag, commit, monkeypatch)
    assert ok, why  # today's job reads "engine lease taken" (a roll-back to an older release passes too)


# ---------------------------------------------------------------- the self-update
def installed(tmp_path: Path, source: str = "rel-20261204-1 abc 2026-12-04T22:00:00Z") -> Path:
    home = tmp_path / "home/Library/Application Support/kaibot/auto-release"
    home.mkdir(parents=True)
    for n in ("auto_release.py", "healthcheck.py", "nyse_sessions.py"):
        (home / n).write_text(f"# the 4 Dec copy of {n}\n")
    (home / "SOURCE").write_text(source + "\n")
    return home


def test_refresh_install_copies_the_running_release(mac):
    eng, tag, commit = mac["eng"], "rel-20261206-1", mac["shas"]["rel-20261206-1"]
    home = installed(mac["tmp"])
    done, why = new.refresh_install(eng, home)
    assert not done and "the checkout is not at the pinned rel-20261206-1" in why  # not started on it yet
    switch_start(mac)
    done, why = new.refresh_install(eng, home)
    assert done, why
    assert why == f"the job updated itself from rel-20261204-1 to {tag} ({commit[:7]})"
    for rel, n in new.INSTALLED:
        assert (home / n).read_text() == (eng / rel).read_text()
        assert not (home / f"{n}.tmp").exists()
    assert (home / "SOURCE").read_text().startswith(f"{tag} {commit} ")
    assert new.refresh_install(eng, home) == (False, f"up to date ({tag})")


def test_refresh_install_refuses(mac):
    eng = mac["eng"]
    switch_start(mac)
    assert new.refresh_install(eng, mac["tmp"] / "nowhere")[1].startswith("the job is not installed")
    home = installed(mac["tmp"], "rel-20261207-1 abc x")
    assert "newer than the pinned" in new.refresh_install(eng, home)[1]
    (home / "SOURCE").write_text("rel-20261204-1 abc x\n")
    (eng / "data/live/running_commit").write_text("0" * 40 + "\n")
    assert "the engine did not start on rel-20261206-1" in new.refresh_install(eng, home)[1]
    assert (home / "auto_release.py").read_text().startswith("# the 4 Dec copy")
    # steadiness asked (the daily job): the service must be running steadily on the pin
    (eng / "data/live/running_commit").write_text(mac["shas"]["rel-20261206-1"] + "\n")
    done, why = new.refresh_install(eng, home, 300)
    assert not done and "is not running" in why, why  # the fake launchctl says nothing runs


def test_refresh_install_from_the_command_line(mac, monkeypatch):
    eng = mac["eng"]
    switch_start(mac)
    home = installed(mac["tmp"])
    old_age = (eng / "data/live/running_release").stat().st_mtime - 600
    os.utime(eng / "data/live/running_release", (old_age, old_age))
    launchctl = mac["tmp"] / "bin/launchctl"
    launchctl.write_text('#!/bin/sh\necho "state = running"\n')
    r = sh([sys.executable, str(SCRIPTS / "auto_release.py"), "--repo", str(eng), "--refresh-install"], eng,
           {**mac["env"], "KAIBOT_AUTO_RELEASE_HOME": str(home)})
    assert r.returncode == 0, r.stdout + r.stderr
    assert "auto-release refresh: the job updated itself from rel-20261204-1 to rel-20261206-1" in r.stdout
    assert "the job updated itself" in (eng / "data/release_history.log").read_text()
    assert (home / "auto_release.py").read_text() == (SCRIPTS / "auto_release.py").read_text()


def test_the_daily_job_refreshes_the_installed_job():
    text = (SCRIPTS / "service_run.sh").read_text()
    daily = text[text.index("run_daily() {"):]
    assert "scripts/auto_release.py --repo \"$REPO\" --refresh-install" in daily
    assert 'warned+=("auto-release job not refreshed' in daily  # a warning, never the daily job's failure
