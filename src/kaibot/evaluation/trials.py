"""One trial registry (decision 15 section 7; audit F5).

Every replay, walk-forward and ablation logs one row per RUN. A row's `n_trials` is the number of CONFIGURATIONS
that run searched (a tuned walk-forward: grid size x folds; a plain replay: 1). The deflated Sharpe needs the
number of configurations, so every consumer counts with `count_configurations` here: the walk-forward scripts
(`scripts/walk_forward.py::logged_trials`), `scripts/trial_report.py`, the M4 gate report and gate v2. Before this
module the walk-forward summed `n_trials` (8,286) while the live gate counted rows (a few dozen), so the live
deflated Sharpe was barely deflated.

Where the registry lives
- `data/trials.jsonl` on the research machine (scripts only ever open it with "a");
- the table `kaibot.trial_registry` (migration 0015, append-only by trigger) once the stakeholder has applied it;
- the older `kaibot.trial` table (config replays), read as one more source.
`load` merges what it can read and removes duplicates by trial id, so a run that is in the file and in the
database counts once. Nothing is ever undercounted on purpose: a line that cannot be parsed still counts as one
configuration, and a duplicated id keeps the larger `n_trials`.

Inside the engine container the file is looked for at `$KAIBOT_TRIALS_FILE`, then `<repo>/data/trials.jsonl`,
then `$KAIBOT_DATA_DIR/trials.jsonl` (docs/ops/gate_v2.md describes the mount).

Standard library only: the engine imports this module through `gate_report`.
"""

from __future__ import annotations

import contextlib
import functools
import hashlib
import json
import logging
import math
import os
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

TRIALS_ENV = "KAIBOT_TRIALS_FILE"
DATA_ENV = "KAIBOT_DATA_DIR"
TABLE = "trial_registry"  # migration 0015
LEGACY_TABLE = "trial"  # migration 0001: config replays only
PAGE = 1000  # PostgREST returns at most 1,000 rows a request on Supabase
MAX_PAGES = 500
SQRT_252 = math.sqrt(252)
# #702 (gate v3.1, decision 18 s.6): the annualised Sharpe of a trial's ACTIVE return (the sleeve minus SPY at its
# own exposure, as gate v3's S4 tests it). `daily_sharpe_ann` is the Sharpe of the ABSOLUTE return and stays for
# gate v2 and the M4 gate; rows that logged only that are flagged and not used for S4's variance.
ACTIVE_SHARPE = "daily_active_sharpe_ann"


# ---------------------------------------------------------------- one row


def configurations_of(row: Mapping[str, Any]) -> int:
    """Configurations one registry row stands for: its `n_trials` when that is a whole number >= 0, else 1.

    0 is a run that searched nothing new: a report of a configuration counted in another row, such as the same
    frozen rule at 2x costs or under the stress fill (`scripts/momentum_core.py` logs those with 0). Anything
    unreadable or negative counts as 1, never less than the run itself."""
    v = row.get("n_trials")
    if isinstance(v, bool) or v is None:
        return 1
    try:
        n = int(v)
    except (TypeError, ValueError, OverflowError):
        return 1
    return n if n >= 0 else 1


def trial_id(row: Mapping[str, Any]) -> str | None:
    """The id that makes a run unique across the file and the database, or None when the row has none.

    A config replay is written twice by `scripts/run_config_replays.py`: to `kaibot.trial` without an id and to
    the file as `config_r<run>_v<version>`. Both get that id here, so the replay counts once."""
    tid = row.get("trial_id")
    if isinstance(tid, str) and tid.strip():
        return tid.strip()
    p = row.get("params")
    if isinstance(p, Mapping) and p.get("kind") == "config" and p.get("run_id") is not None \
            and p.get("config_version") is not None:
        return f"config_r{p['run_id']}_v{p['config_version']}"
    return None


def _content_id(row: Mapping[str, Any], seen: dict[str, int]) -> str:
    """Id for a row without one: a hash of its content plus how many identical rows came before it in the same
    source. Two identical lines in one file are two runs; the same line read from two sources is one."""
    h = hashlib.sha256(json.dumps(row, sort_keys=True, default=str).encode()).hexdigest()[:32]
    k = seen.get(h, 0)
    seen[h] = k + 1
    return f"sha256:{h}#{k}"


def with_ids(rows: Iterable[Mapping[str, Any]]) -> list[dict]:
    """The rows of ONE source, each with a `trial_id` (its own, a derived one, or a content hash)."""
    seen: dict[str, int] = {}
    out = []
    for r in rows:
        r = dict(r)
        r["trial_id"] = trial_id(r) or _content_id(r, seen)
        out.append(r)
    return out


def merge(*sources: Iterable[Mapping[str, Any]]) -> list[dict]:
    """Rows of several sources as one registry: one row per trial id, keeping the larger `n_trials`. The rows as
    LOGGED (`push` copies these); the rows as COUNTED are `apply_reruns(merge(...))` (decision 21)."""
    out: dict[str, dict] = {}
    for src in sources:
        for r in with_ids(src):
            have = out.get(r["trial_id"])
            if have is None or configurations_of(r) > configurations_of(have):
                out[r["trial_id"]] = r
    return list(out.values())


# ---------------------------------------------------------------- decision 21: re-runs (#873, audit 3 S-9)


@dataclass(frozen=True)
class Defect:
    """A named data or reporting defect, recorded BEFORE its re-runs (decision 21). A row of one of its report
    families (`families`: trial-id prefixes, the scripts its re-runs were queued for), logged before `fixed_at`, is
    replaced in the count by a row of the same configuration logged from `fixed_at` to `until`: the old row stays
    in the file, flagged `superseded_by`, and counts 0; the re-run counts its own n_trials. A run of the same
    configuration outside that window, or of another report family, is a new trial (#873: an ablation's next
    version is not a re-run)."""

    id: str                          # the issue: "812", "708"
    fixed_at: datetime               # the fix (or the re-runs' queueing) is on main from this time, UTC
    until: datetime                  # the re-run window closes: a later run of the configuration counts again
    what: str
    families: tuple[str, ...]        # trial-id prefixes of the report families the re-runs belong to
    pit_only: bool = False           # only point-in-time rows (#812: the shrunken point-in-time view)
    exclude: frozenset[str] = frozenset()
    exclude_prefixes: tuple[str, ...] = ()     # never a strategy whose name starts so

    def covers(self, row: Mapping[str, Any]) -> bool:
        st, tid = row.get("strategy"), str(row.get("trial_id", ""))
        if not isinstance(st, str) or st in self.exclude or not tid.startswith(self.families):
            return False
        if self.exclude_prefixes and st.startswith(self.exclude_prefixes):
            return False
        if self.pit_only:
            mode = row.get("universe_mode")
            if mode not in ("point_in_time", "pit") and not (mode is None and "_pit_" in tid):
                return False
        return True


def _utc(y, mo, d, h, mi, s=0) -> datetime:
    from datetime import UTC

    return datetime(y, mo, d, h, mi, s, tzinfo=UTC)


# Append-only. A defect is added by the pull request that queues its re-runs, never after a re-run has posted.
RERUN_DEFECTS: tuple[Defect, ...] = (
    Defect("708", _utc(2026, 11, 26, 14, 44, 43), _utc(2026, 11, 30, 23, 59, 59),
           "eleven runs' daily files had no exposure column (#678); re-run with the same data and settings, one more "
           "output column (queued by #778)",
           # the walk-forward experiments, the two intraday one-shots, the SPY rule's cost re-run
           families=("balanced_wf_A_exp-", "oneshots_news_continuation_", "oneshots_orb_stocks_in_play_",
                     "spy_cost_rerun_")),
    Defect("812", _utc(2026, 11, 27, 18, 22), _utc(2026, 12, 31, 23, 59, 59),
           "the point-in-time view held 501 of the 726 keys until #817 merged; re-run on the 726-key view (#820, #870)",
           families=("core_balanced_", "trend_momentum_gbm_", "index_core_trend_momentum_", "near_close_1550_",
                     "oneshots_", "engine_"),
           pit_only=True,
           # SPY only, so no stock list to be wrong about: the index core and every SPY rule (named spy_*)
           exclude=frozenset({"index_core"}), exclude_prefixes=("spy_",)),
    # #876 (audit 3 S-7, #703): the engine-path SPY run's daily files had no intraday exposure, so gate v3 could not
    # score its timing benchmark; #931 (merged 30 Nov 2026 09:20:04 UTC) makes scripts/spy_engine.py write
    # `exposure_intraday`. Its re-run is the owner's, by hand (the runner refuses *_engine.* targets): same rule,
    # level and settings, one more output column. The window runs to the experiment's review (31 Jan 2027).
    Defect("876", _utc(2026, 11, 30, 9, 20, 4), _utc(2027, 1, 31, 23, 59, 59),
           "the engine-path SPY run's daily files had no intraday exposure (`exposure_intraday`, #931); re-run "
           "scripts/spy_engine.py with the same settings, one more output column (the owner's run, #876), and "
           "scripts/spy_cost_rerun.py, which writes the same daily rows (the runner's job, #876)",
           # spy_cost_rerun_ added on 5 Dec 2026, before any re-run of either family was logged (#876)
           families=("spy_engine_", "spy_cost_rerun_")),
)
_RUN_STAMP = re.compile(r"_?20\d{6}T\d{6}")


def config_key(row: Mapping[str, Any]) -> tuple[str, str] | None:
    """One configuration across runs: the strategy and the trial id without its run time. Every replay script
    names a trial `<report tag>_<label>` and the tag carries the run time (`..._20261113T084508`); the rest of the
    tag (set, level, universe, index cap) and the label stay, so two caps or two universes never share a key."""
    tid, st = row.get("trial_id"), row.get("strategy")
    if not isinstance(tid, str) or not isinstance(st, str) or not _RUN_STAMP.search(tid):
        return None
    return st, _RUN_STAMP.sub("", tid, count=1)


def _row_time(row: Mapping[str, Any]) -> datetime | None:
    from datetime import UTC

    v = row.get("ts")
    if not isinstance(v, str):
        return None
    try:
        t = datetime.fromisoformat(v.replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def apply_reruns(rows: list[dict], defects: tuple[Defect, ...] | None = None) -> list[dict]:
    """Decision 21: the rows as counted. A row is superseded (n_trials 0 as counted, `n_trials_logged` keeps the
    logged value, `superseded_by` names the replacement) when (a) a later row names its trial id in `supersedes`,
    or (b) it is in a recorded defect's scope, logged before the fix, and a row of the same configuration was logged
    at or after the fix. The file is never rewritten; only the count changes."""
    defects = RERUN_DEFECTS if defects is None else defects
    out = [dict(r) for r in rows]
    by_id = {r.get("trial_id"): r for r in out}
    replaced: dict[str, str] = {}
    for r in out:
        sup = r.get("supersedes")
        for old in (sup if isinstance(sup, list) else []):
            if isinstance(old, str) and old in by_id and old != r.get("trial_id"):
                replaced.setdefault(old, r["trial_id"])
    after: dict[tuple, list[tuple[datetime, dict]]] = {}
    for r in out:
        if (k := config_key(r)) is not None and (t := _row_time(r)) is not None:
            after.setdefault(k, []).append((t, r))
    for r in out:
        k, t = config_key(r), _row_time(r)
        if k is None or t is None or r.get("trial_id") in replaced:
            continue
        for d in defects:
            if t >= d.fixed_at or not d.covers(r):
                continue
            new = [x for x in after.get(k, ()) if d.fixed_at <= x[0] <= d.until and x[1] is not r]
            if new:
                replaced[r["trial_id"]] = min(new, key=lambda x: x[0])[1]["trial_id"]
                break
    for r in out:
        if (by := replaced.get(r.get("trial_id"))) is not None and r.get("superseded_by") is None:
            r["n_trials_logged"] = r.get("n_trials", 1)
            r["n_trials"] = 0
            r["superseded_by"] = by
    return out


def count_configurations(rows: Iterable[Mapping[str, Any]], unreadable: int = 0) -> int:
    """THE trial count: configurations tried, not rows. Sum of `n_trials` (1 when absent) over the distinct
    trials in `rows`, plus one for every line that could not be read."""
    return sum(configurations_of(r) for r in apply_reruns(merge(rows))) + int(unreadable)


# ---------------------------------------------------------------- the file


def read_jsonl(path: Path | str | None) -> tuple[list[dict], int]:
    """(rows, unreadable): the JSON objects of a registry file and the number of other non-blank lines."""
    if path is None or not Path(path).is_file():
        return [], 0
    rows, bad = [], 0
    for line in Path(path).read_text(errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            obj = None
        if isinstance(obj, dict):
            rows.append(obj)
        else:
            bad += 1
    return rows, bad


def count_file(path: Path | str | None) -> int:
    """Configurations logged in one registry file (0 when the file does not exist)."""
    rows, bad = read_jsonl(path)
    return count_configurations(rows, bad)


def registry_file(root: Path | str, env: Mapping[str, str] | None = None) -> Path:
    """Where the registry file is on this machine: `$KAIBOT_TRIALS_FILE` when set, else the first that exists
    of `<root>/data/trials.jsonl` and `$KAIBOT_DATA_DIR/trials.jsonl`, else `<root>/data/trials.jsonl`."""
    from kaibot.common import switches  # M10 1.23 (#448)

    env = os.environ if env is None else env
    if switches.get(TRIALS_ENV, env):
        return switches.get(TRIALS_ENV, env)
    default = Path(root) / "data" / "trials.jsonl"
    if default.is_file():
        return default
    data = switches.get(DATA_ENV, env)  # an empty one is refused at the engine's start; here "not set", as before
    if data and (data / "trials.jsonl").is_file():
        return data / "trials.jsonl"
    return default


REGISTRATIONS = ("prereg", "screen", "proposal", "config_replay")
CONFIG_REPLAY = "config_replay"  # Product, 22 Nov 2026: the config-panel replay worker's rows


def registration(row: Mapping[str, Any]) -> str | None:
    """#472 (M12 ticket 3.10): what registered this run, or None. A run is registered by its rule's
    pre-registration (`prereg_sha256`, the committed file's hash), by a committed screen batch (`variant: screen`
    with its `batch`), or by an entry of the proposals ledger (`variant: proposal` with its `proposal_id`).
    Product, 22 Nov 2026: the config-panel replay worker (`scripts/run_config_replays.py`) is not refused; its rows
    say `variant: config_replay`, count as trials, and are never eligible for a gate verdict (`verdict_eligible`)."""
    if row.get("variant") == CONFIG_REPLAY:
        return CONFIG_REPLAY
    if str(row.get("prereg_sha256") or "").strip():
        return "prereg"
    if row.get("variant") == "screen" and str(row.get("batch") or "").strip():
        return "screen"
    if row.get("variant") == "proposal" and str(row.get("proposal_id") or "").strip():
        return "proposal"
    return None


def verdict_eligible(row: Mapping[str, Any]) -> bool:
    """Whether a run may carry a gate verdict: only a pre-registered rule's run. Screen candidates, proposals and
    config-panel replays are counted trials, never verdicts."""
    return registration(row) == "prereg"


def require_registered(rule: str, root: Path | str | None = None) -> str:
    """The entry-point guard (#472): call it before ANY data is read or any backtest runs. Returns the sha256 of
    the rule's committed pre-registration, or raises `prereg.PreregError` with the reason. `append` is the
    backstop for the row; this is the refusal of the run."""
    from kaibot.evaluation import prereg as prereg_mod

    return prereg_mod.require(rule, root)


def guard(rule: str, root: Path | str | None = None) -> str:
    """`require_registered` for a script's entry point: an unregistered rule exits with the reason, before any
    data is read (SystemExit, so a refused run is a failed command)."""
    from kaibot.evaluation import prereg as prereg_mod

    try:
        return require_registered(rule, root)
    except prereg_mod.PreregError as e:
        raise SystemExit(f"no run: {e} (#472: every research run is registered before it reads data)") from None


def script_registry(value: str | None, data_dir: Path | str, *, fixture: bool) -> Path | None:
    """S6-6 (#1570): a research script's `--trials` as a path (default `<data>/trials.jsonl`). `''` means "no
    registry" and is for the committed fixture only: a run on the store with no trial rows would leave seen numbers
    that no count holds. Call it before any data is read (SystemExit, so a refused run is a failed command)."""
    if value == "":
        if not fixture:
            raise SystemExit("no run: --trials '' (no trial registry) is for the committed fixture only (--fixture); "
                             "a run on the store logs its trial rows (S6-6, #1570)")
        return None
    return Path(value or Path(data_dir) / "trials.jsonl")


def append_many(path: Path | str, rows: Iterable[Mapping[str, Any]], **kw) -> list[dict]:
    """`append` for each row, in order; every row is checked before any is written."""
    rows = [dict(r) for r in rows]
    for r in rows:
        if registration(r) is None or not isinstance(r.get("strategy"), str) or not r["strategy"].strip():
            raise ValueError(f"unregistered run in the batch of rows: {r.get('strategy')!r} (#472)")
    return [append(path, r, **kw) for r in rows]


@functools.lru_cache(maxsize=256)
def _accepted(rule: str, sha: str, root: str) -> bool:
    """Whether `sha` is a committed version of `rule`'s pre-registration (asks git once per rule and hash)."""
    from kaibot.evaluation import prereg as prereg_mod

    return prereg_mod.load(rule, root or None).accepts(sha)


def append_verified(path: Path | str, row: Mapping[str, Any], *, root: Path | str | None = None) -> dict:
    """S6-11 (#1596): `append` with the pre-registration hash checked against the committed file, for the research
    scripts (they already need git). The engine's own appends stay on `append` (standard library only)."""
    return append(path, row, verify_prereg=True, root=root)


def append(path: Path | str, row: Mapping[str, Any], *, verify_prereg: bool = False,
           root: Path | str | None = None) -> dict:
    """Append one run to the registry file and return the row as written. Never rewrites the file.

    `strategy` is required; `n_trials` must be a whole number >= 0 when given (default 1; 0 for a
    report of a configuration that another row counts). A file whose last
    line was cut off (a crashed run) gets a newline first, so the new row is not glued to the damaged one.

    #472: an UNREGISTERED run is refused (`registration`): no row without a pre-registration hash, a screen batch
    or a proposal id. `verify_prereg` also checks the hash against the rule's committed pre-registration
    (`evaluation.prereg`, which asks git; off by default so the engine's own imports stay standard-library)."""
    row = dict(row)
    if not isinstance(row.get("strategy"), str) or not row["strategy"].strip():
        raise ValueError("a trial row needs the rule's name in `strategy`")
    if registration(row) is None:
        raise ValueError(f"unregistered run of {row['strategy']!r}: a trial row needs its pre-registration's "
                         "`prereg_sha256`, a screen `batch`, a `proposal_id` or `variant: config_replay` (#472)")
    if verify_prereg and registration(row) == "prereg" and not _accepted(row["strategy"], str(row["prereg_sha256"]),
                                                                          str(root or "")):
        raise ValueError(f"{row['strategy']}: prereg_sha256 {row['prereg_sha256']!r} is not a committed "
                         "version of its pre-registration")
    n = row.get("n_trials", 1)
    if isinstance(n, bool) or not isinstance(n, int) or n < 0:
        raise ValueError(f"n_trials must be a whole number >= 0 (configurations searched), got {n!r}")
    row["n_trials"] = n
    line = json.dumps(row, default=str)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with _locked(path):  # #873 (O-8): the engine's and the runner's runs may share one file
        glue = ""
        if path.is_file() and path.stat().st_size:
            with path.open("rb") as fh:
                fh.seek(-1, os.SEEK_END)
                glue = "" if fh.read(1) == b"\n" else "\n"
        with path.open("a") as fh:
            fh.write(glue + line + "\n")
    return json.loads(line)


def copy_rows(path: Path | str, rows: Iterable[Mapping[str, Any]]) -> int:
    """#873 (O-8): append rows that another copy of the registry already holds, verbatim, under the lock (no
    registration check: they were logged once already). For `scripts/trial_registry.py union` only."""
    path = Path(path)
    lines = [json.dumps(dict(r), default=str) for r in rows]
    if not lines:
        return 0
    with _locked(path):
        glue = ""
        if path.is_file() and path.stat().st_size:
            with path.open("rb") as fh:
                fh.seek(-1, os.SEEK_END)
                glue = "" if fh.read(1) == b"\n" else "\n"
        with path.open("a") as fh:
            fh.write(glue + "\n".join(lines) + "\n")
    return len(lines)


class _locked:
    """An exclusive flock on `<registry>.lock` beside the file (where the OS has flock), so two checkouts
    appending to one registry never interleave a line. Without fcntl (Windows) it is a no-op."""

    def __init__(self, path: Path):
        # beside the RESOLVED file: the runner's data/trials.jsonl is a link to the engine's (install_runner.sh), so
        # both checkouts take the one lock next to the one file
        real = Path(path).resolve() if Path(path).exists() else Path(path)
        self.path, self.fh = Path(str(real) + ".lock"), None

    def __enter__(self):
        try:
            import fcntl
        except ImportError:  # pragma: no cover
            return self
        self.fh = self.path.open("a")
        fcntl.flock(self.fh, fcntl.LOCK_EX)
        return self

    def __exit__(self, *exc):
        if self.fh is not None:
            import fcntl

            fcntl.flock(self.fh, fcntl.LOCK_UN)
            self.fh.close()
        return False


# ---------------------------------------------------------------- the registry


@dataclass(frozen=True)
class Registry:
    rows: tuple[dict, ...]  # one per trial
    sources: tuple[str, ...] = ()  # what was read, for the report
    unreadable: int = 0  # lines that were not JSON objects; each counts as one configuration
    # #1441: why this is not the complete registry (fewer rows than the committed floor), or None. With a known
    # floor the gate scores as normal and counts the `missing` rows as trials of every family and book idea
    # (Product, 14 Dec 2026: the 367 rows lost on 10 Dec still count against every new result). A short registry
    # without a known floor (`missing` 0) is not scored: S4 and a book's chance test stay incomplete.
    short: str | None = None
    floor: int = 0  # the committed floor the registry was checked against (0: none)
    missing: int = 0  # rows below the floor: each a trial of unknown family, counted at least once
    # S6-15 (#1596; Product, 21 Dec 2026; decision 18 section 13, amendment of 21 Dec): the committed floor's
    # configurations (0: unknown). The lost rows count as the larger of `missing` and the configurations shortfall
    floor_configurations: int = 0

    @property
    def lost_configurations(self) -> int:
        """S6-15: the configurations the lost rows are counted as, against every family and book idea: the larger of
        the rows missing (each row is at least one configuration) and the configurations below the committed
        configuration floor. 0 when the registry is not short or no floor is known (then nothing is scored)."""
        if not (self.short and self.missing > 0):
            return 0
        return max(int(self.missing), int(self.floor_configurations) - self.configurations)

    @property
    def short_note(self) -> str | None:
        """The visible note on every mark that counts the lost rows; None when nothing is counted."""
        if not (self.short and self.missing > 0):
            return None
        return (f"registry short by {self.missing} rows; at least {self.lost_configurations} configurations counted "
                "for them")

    @property
    def counted_configurations(self) -> int:
        """The whole registry's configurations with the lost rows counted at the floor (S6-15: never below the
        committed configuration floor when the registry is short)."""
        return self.configurations + self.lost_configurations

    @property
    def configurations(self) -> int:
        return sum(configurations_of(r) for r in self.rows) + self.unreadable

    def by_strategy(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for r in self.rows:
            k = r.get("strategy") or "?"
            out[k] = out.get(k, 0) + configurations_of(r)
        return out

    def daily_sharpes(self) -> dict[str, list[float]]:
        """Per strategy, the daily (not annualised) Sharpe of every trial that logged one
        (`metrics.daily_sharpe_ann`). Their variance is the V of the deflated Sharpe."""
        out: dict[str, list[float]] = {}
        for r in self.rows:
            if r.get("superseded_by"):  # decision 21: a replaced run is not a trial of its own
                continue
            m = r.get("metrics")
            try:
                v = float((m if isinstance(m, Mapping) else {}).get("daily_sharpe_ann"))
            except (TypeError, ValueError):
                continue
            if math.isfinite(v):
                out.setdefault(r.get("strategy") or "?", []).append(v / SQRT_252)
        return out

    def active_daily_sharpes(self) -> dict[str, list[float]]:
        """#702: per strategy, the daily Sharpe of the ACTIVE return of every trial that logged one
        (`metrics.daily_active_sharpe_ann`). Gate v3's S4 takes its variance from these, never from the absolute
        Sharpes of `daily_sharpes`."""
        out: dict[str, list[float]] = {}
        for r in self.rows:
            if r.get("superseded_by"):  # decision 21: a replaced run is not a trial of its own
                continue
            m = r.get("metrics")
            try:
                v = float((m if isinstance(m, Mapping) else {}).get(ACTIVE_SHARPE))
            except (TypeError, ValueError):
                continue
            if math.isfinite(v):
                out.setdefault(r.get("strategy") or "?", []).append(v / SQRT_252)
        return out

    def absolute_only(self) -> dict[str, int]:
        """#702: per strategy, the trials that logged an absolute-return Sharpe and no active-return one (every row
        written before gate v3.1). They are flagged in S4's numbers and left out of its variance."""
        active = {k: len(v) for k, v in self.active_daily_sharpes().items()}
        out: dict[str, int] = {}
        for k, v in self.daily_sharpes().items():
            n = len(v) - active.get(k, 0)
            if n > 0:
                out[k] = n
        return out

    def superseded(self) -> dict[str, int]:
        """Decision 21: per defect-replaced strategy, the configurations its replaced rows had logged."""
        out: dict[str, int] = {}
        for r in self.rows:
            if r.get("superseded_by"):
                k = r.get("strategy") or "?"
                out[k] = out.get(k, 0) + configurations_of({"n_trials": r.get("n_trials_logged")})
        return out

    def summary(self) -> dict:
        sup = self.superseded()
        return {"configurations": self.configurations, "rows": len(self.rows), "runs": len(self.rows),
                "superseded_rows": sum(1 for r in self.rows if r.get("superseded_by")),
                "configurations_replaced_by_reruns": sum(sup.values()), "unreadable_lines": self.unreadable,
                "by_strategy": dict(sorted(self.by_strategy().items())), "sources": list(self.sources),
                **({"short": self.short} if self.short else {}),
                **({"short_by": self.missing, "floor": self.floor, "note": self.short_note,
                    "short_by_configurations": self.lost_configurations,
                    "floor_configurations": self.floor_configurations}
                   if self.short_note else {})}


def _select_all(store, table: str, columns: str) -> list[dict]:
    """Every row of a table through PostgREST, a page at a time (a single request is capped at 1,000 rows)."""
    out, seen = [], set()
    for page in range(MAX_PAGES):
        rows = store.select(table, {"select": columns, "order": "id.asc", "limit": str(PAGE),
                                    "offset": str(page * PAGE)})
        new = [r for r in rows if r.get("id") not in seen]
        seen.update(r.get("id") for r in new)
        out += new
        if len(rows) < PAGE or not new:
            break
    return out


FLOOR_FILE = Path(__file__).with_name("registry_floor.json")  # #1441


def _committed(key: str, root: Path | str | None) -> int:
    best = 0
    with contextlib.suppress(OSError, ValueError, TypeError):
        best = int(json.loads(FLOOR_FILE.read_text()).get(key) or 0)
    if root is None:
        root = Path(__file__).resolve().parents[3]
    folder = Path(root) / "docs" / "research" / "results"
    for f in sorted(folder.glob("*.json")) if folder.is_dir() else ():
        with contextlib.suppress(OSError, ValueError, TypeError, AttributeError):
            reg = json.loads(f.read_text()).get("registry")
            if isinstance(reg, Mapping) and isinstance(reg.get(key), int) and not isinstance(reg[key], bool):
                best = max(best, int(reg[key]))
    return best


def committed_floor(root: Path | str | None = None) -> int:
    """#1441: the fewest rows a complete registry can hold: the larger of `registry_floor.json` (kept beside this
    module, only ever raised) and the most rows any committed result under docs/research/results read (its
    `registry.rows`). The registry is append-only, so its count never goes down; 0 when nothing is known."""
    return _committed("rows", root)


def committed_floor_configurations(root: Path | str | None = None) -> int:
    """S6-15: the fewest configurations a complete registry holds, read the same way as `committed_floor` (the
    floor file's `configurations` and every committed result's `registry.configurations`); 0 when unknown."""
    return _committed("configurations", root)


def _machine_registry(path: Path | str) -> bool:
    """#1441: is `path` this machine's registry (`registry_file`), the one the committed floor is about?"""
    root = Path(__file__).resolve().parents[3]
    try:
        return Path(path).resolve() == Path(registry_file(root)).resolve()
    except (OSError, ValueError):
        return False


def load(store=None, trials_file: Path | str | None = None, *, floor: int | None = None,
         floor_configurations: int | None = None) -> Registry:
    """The registry from every source that can be read: the database tables (when a store is given) and the
    file. A source that fails is skipped and named in `sources`; it never raises.

    #1441: `floor`, the fewest rows the complete registry holds (default: `committed_floor()` when `trials_file` is
    this machine's registry, else none). Fewer rows read in all marks the registry `short` and records how many
    are `missing`; the gate then counts them as trials of every family and book idea (#1441 follow-up).
    S6-15: `floor_configurations` (default: `committed_floor_configurations()` with the committed row floor, else
    0) counts those rows at the configuration floor when that is larger."""
    sources: list[list[dict]] = []
    notes: list[str] = []
    if store is not None:
        # The older table first: when the database cannot be reached at all, the second read is skipped, so a
        # network outage costs the day-end hook no more time than it did before the registry table existed.
        reachable = False
        try:
            rows = _select_all(store, LEGACY_TABLE, "id,strategy,params,metrics")
            sources.append([{k: v for k, v in r.items() if k != "id"} for r in rows])
            notes.append(f"table {LEGACY_TABLE}: {len(rows)} rows")
            reachable = True
        except Exception:  # noqa: BLE001
            log.warning("trial table unreadable; using the local trial log only")
            notes.append(f"table {LEGACY_TABLE}: not readable")
        if reachable:
            try:
                rows = [{**(r.get("row") or {}), "trial_id": r.get("trial_id"), "strategy": r.get("strategy"),
                         "n_trials": r.get("n_trials")}
                        for r in _select_all(store, TABLE, "id,trial_id,strategy,n_trials,row")]
                sources.append(rows)
                notes.append(f"table {TABLE}: {len(rows)} rows")
            except Exception as e:  # noqa: BLE001 - before migration 0015 the table does not exist
                log.debug("trial registry table not readable (%s)", type(e).__name__)
                notes.append(f"table {TABLE}: not readable (migration 0015 not applied?)")
    bad = 0
    if trials_file is not None:
        rows, bad = read_jsonl(trials_file)
        if Path(trials_file).is_file():
            sources.append(rows)
            notes.append(f"file {trials_file}: {len(rows)} rows" + (f", {bad} unreadable lines" if bad else ""))
        else:
            notes.append(f"file {trials_file}: not found")
    rows_all = tuple(apply_reruns(merge(*sources)))  # decision 21: rows as counted
    if floor is None:
        machine = trials_file is not None and _machine_registry(trials_file)
        floor = committed_floor() if machine else 0
        if floor_configurations is None:
            floor_configurations = committed_floor_configurations() if machine else 0
    have = len(rows_all) + bad
    short = None
    missing = 0
    if floor and have < floor:
        missing = floor - have
        short = (f"the trial registry read holds {have} rows ({'; '.join(notes) or 'no source'}), fewer than the "
                 f"{floor} a committed result read: it is not the complete registry (append-only, it never shrinks); "
                 f"the gate counts the {missing} missing rows, at the configuration floor (S6-15), as trials of every "
                 "family and book idea (#1441)")
        log.error("%s", short)
    return Registry(rows_all, tuple(notes), bad, short, int(floor or 0), missing, int(floor_configurations or 0))


# ---------------------------------------------------------------- the database copy (after migration 0015)


def _json_safe(x: Any) -> Any:
    """NaN and the infinities are not JSON (Postgres refuses them): null."""
    if isinstance(x, float) and not math.isfinite(x):
        return None
    if isinstance(x, Mapping):
        return {str(k): _json_safe(v) for k, v in x.items()}
    if isinstance(x, list | tuple):
        return [_json_safe(v) for v in x]
    return x


def _timestamp(v: Any) -> str | None:
    """The run's time when it is an ISO timestamp, else None (some old rows carry free text)."""
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")).isoformat()
    except ValueError:
        return None


def db_row(row: Mapping[str, Any]) -> dict:
    """One registry row in the shape of `kaibot.trial_registry` (the row must already carry a `trial_id`)."""
    return {"trial_id": str(row["trial_id"])[:300], "ts": _timestamp(row.get("ts")),
            "strategy": str(row.get("strategy") or "?")[:200], "n_trials": configurations_of(row),
            "row": _json_safe(dict(row))}


def push(store, rows: Iterable[Mapping[str, Any]]) -> int:
    """Copy the trials the database does not have yet into `kaibot.trial_registry`; returns how many were added.

    Insert only: the table refuses updates and deletes, so a trial that is already there is left alone.
    Needs migration 0015. Run it from the research machine (scripts/trial_registry.py push)."""
    have = {r.get("trial_id") for r in _select_all(store, TABLE, "id,trial_id")}
    new = [db_row(r) for r in merge(rows) if r["trial_id"] not in have]  # one row per trial: the id is unique
    for i in range(0, len(new), 200):
        store.insert(TABLE, new[i:i + 200], returning=False)
    return len(new)


# ---------------------------------------------------------------- #1246 (audit 4 R-7): the helper's mirror (0068)

MIRROR_BATCH = 200  # rows a call (0068 takes at most 500); a row is a few kB of metrics
MIRROR_IDS = 20000  # ids a call to kb_helper_trial_registry_missing


def ids_sha256(ids: Iterable[str]) -> str:
    """The sha256 of a set of trial ids, sorted by code point and joined by a newline: what 0068's
    `kb_helper_trial_registry_digest` computes over the table (`collate "C"`), so equal hashes mean equal sets."""
    return hashlib.sha256("\n".join(sorted(set(ids))).encode()).hexdigest()


def mirror(session, rows: Iterable[Mapping[str, Any]], *, send: bool = True) -> dict:
    """#1246: copy the trials the table lacks into `kaibot.trial_registry` through the helper's functions of
    migration 0068 (`session.rpc`, common/helper_session.py), then compare the table with the file.

    Insert only (the table refuses updates). `match` is true when the table holds exactly the file's trial ids
    (`ids_sha256` on both sides); a trial id the table has and the file lacks (a run logged on another machine) also
    makes it false, and is said in `only_in_database`. Without `send` nothing is written (a dry run)."""
    merged = merge(rows)
    by_id = {r["trial_id"]: r for r in merged}
    ids = sorted(by_id)
    missing: list[str] = []
    for i in range(0, len(ids), MIRROR_IDS):
        missing += list(session.rpc("kb_helper_trial_registry_missing", {"p_ids": ids[i:i + MIRROR_IDS]}) or [])
    added = 0
    if send:
        new = [db_row(by_id[t]) for t in missing if t in by_id]
        for i in range(0, len(new), MIRROR_BATCH):
            ans = session.rpc("kb_helper_trial_registry_append", {"p_rows": new[i:i + MIRROR_BATCH]}) or {}
            added += int(ans.get("added") or 0)
    digest = session.rpc("kb_helper_trial_registry_digest", {}) or {}
    file_hash = ids_sha256(ids)
    db_rows = int(digest.get("rows") or 0)
    out = {"file_trials": len(ids), "file_configurations_logged": sum(configurations_of(r) for r in merged),
           "missing_before": len(missing), "added": added, "database_rows": db_rows,
           "database_configurations_logged": int(digest.get("configurations_logged") or 0),
           "file_ids_sha256": file_hash, "database_ids_sha256": digest.get("ids_sha256"),
           "match": digest.get("ids_sha256") == file_hash}
    # rows in the table and not in the file: the table's count minus what the file and the table share
    out["only_in_database"] = max(db_rows - (len(ids) - (len(missing) - added)), 0)
    return out
