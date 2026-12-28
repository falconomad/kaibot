#!/usr/bin/env python3
"""Compare the repo's migrations/ with production's migration history (third audit O-14, W-16; #888).

Three records of the schema exist: the files in `migrations/`, the record `docs/ops/migrations_pending.md`, and
Supabase's history table `supabase_migrations.schema_migrations`. They drifted twice (#686, then O-14: 0048-0055
were live, absent from the history and "pending" in the record). This check reads all three and prints every
difference, then `migration record: N differences`. Exit 0 for none, 1 for one or more, 2 when the history
could not be read.

Where the history comes from (read-only either way):
  --json FILE   the answer of Supabase's `list_migrations` ({"migrations": [{"version", "name"}, ...]}) or a plain
                list of such rows. Product's and QA-Ops' agents use this one.
  --service S   psql through the libpq service S (~/.pg_service.conf; the password in ~/.pgpass, mode 600), in a
                read-only transaction. No connection string and no password is ever passed on a command line
                (O-13). The Mac's daily job runs this one on Saturdays (scripts/service_run.sh,
                KAIBOT_MIGRATIONS_PGSERVICE; docs/ops/migrations_pending.md "The weekly comparison").

A history row counts for a migration when its name is `NNNN_<anything>`, or when it is one of the early rows
written without a number (ALIASES: the names the history holds for 0001-0008 and 0014-0021, read live on
29 Nov 2026). Any other row is a difference: the check cannot tell which file it is.

Differences:
  - a file in migrations/ with no history row (the history is behind: O-14);
  - a history row for no file, or a row it cannot place (production has something the repo does not);
  - a numbered row whose version does not grow with its number (recorded out of order; the early unnumbered rows
    are exempt: production recorded 0003 before 0002 on 10 Nov 2026). Exception (14 Dec 2026, Product): a lower
    number applied later than a higher one is no difference when the record lists it as applied and its entry names
    the row's date (e.g. "applied by the owner on 14 Dec 2026"); it is printed as an informational line
    (`applied out of order: 0060 after 0072 ...`). Such a row with no applied entry, or with an entry that is
    pending or names another date, is still a difference;
  - the record says a migration is applied and the history has no row, or says pending and the history has one.

With --service it also asks production whether the `net` schema (pg_net) is closed to the API roles (audit 6 B6-9,
#1588): `anon` with USAGE on `net`, or `anon` or `authenticated` with EXECUTE on `net.http_post`, is a difference
(from then on any visitor could make the database send HTTP requests once `net` is an exposed schema). An answer it
cannot read is a difference too. #892 stays the plan to close `net` itself.

With --against-main (the Saturday run) the files and the record are those of `origin/main`, fetched and read with git;
nothing is checked out. A migration is applied before the release that carries it, so the installed release's own record
is old by design and rang a false alarm (audit loop R4-OPS-2). The live function bodies then count too: a body that is
not the last one of main's files that production's history names is a difference (a migration on main that is not
applied yet is not expected in it). When origin/main cannot be read, the installed release's own files are used, and
the output says so. What production has and they do not know (a row with no file, a row for a migration their record
calls pending) cannot be judged then: exit 3 when that is all there is. Every other difference is still exit 1.
Exit 3 too when the function bodies should count and could not be compared: a half check is never exit 0.

Gaps (#1253, audit 4 O-4) are printed too, after the differences: a file from 0022 on with no history row while a
later number has one. `kb_schema_level()` (0069) stops below the first gap, so the release gate waits for it. A gap
the record calls pending is no difference (exit code unchanged), but the line says what the level answers.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS = ROOT / "migrations"
RECORD = ROOT / "docs" / "ops" / "migrations_pending.md"

FILE_RE = re.compile(r"^(\d{4})_[a-z0-9_]+\.sql$")
NUMBERED_RE = re.compile(r"^(\d{4})_")
ENTRY_RE = re.compile(r"^- (\d{4})(?:-(\d{4}))?: \**(applied|pending|not applied)", re.I)

# The history's rows written without a number, as production has them (list_migrations, 29 Nov 2026). A migration
# applied in parts has several rows; each part names its file's number.
ALIASES = {
    "kaibot_v2_init": "0001",
    "dashboard_access": "0002",
    "lock_legacy_public_tables": "0003",
    "revoke_legacy_public_grants": "0003",
    "engine_service_role_access": "0004",
    "dashboard_controls": "0005",
    "failsafe": "0006",
    "m2_dashboard": "0007",
    "m2_dashboard_numeric_fix": "0007",
    "m3_room": "0008",
    "m5_custom_tickers_remainder": "0014",
    "m7_trial_registry": "0015",
    "m7_strategy_registry": "0016",
    "deadman_early_close": "0017",
    "m7_ledger": "0018",
    "deadman_overnight": "0019",
    "m7_multiday_dashboard": "0020",
    "kb_health_multiday_events": "0021",
}

HISTORY_SQL = "select version, name from supabase_migrations.schema_migrations order by version"

# B6-9 (#1588): three booleans, tab-separated: anon's USAGE on schema net; anon's and authenticated's EXECUTE on any
# net.http_post. No `net` schema at all answers f f f (nothing to reach).
NET_SQL = (
    "select case when to_regnamespace('net') is null then false "
    "else has_schema_privilege('anon', 'net', 'usage') end, "
    "coalesce((select bool_or(has_function_privilege('anon', p.oid, 'execute')) from pg_proc p "
    "where p.pronamespace = to_regnamespace('net') and p.proname = 'http_post'), false), "
    "coalesce((select bool_or(has_function_privilege('authenticated', p.oid, 'execute')) from pg_proc p "
    "where p.pronamespace = to_regnamespace('net') and p.proname = 'http_post'), false)"
)
NET_PROBLEMS = ("anon has USAGE on schema net", "anon may EXECUTE net.http_post",
                "authenticated may EXECUTE net.http_post")


def net_problems(answer: str) -> list[str]:
    """NET_SQL's answer (one line of three t/f, tab-separated) -> a difference for each t, or one if unreadable."""
    lines = [ln for ln in answer.splitlines() if ln.strip()]
    cells = lines[0].split("\t") if len(lines) == 1 else []
    if len(cells) != 3 or any(c not in ("t", "f") for c in cells):
        return [f"net: could not read the privileges on schema net ({answer.strip()[:200]!r}); the check fails closed"]
    return [f"net: {what} (any visitor could make the database send HTTP requests once net is an exposed schema; "
            "close it: #892, audit 6 B6-9)" for what, c in zip(NET_PROBLEMS, cells, strict=True) if c == "t"]


def repo_numbers(folder: Path = MIGRATIONS) -> list[str]:
    return sorted(m[1] for p in folder.iterdir() if (m := FILE_RE.match(p.name)))


def record_status(text: str) -> dict[str, str]:
    """migrations_pending.md's list: number -> 'applied' | 'pending'."""
    out: dict[str, str] = {}
    lines = text.splitlines()
    try:
        start = lines.index("## What production has now") + 1
    except ValueError:
        return out
    for line in lines[start:]:
        if line.startswith("## "):
            break
        m = ENTRY_RE.match(line)
        if not m:
            continue
        status = "applied" if m[3].lower() == "applied" else "pending"
        for n in range(int(m[1]), int(m[2] or m[1]) + 1):
            out[f"{n:04d}"] = status
    return out


MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov",
                                      "dec"), start=1)}
DATE_RE = re.compile(r"\b(\d{1,2}) (jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]* (\d{4})\b", re.I)


def record_dates(text: str) -> dict[str, set[str]]:
    """migrations_pending.md's list: number -> the dates (YYYYMMDD) its entry names, for the applied entries only."""
    out: dict[str, set[str]] = {}
    lines = text.splitlines()
    try:
        start = lines.index("## What production has now") + 1
    except ValueError:
        return out
    for line in lines[start:]:
        if line.startswith("## "):
            break
        m = ENTRY_RE.match(line)
        if not m or m[3].lower() != "applied":
            continue
        days = {f"{int(y):04d}{MONTHS[mo.lower()[:3]]:02d}{int(d):02d}" for d, mo, y in DATE_RE.findall(line)}
        for n in range(int(m[1]), int(m[2] or m[1]) + 1):
            out.setdefault(f"{n:04d}", set()).update(days)
    return out


# O6-9 (#1557): from this migration on, an applied entry must carry the body check's clean result, written by whoever
# applied it after running scripts/migration_body_check.py: "body check: 0 differences".
BODY_CHECK_FROM = "0090"
BODY_OK_RE = re.compile(r"body check: 0 differences", re.I)


def record_bodies(text: str) -> set[str]:
    """migrations_pending.md's applied entries that name a clean body check."""
    out: set[str] = set()
    lines = text.splitlines()
    try:
        start = lines.index("## What production has now") + 1
    except ValueError:
        return out
    for line in lines[start:]:
        if line.startswith("## "):
            break
        m = ENTRY_RE.match(line)
        if m and m[3].lower() == "applied" and BODY_OK_RE.search(line):
            out.update(f"{n:04d}" for n in range(int(m[1]), int(m[2] or m[1]) + 1))
    return out


def number_of(name: str) -> str | None:
    m = NUMBERED_RE.match(name)
    return m[1] if m else ALIASES.get(name)


def compare(files: list[str], history: list[tuple[str, str]], record: dict[str, str],
            dates: dict[str, set[str]] | None = None, notes: list[str] | None = None,
            bodies: set[str] | None = None) -> list[str]:
    """Every difference between the files, the history rows (version, name) and the record.

    `bodies` (record_bodies): the numbers whose applied entry names a clean body check; from BODY_CHECK_FROM on an
    applied entry without one is a difference (O6-9, #1557).

    `dates` (record_dates) lets a row recorded out of order pass when the record calls its number applied and the
    entry names the row's date; each such row is appended to `notes` (informational, not a difference)."""
    out: list[str] = []
    dates = dates or {}
    placed: dict[str, list[str]] = {}
    last_num, last_version = "", ""
    for version, name in sorted(history):
        num = number_of(name)
        if num is None:
            out.append(f"history: row {version} {name} names no migration number (not NNNN_..., not a known alias)")
            continue
        placed.setdefault(num, []).append(version)
        if not NUMBERED_RE.match(name):  # the early rows (ALIASES) were recorded in their own order (0003 before 0002)
            continue
        if num < last_num:
            if record.get(num) == "applied" and version[:8] in dates.get(num, set()):
                if notes is not None:
                    notes.append(f"applied out of order: {num} after {last_num} (row {version} {name} comes after "
                                 f"{last_version}; the record says applied on that date)")
            else:
                out.append(f"history: row {version} {name} ({num}) comes after {last_version} ({last_num}): "
                           "out of order")
        else:
            last_num, last_version = num, version
    for num in files:
        # a migration the record calls pending has, by definition, no row yet: that is the record, not a drift
        # (#884's 0056 was the first file after #888; without this every new migration's PR failed this check)
        if num not in placed and record.get(num) != "pending":
            out.append(f"history: {num} has no row in supabase_migrations.schema_migrations")
    for num in sorted(set(placed) - set(files)):
        out.append(f"history: {num} has a row ({', '.join(placed[num])}) but no file in migrations/")
    for num in files:
        status = record.get(num)
        if status is None:
            out.append(f"record: {num} has no entry in docs/ops/migrations_pending.md")
        elif status == "applied" and num not in placed:
            out.append(f"record: {num} is applied in migrations_pending.md but has no history row")
        elif status == "pending" and num in placed:
            out.append(f"record: {num} is pending in migrations_pending.md but the history has it")
        if status == "applied" and num >= BODY_CHECK_FROM and num not in (bodies or {}):
            out.append(f"record: {num} is applied but its entry carries no body-check result (`body check: 0 "
                       "differences`, scripts/migration_body_check.py; O6-9 #1557)")
    return out


GAP_FLOOR = 22  # the first number after the history's last unnumbered row (ALIASES); 0069's generate_series(22, ...)


def placed_numbers(history: list[tuple[str, str]]) -> set[int]:
    """Numbers with a history row, in the two forms 0066/0069 read: `NNNN_<name>` or a bare-number version."""
    out = set()
    for version, name in history:
        if m := NUMBERED_RE.match(name):
            out.add(int(m[1]))
        if re.fullmatch(r"\d{4}", version):
            out.add(int(version))
    return out


def schema_level(history: list[tuple[str, str]]) -> int | None:
    """What `public.kb_schema_level()` answers since 0069: the highest N with a row for every number 0022..N."""
    nums = placed_numbers(history)
    if not nums:
        return None
    top = max(nums)
    missing = [n for n in range(GAP_FLOOR, top + 1) if n not in nums]
    return missing[0] - 1 if missing else top


def gaps(history: list[tuple[str, str]]) -> list[str]:
    """Numbers from 0022 on with no row while a later number has one."""
    nums = placed_numbers(history)
    if not nums:
        return []
    return [f"{n:04d}" for n in range(GAP_FLOOR, max(nums)) if n not in nums]


def history_from_json(text: str) -> list[tuple[str, str]]:
    data = json.loads(text)
    rows = data["migrations"] if isinstance(data, dict) else data
    return [(str(r["version"]), str(r["name"])) for r in rows]


def _psql(service: str, sql: str) -> str:
    """psql through a libpq service, read-only. The password stays in ~/.pgpass; nothing secret is in argv."""
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", service):
        raise ValueError("the service must be a libpq service name (letters, digits, . _ -), not a connection string")
    env = dict(os.environ, PGOPTIONS="-c default_transaction_read_only=on")
    env.pop("PGPASSWORD", None)  # the password comes from ~/.pgpass only
    out = subprocess.run(["psql", f"service={service}", "-X", "-q", "-At", "-F", "\t", "-v", "ON_ERROR_STOP=1",
                          "-c", sql], capture_output=True, text=True, env=env, timeout=60, check=False)
    if out.returncode != 0:
        raise RuntimeError(f"psql exited {out.returncode}: {out.stderr.strip()[:300]}")
    return out.stdout


def net_from_service(service: str) -> list[str]:
    """B6-9 (#1588): the `net` differences read through the service; a failure to read is itself a difference."""
    try:
        return net_problems(_psql(service, NET_SQL))
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as e:
        return [f"net: could not read the privileges on schema net ({str(e)[:300]}); the check fails closed"]


def history_from_service(service: str) -> list[tuple[str, str]]:
    """The history rows through a libpq service, read-only (_psql)."""
    stdout = _psql(service, HISTORY_SQL)
    rows = []
    for line in stdout.splitlines():
        if line.strip():
            version, _, name = line.partition("\t")
            rows.append((version, name))
    return rows


def _git(*args: str) -> bytes:
    """git in this checkout; never asks for a login. A failure raises RuntimeError."""
    out = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, stdin=subprocess.DEVNULL, timeout=120,
                         env=dict(os.environ, GIT_TERMINAL_PROMPT="0"), check=False)
    if out.returncode != 0:
        raise RuntimeError(f"git {args[0]}: {out.stderr.decode(errors='replace').strip()[-200:]}")
    return out.stdout


def main_files(folder: Path) -> tuple[Path, str, str]:
    """origin/main as GitHub has it now: (its migrations/ copied into `folder`, its record, "<sha> of <date>").
    Refs only: the checkout stays on its release."""
    _git("fetch", "-q", "--no-tags", "origin", "+refs/heads/main:refs/remotes/origin/main")
    ref = "refs/remotes/origin/main"
    at = _git("log", "-1", "--format=%h of %cd", "--date=short", ref).decode().strip()
    record = _git("show", f"{ref}:docs/ops/migrations_pending.md").decode()
    with tarfile.open(fileobj=io.BytesIO(_git("archive", "--format=tar", ref, "migrations"))) as tar:
        for m in tar.getmembers():
            name = m.name.removeprefix("migrations/")
            if m.isfile() and FILE_RE.match(name):
                (folder / name).write_bytes(tar.extractfile(m).read())
    if not repo_numbers(folder) or not record_status(record):
        raise RuntimeError("no migrations or no record in it")
    return folder, record, at


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--json", type=Path, help="list_migrations answer saved as a file")
    src.add_argument("--service", help="libpq service name (password in ~/.pgpass)")
    ap.add_argument("--against-main", action="store_true",
                    help="compare with origin/main's files and record (git fetch), not this checkout's")
    a = ap.parse_args(argv)
    try:
        history = history_from_json(a.json.read_text()) if a.json else history_from_service(a.service)
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.TimeoutExpired) as e:
        print(f"migration record: FAILED to read the history: {e}")
        return 2
    with tempfile.TemporaryDirectory() as tmp:
        folder, text, ahead = MIGRATIONS, None, []
        if a.against_main:
            try:
                folder, text, at = main_files(Path(tmp))
                print(f"compared with: origin/main at {at}")
            except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired, tarfile.TarError) as e:
                print("compared with: the installed release's own files (origin/main could not be read: "
                      f"{' '.join(str(e).split())[:300]})")
                ahead = unknown_here(repo_numbers(), history, record_status(RECORD.read_text()))
        return report(a, history, folder, RECORD.read_text() if text is None else text, ahead)


def unknown_here(files: list[str], history: list[tuple[str, str]], record: dict[str, str]) -> list[str]:
    """Numbers production has a row for, and these files or this record do not know as applied yet."""
    placed = {n for _, name in history if (n := number_of(name))}
    return sorted(n for n in placed if n not in files or record.get(n) == "pending")


def report(a: argparse.Namespace, history: list[tuple[str, str]], folder: Path, text: str, ahead: list[str]) -> int:
    """Prints every difference between production and the files in `folder` with the record `text`; the exit code.
    `ahead`: numbers these files cannot judge (origin/main could not be read); their rows are left out and named."""
    files = repo_numbers(folder)
    judged = [(v, n) for v, n in history if number_of(n) not in ahead]
    notes: list[str] = []
    diffs = compare(files, judged, record_status(text), record_dates(text), notes, record_bodies(text))
    if a.service:
        diffs += net_from_service(a.service)  # B6-9 (#1588)
    for d in diffs:
        print(d)
    for n in notes:
        print(n)
    if ahead:
        print(f"not judged: production has {', '.join(ahead)}, which the installed release does not know as applied; "
              "only main's record can say if that is right")
    holes = gaps(history)
    level = schema_level(history)
    if holes:
        print(f"gaps: {', '.join(holes)} have no history row while a later migration has one: "
              f"kb_schema_level answers {level:04d} (0069), and a release needing more waits")
    print(f"schema level: {'unknown' if level is None else f'{level:04d}'} (highest with no gap from "
          f"{GAP_FLOOR:04d}; highest row {max(placed_numbers(history), default=0):04d})")
    print(f"migration record: {len(diffs)} differences ({len(files)} files, {len(history)} history rows, "
          f"last file {files[-1] if files else 'none'})")
    bodies: int | None = 0
    if a.service:
        # the bodies are judged only against files that hold everything production ran
        strict = a.against_main and all(n in files for n in ahead)
        applied = {n for _, name in history if (n := number_of(name))} if a.against_main else None
        bodies = body_report(a.service, folder, applied, strict)
    return 1 if diffs or bodies else 3 if ahead or bodies is None else 0


def body_report(service: str, folder: Path = MIGRATIONS, applied: set[str] | None = None,
                strict: bool = False) -> int | None:
    """#1520: the live function bodies against the files (scripts/migration_body_check.py), printed after the record.
    `applied`: only the files of these numbers count (a file not applied yet is not expected in the database).
    Returns the number of differences when `strict`, else 0: then it is a report only (the record's own gate is the
    entry's body-check line). A check that could not run is said: None when `strict` (nobody knows), else 0."""
    import importlib.util

    label = "body check" if strict else "body check (report only)"
    try:
        path = ROOT / "scripts" / "migration_body_check.py"
        spec = importlib.util.spec_from_file_location("migration_body_check", path)
        bc = importlib.util.module_from_spec(spec)
        sys.modules["migration_body_check"] = bc
        spec.loader.exec_module(bc)
        diffs, n = bc.check(bc.rows_from_psql([f"service={service}"]), folder, applied)
    except Exception as e:  # noqa: BLE001 - a report: any failure is printed, never raised
        print(f"{label}: could not run: {str(e)[:300]}")
        return None if strict else 0
    for d in diffs:
        print(f"{label}: {d}")
    print(f"{label}: {len(diffs)} differences ({n} functions compared)")
    return len(diffs) if strict else 0


if __name__ == "__main__":
    sys.exit(main())
