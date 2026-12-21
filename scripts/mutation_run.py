"""Mutation testing of one money-critical module within a time budget (M12 ticket 3.5, #467).

    PYTHONPATH=src python scripts/mutation_run.py run TARGET [--shard I/N] --minutes 40 [--jobs 4] [--out DIR]
    python scripts/mutation_run.py plan                  # the weekly workflow's matrix: every target's shards
    python scripts/mutation_run.py summary DIR... [--out summary.md] [--strict]

`run` copies the checkout (without .git, apps/, data/) into a scratch directory (the checkout itself is never
touched), adds a `[tool.mutmut]` section for the target of tests/mutation/targets.toml (mutate only that file, only
its lines the tests reach; run only the target's tests), and runs mutmut (the `mutation` dependency group) until
it is done or the budget is spent. mutmut records each mutant's result as it goes, so a run that runs out of time
still reports every mutant it tried; the rest are "not checked". It writes `<out>/<target>.json` (the counts and
every survivor with its diff) and `<out>/<target>.md`.

`summary` folds the JSON files of several targets into one Markdown table and the survivors' list: the body of the
tracking issue the weekly `mutation` workflow keeps up to date.

A run that must finish (#866, audit 3 T-10). On 29 Nov 2026 two targets spent their 40 minutes with a third and a
fifth of their mutants not tried, the journal's job filled the runner's disk and the summary then failed on its
empty results file, so no score was posted. Since then:
- a target of tests/mutation/targets.toml may have `shards = N`: its functions are split into N parts of about the
  same number of mutants (mutmut's own mutant names, largest function first, into the part with fewest), and each
  part runs in its own job (`run TARGET --shard I/N`, mutmut given that part's functions). `plan` prints the jobs;
- audit 6 T6-4 (#1685): a target may name `functions` (fnmatch patterns over mutmut's mangled names, such as
  `xǁLiveDailyǁ_gate_check` or `xǁ_Gateǁ*`): only their mutants are run and reported, so a 4,000-line module can
  be a target by the functions that send orders. A pattern that matches no function stops the run (a rename);
- each part reports only its own mutants, and `complete` means every one of them was tried;
- no file a test writes may grow past MAX_FILE_BYTES (a mutant that makes a journal grow without end is killed by
  the failed write, not by the disk);
- the tests run with their own temporary directory inside the scratch copy: entries older than PRUNE_AGE_S are
  removed while mutmut runs (a test killed by a mutant leaves its directory behind: tests/crash's disk images
  added up to the whole disk), and the run stops, as at the end of the budget, if the disk's free space falls
  under MIN_FREE_GB (`stopped: "disk"`, never an exception that loses the results);
- `summary` reads a missing or unreadable results file as a target with no result, folds a target's parts into
  one row, and with `--strict` exits 1 when any target or part is missing or did not finish, after writing the
  report: the scores are posted either way, and the workflow is red until every target finishes.

A survivor is a line the tests do not notice changing. Each one becomes a test (the issue names the mutant) or is
documented as equivalent (it cannot change behaviour) in tests/mutation/equivalent.toml (or a file of
tests/mutation/equivalent/) with the reason, after which
it is not reported again. #1155 (final v1 tests audit, finding 4): mutmut numbers mutants by their order among the
covered lines, so a name can come to mean another mutant. An entry carries `diff`, the hash of its mutant's changed
lines (`diff_hash` of `mutmut show`); a survivor counts as equivalent only when its own diff has that hash. One that
does not is reported as a survivor and its entry is listed as stale. An entry without `diff` still counts by name
(warn-only, counted in the report) until `hashes` / `apply-hashes` fill it in:

    python scripts/mutation_run.py hashes TARGET --out DIR   generate TARGET's mutants (no test of a mutant runs)
                                                             and write the hash of every entry's mutant
    python scripts/mutation_run.py apply-hashes DIR          write those hashes into the entries (diff = "...")
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import tomllib
from fnmatch import fnmatchcase
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGETS = ROOT / "tests" / "mutation" / "targets.toml"
EQUIVALENT = ROOT / "tests" / "mutation" / "equivalent.toml"
# more entries, one file per piece of work (#546: parallel branches each appending to the one file conflicted on
# every merge); every *.toml here is read after EQUIVALENT, in name order, with the same rules
EQUIVALENT_DIR = ROOT / "tests" / "mutation" / "equivalent"
SKIP = {".git", ".venv", ".tmp", "apps", "data", "logs", "mutants", "mutation-results", "results", ".mutmut-cache"}
SURVIVORS_SHOWN = 300  # per target, in the JSON (the Markdown shows fewer)
PRUNE_AGE_S = 20 * 60  # a test's temporary directory older than this is left over from a killed test
MIN_FREE_GB = 2.0  # stop mutmut (as at the end of the budget) before the disk fills
# no file the tests write may grow past this (RLIMIT_FSIZE): a journal mutant whose crash-world journal grew without
# end wrote 7 GB of WAL in two minutes (#866's trial run, journal part 3 of 4 stopped "disk nearly full"). Python
# ignores SIGXFSZ, so the write fails (EFBIG), the test fails, and the mutant counts as killed
MAX_FILE_BYTES = 512 * 2 ** 20


def load_targets() -> dict[str, dict]:
    return tomllib.loads(TARGETS.read_text())


def load_equivalent() -> list[dict]:
    """Every [[equivalent]] of tests/mutation/equivalent.toml and of tests/mutation/equivalent/*.toml."""
    files = [EQUIVALENT] if EQUIVALENT.exists() else []
    files += sorted(EQUIVALENT_DIR.glob("*.toml")) if EQUIVALENT_DIR.is_dir() else []
    out = []
    for f in files:
        es = tomllib.loads(f.read_text()).get("equivalent", [])
        for e in es:
            if not str(e.get("reason") or "").strip() or not e.get("mutant"):
                raise ValueError(f"{f}: every [[equivalent]] needs mutant and a reason: {e}")
        out += es
    return out


def shards_of(target: dict) -> int:
    n = int(target.get("shards", 1))
    if n < 1:
        raise ValueError(f"shards must be at least 1: {target}")
    return n


def parse_shard(text: str | None) -> tuple[int, int]:
    """'2/3' -> (2, 3); None -> (1, 1)."""
    if not text:
        return 1, 1
    i, _, n = text.partition("/")
    i, n = int(i), int(n)
    if not 1 <= i <= n:
        raise ValueError(f"shard {text}: want I/N with 1 <= I <= N")
    return i, n


def plan(only: str = "") -> list[dict]:
    """The weekly workflow's matrix: one entry per target and part (`only`: comma-separated targets, a trial)."""
    want = {x.strip() for x in only.split(",") if x.strip()}
    targets = load_targets()
    if want - set(targets):
        raise SystemExit(f"unknown target(s) {sorted(want - set(targets))}: {', '.join(targets)}")
    out = []
    for name, t in targets.items():
        if want and name not in want:
            continue
        n = shards_of(t)
        out += [{"target": name, "shard": f"{i}/{n}", "id": name if n == 1 else f"{name}-{i}of{n}"}
                for i in range(1, n + 1)]
    return out


def module_of(source: str) -> str:
    """src/kaibot/engine/flatten.py -> kaibot.engine.flatten (the prefix of mutmut's mutant names)."""
    return ".".join(Path(source).with_suffix("").parts[1:])


def split(weights: dict[str, float], n: int) -> list[list[str]]:
    """Functions (mangled name -> mutants) into n parts of about the same number of mutants: largest first, each
    into the part with the fewest so far (the lower part on a tie). The same source gives the same parts."""
    parts: list[list[str]] = [[] for _ in range(n)]
    load = [0.0] * n
    for f, w in sorted(weights.items(), key=lambda kv: (-kv[1], kv[0])):
        k = min(range(n), key=lambda j: (load[j], j))
        parts[k].append(f)
        load[k] += w
    return [sorted(p) for p in parts]


def function_weights(source: Path) -> dict[str, int]:
    """mutmut's own mutants of the file, counted per function (mangled name, e.g. `xǁFlattenǁ_md_stops`). All
    lines: the covered-only mutants mutmut runs are a subset, which is enough to balance the parts."""
    from mutmut.mutation.file_mutation import mutate_file_contents

    counts: dict[str, int] = {}
    for m in mutate_file_contents(str(source), source.read_text()).mutant_names:
        f = m.partition("__mutmut_")[0]
        counts[f] = counts.get(f, 0) + 1
    return counts


def function_of(key: str) -> str:
    """kaibot.engine.flatten.xǁFlattenǁ_md_stops__mutmut_3 -> xǁFlattenǁ_md_stops."""
    return key.partition("__mutmut_")[0].rpartition(".")[2]


def config(target: dict) -> str:
    def lst(xs):
        return "[" + ", ".join(json.dumps(x) for x in xs) + "]"

    return ("\n[tool.mutmut]\n"
            'source_paths = ["src/kaibot"]\n'  # the whole package is copied: the rest of kaibot imports from it
            f"only_mutate = {lst([target['source']])}\n"
            f"pytest_add_cli_args_test_selection = {lst(target['tests'])}\n"
            'pytest_add_cli_args = ["-p", "no:cacheprovider", "-q"]\n'
            'also_copy = ["config", "tests", "migrations", "docs", "scripts"]\n'
            "mutate_only_covered_lines = true\n")


def prepare(name: str, target: dict, work: Path) -> None:
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache", "mutants", "node_modules")
    for p in ROOT.iterdir():  # everything the tests may read (migrations, docs, scripts), never the checkout's state
        if p.name in SKIP or p.name == "pyproject.toml":
            continue
        if p.is_dir():
            shutil.copytree(p, work / p.name, ignore=ignore, symlinks=True)
        else:
            shutil.copy2(p, work / p.name)
    text = (ROOT / "pyproject.toml").read_text()
    if "[tool.mutmut]" in text:
        raise SystemExit("pyproject.toml has its own [tool.mutmut]: this script writes it per target")
    (work / "pyproject.toml").write_text(text + config(target))


def mutmut_bin() -> list[str]:
    exe = shutil.which("mutmut")
    if exe is None:
        raise SystemExit("mutmut is not installed: `uv sync --locked --group mutation`")
    return [exe]


SNAPSHOT_S = 30.0  # how often the results file is copied while mutmut runs (see `results`)


def _codes(meta: Path) -> dict | None:
    """mutmut's results (exit code by mutant), or None while the file is being written or is damaged."""
    try:
        return json.loads(meta.read_text()).get("exit_code_by_key", {})
    except (OSError, ValueError):
        return None


def _snapshot(meta: Path) -> None:
    """Keep the text that was read and checked whole (a second read could catch mutmut mid-rewrite), written to a
    temporary name and moved into place, so the copy itself is never torn either."""
    try:
        text = meta.read_text()
        json.loads(text)
    except (OSError, ValueError):
        return
    good = meta.with_name(meta.name + ".good")
    tmp = good.with_name(good.name + ".tmp")
    tmp.write_text(text)
    os.replace(tmp, good)


def free_gb(path: Path) -> float:
    return shutil.disk_usage(path).free / 1e9


def prune(tmp: Path, age_s: float = PRUNE_AGE_S) -> int:
    """Remove the entries of the tests' temporary directory not touched for `age_s` (left by killed tests)."""
    gone = 0
    now = time.time()
    for p in list(tmp.iterdir()) if tmp.is_dir() else []:
        try:
            if now - p.lstat().st_mtime < age_s:
                continue
            if p.is_dir() and not p.is_symlink():
                shutil.rmtree(p, ignore_errors=True)
            else:
                p.unlink(missing_ok=True)
            gone += 1
        except OSError:
            continue
    return gone


def _cap_files() -> None:
    """In mutmut's process, before it starts (inherited by every test it forks): the file size limit."""
    import resource

    resource.setrlimit(resource.RLIMIT_FSIZE, (MAX_FILE_BYTES, MAX_FILE_BYTES))


def run_mutmut(work: Path, minutes: float, jobs: int, log, meta: Path | None = None,
               names: list[str] | None = None, stopped: dict | None = None) -> tuple[bool, float]:
    """True: every mutant was tried; False: the budget ran out first (or the disk, `stopped["why"]`). `names`: the
    mutant name patterns of one part (#866). While it runs, the results file (`meta`) is copied every SNAPSHOT_S
    seconds when it reads whole: #561's dispatch showed that the stop at the end of the budget can land while
    mutmut rewrites it, leaving it empty. The stop is an interrupt first (mutmut finishes the write), then SIGTERM,
    then SIGKILL. The tests' temporary files go to `work/.tmp`, pruned as it runs (#866)."""
    tmp = work / ".tmp"
    tmp.mkdir(exist_ok=True)
    # inside the copy: `src` is the copy's, never an installed kaibot; the tests' temporary files stay in the copy
    env = {**os.environ, "PYTHONPATH": "src", "TMPDIR": str(tmp)}
    stopped = {} if stopped is None else stopped
    t0 = time.monotonic()
    p = subprocess.Popen([*mutmut_bin(), "run", "--max-children", str(jobs), *(names or [])], cwd=work, env=env,
                         stdout=log, stderr=subprocess.STDOUT, start_new_session=True, preexec_fn=_cap_files)
    end = t0 + minutes * 60
    while True:
        try:
            p.wait(timeout=max(0.1, min(SNAPSHOT_S, end - time.monotonic())))
            return p.returncode == 0, time.monotonic() - t0
        except subprocess.TimeoutExpired:
            if meta is not None:
                _snapshot(meta)
            prune(tmp)
            if free_gb(work) < MIN_FREE_GB:
                stopped["why"] = "disk"
                break
            if time.monotonic() >= end:
                stopped["why"] = "budget"
                break
    for sig, wait in ((signal.SIGINT, 30), (signal.SIGTERM, 30), (signal.SIGKILL, None)):
        with contextlib.suppress(ProcessLookupError):
            os.killpg(p.pid, sig)
        try:
            p.wait(timeout=wait)
            break
        except subprocess.TimeoutExpired:
            continue
    return False, time.monotonic() - t0


SURVIVING = ("survived", "no tests")  # nothing noticed the change: both are survivors


# mutmut 3.8.1's own reading (mutmut.stats.status_by_exit_code), for where mutmut is not installed (the ordinary
# test run); with mutmut installed its map is used
_STATUS = {1: "killed", 3: "killed", 0: "survived", 5: "no tests", 2: "check was interrupted by user",
           None: "not checked", 33: "no tests", 34: "skipped", 35: "suspicious", 36: "timeout",
           37: "caught by type check", -24: "timeout", 24: "timeout", 152: "timeout", 255: "timeout", -11: "segfault",
           -9: "segfault"}


def status_of(code) -> str:
    """mutmut's own reading of a mutant's exit code (mutmut.stats.status_by_exit_code)."""
    try:
        from mutmut.stats import status_by_exit_code
    except ImportError:
        return _STATUS.get(code, "suspicious")
    return status_by_exit_code.get(code, "suspicious")  # an exit code mutmut does not name: not a crash of ours


def results(work: Path, source: str) -> dict[str, str]:
    """Each mutant's status. The results file as mutmut left it, or, when the stop left it unreadable, the last whole
    copy `run_mutmut` took (a few mutants fewer)."""
    meta = work / "mutants" / (source + ".meta")
    codes = _codes(meta)
    if codes is None:
        codes = _codes(meta.with_name(meta.name + ".good"))
    return {k: status_of(v) for k, v in sorted((codes or {}).items())}


def diff_of(work: Path, mutant: str) -> str:
    env = {**os.environ, "PYTHONPATH": "src"}
    try:
        out = subprocess.run([*mutmut_bin(), "show", mutant], cwd=work, env=env, capture_output=True, text=True,
                             timeout=60)
        return out.stdout.strip()[-4000:]
    except (OSError, subprocess.SubprocessError) as e:
        return f"(no diff: {e})"


def diff_hash(diff: str) -> str | None:
    """#1155: what a mutant changes, independent of its number, its line numbers and the file header: the hash of
    its changed lines (`-`/`+`, stripped). None when the text has no changed line (no diff could be read)."""
    changed = [f"{ln[0]}{ln[1:].strip()}" for ln in diff.splitlines()
               if ln[:1] in "-+" and not ln.startswith(("---", "+++"))]
    if not changed:
        return None
    return hashlib.sha256("\n".join(changed).encode()).hexdigest()[:12]


def classify(res: dict[str, str], equivalent: list[dict], diff) -> tuple[list[dict], dict]:
    """#1155: the survivors of `res` (mutant -> status) after the documented equivalent mutants, and what the
    entries said: `equivalent` (counted), `stale` (an entry whose `diff` hash is not the survivor's: the survivor
    is reported), `unhashed` (counted by name only: warn-only). `diff(mutant)` gives a mutant's diff text."""
    by = {e["mutant"]: e for e in equivalent}
    survivors, stale, eq, unhashed = [], [], 0, 0
    for k, s in res.items():
        if s not in SURVIVING:
            continue
        pat = next((p for p in by if fnmatchcase(k, p)), None)
        if pat is not None:
            want = by[pat].get("diff")
            if not want:
                eq += 1
                unhashed += 1
                continue
            d = diff(k)
            got = diff_hash(d)
            if got == want:
                eq += 1
                continue
            stale.append({"entry": pat, "mutant": k, "want": want, "got": got})
            survivors.append({"mutant": k, "diff": d})
            continue
        survivors.append({"mutant": k, "diff": diff(k) if len(survivors) < SURVIVORS_SHOWN else ""})
    return survivors, {"equivalent": eq, "stale": stale, "unhashed": unhashed}


def hashes(name: str, out: Path, minutes: float = 30, jobs: int = 4, work: Path | None = None) -> dict:
    """#1155: generate the target's mutants at this commit (mutmut's clean run and coverage, then no mutant's test:
    the name pattern matches none) and write the diff hash of every [[equivalent]] entry's mutant to
    `out/<target>-hashes.json` (mutant -> {"hash", "diff"}, or null when no such mutant exists any more)."""
    targets = load_targets()
    if name not in targets:
        raise SystemExit(f"unknown target {name}: {', '.join(targets)}")
    target = targets[name]
    own = work is None
    work = Path(tempfile.mkdtemp(prefix=f"kb-mut-hash-{name}-")) if own else work
    out.mkdir(parents=True, exist_ok=True)
    try:
        prepare(name, target, work)
        meta = work / "mutants" / (target["source"] + ".meta")
        with open(out / f"{name}-hashes.log", "w") as log:
            run_mutmut(work, minutes, jobs, log, meta, ["__kb_no_such_mutant__*"])
        have = set(results(work, target["source"]))
        if not have:
            tail = (out / f"{name}-hashes.log").read_text()[-3000:]
            raise SystemExit(f"mutmut generated no mutants for {name}:\n{tail}")
        mod = module_of(target["source"]) + "."
        got: dict[str, dict | None] = {}
        for e in load_equivalent():
            m = e["mutant"]
            if not m.startswith(mod) or any(c in m for c in "*?["):
                continue
            if m not in have:
                got[m] = None
                continue
            d = diff_of(work, m)
            h = diff_hash(d)
            got[m] = None if h is None else {"hash": h, "diff": "\n".join(d.splitlines()[-12:])}
        (out / f"{name}-hashes.json").write_text(json.dumps(got, indent=1, sort_keys=True))
        return got
    finally:
        if own:
            shutil.rmtree(work, ignore_errors=True)


def apply_hashes(dirs: list[str], files: list[Path] | None = None) -> dict[str, int]:
    """#1155: write each hash of `hashes`' files into its entry: `diff = "<hash>"` on the line after `mutant`
    (replacing an older one). Returns counts: written, missing (no such mutant at HEAD: the entry stays unhashed)."""
    found: dict[str, dict | None] = {}
    for d in dirs:
        for p in sorted(Path(d).rglob("*-hashes.json")):
            found.update(json.loads(p.read_text()))
    if files is None:
        files = ([EQUIVALENT] if EQUIVALENT.exists() else []) + sorted(EQUIVALENT_DIR.glob("*.toml"))
    written = 0
    for f in files:
        lines = f.read_text().splitlines(keepends=True)
        out, i = [], 0
        while i < len(lines):
            ln = lines[i]
            out.append(ln)
            i += 1
            st = ln.strip()
            if st.startswith("mutant = "):
                m = tomllib.loads(st)["mutant"]
                if i < len(lines) and lines[i].strip().startswith("diff = "):
                    if found.get(m):
                        i += 1  # replaced below
                    else:
                        continue
                if found.get(m):
                    out.append(f'diff = "{found[m]["hash"]}"\n')
                    written += 1
        f.write_text("".join(out))
    return {"written": written, "missing": sum(1 for v in found.values() if not v)}


def units(weights: dict[str, int], n: int) -> dict[str, float]:
    """What the parts are made of: a function, or, for a function larger than half a part's share, ten pieces of it
    by the last digit of its mutants' numbers (`f|d`). One function's mutants can take a whole budget (reconcile's
    `compare`, 187 mutants, ran out of a 40-minute part in #866's trial)."""
    share = sum(weights.values()) / max(n, 1)
    out: dict[str, float] = {}
    for f, w in weights.items():
        if n > 1 and w > share / 2:
            out.update({f"{f}|{d}": w / 10 for d in range(10)})
        else:
            out[f] = w
    return out


def unit_pattern(mod: str, unit: str) -> str:
    """The mutmut name pattern of a unit (always with a `*`: mutmut then matches names, never looks one up)."""
    f, _, d = unit.partition("|")
    return f"{mod}.{f}__mutmut_*{d}"


def chosen(weights: dict[str, int], functions: list[str] | None) -> dict[str, int]:
    """Audit 6 T6-4 (#1685): a target of a large file may name the functions it mutates (`functions`, fnmatch
    patterns over mutmut's mangled names, e.g. `xǁLiveDailyǁ_gate_check` or `xǁ_Gateǁ*`); the rest of the file is
    left to other tests. No `functions`: every function. A pattern that matches nothing is an error (a rename would
    otherwise drop a function from the weekly run without a word)."""
    if not functions:
        return weights
    unmatched = [p for p in functions if not any(fnmatchcase(f, p) for f in weights)]
    if unmatched:
        raise SystemExit(f"functions {unmatched} match no function of the target (renamed?)")
    return {f: w for f, w in weights.items() if any(fnmatchcase(f, p) for p in functions)}


def part_names(target: dict, i: int, n: int) -> tuple[set[str], list[str]]:
    """Part i of n: its units (`units`) and the mutant name patterns mutmut is given (none: the whole file)."""
    functions = target.get("functions")
    if n == 1 and not functions:
        return set(), []
    weights = chosen(function_weights(ROOT / target["source"]), functions)
    mine = split(units(weights, n), n)[i - 1]
    mod = module_of(target["source"])
    return set(mine), [unit_pattern(mod, u) for u in mine]


def run(name: str, minutes: float, jobs: int, out: Path, work: Path | None = None, shard: str | None = None) -> dict:
    targets = load_targets()
    if name not in targets:
        raise SystemExit(f"unknown target {name}: {', '.join(targets)}")
    target = targets[name]
    i, n = parse_shard(shard)
    if n != shards_of(target):
        raise SystemExit(f"{name} has {shards_of(target)} part(s) in {TARGETS.name}, not {n}")
    rid = name if n == 1 else f"{name}-{i}of{n}"
    own = work is None
    work = Path(tempfile.mkdtemp(prefix=f"kb-mut-{rid}-")) if own else work
    out.mkdir(parents=True, exist_ok=True)
    try:
        prepare(name, target, work)
        functions, names = part_names(target, i, n)
        if (n > 1 or target.get("functions")) and not functions:
            raise SystemExit(f"{rid}: this part has no function (more parts than functions?)")
        stopped: dict = {}
        with open(out / f"{rid}.log", "w") as log:
            complete, took = run_mutmut(work, minutes, jobs, log, work / "mutants" / (target["source"] + ".meta"),
                                        names, stopped)
        res = results(work, target["source"])
        if names:  # the file's results hold every part's (or function's) mutants: keep this part's
            res = {k: v for k, v in res.items() if any(fnmatchcase(k, pat) for pat in names)}
        complete = complete and bool(res) and all(v != "not checked" for v in res.values())
        if not res or all(v == "not checked" for v in res.values()) and took < minutes * 60 - 5 and not stopped:
            tail = (out / f"{rid}.log").read_text()[-3000:]
            raise SystemExit(f"mutmut tried nothing for {rid} (its clean test run failed?):\n{tail}")
        survivors, eq = classify(res, load_equivalent(), lambda k: diff_of(work, k))
        counts: dict[str, int] = {}
        for s in res.values():
            counts[s] = counts.get(s, 0) + 1
        tried = sum(v for k, v in counts.items() if k != "not checked")
        report = {"target": name, "source": target["source"], "shard": [i, n], "complete": complete,
                  "stopped": stopped.get("why"), "minutes": round(took / 60, 1),
                  "mutants": len(res), "counts": counts, "tried": tried,
                  "score": round(counts.get("killed", 0) / tried, 3) if tried else None,
                  "equivalent": eq["equivalent"], "stale": eq["stale"], "unhashed": eq["unhashed"],
                  "survivors": survivors}
        (out / f"{rid}.json").write_text(json.dumps(report, indent=1))
        (out / f"{rid}.md").write_text(summary([report], expected={}))
        return report
    finally:
        if own:
            shutil.rmtree(work, ignore_errors=True)


def fold(reports: list[dict]) -> list[dict]:
    """A target's parts (#866) into one report: counts added, survivors joined, complete only if every part is."""
    by: dict[str, list[dict]] = {}
    for r in reports:
        by.setdefault(r["target"], []).append(r)
    out = []
    for name, rs in sorted(by.items()):
        n = max((r.get("shard") or [1, 1])[1] for r in rs)
        seen = {(r.get("shard") or [1, 1])[0] for r in rs}
        counts: dict[str, int] = {}
        for r in rs:
            for k, v in r["counts"].items():
                counts[k] = counts.get(k, 0) + v
        tried = sum(r["tried"] for r in rs)
        out.append({"target": name, "source": rs[0]["source"], "parts": n, "parts_seen": len(seen),
                    "parts_complete": all(r["complete"] for r in rs),  # the parts that reported
                    "complete": all(r["complete"] for r in rs) and seen == set(range(1, n + 1)),
                    "stopped": next((r.get("stopped") for r in rs if r.get("stopped")), None),
                    "minutes": max(r["minutes"] for r in rs), "mutants": sum(r["mutants"] for r in rs),
                    "counts": counts, "tried": tried,
                    "score": round(counts.get("killed", 0) / tried, 3) if tried else None,
                    "equivalent": sum(r.get("equivalent", 0) for r in rs),
                    "stale": [x for r in rs for x in r.get("stale", [])],
                    "unhashed": sum(r.get("unhashed", 0) for r in rs),
                    "survivors": [s for r in sorted(rs, key=lambda r: (r.get("shard") or [1, 1])[0])
                                  for s in r["survivors"]]})
    return out


def unfinished(reports: list[dict], expected: dict[str, int] | None = None, broken: list[str] = ()) -> list[str]:
    """Why the run did not finish: a target or part with no result, or one that did not try every mutant."""
    expected = {n: shards_of(t) for n, t in load_targets().items()} if expected is None else expected
    why = [f"unreadable results file {b}" for b in broken]
    got = {r["target"]: r for r in fold(reports)}
    for name in sorted(expected):
        if name not in got:
            why.append(f"{name}: no result")
    for name, r in sorted(got.items()):
        if r["parts_seen"] < max(r["parts"], expected.get(name, 1)):
            why.append(f"{name}: {r['parts_seen']} of {max(r['parts'], expected.get(name, 1))} parts reported")
        elif not r["complete"]:
            why.append(f"{name}: {r['counts'].get('not checked', 0)} mutants not tried"
                       f" ({r['stopped'] or 'not finished'})")
    return why


def summary(reports: list[dict], shown: int = 25, expected: dict[str, int] | None = None,
            broken: list[str] = ()) -> str:
    folded = fold(reports)
    expected = {n: shards_of(t) for n, t in load_targets().items()} if expected is None else expected
    lines = ["| target | file | mutants | tried | killed | survived | timeout | not checked | score | run |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    rows = {r["target"]: r for r in folded}
    for name in sorted(set(rows) | set(expected)):
        r = rows.get(name)
        if r is None:
            lines.append(f"| {name} | `{load_targets().get(name, {}).get('source', '?')}` | - | - | - | - | - | - | - "
                         f"| no result |")
            continue
        c = r["counts"]
        run_ = f"{r['minutes']} min"
        if r["parts"] > 1:
            run_ += f", {r['parts_seen']} of {r['parts']} parts"
        if not r["parts_complete"]:
            run_ += ", disk nearly full" if r["stopped"] == "disk" else ", budget spent"
        lines.append(f"| {r['target']} | `{r['source']}` | {r['mutants']} | {r['tried']} | {c.get('killed', 0)} | "
                     f"{len(r['survivors'])} | {c.get('timeout', 0)} | {c.get('not checked', 0)} | "
                     f"{'-' if r['score'] is None else format(r['score'], '.0%')} | {run_} |")
    why = unfinished(reports, expected, broken)
    lines += [""]
    if why:
        lines += ["**Not finished** (the workflow fails until every target finishes, #866):", "",
                  *[f"- {w}" for w in why], ""]
    stale = [(r["target"], x) for r in folded for x in r.get("stale", [])]
    if stale:
        lines += [f"**Stale equivalent entries** ({len(stale)}; #1155): the mutant of this name is no longer the one "
                  "the entry describes (its diff hash differs), so it is reported as a survivor below. Read it "
                  "again and fix the entry (name, reason, `diff`) or kill it with a test.", "",
                  *[f"- {t}: `{x['entry']}` (entry {x['want']}, now {x['got']})" for t, x in stale], ""]
    unhashed = sum(r.get("unhashed", 0) for r in folded)
    if unhashed:
        lines += [f"Warning: {unhashed} survivors were counted equivalent by name only: their entries have no `diff` "
                  "hash yet (`mutation_run.py hashes` / `apply-hashes`, #1155).", ""]
    lines += ["Survivors: each becomes a test, or an `[[equivalent]]` entry in tests/mutation/equivalent.toml "
              "with the reason. Diffs of all survivors are in the run's artifact."]
    for r in folded:
        if not r["survivors"]:
            continue
        lines += ["", f"<details><summary>{r['target']}: {len(r['survivors'])} survivors</summary>", ""]
        for s in r["survivors"][:shown]:
            lines += [f"- `{s['mutant']}`", "", "```diff", *(s["diff"].splitlines()[-12:] or ["(no diff)"]), "```"]
        if len(r["survivors"]) > shown:
            lines.append(f"- ... and {len(r['survivors']) - shown} more (artifact `{r['target']}.json`)")
        lines += ["", "</details>"]
    return "\n".join(lines) + "\n"


def read_reports(dirs: list[str]) -> tuple[list[dict], list[str]]:
    """Every results file under the directories; one that is empty or not JSON (29 Nov: the journal's job died
    with a full disk while writing it) is named in the second list, never an exception."""
    reports, broken = [], []
    for d in dirs:
        for p in sorted(Path(d).rglob("*.json")):
            try:
                r = json.loads(p.read_text())
                if not isinstance(r, dict) or "target" not in r or "counts" not in r:
                    raise ValueError("not a mutation report")
            except (OSError, ValueError):
                broken.append(str(p))
                continue
            reports.append(r)
    return reports, broken


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("target")
    r.add_argument("--shard", help="I/N: part I of the target's N (tests/mutation/targets.toml `shards`)")
    r.add_argument("--minutes", type=float, default=40)
    r.add_argument("--jobs", type=int, default=os.cpu_count() or 2)
    r.add_argument("--out", default="mutation-results")
    r.add_argument("--work", help="keep the scratch directory here")
    pl = sub.add_parser("plan")
    pl.add_argument("--only", default="", help="comma-separated targets (a trial run); default: all")
    s = sub.add_parser("summary")
    s.add_argument("dirs", nargs="+")
    s.add_argument("--out")
    s.add_argument("--strict", action="store_true", help="exit 1 when a target or part is missing or unfinished")
    s.add_argument("--only", default="", help="comma-separated targets a trial run ran (default: all are expected)")
    h = sub.add_parser("hashes", help="#1155: the diff hash of every equivalent entry's mutant at this commit")
    h.add_argument("target")
    h.add_argument("--out", default="mutation-results")
    h.add_argument("--minutes", type=float, default=30)
    h.add_argument("--jobs", type=int, default=os.cpu_count() or 2)
    ah = sub.add_parser("apply-hashes", help="#1155: write the hashes of `hashes` into the entries")
    ah.add_argument("dirs", nargs="+")
    a = ap.parse_args(argv)
    if a.cmd == "hashes":
        got = hashes(a.target, Path(a.out), a.minutes, a.jobs)
        print(f"{a.target}: {sum(1 for v in got.values() if v)} entries hashed, "
              f"{sum(1 for v in got.values() if not v)} name no mutant at this commit")
        return 0
    if a.cmd == "apply-hashes":
        print(json.dumps(apply_hashes(a.dirs)))
        return 0
    if a.cmd == "run":
        rep = run(a.target, a.minutes, a.jobs, Path(a.out), Path(a.work) if a.work else None, a.shard)
        print(summary([rep], shown=5, expected={}))
        return 0
    if a.cmd == "plan":
        print(json.dumps(plan(a.only)))
        return 0
    reports, broken = read_reports(a.dirs)
    want = {x.strip() for x in a.only.split(",") if x.strip()}
    # a trial run (`--only`, the workflow's `only` input) expects the targets it ran, not the others
    expected = {n: shards_of(t) for n, t in load_targets().items() if not want or n in want}
    text = summary(reports, broken=broken, expected=expected)
    if a.out:
        Path(a.out).write_text(text)
    print(text)
    why = unfinished(reports, expected, broken=broken)
    if a.strict and why:
        print("not finished:\n" + "\n".join(why), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
