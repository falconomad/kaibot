"""scripts/move_to_kaibo.sh: one folder called kaibo (docs/ops/one_kaibo_folder.md), on a Mac made of a temporary home.

launchctl, sudo, ps, lsof, uname, `chmod +a` and `python -m venv` are stand-ins; git, release.sh, service.sh,
run_engine.sh --prepare, engine_guard.sh, the launchd plists (written by the real installers) and auto_release.py's
rules are the real ones. The stand-in launchd plays the engine and notes it when two would run. The power fails at
every step (kill -9), forwards and backwards, and the same command is run again."""

from __future__ import annotations

import http.server
import os
import plistlib
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
pytestmark = pytest.mark.skipif(shutil.which("bash") is None or shutil.which("git") is None, reason="needs bash, git")
SECRET = "do-not-print-" + "me-7741"
TAG = "rel-20261224-1"
FORWARD = ["plan", "half-stopped", "stopped", "engine", "runner", "phone", "links", "half-venv", "venv", "plist",
           "started", "healthy", "others"]
BACK = ["u-stopped", "u-venv", "u-folders", "u-engine", "u-plist", "started"]
G = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@x", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@x",
     "GIT_CONFIG_GLOBAL": "/dev/null"}

LAUNCHCTL = r'''#!{py}
"""launchd: one file per loaded job. Loading or kickstarting the engine starts it, unless one runs (then: noted)."""
import datetime, json, os, plistlib, subprocess, sys, time
from pathlib import Path
F = Path(os.environ["FAKE"]); jobs = F / "jobs"; engines = F / "engines"
def note(s):
    with open(F / "calls", "a") as f: f.write(s + "\n")
def start(name, plist):
    d = plistlib.loads(Path(plist).read_bytes()); wd = Path(d["WorkingDirectory"]); env = d["EnvironmentVariables"]
    if engines.read_text().strip():
        with open(F / "two", "a") as f: f.write(f"{wd}\n")
    if not (wd / "scripts/service_run.sh").exists() or not (wd / ".venv/bin/python").exists():
        return
    if (F / "mute").exists():  # it runs, and says nothing: no heartbeat, no lease
        engines.write_text(f"4242 {wd}/.venv/bin/python -m kaibot.engine\n")
        (jobs / name).write_text(f"running {plist}"); return
    log = open(Path(env["KAIBOT_LOG_DIR"]) / "engine.log", "a")
    if str(wd) in (F / "bad").read_text().splitlines():
        log.write("service engine exited with code 1: launchd starts it again\n"); return
    sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=wd, capture_output=True, text=True).stdout.strip()
    tag = (wd / "data/RELEASE").read_text().strip()
    (wd / "data/live").mkdir(parents=True, exist_ok=True)
    (wd / "data/live/running_commit").write_text(sha + "\n")
    (wd / "data/live/running_release").write_text(f"{tag}@{sha[:7]} x\n")
    (wd / "data/live/watchdog.pid").write_text("999999\n")
    (wd / "data/live/lease_state.json").write_text(json.dumps(
        {"state": "confirmed", "epoch": 1, "ts": datetime.datetime.now(datetime.UTC).isoformat()}))
    log.write(f"Release: {tag}@{sha[:7]}\nengine lease taken (host x)\nengine up (code {tag}@{sha[:7]}).\n")
    engines.write_text(f"4242 {wd}/.venv/bin/python -m kaibot.engine\n")
    (jobs / name).write_text(f"running {plist}")
a = sys.argv[1:]
name = a[1].replace("/", "_") if len(a) > 1 else ""
if a[0] == "print":
    if not (jobs / name).exists(): sys.exit(113)
    print("state = running" if (jobs / name).read_text().startswith("running") else "state = not running")
elif a[0] == "bootstrap":
    label = Path(a[2]).stem; name = f"{a[1]}/{label}".replace("/", "_")
    if (jobs / name).exists() or not Path(a[2]).exists() or label in (F / "refuse").read_text(): sys.exit(5)
    (jobs / name).write_text(f"loaded {a[2]}"); note(f"bootstrap {label}")
    if (F / "drops").exists() and label == "com.kaibot.auto-release":  # another job is gone again, once
        (jobs / (F / "drops").read_text()).unlink(); (F / "drops").unlink()
    if label == "com.kaibot.engine": start(name, a[2])
elif a[0] == "bootout":
    if name.endswith("com.kaibot.engine"): engines.write_text("")
    (jobs / name).unlink(missing_ok=True); note(f"bootout {name}")
elif a[0] == "kill" and (F / "stuck").exists(): note("did not stop")
elif a[0] == "kill" and (F / "slow").exists() and len(a) == 3:  # the engine needs 4 s; "running" until then
    note("told to stop")
    subprocess.Popen([sys.executable, __file__, *a, str(engines.stat().st_mtime_ns)], start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
elif a[0] == "kill" and len(a) == 4 and (time.sleep(4) or str(engines.stat().st_mtime_ns) != a[3]):
    note("stopped late: another engine by then")
elif a[0] == "kill":
    name = a[2].replace("/", "_"); engines.write_text("")
    (jobs / name).write_text((jobs / name).read_text().replace("running", "loaded")); note("engine stopped")
elif a[0] == "kickstart":
    if not (jobs / name).read_text().startswith("running"): start(name, (jobs / name).read_text().split(" ", 1)[1])
'''
FAKES = {
    "sudo": r'''#!/bin/bash
echo "sudo $*" >> "$FAKE/calls"
# the password's ticket ends with the window
if [ -n "${TICKET_ENDS:-}" ] && grep -q STOPPED "$HOME/Library/Kaibo/.move/move.log" 2>/dev/null; then
  echo "sudo: a terminal is required to read the password" >&2; exit 1; fi
while [ $# -gt 0 ]; do case "$1" in -v) exit 0 ;; -n) shift ;; -u) shift 2 ;; *) break ;; esac; done
if [ "$1" = install ]; then exec install -m 644 "${@: -2}"; fi
exec "$@"
''',
    "ps": r'''#!/bin/bash
case "$*" in
  "-axo pid=,command=") cat "$FAKE/engines" "$FAKE/ps" ;;
  *999999*) exit 1 ;;
  *) exec /bin/ps "$@" ;;
esac
''',
    "lsof": '#!/bin/bash\ncat "$FAKE/lsof"\n',
    "uname": "#!/bin/bash\necho Darwin\n",
    # keeps the Mac awake, and lsof sees where it was started
    "caffeinate": '#!/bin/bash\nprintf "p88\\nccaffeinate\\nn%s\\n" "$PWD" >> "$FAKE/lsof"\n',
    # one of two copies of the script is slow at its first cp or mkdir
    **{n: f"""#!/bin/bash
if [ "${{SLOW:-}}" = {n} ]; then : > "$FAKE/waiting"; until [ -f "$FAKE/go-on" ]; do /bin/sleep 0.05; done; fi
exec /bin/{n} "$@"
""" for n in ("cp", "mkdir")},
    # the script's and service.sh's one-second waits, shorter
    "sleep": '#!/bin/bash\ncase "$1" in 50) exec /bin/sleep 5 ;; *) exec /bin/sleep 0.02 ;; esac\n',
    "docker": "#!/bin/bash\nexit 1\n",
    "chmod": r'''#!/bin/bash
case "$1" in +a|-a) echo "acl $1 $2" >> "$FAKE/calls"; exit 0 ;; esac
exec /bin/chmod "$@"
''',
    # a quick .venv: the real one without pip, and a pip that keeps its list in the .venv
    "python3.13": r'''#!/bin/bash
[ "$1 $2" = "-m venv" ] || exec {py} "$@"
[ ! -f "$FAKE/no-venv" ] || { echo "no network"; exit 1; }
{py} -m venv --without-pip "$3" || exit 1
s="$(echo "$3"/lib/python*/site-packages)"; mkdir "$s/pip"
cat > "$s/pip/__main__.py" <<'X'
import re, sys
from pathlib import Path
f = Path(sys.prefix) / "pkgs"
if sys.argv[1] == "list": print(f.read_text() if f.exists() else "")
else:
    with open(f, "a") as out: 
        out.write("\n".join(re.findall(r"^\S+==\S+", Path(sys.argv[-1]).read_text(), re.M)) + "\n")
X
printf '#!%s\nimport runpy; runpy.run_module("pip", run_name="__main__")\n' "$PWD/$3/bin/python" > "$3/bin/pip"
chmod +x "$3/bin/pip"
''',
}


class Any(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        self.send_response(200)  # with a Date: the clock check needs no more
        self.end_headers()

    def log_message(self, *a):
        pass


@pytest.fixture(scope="module")
def api():
    srv = http.server.HTTPServer(("127.0.0.1", 0), Any)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def sh(args, cwd, env=None, **kw):
    return subprocess.run(args, cwd=cwd, env={**os.environ, **G, **(env or {})}, capture_output=True, text=True,
                          timeout=180, **kw)


def git(cwd, *args):
    return sh(["git", *args], cwd, check=True).stdout.strip()


class Mac:
    def __init__(self, tmp: Path, api: str, daemon: bool, runner: bool):
        self.home, self.fake, self.daemon, self.runner = tmp / "home", tmp / "fake", daemon, runner
        p = self.p = self.home / "Projects"
        k = self.home / "Library/Kaibo"
        self.la, self.daemons = self.home / "Library/LaunchAgents", tmp / "daemons"
        self.e0, self.e1, self.f0, self.f1 = p / "kaibot", k / "engine", p / "kaibo-phone", p / "kaibo"
        self.r0, self.r1, self.state = p / "kaibot-runner", k / "runner", k / ".move"
        self.rhome = tmp / "runner-home/Projects/kaibot-runner"  # the checkout of the runner's own user
        for d in (p, self.la, self.daemons, self.fake / "bin", self.fake / "jobs", self.home / "Library/Logs/kaibot",
                  p / "kaibot-secrets", p / "kaibot-backups"):
            d.mkdir(parents=True)
        self.env_file = p / "kaibot-secrets/.env"
        self.env_file.write_text("".join(f"{k}={SECRET}\n" for k in (
            "ALPACA_API_KEY", "ALPACA_SECRET", "FRED_API_KEY", "SUPABASE_SERVICE_KEY")))
        self.env_file.chmod(0o600)
        self.env_file.parent.chmod(0o700)
        for n in ("calls", "engines", "ps", "lsof", "bad", "refuse"):
            (self.fake / n).write_text("")
        for n, text in FAKES.items():
            (self.fake / "bin" / n).write_text(text.replace("{py}", sys.executable))
        (self.fake / "bin/launchctl").write_text(LAUNCHCTL.replace("{py}", sys.executable))
        for f in (self.fake / "bin").iterdir():
            f.chmod(0o755)
        self.env = {"HOME": str(self.home), "FAKE": str(self.fake), "PATH": f"{self.fake}/bin:{os.environ['PATH']}",
                    "KAIBO_DAEMON_DIR": str(self.daemons), "KAIBO_MOVE_NOW": "2026-12-26T12:00:00-05:00",
                    "KAIBO_MOVE_SETTLE_S": "0", "KAIBO_MOVE_POLL_S": "0.1", "KAIBO_MOVE_HEALTH_MIN": "1",
                    "GITHUB_API_URL": api, "KAIBOT_FOLLOW_MAIN": "0"}
        self.code(tmp)
        self.install()

    def code(self, tmp: Path):
        origin, work = tmp / "origin.git", tmp / "work"
        sh(["git", "init", "-q", "--bare", "-b", "main", str(origin)], tmp, check=True)
        (work / "scripts").mkdir(parents=True)
        for n in ("release.sh", "service.sh", "service_run.sh", "auto_release.py", "run_engine.sh", "engine_guard.sh",
                  "checkout_drift.sh", "backup_local.sh", "install_service.sh", "install_auto_release.sh",
                  "move_to_kaibo.sh", "move_to_kaibo_help.py"):
            shutil.copy(SCRIPTS / n, work / "scripts" / n)
        (work / "scripts/planned_stop.py").write_text("")
        (work / "scripts/runner_isolation_check.py").write_text(
            "import os, pathlib, sys\nprint('isolation', sys.argv[2])\n"
            "sys.exit(pathlib.Path(os.environ['FAKE'], 'not-isolated').exists())\n")
        (work / "src/kaibot/ingest").mkdir(parents=True)
        shutil.copy(ROOT / "src/kaibot/ingest/nyse_sessions.py", work / "src/kaibot/ingest/nyse_sessions.py")
        (work / "requirements-engine.txt").write_text("httpx2==1.0\n")
        (work / "requirements-research.txt").write_text("httpx2==1.0\npandas==9.9\n")
        (work / ".gitignore").write_text("data/\n.venv\n.build/\n__pycache__/\n")
        (work / "apps/mobile/scripts").mkdir(parents=True)
        (work / "apps/mobile/scripts/phone.sh").write_text("# refuses $HOME/Library/Kaibo\n")
        git(tmp, "init", "-q", "-b", "main", str(work))
        git(work, "add", "-A")
        git(work, "commit", "-qm", "c1")
        self.sha = git(work, "rev-parse", "HEAD")
        git(work, "tag", "-a", TAG, "-m", f"x\n\ncommit: {self.sha}\nsoak-run: 5\nsoak-seeds: 1200 (0 failed)\n")
        git(work, "commit", "-q", "--allow-empty", "-m", "c2")
        git(work, "push", "-q", str(origin), "main", "main:refs/heads/team/mobile/ios-all", "--tags")
        for d, ref in ((self.e0, TAG), (self.f0, "team/mobile/ios-all"), (self.r0, "main"), (self.rhome, "main")):
            if d == self.r0 and not self.runner or d == self.rhome and not self.daemon:
                continue
            sh(["git", "clone", "-q", str(origin), str(d)], tmp, check=True)
            git(d, "-c", "advice.detachedHead=false", "checkout", "-q", ref)
            (d / "data").mkdir()
        self.origin, self.work = origin, work

    def install(self):
        e = self.e0
        for d in ("data/live", "data/daily", "data/runner"):
            (e / d).mkdir(parents=True)
        (e / "data/RELEASE").write_text(TAG + "\n")
        (e / "data/trials.jsonl").write_text("{}\n")
        sh(["python3.13", "-m", "venv", ".venv"], e, self.env, check=True)
        (e / ".venv/pkgs").write_text("httpx2==1.0\npandas==9.9\nByHand==3\n")
        (e / ".venv/first").write_text("the one before the move\n")
        for r in (self.r0, self.rhome):
            if r.exists():
                for n in ("daily", "trials.jsonl"):
                    (r / "data" / n).symlink_to(e / "data" / n)
                (r / "data/own.json").write_text("{}")
        (self.f0 / "apps/mobile/.build").mkdir()
        (self.f0 / "apps/mobile/.build/ios.sum").write_text("x")
        sh(["bash", "scripts/install_service.sh", "--python", "--dry-run", "--out", str(self.la)], e, self.env,
           check=True)
        sh(["bash", "scripts/install_auto_release.sh", "--write-plist", str(self.la)], e, self.env, check=True)
        dirs = [(self.la, f"gui/{os.getuid()}")]
        if self.daemon or self.runner:
            home = self.rhome if self.daemon else self.r0
            t = (ROOT / "ops/runner/com.kaibot.research-runner.plist").read_text()
            t = t.replace("__REPO__", str(home)).replace("__ENGINE__", str(e))
            if self.daemon:
                t = t.replace("<dict>", "<dict><key>UserName</key><string>kaibot-runner</string>", 1)
                dirs.append((self.daemons, "system"))
            ((self.daemons if self.daemon else self.la) / "com.kaibot.research-runner.plist").write_text(t)
        for d, domain in dirs:
            for f in d.glob("*.plist"):
                sh(["launchctl", "bootstrap", domain, str(f)], e, self.env, check=True)
        self.age(e)
        self.before = self.tree()

    def age(self, engine: Path):  # the engine has been running for an hour
        old = time.time() - 3600
        os.utime(engine / "data/live/running_release", (old, old))

    def tree(self) -> dict:
        """Everything the move may touch: folders, links, plists, loaded jobs, branches."""
        out = {}
        for d in (self.p, self.home / "Library/Kaibo", self.la, self.daemons, self.rhome.parent.parent):
            for f in sorted(d.rglob("*")) if d.exists() else []:
                if {".git", "lib", "live", "__pycache__"} & set(f.parts) or self.state in (f, *f.parents):
                    continue
                if not self.daemon and ".kaibo-" in f.name:
                    continue
                out[str(f)] = os.readlink(f) if f.is_symlink() else "dir" if f.is_dir() else f.read_bytes()
        return {k: v for k, v in out.items() if not k.endswith((".kaibo-new", "Library/Kaibo"))}

    def jobs(self):
        return {f.name for f in (self.fake / "jobs").iterdir()}

    def move(self, *args, cut="", where=None, **env):
        script = where or (self.state / "bin" if (self.state / "plan").exists() else self.e0 / "scripts")
        return sh(["bash", str(script / "move_to_kaibo.sh"), *args], self.home,
                  {**self.env, "KAIBO_MOVE_CUT": cut, **env})

    def calls(self):
        return (self.fake / "calls").read_text()

    def moved(self):
        assert not (self.fake / "two").exists(), "two engines"
        assert not self.e0.exists() and not self.f0.exists() and not self.r0.exists()
        assert (self.e1 / "data/trials.jsonl").read_text() == "{}\n"
        assert git(self.e1, "rev-parse", "HEAD") == self.sha
        assert (self.fake / "engines").read_text().split()[1] == f"{self.e1}/.venv/bin/python"
        assert not (self.e1 / ".venv/first").exists() and (self.state / "venv-old/first").exists()
        assert str(self.e1) in (self.e1 / ".venv/bin/pip").read_text().splitlines()[0]
        for f in [*self.la.glob("*.plist"), *self.daemons.glob("*.plist")]:
            t = f.read_text()
            plistlib.loads(t.encode())
            assert not re.search(r"Projects/(kaibot|kaibo-phone)[/<:]", t), f
            assert "kaibot-secrets/.env" in t or "research-runner" in f.name
        assert {f.name for f in self.la.glob("*.plist")} == {Path(k).name for k in self.before
                                                              if Path(k).parent == self.la}
        assert len(self.jobs()) == len(list(self.la.glob("*.plist"))) + len(list(self.daemons.glob("*.plist")))
        for r in (self.r1, self.rhome):
            if r.exists():
                assert os.readlink(r / "data/daily") == str(self.e1 / "data/daily") and (r / "data/own.json").exists()
        assert git(self.f1, "rev-parse", "--abbrev-ref", "HEAD") == "main"
        assert not (self.f1 / "apps/mobile/.build/ios.sum").exists()
        self.private()

    def back(self):
        assert not (self.fake / "two").exists(), "two engines"
        now = self.tree()
        assert {k for k in now if now[k] != self.before.get(k)} | (set(self.before) - set(now)) <= {
            str(self.f0 / "apps/mobile/.build/ios.sum")}
        assert (self.e0 / ".venv/first").exists()
        assert (self.fake / "engines").read_text().split()[1] == f"{self.e0}/.venv/bin/python"
        assert len(self.jobs()) == len(list(self.la.glob("*.plist"))) + len(list(self.daemons.glob("*.plist")))
        assert git(self.f0, "rev-parse", "--abbrev-ref", "HEAD") == "team/mobile/ios-all"
        assert self.calls().count("acl +a") <= self.calls().count("acl -a") or not self.daemon
        self.private()

    def private(self):
        assert SECRET not in (self.state / "move.log").read_text()
        assert self.env_file.read_text().count(SECRET) == 4 and (self.p / "kaibot-backups").is_dir()


@pytest.fixture
def mac(tmp_path, api):
    return lambda daemon=True, runner=False: Mac(tmp_path, api, daemon, runner)


@pytest.mark.parametrize("daemon,runner", [(True, False), (True, True), (False, True), (False, False)])
def test_the_move_and_the_way_back(mac, daemon, runner):
    m = mac(daemon, runner)
    r = m.move()
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Nothing speaks against it" in r.stdout and m.tree() == m.before and not m.state.exists()
    r = m.move("--go")
    assert r.returncode == 0, r.stdout + r.stderr
    m.moved()
    assert "byhand" in r.stdout and "pandas" in (m.e1 / ".venv/pkgs").read_text()  # what was beyond the engine's list
    if daemon:
        assert "acl +a user:kaibot-runner allow search" in m.calls() and f"isolation {m.e1}" in r.stdout
    calls = m.calls().split("bootout")[-1]
    assert calls.index("bootstrap com.kaibot.engine") < calls.index("bootstrap com.kaibot.daily")
    assert m.move("--go").stdout == "The move is done already.\n"
    assert m.move("--undo", KAIBO_MOVE_NOW="2026-12-28T11:00:00-05:00").returncode == 2  # a session: not now
    m.moved()
    r = m.move("--undo")
    assert r.returncode == 0, r.stdout + r.stderr
    m.back()
    assert SECRET not in r.stdout + r.stderr
    r = m.move("--go")  # and once more after that
    assert r.returncode == 2 and "waiting until its start has settled" in r.stdout
    m.age(m.e0)
    r = m.move("--go")
    assert r.returncode == 0, r.stdout + r.stderr
    m.moved()


@pytest.mark.parametrize("again", ["--go", "--undo"])
@pytest.mark.parametrize("cut", FORWARD)
def test_cut_off_at_any_step_the_next_run_finishes_or_goes_back(mac, cut, again):
    m = mac(True, cut in ("runner", "links"))
    r = m.move("--go", cut=cut)
    assert r.returncode == -9, r.stdout + r.stderr
    if FORWARD.index("stopped") <= FORWARD.index(cut) <= FORWARD.index("venv"):  # a restart of the Mac starts nothing
        assert not list(m.la.glob("com.kaibot*.plist")) and not list(m.daemons.glob("*.plist")) and not m.jobs()
    assert m.move().returncode == 2  # --check says that a move was cut off
    r = m.move(again)
    assert r.returncode == 0, r.stdout + r.stderr
    m.moved() if again == "--go" else m.back()


@pytest.mark.parametrize("cut", BACK)
def test_going_back_cut_off_at_any_step_is_finished_by_the_next_run(mac, cut):
    m = mac()
    assert m.move("--go").returncode == 0
    assert m.move("--undo", cut=cut).returncode == -9
    r = m.move("--go")  # even with the wrong command it finishes going back, and does not turn round
    assert "finishing that" in r.stdout and "Everything is back" in r.stdout, r.stdout + r.stderr
    m.back()


def break_it(m, what):
    f = m.fake
    if what == "the engine does not stop":
        (f / "stuck").write_text("")
    if what == "the engine does not start":
        (f / "bad").write_text(f"{m.e1}\n")
    elif what == "no packages":
        (f / "no-venv").write_text("")
    elif what == "the runner's user reaches too much":
        (f / "not-isolated").write_text("")
    elif what == "launchd refuses a job":
        (f / "refuse").write_text("com.kaibot.collect-alt")
    elif what == "a program still works there":
        (f / "lsof").write_text(f"p77\ncpython3.13\nn{m.e0}/data\n")


@pytest.mark.parametrize("what,rc", [("the engine does not start", 1), ("no packages", 1),
                                     ("the runner's user reaches too much", 1), ("launchd refuses a job", 3),
                                     ("a program still works there", 1),
                                     ("the engine does not stop", 1)])
def test_a_step_that_fails_puts_everything_back(mac, what, rc):
    m = mac()
    break_it(m, what)
    r = m.move("--go")
    assert r.returncode == rc, r.stdout + r.stderr
    assert "Putting everything back" in r.stdout and not m.e1.exists() and m.e0.exists() and m.f0.exists()
    if rc == 1:
        assert "LOOK NOW" not in r.stdout
        m.back()
        return
    assert "LOOK NOW" in r.stdout  # it says so, and once the cause is gone the same command finishes
    (m.fake / "refuse").write_text("")
    assert m.move("--undo").returncode == 0
    m.back()


@pytest.mark.parametrize("how", ["HUP", "INT", "KILL"])
def test_an_engine_that_is_still_stopping_is_not_taken_for_a_running_one(mac, how):
    """Cut off just after the engine was told to stop: launchd says "running" for 4 s more, then it is out for good."""
    m = mac()
    (m.fake / "slow").write_text("")
    p = subprocess.Popen(["bash", str(m.e0 / "scripts/move_to_kaibo.sh"), "--go"], cwd=m.home,
                         env={**os.environ, **G, **m.env}, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                         start_new_session=True)
    for _ in range(1200):
        if "told to stop" in m.calls():
            break
        time.sleep(0.05)
    os.killpg(p.pid, getattr(signal, f"SIG{how}"))  # the window's: this script and service.sh
    out = p.communicate(timeout=120)[0]
    if how == "KILL":
        r = m.move("--undo")
        assert r.returncode == 0, r.stdout + r.stderr
    else:
        assert p.returncode == 1, out + (m.state / "move.log").read_text()
    log = (m.state / "move.log").read_text()
    assert "the engine is healthy" in log and "Everything is back" in log.splitlines()[-1], log
    time.sleep(5)  # nothing stops it afterwards
    calls = m.calls()
    assert calls.index("engine stopped") < calls.rindex("bootstrap com.kaibot.engine") and "stopped late" not in calls
    m.back()
    r = m.move("--undo")
    assert r.returncode == 2 and "Nothing to undo" in r.stdout and not (m.state / "stop-asked").exists()


@pytest.mark.parametrize("cut", ["", "started"])
def test_an_engine_that_runs_without_a_heartbeat_is_never_called_back(mac, cut):
    """The way back starts the engine, and it runs but gives no sign of life: every --undo says so until it does."""
    m = mac()
    short = {"KAIBO_MOVE_HEALTH_MIN": "0"}
    (m.fake / "mute").write_text("")
    r = m.move("--go", **short)
    assert r.returncode == 3 and "LOOK NOW" in r.stdout, r.stdout + r.stderr
    if cut:  # the power fails while it waits for the heartbeat
        m.move("--undo", cut=cut, **short)
    for _ in range(2):
        r = m.move("--undo", **short)
        assert r.returncode == 3 and "LOOK NOW" in r.stdout, r.stdout + r.stderr
        assert "Everything is back" not in r.stdout and "Nothing to undo" not in r.stdout
    (m.fake / "mute").unlink()
    r = m.move("--undo")
    assert r.returncode == 0 and "the engine is healthy" in r.stdout and "Everything is back" in r.stdout, r.stdout
    assert not (m.state / "unproven").exists()
    m.back()


def test_a_closed_window_puts_everything_back(mac):
    m = mac()
    (m.fake / "bad").write_text("")
    env = {**os.environ, **G, **m.env, "KAIBO_MOVE_SETTLE_S": "600"}
    p = subprocess.Popen(["bash", str(m.e0 / "scripts/move_to_kaibo.sh"), "--go"], cwd=m.home, env=env,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True)
    for _ in range(600):
        if str(m.e1) in (m.fake / "engines").read_text():
            break
        time.sleep(0.1)
    # the settle time of the way back is this run's too: end it once the first engine is up
    p.terminate()
    for _ in range(600):
        if str(m.e0) in (m.fake / "engines").read_text():
            break
        time.sleep(0.1)
    os.killpg(p.pid, signal.SIGKILL)  # with the program it was waiting for, which holds the lock too
    p.communicate()
    assert m.move("--undo").returncode == 0
    m.back()


@pytest.mark.parametrize("cut", FORWARD)
def test_a_window_closed_at_any_step_brings_the_engine_back_without_the_password(mac, cut):
    """The sudo ticket is gone with the window: the engine is back all the same, and one --undo does the rest."""
    m = mac()
    r = m.move("--go", cut=f"{cut}:hup", TICKET_ENDS="1")
    log = (m.state / "move.log").read_text()
    assert r.returncode == 3 or cut == "plan" and r.returncode in (1, 3), r.stdout + r.stderr + log
    assert "the window was closed" in log and "the window was closed" not in r.stdout
    assert not (m.fake / "two").exists() and m.e0.exists() and m.f0.exists() and not m.e1.exists()
    assert (m.fake / "engines").read_text().split()[1] == f"{m.e0}/.venv/bin/python"
    gui = {f"gui_{os.getuid()}_{f.stem}" for f in m.la.glob("*.plist")}
    assert gui <= m.jobs() and len(gui) > 2
    if r.returncode == 3:
        assert f"the engine runs from {m.e0} as before" in log and "--undo" in log.splitlines()[-1]
        before = m.calls().count("engine stopped")
        r = m.move("--undo")
        assert r.returncode == 0, r.stdout + r.stderr
        assert m.calls().count("engine stopped") == before  # the engine was left alone
    m.back()


@pytest.mark.parametrize("what", ["empty folder", "folder with a file", "link", "phone", "venv", "plist", "setting"])
def test_an_undo_that_cannot_work_is_refused_with_the_engine_still_running(mac, what):
    m = mac()
    assert m.move("--go").returncode == 0
    kept = m.fake.parent / "kept"
    if what in ("empty folder", "folder with a file"):
        m.e0.mkdir()
        if what != "empty folder":
            (m.e0 / "note").write_text("x")
    elif what == "link":
        m.e0.symlink_to(m.fake)
    elif what == "phone":
        m.f0.mkdir()
    elif what == "venv":
        (m.state / "venv-old").rename(kept)
    elif what == "plist":
        (m.state / "plists/com.kaibot.daily.plist").rename(kept)
    else:
        kept.write_text(m.env_file.read_text())
        with open(m.env_file, "a") as f:
            f.write(f"KAIBOT_DAILY_DATA={m.e1}/data\n")
    tree, jobs, calls = m.tree(), m.jobs(), m.calls()
    r = m.move("--undo")
    assert r.returncode == 2 and "Refused" in r.stdout, r.stdout + r.stderr
    assert m.tree() == tree and m.jobs() == jobs and m.calls() == calls
    assert (m.fake / "engines").read_text().split()[1] == f"{m.e1}/.venv/bin/python"
    if what in ("empty folder", "folder with a file"):
        shutil.rmtree(m.e0)
    elif what == "link":
        m.e0.unlink()
    elif what == "phone":
        m.f0.rmdir()
    else:
        kept.rename({"venv": m.state / "venv-old", "plist": m.state / "plists/com.kaibot.daily.plist",
                     "setting": m.env_file}[what])
    r = m.move("--undo")
    assert r.returncode == 0, r.stdout + r.stderr
    m.back()


@pytest.mark.parametrize("cut", ["half-stopped", "engine", "started", "u-stopped"])
def test_a_folder_put_in_the_way_while_it_was_cut_off_can_be_recovered_from(mac, cut):
    m = mac()
    if cut.startswith("u-"):
        assert m.move("--go").returncode == 0
    assert m.move("--undo" if cut.startswith("u-") else "--go", cut=cut).returncode == -9
    way = m.e1 if cut == "half-stopped" else m.e0
    way.mkdir()
    (way / "note").write_text("x")
    if way == m.e0:
        r = m.move("--undo")
        assert r.returncode in (2, 3) and f"{m.e0} is in the way" in r.stdout, r.stdout + r.stderr
        shutil.rmtree(way)
    r = m.move("--undo")
    assert r.returncode == 0, r.stdout + r.stderr
    if way == m.e1:  # not ours: it stays
        shutil.rmtree(way)
    m.back()


@pytest.mark.parametrize("slow", ["cp", "mkdir"])
def test_of_two_copies_at_the_same_time_one_moves(mac, slow):
    m = mac()
    first = {f.name: f.read_bytes() for f in m.la.glob("*.plist")}
    p = subprocess.Popen(["bash", str(m.e0 / "scripts/move_to_kaibo.sh"), "--go"], cwd=m.home,
                         env={**os.environ, **G, **m.env, "SLOW": slow}, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True)
    try:
        for _ in range(600):
            if (m.fake / "waiting").exists():
                break
            time.sleep(0.05)
        r = m.move("--go", where=m.e0 / "scripts")
    finally:
        (m.fake / "go-on").write_text("")
        out = p.communicate(timeout=120)[0]
    assert sorted([r.returncode, p.returncode]) == [0, 2], r.stdout + r.stderr + out
    assert "already" in r.stdout + out or "just now" in r.stdout + out
    m.moved()
    assert {f.name: f.read_bytes() for f in (m.state / "plists").iterdir()} == first
    assert m.move("--undo").returncode == 0
    m.back()


def test_a_job_that_is_gone_again_is_never_done(mac):
    m = mac()
    (m.fake / "drops").write_text(f"gui_{os.getuid()}_com.kaibot.daily")
    r = m.move("--go")
    assert r.returncode == 1 and "com.kaibot.daily is not loaded" in r.stdout and "Done" not in r.stdout, r.stdout
    m.back()


def test_started_inside_the_engines_folder_it_does_not_stop_itself(mac):
    m = mac()
    r = sh(["caffeinate"], m.e0, m.env)  # `caffeinate ./scripts/move_to_kaibo.sh` by hand: no file is open in it
    r = sh(["bash", "scripts/move_to_kaibo.sh", "--go"], m.e0, m.env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (m.fake / "lsof").read_text().endswith("ccaffeinate\nn/\n")
    m.moved()


@pytest.mark.parametrize("name,stray", [("Python", True), ("python3.1", True), ("xcodebuil", True), ("git", True),
                                        ("caffeinat", False), ("bash", False), ("Terminal", False)])
def test_names_that_lsof_shortens_are_still_known(mac, name, stray):
    m = mac(False)
    (m.fake / "lsof").write_text(f"p77\nc{name}\nn{m.e0}/data\n")
    r = sh([sys.executable, str(SCRIPTS / "move_to_kaibo_help.py"), "strays", str(m.e0)], m.home, m.env)
    assert (r.returncode == 1) is stray, r.stdout + r.stderr


@pytest.mark.parametrize("how", ["path", "link", "capitals", "quoted"])
def test_a_setting_that_is_a_path_into_a_folder_that_moves_is_a_reason_to_refuse(mac, how):
    m = mac()
    link = m.fake.parent / "store"
    link.symlink_to(m.e0 / "data")
    v = {"path": f"{m.e0}/data", "link": link, "capitals": f"{m.home}/projects/Kaibot/data",
         "quoted": f'"{m.e0}/data"  # mine'}[how]
    text = m.env_file.read_text()
    m.env_file.write_text(text + f"# KAIBOT_TRIALS_FILE={m.e0}/x\nKAIBOT_DATA_DIR={m.p}/kaibot-secrets/x\n"
                                 f"KAIBOT_DAILY_DATA={v}\n")
    r = m.move("--go")
    assert r.returncode == 2 and "the setting KAIBOT_DAILY_DATA" in r.stdout, r.stdout + r.stderr
    assert "KAIBOT_TRIALS" not in r.stdout and "KAIBOT_DATA_DIR" not in r.stdout and SECRET not in r.stdout + r.stderr
    assert m.tree() == {**m.before, str(m.env_file): m.env_file.read_bytes()} and not m.state.exists()


def test_a_nul_in_a_path_of_the_settings_is_a_reason_and_no_traceback(mac):
    m = mac()
    m.env_file.write_text(m.env_file.read_text() + f"KAIBOT_DAILY_DATA={m.e0}/da\0ta\nKAIBOT_NOTE=a\0b\n")
    r = m.move("--go")
    assert r.returncode == 2 and "the setting KAIBOT_DAILY_DATA" in r.stdout and "NUL" in r.stdout, r.stdout + r.stderr
    assert "Traceback" not in r.stdout + r.stderr and "KAIBOT_NOTE" not in r.stdout and not m.state.exists()


def test_a_setting_that_turns_up_during_the_move_is_never_done(mac):
    m = mac()
    text = m.env_file.read_text()
    assert m.move("--go", cut="healthy").returncode == -9
    m.env_file.write_text(text + f"KAIBOT_DAILY_DATA={m.e0}/data\n")
    r = m.move("--go")
    assert r.returncode == 1 and "the setting KAIBOT_DAILY_DATA" in r.stdout and "Done" not in r.stdout, r.stdout
    m.env_file.write_text(text)
    m.back()


@pytest.mark.parametrize("again", ["--go", "--undo"])
@pytest.mark.parametrize("cut", ["plan", "half-stopped", "stopped", "engine", "half-venv", "started", "others",
                                 "u-stopped", "u-venv", "u-folders", "u-plist"])
def test_an_empty_note_after_a_power_cut_is_recovered_from(mac, cut, again):
    m = mac()
    if cut.startswith("u-"):
        assert m.move("--go").returncode == 0
    assert m.move("--undo" if cut.startswith("u-") else "--go", cut=cut).returncode == -9
    (m.state / "phase").write_text("")
    r = m.move(again)
    if cut == "plan" and again == "--undo":  # nothing was touched yet
        assert r.returncode == 2 and "Nothing to undo" in r.stdout
        m.back()
        return
    assert r.returncode == 0, r.stdout + r.stderr
    m.moved() if again == "--go" else m.back()


def test_every_reason_to_refuse_is_said_and_nothing_changes(mac):
    m = mac(True, True)
    (m.e0 / "scripts/release.sh").write_text((SCRIPTS / "release.sh").read_text() + "# edited\n")
    git(m.f0, "commit", "-q", "--allow-empty", "-m", "only here")
    (m.r0 / "note.txt").write_text("x")
    git(m.r0, "stash", "-q", "-u")
    m.f1.mkdir()
    (m.fake / "ps").write_text("55 /bin/bash ./scripts/phone.sh iphone\n56 python scripts/fetch_history.py\n")
    (m.la / "org.other.plist").write_text((m.la / "com.kaibot.daily.plist").read_text())
    jobs = m.fake / "jobs"
    (jobs / "system_com.kaibot.research-runner").write_text("running x")
    (jobs / f"gui_{os.getuid()}_com.kaibot.daily").write_text("running x")
    (m.e0 / "data/auto_release").mkdir()
    before = m.tree()
    hold = "import fcntl,sys,time\nfor p in sys.argv[1:]: f=open(p,'w'); fcntl.flock(f,2); globals()[p]=f\n" \
           "print('held',flush=True); time.sleep(60)"
    locks = [str(m.e0 / "data" / n) for n in ("fetch_daily.lock", "auto_release/lock")]
    p = subprocess.Popen([sys.executable, "-c", hold, *locks], stdout=subprocess.PIPE, text=True)
    try:
        p.stdout.readline()
        r = m.move("--go", KAIBO_MOVE_NOW="2026-12-28T08:45:00-05:00")
    finally:
        p.kill()
        p.communicate()
    assert r.returncode == 2
    for s in ("not committed", "1 commit(s) that are not on GitHub", "stashed changes", f"{m.f1} exists already",
              "a phone build", "fetch_history.py", "org.other.plist", "a research job is running",
              "com.kaibot.daily is working", "a data fetch is running", "a release install is running", "the time:"):
        assert s in r.stdout, s + "\n" + r.stdout
    for lk in locks:
        before[lk] = b""
    assert m.tree() == before and not m.state.exists()


@pytest.mark.parametrize("now,ok", [("2026-12-26T12:00:00-05:00", True), ("2026-12-28T17:00:00-05:00", True),
                                    ("2026-12-28T20:00:00-05:00", False), ("2026-12-28T09:10:00-05:00", False),
                                    ("2026-12-28T15:50:00-05:00", False), ("2026-12-24T13:05:00-05:00", False)])
def test_only_when_the_market_is_closed_for_long_enough(monkeypatch, api, now, ok):
    r = sh([sys.executable, str(SCRIPTS / "move_to_kaibo_help.py"), "window"], ROOT,
           {"KAIBO_MOVE_NOW": now, "GITHUB_API_URL": api})
    assert (r.returncode == 0) is ok, r.stdout + r.stderr


def test_a_stopped_engine_or_an_old_release_is_a_reason_to_refuse(mac):
    m = mac()
    sh(["launchctl", "kill", "SIGINT", f"gui/{os.getuid()}/com.kaibot.engine"], m.home, m.env, check=True)
    (m.e0 / "scripts/auto_release.py").write_text(
        (m.e0 / "scripts/auto_release.py").read_text().replace("Library/Kaibo", "Library/x"))
    r = m.move("--go", where=SCRIPTS)
    assert r.returncode == 2 and "not running steadily" in r.stdout and "does not know the new folders" in r.stdout


def test_a_rename_never_copies_and_never_lands_inside_a_folder(tmp_path, monkeypatch):
    sys.path.insert(0, str(SCRIPTS))
    import move_to_kaibo_help as h

    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    assert h.rename(a, b) == 1 and a.is_dir() and not list(b.iterdir())
    b.rmdir()

    def other_volume(*_):
        raise OSError(18, "Cross-device link")

    monkeypatch.setattr(h.os, "rename", other_volume)
    assert h.rename(a, b) == 1 and a.is_dir() and not b.exists()
    monkeypatch.undo()
    assert h.rename(a, b) == 0 and h.rename(a, b) == 0  # a second time: done already


def test_whole_folder_names_only():
    sys.path.insert(0, str(SCRIPTS))
    import move_to_kaibo_help as h

    pair = [("/h/Projects/kaibot", "/h/Library/Kaibo/engine")]
    for same in ("/h/Projects/kaibot-secrets/.env", "/h/Projects/kaibot-runner", "/h/Projects/kaibot.old"):
        assert h.swap(same, pair) == same
    assert h.swap("/h/Projects/kaibot/x:/h/Projects/kaibot<", pair) == \
        "/h/Library/Kaibo/engine/x:/h/Library/Kaibo/engine<"


def test_the_script_uses_nothing_newer_than_bash_3_2():
    text = (SCRIPTS / "move_to_kaibo.sh").read_text()
    code = "\n".join(ln.split(" #")[0] for ln in text.splitlines() if not ln.lstrip().startswith("#"))
    for new in (r"\$\{\w+(,,|\^\^|@)", r"declare -A|local -A|local -n", r"\bmapfile\b|\breadarray\b", r"&>>", r"\|&",
                r"\bcoproc\b", r"wait -n", r";;&|;&", r"\$\{\w+: -", r"printf -v \w+\[", r"\$EPOCH", r"date -d|sed -i",
                r"readlink -f|stat -c"):
        assert not re.search(new, code), new
