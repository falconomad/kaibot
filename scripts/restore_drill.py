"""Restore drill (audit 2 ticket 7.5, #715): rebuild the engine and the research runner's state from a backup in a
temporary folder, and check them. Read-only towards the live install: it never writes to ~/Projects/kaibot's data/,
never starts an engine, a watchdog or the runner, and never talks to the broker or Supabase.

    ./scripts/restore_drill.sh                         # the newest local archive (~/Projects/kaibot-backups)
    ./scripts/restore_drill.sh --offbox --ask-key      # the newest off-box copy; asks for the age key, unseen
    ./scripts/restore_drill.sh --archive <file> [--ask-key | --identity F | --passfile F] [--keep]
                               [--into DIR] [--no-code]

The age key comes from --ask-key (a hidden prompt; it stays in memory and reaches age through a pipe, never a file, an
argument or the record) or from a key file, --identity. "--identity" below means either. What the key opens is on
this disk, decrypted, for the length of the drill: the archive, the dump, and the auth and Vault rows once they are
loaded into the scratch Postgres (its data folder). All of it is in the temporary folder, which is deleted at the end,
also after Ctrl-C, a closed window (HUP) or TERM. After a power cut kaibot-restore-* has to be deleted by hand.

Steps (docs/ops/backup_restore.md, "Restore drill"):
1. Decrypt (an off-box `.age` copy with the age identity, an `.enc` copy with the openssl passphrase file) into the
   temporary folder, and unpack.
2. Every file against MANIFEST.sha256 (written by backup_local.sh): none missing, none changed, none extra.
3. The engine: a fresh clone of this checkout at the backup's pinned release (data/RELEASE, else HEAD) in
   <tmp>/kaibot, the restored data/ laid into it; then the journal is opened with the engine's own `Journal`
   (structure and every entry's checksum) and folded with `JournalStore` as at a start (tables and row counts,
   journal id, last entry). The engine holder id must be there.
4. The research stores: trials.jsonl read as the gate reads it (rows, configurations, unreadable lines); the
   fundamentals parquet row count; listings, reports and alarm file counts.
5. The runner: its stores are laid into <tmp>/kaibot-runner/data/; done.json parses and lists its job ids; its
   trials.jsonl, reports, alarm and fundamentals are checked as in 4 (audit 3 O-20, #890: they live in the runner's
   checkout since #733).
6. Each restored trial registry against the live file on this Mac (read only): the same bytes, or the start of a
   file that has grown since (the registry is append-only); anything else fails. Rows and sha256 are printed.
   R9-ENGINE-1: the same for each hold-out access log, and the other records that nobody can fetch or make again
   (backup_local.sh's list, RECORDS in the archive): each must be there and readable; one that was not on that Mac is
   noted. An archive from before the list fails, and the line names what it lacks; the rest of it still restores.
7. The database dump (audit 3 O-15, #889), supabase/kaibot.sql.gz (or .gz.age, decrypted with --identity): loaded
   into a throwaway Postgres cluster started in the temporary folder (unix socket only; initdb from PATH, Homebrew's
   postgresql@N or /usr/lib/postgresql/N), then the row counts of kaibot.run, kaibot.ledger and kaibot.trade, the
   number of kaibot tables and of migration history rows are printed. Any load error but the harmless ones (a
   setting the scratch server does not know, an object that exists already) fails. Never Supabase. An archive
   without a dump (not set up) or an encrypted dump without --identity is noted, not loaded.
   Audit 6 O-4 (#1552): the dump's other parts are loaded too, in the order a real restore needs: auth (accounts
   and identities, age only) before the kaibot dump, then Vault (secrets, age only; only their NAMES are checked
   and printed: the paper key pair must be there) and the kaibot pg_cron jobs (kaibot_deadman and
   kaibot_deadman_watch must be there and active). A part that is absent or encrypted without --identity is noted.
   Audit 8 O8-3 (#2041): the rights part (grants and default rights) is loaded straight after the dump, into a server
   that opens new objects to the API roles as a new Supabase project does; then service_role must be able to write
   kaibot.event, and anon and authenticated must not reach the service-only functions, a kaibot table or a function
   made afterwards. An archive without the part fails.
   R2-OPS-1: then the guards part (Kaibo's triggers on auth tables, its policies on realtime.messages); each must
   be there afterwards. An archive without the part fails, and the line names what to load instead in a real restore.
--record FILE writes the printed block, dated, to FILE (a new file) for docs/ops/drill_records/.
Exit 0 when every check passed, 1 when one failed (each failure is printed), 2 for a usage error. The temporary
folder is deleted unless --keep. The drill result is printed as one block to paste into the drill record.
"""

from __future__ import annotations

import argparse
import getpass
import glob
import gzip
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import termios
import time
import warnings
from contextlib import contextmanager, suppress
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

HOME = Path.home()
SECRETS = HOME / "Projects" / "kaibot-secrets"
MOVED_RUNNER = HOME / "Library" / "Kaibo" / "runner"  # docs/ops/one_kaibo_folder.md


class Drill:
    def __init__(self) -> None:
        self.lines: list[str] = []
        self.failures: list[str] = []

    def ok(self, what: str) -> None:
        self.lines.append(f"ok    {what}")

    def fail(self, what: str) -> None:
        self.lines.append(f"FAIL  {what}")
        self.failures.append(what)

    def note(self, what: str) -> None:
        self.lines.append(f"      {what}")


def newest(folder: Path, patterns: tuple[str, ...]) -> Path | None:
    found = [p for pat in patterns for p in folder.glob(pat) if p.is_file()]
    return max(found, key=lambda p: (p.stat().st_mtime, p.name)) if found else None


class TypedKey:
    """The age private key as given at --ask-key's prompt: in memory only, and never in a repr or a message."""

    LINE = re.compile(r"AGE-SECRET-KEY-(?:PQ-)?1[0-9A-Z]+")

    def __init__(self, text: str) -> None:
        self.text = "".join(text.split())
        if not self.LINE.fullmatch(self.text):  # said without the text: it may be a secret of another kind
            raise ValueError("that is not an age private key (one line, AGE-SECRET-KEY-1...)")

    def __repr__(self) -> str:
        return "TypedKey(hidden)"


Identity = Path | TypedKey | None


def ask_key() -> TypedKey:
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)  # never a prompt that shows what is typed
        return TypedKey(getpass.getpass("The backup key (copy it from Passwords, paste it here, press Return; "
                                        "you will see nothing): "))


@contextmanager
def unseen_input(on: bool):
    """Until the end of the drill what is typed is not shown, and is then thrown away: a key pasted twice would else be
    on the screen, and go to the shell and its history."""
    if not (on and sys.stdin.isatty()):
        yield
        return
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    new = [*old[:3], old[3] & ~termios.ECHO, *old[4:]]
    try:
        termios.tcsetattr(fd, termios.TCSANOW, new)
        yield
    finally:
        with suppress(termios.error):  # the window is gone
            termios.tcsetattr(fd, termios.TCSAFLUSH, old)


class Stopped(BaseException):
    """Ctrl-C, a closed window or TERM: raised where the drill is, so every `finally` runs."""


STOPS = (signal.SIGHUP, signal.SIGINT, signal.SIGTERM)


def deaf() -> None:
    """From here nothing cuts the cleaning up short."""
    for s in STOPS:
        signal.signal(s, signal.SIG_IGN)


@contextmanager
def stoppable():
    """HUP and TERM would end Python on the spot and leave the decrypted data in the temporary folder."""
    before = {s: signal.getsignal(s) for s in STOPS}

    def stop(signum, _frame):
        deaf()
        raise Stopped(signum)

    for s, was in before.items():
        if was is not signal.SIG_IGN:  # nohup
            signal.signal(s, stop)
    try:
        yield
    finally:
        for s, was in before.items():
            signal.signal(s, was)


def age_decrypt(src: Path, identity: Path | TypedKey, out: Path | None = None) -> bytes:
    """age -d into `out`, or returned when no file is given. Raises RuntimeError with age's own words."""
    typed = isinstance(identity, TypedKey)
    cmd = ["age", "-d", "-i", "-" if typed else str(identity), "-o", str(out) if out else "-", str(src)]
    r = subprocess.run(cmd, capture_output=True, input=(identity.text + "\n").encode() if typed else None)
    if r.returncode != 0:
        err = " ".join(r.stderr.decode(errors="replace").split("age: report unexpected")[0].split())
        if "no identity matched" in err:
            err += " (this backup was made for another key: an older one?)"
        raise RuntimeError(TypedKey.LINE.sub("(key)", err)[-300:])
    return r.stdout


def decrypt(src: Path, out: Path, identity: Identity, passfile: Path | None) -> None:
    if src.name.endswith(".age"):
        if identity is None:
            raise SystemExit(f"{src.name} is age-encrypted: give --ask-key, or --identity <the age key file>")
        try:
            age_decrypt(src, identity, out)
        except RuntimeError as e:
            raise RuntimeError(f"could not decrypt {src.name}: {e}") from None
        return
    elif src.name.endswith(".enc"):
        pf = passfile or SECRETS / "backup.pass"
        cmd = ["openssl", "enc", "-d", "-aes-256-cbc", "-pbkdf2", "-iter", "200000", "-md", "sha256",
               "-pass", f"file:{pf}", "-in", str(src), "-out", str(out)]
    else:
        shutil.copyfile(src, out)
        return
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"could not decrypt {src.name}: {r.stderr.strip()[-300:]}")


def unpack(archive: Path, into: Path) -> Path:
    with tarfile.open(archive) as t:
        for m in t.getmembers():  # an archive of ours has only kaibot/... files and folders
            if not (m.isfile() or m.isdir()) or m.name.startswith(("/", "..")) or "/../" in f"/{m.name}/":
                raise RuntimeError(f"refused archive member {m.name!r}")
        if hasattr(tarfile, "data_filter"):
            t.extractall(into, filter="data")
        else:
            t.extractall(into)
    top = into / "kaibot"
    if not top.is_dir():
        raise RuntimeError("the archive has no kaibot/ folder")
    return top


def check_manifest(top: Path, d: Drill) -> None:
    man = top / "MANIFEST.sha256"
    if not man.is_file():
        d.fail("MANIFEST.sha256 missing (an archive from before #715 has none: run backup_local.sh again)")
        return
    want: dict[str, str] = {}
    for line in man.read_text().splitlines():
        if line.strip():
            h, name = line.split(None, 1)
            want[name.strip().lstrip("*")] = h
    have = {str(p.relative_to(top)) for p in top.rglob("*") if p.is_file() and p.name != "MANIFEST.sha256"}
    missing, extra = sorted(set(want) - have), sorted(have - set(want))
    bad = [n for n in sorted(set(want) & have)
           if hashlib.sha256((top / n).read_bytes()).hexdigest() != want[n]]
    if missing or extra or bad:
        d.fail(f"manifest: {len(missing)} missing, {len(bad)} changed, {len(extra)} not listed "
               f"(first: {(missing + bad + extra)[:3]})")
    else:
        d.ok(f"manifest: {len(want)} files, every sha256 matches")


def rebuild_code(top: Path, work: Path, d: Drill) -> Path:
    """A clone of this checkout at the backup's release, with the restored data/ in it."""
    rel = (top / "data" / "RELEASE").read_text().strip() if (top / "data" / "RELEASE").is_file() else ""
    dest = work / "kaibot"
    r = subprocess.run(["git", "clone", "-q", "--no-checkout", str(ROOT), str(dest)], capture_output=True, text=True)
    if r.returncode != 0:
        d.fail(f"engine code: git clone of {ROOT} failed: {r.stderr.strip()[-200:]}")
        dest.mkdir(parents=True, exist_ok=True)
    else:
        ref = rel or "HEAD"
        r = subprocess.run(["git", "-C", str(dest), "checkout", "-q", "--detach", ref], capture_output=True,
                           text=True)
        if r.returncode != 0:
            d.fail(f"engine code: the pinned release {ref!r} is not in this checkout ({r.stderr.strip()[-160:]})")
        else:
            sha = subprocess.run(["git", "-C", str(dest), "rev-parse", "--short", "HEAD"], capture_output=True,
                                 text=True).stdout.strip()
            d.ok(f"engine code: checked out {('release ' + rel) if rel else 'HEAD (no release pinned)'} at {sha}")
    shutil.copytree(top / "data", dest / "data", dirs_exist_ok=True)
    return dest


def check_engine(data: Path, d: Drill) -> None:
    live = data / "live"
    holder = live / "engine_holder_id"
    if holder.is_file() and holder.read_text().strip():
        d.ok("engine holder id present")
    else:
        d.fail("engine holder id (data/live/engine_holder_id) missing: a restored engine would take a new identity")
    for db in sorted(live.glob("*.sqlite")) if live.is_dir() else []:
        if db.name != "journal.sqlite":
            d.note(f"{db.name}: present ({db.stat().st_size} bytes)")
    journal = live / "journal.sqlite"
    if not journal.is_file():
        d.fail("journal (data/live/journal.sqlite) missing")
        return
    try:
        from kaibot.engine.journal import Journal, JournalStore

        j = Journal(journal)  # structure and every checksum, as at an engine start (exit code 4 if not)
        store = JournalStore(j, remote=None, live=True)
        tables = {t: len(rows) for t, rows in store.tables.items() if rows}
        last = j.db.execute("select coalesce(max(seq), 0), max(ts) from entry").fetchone()
        j.close()
    except Exception as e:  # noqa: BLE001 - every failure is the drill's finding
        d.fail(f"journal: {type(e).__name__}: {e}")
        return
    d.ok(f"journal: verified and folded; id {j.journal_id[:12]}, epoch {j.epoch}, {last[0]} entries, "
         f"last {last[1] or 'none'}")
    d.note("tables: " + (", ".join(f"{t} {n}" for t, n in sorted(tables.items())) or "none"))


def check_research(data: Path, d: Drill, who: str = "") -> None:
    from kaibot.evaluation import trials

    tf = data / "trials.jsonl"
    if tf.is_file():
        rows, bad = trials.read_jsonl(tf)
        msg = f"{who}trials.jsonl: {len(rows)} rows, {trials.count_configurations(rows, bad)} configurations"
        (d.fail if bad else d.ok)(msg + (f", {bad} unreadable lines" if bad else ""))
    else:
        d.fail(f"{who}trials.jsonl missing: the gate's trial count would restart from Supabase's rows only")
    facts = sorted((data / "fundamentals" / "facts").glob("*.parquet"))
    if facts:
        try:
            import pyarrow.parquet as pq

            n = sum(pq.ParquetFile(f).metadata.num_rows for f in facts)
            d.ok(f"{who}fundamentals: {len(facts)} parquet files, {n} rows")
        except Exception as e:  # noqa: BLE001
            d.fail(f"{who}fundamentals: a parquet file does not read: {e}")
    elif (data / "fundamentals").is_dir():
        d.note(f"{who}fundamentals: no facts/*.parquet (older store layout); files: "
               f"{sum(1 for p in (data / 'fundamentals').rglob('*') if p.is_file())}")
    else:
        d.fail(f"{who}fundamentals store missing")
    for name in ("reports", "alarm") if who else ("listings", "reports", "alarm"):
        p = data / name
        n = sum(1 for f in p.rglob("*") if f.is_file()) if p.is_dir() else 0
        (d.ok if n else d.fail)(f"{who}{name}: {n} files")


def compare_registry(restored: Path, live: Path, who: str, d: Drill) -> None:
    """#890, R9-ENGINE-1: the archived registry or hold-out log is the live file, or the start of it."""
    if not restored.is_file():
        return  # said by check_research or check_records already
    have = restored.read_bytes()
    try:
        live.stat()
    except PermissionError:  # the runner's own user (#837)
        d.fail(f"{who}{restored.name}: {live} cannot be read by this user (sudo ./scripts/install_runner.sh "
               "--fix-perms)")
        return
    except OSError:
        pass  # absent: said below
    rows = have.count(b"\n")
    sha = hashlib.sha256(have).hexdigest()[:16]
    if not live.is_file():
        d.note(f"{who}{restored.name}: {rows} rows, sha256 {sha}; no live file at {live} to compare (not this Mac?)")
        return
    now = live.read_bytes()
    if now == have:
        d.ok(f"{who}{restored.name}: {rows} rows, sha256 {sha}, the same as {live}")
    elif now.startswith(have):
        d.ok(f"{who}{restored.name}: {rows} rows, sha256 {sha}; {live} has {now.count(b'\n')} "
             f"({now.count(b'\n') - rows} appended since the backup)")
    else:
        d.fail(f"{who}{restored.name}: {rows} rows, sha256 {sha}, is not the start of {live} "
               f"({now.count(b'\n')} rows): the archive holds another file than the one in use")


RECORDS_LACK = ("hold-out reads count from zero and a used-up opening is allowed again; the nights of the new-listing "
                "watch and of the earnings calendar cannot be collected again")


def check_records(top: Path, d: Drill, lives: dict[str, Path], olds: list[Path]) -> None:
    """R9-ENGINE-1: the records that nobody can fetch or make again. The archive's RECORDS says how many files of each
    backup_local.sh found (0: not on that Mac). `lives`: the live hold-out logs; `olds`: the places of the runner's old
    one."""
    from kaibot.evaluation import holdout

    logs = {"data/" + holdout.ACCESS_LOG: "engine: ", "runner/data/" + holdout.ACCESS_LOG: "runner: "}
    listed = top / "RECORDS"
    if not listed.is_file():
        lacks = [n for n in (*logs, "data/alt", "data/earnings/calendar") if not (top / n).exists()]
        d.fail(f"records: this archive was made by a release that did not keep them yet, and lacks "
               f"{', '.join(lacks) or 'their list'}: {RECORDS_LACK}. A newer backup has them. "
               "If this is the only one, the rest of it can be used (docs/ops/backup_restore.md, \"A real restore\")")
        return
    none = []
    for line in listed.read_text().splitlines():
        n, name = line.split(None, 1)
        p = top / name
        files = [p] if p.is_file() else sorted(f for f in p.rglob("*") if f.is_file())
        if n == "0" and not files:
            none.append(name)
        elif n != str(len(files)):
            d.fail(f"record {name}: " + ("the backup could not read it (its WARNING names the fix)" if n == "unreadable"
                                         else f"{len(files)} files, the backup found {n}"))
        elif name in logs:
            bad = sum(not isinstance(r, dict) or "unreadable" in r for r in holdout.read_log(p.parent))
            if bad:
                d.fail(f"record {name}: {bad} unreadable lines")
            compare_registry(p, lives[name], logs[name], d)
        else:
            check_record_files(name, files, d)
    if none:
        d.note(f"records not on that Mac when the backup was made: {', '.join(none)}")
    kept = sorted((top / "runner-old" / "data").glob("holdout_access*.jsonl"))
    for f in kept:
        d.ok(f"runner's old hold-out log: {f.read_bytes().count(b'\n')} reads kept")
    have = [f.read_bytes() for f in kept]
    for live in olds:
        if live.is_file() and not live.is_symlink() and not any(live.read_bytes().startswith(h) for h in have):
            d.fail(f"runner's old hold-out log: {live} is not in this archive")


def check_record_files(name: str, files: list[Path], d: Drill) -> None:
    rows = 0
    for f in files:
        try:
            if f.suffix == ".parquet":
                import pyarrow.parquet as pq

                rows += pq.ParquetFile(f).metadata.num_rows
            elif f.suffix == ".json":
                json.loads(f.read_text())
        except Exception as e:  # noqa: BLE001 - every failure is the drill's finding
            d.fail(f"record {name}: {f.name} does not read: {type(e).__name__}")
            return
    nights = [m[1] for f in files if (m := re.search(r"(?:date|snapshot)=(\d{4}-\d\d-\d\d)", str(f)))]
    d.ok(f"record {name}: {len(files)} files" + (f", {rows} rows" if rows else "")
         + (f", {min(nights)} to {max(nights)}" if nights else ""))


def check_old_registry(top: Path, d: Drill, lives: list[Path], mark: Path | None = None) -> None:
    """The registry the runner left in the owner's home when it moved to its own user (#837). Its trials must be in the
    archive: beside the live registry's (runner-old/, backup_local.sh), or in it because the two were merged. `lives`:
    the places it may be in; `mark`: backup_local.sh's note that an earlier archive had it."""
    from kaibot.evaluation import trials

    kept = sorted((top / "runner-old" / "data").glob("trials*.jsonl"))
    for f in kept:
        rows, bad = trials.read_jsonl(f)
        (d.fail if bad else d.ok)(f"runner's old registry: {len(rows)} rows kept"
                                  + (f", {bad} unreadable" if bad else ""))
    lives = [p for p in lives if p.is_file() and not p.is_symlink()]
    for live in lives:
        ids = {r["trial_id"] for r in trials.merge(trials.read_jsonl(live)[0])}
        for f in (*kept, top / "data" / "trials.jsonl", top / "runner" / "data" / "trials.jsonl"):
            if f.is_file():
                ids -= {r["trial_id"] for r in trials.merge(trials.read_jsonl(f)[0])}
        if ids:
            d.fail(f"runner's old registry: {len(ids)} trials of {live} are in no part of this archive: that file is "
                   "their only copy (a backup made by this version keeps it)")
    if not kept and not lives and mark is not None and mark.is_file():
        d.fail(f"runner's old registry: earlier archives had it ({mark.read_text().strip()}); it is neither in this "
               f"archive nor on this Mac. Merged on purpose? Then delete {mark}")


AUTH_LINK = re.compile(r'foreign key constraint .*(owner|profile|helper|invite).*|not present in table "users"')
HARMLESS = re.compile(r"unrecognized configuration parameter|already exists|must be owner of extension")
STANDINS = """
do $$ begin
  if not exists (select 1 from pg_roles where rolname = 'anon') then create role anon; end if;
  if not exists (select 1 from pg_roles where rolname = 'authenticated') then create role authenticated; end if;
  if not exists (select 1 from pg_roles where rolname = 'service_role') then create role service_role; end if;
end $$;
create schema if not exists auth;
create or replace function auth.uid() returns uuid language sql stable as $f$ select null::uuid $f$;
create or replace function auth.role() returns text language sql stable as $f$ select 'anon'::text $f$;
create or replace function auth.jwt() returns jsonb language sql stable as $f$ select '{}'::jsonb $f$;
create table if not exists auth.users (id uuid primary key, email text, raw_user_meta_data jsonb,
  email_confirmed_at timestamptz);
-- R2-OPS-1: the tables of other schemas that carry Kaibo's triggers and policies
create table if not exists auth.mfa_factors (id uuid primary key, user_id uuid, factor_type text, status text);
create schema if not exists realtime;
create table if not exists realtime.messages (id bigserial primary key, topic text, extension text);
alter table realtime.messages enable row level security;
create or replace function realtime.topic() returns text language sql stable as $f$ select null::text $f$;
create schema if not exists extensions;
create schema if not exists supabase_migrations;
-- audit 8 O8-3 (#2041): what a new Supabase project gives its API roles by itself, on every object made in public
grant usage on schema public to anon, authenticated, service_role;
alter default privileges in schema public grant all on tables to anon, authenticated, service_role;
alter default privileges in schema public grant all on sequences to anon, authenticated, service_role;
alter default privileges in schema public grant all on functions to anon, authenticated, service_role;
-- audit 6 O-4 (#1552): Vault's and pg_cron's interfaces, as far as the restored parts call them
create schema if not exists vault;
create table if not exists vault.secrets (id uuid primary key default gen_random_uuid(), name text unique,
  secret text, description text);
create or replace function vault.create_secret(s text, n text default null, d text default null) returns uuid
  language sql as $f$ insert into vault.secrets (name, secret, description) values (n, s, d) returning id $f$;
create schema if not exists cron;
create table if not exists cron.job (jobid bigserial primary key, jobname text unique, schedule text, command text,
  active boolean not null default true);
create or replace function cron.schedule(n text, s text, c text) returns bigint language sql as
  $f$ insert into cron.job (jobname, schedule, command) values (n, s, c)
      on conflict (jobname) do update set schedule = excluded.schedule, command = excluded.command returning jobid $f$;
"""
# audit 6 O-4 (#1552): the dead-man's two jobs (0057) and the keys it acts with; a restore without them has no
# off-box protection
CRON_NEEDED = ("kaibot_deadman", "kaibot_deadman_watch")
VAULT_NEEDED = ("kaibot_alpaca_paper_key_id", "kaibot_alpaca_paper_secret")
# audit 8 O8-3 (#2041): functions that check no caller and rely on their grant alone; no browser role may call them
SERVICE_ONLY = ("kb_planned_stop", "kb_notify_claim", "kb_notify_report", "kb_notify_sender_key",
                "kb_engine_run_profile")
RIGHTS_Q = f"""
begin;
create function public.kb_drill_new() returns int language sql as $f$ select 1 $f$;
select 'open|' || p.proname from pg_proc p where p.pronamespace = 'public'::regnamespace
   and p.proname in ({", ".join(f"'{n}'" for n in (*SERVICE_ONLY, "kb_drill_new"))})
   and (has_function_privilege('anon', p.oid, 'execute') or has_function_privilege('authenticated', p.oid, 'execute'));
select 'kept|' || count(*) from pg_proc p where p.pronamespace = 'public'::regnamespace
   and p.proname in ({", ".join(f"'{n}'" for n in SERVICE_ONLY)});
select 'write|' || (has_schema_privilege('service_role', 'kaibot', 'usage')
   and has_table_privilege('service_role', 'kaibot.event', 'insert'));
select 'tables|' || count(*) from pg_class c where c.relnamespace = 'kaibot'::regnamespace and c.relkind in ('r', 'p')
   and (has_table_privilege('anon', c.oid, 'select, insert, update, delete')
        or has_table_privilege('authenticated', c.oid, 'select, insert, update, delete'));
rollback;"""
# R2-OPS-1: what Kaibo puts on tables of other schemas; no dump of kaibot and public holds it
GUARDS = {"trigger auth.users.kaibot_invite_admit": "anyone can sign up without an invite",
          "trigger auth.users.kaibot_invite_redeem": "an invited person gets no profile",
          "trigger auth.users.kaibot_change_log_account": "account changes are not logged",
          "trigger auth.mfa_factors.kaibot_change_log_mfa": "second-factor changes are not logged",
          "policy realtime.messages.kb owner receives prices": "no live prices on the dashboard",
          "policy realtime.messages.kb helper sends prices": "the price helper cannot send",
          "policy realtime.messages.kb mfa required": "the second factor is not asked for live prices"}
GUARDS_Q = """
select format('trigger %s.%s.%s', n.nspname, c.relname, t.tgname) from pg_trigger t join pg_class c on c.oid = t.tgrelid
  join pg_namespace n on n.oid = c.relnamespace where not t.tgisinternal and t.tgenabled in ('O', 'A')
union all
select format('policy %s.%s.%s', schemaname, tablename, policyname) from pg_policies;"""
AUTH_COLS = re.compile(r"^insert into auth\.(users|identities) \(([^)]*)\)", re.M)


def pg_bindir() -> Path | None:
    found = [shutil.which("initdb")]
    for pat in ("/opt/homebrew/opt/postgresql@*/bin/initdb", "/usr/local/opt/postgresql@*/bin/initdb",
                "/usr/lib/postgresql/*/bin/initdb"):
        found += sorted(glob.glob(pat), reverse=True)  # the newest major version first
    for f in found:
        if f and Path(f).exists() and (Path(f).parent / "pg_ctl").exists() \
                and (Path(f).parent / "postgres").exists():  # Homebrew's libpq has initdb and no server
            return Path(f).parent
    return None


def read_part(folder: Path, name: str, identity: Identity, d: Drill) -> str | None:
    """supabase/<name>.sql.gz or .sql.gz.age (O-4, #1552) as text; None when absent or not readable (noted)."""
    plain, enc = folder / f"{name}.sql.gz", folder / f"{name}.sql.gz.age"
    if not plain.is_file() and not enc.is_file():
        d.note(f"database: no {name} part in this archive" + (" (written only age-encrypted)"
                                                               if name in ("auth", "vault") else ""))
        return None
    if not plain.is_file():
        if identity is None:
            d.note(f"database: the {name} part is age-encrypted; give --identity or --ask-key to load it")
            return None
        try:
            return gzip.decompress(age_decrypt(enc, identity)).decode("utf-8")
        except RuntimeError as e:
            d.fail(f"database: could not decrypt the {name} part: {e}")
            return None
    with gzip.open(plain, "rt", encoding="utf-8") as f:
        return f.read()


def auth_standin(sql: str) -> str:
    """The columns the auth part names, added (as text) to the drill's stand-in tables, so its rows load."""
    out = ["create table if not exists auth.identities (id text primary key);"]
    for table, cols in AUTH_COLS.findall(sql):
        for c in cols.split(","):
            c = c.strip().strip('"')
            if re.fullmatch(r"[a-z_][a-z0-9_]*", c) and c != "id":
                out.append(f'alter table auth.{table} add column if not exists "{c}" text;')
    return "\n".join(dict.fromkeys(out))


def check_rights(folder: Path, part: str | None, answer: str, d: Drill) -> None:
    """O8-3 (#2041): the restored database lets the engine write and keeps the browser's roles out."""
    if part is None:
        if not (folder / "rights.sql.gz.age").is_file():  # encrypted without a key is noted by read_part
            d.fail("database: no rights part (a backup from before #2041, or it could not be read: see the backup's "
                   "log): a database restored from this archive has no grants; run backup_local.sh again")
        return
    got = [ln.split("|", 1) for ln in answer.splitlines() if "|" in ln]
    one, bad = dict(got), []
    if opened := [v for k, v in got if k == "open"]:
        bad.append("anon or authenticated may call " + ", ".join(sorted(set(opened))).replace(
            "kb_drill_new", "every function a later migration creates"))
    if one.get("write") != "true":
        bad.append("service_role cannot write kaibot.event: the engine cannot start")
    if one.get("tables") != "0":
        bad.append(f"anon or authenticated has a right on {one.get('tables', '?')} kaibot tables")
    if bad:
        d.fail("database: rights part loaded, but " + "; ".join(bad))
    else:
        d.ok(f"database: rights part loaded: service_role writes, anon and authenticated kept out of "
             f"{one.get('kept', '?')} service-only functions, every kaibot table and new functions")


def check_guards(folder: Path, part: str | None, answer: str, d: Drill) -> None:
    """R2-OPS-1: the restored database keeps strangers out and has the private price channel's policies."""
    if part is None:
        if not (folder / "guards.sql.gz.age").is_file():  # encrypted without a key is noted by read_part
            d.fail("database: no guards part: a database restored from this archive lets ANYONE SIGN UP until "
                   "scripts/restore_guards.sql is loaded too (docs/ops/backup_restore.md, \"A real database restore\", "
                   "step 2). The archive is from before this part or its backup log has a warning; the rest of it can "
                   "be restored. Run backup_local.sh again")
        return
    missing = [f"{g} ({why})" for g, why in GUARDS.items() if g not in answer.splitlines()]
    if missing:
        d.fail("database: guards part loaded, but MISSING " + "; ".join(missing))
    else:
        d.ok(f"database: guards part loaded: sign-up by invite only, {len(GUARDS)} triggers and policies on auth and "
             "realtime tables")


def check_database(top: Path, work: Path, identity: Identity, d: Drill) -> None:
    folder = top / "supabase"
    dump = folder / "kaibot.sql.gz"
    enc = folder / "kaibot.sql.gz.age"
    if not dump.is_file() and not enc.is_file():
        d.note("database: no dump in this archive (not set up: KAIBOT_BACKUP_PGSERVICE; docs/ops/backup_restore.md)")
        return
    if not dump.is_file():
        if identity is None:
            d.note("database: the dump is age-encrypted in the archive; give --identity or --ask-key to load it")
            return
        plain = work / "kaibot.sql.gz"
        try:
            age_decrypt(enc, identity, plain)
        except RuntimeError as e:
            d.fail(f"database: could not decrypt the dump: {e}")
            return
        dump = plain
    bindir = pg_bindir()
    if bindir is None:
        d.fail("database: no Postgres server binaries to load the dump into (brew install postgresql@17)")
        return
    pgdir = work / "pg"
    pgdir.mkdir()
    as_pg: list[str] = []
    if os.geteuid() == 0:  # initdb refuses root: the scratch server runs as the postgres user, which must get there
        os.chmod(work, 0o755)
        os.chmod(pgdir, 0o755)
        shutil.chown(pgdir, "postgres")
        as_pg = ["runuser", "-u", "postgres", "--"]
    psql = str(bindir / "psql") if (bindir / "psql").exists() else (shutil.which("psql") or "psql")
    conn = ["-h", str(pgdir), "-p", "5439", "-U", "postgres", "-d", "postgres", "-X", "-q"]
    try:
        subprocess.run([*as_pg, str(bindir / "initdb"), "-D", str(pgdir / "data"), "-A", "trust", "-U", "postgres",
                        "-E", "UTF8"], check=True, capture_output=True, text=True)
        subprocess.run([*as_pg, str(bindir / "pg_ctl"), "-D", str(pgdir / "data"), "-w", "-l", str(pgdir / "log"),
                        "-o", f"-k {pgdir} -p 5439 -c listen_addresses=''", "start"], check=True,
                       capture_output=True, text=True)
        subprocess.run([psql, *conn, "-v", "ON_ERROR_STOP=1"], input=STANDINS, check=True, capture_output=True,
                       text=True)
        # O-4 (#1552): auth first, so the kaibot rows that point at an account load with their links
        parts = {n: read_part(folder, n, identity, d) for n in ("auth", "vault", "cron", "rights", "guards")}
        part_errors: list[str] = []
        if parts["auth"] is not None:
            subprocess.run([psql, *conn, "-v", "ON_ERROR_STOP=1"], input=auth_standin(parts["auth"]), check=True,
                           capture_output=True, text=True)
            ra = subprocess.run([psql, *conn, "-v", "ON_ERROR_STOP=0"], input=parts["auth"], capture_output=True,
                                text=True)
            part_errors += [f"auth: {ln}" for ln in ra.stderr.splitlines() if "ERROR:" in ln]
        with gzip.open(dump, "rt", encoding="utf-8") as f:
            sql = f.read()
        r = subprocess.run([psql, *conn, "-v", "ON_ERROR_STOP=0"], input=sql, capture_output=True, text=True)
        for n in ("rights", "guards", "vault", "cron"):  # rights first: nothing stays open meanwhile
            if parts[n] is not None:
                rp = subprocess.run([psql, *conn, "-v", "ON_ERROR_STOP=0"], input=parts[n], capture_output=True,
                                    text=True)
                # never the statement itself: a Vault line holds a secret
                part_errors += [f"{n}: {ln.split('LINE')[0][:120]}" for ln in rp.stderr.splitlines() if "ERROR:" in ln]
        errors = [ln for ln in r.stderr.splitlines() if "ERROR:" in ln]
        auth = [ln for ln in errors if AUTH_LINK.search(ln)]  # without the auth part (no age key), auth.users is empty
        bad = [ln for ln in errors if not HARMLESS.search(ln) and ln not in auth]

        def one(q: str) -> str:
            out = subprocess.run([psql, *conn, "-At", "-c", q], capture_output=True, text=True)
            return out.stdout.strip() if out.returncode == 0 else "?"

        counts = {t: one(f"select count(*) from kaibot.{t}") for t in ("run", "ledger", "trade")}
        tables = one("select count(*) from pg_tables where schemaname = 'kaibot'")
        rights = one(RIGHTS_Q) if parts["rights"] is not None else ""
        guards = one(GUARDS_Q)
        history = one("select count(*) from supabase_migrations.schema_migrations")
        ver = one("show server_version")
        users = one("select count(*) from auth.users")
        names = set(one("select string_agg(name, ',') from vault.secrets").split(","))  # names only, never values
        jobs_q = "select string_agg(jobname || '|' || case when active then 't' else 'f' end, E'\\n') from cron.job"
        jobs = dict(ln.split("|", 1) for ln in one(jobs_q).splitlines() if "|" in ln)
    except (subprocess.CalledProcessError, OSError, EOFError, gzip.BadGzipFile) as e:
        msg = getattr(e, "stderr", "") or str(e)
        d.fail(f"database: the scratch Postgres or the dump failed: {str(msg).strip()[-200:]}")
        return
    finally:
        if (pgdir / "data" / "postmaster.pid").exists():  # also when the drill was stopped while it started
            subprocess.run([*as_pg, str(bindir / "pg_ctl"), "-D", str(pgdir / "data"), "-m", "immediate", "stop"],
                           capture_output=True)
        shutil.rmtree(pgdir, ignore_errors=True)  # it holds the accounts and the Vault secrets in plain
        if dump.parent == work:
            dump.unlink(missing_ok=True)
    for e in part_errors:
        d.fail(f"database: a restored part did not load: {e[:200]}")
    if parts["auth"] is not None:
        d.ok(f"database: auth part loaded: {users} accounts")
    check_rights(folder, parts["rights"], rights, d)
    check_guards(folder, parts["guards"], guards, d)
    if parts["vault"] is not None:
        missing = [n for n in VAULT_NEEDED if n not in names]
        (d.fail if missing else d.ok)(f"database: Vault part loaded: {len(names - {''})} secrets (names only checked)"
                                      + (f"; MISSING {', '.join(missing)}: the dead-man could not act" if missing
                                         else ""))
    if parts["cron"] is not None:
        off = [n for n in CRON_NEEDED if jobs.get(n) != "t"]
        (d.fail if off else d.ok)(f"database: cron part loaded: {len(jobs)} kaibot jobs"
                                  + (f"; MISSING or off: {', '.join(off)}" if off else
                                     f" ({', '.join(CRON_NEEDED)} active)"))
    if "?" in counts.values() or bad:
        first = (bad or ["a table is missing"])[0][:200]
        d.fail(f"database: the dump did not load cleanly ({len(bad)} errors; first: {first})")
    else:
        d.ok(f"database: dump loaded into a scratch Postgres {ver}: kaibot.run {counts['run']}, kaibot.ledger "
             f"{counts['ledger']}, kaibot.trade {counts['trade']} rows; {tables} kaibot tables; {history} migration "
             f"history rows" + (f"; {len(auth)} links to auth.users not restored (auth.users is not in the dump: "
                                f"its part is written only age-encrypted, or was not loaded)" if auth else "")
             + (f"; {len(errors) - len(auth)} harmless load errors" if len(errors) > len(auth) else ""))


def check_runner(top: Path, work: Path, d: Drill, runner_checkout: Path | None = None) -> None:
    rdata = work / "kaibot-runner" / "data"
    if (top / "runner" / "data").is_dir():
        shutil.copytree(top / "runner" / "data", rdata, dirs_exist_ok=True)
    if (top / "runner" / "data" / "trials.jsonl").is_file() or (top / "runner" / "data" / "reports").is_dir():
        check_research(rdata, d, who="runner: ")
        if runner_checkout is not None:
            compare_registry(rdata / "trials.jsonl", runner_checkout / "data" / "trials.jsonl", "runner: ", d)
    else:  # audit 3 O-20: an archive from before #890 took them from the engine's checkout only
        d.fail("runner: its research stores (trials.jsonl, reports/) are not in the archive: the trial rows and "
               "reports the runner wrote since #733 would be lost (audit 3 O-20)")
    src = top / "runner" / "data" / "runner" / "done.json"
    if not src.is_file():
        d.fail("runner: done.json missing (every queued job would run again)")
        return
    dest = rdata / "runner"
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest / "done.json")
    try:
        done = json.loads((dest / "done.json").read_text())
    except ValueError as e:
        d.fail(f"runner: done.json does not parse: {e}")
        return
    if not isinstance(done, dict):
        d.fail(f"runner: done.json is a {type(done).__name__}, the runner reads a mapping of job ids")
        return
    d.ok(f"runner: done.json restored to {dest}, {len(done)} done job ids")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--archive", type=Path, help="a backup file (.tar.gz, .tar.gz.age or .tar.gz.enc)")
    ap.add_argument("--offbox", action="store_true", help="the newest copy in KAIBOT_BACKUP_OFFBOX_DIR")
    ap.add_argument("--backup-dir", type=Path, help="the local archives (default ~/Projects/kaibot-backups)")
    ap.add_argument("--offbox-dir", type=Path, default=None, help="the off-box folder")
    ap.add_argument("--identity", type=Path, help="the age identity (key) file, for an .age copy")
    ap.add_argument("--ask-key", action="store_true",
                    help="ask for the age key at a hidden prompt; never written to disk")
    ap.add_argument("--passfile", type=Path, help="the openssl passphrase file, for an .enc copy")
    ap.add_argument("--into", type=Path, help="restore here (an empty or new folder) instead of a temporary one")
    ap.add_argument("--keep", action="store_true", help="keep the restored folder")
    ap.add_argument("--no-code", action="store_true", help="skip the clone of the engine's code")
    ap.add_argument("--runner-checkout", type=Path,
                    default=MOVED_RUNNER if MOVED_RUNNER.is_dir() else HOME / "Projects" / "kaibot-runner",
                    help="the runner's checkout whose live trials.jsonl the archived one is compared with (read only)")
    ap.add_argument("--engine-checkout", type=Path, default=ROOT,
                    help="the engine's checkout whose live trials.jsonl the archived one is compared with (read only)")
    ap.add_argument("--record", type=Path, help="also write the result block to this new file (the drill record)")
    a = ap.parse_args(argv)
    if a.offbox and a.offbox_dir is None and a.archive is None:
        print("--offbox: no KAIBOT_BACKUP_OFFBOX_DIR and no iCloud Drive (restore_drill.sh passes the folder as "
              "--offbox-dir)", file=sys.stderr)
        return 2
    with unseen_input(a.ask_key):
        try:
            with stoppable():
                return drill(a, argv)
        except Stopped as e:
            with suppress(OSError):  # the window is gone
                print("stopped" + ("" if a.keep else ": nothing decrypted is left"), file=sys.stderr)
            return 128 + e.args[0]


def drill(a: argparse.Namespace, argv: list[str] | None) -> int:
    if a.record is not None and a.record.exists():
        print(f"--record {a.record} exists already: give a new file", file=sys.stderr)
        return 2

    if a.ask_key and a.identity is not None:
        print("--ask-key or --identity, not both", file=sys.stderr)
        return 2

    src = a.archive
    if src is None:
        if a.offbox:
            folder = a.offbox_dir
            src = newest(folder, ("kaibot-*.tar.gz.age", "kaibot-*.tar.gz.enc"))
        else:
            folder = a.backup_dir or HOME / "Projects" / "kaibot-backups"
            src = newest(folder, ("kaibot-*.tar.gz",))
        if src is None:
            print(f"no backup found in {folder}" + ("" if a.offbox else " (the backups are off this Mac: --offbox)"),
                  file=sys.stderr)
            return 2
    if not src.is_file():
        print(f"no such file: {src}", file=sys.stderr)
        return 2
    if a.into is not None and a.into.exists() and any(a.into.iterdir()):
        print(f"--into {a.into} is not empty", file=sys.stderr)
        return 2

    identity: Identity = a.identity
    if a.ask_key:
        try:
            identity = ask_key()
        except (ValueError, EOFError, getpass.GetPassWarning) as e:
            print(f"--ask-key: {e or 'nothing was given'}", file=sys.stderr)
            return 2

    work = a.into or Path(tempfile.mkdtemp(prefix="kaibot-restore-"))
    work.mkdir(parents=True, exist_ok=True)
    d = Drill()
    age_h = (time.time() - src.stat().st_mtime) / 3600
    d.note(f"backup: {src} ({src.stat().st_size} bytes, written {age_h:.1f} h ago)")
    if a.archive is None and age_h > 36:  # the newest one picked: it should be last night's
        d.fail(f"the newest backup is {age_h:.0f} hours old (the daily job writes one every night)")
    try:
        plain = work / "backup.tar.gz"
        decrypt(src, plain, identity, a.passfile)
        if src.name.endswith((".age", ".enc")):
            d.ok(f"decrypted {src.suffix} copy")
        top = unpack(plain, work / "unpacked")
        plain.unlink()
        check_manifest(top, d)
        data = top / "data" if a.no_code else rebuild_code(top, work, d) / "data"
        check_engine(data, d)
        check_research(data, d)
        compare_registry(data / "trials.jsonl", a.engine_checkout / "data" / "trials.jsonl", "engine: ", d)
        check_runner(top, work, d, a.runner_checkout)
        # where the runner lived before #837, and where the move to one folder (#2114) takes that copy
        olds = [o for o in (HOME / "Projects" / "kaibot-runner", HOME / "Library" / "Kaibo" / "runner")
                if o.is_dir() and not (a.runner_checkout.is_dir() and o.samefile(a.runner_checkout))]
        check_old_registry(top, d, [o / "data" / "trials.jsonl" for o in olds],
                           a.backup_dir / ".runner-old-kept" if a.backup_dir else None)
        log = "holdout_access.jsonl"
        lives = {f"data/{log}": a.engine_checkout / "data" / log,
                 f"runner/data/{log}": a.runner_checkout / "data" / log}
        check_records(top, d, lives, [o / "data" / log for o in olds])
        check_database(top, work, identity, d)
    except (RuntimeError, tarfile.TarError, OSError) as e:
        d.fail(str(e))
    except Stopped:
        if a.keep:
            print(f"what was restored so far is in {work} (--keep)", file=sys.stderr)
        raise
    finally:
        if not a.keep:
            deaf()
            shutil.rmtree(work, ignore_errors=True)
    verdict = "PASSED" if not d.failures else f"FAILED ({len(d.failures)})"
    block = "\n".join([f"restore drill {time.strftime('%Y-%m-%d %H:%M %Z')}: {verdict}", *d.lines])
    print(block)
    print(f"restored into {work}" if a.keep else "temporary folder deleted")
    if a.record is not None:
        a.record.parent.mkdir(parents=True, exist_ok=True)
        args = " ".join(argv if argv is not None else sys.argv[1:])
        text = (f"# Restore drill, {time.strftime('%Y-%m-%d')}: {verdict}\n\n"
                f"Run on the Mac with `scripts/restore_drill.py {args}` (docs/ops/backup_restore.md).\n\n"
                f"```text\n{block}\n```\n")
        a.record.write_text(text.replace(str(HOME), "~"))  # the record goes into a public repository
        print(f"drill record written to {a.record}: send it to Product for docs/ops/drill_records/")
    return 0 if not d.failures else 1


if __name__ == "__main__":
    sys.exit(main())
