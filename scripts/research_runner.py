"""The research runner on the owner's Mac: runs approved research jobs that Product queues in the repo.

    .venv/bin/python scripts/research_runner.py            # one tick (launchd runs this every 15 minutes)
    .venv/bin/python scripts/research_runner.py --check    # validate queue.yaml against allowed.yaml; run nothing

One tick: `git pull --ff-only` (only when the checkout is on `main`), read ops/runner/queue.yaml, and run each job
whose id is not in data/runner/done.json, one at a time (a lock), with .venv/bin/python and PYTHONPATH=src. A job
may name only a script listed in ops/runner/allowed.yaml and only the flags listed there for it, each value matching
its pattern. No shell is ever used: every job is an argv list. The runner never reads the secrets file; a script
marked `env` gets `--env ~/Projects/kaibot-secrets/.env` and opens it itself. The environment a job sees is a short
fixed list (no tokens of the runner's own). Heavy jobs run under `nice -n 10`; every job has a timeout that kills
its process group; SEC jobs never run two at once (a second lock, and a check for other SEC fetchers on the Mac).

The last lines of output are redacted (keys, tokens, emails, URLs with credentials) and posted as a comment on the
job's issue with `gh api` when gh is installed and the runner's own token works; the same text is always kept in
data/runner/out/<id>.md. Audit 2 7.1 (#711): gh and the push use the runner's fine-grained token
(~/Projects/kaibot-secrets/runner_gh_token, mode 600, or KAIBOT_RUNNER_GH_TOKEN_FILE) as GH_TOKEN, with an empty gh
config folder of its own (data/runner/gh). Until that file exists (and none was ever used) the owner's gh login is
used as before, with a WARNING each tick; once a valid token was used, never again. A token file that is there but
bad is refused: nothing is pushed or posted, and there is no fall-back. That file is the one thing the runner
reads from the secrets folder, and no job ever sees it.
After each job the checkout is checked: changes only inside the job's `writes:` folders (allowed.yaml) are committed
on runner/<job id>, pushed (that branch only, never main) and opened as a pull request, and the checkout goes back to
main; any other change is left as it is and the runner runs no more jobs until the checkout is clean.
The runner does not touch the engine, its lease or scripts/service.sh. Runbook: docs/ops/research_runner.md.

QA-Ops audit (25 Nov 2026): the runner works only in its OWN checkout (~/Projects/kaibot-runner, made by
scripts/install_runner.sh), never in the engine's. A tick refuses to run (nothing pulled, nothing run) when its
checkout is the engine's, or inside it, or holds it, or when data/ links into the engine's data/live or data/runner
(the engine's checkout: KAIBOT_ENGINE_CHECKOUT, ~/Projects/kaibot, and the WorkingDirectory of the engine service's
launchd plist, which is only read).

QA-Ops audit 2 7.4 (#714): each tick rotates data/runner/*.log at 10 MB (5 kept: runner.log.1 .. .5) and pings the
runner's own Healthchecks.io check, if one is set up (HEALTHCHECKS_RUNNER_PING_URL in the environment, or the one
line of data/runner/healthchecks_url; never the secrets file): a success ping at the end of a good tick and every 10
minutes while a long job runs, a /fail ping when the tick was refused, paused or could not read its queue, or when
the disk has less than 10 GB free. StartInterval 900: the check's period is 15 minutes (docs/ops/research_runner.md).
QA-Ops audit 2 7.8 (#718): no heavy job runs from 30 minutes before a session's close to 10 minutes after it (15:30
to 16:10 ET, 12:30 to 13:10 on a 13:00 close; NYSE sessions from kaibot.ingest.nyse_sessions), when the engine
sends its daily orders. A heavy job due then waits for the next tick (`deferred`); one that is running when the
quiet window starts is paused (SIGSTOP to its process group) and resumed (SIGCONT) when it ends, and the pause does
not count against its timeout. The launchd job itself runs as `ProcessType Background` with `LowPriorityIO`.
Audit 2 6.8 (#708): `data/trials.jsonl` (the trial registry every gate count rests on) lives only on the Mac, so
every results commit and pull request the runner opens records its sha256, its row count (non-empty lines) and its
size, read after the job (`trials_stamp`). The file itself is never committed or read for its rows' content.
#1246 (audit 4 R-7): after every job the runner runs `scripts/trial_registry.py mirror` (a child process; it signs in
as the helper with helper.env, migration 0068; the runner itself never opens that file): the trials the database
lacks go into kaibot.trial_registry, and the table's trial ids are compared with the file's. The result is a line in
the job comment, the commit and the PR; a results PR whose copy is not a match (or could not be checked) is opened as
a DRAFT titled "[draft: trial registry not mirrored]", so it cannot be merged until the copy agrees.
#874 (M26 12.5): weekly jobs. queue.yaml's `weekly:` list holds jobs that run once per ISO week, from their New York
`weekday` on (the run's id is `<id>-<year>-w<week>`, so done.json still runs each id once). A script whose allow-list
entry names a `holdout_opening` (one committed gate_c_tracking opening of config/holdout.yaml) may run ONLY as a
weekly job: the runner itself appends `--open-holdout <that id>` (a queued job can never name an opening), and
starts it only while the opening has reads left in data/holdout_access.jsonl; one weekly run is one read.
`engine_journal: true` appends `--journal <engine checkout>/data/live/journal.sqlite`, which such a script copies
read-only (SQLite's backup API); the runner never opens it.
#837 (audit 3 O-1, second half): the runner runs only a commit whose checks passed. Before the first job of a tick it
reads the GitHub check runs of the checked-out commit's push to main (`commit_checks`; with gh and the runner's
credentials, else anonymously: the repository is public). Any red check: no job runs (`_checks`). A check still
running, or no `python` check yet (CI has not reported): no job runs this tick, the next one looks again. Checks that
cannot be read: no job runs and the tick is an alarm (`_unchecked`). Jobs that did not run stay queued. R3-OPS-1: the
nightly runs GitHub hangs on the same commit do not count, and jobs held longer than a day are an alarm (`_held`).
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import hashlib
import json
import os
import plistlib
import re
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

import github_repo  # scripts/github_repo.py (the same folder)
import yaml
from healthcheck import Pinger, disk_free, disk_problem  # scripts/healthcheck.py (stdlib only, the same folder)

ROOT = Path(__file__).resolve().parents[1]
QUEUE = ROOT / "ops" / "runner" / "queue.yaml"
ALLOWED = ROOT / "ops" / "runner" / "allowed.yaml"
STATE = ROOT / "data" / "runner"
ENV_FILE = "~/Projects/kaibot-secrets/.env"  # only its path is passed on (argv expands ~); never opened here

ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
SCRIPT_RE = re.compile(r"scripts/[a-z0-9_]{1,64}\.py")
MODULE_RE = re.compile(r"kaibot(\.[a-z0-9_]{1,64}){1,6}")
# Never allowed, whatever allowed.yaml says: the engine, its service, its lease, and flags that move files or secrets.
FORBIDDEN_TARGET = re.compile(r"(^|[./_])(engine|service|lease|run_engine|watchdog|go_live)([./_]|$)")
# #870 (owner step C5): the one engine-named target an allow-list may name, by this exact name: the engine's research
# command (`python -m kaibot.engine.research`), the unchanged decision core on SimBroker and SimClock over the daily
# store. It starts no engine process, takes no lease, opens no .env (the runner refuses `env` for it), sends nothing
# to a broker or the database, and writes only data/reports/ and data/trials.jsonl (a counted trial row) of the
# runner's own checkout; load_allowed also refuses `writes`, `engine_journal` and `holdout_opening` for it.
FORBIDDEN_TARGET_EXCEPT = frozenset({"kaibot.engine.research"})
FORBIDDEN_FLAGS = {"--env", "--data", "--out", "--root", "--trials", "--open-holdout", "--universe-file", "--live",
                   "--record"}
MAX_ARGS, MAX_ARG_LEN = 24, 128
MAX_NEEDS = 40
# #872 (audit 3 O-7): a done.json entry still `started` when a tick holds the lock has no process (a running job
# holds the lock for its whole run): the tick that ran it died (the Mac went down). It becomes `interrupted`, is
# reported once, and blocks every job that needs it. RESULTS_DIR: a job writing there aggregates earlier runs.
INTERRUPTED = "interrupted"
RESULTS_DIR = "docs/research/results/"
BLOCKED = "blocked.json"         # in data/runner: the blocked jobs already reported (one comment each)
# A job's `note` (#812: "re-run after #812 (726-key universe)"): printed with its results; plain text only.
NOTE_RE = re.compile(r"[A-Za-z0-9 #().,;:/+%_-]{0,200}")
JOB_ENV_KEYS = ("HOME", "PATH", "LANG", "LC_ALL", "TMPDIR", "TZ", "SSL_CERT_FILE")
NICE = ("/usr/bin/nice", "-n", "10")
# A job's own output folder in the checkout (allowed.yaml `writes:`): only under docs/, always ending in "/".
WRITES_RE = re.compile(r"docs/[a-z0-9_-]{1,64}(/[a-z0-9_-]{1,64}){0,5}/")
# A changed path the runner may commit: plain ASCII names only (no spaces, quotes, backticks or "..").
SAFE_PATH_RE = re.compile(r"[A-Za-z0-9_.-]{1,128}(/[A-Za-z0-9_.-]{1,128}){0,15}")
MAX_COMMIT_FILES, MAX_FILE_BYTES = 400, 2_000_000
BRANCH_PREFIX = "runner/"
FAILURES = "failures.json"       # #1966, in data/runner: per script, how often in a row it failed and why
MIRROR_NAME = "the trial registry mirror (scripts/trial_registry.py mirror)"
# Audit 8 O8-7 (#2039): a job that ends with this code could not start yet (its database function is not there: the
# migration is not applied; or the time around the close). It is not done and not failed: no comment, no failure
# counted, and the next tick runs it again. In FAILURES it is a wait; after WAIT_ALARM, and waits on
# WAIT_ALARM_DAYS different days (a Mac that was off counts no day), it becomes an alarm, so a
# migration that never comes (or a misspelled function) is not silent.
WAITS_RC = 75                    # kaibot.common.helper_session.TRY_AGAIN_RC
WAIT_ALARM = timedelta(days=3)
WAIT_ALARM_DAYS = 3
HELD = "held.json"               # R3-OPS-1, in data/runner: since when main's checks have let no job start
HELD_ALARM = timedelta(days=1)   # longer than this is an alarm: with nobody merging, the stop has no end
PAUSED = "paused.json"           # in data/runner: set while the checkout holds changes the runner will not commit
GIT_USER = ("Kaibot research runner", "research-runner@users.noreply.github.com")  # never the owner's own email

# The engine's checkout, which the runner never works in (QA-Ops audit, 25 Nov 2026): install_runner.sh passes it
# as KAIBOT_ENGINE_CHECKOUT; ~/Projects/kaibot is the default; the engine service's plist is read (never written).
ENGINE_CHECKOUT_ENV = "KAIBOT_ENGINE_CHECKOUT"
RATELIMIT_DIR_ENV = "KAIBOT_RATELIMIT_DIR"
DEFAULT_ENGINE_CHECKOUT = "~/Projects/kaibot"
MOVED_ENGINE_CHECKOUT = "~/Library/Kaibo/engine"  # once scripts/move_to_kaibo.sh has run
# Audit 2 7.1 (#711): the runner's own GitHub credential, a fine-grained token for falconomad/kaibot only, in a file
# outside the repository (mode 600, the runner's user). gh and git get it as GH_TOKEN with an empty gh config folder
# of the runner's own, so the owner's `gh auth login` is never used. No file, or a bad one: nothing is pushed or
# posted (results stay local, as without gh). docs/ops/research_runner.md, scripts/runner_token.sh.
GH_TOKEN_FILE_ENV = "KAIBOT_RUNNER_GH_TOKEN_FILE"
DEFAULT_GH_TOKEN_FILE = "~/Projects/kaibot-secrets/runner_gh_token"
FINE_GRAINED_RE = re.compile(r"github_pat_[A-Za-z0-9_]{20,250}")
# Product (26 Nov 2026): until the owner installs the token, nothing may stop working. With NO token file (and none
# ever used) the runner goes on with the owner's gh login as before, with one WARNING per tick. Once a valid token
# has been used, this marker in data/runner is written and the owner's login is never used again, even if the file
# later goes missing. A token file that exists but is not valid (a link, wrong owner or mode, a classic or gh-login
# token) is refused and never falls back.
TOKEN_SEEN = "runner_token_in_use"
TOKEN_REFUSED = "token_refused.json"   # R3-OPS-5, in data/runner: since when nothing can be sent, and why
TOKEN_ALARM = timedelta(hours=1)       # GitHub may be away for some minutes: a token it refuses stays refused
UNSENT = "unsent.json"                 # R3-OPS-5, in data/runner: comments kept in out/ because the token failed
UNSENT_TRIES = 3
ENGINE_SERVICE_PLIST = "~/Library/LaunchAgents/com.kaibot.engine.plist"
# Folders of the engine's data/ a link in the runner's data/ may never point into (the engine's state, the old runner's)
ENGINE_DATA_PRIVATE = ("live", "runner")


class JobError(ValueError):
    """A queued job that may not run (not on the allow-list, a bad argument, a malformed entry)."""


@dataclass(frozen=True)
class Spec:
    target: str                      # scripts/x.py or kaibot.module
    flags: dict[str, re.Pattern | None]
    env: bool = False
    heavy: bool = False
    sec: bool = False
    timeout_min: float = 60.0
    writes: tuple[str, ...] = ()     # folders the job may change in the checkout; committed to a PR, never to main
    holdout_opening: str = ""        # #874: the one opening the runner appends as --open-holdout (weekly jobs only)
    engine_journal: bool = False     # #874: the runner appends --journal <engine checkout>/data/live/journal.sqlite
    after_prices: bool = False       # #1972: deferred while the last session's daily prices are not there and not late


@dataclass(frozen=True)
class Job:
    id: str
    spec: Spec
    args: tuple[str, ...]            # normalised: --flag [value] ...
    issue: int
    note: str = ""                   # queue.yaml `note`: a label printed with the results (comment, PR)
    needs: tuple[str, ...] = ()      # queue.yaml `needs`: ids that must have finished `ok` first (#872)
    weekly: str = ""                 # #874: the weekly entry's own id (queue.yaml `weekly:`); "" for a one-off job


@dataclass
class Config:
    repo: str
    specs: dict[str, Spec]
    max_jobs: int = 5
    tail_lines: int = 150
    sec_patterns: tuple[str, ...] = ()
    extra: dict = field(default_factory=dict)


# ---------------------------------------------------------------- allow-list and queue


def load_allowed(path: Path = ALLOWED, root: Path = ROOT) -> Config:
    doc = yaml.safe_load(path.read_text()) or {}
    repo = str(doc.get("repo", ""))
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
        raise JobError(f"allowed.yaml: bad repo {repo!r}")
    specs: dict[str, Spec] = {}
    for target, raw in (doc.get("scripts") or {}).items():
        raw = raw or {}
        if FORBIDDEN_TARGET.search(target) and target not in FORBIDDEN_TARGET_EXCEPT:
            raise JobError(f"allowed.yaml: {target} is never allowed (engine, service or lease)")
        if target in FORBIDDEN_TARGET_EXCEPT and any(raw.get(k) for k in ("env", "writes", "engine_journal",
                                                                          "holdout_opening")):
            raise JobError(f"allowed.yaml: {target} runs on SimBroker only: no env, writes, engine_journal or "
                           "holdout_opening (#870)")
        if SCRIPT_RE.fullmatch(target):
            f = root / target
            if not f.is_file() or f.is_symlink() or f.resolve().parent != (root / "scripts").resolve():
                raise JobError(f"allowed.yaml: {target} is not a file in scripts/")
            source = f.read_text()
        elif MODULE_RE.fullmatch(target):
            rel = Path("src", *target.split("."))
            f = next((p for p in ((root / rel).with_suffix(".py"), root / rel / "__main__.py") if p.is_file()), None)
            if f is None:
                raise JobError(f"allowed.yaml: module {target} not found under src/")
            source = f.read_text()
        else:
            raise JobError(f"allowed.yaml: {target!r} is neither scripts/<name>.py nor a kaibot module")
        flags: dict[str, re.Pattern | None] = {}
        for flag, pat in (raw.get("flags") or {}).items():
            if not re.fullmatch(r"--[a-z][a-z0-9-]{0,40}", str(flag)) or flag in FORBIDDEN_FLAGS:
                raise JobError(f"allowed.yaml: {target}: flag {flag!r} may not be allowed")
            # argparse expands unambiguous prefixes (--d -> --data), but an exact option always wins: so every
            # allowed flag must be a real option of the script, never an abbreviation
            if not re.search(r"add_argument\(\s*['\"]" + re.escape(flag) + r"['\"]", source):
                raise JobError(f"allowed.yaml: {target}: {flag} is not an add_argument option of the script")
            flags[flag] = None if pat is None else re.compile(str(pat), re.ASCII)
        writes = raw.get("writes") or []
        writes = [writes] if isinstance(writes, str) else writes
        if not isinstance(writes, list) or not all(isinstance(w, str) and WRITES_RE.fullmatch(w) for w in writes):
            raise JobError(f"allowed.yaml: {target}: writes must be folders under docs/ ending in '/'")
        opening = raw.get("holdout_opening") or ""
        if opening:
            _check_opening(target, str(opening), source, root)
        journal = bool(raw.get("engine_journal"))
        if journal and not re.search(r"add_argument\(\s*['\"]--journal['\"]", source):
            raise JobError(f"allowed.yaml: {target}: engine_journal needs a --journal option in the script")
        specs[target] = Spec(target, flags, bool(raw.get("env")), bool(raw.get("heavy")), bool(raw.get("sec")),
                             float(raw.get("timeout_min", 60)), tuple(writes), str(opening), journal,
                             raw.get("after_prices") is True)
    return Config(repo, specs, int(doc.get("max_jobs_per_run", 5)), int(doc.get("tail_lines", 150)),
                  tuple(str(p) for p in doc.get("sec_process_patterns") or ()),
                  {"holdout_from": holdout_from(root) or holdout_from(ROOT)})


def _holdout_module():
    """kaibot.evaluation.holdout (stdlib and PyYAML only), read from this checkout's src/ as the jobs' PYTHONPATH."""
    src = str(ROOT / "src")
    if src not in sys.path:
        sys.path.append(src)
    from kaibot.evaluation import holdout

    return holdout


def _check_opening(target: str, opening: str, source: str, root: Path) -> None:
    """#874: a `holdout_opening` must be a committed opening of config/holdout.yaml for Gate C tracking (never a
    final_check or a data check) that names this script, and the script must take --open-holdout."""
    ho = _holdout_module()
    cfg_root = root if (root / ho.CONFIG).is_file() else ROOT
    try:
        o = ho.load(cfg_root).opening(opening)
    except (OSError, ho.HoldoutError) as e:
        raise JobError(f"allowed.yaml: {target}: config/holdout.yaml cannot be read ({e})") from None
    if o is None:
        raise JobError(f"allowed.yaml: {target}: holdout_opening {opening!r} is not an opening of config/holdout.yaml")
    if o.purpose != "gate_c_tracking":
        raise JobError(f"allowed.yaml: {target}: opening {opening!r} is a {o.purpose}; the runner opens only "
                       "gate_c_tracking openings")
    if Path(target).name not in o.scripts:
        raise JobError(f"allowed.yaml: {target}: opening {opening!r} does not name this script")
    if "holdout.add_argument(" not in source:
        raise JobError(f"allowed.yaml: {target}: the script takes no --open-holdout (holdout.add_argument)")


def holdout_reads(spec: Spec, root: Path = ROOT) -> tuple[int, int]:
    """(reads logged, reads allowed) of the spec's opening, from <checkout>/data/holdout_access.jsonl, the log the
    script's own `holdout.enforce` appends to and counts (an unreadable line counts as a read, as there)."""
    ho = _holdout_module()
    cfg_root = root if (root / ho.CONFIG).is_file() else ROOT
    o = ho.load(cfg_root).opening(spec.holdout_opening)
    if o is None:
        return 0, 0
    used = sum(1 for r in ho.read_log(root / "data") if r.get("opening") == o.id or "unreadable" in r)
    return used, o.max_runs


def load_queue(path: Path = QUEUE) -> list:
    doc = yaml.safe_load(path.read_text()) or {}
    jobs = doc.get("jobs") or []
    if not isinstance(jobs, list):
        raise JobError("queue.yaml: `jobs` must be a list")
    return jobs


# ---------------------------------------------------------------- weekly jobs (#874)

WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
WEEKLY_ID_MAX = 52  # the run id adds "-YYYY-wNN" (9 characters) and must stay within ID_RE's 64


def load_weekly(path: Path = QUEUE) -> list:
    doc = yaml.safe_load(path.read_text()) or {}
    weekly = doc.get("weekly") or []
    if not isinstance(weekly, list):
        raise JobError("queue.yaml: `weekly` must be a list")
    return weekly


def week_of(at: datetime) -> tuple[str, int]:
    """("YYYY-wNN", weekday 0-6) of `at`'s New York date (ISO weeks: Monday is day 0)."""
    d = at.astimezone(_sessions().ET).date()
    y, w, _ = d.isocalendar()
    return f"{y}-w{w:02d}", d.weekday()


def weekly_run(raw, at: datetime, due_only: bool = True) -> tuple[dict, str] | None:
    """(the queue entry of this week's run of a weekly job, with the id `<id>-<YYYY-wNN>`; the entry's own id), or
    None before its weekday (`due_only`). A malformed entry is due at once (it is rejected and posted once that
    week); one without a usable id gets no run id (skipped with a log line, as a one-off job without an id is)."""
    if not isinstance(raw, dict) or not isinstance(raw.get("id"), str) or not ID_RE.fullmatch(raw["id"]) \
            or len(raw["id"]) > WEEKLY_ID_MAX:
        return {"id": None}, "?"
    week, today = week_of(at)
    day = raw.get("weekday")
    if due_only and day in WEEKDAYS and today < WEEKDAYS.index(day):
        return None
    return {**raw, "id": f"{raw['id']}-{week}"}, raw["id"]


def check_args(spec: Spec, args) -> tuple[str, ...]:
    """The job's arguments, normalised to `--flag [value]` tokens, or JobError. Only listed flags, values must match."""
    if args is None:
        args = []
    if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
        raise JobError("args must be a list of strings")
    if len(args) > MAX_ARGS or any(len(a) > MAX_ARG_LEN for a in args):
        raise JobError("too many or too long arguments")
    out: list[str] = []
    seen: set[str] = set()
    it = iter(args)
    for tok in it:
        flag, eq, value = tok.partition("=")
        if flag not in spec.flags:
            raise JobError(f"argument {tok[:40]!r} is not allowed for {spec.target}")
        if flag in seen:
            raise JobError(f"{flag} given twice")
        seen.add(flag)
        pat = spec.flags[flag]
        if pat is None:
            if eq:
                raise JobError(f"{flag} takes no value")
            out.append(flag)
            continue
        if not eq:
            value = next(it, None)
            if value is None:
                raise JobError(f"{flag} needs a value")
        if not pat.fullmatch(value):
            raise JobError(f"value {value[:40]!r} for {flag} does not match {pat.pattern!r}")
        out += [flag, value]
    return tuple(out)


def holdout_from(root: Path = ROOT) -> str | None:
    """#878 (audit 3 S-15, D-16): the first held-back session of config/holdout.yaml (ISO), or None."""
    try:
        v = (yaml.safe_load((root / "config" / "holdout.yaml").read_text()) or {}).get("holdout_from")
    except (OSError, yaml.YAMLError):
        return None
    return str(v) if v is not None else None


def check_end(args: tuple[str, ...], first_held: str | None) -> None:
    """#878: no job may name an --end (or --start) on or after the hold-out's first session, whatever its script's
    pattern allows: the runner never reads the hold-out (an opening needs --open-holdout, which it refuses)."""
    if not first_held:
        return
    for flag in ("--end", "--start"):
        if flag in args:
            v = args[args.index(flag) + 1]
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", v) and v >= first_held:
                raise JobError(f"{flag} {v} is inside the hold-out (every session from {first_held} on is held "
                               "back: config/holdout.yaml); a research job ends on 2024-12-31 or earlier")


def check_job(raw, cfg: Config, weekly: str = "") -> Job:
    """A queued job, checked. `weekly`: the weekly entry's own id when this is one week's run of it (#874)."""
    if not isinstance(raw, dict):
        raise JobError("a job must be a mapping")
    keys = {"id", "script", "args", "posts_to_issue", "note"} | ({"weekday"} if weekly else {"needs"})
    unknown = set(raw) - keys
    if unknown:
        raise JobError(f"unknown keys {sorted(unknown)}" + (" (a weekly job has no needs)" if weekly else ""))
    if weekly and raw.get("weekday") not in WEEKDAYS:
        raise JobError(f"a weekly job needs a weekday: one of {', '.join(WEEKDAYS)}")
    jid = raw.get("id")
    if not isinstance(jid, str) or not ID_RE.fullmatch(jid):
        raise JobError(f"bad id {str(jid)[:40]!r}")
    issue = raw.get("posts_to_issue")
    if isinstance(issue, bool) or not isinstance(issue, int) or not 0 < issue < 10**7:
        raise JobError("posts_to_issue must be an issue number")
    script = raw.get("script")
    if not isinstance(script, str) or script not in cfg.specs:
        raise JobError(f"script {str(script)[:80]!r} is not on the allow-list (ops/runner/allowed.yaml)")
    spec = cfg.specs[script]
    if spec.holdout_opening and not weekly:
        raise JobError(f"{script} reads the hold-out under {spec.holdout_opening}: it runs only as a weekly job "
                       "(queue.yaml `weekly:`), one read a week (#874)")
    note = raw.get("note", "")
    if not isinstance(note, str) or not NOTE_RE.fullmatch(note):
        raise JobError("note must be one line of plain text (at most 200 characters, no backticks or markup)")
    needs = raw.get("needs", [])
    if not isinstance(needs, list) or len(needs) > MAX_NEEDS or not all(
            isinstance(n, str) and ID_RE.fullmatch(n) and n != jid for n in needs):
        raise JobError(f"needs must be a list of at most {MAX_NEEDS} other job ids")
    args = check_args(spec, raw.get("args"))
    check_end(args, cfg.extra.get("holdout_from"))
    return Job(jid, spec, args, issue, note, tuple(needs), str(weekly))


def argv(job: Job, python: str, env_file: str = ENV_FILE) -> list[str]:
    cmd = [*NICE] if job.spec.heavy else []
    cmd.append(python)
    if job.spec.target.startswith("scripts/"):
        cmd.append(str(ROOT / job.spec.target))
    else:
        cmd += ["-m", job.spec.target]
    cmd += list(job.args)
    if job.spec.holdout_opening:  # #874: the allow-list's one opening, never one from the queue
        cmd += ["--open-holdout", job.spec.holdout_opening]
    if job.spec.engine_journal:  # #874: the path only; the script copies it read-only, the runner never opens it
        cmd += ["--journal", str(engine_journal())]
    if job.spec.env:
        cmd += ["--env", str(Path(env_file).expanduser())]  # the path only; the runner never opens the file
    return cmd


def job_env(base: dict | None = None) -> dict[str, str]:
    """What a job sees: a short fixed list from the runner's environment (never GH_TOKEN or other secrets)."""
    base = os.environ if base is None else base
    env = {k: base[k] for k in JOB_ENV_KEYS if k in base}
    # audit 2 7.6 (#716): SEC jobs share one machine-wide request window with the engine and the nightly jobs, so
    # they use the engine checkout's data/ratelimit, not this checkout's (a path, not a secret)
    env[RATELIMIT_DIR_ENV] = base.get(RATELIMIT_DIR_ENV) or str(
        Path(base.get(ENGINE_CHECKOUT_ENV) or DEFAULT_ENGINE_CHECKOUT).expanduser() / "data" / "ratelimit")
    env["PYTHONPATH"] = "src"
    env["PYTHONUNBUFFERED"] = "1"
    return env


# ---------------------------------------------------------------- redaction and output


_REDACTIONS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S),
     "[REDACTED private key]"),
    (re.compile(r"\b[a-z][a-z0-9+.-]*://[^\s/@:]*:[^\s@]*@\S*", re.I), "[REDACTED url]"),           # user:pass@
    (re.compile(r"(?i)\b(bearer|token|basic)\s+[A-Za-z0-9._~+/=-]{8,}"), r"\1 [REDACTED]"),
    (re.compile(r"(?i)\b([A-Z0-9_.-]*(?:key|token|secret|passw(?:or)?d|pwd|auth|cookie|dsn|credentials?|"
                r"user_agent|database_url))([\"']?\s*[:=]\s*[\"']?)[^\s\"',]+"), r"\1\2[REDACTED]"),
    (re.compile(r"\b(?:sk-ant-|sk-|ghp_|gho_|ghu_|ghs_|ghr_|github_pat_|xox[abprs]-|AKIA|ASIA|AIza|"
                r"sbp_|sb_secret_|vcp_|pk_live_|sk_live_|rk_live_)[A-Za-z0-9_\-]{8,}"), "[REDACTED token]"),
    (re.compile(r"AGE-SECRET-KEY-[A-Z0-9-]{8,}", re.I), "[REDACTED age key]"),  # the backup's private key (also -PQ-)
    # an address that is itself the key: whoever has it can report for the engine
    (re.compile(r"\bhc-ping\.com/[A-Za-z0-9_-]{8,}\S*", re.I), "hc-ping.com/[REDACTED]"),
    (re.compile(r"\bdb-[A-Za-z0-9]{20,}\b"), "[REDACTED token]"),  # Databento
    (re.compile(r"\bExpo(?:nent)?PushToken\[[^\]\s]+\]?"), "[REDACTED push token]"),
    (re.compile(r"\b[PA]K[A-Z0-9]{16,}\b"), "[REDACTED key id]"),                                     # Alpaca
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"), "[REDACTED jwt]"),
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "[REDACTED email]"),
    # a key without a prefix (32 letters and digits, mixed case, as the market-data services give)
    (re.compile(r"\b(?=[A-Za-z0-9]*[A-Z])(?=[A-Za-z0-9]*[a-z])(?=[A-Za-z0-9]*[0-9])[A-Za-z0-9]{32,}\b"),
     "[REDACTED]"),
    # long high-entropy runs (mixed case and digits); plain hex such as git shas is kept
    (re.compile(r"(?<![A-Za-z0-9+/-])(?=[A-Za-z0-9+-]*[A-Z])(?=[A-Za-z0-9+-]*[a-z])(?=[A-Za-z0-9+-]*[0-9])"
                r"[A-Za-z0-9+-]{36,}={0,2}"), "[REDACTED]"),
]


def redact(text: str, home: str | None = None) -> str:
    for pat, repl in _REDACTIONS:
        text = pat.sub(repl, text)
    home = str(Path.home()) if home is None else home
    return text.replace(home, "~") if len(home) > 1 else text  # the owner's user name stays off GitHub


def tail(path: Path, n: int = 150, width: int = 400, max_bytes: int = 256_000) -> str:
    """The last n lines, reading at most the last max_bytes of the log (a runaway job's log can be huge)."""
    with path.open("rb") as f:
        f.seek(0, os.SEEK_END)
        size = f.tell()
        f.seek(max(0, size - max_bytes))
        chunk = f.read().decode("utf-8", errors="replace")
    lines = deque(chunk.splitlines(keepends=True), maxlen=n)
    return "".join(ln if len(ln) <= width else ln[:width] + "...\n" for ln in lines)


def comment(job: Job, res: dict, sha: str) -> str:
    out = redact(res.get("tail", ""))
    fence = "`" * max(3, max((len(m) for m in re.findall(r"`+", out)), default=0) + 1)
    head = (f"**Research runner** job `{job.id}`: `{job.spec.target}` {' '.join(job.args)}\n\n"
            f"status **{res['status']}**, exit {res.get('rc')}, {res.get('minutes', 0):.1f} min, main @ `{sha[:12]}`, "
            f"finished {res.get('finished', '')}\n\n" + (f"**Label:** {job.note}\n\n" if job.note else ""))
    note = f"{res['checkout_note']}\n" if res.get("checkout_note") else ""
    return head + note + f"Last {len(out.splitlines())} lines (redacted):\n\n{fence}text\n{out}\n{fence}\n"


def rejected_comment(jid: str, reason: str) -> str:
    why = redact(reason).replace("`", "'")
    return f"**Research runner** rejected job `{jid}` and did not run it:\n\n```text\n{why}\n```\n"


# ---------------------------------------------------------------- the runner's own checkout


def default_engine_checkout() -> str:
    """Where the engine's checkout is when nothing says so: the place after the move once it is there."""
    return MOVED_ENGINE_CHECKOUT if Path(MOVED_ENGINE_CHECKOUT).expanduser().is_dir() else DEFAULT_ENGINE_CHECKOUT


def engine_checkouts(env: dict | None = None, plist: str | None = None) -> list[Path]:
    """The engine's checkout(s): KAIBOT_ENGINE_CHECKOUT (else ~/Projects/kaibot) and the WorkingDirectory of the
    engine service's launchd plist when there is one. Read only."""
    env = os.environ if env is None else env
    found = [Path(env.get(ENGINE_CHECKOUT_ENV) or default_engine_checkout()).expanduser()]
    with contextlib.suppress(OSError, ValueError, plistlib.InvalidFileException, AttributeError, TypeError):
        wd = plistlib.loads(Path(plist or ENGINE_SERVICE_PLIST).expanduser().read_bytes()).get("WorkingDirectory")
        if wd:
            found.append(Path(wd).expanduser())
    out: list[Path] = []
    for p in found:
        r = p.resolve()
        if r not in out:
            out.append(r)
    return out


# #376: what install_runner.sh never links from the engine's data/ into the runner's (its PRIVATE and OWN lists; a
# test keeps the three in step). PRIVATE: the engine's state, pins and switches; OWN: what the allowed jobs write
# (the runner's own copies, made by the install script, never links)
ENGINE_DATA_NOT_LINKED = frozenset({"live", "runner", "RELEASE", "HOLD", "release_history.log", "auto_release",
                                    "AUTO_RELEASE_OFF", "journal_share"})
RUNNER_DATA_OWN = frozenset({"reports", "alarm", "fundamentals"})


def link_engine_data(root: Path, engines: list[Path]) -> list[str]:
    """#376: install_runner.sh links the engine's data/ folders that existed when it ran. One the engine made since
    (data/alt of the new-listing watch, 9 Dec 2026) stayed out of the runner's reach, and its report read
    `nights_collected: 0`. Each tick links what is new, by the install script's rule: every entry of the first
    engine checkout's data/ that is not private, not the runner's own and not already in the runner's data/. Links
    only: nothing is copied, moved or removed. Returns the names linked."""
    data = root / "data"
    if not engines or not data.is_dir() or data.is_symlink():
        return []
    src = engines[0] / "data"
    if not src.is_dir():
        return []
    done = []
    for entry in sorted(src.iterdir()):
        n = entry.name
        if n in ENGINE_DATA_NOT_LINKED or n in RUNNER_DATA_OWN or n.startswith("."):
            continue
        dst = data / n
        if dst.exists() or dst.is_symlink():
            continue
        dst.symlink_to(entry)
        done.append(n)
    return done


def engine_journal(env: dict | None = None) -> Path:
    """The engine's journal: <KAIBOT_ENGINE_CHECKOUT, else ~/Projects/kaibot>/data/live/journal.sqlite."""
    env = os.environ if env is None else env
    checkout = Path(env.get(ENGINE_CHECKOUT_ENV) or default_engine_checkout()).expanduser()
    return checkout / "data" / "live" / "journal.sqlite"


def _same(a: Path, b: Path) -> bool:
    """The same folder: by device and inode when both exist (macOS folders are case-insensitive), else by path."""
    try:
        return os.path.samefile(a, b)
    except OSError:
        return a == b


def _inside(p: Path, folder: Path) -> bool:
    return any(_same(x, folder) for x in (p, *p.parents))


def own_checkout_problem(root: Path, engines: list[Path]) -> str | None:
    """Why this checkout may not run jobs: it is (or holds, or sits in) the engine's checkout, or its data/ links
    into the engine's data/live or data/runner, or data/ itself is a link. None when it is the runner's own."""
    r = root.resolve()
    for e in engines:
        if _same(r, e):
            return (f"the runner's checkout {r} is the engine's checkout: the runner works only in its own checkout "
                    f"(./scripts/install_runner.sh makes ~/Projects/kaibot-runner; docs/ops/research_runner.md)")
        if _inside(r, e) or _inside(e, r):
            return f"the runner's checkout {r} and the engine's checkout {e} are nested"
    data = root / "data"
    if data.is_symlink():
        return f"{data} is a link (the runner keeps its own data/; only folders inside it may link to the engine's)"
    if not data.is_dir():
        return None
    for child in data.iterdir():
        if not child.is_symlink():
            continue
        target = child.resolve()
        for e in engines:
            private = [(e / "data" / x).resolve() for x in ENGINE_DATA_PRIVATE]
            if _same(target, e) or _same(target, e / "data") or any(_inside(target, x) for x in private):
                return f"data/{child.name} links to the engine's {target}: never the engine's data/live or data/runner"
            if _inside(target, e) and not _inside(target, e / "data"):
                return f"data/{child.name} links into the engine's checkout outside its data/ ({target})"
    return None


# ---------------------------------------------------------------- state, locks, posting

LOG_MAX_BYTES = 10 * 1024 * 1024  # rotate data/runner/*.log at 10 MB
LOG_KEEP = 5  # runner.log.1 (newest) .. runner.log.5
JOB_LOG_KEEP_DAYS = 90  # data/runner/logs/<id>.log, one per job id: older ones go (audit 3 O-10, #892)
PING_ENV = "HEALTHCHECKS_RUNNER_PING_URL"
PING_FILE = "healthchecks_url"  # in data/runner: one line, the runner check's ping URL (chmod 600)
KEEPALIVE_S = 600  # success ping while a tick runs a long job (a heavy job may take 240 minutes)


def now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def log(state: Path, msg: str) -> None:
    line = f"{now()} {msg}"
    if sys.stdout.isatty():  # by hand; under launchd stdout is runner.log itself (no line twice)
        print(line, flush=True)
    with (state / "runner.log").open("a") as f:
        f.write(line + "\n")


def rotate_logs(state: Path, max_bytes: int = LOG_MAX_BYTES, keep: int = LOG_KEEP) -> list[str]:
    """Rotate every data/runner/*.log over `max_bytes`: x.log -> x.log.1 -> ... -> x.log.<keep> (the oldest goes).
    Copy, then truncate in place: launchd's stdout and stderr for this tick are open on runner.log in append mode,
    and they keep writing to the (now empty) file instead of following a renamed one. Returns the names rotated."""
    done = []
    for path in sorted(state.glob("*.log")):
        try:
            if not path.is_file() or path.is_symlink() or path.stat().st_size < max_bytes:
                continue
            for i in range(keep, 1, -1):
                older = path.with_name(f"{path.name}.{i - 1}")
                if older.exists():
                    os.replace(older, path.with_name(f"{path.name}.{i}"))
            shutil.copyfile(path, path.with_name(f"{path.name}.1"))
            with path.open("r+b") as f:
                f.truncate(0)
            done.append(path.name)
        except OSError as e:  # a rotation problem must never stop the tick
            print(f"{now()} log rotation of {path.name} failed: {type(e).__name__}", file=sys.stderr, flush=True)
    return done


def prune_job_logs(state: Path, keep_days: int = JOB_LOG_KEEP_DAYS, now_s: float | None = None) -> list[str]:
    """Delete data/runner/logs/<id>.log files not written for `keep_days` days (one file per job id, never rotated,
    so the folder only grew: audit 3 O-10). A job's result is in its issue comment and out/<id>.md; the log is the
    detail behind it. Only regular *.log files directly in logs/; never a link. Returns the names deleted."""
    folder = state / "logs"
    cutoff = (time.time() if now_s is None else now_s) - keep_days * 86400
    gone = []
    for path in sorted(folder.glob("*.log")) if folder.is_dir() else []:
        try:
            if path.is_symlink() or not path.is_file() or path.stat().st_mtime >= cutoff:
                continue
            path.unlink()
            gone.append(path.name)
        except OSError as e:  # pruning must never stop the tick
            print(f"{now()} job log pruning of {path.name} failed: {type(e).__name__}", file=sys.stderr, flush=True)
    return gone


def ping_url(state: Path, env: dict | None = None) -> str:
    """The runner check's ping URL: the environment, else the one line of data/runner/healthchecks_url; '' if none."""
    url = ((os.environ if env is None else env).get(PING_ENV) or "").strip()
    if not url:
        with contextlib.suppress(OSError, UnicodeDecodeError):
            url = (state / PING_FILE).read_text().splitlines()[0].strip() if (state / PING_FILE).exists() else ""
    return url.rstrip("/") if url.startswith("https://") else ""


TRACKING_PAGE = Path("docs") / "research" / "results" / "tracking" / "trend_momentum.json"


TRACKING_WEEKLY = "gate-c-tracking"  # the weekly entry of queue.yaml that regenerates the page


def last_regeneration(done: dict, weekly: str = TRACKING_WEEKLY):
    """The New York date of the newest successful run of the weekly tracking job in done.json, else None."""
    best = None
    pat = re.compile(rf"{re.escape(weekly)}-\d{{4}}-w\d{{2}}")
    for jid, e in (done or {}).items():
        if not (isinstance(e, dict) and pat.fullmatch(str(jid)) and e.get("status") == "ok"):
            continue
        try:
            at = datetime.strptime(str(e.get("finished")), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
        except ValueError:
            continue
        d = at.astimezone(_sessions().ET).date()
        best = d if best is None or d > best else best
    return best


def tracking_alarm(root: Path, today=None, done: dict | None = None) -> str | None:
    """#1241/#1251 (audit 4 R-1, R-12): the live-against-replay drift alarm, read from the tracking page on main in
    this checkout: stop rule 2 fired on the pooled record, or the page is older than 8 days on a weekday after a
    missed weekly regeneration (`done`: the runner's done.json, for the newest run of the weekly job). A checkout
    without the tracking folder (a test's mini root) has nothing to say. `today`: the New York date."""
    f = root / TRACKING_PAGE
    if not f.parent.is_dir():
        return None
    sys.path.insert(0, str(ROOT / "src"))
    from kaibot.evaluation import tracking

    try:
        page = json.loads(f.read_text())
    except (OSError, ValueError):
        page = None
    today = today or wall_now().astimezone(_sessions().ET).date()
    return tracking.alarm(page if isinstance(page, dict) else None, today, last_regeneration(done or {}))


def tick_problem(res: dict, free: int | None) -> str | None:
    """What a person should look at after this tick, else None. A tick that found the lock busy is no problem (a
    tick by hand beside launchd's); everything else that kept jobs from running is. #1251: so is the tracking
    drift alarm (`tracking_alarm`)."""
    for key, what in (("_refused", "refused"), ("_paused", "paused"), ("_error", "cannot read queue or allow-list"),
                      ("_unchecked", "ran nothing"), ("_held", "held for more than a day"),
                      ("_token", "cannot send its results"), ("_failing", "alarm, a job keeps failing"),
                      ("_tracking", "drift alarm")):
        if key in res:
            return f"runner {what}: {redact(str(res[key]))[:300]}"
    return disk_problem(free)


@contextlib.contextmanager
def keepalive(pinger, every_s: float = KEEPALIVE_S, red=lambda: False):
    """A success ping every `every_s` while the block runs (a long job), from a daemon thread; none while `red()`
    (#1966: it would turn a check that must stay red green)."""
    stop = threading.Event()

    def beat():
        while not stop.wait(every_s):
            if not red():
                pinger.send("success", "research runner: a job is running")

    t = threading.Thread(target=beat, daemon=True)
    t.start()
    try:
        yield
    finally:
        stop.set()
        t.join(5)


class _NoPing:
    """No runner check set up: the alarms are off, and the tick says nothing about it (every 15 minutes)."""

    def send(self, kind: str, body: str = "") -> None:
        pass

    def wait(self, timeout: float = 0) -> None:
        pass


def report(pinger, res: dict, free: int | None) -> str | None:
    """The tick's ping: /fail with the reason, else success with what it did. Returns the problem, if any."""
    why = tick_problem(res, free)
    if why:
        pinger.send("fail", f"kaibot {why}")
    elif "_locked" not in res:
        ran = ", ".join(f"{k} {v}" for k, v in sorted(res.items())) or "nothing to run"
        pinger.send("success", f"research runner tick: {ran}"[:1000])
    pinger.wait()
    return why


def load_done(state: Path) -> dict:
    p = state / "done.json"
    return json.loads(p.read_text()) if p.exists() else {}


def save_done(state: Path, done: dict) -> None:
    fd, tmp = tempfile.mkstemp(dir=state, prefix=".done.")
    with os.fdopen(fd, "w") as f:
        json.dump(done, f, indent=1, sort_keys=True)
    os.replace(tmp, state / "done.json")


@contextlib.contextmanager
def try_lock(path: Path):
    """A non-blocking exclusive flock; yields True when held, False when another process holds it."""
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        yield True
    finally:
        os.close(fd)


def other_sec_running(patterns, run=subprocess.run) -> str | None:
    """The command line of another bulk SEC fetcher on this machine (from `ps`), else None."""
    if not patterns:
        return None
    try:
        ps = run(["ps", "-Ao", "pid=,command="], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return "ps failed"  # unknown: treat as busy
    me = os.getpid()
    for line in ps.stdout.splitlines():
        pid, _, cmd = line.strip().partition(" ")
        if pid.isdigit() and int(pid) != me and "research_runner" not in cmd and any(p in cmd for p in patterns):
            return cmd[:120]
    return None


def runner_token(env: dict | None = None) -> tuple[str | None, str]:
    """(the runner's fine-grained token, "") or (None, why not). #711: the file of KAIBOT_RUNNER_GH_TOKEN_FILE (else
    ~/Projects/kaibot-secrets/runner_gh_token) must be a regular file (not a link) of this user, mode 600 or tighter,
    holding one fine-grained token (github_pat_...). A classic token (ghp_) reaches every repository of the account and
    gh's own login (gho_) is the owner's full login: both are refused, as is anything else. Never logged."""
    env = os.environ if env is None else env
    path = Path(env.get(GH_TOKEN_FILE_ENV) or DEFAULT_GH_TOKEN_FILE).expanduser()
    try:
        st = path.lstat()
    except FileNotFoundError:
        return None, f"no runner token file {path} (scripts/runner_token.sh --install)"
    except OSError:
        return None, f"{path} cannot be checked"
    if not stat.S_ISREG(st.st_mode):
        return None, f"{path} is not a regular file"
    if st.st_uid != os.getuid():
        return None, f"{path} belongs to another user"
    if st.st_mode & 0o077:
        return None, f"{path} is readable by others (mode {stat.S_IMODE(st.st_mode):o}): chmod 600 it"
    try:
        token = path.read_text(encoding="ascii").strip()
    except (OSError, UnicodeDecodeError):
        return None, f"{path} cannot be read"
    if not FINE_GRAINED_RE.fullmatch(token):
        kind = {"ghp_": "a classic token", "gho_": "gh's own login token", "ghs_": "an app installation token",
                "ghu_": "a user-to-server token"}.get(token[:4], "not a token")
        return None, f"{path} holds {kind}, not a fine-grained token (github_pat_...)"
    return token, ""


def token_file_missing(env: dict | None = None) -> bool:
    """True only when there is nothing at all at the token file's path (not even a dangling link)."""
    env = os.environ if env is None else env
    try:
        Path(env.get(GH_TOKEN_FILE_ENV) or DEFAULT_GH_TOKEN_FILE).expanduser().lstat()
    except FileNotFoundError:
        return True
    except OSError:
        return False
    return False


def gh_credentials(state: Path, env: dict | None = None) -> tuple[str, dict[str, str] | None, str]:
    """Which GitHub identity gh and the push use (#711): ("token", env, "") with the runner's own token; ("owner",
    env, why) with the owner's gh login, ONLY while no token file exists and none was ever used (Product, 26 Nov
    2026: nothing stops before the setup); ("refused", None, why) otherwise. Never both, never a fall-back from a
    token file that is there but bad."""
    token, why = runner_token(env)
    seen = Path(state) / TOKEN_SEEN
    if token is not None:
        if not seen.exists():
            with contextlib.suppress(OSError):
                seen.write_text(f"{now()} the runner's own token is in use: the owner's gh login is never used "
                                "again (#711)\n")
        return "token", _token_env(state, token, env), ""
    if not token_file_missing(env):
        return "refused", None, why
    if seen.exists():
        return "refused", None, (f"{why}; a runner token was in use before ({seen.name}), so the owner's gh login "
                                 "is not used")
    base = dict(os.environ if env is None else env)
    base.pop("PYTHONPATH", None)
    base.pop("PYTHONUNBUFFERED", None)
    base["GIT_TERMINAL_PROMPT"] = "0"
    return "owner", base, why


def gh_env(state: Path, env: dict | None = None) -> dict[str, str] | None:
    """The environment of every gh call and of the push (`gh_credentials`), or None when nothing may be used."""
    return gh_credentials(state, env)[1]


def _token_env(state: Path, token: str, env: dict | None) -> dict[str, str]:
    """The job's short list, the runner's token as GH_TOKEN and an empty gh config folder of the runner's own
    (data/runner/gh), so neither gh nor git can fall back to the owner's login."""
    cfg = Path(state) / "gh"
    with contextlib.suppress(OSError):
        cfg.mkdir(mode=0o700, parents=True, exist_ok=True)
    out = job_env(env)
    out.pop("PYTHONPATH", None)
    out.pop("PYTHONUNBUFFERED", None)
    out |= {"GH_TOKEN": token, "GH_CONFIG_DIR": str(cfg), "GH_PROMPT_DISABLED": "1", "GH_NO_UPDATE_NOTIFIER": "1",
            "GIT_TERMINAL_PROMPT": "0"}
    return out


def gh_ready(run=subprocess.run, env: dict | None = None) -> bool:
    """gh is installed and the runner's token signs in. `env`: `gh_env(...)`; None (no token) is never ready."""
    if env is None or not shutil.which("gh"):
        return False
    try:
        return run(["gh", "auth", "status", "--hostname", "github.com"], capture_output=True, text=True,
                   timeout=30, env=env).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def gh_post(endpoint: str, payload: dict, state: Path, run=subprocess.run, env: dict | None = None) -> str | None:
    """POST to the REST API with gh (the payload from a JSON file, never on a command line). Its stdout, or None."""
    if env is None:
        return None
    fd, tmp = tempfile.mkstemp(dir=state, prefix=".gh.", suffix=".json")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(payload, f)
        r = run(["gh", "api", "--method", "POST", endpoint, "--input", tmp], capture_output=True, text=True,
                timeout=60, env=env)
        return r.stdout if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None
    finally:
        with contextlib.suppress(OSError):
            os.unlink(tmp)


_REPO_NOW: dict[str, str] = {}


def post_repo(repo: str, state: Path, run=subprocess.run, env: dict | None = None) -> str | None:
    """The name to POST and push to. The owner renames the repository (docs/ops/one_kaibo_folder.md) and GitHub does
    not promise to pass a POST on from the old name: a name of this repository (`repo` in allowed.yaml) is turned into
    the one GitHub gives for its number. GitHub silent: `repo` as it is, as before. Another repository answers under
    both names: None, nothing is sent."""
    if repo not in github_repo.NAMES or repo in _REPO_NOW:
        return _REPO_NOW.get(repo, repo)
    answers = [github_repo.ask(name, run, env) for name in (repo, *(n for n in github_repo.NAMES if n != repo))]
    name = next((n for n in map(github_repo.confirmed, answers) if n), None)
    if name:
        _REPO_NOW[repo] = name
        return name
    if any(isinstance(a, dict) and a.get("id") for a in answers):
        log(state, f"not sent to GitHub: {repo} is not this repository any more (its number differs)")
        return None
    return repo


def post(repo: str, issue: int, body: str, state: Path, run=subprocess.run) -> bool:
    """POST the comment on the issue (REST), with the runner's token only (#711)."""
    mode, env, why = gh_credentials(state)
    if mode == "refused":
        log(state, f"not posted to GitHub: {why}")
    if not gh_ready(run, env):
        return False
    repo = post_repo(repo, state, run, env)
    return repo is not None and gh_post(f"repos/{repo}/issues/{int(issue)}/comments", {"body": body[:60000]}, state,
                                        run, env) is not None


# ---------------------------------------------------------------- #837: only a commit whose checks passed

REQUIRED_CHECK = "python"  # the check branch protection requires (.github/workflows/ci.yml)
CHECK_OK = ("success", "skipped", "neutral")
CHECKS_PER_PAGE = 100
GITHUB_API = "https://api.github.com"


def _anonymous_get(url: str, timeout: float = 30) -> str:
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json",
                                               "User-Agent": "kaibot-research-runner"})
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 (a fixed https URL)
        return r.read(2_000_000).decode("utf-8", "replace")


def commit_checks(repo: str, sha: str, state: Path, run=subprocess.run, get=_anonymous_get) -> list[dict] | str:
    """The latest check runs of `sha`'s own push to main ({name, status, conclusion}), or why they could not be read.
    R3-OPS-1: GitHub hangs every nightly run on main's newest commit too, more each night; only the runs of the event
    `push` are read (the same jobs as on the pull request), so a red nightly run stops no job. A push run that is red or
    unfinished while none of its checks says so (a job not created yet) is an entry of its own. gh with the runner's
    credentials (`gh_credentials`) when it can sign in; otherwise anonymous GETs (no credentials of any kind: the
    repository is public). Fails closed: anything unexpected is a reason, never an empty list."""
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        return f"no commit to check ({sha!r})"
    _, env, _ = gh_credentials(state)
    signed_in = gh_ready(run, env)

    def ask(endpoint: str, key: str) -> list[dict]:
        endpoint = f"repos/{repo}/{endpoint}per_page={CHECKS_PER_PAGE}"
        if signed_in:
            r = run(["gh", "api", endpoint], capture_output=True, text=True, timeout=60, env=env)
            if r.returncode != 0:
                raise RuntimeError(f"gh api failed ({redact(r.stderr.strip())[:200]})")
            text = r.stdout
        else:
            text = get(f"{GITHUB_API}/{endpoint}")
        doc = json.loads(text)
        if not isinstance(doc[key], list) or int(doc["total_count"]) > len(doc[key]):
            raise RuntimeError(f"{doc.get('total_count')} {key}, more than one page of {CHECKS_PER_PAGE}")
        return doc[key]

    def entry(c: dict) -> dict:
        return {"name": str(c["name"]), "status": str(c["status"]), "conclusion": str(c.get("conclusion"))}

    try:
        found: list[dict] = []
        for w in ask(f"actions/runs?event=push&head_sha={sha}&", "workflow_runs"):
            if w["event"] != "push" or w["head_sha"] != sha:
                raise RuntimeError("GitHub answered with another commit's runs")
            its = [entry(c) for c in ask(f"check-suites/{int(w['check_suite_id'])}/check-runs?", "check_runs")]
            if not _passed(entry(w)) and all(_passed(c) for c in its):
                its.append(entry({**w, "name": f"workflow {w['name']}"}))
            found += its
        return found
    except RuntimeError as e:
        return str(e)
    except (OSError, subprocess.SubprocessError, urllib.error.URLError, ValueError, KeyError, TypeError) as e:
        return f"{type(e).__name__}: {redact(str(e))[:200]}"


def _passed(c: dict) -> bool:
    return c["status"] == "completed" and c["conclusion"] in CHECK_OK


def checks_verdict(checks: list[dict] | str) -> tuple[str, str] | None:
    """None when every check of the commit passed and the required one is among them; else (kind, why) with kind
    "red" (a check failed), "waiting" (still running, or CI has not reported) or "unreadable"."""
    if isinstance(checks, str):
        return "unreadable", f"cannot read the commit's checks: {checks}"
    red = sorted(f"{c['name']} ({c['conclusion']})" for c in checks
                 if c["status"] == "completed" and c["conclusion"] not in CHECK_OK)
    if red:
        return "red", f"red check(s) on the commit: {', '.join(red)[:300]}"
    pending = sorted(c["name"] for c in checks if c["status"] != "completed")
    if pending:
        return "waiting", f"check(s) still running: {', '.join(pending)[:300]}"
    if not any(c["name"] == REQUIRED_CHECK for c in checks):
        return "waiting", f"no {REQUIRED_CHECK!r} check on the commit yet"
    return None


def note_held(state: Path, why: str | None) -> str | None:
    """R3-OPS-1: keep since when main's checks have let no job start (`why`; None: they do, or no job is due), and
    return the alarm's text once that has lasted longer than HELD_ALARM."""
    f = state / HELD
    if why is None:
        f.unlink(missing_ok=True)
        return None
    since = _load_json(f).get("since")
    try:
        long = wall_now() - datetime.fromisoformat(since) > HELD_ALARM
    except (TypeError, ValueError):
        since, long = wall_now().isoformat(timespec="seconds"), False
        _save_json(f, {"since": since})
    return f"no job has started since {since}: {why}" if long else None


def git_pull(root: Path, run=subprocess.run) -> str:
    env = {**job_env(), "GIT_TERMINAL_PROMPT": "0"}
    env.pop("PYTHONPATH", None)
    try:
        br = run(["git", "-C", str(root), "rev-parse", "--abbrev-ref", "HEAD"], capture_output=True, text=True,
                 timeout=30, env=env).stdout.strip()
        if br != "main":
            return f"not pulled: the checkout is on {br!r}, not main"
        r = run(["git", "-C", str(root), "pull", "--ff-only", "--quiet"], capture_output=True, text=True,
                timeout=120, env=env)
        return "pulled" if r.returncode == 0 else f"pull failed ({redact(r.stderr.strip())[:300]}); using local queue"
    except (OSError, subprocess.SubprocessError) as e:
        return f"pull failed ({type(e).__name__}); using local queue"


def head_sha(root: Path, run=subprocess.run) -> str:
    try:
        return run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True,
                   timeout=30).stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


# ---------------------------------------------------------------- the checkout after a job


def _git_env(push_env: dict | None = None) -> dict[str, str]:
    """git's environment: the job's short list, or for the push only `gh_env` (the runner's token, #711)."""
    env = dict(push_env) if push_env is not None else job_env()
    env.pop("PYTHONPATH", None)
    env.pop("PYTHONUNBUFFERED", None)
    env |= {"GIT_TERMINAL_PROMPT": "0", "GIT_LITERAL_PATHSPECS": "1"}
    return env


def _git(root: Path, *args: str, run=subprocess.run, push_env: dict | None = None, timeout: int = 120):
    """One git command (an argv, no shell). A CompletedProcess; returncode -1 when git could not be run."""
    cmd = ["git", "-C", str(root), *args]
    try:
        return run(cmd, capture_output=True, text=True, errors="surrogateescape", timeout=timeout,
                   env=_git_env(push_env))
    except (OSError, subprocess.SubprocessError) as e:
        return subprocess.CompletedProcess(cmd, -1, "", type(e).__name__)


def checkout_changes(root: Path, run=subprocess.run) -> list[str] | None:
    """Every changed path in the checkout: tracked (staged or not), deleted, renamed (both names) and untracked.
    Files git ignores (data/, .venv/) are not changes. None when git status fails (treated as not clean)."""
    r = _git(root, "status", "--porcelain=v1", "-z", "--untracked-files=all", "--ignore-submodules=none", run=run)
    if r.returncode != 0:
        return None
    paths: list[str] = []
    tokens = iter(r.stdout.split("\0"))
    for entry in tokens:
        if len(entry) < 4:
            continue
        paths.append(entry[3:])
        if "R" in entry[:2] or "C" in entry[:2]:  # a rename or copy: the next token is the old name
            paths.append(next(tokens, ""))
    return paths


def inside_writes(path: str, writes: tuple[str, ...]) -> bool:
    return (bool(SAFE_PATH_RE.fullmatch(path)) and not {"..", "."} & set(path.split("/"))
            and any(path.startswith(w) for w in writes))


def _file_problem(root: Path, rel: str, home: str | None) -> str | None:
    """Why a file the job wrote may not be published (a link, too big, not text, or something redaction would hide)."""
    p = root / rel
    if not os.path.lexists(p):
        return None  # deleted: committing the deletion publishes nothing
    st = os.lstat(p)
    if not stat.S_ISREG(st.st_mode):
        return "not a regular file (a link or a folder)"
    if st.st_size > MAX_FILE_BYTES:
        return f"larger than {MAX_FILE_BYTES // 1_000_000} MB"
    try:
        text = p.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return "not UTF-8 text"
    if redact(text, home) != text:
        return "holds text that redaction would hide (a key, token, email or the home path)"
    return None


def _fenced(lines: list[str]) -> str:
    # a non-UTF-8 file name arrives surrogate-escaped from git: shown as \udcxx, never written out raw
    text = "\n".join(lines).encode("utf-8", "backslashreplace").decode("utf-8")
    text = redact(text).replace("`", "'")
    return f"```text\n{text}\n```"


def _hold(paths: list[str], why: str) -> dict:
    shown = paths[:20] + ([f"... and {len(paths) - 20} more"] if len(paths) > 20 else [])
    note = (f"**Warning:** the job left changes in the checkout on the research Mac that the runner will not "
            f"commit: {why}. The runner left them as they are and **runs no more jobs** until the checkout is "
            f"clean again (the owner commits, moves or removes them; nothing was deleted).\n\n{_fenced(shown)}\n")
    return {"checkout": "held", "note": note, "reason": redact(why)[:300]}


TRIALS_FILE = Path("data") / "trials.jsonl"


def trials_stamp(root: Path) -> dict:
    """#708: the trial registry as the job left it: sha256 of the bytes, rows (non-empty lines) and bytes. Read in
    chunks, never parsed. A missing file is stated, never an error (a results PR still opens)."""
    f = root / TRIALS_FILE
    out: dict = {"path": TRIALS_FILE.as_posix()}
    try:
        if not f.is_file():
            return {**out, "present": False}
        h, rows, size, last = hashlib.sha256(), 0, 0, b"\n"
        with f.open("rb") as fh:
            pending = b""
            while chunk := fh.read(1 << 20):
                h.update(chunk)
                size += len(chunk)
                lines = (pending + chunk).split(b"\n")
                pending = lines.pop()
                rows += sum(1 for ln in lines if ln.strip())
                last = chunk[-1:]
            rows += 1 if pending.strip() else 0
        return {**out, "present": True, "sha256": h.hexdigest(), "rows": rows, "bytes": size,
                "ends_with_newline": last == b"\n"}
    except OSError as e:
        return {**out, "present": None, "error": type(e).__name__}


def trials_line(stamp: dict | None) -> str:
    """One Markdown line for the commit message and the PR body."""
    if not stamp:
        return "Trial registry (data/trials.jsonl): not read."
    if stamp.get("present") is False:
        return "Trial registry (data/trials.jsonl): **missing** in the runner's checkout after the job."
    if stamp.get("present") is None:
        return f"Trial registry (data/trials.jsonl): could not be read ({stamp.get('error')})."
    tail = "" if stamp.get("ends_with_newline") else " (the last line has no newline: a cut-off row?)"
    return (f"Trial registry (data/trials.jsonl) after the job: sha256 `{stamp['sha256']}`, {stamp['rows']} rows, "
            f"{stamp['bytes']} bytes{tail}.")


MIRROR_TIMEOUT_S = 300
MIRROR_STATUSES = ("match", "mismatch", "unverified")


def mirror_registry(python: str, root: Path = ROOT, run=subprocess.run) -> dict:
    """#1246 (audit 4 R-7): after every job, `scripts/trial_registry.py mirror` copies the trials the database lacks
    into kaibot.trial_registry as the helper (migration 0068) and compares the table with the file. A child process,
    like a job: the runner itself never opens helper.env. Returns its JSON answer, or {"status": "unverified", "why"}
    when it gave none."""
    cmd = [python, str(root / "scripts" / "trial_registry.py"), "mirror", "--data", str(root / "data")]
    try:
        p = run(cmd, cwd=str(root), env=job_env(), capture_output=True, text=True, timeout=MIRROR_TIMEOUT_S)
    except (OSError, subprocess.SubprocessError) as e:
        return {"status": "unverified", "why": f"the mirror did not run ({type(e).__name__})"}
    try:
        d = json.loads(p.stdout or "")
    except (ValueError, TypeError):
        d = None
    if not isinstance(d, dict) or d.get("status") not in MIRROR_STATUSES:
        return {"status": "unverified", "why": f"the mirror gave no answer (exit {p.returncode})"}
    return d


def mirror_line(m: dict | None) -> str:
    """One Markdown line on the database copy of the registry, for the commit, the PR body and the job comment."""
    head = "Trial registry mirror (kaibot.trial_registry, #1246):"
    if not m:
        return f"{head} not run."
    if m.get("status") == "match":
        return (f"{head} match, {m.get('file_trials')} trials in the file and in the table (ids sha256 "
                f"`{m.get('file_ids_sha256')}`), {m.get('added', 0)} added after this job.")
    if m.get("status") == "mismatch":
        return (f"{head} **MISMATCH**: {m.get('file_trials')} trials in the file, {m.get('database_rows')} rows in "
                f"the table ({m.get('only_in_database', 0)} only in the table), {m.get('added', 0)} added after this "
                f"job. This pull request stays a draft until they agree.")
    return (f"{head} **not verified** ({m.get('why') or 'no answer'}). This pull request stays a draft until the "
            f"copy is verified (migration 0068 applied, helper.env in place).")


def _pr_text(job: Job, res: dict, sha: str, paths: list[str],
             trials: dict | None = None, mirror: dict | None = None) -> tuple[str, str, str]:
    """The commit message, the PR title and the PR body (all redacted; no home path, no secrets). #708: both carry
    the trial registry's sha256 and row count (`trials_stamp`). #1246: and the database copy's state
    (`mirror_line`); a PR whose copy does not match is titled so (and opened as a draft by `settle_checkout`)."""
    folders = ", ".join(job.spec.writes)
    title = f"Research runner: results of job {job.id} ({job.spec.target})"
    cmd = " ".join([job.spec.target, *job.args])
    what = (f"The research runner on the research Mac ran `{cmd}` (job {job.id}, status {res['status']}, exit "
            f"{res.get('rc')}, main @ {sha[:12]}) and committed the {len(paths)} changed file(s) it wrote under "
            f"{folders}. The runner never pushes to main; review and merge this pull request to keep the results.")
    if job.note:
        what += f" Label: {job.note}."
    reg = trials_line(trials) + ("" if mirror is None else "\n\n" + mirror_line(mirror))
    message = f"{title}\n\n{what}\n\n{reg}\n"
    if mirror is not None and mirror.get("status") != "match":
        title = f"[draft: trial registry not mirrored] {title}"
    shown = paths[:60] + ([f"... and {len(paths) - 60} more"] if len(paths) > 60 else [])
    body = f"{what}\n\n{reg}\n\nJob comment: #{job.issue}\n\nFiles:\n\n{_fenced(shown)}\n"
    return redact(message), redact(title), redact(body)


def settle_checkout(job: Job, res: dict, sha: str, cfg: Config, root: Path, state: Path,
                    run=subprocess.run, home: str | None = None, mirror: dict | None = None) -> dict:
    """After a job: a clean checkout stays as it is. Changes only inside the job's `writes` folders are committed on
    runner/<id>, pushed with gh's credentials to that branch (never main), opened as a PR, and the checkout goes
    back to main (only those paths change on disk). Any other change, or anything unexpected, is held: nothing is
    committed or removed, and the runner pauses until the checkout is clean."""
    paths = checkout_changes(root, run)
    if paths is None:
        return _hold([], "git status failed")
    if not paths:
        return {"checkout": "clean", "note": ""}
    outside = [p for p in paths if not inside_writes(p, job.spec.writes)]
    if outside:
        where = ", ".join(job.spec.writes) or "nothing (no writes: folder in allowed.yaml)"
        return _hold(outside, f"{len(outside)} changed path(s) outside the job's output folders ({where})")
    if len(paths) > MAX_COMMIT_FILES:
        return _hold(paths, f"more than {MAX_COMMIT_FILES} changed files")
    if (b := _git(root, "rev-parse", "--abbrev-ref", "HEAD", run=run).stdout.strip()) != "main":
        return _hold(paths, f"the checkout is on {b!r}, not main")
    head = _git(root, "rev-parse", "HEAD", run=run).stdout.strip()
    upstream = _git(root, "rev-parse", "--verify", "--quiet", "refs/remotes/origin/main", run=run).stdout.strip()
    if not head or head != upstream:
        return _hold(paths, "local main is not origin/main (local commits, or the last pull failed)")
    bad = [f"{p}: {why}" for p in paths if (why := _file_problem(root, p, home))]
    if bad:
        return _hold(bad, f"{len(bad)} file(s) may not be published")
    branch = BRANCH_PREFIX + job.id
    if _git(root, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}", run=run).returncode == 0:
        return _hold(paths, f"a local branch {branch} already exists")
    message, title, body = _pr_text(job, res, sha, paths, trials_stamp(root), mirror)
    draft = mirror is not None and mirror.get("status") != "match"  # #1246: not mergeable until the copy agrees

    if _git(root, "checkout", "-q", "-b", branch, run=run).returncode != 0:
        return _hold(paths, f"could not create the branch {branch}")
    committed = all(_git(root, "add", "-A", "--", *paths[i:i + 100], run=run).returncode == 0
                    for i in range(0, len(paths), 100))
    committed = committed and _git(
        root, "-c", f"user.name={GIT_USER[0]}", "-c", f"user.email={GIT_USER[1]}", "-c", "commit.gpgsign=false",
        "commit", "-q", "--no-verify", "-m", message, run=run).returncode == 0
    if not committed:  # back to main with the changes still on disk (same commit), and pause
        _git(root, "reset", "-q", run=run)
        _git(root, "checkout", "-q", "main", run=run)
        _git(root, "branch", "-q", "-D", branch, run=run)
        return _hold(paths, "git could not commit them")

    pushed, url = False, None
    gh = shutil.which("gh")
    mode, genv, why = gh_credentials(state)
    if mode == "refused":
        log(state, f"not pushed: {why}")
    if gh and gh_ready(run, genv) and post_repo(cfg.repo, state, run, genv):
        helper = f"!{shlex.quote(gh)} auth git-credential"
        repo = post_repo(cfg.repo, state, run, genv)
        dest = f"https://github.com/{repo}.git"
        refspec = f"refs/heads/{branch}:refs/heads/{branch}"
        if not branch.startswith(BRANCH_PREFIX) or not refspec.startswith(f"refs/heads/{BRANCH_PREFIX}"):
            raise RuntimeError("the runner never pushes to main")  # unreachable: ids cannot make "main"
        # every other helper off (a url-specific one from `gh auth setup-git` or the keychain included): only gh,
        # and gh only with the runner's token (GH_TOKEN, its own empty config folder)
        pushed = _git(root, "-c", "credential.helper=", "-c", "credential.https://github.com.helper=",
                      "-c", f"credential.helper={helper}", "push", "--no-verify",
                      "--porcelain", dest, refspec, run=run, push_env=genv, timeout=180).returncode == 0
        if pushed:
            out = gh_post(f"repos/{repo}/pulls", {"title": title, "head": branch, "base": "main", "body": body,
                                                     **({"draft": True} if draft else {})},
                          state, run, genv)
            with contextlib.suppress(ValueError, TypeError, AttributeError):
                u = json.loads(out or "")["html_url"]
                url = u if re.fullmatch(rf"https://github\.com/{re.escape(str(repo))}/pull/[0-9]+", u) else None

    # back to clean main: the branch holds the files, and main == origin/main, so switching back changes only them
    _git(root, "checkout", "-q", "main", run=run)
    after = checkout_changes(root, run)
    on = _git(root, "rev-parse", "--abbrev-ref", "HEAD", run=run).stdout.strip()
    if after is None or after or on != "main":
        return _hold(after or [], f"the checkout is not clean main after the commit (branch {branch} kept)")
    if pushed:
        _git(root, "branch", "-q", "-D", branch, run=run)
    files = f"{len(paths)} file(s) under {', '.join(job.spec.writes)}"
    if url:
        note = f"Results: {files} committed on `{branch}`, pull request {url}. The checkout is back on clean main."
        return {"checkout": "pr", "note": note + "\n", "pr": url}
    if pushed:
        note = (f"Results: {files} pushed to the branch `{branch}`, but opening the pull request failed; open it "
                f"from that branch. The checkout is back on clean main.")
        return {"checkout": "pushed", "note": note + "\n"}
    note = (f"Results: {files} committed on the local branch `{branch}` on the research Mac, **not pushed** (gh is "
            f"missing, the runner's token is missing or refused, or the push failed). The checkout is back on clean "
            f"main.")
    return {"checkout": "committed", "note": note + "\n"}


def paused_reason(root: Path, state: Path, run=subprocess.run) -> str | None:
    """Why no job may start: the checkout is not clean. Clears data/runner/paused.json once it is clean again."""
    paths = checkout_changes(root, run)
    branch = _git(root, "rev-parse", "--abbrev-ref", "HEAD", run=run).stdout.strip()
    if branch.startswith(BRANCH_PREFIX):  # a results commit that did not get back to main
        return f"the checkout is on the runner's branch {branch!r}, not main"
    if paths is None or paths:
        what = "git status failed" if paths is None else f"{len(paths)} changed path(s)"
        held = None
        with contextlib.suppress(OSError, ValueError, AttributeError):
            held = json.loads((state / PAUSED).read_text()).get("job")
        return f"the checkout is not clean ({what}{f', held after job {held}' if held else ''})"
    with contextlib.suppress(FileNotFoundError):
        (state / PAUSED).unlink()
        log(state, "the checkout is clean again; jobs resume")
    return None


# ---------------------------------------------------------------- the quiet window around the close (#718)

# #1966 (Product, 22 Dec 2026): ONE window for ALL jobs, heavy or light. The close is 21:00 UTC in winter and 20:00
# in summer: a full session's window never ends before 21:30 UTC, so 20:00 to 21:30 UTC is quiet all year.
QUIET_BEFORE_CLOSE_MIN, QUIET_AFTER_CLOSE_MIN = 60, 30
QUIET_UNTIL_UTC = (21, 30)


def wall_now() -> datetime:
    """The time the quiet window is judged by (tests replace it)."""
    return datetime.now(UTC)


def _sessions():
    """kaibot.ingest.nyse_sessions (stdlib only). The runner's .venv does not install the package: it is read from
    this checkout's src/, as the jobs' PYTHONPATH does."""
    src = str(ROOT / "src")
    if src not in sys.path:
        sys.path.append(src)
    from kaibot.ingest import nyse_sessions

    return nyse_sessions


def quiet_window(at: datetime) -> tuple[datetime, datetime] | None:
    """The quiet window (UTC) of `at`'s New York day when `at` is before its end; None on a day without a session
    or once it is over."""
    ns = _sessions()
    day = at.astimezone(ns.ET).date()
    if not ns.is_session(day):
        return None
    close = ns.close_utc(day)
    lo = close - timedelta(minutes=QUIET_BEFORE_CLOSE_MIN)
    hi = close + timedelta(minutes=QUIET_AFTER_CLOSE_MIN)
    if not ns.early_close(day):
        hi = max(hi, close.replace(hour=QUIET_UNTIL_UTC[0], minute=QUIET_UNTIL_UTC[1]))
    return (lo, hi) if at < hi else None


def in_quiet(at: datetime) -> tuple[datetime, datetime] | None:
    w = quiet_window(at)
    return w if w and w[0] <= at else None


# ---------------------------------------------------------------- running a job


def run_job(job: Job, cmd: list[str], logfile: Path, popen=subprocess.Popen, env: dict | None = None,
            sleep=None) -> dict:
    t0 = datetime.now(UTC)
    status, rc, paused = "ok", None, 0.0
    sleep = sleep or time.sleep
    with logfile.open("w") as out:
        p = popen(cmd, cwd=str(ROOT), env=job_env() if env is None else env, stdin=subprocess.DEVNULL, stdout=out,
                  stderr=subprocess.STDOUT, start_new_session=True)
        left = job.spec.timeout_min * 60.0  # running time; a pause in the quiet window does not count
        try:
            while True:
                w = quiet_window(wall_now())
                until_quiet = (w[0] - wall_now()).total_seconds() if w else None
                if until_quiet is not None and until_quiet <= 0:  # the window: stop the job's group until it ends
                    paused += _pause_group(p, w[1], out, sleep)
                    continue
                step = left if until_quiet is None else min(left, until_quiet)
                try:
                    rc = p.wait(timeout=max(step, 0.0))
                    status = "ok" if rc == 0 else "failed"
                    break
                except subprocess.TimeoutExpired:
                    left -= step
                    if left <= 0:
                        raise
        except subprocess.TimeoutExpired:
            status = "timeout"
            _kill_group(p)
            rc = p.returncode
    res = {"status": status, "rc": rc, "minutes": (datetime.now(UTC) - t0).total_seconds() / 60, "finished": now()}
    if paused:
        res["paused_minutes"] = round(paused / 60, 1)
    return res


def _pause_group(p, until: datetime, out, sleep) -> float:
    """SIGSTOP the job's process group until `until` (the quiet window's end), then SIGCONT. Seconds paused."""
    t0 = wall_now()
    out.write(f"\n[research runner] {now()}: paused for the quiet window around the close, until "
              f"{until.strftime('%H:%M')} UTC (#718)\n")
    out.flush()
    with contextlib.suppress(ProcessLookupError, PermissionError, OSError):
        os.killpg(p.pid, signal.SIGSTOP)
    try:
        while (left := (until - wall_now()).total_seconds()) > 0:
            sleep(min(left, 60.0))
    finally:
        with contextlib.suppress(ProcessLookupError, PermissionError, OSError):
            os.killpg(p.pid, signal.SIGCONT)
    out.write(f"[research runner] {now()}: resumed\n")
    out.flush()
    return (wall_now() - t0).total_seconds()


def _kill_group(p) -> None:
    for sig, wait in ((signal.SIGTERM, 15), (signal.SIGKILL, 15)):
        with contextlib.suppress(ProcessLookupError, PermissionError, OSError):
            os.killpg(p.pid, sig)
        try:
            p.wait(timeout=wait)
            return
        except subprocess.TimeoutExpired:
            continue


def interrupted_comment(jid: str, entry: dict, blocked: list[str]) -> str:
    return (f"**Research runner** job `{jid}` was **interrupted**: it was started at {entry.get('started', '?')} "
            f"(`{entry.get('script', '?')}`) and its process is gone (the Mac or the runner stopped mid-job). It "
            "has no result and is never started again under this id. To run it, queue it again under a new id with "
            "the same script and arguments (#872).\n\n"
            + ("Jobs that need it and will not run until then: " + ", ".join(f"`{b}`" for b in blocked) + ".\n"
               if blocked else "No queued job names it in `needs` or depends on it as a results job.\n"))


def exhausted_comment(job: Job, used: int, allowed_reads: int) -> str:
    return (f"**Research runner** did not run weekly job `{job.id}` (`{job.spec.target}`): its hold-out opening "
            f"`{job.spec.holdout_opening}` has used {used} of its {allowed_reads} reads "
            "(data/holdout_access.jsonl in the runner's checkout). A further read needs a new opening committed to "
            "config/holdout.yaml and named in ops/runner/allowed.yaml (#874). Until then it is posted once a week.\n")


def blocked_comment(job: Job, why: list[str]) -> str:
    return (f"**Research runner** did not run job `{job.id}` (`{job.spec.target}`): it needs "
            + "; ".join(why) + ". It stays queued and runs on the first tick after its needs are met (#872).\n")


def dependencies(jobs: list, job: Job) -> list[str]:
    """The ids `job` waits for: its `needs`, and, for a job that writes docs/research/results/ (an export or a
    re-score) and has a `note`, every earlier queued job with the same note: the batch it summarises (#872)."""
    deps = list(job.needs)
    if job.note and RESULTS_DIR in job.spec.writes:
        for raw in jobs:
            if not isinstance(raw, dict):
                continue
            if raw.get("id") == job.id:
                break
            if raw.get("note") == job.note and isinstance(raw.get("id"), str) and raw["id"] not in deps:
                deps.append(raw["id"])
    return deps


def unmet(jobs: list, job: Job, done: dict) -> tuple[list[str], list[str]]:
    """(needs that failed for good: interrupted, failed, timed out or rejected, and not re-run ok under another id;
    needs not finished yet). A need is met when its id finished `ok`, or when a job queued AFTER it with the same
    script and arguments did (the same run queued again under a new id). An earlier job with the same arguments
    never counts: it is the older run the need was queued to replace (#812's re-runs repeat earlier jobs' args)."""
    order = [r for r in jobs if isinstance(r, dict) and isinstance(r.get("id"), str)]
    pos = {}
    for i, r in enumerate(order):
        pos.setdefault(r["id"], i)
    bad, waiting = [], []
    for d in dependencies(jobs, job):
        if (done.get(d) or {}).get("status") == "ok":
            continue
        if d in pos and any(
                (done.get(r["id"]) or {}).get("status") == "ok" and r.get("script") == order[pos[d]].get("script")
                and (r.get("args") or []) == (order[pos[d]].get("args") or []) for r in order[pos[d] + 1:]):
            continue
        st = (done.get(d) or {}).get("status")
        if st is None or st == "started":
            waiting.append(f"`{d}` (not finished)")
        else:
            bad.append(f"`{d}` ({st})")
    return bad, waiting


def recover_interrupted(cfg: Config, state: Path, done: dict, jobs: list, run) -> list[str]:
    """#872: every `started` entry found under the lock is `interrupted`: marked, kept in out/<id>.md, posted
    once on its issue (from the entry, else from the queue), with the jobs it now blocks."""
    found = [jid for jid, e in done.items() if isinstance(e, dict) and e.get("status") == "started"]
    if not found:
        return []
    by_id = {r["id"]: r for r in jobs if isinstance(r, dict) and isinstance(r.get("id"), str)}
    for jid in found:
        entry = done[jid]
        entry |= {"status": INTERRUPTED, "found": now()}
        save_done(state, done)  # before anything is posted: a second tick never reports it again
        waiting = []
        for raw in jobs:
            try:
                j = check_job(raw, cfg)
            except JobError:
                continue
            if j.id not in done and jid in dependencies(jobs, j):
                waiting.append(j.id)
        issue = entry.get("issue", (by_id.get(jid) or {}).get("posts_to_issue"))
        entry["posted"] = _deliver(cfg, state, jid, issue, interrupted_comment(jid, entry, waiting), run)
        save_done(state, done)
        log(state, f"{jid}: INTERRUPTED (started {entry.get('started', '?')}, no process); blocks: "
                   f"{', '.join(waiting) or 'nothing queued'}")
    return found


def prices_awaited(root: Path) -> str | None:
    """#1972: the session whose daily prices an `after_prices` job waits for, else None. When it cannot be told the job
    runs, as before (the script checks again before it reads anything)."""
    if str(ROOT / "src") not in sys.path:
        sys.path.append(str(ROOT / "src"))
    try:
        from kaibot.evaluation import tracking

        day = tracking.prices_awaited(root / "data" / "daily", wall_now())
    except Exception:  # noqa: BLE001 - a wait that fails must never stop the tick
        return None
    return None if day is None else day.isoformat()


def tick(*, root: Path = ROOT, state: Path = STATE, queue: Path = QUEUE, allowed: Path = ALLOWED, pull: bool = True,
         run=subprocess.run, popen=subprocess.Popen, python: str | None = None,
         engines: list[Path] | None = None, checks=None) -> dict:
    """One pass over the queue. Returns {id: status} for what this tick did (tests read it). Refused, before any
    pull or job, in the engine's checkout (`own_checkout_problem`; `engines` default: `engine_checkouts()`).
    #837: before its first job it reads the commit's checks (`checks(repo, sha, state, run)`, default
    `commit_checks`) and runs nothing unless they all passed."""
    engines = engine_checkouts() if engines is None else engines
    if why := own_checkout_problem(root, engines):
        try:
            log(state, f"refused: {why}; nothing pulled, no job run")
        except OSError:  # no state folder (a checkout the runner never ran in): stderr only, nothing created
            print(f"{now()} research runner refused: {why}", file=sys.stderr, flush=True)
        return {"_refused": why}
    state.mkdir(parents=True, exist_ok=True)
    (state / "out").mkdir(exist_ok=True)
    (state / "logs").mkdir(exist_ok=True)
    did: dict[str, str] = {}
    with try_lock(state / "runner.lock") as held:
        if not held:
            log(state, "another runner holds the lock; nothing to do")
            return {"_locked": "busy"}
        for name in rotate_logs(state):
            log(state, f"{name} reached {LOG_MAX_BYTES // 2**20} MB: rotated ({LOG_KEEP} kept)")
        if gone := prune_job_logs(state):
            log(state, f"{len(gone)} job log(s) older than {JOB_LOG_KEEP_DAYS} days deleted from logs/")
        if why := paused_reason(root, state, run):  # before the pull: a dirty checkout is never pulled or run in
            log(state, f"paused: {why}; no job runs until it is clean")
            return {"_paused": why}
        if pull:
            log(state, git_pull(root, run))
        try:  # #376: engine data folders made since the install (a report, never a reason to stop the tick)
            if linked := link_engine_data(root, engines):
                log(state, f"linked {', '.join(linked)} of the engine's data/ into the runner's data/ (new since the "
                           "install; read by the jobs)")
        except OSError as e:
            log(state, f"WARNING: could not link the engine's new data folders: {e}")
        mode, _, why = gh_credentials(state)
        if mode == "owner":  # #711, Product 26 Nov 2026: once per tick until the token is installed
            log(state, f"WARNING: owner login in use: the runner pushes and posts with the owner's gh login ({why}). "
                       "Install the runner token: scripts/runner_token.sh --install (docs/ops/research_runner.md)")
        elif mode == "refused":
            log(state, f"WARNING: the runner token is refused ({why}): nothing is pushed or posted until it is fixed")
        try:
            cfg = load_allowed(allowed, root)
            jobs = load_queue(queue)
            weekly = load_weekly(queue)
        except (JobError, yaml.YAMLError, OSError) as e:
            log(state, f"cannot read queue or allow-list: {redact(str(e))[:300]}")
            return {"_error": "config"}
        python = python or str(root / ".venv" / "bin" / "python")
        sha = head_sha(root, run)
        done = load_done(state)
        send_kept(cfg, state, done, run)
        for jid in recover_interrupted(cfg, state, done, jobs, run):
            did[jid] = INTERRUPTED
        blocked_seen = _load_json(state / BLOCKED)
        gate: tuple[str, str] | None | bool = False  # False: not asked yet (only a tick with a job to run asks)
        ran = 0
        at = wall_now()
        due = [r for r in (weekly_run(w, at) for w in weekly) if r is not None]  # #874: this week's runs
        for raw, wid in [*((r, "") for r in jobs), *due]:
            jid = raw.get("id") if isinstance(raw, dict) else None
            key = jid if isinstance(jid, str) and ID_RE.fullmatch(jid) else None
            if key and key in done:
                continue
            if ran >= cfg.max_jobs:
                log(state, f"max {cfg.max_jobs} jobs per tick reached; the rest wait for the next tick")
                break
            try:
                job = check_job(raw, cfg, wid)
            except JobError as e:
                if key is None:
                    log(state, f"skipping a job without a valid id: {e}")
                    continue
                done[key] = {"status": "rejected", "reason": str(e)[:300], "finished": now()}
                save_done(state, done)
                did[key] = "rejected"
                _deliver(cfg, state, key, raw.get("posts_to_issue"), rejected_comment(key, str(e)), run)
                log(state, f"{key}: rejected: {e}")
                continue
            bad, waiting = unmet(jobs, job, done)
            if bad or waiting:
                did[job.id] = "blocked" if bad else "waiting"
                log(state, f"{job.id}: {did[job.id]}, needs " + "; ".join(bad + waiting))
                if bad and blocked_seen.get(job.id) != bad:  # one comment per job and set of failed needs
                    blocked_seen[job.id] = bad
                    _save_json(state / BLOCKED, blocked_seen)
                    _deliver(cfg, state, job.id, job.issue, blocked_comment(job, bad + waiting), run)
                continue
            if job.spec.after_prices and (day := prices_awaited(root)):
                did[job.id] = "deferred"
                log(state, f"{job.id}: deferred, the daily prices of {day} are not there yet (#1972)")
                continue
            if job.spec.holdout_opening:  # #874: never a read the opening does not allow
                used, allowed_reads = holdout_reads(job.spec, root)
                if used >= allowed_reads:
                    done[job.id] = {"status": "exhausted", "finished": now(), "script": job.spec.target,
                                    "reads": used, "max_runs": allowed_reads}
                    save_done(state, done)
                    did[job.id] = "exhausted"
                    _deliver(cfg, state, job.id, job.issue, exhausted_comment(job, used, allowed_reads), run)
                    log(state, f"{job.id}: not run, opening {job.spec.holdout_opening} has used {used} of "
                               f"{allowed_reads} reads")
                    continue
            if w := in_quiet(wall_now()):
                did[job.id] = "deferred"
                log(state, f"{job.id}: deferred, jobs wait for the end of the quiet window around the close "
                           f"({w[1].strftime('%H:%M')} UTC)")
                continue
            if gate is False:
                gate = checks_verdict((checks or commit_checks)(cfg.repo, sha, state, run))
            if gate:
                kind, why = gate
                did[job.id] = "held"
                did["_unchecked" if kind == "unreadable" else "_checks"] = why
                if kind != "unreadable" and (long := note_held(state, why)):
                    did["_held"] = long
                log(state, f"no job runs on {sha[:12]}: {why}" + ("" if kind == "unreadable" else
                                                                   "; the next tick looks again"))
                break
            if job.spec.sec:
                with try_lock(state / "sec.lock") as sec_held:
                    other = None if not sec_held else other_sec_running(cfg.sec_patterns, run)
                    if not sec_held or other:
                        did[job.id] = "deferred"
                        log(state, f"{job.id}: deferred, another SEC job is running ({other or 'sec.lock held'})")
                        continue
                    held = _execute(job, cfg, state, done, did, sha, python, run, popen, root)
            else:
                held = _execute(job, cfg, state, done, did, sha, python, run, popen, root)
            ran += did.get(job.id) != "deferred"  # O8-7: a job that only waits takes no other job's place
            if held:
                log(state, f"paused after {job.id}: the checkout holds changes the runner will not commit")
                break
        # a job that waits for the quiet window or for prices was not asked about: the time goes on
        if gate is None or (gate is False and "deferred" not in did.values()):
            note_held(state, None)
    return did


def add_tracking_alarm(res: dict, root: Path = ROOT, state: Path = STATE, today=None) -> dict:
    """#1251: after a tick that ran (not refused, not locked), the drift alarm joins its result, so `report` pings
    /fail with it. Never stops anything: an unreadable page is a WARNING in the log."""
    if any(k in res for k in ("_refused", "_locked")):
        return res
    try:
        if why := tracking_alarm(root, today, load_done(state)):
            res["_tracking"] = why
            log(state, f"ALARM: {why}")
    except Exception as e:  # noqa: BLE001 - the alarm check never stops a tick
        with contextlib.suppress(OSError):
            log(state, f"WARNING: the tracking alarm could not be read ({type(e).__name__})")
    return res


def add_token_alarm(res: dict, state: Path = STATE, run=subprocess.run) -> dict:
    """R3-OPS-5: after a tick that ran, a runner token that is there but does not work joins its result, so `report`
    pings /fail until it does: a bad file at once, one GitHub does not take after TOKEN_ALARM."""
    if "_refused" in res or "_locked" in res:
        return res
    f = state / TOKEN_REFUSED
    mode, env, why = gh_credentials(state)
    if mode == "owner" or (mode == "token" and gh_ready(run, env)):
        f.unlink(missing_ok=True)
        return res
    since = str(_load_json(f).get("since") or wall_now().isoformat(timespec="seconds"))
    what = (f"the runner's token cannot be used ({why})" if mode == "refused" else
            f"{'GitHub does not take the token' if shutil.which('gh') else 'the gh command is missing'} since {since}")
    _save_json(f, {"since": since, "now": mode == "refused"})
    if token_red(state):
        res["_token"] = f"{what}; results stay on this Mac: see scripts/runner_token.sh --check"
        log(state, f"ALARM: {res['_token']}")
    return res


def token_red(state: Path) -> bool:
    """The alarm of `add_token_alarm` is on."""
    e = _load_json(state / TOKEN_REFUSED)
    try:
        return bool(e) and (bool(e.get("now")) or wall_now() - datetime.fromisoformat(e["since"]) >= TOKEN_ALARM)
    except (KeyError, TypeError, ValueError):
        return True


# ---------------------------------------------------------------- a job that keeps failing (#1966)


# numbers that ARE the reason (an HTTP status, an exit code, an errno); every other number is a time, an id or a count
_KEEP_NUMBER = re.compile(r"((?:HTTP|status|helper|exit|exit code|code|Errno|error)[ :=]*)(\d{1,3})\b", re.I)


def failure_reason(res: dict) -> tuple[str, str]:
    """(the reason without times, ids and paths, to compare two failures; the same line as printed, redacted)."""
    if res.get("status") == "timeout":
        return "stopped at its time limit", "stopped at its time limit"
    if res.get("error"):
        return f"did not start ({res['error']})", f"did not start ({res['error']})"
    lines = [ln.strip() for ln in str(res.get("tail") or "").splitlines()
             if ln.strip() and not ln.startswith("[research runner]")]
    if not lines:
        return (f"exit {res.get('rc')}, no output",) * 2
    said = redact(lines[-1])[:300]
    key = _KEEP_NUMBER.sub(lambda m: m[1] + "".join(chr(ord("A") + int(c)) for c in m[2]), said)
    key = re.sub(r"(?:~|\.{0,2})/[^\s'\",:;)]+", "<path>", key)
    key = re.sub(r"\b[0-9a-f]{7,}\b", "#", key)
    return re.sub(r"\d+(?:[.:-]\d+)*(?:T#?)?", "#", key), said


def note_outcome(state: Path, name: str, ok: bool, res: dict, at: str) -> str | None:
    """Count one finished run of `name` (a script, or the registry mirror). Returns the alarm's text when this run is
    the one that raises it: the second failure in a row for the same reason, or the third in a row for any. A success
    clears everything."""
    book = _load_json(state / FAILURES)
    if ok:
        if book.pop(name, None) is not None:
            _save_json(state / FAILURES, book)
        return None
    key, said = failure_reason(res)
    was = book.get(name) if isinstance(book.get(name), dict) else {}
    was = {} if was.get("waits") else was  # O8-7: a wait is no failure in the row
    same = int(was.get("same", 0)) + 1 if was.get("reason") == key else 1
    e = {"reason": key, "said": said, "same": same, "fails": int(was.get("fails", 0)) + 1,
         "since": was.get("since") or at}
    e["alarm"] = bool(was.get("alarm")) or same >= 2 or e["fails"] >= 3  # three in a row: whatever the reasons
    book[name] = e
    _save_json(state / FAILURES, book)
    return failing_text(name, e) if e["alarm"] and not was.get("alarm") else None


def note_wait(state: Path, name: str, res: dict, at: str) -> None:
    """One run of `name` that ended with WAITS_RC. A failure already counted stays and its waits are counted
    beside it, unless it was the same missing database function (the runs before this rule: the wait takes its place and
    the alarm ends)."""
    book = _load_json(state / FAILURES)
    was = book.get(name) if isinstance(book.get(name), dict) else {}
    kept = bool(was) and not was.get("waits") and "could not find the function" not in str(was.get("said")).lower()
    w = (was.get("waited") if kept else was if was.get("waits") else None) or {}  # a failure keeps the waits after it
    since = w.get("since") or at
    seen = w.get("days")
    days = sorted({*(seen if isinstance(seen, list) else [since[:10]]), at[:10]})[-WAIT_ALARM_DAYS:]  # UTC days
    try:
        long = datetime.fromisoformat(at) - datetime.fromisoformat(since) >= WAIT_ALARM and len(days) >= WAIT_ALARM_DAYS
    except ValueError:
        since, long = at, False
    e = {"since": since, "days": days, "said": failure_reason(res)[1], "alarm": long}
    book[name] = {**was, "waited": e, "alarm": bool(was.get("alarm")) or long} if kept else {"waits": True, **e}
    _save_json(state / FAILURES, book)


def failing_text(name: str, e: dict) -> str:
    if e.get("waits"):
        return f"{name} has waited since {e.get('since')} and could not start: {e.get('said')}"
    w = e.get("waited") or {}
    after = f"; it has waited since {w.get('since')} and could not start: {w.get('said')}" if w.get("alarm") else ""
    return f"{name} failed {e.get('fails')} times in a row since {e.get('since')}: {e.get('said')}{after}"


def failing(state: Path) -> list[str]:
    """The scripts whose alarm is on, one line each."""
    return [failing_text(n, e) for n, e in sorted(_load_json(state / FAILURES).items())
            if isinstance(e, dict) and e.get("alarm")]


def add_failing_alarm(res: dict, state: Path = STATE) -> dict:
    """After a tick that ran (not refused, not locked), a job that keeps failing joins its result, so `report` pings
    /fail on every tick until that script succeeds."""
    if "_refused" not in res and "_locked" not in res and (bad := failing(state)):
        res["_failing"] = "; ".join(bad)
    return res


def _execute(job, cfg, state, done, did, sha, python, run, popen, root) -> bool:
    """Run one job, settle the checkout, post the result. True when the runner must pause (changes held)."""
    done[job.id] = {"status": "started", "started": now(), "script": job.spec.target, "issue": job.issue}
    save_done(state, done)  # before the run: a job that crashes the Mac is not started again by the next tick
    cmd = argv(job, python)
    log(state, f"{job.id}: start {job.spec.target} {' '.join(job.args)}{' (nice 10)' if job.spec.heavy else ''}")
    logfile = state / "logs" / f"{job.id}.log"
    try:
        res = run_job(job, cmd, logfile, popen)
    except OSError as e:
        res = {"status": "failed", "rc": None, "minutes": 0.0, "finished": now(), "error": type(e).__name__}
    res["tail"] = tail(logfile, cfg.tail_lines) if logfile.exists() else ""
    if res.get("rc") == WAITS_RC:  # not started: nothing read, written or logged, so nothing to settle, mirror or post
        note_wait(state, job.spec.target, res, res["finished"])
        done.pop(job.id, None)
        save_done(state, done)
        did[job.id] = "deferred"
        log(state, f"{job.id}: deferred, it could not start yet and runs again at the next tick: "
                   f"{failure_reason(res)[1]}")
        return False
    mirror = mirror_registry(python, root, run)  # #1246: every job, whatever its status (a failed run may log rows)
    res["registry_mirror"] = mirror.get("status")
    settled = settle_checkout(job, res, sha, cfg, root, state, run, mirror=mirror)
    res["checkout_note"] = settled["note"] + mirror_line(mirror) + "\n"
    alarms = [note_outcome(state, job.spec.target, res["status"] == "ok", res, res["finished"]),
              note_outcome(state, MIRROR_NAME, mirror.get("status") == "match",
                           {"status": "failed", "tail": f"{mirror.get('status')}: {mirror.get('why') or ''}"},
                           res["finished"])]
    for text in filter(None, alarms):  # once per streak, in this run's own comment
        res["checkout_note"] += (f"\n**Alarm (#1966):** {text.replace('`', chr(39))}\n\n"
                                 "The runner's check is red until it succeeds.\n")
        log(state, f"ALARM: {text}")
    if settled["checkout"] == "held":
        (state / PAUSED).write_text(json.dumps({"job": job.id, "since": now(), "reason": settled["reason"]}))
    body = comment(job, res, sha)
    posted = _deliver(cfg, state, job.id, job.issue, body, run)
    done[job.id] = ({k: v for k, v in res.items() if k not in ("tail", "checkout_note")}
                    | {"script": job.spec.target, "posted": posted, "checkout": settled["checkout"]}
                    | ({"pr": settled["pr"]} if settled.get("pr") else {}))
    save_done(state, done)
    did[job.id] = res["status"]
    log(state, f"{job.id}: {res['status']} rc={res['rc']}; "
               + (f"posted on #{job.issue}" if posted else f"NOT posted (gh missing or not logged in); "
                  f"see {state / 'out' / (job.id + '.md')}") + f"; checkout {settled['checkout']}")
    return settled["checkout"] == "held"


def _load_json(path: Path) -> dict:
    try:
        d = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def _save_json(path: Path, d: dict) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1, sort_keys=True))
    os.replace(tmp, path)


def _deliver(cfg, state, jid, issue, body, run) -> bool:
    (state / "out" / f"{jid}.md").write_text(body)
    ok_issue = isinstance(issue, int) and not isinstance(issue, bool) and 0 < issue < 10**7
    if not ok_issue:
        return False
    sent = post(cfg.repo, issue, body, state, run)
    mode, env, _ = gh_credentials(state)
    if not sent and mode != "owner" and not gh_ready(run, env):  # R3-OPS-5: the token's fault: sent once it works
        _save_json(state / UNSENT, {**_load_json(state / UNSENT), jid: {"issue": issue, "tries": 0}})
    return sent


def send_kept(cfg, state: Path, done: dict, run=subprocess.run) -> None:
    """R3-OPS-5: post the comments that waited for a working token, each once (at most UNSENT_TRIES tries)."""
    kept = _load_json(state / UNSENT)
    if not kept or not gh_ready(run, gh_env(state)):
        return
    for jid, e in list(kept.items()):
        try:
            body = (state / "out" / f"{jid}.md").read_text()
        except OSError:
            body = ""
        sent = bool(body) and post(cfg.repo, e["issue"], body, state, run)
        e["tries"] += 1
        if sent or not body or e["tries"] >= UNSENT_TRIES:
            del kept[jid]
        _save_json(state / UNSENT, kept)
        log(state, f"{jid}: kept comment " + (f"sent on #{e['issue']}" if sent else
                                              f"not sent (try {e['tries']} of {UNSENT_TRIES}); see out/{jid}.md"))
        if sent and isinstance(done.get(jid), dict):
            done[jid]["posted"] = True
            save_done(state, done)


def main(argv_: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--check", action="store_true", help="validate the queue against the allow-list; run nothing")
    ap.add_argument("--no-pull", action="store_true", help="do not git pull first")
    ap.add_argument("--clear-failure", metavar="SCRIPT",
                    help="put away the alarm of a script that keeps failing and will not be run again; run nothing")
    a = ap.parse_args(argv_)
    if a.clear_failure:
        book = _load_json(STATE / FAILURES)
        if a.clear_failure not in book:
            print(f"no failure on record for {a.clear_failure}; on record: {', '.join(sorted(book)) or 'none'}")
            return 1
        del book[a.clear_failure]
        _save_json(STATE / FAILURES, book)
        log(STATE, f"alarm of {a.clear_failure} put away by hand")
        return 0
    if a.check:
        cfg = load_allowed()
        bad = 0
        at = wall_now()
        for raw, wid in [*((r, "") for r in load_queue()), *(weekly_run(w, at, False) for w in load_weekly())]:
            try:
                j = check_job(raw, cfg, wid)
                print(f"ok      {j.id}: {j.spec.target} {' '.join(j.args)} -> #{j.issue}"
                      + (f" (needs {', '.join(j.needs)})" if j.needs else "")
                      + (f" (weekly from {raw.get('weekday')}, opening {j.spec.holdout_opening})" if j.weekly else ""))
            except JobError as e:
                bad += 1
                print(f"REJECT  {raw.get('id') if isinstance(raw, dict) else raw!r}: {e}")
        return 1 if bad else 0
    url = ping_url(STATE)
    pinger = Pinger(url) if url else _NoPing()
    with keepalive(pinger, red=lambda: bool(failing(STATE)) or token_red(STATE)):
        res = add_token_alarm(add_failing_alarm(add_tracking_alarm(tick(pull=not a.no_pull))))
    if why := report(pinger, res, disk_free(str(ROOT))):
        with contextlib.suppress(OSError):
            log(STATE, f"alarm: {why}")
    return 3 if "_refused" in res else 1 if "_error" in res else 0


if __name__ == "__main__":
    sys.exit(main())
