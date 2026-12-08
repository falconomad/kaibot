"""#837 (M22 10B.4, audit 3 O-5 / O-8): install_runner.sh moves the research runner to its own macOS user.

Product's three answers on PR #972 (8 Dec 2026): (1) the runner's own secrets folder with a .env of only the names its
jobs need, never the trading pair or a Supabase key; (2) the Gate C job reads the engine's journal read-only, tried
as the runner's user at install; (3) one trial registry, shared through a group (mode 660). The daemon itself needs
macOS and root; here: its plist (--dry-run), the runner's .env (--runner-env), the .venv of its own (--prepare with
KAIBOT_RUNNER_OWN_VENV=1) and the refusals, on Linux with fakes."""

from __future__ import annotations

import os
import plistlib
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from kaibot.engine.config import ROOT

sys.path.insert(0, str(ROOT / "scripts"))
import runner_isolation_check as ric  # noqa: E402

SCRIPT = str(ROOT / "scripts" / "install_runner.sh")


def _env(tmp_path, **extra) -> dict[str, str]:
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    env = {"PATH": os.environ["PATH"], "HOME": str(home), "LANG": "C.UTF-8", "GIT_CONFIG_GLOBAL": "/dev/null",
           "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@example.invalid"}
    return env | extra


def run(args, env) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", SCRIPT, *args], capture_output=True, text=True, env=env)


# ---------------------------------------------------------------- the daemon's plist


def test_the_daemon_plist_runs_as_the_runners_own_user_from_its_own_home(tmp_path):
    rhome, engine, out = tmp_path / "Users" / "kaibot-runner", tmp_path / "kaibot", tmp_path / "daemons"
    rhome.mkdir(parents=True)
    engine.mkdir()
    env = _env(tmp_path, KAIBOT_RUNNER_HOME=str(rhome), KAIBOT_ENGINE_CHECKOUT=str(engine),
               KAIBOT_OWNER_HOME=str(tmp_path / "home"), SUDO_USER="owner")
    r = run(["--dry-run", "--daemon", "--user", "kaibot-runner", "--out", str(out)], env)
    assert r.returncode == 0, r.stdout + r.stderr
    p = plistlib.loads((out / "com.kaibot.research-runner.plist").read_bytes())
    runner = str(rhome.resolve() / "Projects" / "kaibot-runner")
    assert p["UserName"] == "kaibot-runner" and p["Label"] == "com.kaibot.research-runner"
    assert p["WorkingDirectory"] == runner and p["StartInterval"] == 900
    assert p["ProgramArguments"] == [f"{runner}/.venv/bin/python", f"{runner}/scripts/research_runner.py"]
    assert p["EnvironmentVariables"]["HOME"] == str(rhome)  # ~ is the runner's home: its own secrets folder
    assert p["EnvironmentVariables"]["KAIBOT_ENGINE_CHECKOUT"] == str(engine.resolve())
    assert p["StandardOutPath"] == f"{runner}/data/runner/runner.log"
    assert p["ProcessType"] == "Background" and p["LowPriorityIO"] is True


def test_the_agents_plist_is_unchanged_without_daemon(tmp_path):
    out = tmp_path / "agents"
    (tmp_path / "kaibot").mkdir()
    env = _env(tmp_path, KAIBOT_ENGINE_CHECKOUT=str(tmp_path / "kaibot"),
               KAIBOT_RUNNER_CHECKOUT=str(tmp_path / "kaibot-runner"))
    assert run(["--dry-run", "--out", str(out)], env).returncode == 0
    p = plistlib.loads((out / "com.kaibot.research-runner.plist").read_bytes())
    assert "UserName" not in p and p["EnvironmentVariables"]["HOME"] == env["HOME"]


def test_daemon_needs_a_user_and_is_never_combined_with_status_or_uninstall(tmp_path):
    env = _env(tmp_path, KAIBOT_ENGINE_CHECKOUT=str(tmp_path / "kaibot"))
    r = run(["--daemon"], env)
    assert r.returncode == 2 and "--daemon needs --user NAME" in r.stderr
    r = run(["--daemon", "--user", "x", "--status"], env)
    assert r.returncode == 2 and "--daemon installs" in r.stderr


@pytest.mark.skipif(sys.platform == "darwin", reason="Linux only: the macOS refusal is root's")
def test_daemon_is_refused_off_macos_before_anything_is_changed(tmp_path):
    rhome = tmp_path / "rhome"
    rhome.mkdir()
    env = _env(tmp_path, KAIBOT_RUNNER_HOME=str(rhome), KAIBOT_ENGINE_CHECKOUT=str(tmp_path / "kaibot"))
    r = run(["--daemon", "--user", "kaibot-runner"], env)
    assert r.returncode == 1 and "macOS only" in r.stdout + r.stderr
    assert not (rhome / "Projects" / "kaibot-secrets").exists()


# ---------------------------------------------------------------- decision 1: the runner's own .env

TRADE_KEY, TRADE_SECRET, SERVICE = "PKTRADE0000000000001", "trade-secret-value-1", "eyJservice.key.value"
DATA_KEY, DATA_SECRET, AV, UA, FRED = "PKDATA00000000000002", "data-secret-value-2", "AVKEY123", "kaibot x@y.z", "fr3d"


def secrets_folder(tmp_path, data_env: str | None) -> Path:
    src = tmp_path / "owner-secrets"
    src.mkdir()
    (src / ".env").write_text(
        f"ALPACA_API_KEY={TRADE_KEY}\nALPACA_API_SECRET={TRADE_SECRET}\nSUPABASE_URL=https://x.supabase.co\n"
        f"SUPABASE_SERVICE_KEY={SERVICE}\nANTHROPIC_API_KEY=sk-ant-x\nexport SEC_USER_AGENT=\"{UA}\"\n"
        f"FRED_API_KEY={FRED}\nHEALTHCHECKS_PING_URL=https://hc-ping.com/abc\n")
    if data_env is not None:
        (src / "data.env").write_text(data_env)
    (src / "helper.env").write_text("SUPABASE_HELPER_EMAIL=h@x\nSUPABASE_HELPER_PASSWORD=pw\n")
    return src


def names(path: Path) -> dict[str, str]:
    return dict(ln.split("=", 1) for ln in path.read_text().splitlines() if ln and not ln.startswith("#"))


def test_the_runners_env_holds_only_what_its_jobs_need_and_never_a_trading_pair_or_a_supabase_key(tmp_path):
    src = secrets_folder(tmp_path, f"ALPACA_DATA_KEY={DATA_KEY}\nALPACA_DATA_SECRET={DATA_SECRET}\n"
                                   f"ALPHAVANTAGE_API_KEY={AV}\n")
    out = tmp_path / "runner-secrets" / ".env"
    out.parent.mkdir()
    r = run(["--runner-env", str(src), str(out)], _env(tmp_path, KAIBOT_ENGINE_CHECKOUT=str(tmp_path / "kaibot")))
    assert r.returncode == 0, r.stdout + r.stderr
    got = names(out)  # the data pair under the names the fetchers read
    assert got == {"SEC_USER_AGENT": f'"{UA}"', "FRED_API_KEY": FRED, "ALPHAVANTAGE_API_KEY": AV,
                   "ALPACA_API_KEY": DATA_KEY, "ALPACA_API_SECRET": DATA_SECRET}
    text = out.read_text()
    for never in (TRADE_KEY, TRADE_SECRET, SERVICE, "SUPABASE", "ANTHROPIC", "HELPER", "hc-ping"):
        assert never not in text
    assert stat.S_IMODE(out.stat().st_mode) == 0o600
    for value in (DATA_KEY, DATA_SECRET, AV, FRED, TRADE_KEY, SERVICE):
        assert value not in r.stdout + r.stderr  # names only
    assert "with: SEC_USER_AGENT FRED_API_KEY ALPHAVANTAGE_API_KEY ALPACA_API_KEY ALPACA_API_SECRET" in r.stdout
    assert list(out.parent.iterdir()) == [out]  # no temporary file left


def test_a_data_key_that_is_the_trading_key_is_left_out(tmp_path):
    src = secrets_folder(tmp_path, f"ALPACA_DATA_KEY={TRADE_KEY}\nALPACA_DATA_SECRET={TRADE_SECRET}\n")
    out = tmp_path / "runner.env"
    r = run(["--runner-env", str(src), str(out)], _env(tmp_path, KAIBOT_ENGINE_CHECKOUT=str(tmp_path / "kaibot")))
    assert r.returncode == 0 and "is the engine's trading key: left out" in r.stdout
    assert TRADE_KEY not in out.read_text() and TRADE_SECRET not in out.read_text()
    assert "ALPACA_API_KEY" not in names(out)


def test_without_data_env_there_is_no_alpaca_pair_at_all(tmp_path):
    src = secrets_folder(tmp_path, None)
    out = tmp_path / "runner.env"
    r = run(["--runner-env", str(src), str(out)], _env(tmp_path, KAIBOT_ENGINE_CHECKOUT=str(tmp_path / "kaibot")))
    assert r.returncode == 0 and "no data pair" in r.stdout
    assert set(names(out)) == {"SEC_USER_AGENT", "FRED_API_KEY"}
    assert TRADE_KEY not in out.read_text()


# ---------------------------------------------------------------- a .venv of its own

FAKE_PY = """#!/bin/bash
# a fake base Python: `-m venv DIR` makes DIR/bin/python (the real one) and DIR/bin/pip (records its arguments)
if [ "$1" = -m ] && [ "$2" = venv ]; then
  mkdir -p "$3/bin"; ln -s "{real}" "$3/bin/python"
  printf '#!/bin/bash\\necho "$*" >> "{calls}"\\n' > "$3/bin/pip"; chmod +x "$3/bin/pip"; exit 0
fi
exec "{real}" "$@"
"""


@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
def test_prepare_with_own_venv_replaces_the_link_to_the_engines_venv(tmp_path):
    env = _env(tmp_path)

    def git(*a, cwd=tmp_path):
        return subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True, check=True, env=env).stdout

    seed, bare, engine, runner = (tmp_path / n for n in ("seed", "origin.git", "kaibot", "kaibot-runner"))
    git("init", "-q", "-b", "main", str(seed))
    for rel in ("scripts/research_runner.py", ".gitignore", "requirements-ml.txt"):
        (seed / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / rel, seed / rel)
    git("add", "-A", cwd=seed)
    git("commit", "-q", "-m", "seed", cwd=seed)
    git("clone", "-q", "--bare", str(seed), str(bare))
    git("clone", "-q", str(bare), str(engine))
    (engine / ".venv" / "bin").mkdir(parents=True)
    (engine / ".venv" / "bin" / "python").symlink_to(sys.executable)
    (engine / "data" / "daily").mkdir(parents=True)
    env |= {"KAIBOT_ENGINE_CHECKOUT": str(engine), "KAIBOT_RUNNER_CHECKOUT": str(runner)}
    assert run(["--prepare"], env).returncode == 0
    assert (runner / ".venv").is_symlink()  # the agent's way: the engine's .venv, linked
    calls, fake = tmp_path / "pip.calls", tmp_path / "python3-fake"
    fake.write_text(FAKE_PY.format(real=sys.executable, calls=calls))
    fake.chmod(0o755)
    r = run(["--prepare"], env | {"KAIBOT_RUNNER_OWN_VENV": "1", "KAIBOT_RUNNER_PYTHON": str(fake)})
    assert r.returncode == 0, r.stdout + r.stderr
    venv = runner / ".venv"
    assert not venv.is_symlink() and venv.is_dir() and (venv / "bin" / "python").exists()
    assert "removed the .venv link to the engine's" in r.stdout
    assert calls.read_text().split() == ["install", "-q", "--disable-pip-version-check", "--require-hashes", "-r",
                                         str(runner.resolve() / "requirements-ml.txt")]
    assert (engine / ".venv" / "bin" / "python").is_symlink()  # the engine's .venv untouched
    assert git("status", "--porcelain", cwd=runner) == ""


# ---------------------------------------------------------------- decision 3: the shared registry's lock file


def test_the_isolation_check_reports_the_shared_registry_and_its_lock_and_never_judges_them(tmp_path):
    assert ric.SHARED == ("trials.jsonl", "trials.jsonl.lock")
    data = tmp_path / "data"
    data.mkdir()
    (data / "trials.jsonl.lock").write_text("")
    assert ric._first_file(data, ric.Ops()) is None  # never the file sampled for "cannot be opened for writing"
    lines = ric.shared_lines(tmp_path)
    assert "INFO data/trials.jsonl: not there" in lines
    assert "INFO data/trials.jsonl.lock: the runner's user can append to it (shared registry, #873)" in lines
