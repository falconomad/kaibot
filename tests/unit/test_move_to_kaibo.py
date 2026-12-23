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
import datetime, json, os, plistlib, subprocess, sys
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
    if label == "com.kaibot.engine": start(name, a[2])
elif a[0] == "bootout":
    if name.endswith("com.kaibot.engine"): engines.write_text("")
    (jobs / name).unlink(missing_ok=True); note(f"bootout {name}")
elif a[0] == "kill" and (F / "stuck").exists(): note("did not stop")
elif a[0] == "kill":
    name = a[2].replace("/", "_"); engines.write_text("")
    (jobs / name).write_text((jobs / name).read_text().replace("running", "loaded")); note("engine stopped")
elif a[0] == "kickstart":
    if not (jobs / name).read_text().startswith("running"): start(name, (jobs / name).read_text().split(" ", 1)[1])
'''
FAKES = {
    "sudo": r'''#!/bin/bash
echo "sudo $*" >> "$FAKE/calls"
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


def test_a_closed_window_puts_everything_back(mac):
    m = mac()
    (m.fake / "bad").write_text("")
    env = {**os.environ, **G, **m.env, "KAIBO_MOVE_SETTLE_S": "600"}
    p = subprocess.Popen(["bash", str(m.e0 / "scripts/move_to_kaibo.sh"), "--go"], cwd=m.home, env=env,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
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
    p.kill()
    p.communicate()
    assert m.move("--undo").returncode == 0
    m.back()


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
