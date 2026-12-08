"""#376 (S102): the new-listing watch as a launch agent written by scripts/install_service.sh (com.kaibot.collect-alt),
its once-a-day run (service_run.sh collect-alt) and the daily job that installs the agent when it is missing or
differs, so nobody pastes a plist by hand. Linux: --dry-run only, launchctl/plutil/uname are fakes on PATH."""

from __future__ import annotations

import os
import plistlib
import shutil
import subprocess
from pathlib import Path
from xml.dom import minidom

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
LABEL = "com.kaibot.collect-alt"


def sh(args, cwd, env, check=True):
    e = {k: v for k, v in os.environ.items() if not k.startswith(("KAIBOT_", "HEALTHCHECKS_"))}
    e.update(env)
    r = subprocess.run(args, cwd=cwd, env=e, capture_output=True, text=True, timeout=60)
    if check:
        assert r.returncode == 0, r.stdout + r.stderr
    return r


def base_env(tmp_path):
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    env_file = tmp_path / "secret.env"
    env_file.write_text("ALPACA_SECRET=do-not-copy-me\n")
    return {"HOME": str(home), "KAIBOT_ENV_FILE": str(env_file), "PATH": os.environ["PATH"]}


def test_the_installer_writes_the_watch_agent_beside_the_engine_and_the_daily_job(tmp_path):
    env = base_env(tmp_path)
    out = tmp_path / "agents"
    r = sh(["bash", str(SCRIPTS / "install_service.sh"), "--dry-run", "--python", "--out", str(out)], ROOT, env)
    assert f"{LABEL}.plist" in r.stdout
    text = (out / f"{LABEL}.plist").read_text()
    minidom.parseString(text.encode())
    p = plistlib.loads(text.encode())
    assert p["Label"] == LABEL
    assert p["ProgramArguments"] == ["/bin/bash", str(SCRIPTS / "service_run.sh"), "collect-alt"]
    assert p["WorkingDirectory"] == str(ROOT)
    # 00:45 as the old hand-made plist, 08:15 and at login: the Mac may be off at 00:45 (#853's shutdown)
    assert p["RunAtLoad"] is True and "KeepAlive" not in p
    assert p["StartCalendarInterval"] == [{"Hour": 0, "Minute": 45}, {"Hour": 8, "Minute": 15}]
    assert p["StandardOutPath"] == p["StandardErrorPath"] == f"{env['HOME']}/Library/Logs/kaibot/collect_alt.log"
    e = p["EnvironmentVariables"]
    assert e["KAIBOT_ENV_FILE"] == env["KAIBOT_ENV_FILE"] and e["KAIBOT_SERVICE_MODE"] == "python"
    assert "do-not-copy-me" not in text


def test_the_service_path_names_each_folder_once_so_a_reinstall_from_the_service_writes_the_same_plist(tmp_path):
    env = base_env(tmp_path)
    a, b = tmp_path / "a", tmp_path / "b"
    sh(["bash", str(SCRIPTS / "install_service.sh"), "--dry-run", "--python", "--out", str(a)], ROOT, env)
    svc_path = plistlib.loads((a / f"{LABEL}.plist").read_bytes())["EnvironmentVariables"]["PATH"]
    parts = svc_path.split(":")
    assert len(parts) == len(set(parts)) and "/usr/bin" in parts
    # the daily job runs with the plist's PATH and KAIBOT_SERVICE_MODE: --only gives the same file
    sh(["bash", str(SCRIPTS / "install_service.sh"), "--dry-run", "--only", "collect-alt", "--out", str(b)], ROOT,
       {**env, "PATH": svc_path, "KAIBOT_SERVICE_MODE": "python"})
    assert (b / f"{LABEL}.plist").read_text() == (a / f"{LABEL}.plist").read_text()
    assert sorted(x.name for x in b.iterdir()) == [f"{LABEL}.plist"]  # never the engine's or the daily job's


def test_only_takes_collect_alt(tmp_path):
    r = sh(["bash", str(SCRIPTS / "install_service.sh"), "--dry-run", "--only", "engine", "--out", str(tmp_path)],
           ROOT, base_env(tmp_path), check=False)
    assert r.returncode == 2 and not list(tmp_path.glob("*.plist"))


def fake_bin(tmp_path, launchctl_loaded: bool) -> Path:
    b = tmp_path / "bin"
    b.mkdir(exist_ok=True)
    calls = tmp_path / "launchctl.calls"
    (b / "launchctl").write_text(f"#!/bin/bash\necho \"$*\" >> {calls}\n"
                                 f"[ \"$1\" = print ] && exit {0 if launchctl_loaded else 113}\nexit 0\n")
    (b / "plutil").write_text("#!/bin/bash\nexit 0\n")
    (b / "uname").write_text("#!/bin/bash\necho Darwin\n")
    for f in b.iterdir():
        f.chmod(0o755)
    return b


def test_only_installs_when_missing_and_then_leaves_a_loaded_identical_agent_alone(tmp_path):
    env = base_env(tmp_path)
    agents = tmp_path / "agents"
    calls = tmp_path / "launchctl.calls"
    run = ["bash", str(SCRIPTS / "install_service.sh"), "--only", "collect-alt", "--out", str(agents)]
    path = f"{fake_bin(tmp_path, launchctl_loaded=False)}:{os.environ['PATH']}"
    r = sh(run, ROOT, {**env, "PATH": path, "KAIBOT_SERVICE_MODE": "python"})
    assert "Installed com.kaibot.collect-alt" in r.stdout
    assert f"bootstrap gui/{os.getuid()} {agents}/{LABEL}.plist" in calls.read_text()
    assert sorted(x.name for x in agents.iterdir()) == [f"{LABEL}.plist"]
    # the same plist, loaded: nothing to do, nothing said, launchctl only asked
    calls.unlink()
    fake_bin(tmp_path, launchctl_loaded=True)
    r = sh(run, ROOT, {**env, "PATH": path, "KAIBOT_SERVICE_MODE": "python"})
    assert r.stdout == "" and calls.read_text().split() == ["print", f"gui/{os.getuid()}/{LABEL}"]
    # a plist that differs (an older copy) is written again and reloaded
    (agents / f"{LABEL}.plist").write_text("old\n")
    r = sh(run, ROOT, {**env, "PATH": path, "KAIBOT_SERVICE_MODE": "python"})
    assert "Installed" in r.stdout and plistlib.loads((agents / f"{LABEL}.plist").read_bytes())["Label"] == LABEL


def service_repo(tmp_path, collect_body="import sys; sys.exit(0)"):
    r = tmp_path / "kaibot"
    (r / "scripts").mkdir(parents=True)
    shutil.copy(SCRIPTS / "service_run.sh", r / "scripts")
    (r / ".venv" / "bin").mkdir(parents=True)
    py = r / ".venv" / "bin" / "python"
    py.write_text(f"#!/bin/bash\necho \"$@\" >> {tmp_path}/collect.calls\nexec python3 \"$@\"\n")
    py.chmod(0o755)
    (r / "scripts" / "collect_alt.py").write_text(collect_body + "\n")
    env = {"HOME": str(tmp_path), "KAIBOT_LOG_DIR": str(tmp_path / "logs"), "KAIBOT_ENV_FILE": str(tmp_path / "x.env"),
           "PATH": os.environ["PATH"]}
    return r, env


def collects(tmp_path) -> list[str]:
    f = tmp_path / "collect.calls"
    return [ln for ln in f.read_text().splitlines() if ln.startswith("scripts/collect_alt.py")] if f.exists() else []


def test_the_watch_collects_listings_once_a_day(tmp_path):
    r, env = service_repo(tmp_path)
    for _ in range(2):
        x = sh(["bash", "scripts/service_run.sh", "collect-alt"], r, env)
    (call,) = collects(tmp_path)
    assert call.split() == ["scripts/collect_alt.py", "--env", env["KAIBOT_ENV_FILE"], "--source", "listings"]
    assert "already collected today" in x.stdout
    assert len(list((r / "data" / "live").glob("collect_alt.*"))) == 1
    assert (r / "logs" / "collect_alt.log").exists()


def test_a_failed_collection_is_tried_again_and_never_fails_the_agent(tmp_path):
    r, env = service_repo(tmp_path, "import sys; sys.exit(1)")
    for _ in range(2):
        x = sh(["bash", "scripts/service_run.sh", "collect-alt"], r, env)
        assert "exited with code 1" in x.stdout
    assert len(collects(tmp_path)) == 2 and not list((r / "data" / "live").glob("collect_alt.*"))


def test_the_switch_turns_the_watch_off(tmp_path):
    r, env = service_repo(tmp_path)
    x = sh(["bash", "scripts/service_run.sh", "collect-alt"], r, {**env, "KAIBOT_COLLECT_ALT": "0"})
    assert "off (KAIBOT_COLLECT_ALT=0)" in x.stdout and collects(tmp_path) == []


def test_the_daily_job_installs_the_watch_agent_on_a_mac_and_never_fails_for_it(tmp_path):
    r, env = service_repo(tmp_path)
    for n in ("backup_local.sh", "fetch_daily.sh", "fetch_av_earnings.sh"):
        (r / "scripts" / n).write_text("#!/bin/bash\nexit 0\n")
        (r / "scripts" / n).chmod(0o755)
    (r / "scripts" / "fetch_custom_history.py").write_text("import sys; sys.exit(0)\n")
    (r / "scripts" / "install_service.sh").write_text(f"#!/bin/bash\necho \"$*\" >> {tmp_path}/install.calls\n"
                                                      "echo Installed com.kaibot.collect-alt\nexit 1\n")
    env = {**env, "KAIBOT_MIGRATIONS_WEEKDAY": "8"}
    # not a Mac: the step is skipped
    sh(["bash", "scripts/service_run.sh", "daily"], r, env)
    assert not (tmp_path / "install.calls").exists()
    # a Mac (uname says Darwin): --only collect-alt; its failure is a WARNING, the daily job still exits 0
    b = fake_bin(tmp_path, launchctl_loaded=True)
    x = sh(["bash", "scripts/service_run.sh", "daily"], r, {**env, "PATH": f"{b}:{os.environ['PATH']}"})
    assert (tmp_path / "install.calls").read_text().split() == ["--only", "collect-alt"]
    assert "daily job: Installed com.kaibot.collect-alt" in x.stdout
    assert "WARNING: new-listing watch agent not installed (exit 1" in x.stdout


def test_uninstall_removes_the_watch_agent_too():
    assert LABEL in (SCRIPTS / "uninstall_service.sh").read_text()
