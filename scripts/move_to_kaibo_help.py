"""The checks and the exact file work of scripts/move_to_kaibo.sh (docs/ops/one_kaibo_folder.md). Not for hand use.

    move_to_kaibo_help.py check                     every reason to refuse the move, and the plan (read-only)
    move_to_kaibo_help.py window|busy               one reason per line; nothing when the move may go on
    move_to_kaibo_help.py rename OLD NEW            os.rename only: across volumes it fails, it never copies
    move_to_kaibo_help.py relink FOLDER A=B ...     links in FOLDER, FOLDER/data/* that point into A now point into B
    move_to_kaibo_help.py plist IN OUT A=B ...      a launchd plist with those folders renamed
    move_to_kaibo_help.py value FILE KEY[.KEY]      one string of a plist
    move_to_kaibo_help.py strays FOLDER ...         programs still working in these folders
    move_to_kaibo_help.py stale FOLDER ...          settings of the engine that are a path into one of these folders
    move_to_kaibo_help.py put FILE                  stdin to FILE, on the disk before it returns: never half a file
    move_to_kaibo_help.py healthy ENGINE LOG OFFSET SINCE   0 healthy, 1 the start failed, 2 not yet

Stdlib only, Python 3.11+. The engine's settings file (.env) is read by `stale` only; it says
names, never a value. Times, locks, the lease and the start lines are judged by the
functions of auto_release.py (beside this file), so a move and a release install follow the same rules.
"""

from __future__ import annotations

import fcntl
import os
import plistlib
import re
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

LABEL = "com.kaibot."
ENGINE, RUNNER = "com.kaibot.engine", "com.kaibot.research-runner"
MOVE_MIN = 90  # the whole move and an undo must fit before the window closes
FREE_GB = 5
# lsof on macOS may cut a name after 9 letters. caffeinate is not here: it only keeps the Mac awake and opens no file.
WORKERS = re.compile(r"^(python[\d.]*|git|node|npm|pip[\d.]*|ruby|java|xcodebuild?|clang)$", re.I)
BUILDS = re.compile(r"phone\.sh|xcodebuild|gradlew|GradleDaemon|pod install|Xcode\.app/Contents/MacOS/Xcode|"
                    r"Android Studio\.app/Contents/MacOS/studio")


def home() -> Path:
    return Path(os.environ["HOME"])


def places() -> dict[str, tuple[Path, Path]]:
    h = home()
    return {"engine": (h / "Projects/kaibot", h / "Library/Kaibo/engine"),
            "runner": (h / "Projects/kaibot-runner", h / "Library/Kaibo/runner"),
            "phone": (h / "Projects/kaibo-phone", h / "Projects/kaibo")}


def daemon_plist() -> Path:
    return Path(os.environ.get("KAIBO_DAEMON_DIR") or "/Library/LaunchDaemons") / f"{RUNNER}.plist"


def ar():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import auto_release

    return auto_release


def run(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=120,
                              env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"})
    except (OSError, subprocess.SubprocessError) as e:
        return subprocess.CompletedProcess(args, 127, "", str(e))


def git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return run("git", "-c", "maintenance.auto=false", "-c", "gc.auto=0", "-C", str(repo), *args)


def job_state(target: str) -> str:
    """running, loaded or absent."""
    p = run("launchctl", "print", target)
    return "absent" if p.returncode else "running" if "state = running" in p.stdout else "loaded"


def plist(path: Path) -> dict:
    try:
        return plistlib.loads(path.read_bytes())
    except Exception:
        return {}


def swap(text: str, pairs: list[tuple[str, str]]) -> str:
    """Whole folder names only: ~/Projects/kaibot never matches inside ~/Projects/kaibot-secrets."""
    for a, b in pairs:
        text = re.sub(re.escape(a) + r"(?=[/<:]|$)", lambda _, b=b: b, text)
    return text


def agents(froms: list[Path]) -> list[Path]:
    """The launchd agents whose plist names one of the folders that move."""
    mark = [(str(p), "\0") for p in froms]
    found = []
    for p in sorted((home() / "Library/LaunchAgents").glob("*.plist")):
        t = p.read_bytes().decode("utf-8", "replace")
        if swap(t, mark) != t:
            found.append(p)
    return found


# ---------------------------------------------------------------------------------------------- reasons to refuse
def inside(path: str, folder: Path) -> bool:
    """`path` is in `folder`, also through a link or with other capitals (a Mac's disk does not tell them apart)."""
    for p in {os.path.normpath(path), os.path.realpath(path)}:
        for q in [Path(p), *Path(p).parents]:
            if str(q).lower() in (str(folder).lower(), os.path.realpath(folder).lower()):
                return True
            try:
                if os.path.samefile(q, folder):
                    return True
            except OSError:
                pass
    return False


def stale(folders: list[Path]) -> list[str]:
    """Settings in the engine's .env that are a path into one of `folders`: after the rename the engine would still
    start healthy and find no data there. Only the name of such a setting is said."""
    eng = plist(home() / f"Library/LaunchAgents/{ENGINE}.plist").get("EnvironmentVariables") or {}
    f = Path(eng.get("KAIBOT_ENV_FILE") or home() / "Projects/kaibot-secrets/.env")
    try:
        lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as e:
        return [f"the engine's settings file could not be read ({type(e).__name__})"]
    out = []
    for ln in lines:  # read as engine/config.py load_env_file and service_run.sh do
        m = re.match(r"\s*(?:export\s+)?(\w+)\s*=(.*)", ln)
        v = m.group(2).split(" #")[0].strip().strip("\"'") if m else ""
        if v.startswith("/") and "\0" in v:
            out.append(f"the setting {m.group(1)} in the engine's .env is a path with an unreadable character (NUL) in "
                       "it: write that line again or delete it")
            continue
        hit = next((d for d in folders if v.startswith("/") and inside(v, d)), None)
        if m and hit:
            out.append(f"the setting {m.group(1)} in the engine's .env is a path into {hit}: "
                       "change or delete that line")
    return out


def window() -> list[str]:
    a = ar()
    fake = os.environ.get("KAIBO_MOVE_NOW")  # tests: an ISO time with its offset
    now = datetime.fromisoformat(fake) if fake else datetime.now(UTC)
    out = []
    ok, why = a.window(now)
    if not ok or not a.fits(now, MOVE_MIN):
        nxt = a.next_opening(now, MOVE_MIN)
        out.append(f"the time: {why if not ok else f'less than {MOVE_MIN} minutes left of {why}'} "
                   f"({a.et_text(now)}); possible from {a.et_text(nxt) if nxt else 'not in 9 days'}")
    skew = a.clock_skew_s()
    if skew is None:
        out.append("GitHub did not answer, so this Mac's clock could not be checked")
    elif abs(skew) > a.MAX_SKEW_S:
        out.append(f"this Mac's clock is {abs(skew):.0f} s off")
    return out


def busy(engine: Path, labels: list[str]) -> list[str]:
    """Work that a move would cut off."""
    a, uid, out = ar(), os.getuid(), []
    for lb in labels:
        if lb != ENGINE and job_state(f"gui/{uid}/{lb}") == "running":
            out.append(f"{lb} is working right now: wait until it has finished")
    if job_state(f"system/{RUNNER}") == "running":
        out.append("a research job is running: wait until it has finished")
    for f, what in ((a.STATE + "/lock", "a release install"), (a.FETCH_LOCK, "a data fetch"),
                    ("data/runner/runner.lock", "a research job")):
        try:
            if a.lock_busy(engine / f):
                out.append(f"{what} is running ({f})")
        except OSError as e:
            out.append(f"{f} could not be read ({type(e).__name__})")
    ps = run("ps", "-axo", "pid=,command=").stdout
    for ln in ps.splitlines():
        if re.search(r"scripts/(fetch_\w+|collect_alt|backup_local|release|run_drills|outage_drill)\.(sh|py)", ln):
            out.append(f"a script of the engine's folder is running: {ln.strip()[:120]}")
        elif BUILDS.search(ln):
            out.append(f"a phone build, Xcode or Android Studio is open (quit it first): {ln.strip()[:100]}")
    return out


def unsaved(repo: Path) -> list[str]:
    """Work in a checkout that is on this Mac only."""
    st = git(repo, "status", "--porcelain", "--untracked-files=normal")
    if st.returncode:
        return [f"{repo}: git cannot read it ({st.stderr.strip()[:100]})"]
    out = []
    if st.stdout.strip():
        out.append(f"{repo} has {len(st.stdout.splitlines())} change(s) that are not committed: git -C {repo} status")
    refs = git(repo, "for-each-ref", "--format=%(refname:short)", "refs/heads").stdout.split()
    for ref in ["HEAD", *refs]:
        n = git(repo, "rev-list", "--count", ref, "--not", "--remotes", "--tags=rel-*")
        if n.returncode or n.stdout.strip() != "0":
            out.append(f"{repo}: {ref} has {n.stdout.strip() or '?'} commit(s) that are not on GitHub")
    if git(repo, "rev-parse", "-q", "--verify", "refs/stash").returncode == 0:
        out.append(f"{repo} has stashed changes: git -C {repo} stash list")
    if len(git(repo, "worktree", "list", "--porcelain").stdout.split("\n\n")) > 2:
        out.append(f"{repo} has linked worktrees, which hold its full path: git -C {repo} worktree list")
    return out


def check() -> int:
    a, no, notes, will = ar(), [], [], []
    p = places()
    engine, engine_new = p["engine"]
    have = {k: v for k, v in p.items() if v[0].exists() or v[0].is_symlink()}
    for k, (old, new) in p.items():
        if new.exists() or new.is_symlink():
            no.append(f"{new} exists already")
        if k in have and old.is_symlink():
            no.append(f"{old} is a link, not a folder")
        elif k in have:
            base = new.parent
            while not base.exists():
                base = base.parent
            if os.stat(old).st_dev != os.stat(base).st_dev:
                no.append(f"{old} and {base} are on different volumes: moving would copy everything")
            if not (old / ".git").is_dir():
                no.append(f"{old} is not a clone of its own")
            else:
                no += unsaved(old)
            will.append(f"rename {old} to {new}")
        else:
            (notes if k == "runner" else no).append(f"there is no {old}")
    lib = home() / "Library"
    free = shutil.disk_usage(lib if lib.exists() else home()).free / 1e9
    if free < FREE_GB:
        no.append(f"{free:.1f} GB free; the new .venv needs {FREE_GB} GB to spare")

    found = agents([v[0] for v in have.values()])
    labels = [f.stem for f in found]
    for f in found:
        d = plist(f)
        if not f.stem.startswith(LABEL) or d.get("Label") != f.stem:
            no.append(f"{f} uses one of the folders and is not one of kaibo's jobs")
        elif f.read_bytes().startswith(b"bplist"):
            no.append(f"{f} is not a text plist")
    eng = plist(home() / f"Library/LaunchAgents/{ENGINE}.plist")
    if eng.get("WorkingDirectory") != str(engine):
        no.append(f"the engine service does not run in {engine}")
    elif (eng.get("EnvironmentVariables") or {}).get("KAIBOT_SERVICE_MODE") != "python":
        no.append("the engine service does not run in Python mode: this script knows only that")
    duser = ""
    if daemon_plist().exists():
        duser = str(plist(daemon_plist()).get("UserName") or "")
        if not duser or RUNNER in labels:
            no.append(f"{daemon_plist()} has no user, or the old agent {RUNNER} is there too")
        will.append(f"the research runner stays where it is, in the home of its own user {duser}; its links and job "
                    f"are pointed at {engine_new} (sudo asks for the Mac's password), and that user may pass through "
                    f"{lib} (search only, no listing)")
    if "engine" in have and not engine.is_symlink():
        pin = a.pinned(engine)
        why = a.engine(engine).steady(pin, 300) if a.key(pin) else f"no release is pinned ({pin or 'nothing'})"
        logs = (eng.get("EnvironmentVariables") or {}).get("KAIBOT_LOG_DIR") or lib / "Logs/kaibot"
        why = why or a.lease_unconfirmed(Path(logs), engine)
        if why:
            no.append(f"the engine is not running steadily: {why}")
        for name in ("scripts/auto_release.py", "scripts/backup_local.sh"):
            f = engine / name
            if not f.exists() or "Library/Kaibo" not in f.read_text():
                no.append(f"the installed release {pin} does not know the new folders ({name}): a newer one is needed")
        ph = engine / "apps/mobile/scripts/phone.sh"
        if ph.exists() and "Library/Kaibo" not in ph.read_text():
            no.append(f"the installed release's phone.sh would not refuse {engine_new} (docs/ops/one_kaibo_folder.md)")
        no += busy(engine, labels)
        no += stale([v[0] for v in p.values()])
        will += [f"make {engine_new}/.venv anew (the old one is kept for --undo)",
                 f"stop, point at the new folders and start again: {', '.join(labels)}"]
        print(f"PLAN LABELS={' '.join(labels)}")
        print(f"PLAN DUSER={duser}")
        print(f"PLAN MOVES={' '.join(have)}")
        print(f"PLAN PHONE_REF={git(p['phone'][0], 'rev-parse', '--abbrev-ref', 'HEAD').stdout.strip()}")
    no += window()
    for tag, lines in (("WILL", will), ("NOTE", notes), ("REFUSE", no)):
        for ln in lines:
            print(tag, ln)
    return 1 if no else 0


# ---------------------------------------------------------------------------------------------- the file work
def rename(old: Path, new: Path) -> int:
    """Done already counts as done (a rerun after a cut). Both there, or neither: an error."""
    if new.exists() and not old.exists():
        return 0
    if new.exists() or not old.exists() or old.is_symlink():
        print(f"cannot rename {old} to {new}: " + ("both exist" if new.exists() else "it is not there, or a link"))
        return 1
    new.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.rename(old, new)
    except OSError as e:
        print(f"cannot rename {old} to {new}: {e.strerror}")
        return 1
    return 0


def put(path: Path) -> int:
    tmp = path.with_name(path.name + ".new")
    with open(tmp, "w") as f:
        f.write(sys.stdin.read())
        f.flush()
        os.fsync(f.fileno())
        if hasattr(fcntl, "F_FULLFSYNC"):  # macOS: fsync alone leaves it in the disk's own memory
            fcntl.fcntl(f.fileno(), fcntl.F_FULLFSYNC)
    os.replace(tmp, path)
    d = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(d)
    finally:
        os.close(d)
    return 0


def relink(folder: Path, pairs: list[tuple[str, str]]) -> int:
    links = [folder / ".venv", *((folder / "data").iterdir() if (folder / "data").is_dir() else [])]
    for ln in links:
        if ln.is_symlink():
            to = os.readlink(ln)
            new = swap(to, pairs)
            if new != to:
                tmp = ln.with_name(f".{ln.name}.kaibo-move")
                tmp.unlink(missing_ok=True)
                tmp.symlink_to(new)
                os.replace(tmp, ln)
    return 0


def write_plist(src: Path, dst: Path, pairs: list[tuple[str, str]]) -> int:
    text = swap(src.read_text(), [(xml(a), xml(b)) for a, b in pairs])
    plistlib.loads(text.encode())  # never install one that does not parse
    tmp = dst.with_name(dst.name + ".new")
    tmp.write_text(text)
    os.replace(tmp, dst)
    return 0


def xml(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def strays(folders: list[str]) -> int:
    """Programs that still work inside a folder. A Terminal or an editor there is no reason to stop."""
    pid = cmd = ""
    bad = False
    for ln in run("lsof", "-nP", "-u", str(os.getuid()), "-a", "-d", "cwd", "-Fpcn").stdout.splitlines():
        kind, v = ln[:1], ln[1:]
        if kind == "p":
            pid = v
        elif kind == "c":
            cmd = v
        elif kind == "n" and pid not in (str(os.getpid()), str(os.getppid())) and \
                any(v == f or v.startswith(f + "/") for f in folders) and WORKERS.match(cmd):
            print(f"{cmd} (pid {pid}) still works in {v}")
            bad = True
    return 1 if bad else 0


def healthy(repo: Path, log: Path, offset: int, since: float) -> int:
    a = ar()
    commit, pin = a.out(a.git(repo, "rev-parse", "HEAD")), a.pinned(repo)
    try:
        with open(log, encoding="utf-8", errors="replace") as f:
            f.seek(offset if log.stat().st_size >= offset else 0)
            text = f.read()
    except OSError:
        text = ""
    m = re.search(r".*(engine exited with code \d+|engine refused to start|Release refused|REFUSED:).*", text)
    if m:
        print(f"the start failed: {m.group(0).strip()[:200]}")
        return 1
    missing = [k for k, ok in a.health_evidence(text, pin, commit).items() if not ok]
    if a.read(repo / "data/live/running_commit") != commit:
        missing.append("data/live/running_commit")
    if not a.service_running():
        missing.append("the running service")
    ok, said = a.lease_file_state(repo)  # the heartbeat: written at least once a minute while the lease renews
    try:
        beat = (repo / a.LEASE_STATE_FILE).stat().st_mtime
    except OSError:
        beat = 0
    if not ok or beat < since:
        missing.append(f"a new heartbeat ({said})")
    print("waiting for: " + ", ".join(missing) if missing else "healthy")
    return 2 if missing else 0


def main(argv: list[str]) -> int:
    what, rest = argv[0], argv[1:]
    pairs = [(a, b) for a, _, b in (r.partition("=") for r in rest) if b]
    if what == "check":
        return check()
    if what in ("window", "busy", "stale"):
        lines = window() if what == "window" else stale([Path(r) for r in rest]) if what == "stale" else \
            busy(Path(rest[0]), rest[1:])
        print("\n".join(lines))
        return 1 if lines else 0
    if what == "rename":
        return rename(Path(rest[0]), Path(rest[1]))
    if what == "put":
        return put(Path(rest[0]))
    if what == "relink":
        return relink(Path(rest[0]), pairs)
    if what == "plist":
        return write_plist(Path(rest[0]), Path(rest[1]), pairs)
    if what == "value":
        v = plist(Path(rest[0]))
        for k in rest[1].split("."):
            v = v.get(k, "") if isinstance(v, dict) else ""
        print(v)
        return 0
    if what == "strays":
        return strays(rest)
    if what == "healthy":
        return healthy(Path(rest[0]), Path(rest[1]), int(rest[2]), float(rest[3]))
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
