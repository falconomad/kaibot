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


# ---------------------------------------------------------------- #1966: the runner's own helper.env

PUB, EMAIL, PW = "sb_publishable_abc123DEF", "helper@example.invalid", "pa=ss #w'ord"


def _jwt(role: str) -> str:
    import base64
    import json

    part = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")  # noqa: E731
    return f"{part({'alg': 'HS256'})}.{part({'role': role, 'iss': 'supabase'})}.c2ln"


def helper_source(tmp_path, text=None) -> Path:
    src = secrets_folder(tmp_path, None)
    (src / "helper.env").write_text(text if text is not None else
                                    f"# helpers\nSUPABASE_PUBLISHABLE_KEY={PUB}\nSUPABASE_HELPER_EMAIL={EMAIL}\n"
                                    f"SUPABASE_HELPER_PASSWORD=\"{PW}\"\nSUPABASE_URL=https://x.supabase.co\n"
                                    "OTHER_NAME=zzz-other\n")
    return src


def helper_env_run(tmp_path, src):
    out = tmp_path / "runner-secrets" / "helper.env"
    out.parent.mkdir(exist_ok=True)
    return out, run(["--runner-helper-env", str(src), str(out)],
                    _env(tmp_path, KAIBOT_ENGINE_CHECKOUT=str(tmp_path / "kaibot")))


def test_the_runners_helper_env_is_the_three_names_and_nothing_else(tmp_path):
    from kaibot.common.helper_session import helper_env

    out, r = helper_env_run(tmp_path, helper_source(tmp_path))
    assert r.returncode == 0, r.stdout + r.stderr
    assert set(names(out)) == {"SUPABASE_PUBLISHABLE_KEY", "SUPABASE_HELPER_EMAIL", "SUPABASE_HELPER_PASSWORD"}
    assert stat.S_IMODE(out.stat().st_mode) == 0o600 and list(out.parent.iterdir()) == [out]
    for value in (PUB, EMAIL, PW, "zzz-other"):
        assert value not in r.stdout + r.stderr  # names only
    # the jobs read exactly what the owner's helpers read
    mine, owners = helper_env(str(out)), helper_env(str(tmp_path / "owner-secrets" / "helper.env"))
    assert mine == {k: owners[k] for k in mine}


@pytest.mark.parametrize("bad", ["SUPABASE_SERVICE_KEY=x-service", "SUPABASE_SERVICE_ROLE_KEY=x-service",
                                 "export SUPABASE_SERVICE_KEY='x-service'"])
def test_a_source_with_a_service_key_is_refused_and_nothing_is_written(tmp_path, bad):
    src = helper_source(tmp_path)
    (src / "helper.env").write_text((src / "helper.env").read_text() + bad + "\n")
    out, r = helper_env_run(tmp_path, src)
    assert r.returncode == 1 and "service key" in r.stderr and list(out.parent.iterdir()) == []
    assert "x-service" not in r.stdout + r.stderr


@pytest.mark.parametrize(("key", "ok"), [
    ("sb_secret_abc", False), (_jwt("service_role"), False), (_jwt("anon"), True), ("something-else", False),
    ("eyJ.not.ajwt", False), ('"sb_secret_abc"', False)])
def test_the_publishable_key_must_be_one_by_its_value_not_its_name(tmp_path, key, ok):
    out, r = helper_env_run(tmp_path, helper_source(tmp_path, f"SUPABASE_PUBLISHABLE_KEY={key}\n"
                                                    f"SUPABASE_HELPER_EMAIL={EMAIL}\nSUPABASE_HELPER_PASSWORD=pw1\n"))
    assert (r.returncode == 0) is ok and out.exists() is ok, r.stdout + r.stderr
    assert key.strip('"') not in r.stdout + r.stderr


@pytest.mark.parametrize("line", ["SUPABASE_PUBLISHABLE_KEY", "SUPABASE_HELPER_EMAIL", "SUPABASE_HELPER_PASSWORD"])
@pytest.mark.parametrize("value", ["sb_secret_abc", '"sb_secret_abc"', "x sb_secret_abc", _jwt("service_role"),
                                   f"'{_jwt('service_role')}'"])
def test_a_service_key_pasted_on_any_line_is_refused_by_its_value(tmp_path, line, value):
    """QA-Ops on #1967: only the publishable key was checked by its value; the password line let one through."""
    good = {"SUPABASE_PUBLISHABLE_KEY": PUB, "SUPABASE_HELPER_EMAIL": EMAIL, "SUPABASE_HELPER_PASSWORD": "pw1"}
    out, r = helper_env_run(tmp_path, helper_source(tmp_path, "".join(f"{k}={v}\n" for k, v in
                                                                      {**good, line: value}.items())))
    assert r.returncode == 1 and line in r.stderr and list(out.parent.iterdir()) == []
    assert "sb_secret_abc" not in r.stdout + r.stderr and _jwt("service_role") not in r.stdout + r.stderr


@pytest.mark.parametrize("gone", ["SUPABASE_PUBLISHABLE_KEY", "SUPABASE_HELPER_EMAIL", "SUPABASE_HELPER_PASSWORD"])
@pytest.mark.parametrize("how", ["absent", "empty"])
def test_a_missing_name_is_refused_and_an_older_file_is_left_as_it_was(tmp_path, gone, how):
    src = helper_source(tmp_path)
    lines = [ln for ln in (src / "helper.env").read_text().splitlines() if f"{gone}=" not in ln]
    (src / "helper.env").write_text("\n".join([*lines, *([f"{gone}=''"] if how == "empty" else [])]) + "\n")
    (tmp_path / "runner-secrets").mkdir()
    (tmp_path / "runner-secrets" / "helper.env").write_text("before\n")
    out, r = helper_env_run(tmp_path, src)
    assert r.returncode == 1 and gone in r.stderr and out.read_text() == "before\n"


def test_a_trading_pair_in_the_source_is_left_out_with_a_warning(tmp_path):
    src = helper_source(tmp_path)
    (src / "helper.env").write_text((src / "helper.env").read_text()
                                    + f"ALPACA_API_KEY={TRADE_KEY}\nALPACA_SECRET={TRADE_SECRET}\n")
    out, r = helper_env_run(tmp_path, src)
    assert r.returncode == 0 and "WARNING" in r.stdout and "ALPACA_API_KEY" in r.stdout
    assert "ALPACA" not in out.read_text() and TRADE_KEY not in r.stdout + r.stderr + out.read_text()


def test_the_runners_dot_env_still_holds_no_supabase_name(tmp_path):
    src = helper_source(tmp_path)
    out = tmp_path / "runner.env"
    assert run(["--runner-env", str(src), str(out)],
               _env(tmp_path, KAIBOT_ENGINE_CHECKOUT=str(tmp_path / "kaibot"))).returncode == 0
    assert "SUPABASE" not in "".join(names(out))


def _fix_perms(tmp_path, src):
    import getpass
    import grp

    owner_home, rhome = tmp_path / "home", tmp_path / "rhome"
    (owner_home / "Projects").mkdir(parents=True)
    shutil.move(str(src), str(owner_home / "Projects" / "kaibot-secrets"))
    (rhome / "Projects" / "kaibot-runner" / "data").mkdir(parents=True)
    env = _env(tmp_path, KAIBOT_ENGINE_CHECKOUT=str(tmp_path / "kaibot"), KAIBOT_OWNER_HOME=str(owner_home),
               KAIBOT_RUNNER_HOME=str(rhome), KAIBOT_RUNNER_CHECKOUT=str(rhome / "Projects" / "kaibot-runner"),
               KAIBOT_RUNNER_GROUP=grp.getgrgid(os.getegid()).gr_name)
    return rhome / "Projects" / "kaibot-secrets", run(["--fix-perms", "--user", getpass.getuser()], env)


def test_fix_perms_writes_the_runners_helper_env_and_leaves_the_owners_alone(tmp_path):
    src = helper_source(tmp_path)
    before = (src / "helper.env").read_bytes(), (src / "helper.env").stat().st_mode
    rsec, r = _fix_perms(tmp_path, src)
    assert r.returncode == 0, r.stdout + r.stderr
    assert set(names(rsec / "helper.env")) == {"SUPABASE_PUBLISHABLE_KEY", "SUPABASE_HELPER_EMAIL",
                                               "SUPABASE_HELPER_PASSWORD"}
    assert stat.S_IMODE(rsec.stat().st_mode) == 0o700 and [p.name for p in rsec.iterdir()] == ["helper.env"]
    owners = tmp_path / "home" / "Projects" / "kaibot-secrets" / "helper.env"
    assert (owners.read_bytes(), owners.stat().st_mode) == before


def test_fix_perms_says_so_and_fails_when_the_helper_file_is_refused(tmp_path):
    src = helper_source(tmp_path, f"SUPABASE_SERVICE_KEY={SERVICE}\n")
    rsec, r = _fix_perms(tmp_path, src)
    assert r.returncode == 1 and "service key" in r.stderr and not (rsec / "helper.env").exists()
    assert "readable by the group" in r.stdout  # the stores were still opened to the backup


def test_the_daemon_install_writes_it_too_and_goes_on_without_it():
    src = Path(SCRIPT).read_text()
    body = src[src.index("daemon_install() {"):]
    body = body[:body.index("\n}\n")]
    assert "runner_helper_env" in body and body.index("runner_helper_env") < body.index("launchctl bootstrap system")
    assert "helper.env" in ric.SECRET_FILES  # the owner's own file stays unreadable to the runner
