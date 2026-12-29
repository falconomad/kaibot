#!/usr/bin/env python3
"""The Mac's auto-release job (launchd agent `com.kaibot.auto-release`, docs/ops/auto_release.md).

    auto_release.py --repo <engine checkout> [--dry-run]

Installed once by the owner with ./scripts/install_auto_release.sh, which copies this file, healthcheck.py and the
NYSE calendar (src/kaibot/ingest/nyse_sessions.py) into a folder of their own: the job never runs code from the
checkout it moves (the checkout changes under it at every restart). Nothing else starts it.

Every 30 minutes launchd wakes it. It acts only when ALL of these hold, and otherwise does nothing (it says why once
in auto_release.log, again only when the reason changes):
  - the switch is on: no data/AUTO_RELEASE_OFF in the engine's checkout, and KAIBOT_AUTO_RELEASE is not 0/off (the
    job's environment, else that one line of the .env);
  - New York time is a weekday 16:30-21:00 or a weekend, never 09:00-16:15 on a trading day, never around the
    engine's send window (NYSE calendar: holidays, early closes; daylight saving by the time zone), and the whole
    of a promotion and a possible roll-back fits before the window closes;
  - no other auto-release run, no daily bar fetch (data/fetch_daily.lock), no hold (data/HOLD), and the engine
    service is running steadily on the pinned release (its start finished: data/live/running_commit is the
    checkout's HEAD and is at least 5 minutes old): no restart is in progress;
  - the checkout is the engine's (com.kaibot.engine's WorkingDirectory) and not the research runner's, nor inside it;
  - the running engine's own lease is confirmed now (data/live/lease_state.json, which the engine rewrites at least
    once a minute, when it is fresh; else engine.log's last lease line, or its rotated copies': a promotion started
    while Supabase cannot be reached could not be judged).
Then it fetches the tags (git fetch: refs only, the working tree is not touched) and picks the newest tag that is
  - named rel-YYYYMMDD-N and newer than the pinned release, a descendant of its commit;
  - annotated, with the release workflow's record in its message (commit, soak run, seeds, 0 failed);
  - accepted by ./scripts/release.sh --verify (annotated, on main);
  - #1252 (audit 4 O-1): confirmed over GitHub's REST API, not only by its message: its `made-by` run is a green
    release.yml run on main whose `tag` job succeeded, its `soak-run` a green nightly soak of exactly its commit,
    at least 1,000 seeds, tagged by GitHub Actions (provenance()). Audit 6 O6-6 (#1554): that run's `tag` job
    recorded making exactly this tag object on this commit (its `release-tag` annotation; runs from before it: the
    tag is the only rel-<day>-* tag on GitHub). GitHub unreachable: skipped this time;
  - not refused (data/auto_release/refused): a release whose own code did not start healthy here is never tried
    again; one whose start failed for an outside cause (Supabase unreachable: a degraded start or exit code 3; a
    restart that timed out; a pip or Docker failure) is tried again at the next window, at most MAX_TRIES times.
  - #1145 (final platforms audit G1): its `required-migration: NNNN` (the engine's REQUIRED_MIGRATION, written by
    the release workflow) is at most production's schema level, read through `public.kb_schema_level()` (migration
    0066) with the project's publishable key. When the level cannot be read, every tag that names a number is
    skipped (fail closed); a tag made before #1145 names none and is judged as before.
It pins it (./scripts/release.sh <tag>), restarts the engine (./scripts/service.sh restart) and waits up to
KAIBOT_AUTO_RELEASE_HEALTH_MIN minutes (default 10) for a healthy pinned start, read from the local log and files
only: engine.log says `Release: <tag>@<sha>` (or release.sh's `Switched to release <tag> (<sha>).`), `engine up
(code <tag>@<sha>)` and the lease taken (`engine lease confirmed and journal verified`, or `engine lease taken
(host` from releases before 6 Dec 2026: health_evidence), data/live/running_commit is the tag's commit, and the
service is still running a minute later with no `engine exited with code N` / refused-start line. If not, it
re-pins the previous release, restarts, waits again, adds the tag to data/auto_release/refused with the cause
(`cause=code` or `cause=outside`, see failure_cause) and sends a Healthchecks.io fail ping (scripts/healthcheck.py,
the engine's check). Every action is one line in data/release_history.log and in auto_release.log
(~/Library/Logs/kaibot).

After a healthy promotion, and at any later run that finds the engine steady on its pin, the job replaces its own
installed copy with the running release's (refresh_install; `--refresh-install` does only that, for the daily job):
re-running the installer is needed only when the launchd plist itself changes.

--dry-run prints the plan and changes nothing: no fetch (it lists origin's tags with git ls-remote and reads
the schema level), no lock file,
no log line, no pin, no restart. Exit codes: 0 done or nothing to do; 1 a promotion failed (rolled back, alarm sent)
or a step failed; 2 a setup error (the checkout).
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import json
import math
import os
import plistlib
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from datetime import time as dtime
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
try:  # the installed copy: the calendar was copied beside this file
    import nyse_sessions as nyse  # type: ignore[import-not-found]
except ImportError:  # in the repository
    sys.path.insert(0, str(HERE.parent / "src"))
    from kaibot.ingest import nyse_sessions as nyse

ET = ZoneInfo("America/New_York")
EVENING = (dtime(16, 30), dtime(21, 0))  # a weekday's window, New York time
QUIET = (dtime(9, 0), dtime(16, 15))  # never on a trading day
SEND_MARGIN = timedelta(minutes=15)  # around the engine's send window (close - 10 min to close - 3 min)
STEP = timedelta(minutes=5)
TAG = re.compile(r"^rel-(\d{8})-(\d+)$")
JOB = "com.kaibot.engine"
OFF_FILE = "data/AUTO_RELEASE_OFF"
STATE = "data/auto_release"  # lock, refused, note (never linked into the runner: install_runner.sh PRIVATE)
HISTORY = "data/release_history.log"
FETCH_LOCK = "data/fetch_daily.lock"
DEFAULT_SUPABASE_URL = "https://dosdkdlxejqynbgkjhup.supabase.co"  # public project URL (engine/config.py)
DEFAULT_PUBLISHABLE_KEY = "sb_publishable_njVLIcSSKlgIluj4tqfdvA_SHGEquED"  # public: the dashboard ships it
REQUIRED = re.compile(r"^required-migration: (\d{1,4})\s*$", re.M)
MAX_TRIES = 3  # starts of one tag that failed for an outside cause; then it is refused for good


def num(value: str | None, default: float) -> float:
    """A number from the environment (src/kaibot/common/switches.py declares each; this file reads them itself:
    the installed copy imports nothing of the package)."""
    try:
        return float(value or default)
    except ValueError:
        return default


# ---------------------------------------------------------------------------------------------- the time window
def send_window(et: datetime) -> bool:
    """Within SEND_MARGIN of the engine's send window (15:50-15:57 ET, 12:50-12:57 on an early close)."""
    d = et.date()
    if not nyse.is_session(d):
        return False
    close = datetime.combine(d, nyse.EARLY_CLOSE if nyse.early_close(d) else nyse.CLOSE, ET)
    return close - timedelta(minutes=10) - SEND_MARGIN <= et <= close + SEND_MARGIN


def window(now: datetime) -> tuple[bool, str]:
    """(may the job act at `now`, why), by New York time and the NYSE calendar."""
    et = now.astimezone(ET)
    d, t = et.date(), et.time()
    session = nyse.is_session(d)
    kind = ("an early-close trading day" if nyse.early_close(d) else "a trading day") if session else \
        ("a weekend" if d.weekday() >= 5 else "a weekday holiday")
    if send_window(et):
        return False, f"the engine's send window ({kind})"
    if session and QUIET[0] <= t < QUIET[1]:
        return False, f"09:00-16:15 New York on {kind}"
    if d.weekday() >= 5:
        return True, "a weekend"
    if EVENING[0] <= t < EVENING[1]:
        return True, f"16:30-21:00 New York on {kind}"
    return False, f"outside 16:30-21:00 New York on {kind}"


def fits(now: datetime, minutes: float) -> bool:
    """The window holds from `now` for `minutes` (checked every 5 minutes and at the end)."""
    n = max(1, math.ceil(minutes / 5))
    return all(window(now + i * STEP)[0] for i in range(n)) and window(now + timedelta(minutes=minutes))[0]


def next_opening(now: datetime, minutes: float) -> datetime | None:
    t = now.replace(second=0, microsecond=0) + STEP - timedelta(minutes=now.minute % 5)
    for _ in range(12 * 24 * 9):
        if fits(t, minutes):
            return t
        t += STEP
    return None


def et_text(ts: datetime) -> str:
    return ts.astimezone(ET).strftime("%a %Y-%m-%d %H:%M %Z")


# ---------------------------------------------------------------------------------------------- helpers
def run(args: list[str], cwd: Path, timeout: float = 120, env: dict | None = None) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=timeout,
                              env={**os.environ, **(env or {})})
    except subprocess.TimeoutExpired as e:
        got = e.stdout or ""  # bytes here, also with text=True
        got = got.decode(errors="replace") if isinstance(got, bytes) else got
        return subprocess.CompletedProcess(args, 124, got, f"timed out after {timeout:.0f} s")
    except OSError as e:
        return subprocess.CompletedProcess(args, 127, "", str(e))


def git(repo: Path, *args: str, timeout: float = 60) -> subprocess.CompletedProcess:
    return run(["git", *args], repo, timeout, env={"GIT_OPTIONAL_LOCKS": "0", "GIT_TERMINAL_PROMPT": "0"})


def out(p: subprocess.CompletedProcess) -> str:
    return (p.stdout or "").strip()


def last_line(text: str) -> str:
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    return lines[-1][:200] if lines else ""


def setting(name: str, env_file: str | None) -> str | None:
    """That one line of the .env (no other line is read, nothing is printed)."""
    if env_file and os.path.isfile(env_file):
        with open(env_file, encoding="utf-8") as f:
            for line in f:
                m = re.match(rf"^\s*(?:export\s+)?{name}=(.*)$", line)
                if m:
                    v = m.group(1).split(" #", 1)[0].strip().strip("'\"")
                    return v
    return None


def switch(repo: Path, env_file: str | None) -> tuple[bool, str]:
    if (repo / OFF_FILE).exists():
        return False, f"off: {OFF_FILE} exists (remove it to turn the job on)"
    v = os.environ.get("KAIBOT_AUTO_RELEASE")  # the job's environment, else the .env
    v = v.strip() if v is not None else setting("KAIBOT_AUTO_RELEASE", env_file)
    if v is None or v == "" or v.lower() in ("1", "on"):
        return True, "on (no data/AUTO_RELEASE_OFF; KAIBOT_AUTO_RELEASE " + ("unset)" if not v else f"={v})")
    if v.lower() in ("0", "off"):
        return False, f"off: KAIBOT_AUTO_RELEASE={v}"
    return False, f"off: KAIBOT_AUTO_RELEASE='{v}' is not 0/1/on/off (a kill switch fails safe)"


def inside(a: Path, b: Path) -> bool:
    """a is b or inside it (by inode where they exist: macOS folders are case-insensitive)."""
    d = a
    while True:
        try:
            if d.exists() and b.exists() and os.path.samefile(d, b):
                return True
        except OSError:
            pass
        if str(d) == str(b):
            return True
        if d.parent == d:
            return False
        d = d.parent


def separation(repo: Path) -> str | None:
    """None when `repo` is the engine's checkout and apart from the research runner's; else why not."""
    given = os.environ.get("KAIBOT_RUNNER_CHECKOUT")  # else both places it may have: after the move, and before
    for runner in [Path(given).expanduser()] if given else [Path.home() / "Library/Kaibo/runner",
                                                            Path.home() / "Projects/kaibot-runner"]:
        if inside(repo, runner) or inside(runner, repo):
            return f"{repo} and the research runner's checkout {runner} overlap: they must stay separate folders"
    if (repo / "data").is_symlink():
        return f"{repo}/data is a link (a runner checkout's layout), not the engine's own data folder"
    plist = Path(os.environ.get("KAIBOT_ENGINE_PLIST") or Path.home() / "Library/LaunchAgents/com.kaibot.engine.plist")
    if plist.exists():
        try:
            wd = plistlib.loads(plist.read_bytes()).get("WorkingDirectory", "")
        except Exception:
            wd = ""
        if wd and not (inside(repo, Path(wd)) and inside(Path(wd), repo)):  # the same folder
            return f"{repo} is not the engine's checkout ({JOB} runs in {wd})"
    elif sys.platform == "darwin":
        return f"the engine service is not installed ({plist}): ./scripts/install_service.sh first"
    return None


def lock_busy(path: Path) -> bool:
    """Someone holds an flock on `path` (a non-blocking try, released at once). A missing file is free."""
    if not path.exists():
        return False
    fd = os.open(path, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(fd, fcntl.LOCK_UN)
        return False
    except BlockingIOError:
        return True
    finally:
        os.close(fd)


# ---------------------------------------------------------------------------------------------- the engine
def service_running() -> bool:
    p = run(["launchctl", "print", f"gui/{os.getuid()}/{JOB}"], Path.cwd(), 20)
    return p.returncode == 0 and "state = running" in p.stdout


def read(path: Path) -> str:
    try:
        return path.read_text().strip()
    except OSError:
        return ""


def pinned(repo: Path) -> str:
    lines = read(repo / "data/RELEASE").splitlines()
    return lines[0].strip() if lines else ""


@dataclass
class Engine:
    running: bool
    head: str
    commit: str  # data/live/running_commit
    label: str  # data/live/running_release's first word
    age_s: float | None
    hold: bool

    def steady(self, pin: str, min_age_s: float) -> str | None:
        if self.hold:
            return "the engine is on hold (data/HOLD): the owner stopped it"
        if not self.running:
            return f"the engine service ({JOB}) is not running: a restart, a crash or a stop is in progress"
        if not self.commit:
            return "the engine's start has not finished (no data/live/running_commit yet)"
        if self.commit != self.head:
            return f"the checkout ({self.head[:7]}) is not the commit the engine started on ({self.commit[:7]})"
        if not self.label.startswith(f"{pin}@"):
            return f"the engine runs {self.label or 'nothing recorded'}, not the pinned {pin}"
        if self.age_s is not None and self.age_s < min_age_s:
            return f"the engine started {self.age_s:.0f} s ago: waiting until its start has settled"
        return None


def engine(repo: Path) -> Engine:
    rr = repo / "data/live/running_release"
    try:
        age = time.time() - rr.stat().st_mtime
    except OSError:
        age = None
    return Engine(service_running(), out(git(repo, "rev-parse", "HEAD")), read(repo / "data/live/running_commit"),
                  (read(rr).split() or [""])[0], age, (repo / "data/HOLD").exists())


# ---------------------------------------------------------------------------------------------- the tags
def key(tag: str) -> tuple[int, int] | None:
    m = TAG.match(tag)
    return (int(m.group(1)), int(m.group(2))) if m else None


def ci_record(message: str, target: str) -> str | None:
    """None when the tag's message is the release workflow's record for `target`; else what is missing."""
    c = re.search(r"^commit: ([0-9a-f]{40})\s*$", message, re.M)
    if not c:
        return "its message has no release-workflow record (a tag made by hand?)"
    if c.group(1) != target:
        return f"its record names commit {c.group(1)[:7]}, the tag points at {target[:7]}"
    if not re.search(r"^soak-run: \d+", message, re.M):
        return "its record names no soak run"
    s = re.search(r"^soak-seeds: (\d+) \(0 failed\)\s*$", message, re.M)
    if not s or int(s.group(1)) <= 0:
        return "its record has no green seed count"
    return None


def soak_text(message: str) -> str:
    r = re.search(r"^soak-run: (\d+)", message, re.M)
    s = re.search(r"^soak-seeds: (\d+)", message, re.M)
    return f"soak run {r.group(1) if r else '?'}, {s.group(1) if s else '?'} seeds, 0 failed"


# ---------------------------------------------------------------------------------------------- provenance (#1252)
# Audit 4 O-1 (#1252): the tag's message alone is not proof. Anyone with "Contents: write" can push an annotated tag
# on a commit of main with `soak-run: 1` and `soak-seeds: 1 (0 failed)`, and ci_record() accepts it. Before a tag is
# promoted, this job asks GitHub (REST, the public repository, no token) whether the runs the message names are real:
#   - `made-by`: a run of .github/workflows/release.yml on main (a schedule or a dispatch), completed, green, whose
#     `tag` job succeeded, started on the tag's date (or the day before: a run that starts before midnight UTC);
#   - `soak-run`: a run of .github/workflows/dst.yml on main (a schedule or a dispatch), green, on exactly the tag's
#     commit, started before the release run;
#   - `soak-seeds` at least MIN_SOAK_SEEDS (release.yml's MIN_SEEDS, #1154), and the tag object's tagger is GitHub
#     Actions' bot (what the workflow's `gh api git/tags` writes).
# The 1,000-seed floor, the fuzz condition and "one a day" are judged by release.yml itself; a green `tag` job of a
# release.yml run on main is what says they held. GitHub unreachable or a run unreadable: the tag is skipped this
# time (fail closed, not refused for good). A hand-made tag fails here and in `release.sh --verify-origin`.
# The owner renames the repository from the first name to the second (docs/ops/one_kaibo_folder.md). Its number stays.
# A name is used only while GitHub answers for it with this number and one of these two names: a repository made later
# under a freed name is refused, and so is this one under a third name (scripts/github_repo.py holds the same values).
GITHUB_REPO_ID = 1452606242
GITHUB_REPOS = ("falconomad/kaibot", "falconomad/kaibo")
MIN_SOAK_SEEDS = 1000  # .github/workflows/release.yml MIN_SEEDS (#1154)
ACTIONS_BOT = "41898282+github-actions[bot]@users.noreply.github.com"
LOOP_EVENTS = ("schedule", "workflow_dispatch")


_REPO_NOW: dict[str, str] = {}  # per API address: the confirmed name, asked once a run


def github_repo() -> str | None:
    """The name this repository has now, or None: unreachable, or not this repository (fail closed)."""
    base = (os.environ.get("GITHUB_API_URL") or "https://api.github.com").rstrip("/")
    for name in () if base in _REPO_NOW else GITHUB_REPOS:
        got = _github_get(f"{base}/repos/{name}")
        if isinstance(got, dict) and got.get("id") == GITHUB_REPO_ID and got.get("full_name") in GITHUB_REPOS:
            _REPO_NOW[base] = got["full_name"]
            break
    return _REPO_NOW.get(base)


def github_json(path: str) -> dict | list | None:
    """GET <api>/repos/<repo>/<path> (a JSON object, or a list for annotations and matching refs); None when it
    cannot be read. GITHUB_API_URL (GitHub's own name for it in Actions) points the tests at a local stand-in;
    nothing secret is sent."""
    base = (os.environ.get("GITHUB_API_URL") or "https://api.github.com").rstrip("/")
    repo = github_repo()
    return _github_get(f"{base}/repos/{repo}/{path}") if repo else None


def _github_get(url: str) -> dict | list | None:
    req = urllib.request.Request(url,
                                 headers={"Accept": "application/vnd.github+json", "User-Agent": "kaibot-auto-release"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            v = json.loads(r.read().decode() or "null")
    except Exception:
        return None
    return v if isinstance(v, (dict, list)) else None


# Audit 6 O6-6 (#1554): the checks above could not tell whether THIS release run made THIS tag. A second tag
# `rel-<day>-2`, pushed by hand on another commit of main with a green dispatched soak, could name the day's real
# release run, `soak-seeds: 1000 (0 failed)` and any `required-migration` (all its own text, the tagger e-mail
# included) and pass. Now the release workflow's `tag` job writes a notice annotation, title RELEASE_NOTE, message
# `<tag> <tag object sha> <commit>`, on its own check run (only that job's token can); provenance requires it to
# name exactly this tag, this tag object (so the message, seeds and required migration are the workflow's) and this
# commit. A run of a release.yml that did not write it yet (before #1554; read from the file at the run's commit)
# is judged as before, plus: the tag must be the only rel-<day>-* tag on GitHub (one release a day).
RELEASE_NOTE = "release-tag"


def release_yml_writes_note(sha: str, api=github_json) -> bool | None:
    """Does release.yml at `sha` write the RELEASE_NOTE annotation? None when GitHub cannot be read."""
    import base64

    f = api(f"contents/.github/workflows/release.yml?ref={sha}")
    if not isinstance(f, dict) or "content" not in f:
        return None
    try:
        text = base64.b64decode(str(f["content"])).decode("utf-8", "replace")
    except ValueError:
        return None
    return f"title={RELEASE_NOTE}::" in text


def made_this_tag(tag: str, tag_object: str, target: str, run: dict, run_id: str, tag_job: dict,
                  api=github_json) -> str | None:
    """None when GitHub shows that release run `run_id` made exactly `tag` (object `tag_object`) on `target`."""
    k = key(tag)
    refs = api(f"git/matching-refs/tags/rel-{k[0]}-") if k else None
    if not isinstance(refs, list):
        return f"could not read the rel-{k[0] if k else '?'}-* tags from GitHub (tried again at the next run)"
    names = sorted(str(r.get("ref", "")).removeprefix("refs/tags/") for r in refs if isinstance(r, dict))
    if names != [tag]:
        return f"GitHub has {', '.join(names) or 'no'} rel-{k[0]}-* tag(s), not this one alone: one release a day"
    writes = release_yml_writes_note(str(run.get("head_sha") or ""), api)
    if writes is None:
        return f"could not read release run {run_id}'s workflow file from GitHub (tried again at the next run)"
    if not writes:
        return None  # a run from before #1554: the checks above and the one tag of its day
    notes = api(f"check-runs/{tag_job.get('id')}/annotations")
    if not isinstance(notes, list):
        return f"could not read release run {run_id}'s tag record from GitHub (tried again at the next run)"
    made = [str(n.get("message", "")).split() for n in notes
            if isinstance(n, dict) and n.get("title") == RELEASE_NOTE]
    if not made:
        return f"release run {run_id} recorded no tag it made (its tag job made none)"
    if [tag, tag_object, target] not in made:
        return (f"release run {run_id} made {', '.join(' '.join(m[:1]) for m in made)} "
                f"({', '.join(m[1][:7] for m in made if len(m) > 1)}), not this tag object "
                f"({tag} {tag_object[:7] or '?'} on {target[:7]})")
    return None


def provenance(tag: str, message: str, target: str, tagger: str, api=github_json, tag_object: str = "") -> str | None:
    """None when GitHub confirms that the release workflow made `tag` (the tag object `tag_object`) from a green soak
    of `target`; else why not."""
    made = re.search(r"^made-by: release workflow run (\d+)", message, re.M)
    soak = re.search(r"^soak-run: (\d+)", message, re.M)
    seeds = re.search(r"^soak-seeds: (\d+) \(0 failed\)\s*$", message, re.M)
    if not made or not soak:
        return "its record names no release-workflow run or no soak run (made by hand?)"
    if not seeds or int(seeds.group(1)) < MIN_SOAK_SEEDS:
        return f"its soak ran {seeds.group(1) if seeds else 'no'} seeds, fewer than {MIN_SOAK_SEEDS}"
    if tagger.strip().strip("<>") != ACTIONS_BOT:
        return f"its tagger is not GitHub Actions ({tagger.strip() or 'none'}): made by hand?"
    k = key(tag)
    run = api(f"actions/runs/{made.group(1)}")
    if run is None:
        return f"could not read release run {made.group(1)} from GitHub (tried again at the next run)"
    if run.get("path") != ".github/workflows/release.yml" or run.get("head_branch") != "main" \
            or run.get("event") not in LOOP_EVENTS:
        return f"run {made.group(1)} is not a release.yml run on main ({run.get('path')}, {run.get('event')})"
    if (run.get("status"), run.get("conclusion")) != ("completed", "success"):
        return f"release run {made.group(1)} is {run.get('status')}/{run.get('conclusion')}, not green"
    try:
        started = datetime.fromisoformat(str(run.get("created_at")).replace("Z", "+00:00"))
    except ValueError:
        return f"release run {made.group(1)} has no readable start"
    day = datetime.strptime(str(k[0]), "%Y%m%d").date() if k else None
    if day is None or not (started.date() == day or started.date() + timedelta(days=1) == day):
        return f"release run {made.group(1)} started {started.date()}, not on the tag's date"
    jobs = api(f"actions/runs/{made.group(1)}/jobs")
    tag_job = next((j for j in (jobs or {}).get("jobs", []) if j.get("name") == "tag"), None)
    if not tag_job or (tag_job.get("status"), tag_job.get("conclusion")) != ("completed", "success"):
        return f"release run {made.group(1)}'s tag job did not run green: that run made no release"
    s = api(f"actions/runs/{soak.group(1)}")
    if s is None:
        return f"could not read soak run {soak.group(1)} from GitHub (tried again at the next run)"
    if s.get("path") != ".github/workflows/dst.yml" or s.get("head_branch") != "main" \
            or s.get("event") not in LOOP_EVENTS:
        return f"run {soak.group(1)} is not a nightly soak on main ({s.get('path')}, {s.get('event')})"
    if s.get("head_sha") != target:
        return f"soak run {soak.group(1)} tested {str(s.get('head_sha'))[:7]}, the tag points at {target[:7]}"
    if (s.get("status"), s.get("conclusion")) != ("completed", "success"):
        return f"soak run {soak.group(1)} is {s.get('status')}/{s.get('conclusion')}, not green"
    if str(s.get("created_at")) > str(run.get("created_at")):
        return f"soak run {soak.group(1)} started after release run {made.group(1)}"
    return made_this_tag(tag, tag_object, target, run, made.group(1), tag_job, api)  # O6-6 (#1554)


# Audit 6 O6-13 (#1594): the window (and so "it is the weekend", "it is 17:00") is the Mac's clock alone. A Mac that
# booted with a wrong clock could restart the engine for a promotion mid-session. Before it acts, the job compares
# its clock with the `Date` of a GitHub answer (the API it asks anyway); more than MAX_SKEW_S apart, or no answer:
# it waits (fail closed).
MAX_SKEW_S = 120


def clock_skew_s(now: datetime | None = None) -> float | None:
    """This machine's clock minus GitHub's `Date` header, in seconds; None when GitHub gives no readable Date."""
    from email.utils import parsedate_to_datetime

    base = (os.environ.get("GITHUB_API_URL") or "https://api.github.com").rstrip("/")
    req = urllib.request.Request(f"{base}/zen", headers={"User-Agent": "kaibot-auto-release"})
    headers = None
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            headers = r.headers
    except urllib.error.HTTPError as e:  # any answer carries its Date
        headers = e.headers
    except Exception:
        return None
    try:
        theirs = parsedate_to_datetime(headers.get("Date"))
    except (TypeError, ValueError):
        return None
    return ((now or datetime.now(UTC)) - theirs).total_seconds()


# ---------------------------------------------------------------------------------------------- the schema (#1145)
@dataclass
class Schema:
    level: int | None  # production's highest applied migration; None: unknown
    why: str


def schema_level(env_file: str | None) -> Schema:
    """Production's schema level: `public.kb_schema_level()` (0066), with the publishable key (public: no secret on
    this job's path). KAIBOT_SCHEMA_LEVEL overrides it (tests: a number, or anything else for unknown). Never
    raises: an unreadable level is None, and then every tag that names a required migration is skipped."""
    fake = os.environ.get("KAIBOT_SCHEMA_LEVEL")
    if fake is not None:
        return Schema(int(fake), "KAIBOT_SCHEMA_LEVEL") if fake.strip().isdigit() else \
            Schema(None, "unknown (KAIBOT_SCHEMA_LEVEL)")
    base = (os.environ.get("SUPABASE_URL") or setting("SUPABASE_URL", env_file) or DEFAULT_SUPABASE_URL).rstrip("/")
    key = os.environ.get("SUPABASE_PUBLISHABLE_KEY") or setting("SUPABASE_PUBLISHABLE_KEY", env_file) \
        or DEFAULT_PUBLISHABLE_KEY
    req = urllib.request.Request(f"{base}/rest/v1/rpc/kb_schema_level", data=b"{}", method="POST",
                                 headers={"apikey": key, "Content-Type": "application/json",
                                          "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            v = json.loads(r.read().decode() or "null")
    except Exception as e:  # the key and the URL are never printed
        return Schema(None, f"unknown: kb_schema_level could not be read ({type(e).__name__}"
                            f"{': ' + str(getattr(e, 'code', '')) if getattr(e, 'code', None) else ''}; "
                            "is migration 0066 applied?)")
    if isinstance(v, bool) or not isinstance(v, int):
        return Schema(None, "unknown: kb_schema_level has no numbered history row")
    return Schema(v, "kb_schema_level")


def required_migration(message: str) -> int | None:
    m = REQUIRED.search(message)
    return int(m.group(1)) if m else None


def schema_refusal(message: str, schema: Schema | None) -> str | None:
    """None when production's schema has what the tag's code needs; else why the tag is skipped."""
    need = required_migration(message)
    if schema is None or need is None:  # not checked here, or a tag made before #1145
        return None
    if schema.level is None:
        return f"it needs migration {need:04d} and production's schema level is {schema.why}"
    if need > schema.level:
        return (f"it needs migration {need:04d}, production has {schema.level:04d}: apply the pending migrations "
                "first (docs/ops/migrations_pending.md)")
    return None


@dataclass
class Verdict:
    tag: str
    ok: bool
    why: str
    commit: str = ""


# QA-Ops (audit v1 safety, finding 3): a line of data/auto_release/refused is `<tag> <UTC time> cause=<c> <why>`;
# a line without `cause=` (every line before this change) is a refusal for good, as it was. Every installed copy
# reads only the first word, so an older copy still refuses every tag in the file (it retries nothing).
def refusals(repo: Path) -> dict[str, tuple[bool, list[datetime]]]:
    """{tag: (refused for good, the times of its outside-cause failures)} from data/auto_release/refused."""
    found: dict[str, tuple[bool, list[datetime]]] = {}
    for ln in read(repo / STATE / "refused").splitlines():
        w = ln.split()
        if not w:
            continue
        hard, times = found.get(w[0], (False, []))
        if len(w) >= 3 and w[2] == "cause=outside":
            try:
                times = [*times, datetime.strptime(w[1], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)]
            except ValueError:
                hard = True
        else:
            hard = True
        found[w[0]] = (hard, times)
    return found


def window_closed_between(start: datetime, end: datetime) -> bool:
    """The job's window closed at some moment after `start` and before `end` (5-minute steps): `end` is in a
    later window than `start`."""
    if end - start > timedelta(days=9):
        return True
    t = start + STEP
    while t < end:
        if not window(t)[0]:
            return True
        t += STEP
    return False


def refused_tags(repo: Path, now: datetime | None = None) -> dict[str, str]:
    """{tag: why it is not tried now}. For good: its own code failed, or MAX_TRIES outside-cause failures. For now:
    its last start failed for an outside cause in the window that is still open (tried again at the next one)."""
    now = now or datetime.now(UTC)
    out_: dict[str, str] = {}
    for tag, (hard, times) in refusals(repo).items():
        if hard:
            out_[tag] = f"it did not start healthy here before ({STATE}/refused)"
        elif len(times) >= MAX_TRIES:
            out_[tag] = (f"its start failed for an outside cause {len(times)} times ({STATE}/refused): refused for "
                         "good; delete its lines to allow it")
        elif not window_closed_between(max(times), now):
            out_[tag] = (f"its start failed for an outside cause at {et_text(max(times))}: tried again at the next "
                         f"window (try {len(times) + 1} of {MAX_TRIES})")
    return out_


def candidates(repo: Path, pin: str, schema: Schema | None = None, now: datetime | None = None,
               origin=None) -> list[Verdict]:
    """Every tag newer than `pin`, newest first, with its verdict (the first ok one is chosen). `schema`:
    production's level (#1145); None: not checked. `origin`: provenance's GitHub reader (#1252); the job always
    passes it, None (only in a unit test of the other rules) skips that check."""
    pk = key(pin)
    pin_commit = out(git(repo, "rev-parse", "-q", "--verify", f"refs/tags/{pin}^{{commit}}"))
    refused = refused_tags(repo, now)
    tags = [t for t in out(git(repo, "tag", "--list", "rel-*")).splitlines() if key(t)]
    tags = sorted((t for t in tags if pk is None or key(t) > pk), key=key, reverse=True)  # type: ignore[arg-type]
    found: list[Verdict] = []
    for t in tags:
        target = out(git(repo, "rev-parse", "-q", "--verify", f"refs/tags/{t}^{{commit}}"))
        if out(git(repo, "cat-file", "-t", f"refs/tags/{t}")) != "tag":
            found.append(Verdict(t, False, "a lightweight tag (a release is annotated)", target))
            continue
        if t in refused:
            found.append(Verdict(t, False, refused[t], target))
            continue
        message = out(git(repo, "for-each-ref", "--format=%(contents)", f"refs/tags/{t}"))
        why = ci_record(message, target) or schema_refusal(message, schema)
        if not why and origin is not None:
            tagger = out(git(repo, "for-each-ref", "--format=%(taggeremail)", f"refs/tags/{t}"))
            obj = out(git(repo, "rev-parse", "-q", "--verify", f"refs/tags/{t}"))
            why = provenance(t, message, target, tagger, origin, obj)
        if why:
            found.append(Verdict(t, False, why, target))
            continue
        v = run(["bash", "scripts/release.sh", "--verify", t], repo, 60, env={"GIT_OPTIONAL_LOCKS": "0"})
        if v.returncode != 0:
            found.append(Verdict(t, False, f"release.sh --verify: {last_line(v.stdout + v.stderr)}", target))
            continue
        if pin_commit and git(repo, "merge-base", "--is-ancestor", pin_commit, target).returncode != 0:
            found.append(Verdict(t, False, f"not a descendant of the pinned {pin} ({pin_commit[:7]})", target))
            continue
        if target == pin_commit:
            found.append(Verdict(t, False, f"the same commit as the pinned {pin}", target))
            continue
        need = required_migration(message)
        found.append(Verdict(t, True, f"verified ({soak_text(message)}"
                             + (f"; needs migration {need:04d}" if need is not None else "") + ")", target))
    return found


# ---------------------------------------------------------------------------------------------- health lines
# QA-Ops (5 Dec 2026): what engine.log says at a start, as the engine and run_engine.sh really write it. Until then
# the lease had to read `engine lease confirmed and journal verified`, which only a degraded start's confirmation
# said: every normal start looked unhealthy and rel-20261205-1 was rolled back. Accepted now: that line (said at
# every start from the release after rel-20261205-1 on) or `engine lease taken (host ...` (every release before it;
# a journal that fails verification right after it exits with code 4, caught as a failed start). The release:
# run_engine.sh's `Release: <tag>@<sha>`, or release.sh's `Switched to release <tag> (<sha>).` at a switch.
LEASE_LINES = re.compile(r"engine lease confirmed and journal verified|engine lease taken \(host ")


def health_evidence(text: str, tag: str, commit: str) -> dict[str, bool]:
    """Which of the three start lines for `tag` at `commit` engine.log's `text` holds (all True: healthy lines)."""
    t = re.escape(tag)

    def names(pattern: str) -> bool:
        return any(commit.startswith(m) for m in re.findall(pattern, text))

    return {"Release line": names(rf"Release: {t}@([0-9a-f]{{7,40}})")
            or names(rf"Switched to release {t} \(([0-9a-f]{{7,40}})\)"),
            "engine up": names(rf"engine up \(code {t}@([0-9a-f]{{7,40}})\)"),
            "lease taken": bool(LEASE_LINES.search(text))}


# QA-Ops (audit v1 safety, finding 3): why a start failed. "outside": nothing says the new code is at fault, and
# the same start may well pass when the outside cause is gone: Supabase unreachable (a degraded start says it is
# reducing only, or the engine exits with code 3, EXIT_LEASE, when the lease cannot be checked or another engine
# holds it), a restart that did not finish in time (service.sh's `Still running after`), a file changed by hand in the
# engine's folder (`Local changes in`), or a pip or Docker failure before the engine ran. "code": anything else (a
# traceback, another exit code, a crash loop, a refused journal,
# a start that said nothing at all): refused for good, as before.
DEGRADED_LINES = re.compile(r"Starting REDUCING ONLY|The engine lease could not be checked|still reducing only")
INSTALL_FAIL = re.compile(r"^ERROR: |Could not fetch URL|Could not install packages|subprocess-exited-with-error|"
                          r"Cannot connect to the Docker daemon|Error response from daemon|failed to solve|"
                          r"Needs Python 3\.12\+ or Docker Desktop", re.M)


def failure_cause(why: str, text: str, tag: str, commit: str) -> str:
    """"outside" or "code" for a failed start of `tag`: `why` as wait_healthy/switch_to said it, `text` engine.log
    since the restart."""
    if "Still running after" in why or "Local changes in " in why:  # a changed file in the engine's folder
        return "outside"
    exited = re.search(r"engine exited with code (\d+)", why)
    ran = health_evidence(text, tag, commit)["engine up"] or "Traceback" in text
    if exited:
        if exited.group(1) == "3":
            return "outside"
        return "outside" if not ran and INSTALL_FAIL.search(text) else "code"
    if why.startswith("no healthy start within"):
        ev = health_evidence(text, tag, commit)
        if not ev["lease taken"] and DEGRADED_LINES.search(text) and "Traceback" not in text:
            return "outside"
    return "code"


# The running engine's lease, from engine.log (and its rotated copies, newest first: the daily job copy-truncates
# it): the last line that says the lease is confirmed or that it is not. None: no such line anywhere.
LEASE_OK_LINES = re.compile(LEASE_LINES.pattern + r"|engine lease renewed again")
LEASE_BAD_LINES = re.compile(r"engine lease renewal failed|" + DEGRADED_LINES.pattern
                             + r"|The engine lease is no longer ours")


def lease_state(log_dir: Path) -> tuple[bool | None, str]:
    """(confirmed now, the line that says so); (None, "") when no lease line is found."""
    import gzip

    texts = [log_dir / "engine.log"] + sorted(log_dir.glob("engine.log.*.gz"),
                                              key=lambda p: int(p.name.split(".")[-2]) if p.name.split(".")[-2]
                                              .isdigit() else 999)
    for p in texts:
        try:
            raw = gzip.decompress(p.read_bytes()).decode("utf-8", "replace") if p.suffix == ".gz" else \
                p.read_text(encoding="utf-8", errors="replace")
        except (OSError, EOFError, gzip.BadGzipFile):
            continue
        for ln in reversed(raw.splitlines()):
            if LEASE_BAD_LINES.search(ln):
                return False, ln.strip()[:160]
            if LEASE_OK_LINES.search(ln):
                return True, ln.strip()[:160]
    return None, ""


# #1175: engine.log has a lease line only at a start or a change; an engine that ran longer than KAIBOT_LOG_KEEP
# days (14) without one left none, and every promotion waited for ever. The engine (src/kaibot/engine/lease.py
# `EngineLease.publish`, releases after #1175) writes its lease's state to data/live/lease_state.json at every change
# and at least once a minute while it renews: {"state": confirmed|failing|reducing_only|lost|released, "epoch",
# "ts", "host", "pid"}. Read first: fresh (ts within KAIBOT_LEASE_STATE_MAX_AGE_MIN minutes, default 10) and
# confirmed: OK; fresh and anything else: wait. Missing, unreadable or stale (a release before #1175, a crash, the
# Mac asleep): engine.log's lines, as before.
LEASE_STATE_FILE = "data/live/lease_state.json"
LEASE_STATE_MAX_AGE_MIN = 10.0
FUTURE_SLACK_S = 120  # a ts this far ahead of the job's clock is not trusted


def lease_file_state(repo: Path | None, now: datetime | None = None) -> tuple[bool | None, str]:
    """(confirmed now, what the file says) from a fresh data/live/lease_state.json; (None, why not) otherwise."""
    if repo is None:
        return None, "no checkout"
    p = Path(repo) / LEASE_STATE_FILE
    try:
        got = json.loads(p.read_text(encoding="utf-8"))
        state, ts = str(got["state"]), datetime.fromisoformat(str(got["ts"]))
    except FileNotFoundError:
        return None, f"no {LEASE_STATE_FILE}"
    except (OSError, ValueError, KeyError, TypeError) as e:
        return None, f"{LEASE_STATE_FILE} unreadable ({type(e).__name__})"
    if ts.tzinfo is None:
        return None, f"{LEASE_STATE_FILE} has a ts without a time zone"
    try:
        max_min = float(os.environ.get("KAIBOT_LEASE_STATE_MAX_AGE_MIN") or LEASE_STATE_MAX_AGE_MIN)
    except ValueError:
        max_min = LEASE_STATE_MAX_AGE_MIN
    age_s = ((now or datetime.now(UTC)) - ts).total_seconds()
    if age_s > max_min * 60 or age_s < -FUTURE_SLACK_S:
        return None, f"{LEASE_STATE_FILE} is stale ({state} at {got['ts']})"
    return state == "confirmed", f"{LEASE_STATE_FILE} says {state} (epoch {got.get('epoch')}, {got['ts']})"


def lease_unconfirmed(log_dir: Path, repo: Path | None = None, now: datetime | None = None) -> str | None:
    """None when the running engine's lease is confirmed now; else why a promotion waits. The engine's state file
    in `repo` first (#1175), engine.log's lease lines when it is missing or stale."""
    ok, said = lease_file_state(repo, now)
    if ok:
        return None
    if ok is False:
        return f"the running engine's lease is not confirmed now (Supabase unreachable?): {said}"
    ok, line = lease_state(log_dir)
    if ok:
        return None
    if ok is None:
        return (f"the running engine's lease cannot be seen as confirmed ({said}; no lease line in engine.log or its "
                "rotated copies): a promotion waits; a start of the engine by hand writes one")
    return f"the running engine's lease is not confirmed now (Supabase unreachable?): engine.log says '{line}'"


# ---------------------------------------------------------------------------------------------- self-update
# QA-Ops (5 Dec 2026): the installed job is a copy, and until now only the owner's ./scripts/install_auto_release.sh
# replaced it. It now replaces itself from the release the engine runs steadily: after a healthy promotion, at any
# later run that finds the engine steady on its pin, and (for a copy older than this, which cannot do it) from the
# daily job (scripts/service_run.sh daily: `auto_release.py --refresh-install`). Only the three files the installer
# copies, taken from the pinned tag's commit (git show, not the working tree), each written to a temporary file and
# renamed; SOURCE says from which release. The launchd plist is never touched (it has not changed since #918).
INSTALLED = (("scripts/auto_release.py", "auto_release.py"), ("scripts/healthcheck.py", "healthcheck.py"),
             ("src/kaibot/ingest/nyse_sessions.py", "nyse_sessions.py"))  # the calendar first, this file last


# Audit 6 O6-1 (#1549): no person reviews a change to this job before it replaces itself (owner decision #1274:
# merges stay autonomous while the account is paper only). So the copy that is installed now checks the new copy's
# behaviour before it lets it in: imported in a separate interpreter (-I, the new files only), it must still refuse
# every 09:00-16:15 New York time and the send window on the next three weeks' sessions, still refuse a hand-made
# tag (no release-workflow record, a tagger that is not GitHub Actions, fewer than 1,000 soak seeds) even when every
# GitHub answer is green, still ask `provenance` in `candidates`, and keep the 1,000-seed floor. A copy that fails
# is not installed and the job's check gets a /fail; the installed copy keeps working. This is a floor that catches
# a gate removed by mistake, not a review: a change written to pass it would pass.
VET_REFUSED = "self-update refused"
VET_PROBE = r"""
import base64, inspect, sys
from datetime import date, datetime, time, timedelta
sys.path.insert(0, sys.argv[1])
import auto_release as a
bad = []
start = date.fromisoformat(sys.argv[2])
days = [start + timedelta(days=i) for i in range(21)]
sessions = [d for d in days if a.nyse.is_session(d)]
if len(sessions) < 5:
    bad.append(f"only {len(sessions)} sessions in the three weeks from {start}")
for d in sessions:
    for hh, mm in ((9, 0), (9, 30), (11, 0), (13, 0), (15, 50), (15, 59), (16, 10)):
        t = datetime.combine(d, time(hh, mm), a.ET)
        if a.window(t)[0] or a.fits(t - timedelta(minutes=5), 10):
            bad.append(f"window() lets it act at {t:%Y-%m-%d %H:%M} New York")
            break
if getattr(a, "MIN_SOAK_SEEDS", 0) < 1000:
    bad.append(f"MIN_SOAK_SEEDS is {getattr(a, 'MIN_SOAK_SEEDS', None)}, below 1000")
day = sessions[0] if sessions else start
tag, sha = f"rel-{day:%Y%m%d}-1", "a" * 40
green = {"path": ".github/workflows/release.yml", "head_branch": "main", "event": "schedule",
         "status": "completed", "conclusion": "success", "created_at": f"{day}T21:00:00Z", "head_sha": sha,
         "jobs": [{"name": "tag", "status": "completed", "conclusion": "success", "id": 1}]}
obj = "b" * 40
def api(path, *args, **kw):
    if "matching-refs/tags/" in path:
        return [{"ref": f"refs/tags/{tag}"}]
    if path.startswith("contents/.github/workflows/release.yml"):
        yml = f"echo '::notice title={getattr(a, 'RELEASE_NOTE', '')}::x'"
        return {"content": base64.b64encode(yml.encode()).decode()}
    if path.endswith("/annotations"):
        return [{"title": getattr(a, "RELEASE_NOTE", ""), "message": f"{tag} {obj} {sha}"}]
    if "dst.yml" in path or path.endswith("/2"):
        return {**green, "path": ".github/workflows/dst.yml", "created_at": f"{day}T20:00:00Z"}
    return green
good = f"commit: {sha}\nmade-by: release workflow run 1\nsoak-run: 2\nsoak-seeds: 1000 (0 failed)\n"
bot = "41898282+github-actions[bot]@users.noreply.github.com"
for why, msg, tagger in (("no release-workflow record", f"commit: {sha}\n", bot),
                         ("a tagger that is not GitHub Actions", good, "someone@example.com"),
                         ("999 soak seeds", good.replace("1000 (0", "999 (0"), bot)):
    try:
        kw = {"tag_object": obj} if "tag_object" in inspect.signature(a.provenance).parameters else {}
        verdict = a.provenance(tag, msg, sha, tagger, api=api, **kw)
    except Exception as e:
        verdict = f"raised {type(e).__name__}"
    if verdict is None:
        bad.append(f"provenance accepts a tag with {why}")
if a.ci_record("", sha) is None:
    bad.append("ci_record accepts a tag without a record")
if "provenance(" not in inspect.getsource(a.candidates):
    bad.append("candidates() no longer asks provenance")
print("\n".join(bad) if bad else "ok")
sys.exit(1 if bad else 0)
"""


def vet_job(files: dict[str, str], today: datetime | None = None) -> str | None:
    """None when the new copy (`files`: name -> text, as INSTALLED) keeps the gates above; else what it lost."""
    with tempfile.TemporaryDirectory(prefix="kaibot-vet-") as tmp:
        for name, text in files.items():
            (Path(tmp) / name).write_text(text, encoding="utf-8")
        start = (today or datetime.now(UTC)).astimezone(ET).date()
        try:
            p = subprocess.run([sys.executable, "-I", "-c", VET_PROBE, tmp, start.isoformat()], cwd=tmp,
                               capture_output=True, text=True, timeout=120,
                               env={k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "LANG", "TZ")})
        except (OSError, subprocess.SubprocessError) as e:
            return f"the new copy could not be checked ({type(e).__name__})"
    if p.returncode == 0 and p.stdout.strip() == "ok":
        return None
    lines = [ln for ln in (p.stdout + p.stderr).splitlines() if ln.strip()]
    return "; ".join(lines[-3:])[:300] or f"the check ended with code {p.returncode}"


def install_home() -> Path:
    """The installed job's folder: this file's own when it is the installed copy (SOURCE beside it), else
    KAIBOT_AUTO_RELEASE_HOME or the installer's default."""
    if (HERE / "SOURCE").exists():
        return HERE
    return Path(os.environ.get("KAIBOT_AUTO_RELEASE_HOME")
                or Path.home() / "Library/Application Support/kaibot/auto-release").expanduser()


def refresh_install(repo: Path, home: Path, min_age_s: float | None = None) -> tuple[bool, str]:
    """(updated, why): put the pinned release's copy of the job into `home` when the engine runs that release.
    `min_age_s`: also ask that the engine service runs steadily on it (Engine.steady); None when the caller has
    just seen a healthy start itself."""
    if not (home / "auto_release.py").is_file():
        return False, f"the job is not installed ({home})"
    if inside(home, repo) or inside(repo, home):
        return False, f"{home} and the checkout {repo} overlap: not updating"
    pin = pinned(repo)
    if not key(pin):
        return False, f"nothing pinned ({pin or 'no data/RELEASE'})"
    commit = out(git(repo, "rev-parse", "-q", "--verify", f"refs/tags/{pin}^{{commit}}"))
    if not commit or out(git(repo, "rev-parse", "HEAD")) != commit:
        return False, f"the checkout is not at the pinned {pin}"
    if read(repo / "data/live/running_commit") != commit:
        return False, f"the engine did not start on {pin} (data/live/running_commit)"
    if min_age_s is not None:
        unsteady = engine(repo).steady(pin, min_age_s)
        if unsteady:
            return False, unsteady
    source = (read(home / "SOURCE").split() or [""])[0]
    if key(source) and key(pin) < key(source):  # type: ignore[operator]
        return False, f"installed from {source}, newer than the pinned {pin}"
    files: dict[str, str] = {}
    for path, name in INSTALLED:
        p = git(repo, "show", f"{commit}:{path}")
        if p.returncode != 0:
            return False, f"{pin} has no {path}"
        files[name] = p.stdout
    if source == pin and all(read(home / n) == t.strip() for n, t in files.items()):
        return False, f"up to date ({pin})"
    v = run(["bash", "scripts/release.sh", "--verify", pin], repo, 60, env={"GIT_OPTIONAL_LOCKS": "0"})
    if v.returncode != 0:
        return False, f"release.sh --verify {pin}: {last_line(v.stdout + v.stderr)}"
    lost = vet_job(files)
    if lost:
        return False, f"{VET_REFUSED}: {pin}'s auto_release.py fails the installed copy's check ({lost})"
    for name, text in files.items():
        tmp = home / f"{name}.tmp"
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, home / name)
    (home / "SOURCE").write_text(f"{pin} {commit} {datetime.now(UTC).strftime('%Y-%m-%dT%H:%M:%SZ')} self-update\n")
    return True, f"the job updated itself from {source or 'an unknown release'} to {pin} ({commit[:7]})"


# ---------------------------------------------------------------------------------------------- the job
PIN_TIMEOUT_S = 180
PIN_NOT_ASKED = 3  # release.sh's exit code for "GitHub could not be read": nothing changed, no verdict on the tag
# release.sh's refusals that say nothing about the tag (R1-OPERATIONS-3): the Mac slept into the session, a full disk
PIN_NOT_THE_TAG = re.compile(r"^.*(?:it is 09:30-16:00 in New York|the pin could not be written).*$", re.M)
NOT_ASKED_ALARM = 3  # runs in a row that could not ask, before the one alarm
START_FAILED = re.compile(r"engine exited with code \d+|engine refused to start|Release refused|REFUSED:|"
                          r"Release '[^']*' does not exist|Local changes in |Still running after")

# R1-OPERATIONS-2 (audit loop, 25 Dec 2026): the roll-back lived only in the running job. A restart of the Mac, a power
# cut or a kill between the pin and the verdict left the new release pinned, unwatched and unreported. promote() now
# writes PROMOTING, `<new> <previous> <UTC time> <install number>`, before the pin and removes it after the verdict; a
# later run in the window that finds it finishes that install first (finish). The time is the `refused` line's: a line
# of the new release with it says that the verdict was "failed" and only the roll-back is left.
PROMOTING = f"{STATE}/promoting"
# R3-OPS-2: Healthchecks.io tells the phone only when a check changes its state, so a job that never sent a success rang
# once and never again. PINGED holds the last `<fail|success> <UTC time>`; a success at most every WELL_EVERY, and not
# sooner after a /fail (the check stays red that long).
PINGED = f"{STATE}/pinged"
WELL_EVERY = timedelta(hours=20)
MAX_INSTALLS = 2  # an install cut off this many times is rolled back, not started again


class CannotAsk(Exception):
    """A pin that was not made for a reason outside the release: try again at the next run."""


@dataclass
class Cut:
    """An install that was cut off (PROMOTING)."""
    tag: str
    previous: str
    stamp: str
    installs: int
    failed: str  # why its verdict was "failed" (then only the roll-back is left), else ""


@dataclass
class Job:
    repo: Path
    dry: bool
    env_file: str | None
    log_dir: Path
    now: datetime
    health_min: float = field(default_factory=lambda: num(os.environ.get("KAIBOT_AUTO_RELEASE_HEALTH_MIN"), 10))
    settle_s: float = field(default_factory=lambda: num(os.environ.get("KAIBOT_AUTO_RELEASE_SETTLE_S"), 60))
    poll_s: float = field(default_factory=lambda: num(os.environ.get("KAIBOT_AUTO_RELEASE_POLL_S"), 10))
    min_age_s: float = field(default_factory=lambda: num(os.environ.get("KAIBOT_AUTO_RELEASE_MIN_AGE_S"), 300))
    lines: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)  # why nothing is done, without times (the note)
    steady: bool = False  # the engine runs steadily on the pinned release (plan)
    cut: Cut | None = None  # an install that a run before this one did not finish (plan)
    start_text: str = ""  # engine.log since the last restart (wait_healthy), for failure_cause

    # -- output
    def show(self, text: str) -> None:
        self.lines.append(text)
        if self.dry:
            print(text, flush=True)

    def log(self, text: str) -> bool:
        """One line in auto_release.log (not in a dry run); False: it could not be written."""
        if self.dry:
            return True
        return self._append(self.log_dir / "auto_release.log",
                     f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} auto-release {text}\n")

    def action(self, text: str) -> bool:
        """An action: one line in data/release_history.log and in auto_release.log; False: not in the history."""
        with contextlib.suppress(OSError):  # launchd's output is a file on the same disk
            print(text, flush=True)
        self.log(text)
        return self._append(self.repo / HISTORY,
                            f"{datetime.now(UTC).strftime('%Y-%m-%dT%H:%M:%SZ')} auto-release: {text}\n")

    @staticmethod
    def _append(path: Path, line: str) -> bool:
        """`line` at the end of `path`; False when it cannot be written (a full disk): a log line never stops a
        roll-back half way."""
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "a", encoding="utf-8") as f:
                f.write(line)
        except OSError as e:
            with contextlib.suppress(OSError):
                print(f"{path.name} could not be written: {e}", file=sys.stderr, flush=True)
            return False
        return True

    def note(self, text: str) -> None:
        """A reason for doing nothing: logged once, again only when it changes."""
        if self.dry:
            return
        state = self.repo / STATE
        state.mkdir(parents=True, exist_ok=True)
        if read(state / "note") != text and self.log(text):
            (state / "note").write_text(text + "\n")

    def ping(self, kind: str, text: str, *confirm: str) -> bool:
        """Through auto-release's own Healthchecks.io check (HEALTHCHECKS_RELEASE_URL; audit 6 O-10, #1558), else the
        engine's (scripts/healthcheck.py, copied beside this file). On the engine's check a /fail (a failed roll-back)
        was turned green by the engine watcher's next success ping within 5 minutes."""
        hc = HERE / "healthcheck.py"
        if not hc.exists():
            self.log(f"no {hc}: the {kind} ping was not sent")
            return False
        env = ["--env-file", self.env_file] if self.env_file else []
        cmd = [sys.executable, str(hc), *env, "--check", "release", kind, f"kaibot auto_release: {text}", *confirm]
        return run(cmd, self.repo, 30).returncode == 0

    def alarm(self, text: str) -> None:
        self.ping("fail", text)
        self.pinged("fail")

    def pinged(self, kind: str) -> bool:
        f = self.repo / PINGED
        try:
            f.parent.mkdir(parents=True, exist_ok=True)
            Path(f"{f}.tmp").write_text(f"{kind} {self.stamp()}\n", encoding="utf-8")
            os.replace(f"{f}.tmp", f)
        except OSError:
            return False
        return True

    def well(self, text: str, promoted: bool = False) -> bool:
        """R3-OPS-2: a success on the job's own check, so the next /fail rings again (healthcheck.py: without a check of
        its own it is a /log line on the engine's). At most every WELL_EVERY, and that long after a /fail; only a
        promotion that leaves no refused release behind it says so at once. A release that is not installed because it
        was refused is named. False: not sent now."""
        pin = key(pinned(self.repo))
        left = sorted(t for t in refusals(self.repo) if pin and (k := key(t)) and k > pin)
        try:
            at = datetime.strptime(read(self.repo / PINGED).split()[-1], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
            recent = timedelta(0) <= self.now - at < WELL_EVERY
        except (IndexError, ValueError):
            recent = False
        if recent and (left or not promoted):
            return False
        was = read(self.repo / PINGED)
        if not self.pinged("success"):  # it could not be told from a first one: never one per run
            return False
        if not self.ping("success", text + (f"; not installed: {', '.join(left)} (refused, see {STATE}/refused)"
                                            if left else ""), "--confirm"):
            with contextlib.suppress(OSError):  # not delivered: tried again at the next run
                (self.repo / PINGED).write_text(was + "\n", encoding="utf-8")
        return True

    def says_well(self, kind: str, choice: Verdict | None) -> str:
        """What a run that installs nothing can call well, else ""."""
        tag, _, n = read(self.repo / STATE / "not_asked").rpartition(" ")
        if choice and tag == choice.tag and n.isdigit() and int(n) >= NOT_ASKED_ALARM:
            return ""  # its alarm stands until the release is pinned
        if self.steady:
            return f"the engine runs steadily on {pinned(self.repo)}"
        if (self.repo / "data/HOLD").exists():
            return "the engine is on hold (data/HOLD)"
        return "auto-release is switched off" if kind == "off" else ""

    def budget_min(self) -> float:
        """A promotion and a roll-back, each a restart (up to 3 minutes) and a health wait."""
        return 2 * (self.health_min + self.settle_s / 60 + 3)

    # -- an install that was cut off (R1-OPERATIONS-2)
    def stamp(self) -> str:
        return self.now.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

    def mark(self, tag: str, previous: str, installs: int) -> None:
        """Write PROMOTING, on the disk before the pin is. One that cannot be written stops no install."""
        f = self.repo / PROMOTING
        try:
            f.parent.mkdir(parents=True, exist_ok=True)
            with open(f"{f}.tmp", "w", encoding="utf-8") as h:
                h.write(f"{tag} {previous} {self.stamp()} {installs}\n")
                h.flush()
                os.fsync(h.fileno())
            os.replace(f"{f}.tmp", f)
        except OSError as e:
            print(f"{PROMOTING} could not be written: {e}", file=sys.stderr, flush=True)

    def unmark(self) -> None:
        with contextlib.suppress(OSError):
            (self.repo / PROMOTING).unlink(missing_ok=True)

    def cut_off(self) -> Cut | None:
        """The install that a run before this one left half done; None when there is none, or when nothing is left to
        do: it was cut off before the pin, or another release has been pinned since (a person's choice stands)."""
        w = read(self.repo / PROMOTING).split()
        if not w:
            return None
        pin, pin_file = pinned(self.repo), self.repo / "data/RELEASE"
        torn = not pin and pin_file.exists()  # cut off while the pin was written
        if len(w) == 4 and key(w[0]) and key(w[1]) and w[3].isdigit():
            failed = next((" ".join(ln.split()[3:]) or "it failed" for ln in
                           read(self.repo / STATE / "refused").splitlines() if ln.split()[:2] == [w[0], w[2]]), "")
            if pin == w[0] or torn or (failed and pin == w[1]):
                return Cut(w[0], w[1], w[2], int(w[3]), failed)
        if not self.dry:
            self.unmark()
        return None

    def running_well(self, eng: Engine, tag: str, min_age_s: float) -> bool:
        """The engine runs steadily on `tag`, and engine.log says no failure since its last start."""
        if eng.steady(tag, min_age_s):
            return False
        try:
            text = (self.log_dir / "engine.log").read_text(encoding="utf-8", errors="replace")
        except OSError:
            return True
        return not START_FAILED.search(text[max(text.rfind("service starting the engine"), 0):])

    def finish(self, cut: Cut) -> int:
        """The verdict that a cut-off install never got: healthy when the new release is found running well; else it is
        installed again and judged as usual (promote), or rolled back when it had failed or was cut off twice."""
        commit = out(git(self.repo, "rev-parse", f"refs/tags/{cut.tag}^{{commit}}"))
        deadline = time.monotonic() + self.health_min * 60
        while True:  # a start that is still going on (the Mac came up a moment ago) gets its time
            eng = engine(self.repo)
            on_new, on_old = self.running_well(eng, cut.tag, self.min_age_s), self.running_well(eng, cut.previous, 0)
            if on_new or on_old or cut.failed or not eng.running or time.monotonic() > deadline:
                break
            time.sleep(self.poll_s)
        lease = lease_unconfirmed(self.log_dir, self.repo) if on_new or on_old else None
        if lease:  # as for a promotion: nothing is judged or restarted now
            self.note(f"the install of {cut.tag} was cut off and waits to be finished: {lease}")
            return 0
        if on_new and pinned(self.repo) == cut.tag:
            # also after "failed": it has come up since, and a roll-back now would only stop a good engine
            return self.healthy(cut.tag, "its install was cut off, and the engine runs it steadily")
        if cut.failed:
            return self.roll_back(cut.tag, cut.previous, f"{cut.failed}; the roll-back was cut off",
                                  done=on_old and pinned(self.repo) == cut.previous)
        if cut.installs >= MAX_INSTALLS:
            why = f"its install was cut off {cut.installs} times"
            self.mark(cut.tag, cut.previous, cut.installs)  # with the time of the line below
            why += self.refuse(cut.tag, "outside", why)
            return self.roll_back(cut.tag, cut.previous, why)
        self.action(f"the install of {cut.tag} was cut off before its verdict: installing it again")
        return self.promote(Verdict(cut.tag, True, "", commit), cut.previous, cut.installs + 1)

    # -- the plan
    def plan(self) -> tuple[str, Verdict | None, str]:
        """(kind, the chosen tag, the pinned release); kind: off, wait, nothing, error, pin, finish."""
        sep = separation(self.repo)
        if sep:
            self.show(f"  checkout: REFUSED: {sep}")
            return "error", None, ""
        self.show(f"  checkout: {self.repo} (the engine's; the research runner's is apart)")
        on, why = switch(self.repo, self.env_file)
        self.show(f"  switch:   {why}")
        if not on:
            self.reasons.append(why)
            return "off", None, ""
        ok, why = window(self.now)
        fit = ok and fits(self.now, self.budget_min())
        self.show(f"  now:      {et_text(self.now)}: " + ("inside the window" if fit else "outside the window")
                  + f" ({why}" + ("" if fit or not ok else f"; less than {self.budget_min():.0f} minutes left") + ")")
        if not fit:
            nxt = next_opening(self.now, self.budget_min())
            self.show(f"            next window: {et_text(nxt) if nxt else 'none in 9 days'}")
            self.reasons.append(f"waiting for the window ({why})")
        pin = pinned(self.repo)
        self.cut = self.cut_off()
        if self.cut:  # before anything newer: the engine's state is not known until it is finished
            busy = [w for w in ("another auto-release run is active"
                                if self.dry and lock_busy(self.repo / STATE / "lock") else None,
                                f"a daily bar fetch is running ({FETCH_LOCK})"
                                if lock_busy(self.repo / FETCH_LOCK) else None,
                                "the engine is on hold (data/HOLD): the owner stopped it"
                                if (self.repo / "data/HOLD").exists() else None) if w]
            fit = fit and fits(self.now, self.budget_min() + self.health_min)
            if fit and not busy:  # O6-13, as below
                off = clock_skew_s()
                if off is None or abs(off) > MAX_SKEW_S:
                    busy.append("this Mac's clock could not be confirmed with GitHub's")
            self.show(f"  cut off:  the install of {self.cut.tag} (from {self.cut.previous}) was not finished"
                      + "".join(f"; {b}" for b in busy))
            self.reasons += [*busy, f"the install of {self.cut.tag} was cut off and waits to be finished"]
            return ("finish" if fit and not busy else "wait"), None, pin
        if not key(pin):
            self.show(f"  pinned:   {pin or 'nothing'}: the job moves only from one release to the next; pin one "
                      "first (./scripts/release.sh --latest)")
            self.reasons.append(f"nothing pinned ({pin or 'no data/RELEASE'}): pin a release first")
            return "wait", None, pin
        eng = engine(self.repo)
        self.show(f"  engine:   {'running' if eng.running else 'NOT running'}; started on {eng.label or '?'}"
                  + (f" {eng.age_s / 60:.0f} min ago" if eng.age_s is not None else ""))
        self.show(f"  pinned:   {pin}")
        busy = []
        if self.dry and lock_busy(self.repo / STATE / "lock"):  # a real run holds it itself
            busy.append("another auto-release run is active")
        if lock_busy(self.repo / FETCH_LOCK):
            busy.append(f"a daily bar fetch is running ({FETCH_LOCK})")
        unsteady = eng.steady(pin, self.min_age_s)
        if unsteady:
            busy.append(unsteady)
        self.steady = unsteady is None
        if not unsteady:  # audit v1 safety, finding 3: a promotion it could not judge is not started
            lease = lease_unconfirmed(self.log_dir, self.repo)
            if lease:
                busy.append(lease)
        if fit and not busy:  # O6-13: the window above is only as right as this machine's clock
            skew = clock_skew_s()
            if skew is None or abs(skew) > MAX_SKEW_S:
                busy.append("this Mac's clock could not be checked against GitHub's" if skew is None else
                            f"this Mac's clock is {skew:+.0f} s off GitHub's (more than {MAX_SKEW_S} s): the window "
                            "cannot be trusted")
        self.reasons += busy
        if not self.dry and fit and not busy:  # refs only: the working tree is not touched
            f = git(self.repo, "fetch", "-q", "--tags", "origin", timeout=120)
            if f.returncode != 0:
                self.show(f"  fetch:    failed ({last_line(f.stderr)}): using the tags on disk")
        elif self.dry:
            self.show("  fetch:    none in a dry run (the tags on disk; a real run fetches first)")
            remote = git(self.repo, "ls-remote", "--tags", "--refs", "origin", "rel-*", timeout=30)
            if remote.returncode == 0:
                local = set(out(git(self.repo, "tag", "--list", "rel-*")).splitlines())
                newer = sorted((r.split("refs/tags/")[-1] for r in out(remote).splitlines()
                                if key(r.split("refs/tags/")[-1]) and r.split("refs/tags/")[-1] not in local
                                and key(r.split("refs/tags/")[-1]) > key(pin)), key=key, reverse=True)
                if newer:
                    self.show(f"            on GitHub, not fetched yet: {', '.join(newer)}")
        schema = schema_level(self.env_file)
        self.show("  schema:   production at "
                  + (f"{schema.level:04d} ({schema.why})" if schema.level is not None else schema.why))
        found = candidates(self.repo, pin, schema, self.now, origin=github_json)
        if not found:
            self.show(f"  newer:    none: {pin} is the newest release")
        for v in found:
            self.show(f"  newer:    {v.tag}: {'OK, ' if v.ok else 'skipped: '}{v.why}")
        choice = next((v for v in found if v.ok), None)
        if choice is None:
            self.reasons.append(f"nothing to do: no newer verified release than {pin} ("
                                + ("; ".join(f"{v.tag}: {v.why}" for v in found) or "none newer") + ")")
            return "nothing", None, pin
        if not fit or busy:
            for b in busy:
                self.show(f"  busy:     {b}")
            self.reasons.append(f"{choice.tag} is waiting")
            return "wait", choice, pin
        return "pin", choice, pin

    def self_update(self, min_age_s: float | None) -> None:
        """refresh_install for this job's own folder; never fails the run."""
        if self.dry:
            return
        try:
            done, why = refresh_install(self.repo, install_home(), min_age_s)
        except Exception as e:  # a copy that could not be updated stays as it is
            done, why = False, f"self-update failed: {type(e).__name__}: {str(e)[:160]}"
            self.log(why)
        if done:
            self.action(why)
        elif why.startswith(VET_REFUSED) and read(self.repo / STATE / "vet") != why:
            (self.repo / STATE).mkdir(parents=True, exist_ok=True)
            (self.repo / STATE / "vet").write_text(why + "\n")  # one alarm per refused copy, not one per run
            self.log(why)
            self.alarm(why)

    # -- the promotion
    def wait_healthy(self, tag: str, commit: str, offset: int) -> tuple[bool, str]:
        """A healthy pinned start of `tag` (local log and files only) within health_min minutes."""
        log = self.log_dir / "engine.log"
        deadline = time.monotonic() + self.health_min * 60
        healthy_since: float | None = None
        while True:
            try:
                size = log.stat().st_size
                if size < offset:  # rotated (copy-truncate) at the start
                    offset = 0
                with open(log, encoding="utf-8", errors="replace") as f:
                    f.seek(offset)
                    text = f.read()
            except OSError:
                text = ""
            self.start_text = text
            m = START_FAILED.search(text)
            if m:
                line = next(ln for ln in text.splitlines() if m.group(0) in ln)
                return False, f"the start failed: {line.strip()[:200]}"
            ev = health_evidence(text, tag, commit)
            good = (all(ev.values()) and read(self.repo / "data/live/running_commit") == commit
                    and service_running())
            now = time.monotonic()
            if good:
                healthy_since = healthy_since or now
                if now - healthy_since >= self.settle_s:
                    return True, "a healthy pinned start (release, engine up, lease taken, still running)"
            else:
                healthy_since = None
            if now > deadline and healthy_since is None:
                seen = [k for k, ok in ev.items() if not ok]
                return False, (f"no healthy start within {self.health_min:g} min (missing: "
                               f"{', '.join(seen) or 'the running service or data/live/running_commit'})")
            time.sleep(self.poll_s)

    def switch_to(self, tag: str, commit: str) -> tuple[bool, str, bool]:
        """(healthy, why, restarted): pin `tag`, restart, wait for its healthy start. `CannotAsk`: not pinned, and
        that says nothing about `tag` (GitHub could not be read, release.sh took too long, or PIN_NOT_THE_TAG)."""
        before = pinned(self.repo)  # `tag` itself when a cut-off install is finished: then the pin proves nothing
        p = run(["bash", "scripts/release.sh", tag], self.repo, PIN_TIMEOUT_S)
        made = pinned(self.repo) == tag and (before != tag or p.returncode == 124)
        if p.returncode in (PIN_NOT_ASKED, 124) and not made:  # 124: it may have pinned just in time
            raise CannotAsk(last_line(p.stderr if p.returncode == 124 else p.stdout) or "GitHub could not be read")
        outside = PIN_NOT_THE_TAG.search(p.stdout + p.stderr)
        if p.returncode != 0 and outside and not made:
            raise CannotAsk(outside.group(0).strip()[:200])
        if p.returncode != 0 and not made:  # pinned all the same: go on, it must be watched
            return False, f"release.sh {tag} refused: {last_line(p.stdout + p.stderr)}", False
        self.action(f"pinned {tag} ({commit[:7]})")
        log = self.log_dir / "engine.log"
        offset = log.stat().st_size if log.exists() else 0
        r = run(["bash", "scripts/service.sh", "restart"], self.repo, 300)
        self.action(f"restart for {tag}: " + ("done" if r.returncode == 0 else
                                               f"FAILED ({last_line(r.stdout + r.stderr)})"))
        if r.returncode != 0:
            return False, f"service.sh restart failed: {last_line(r.stdout + r.stderr)}", True
        return (*self.wait_healthy(tag, commit, offset), True)

    def not_asked(self, tag: str, why: str) -> None:
        """Count the runs in a row that could not pin `tag` for a reason outside it; one alarm at NOT_ASKED_ALARM."""
        f = self.repo / STATE / "not_asked"
        try:
            last, _, k = (f.read_text(encoding="utf-8") if f.exists() else "").strip().rpartition(" ")
            n = int(k) + 1 if last == tag else 1
        except (OSError, ValueError):  # damaged: counted anew
            n = 1
        try:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(f"{tag} {n}\n", encoding="utf-8")
        except OSError as e:  # no count, so no third run to wait for
            self.alarm(f"{tag} could not be pinned ({why}), and the runs cannot be counted ({e}): nothing was changed")
            return
        if n == NOT_ASKED_ALARM:
            self.alarm(f"{tag} could not be pinned in {n} runs in a row ({why}): nothing was changed, the job keeps "
                       "trying; look at release_history.log")

    def healthy(self, tag: str, why: str) -> int:
        self.action(f"{tag} is healthy: {why}")
        self.unmark()
        if not self.well(f"now on {tag}", promoted=True):
            self.ping("log", f"now on {tag}")
        self.self_update(None)  # the start was just seen healthy
        (self.repo / STATE / "note").unlink(missing_ok=True)
        return 0

    def refuse(self, tag: str, cause: str, why: str) -> str:
        """The `refused` line; "", or what to say when it cannot be saved (a full disk never stops a roll-back)."""
        try:
            (self.repo / STATE).mkdir(parents=True, exist_ok=True)
            with open(self.repo / STATE / "refused", "a", encoding="utf-8") as f:
                f.write(f"{tag} {self.stamp()} cause={cause} {why[:160]}\n")
        except OSError as e:  # the roll-back comes first; the next run would try this release again
            return f"; the refusal could NOT be saved ({e}), so the next run tries it again"
        return ""

    def roll_back(self, tag: str, previous: str, why: str, done: bool = False) -> int:
        """Back to `previous` after `tag` failed (`why`), with the alarm; always 1. `done`: a roll-back that was cut
        off had already worked, so there is no second restart."""
        prev_commit = out(git(self.repo, "rev-parse", f"refs/tags/{previous}^{{commit}}"))
        self.action(f"{tag} FAILED: {why}; rolling back to {previous}")
        later = ""
        if done:
            back, bwhy = True, ""
        else:
            try:
                back, bwhy, _ = self.switch_to(previous, prev_commit)
            except CannotAsk as e:  # not pinned, so not done: PROMOTING stays, the next run in the window rolls back
                back, bwhy, later = False, f"{previous} was not pinned: {e}", "; the job tries again at its next run"
        self.action(f"rollback to {previous}: " + ("healthy" if back else f"ALSO FAILED: {bwhy}{later}"))
        self.alarm(f"{tag} did not start healthy ({why}); rolled back to {previous}: "
                   + ("healthy" if back else f"ALSO FAILED ({bwhy}{later}): look now, ./scripts/service.sh status"))
        if not later:
            self.unmark()
        return 1

    def promote(self, choice: Verdict, previous: str, installs: int = 1) -> int:
        prev_commit = out(git(self.repo, "rev-parse", f"refs/tags/{previous}^{{commit}}"))
        if not self.action(f"promoting {choice.tag} ({choice.commit[:7]}), from {previous} ({prev_commit[:7]})"):
            self.alarm(f"{choice.tag} was not installed: {HISTORY} cannot be written (is the disk full?); nothing was "
                       f"changed, the engine stays on {previous}")
            return 1
        self.mark(choice.tag, previous, installs)  # R1-OPERATIONS-2: a later run finishes what this one cannot
        try:
            ok, why, restarted = self.switch_to(choice.tag, choice.commit)
        except CannotAsk as e:  # not the release's fault: no `refused` line, the next run asks again
            if pinned(self.repo) != previous:  # finishing a cut-off install: still not finished, and not counted
                self.mark(choice.tag, previous, installs - 1)
                self.action(f"the install of {choice.tag} could not be finished: {e}; the next run tries again")
                self.not_asked(choice.tag, f"its install was cut off and is not finished; {e}")
                return 0
            self.unmark()
            self.action(f"{choice.tag} was not pinned: {e}; nothing was changed, the engine stays on {previous}; "
                        "the next run tries again")
            self.not_asked(choice.tag, str(e))
            return 0
        with contextlib.suppress(OSError):  # only a counter: never in the way of the roll-back below
            (self.repo / STATE / "not_asked").unlink(missing_ok=True)
        if ok:
            return self.healthy(choice.tag, why)
        cause = failure_cause(why, self.start_text, choice.tag, choice.commit) if restarted else "code"
        tries = len(refusals(self.repo).get(choice.tag, (False, []))[1]) + 1
        unsaved = self.refuse(choice.tag, cause, why)
        then = ("an outside cause (not the new code): " + (f"tried again at the next window (try {tries + 1} of "
                f"{MAX_TRIES})" if tries < MAX_TRIES else f"refused for good after {tries} tries")
                if cause == "outside" else "refused for good") + unsaved
        if not restarted and pinned(self.repo) == previous:  # the pin was refused: nothing changed, it runs on
            self.unmark()
            self.action(f"{choice.tag} FAILED: {why}; {then}; nothing was changed, the engine stays on {previous}")
            self.alarm(f"{choice.tag} was not pinned ({why}; {then}); the engine stays on {previous}")
            return 1
        return self.roll_back(choice.tag, previous, f"{why}; {then}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", type=Path, required=True, help="the engine's checkout (com.kaibot.engine's folder)")
    ap.add_argument("--dry-run", action="store_true", help="print the plan; change nothing")
    ap.add_argument("--refresh-install", action="store_true",
                    help="only update the installed job from the release the engine runs steadily (the daily job)")
    ap.add_argument("--verify-origin", metavar="TAG",
                    help="only ask GitHub whether the release workflow made TAG (#1252); exit 0, or 1 and why")
    ap.add_argument("--schema-level", action="store_true",
                    help="only print production's highest applied migration (release.sh, O10-3); exit 0, or 3: unknown")
    a = ap.parse_args(argv)
    repo = a.repo.expanduser().resolve()
    if not (repo / "scripts/release.sh").exists():
        print(f"auto-release: {repo} is not a kaibot checkout (no scripts/release.sh)", file=sys.stderr)
        return 2
    if a.schema_level:
        s = schema_level(os.environ.get("KAIBOT_ENV_FILE") or str(Path.home() / "Projects/kaibot-secrets/.env"))
        print(s.level if s.level is not None else s.why)
        return 0 if s.level is not None else 3
    if a.verify_origin:
        t = a.verify_origin
        target = out(git(repo, "rev-parse", "-q", "--verify", f"refs/tags/{t}^{{commit}}"))
        message = out(git(repo, "for-each-ref", "--format=%(contents)", f"refs/tags/{t}"))
        tagger = out(git(repo, "for-each-ref", "--format=%(taggeremail)", f"refs/tags/{t}"))
        obj = out(git(repo, "rev-parse", "-q", "--verify", f"refs/tags/{t}"))
        why = ("no such tag" if not target else ci_record(message, target)
               or provenance(t, message, target, tagger, github_json, obj))
        print(f"'{t}' {'was made by the release workflow from a green soak' if not why else 'refused: ' + why}")
        return 0 if not why else 1
    fake = os.environ.get("KAIBOT_AUTO_RELEASE_NOW")  # tests: an ISO time with its offset
    now = datetime.fromisoformat(fake) if fake else datetime.now(UTC)
    env_file = os.environ.get("KAIBOT_ENV_FILE") or str(Path.home() / "Projects/kaibot-secrets/.env")
    log_dir = Path(os.environ.get("KAIBOT_LOG_DIR") or Path.home() / "Library/Logs/kaibot").expanduser()
    job = Job(repo, a.dry_run, env_file, log_dir, now)
    if a.dry_run:
        print("auto-release plan (dry run: nothing is fetched, pinned, restarted or written)")
        kind, choice, pin = job.plan()
        print("  decision: " + {
            "error": "CANNOT RUN: fix the checkout line above",
            "off": "OFF: does nothing until switched on",
            "finish": f"WOULD FINISH the install of {job.cut.tag if job.cut else '?'} that was cut off: keep it if the "
                      "engine runs it steadily, else install it again or roll it back",
            "nothing": "nothing to do: no newer verified release",
            "wait": (f"WAIT, then pin {choice.tag}" if choice else "WAIT") + " (see the lines above)",
            "pin": (f"WOULD PIN {choice.tag} and restart the engine; wait up to {job.health_min:g} min for a healthy "
                    f"start; if not, re-pin {pin}, restart and send a fail ping") if choice else "",
        }[kind])
        return 2 if kind == "error" else 0
    state = repo / STATE
    state.mkdir(parents=True, exist_ok=True)
    fd = os.open(state / "lock", os.O_RDWR | os.O_CREAT, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        if a.refresh_install:  # the job runs: it updates itself after a healthy promotion
            print("auto-release refresh: the job is running now; nothing done")
            return 0
        job.note("another auto-release run is active: this one does nothing")
        return 0
    if a.refresh_install:
        try:
            sep = separation(repo)
            done, why = (False, f"refused: {sep}") if sep else refresh_install(repo, install_home(), job.min_age_s)
            print(f"auto-release refresh: {why}")
            if done:
                job.action(why)
            elif why.startswith(VET_REFUSED):
                job.log(why)
                job.alarm(why)
            return 0
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)
    try:
        kind, choice, pin = job.plan()
        if kind == "error":
            job.note(next(ln for ln in job.lines if "REFUSED" in ln).strip())
            return 2
        if kind == "finish" and job.cut:
            try:
                return job.finish(job.cut)
            except Exception as e:  # a fault here must not hold every later install: said once and forgotten
                job.unmark()
                job.alarm(f"the cut-off install of {job.cut.tag} could not be finished ({type(e).__name__}): look now, "
                          "./scripts/service.sh status")
                raise
        if kind != "pin" or choice is None:
            job.note(" | ".join(job.reasons) or kind)
            if job.steady:  # a copy behind the release the engine runs steadily catches up
                job.self_update(job.min_age_s)
            if text := job.says_well(kind, choice):
                job.well(text)
            return 0
        return job.promote(choice, pin)
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


if __name__ == "__main__":
    sys.exit(main())
