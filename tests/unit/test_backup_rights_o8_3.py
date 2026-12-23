# ruff: noqa: F811
"""Audit 8 O8-3 (#2041): a restored database has production's rights, not a new project's.

The dump holds no grant (--no-privileges). Loaded into a new Supabase project, which gives anon, authenticated and
service_role rights of its own on every new object in public, the engine could not write and anyone with the public key
could call the functions that rely on their grant alone. The backup now has a rights part (scripts/backup_rights.sql),
the drill loads it into a server with those defaults and checks what matters.

"Production" is a copy of the CI scratch database, never Supabase."""

from __future__ import annotations

import gzip
import io
import os
import shlex
import shutil
import subprocess
import tarfile

from test_backup_db_dump import BASE, _archive, _psql, needs_pg, prod  # noqa: F401 (prod: a fixture)
from test_backup_restore import SCRIPTS, age_key, drill, mac, names, sh  # noqa: F401 (mac: a fixture)
from test_restore_drill_o6_4 import _drill_mod

RIGHTS = (SCRIPTS / "backup_rights.sql").read_text()
FIVE = ("kb_planned_stop", "kb_notify_claim", "kb_notify_report", "kb_notify_sender_key", "kb_engine_run_profile")


def _restored(db: str, target: str) -> None:
    """`db`'s kaibot and public, dumped as the backup does, in a new database that opens objects as Supabase does."""
    _psql("postgres", f"drop database if exists {target}")
    _psql("postgres", f"create database {target}")
    _psql(target, _drill_mod().STANDINS)
    dump = subprocess.run(["pg_dump", *shlex.split(BASE), "-d", db, "--no-owner", "--no-privileges",
                           "--quote-all-identifiers", "--schema=kaibot", "--schema=public"], capture_output=True,
                          text=True, check=True).stdout
    subprocess.run(["psql", *shlex.split(BASE), "-d", target, "-X", "-q"], input=dump, capture_output=True, text=True)


def _open(db: str) -> set[str]:
    return set(_psql(db, "select p.proname from pg_proc p where p.pronamespace = 'public'::regnamespace and p.proname "
                         f"in {FIVE} and has_function_privilege('anon', p.oid, 'execute')").split())


@needs_pg
def test_o8_3_the_rights_part_gives_a_new_project_exactly_productions_rights(prod):
    *_, db = prod
    target = f"kb_rights_{os.getpid()}"
    # a table right and a default of its own kind, so nothing passes because everything is simply closed
    _psql(db, "create table public.kb_seen (x int); grant select on public.kb_seen to anon with grant option; "
              "create sequence public.kb_seq; grant usage on sequence public.kb_seq to authenticated;")
    try:
        before = _psql(db, RIGHTS)
        _restored(db, target)
        assert _open(target) == set(FIVE)  # the finding: open to anyone with the public key
        assert _psql(target, "select has_schema_privilege('service_role', 'kaibot', 'usage')") == "f"
        _psql(target, before)
        assert _psql(target, RIGHTS) == before
        assert _open(target) == set()
        assert _psql(target, "select has_table_privilege('service_role', 'kaibot.event', 'insert')") == "t"
        assert "grant select on table public.kb_seen to anon with grant option;" in before
    finally:
        _psql("postgres", f"drop database if exists {target}")


@needs_pg
def test_o8_3_the_backup_has_the_part_and_the_drill_checks_it(prod):
    r, env, home, db = prod
    x = sh(["bash", "scripts/backup_local.sh"], r, env)
    assert "backup: database dump supabase/rights.sql.gz" in x.stdout, x.stdout + x.stderr
    d = drill(r, env, "--no-code")
    assert d.returncode == 0, d.stdout + d.stderr
    assert "ok    database: rights part loaded: service_role writes" in d.stdout
    assert "kept out of 5 service-only functions" in d.stdout


@needs_pg
def test_o8_3_a_backup_that_cannot_write_the_part_says_so_and_fails(prod):
    r, env, home, db = prod
    (r / "scripts" / "backup_rights.sql").unlink()
    x = sh(["bash", "scripts/backup_local.sh"], r, env)
    assert x.returncode == 1 and "the rights part could not be written" in x.stderr, x.stdout + x.stderr
    assert "kaibot/supabase/kaibot.sql.gz" in names(_archive(home))  # the dump itself is kept


def _without(arch, edit) -> None:
    """The archive with supabase/rights.sql.gz changed by `edit` (None: taken out), its manifest made to match."""
    import hashlib

    with tarfile.open(arch) as t:
        files = {m.name: (m, t.extractfile(m).read() if m.isfile() else None) for m in t.getmembers()}
    name, man = "kaibot/supabase/rights.sql.gz", "kaibot/MANIFEST.sha256"
    new = edit(gzip.decompress(files[name][1]).decode())
    lines = [ln for ln in files[man][1].decode().splitlines() if not ln.endswith(" supabase/rights.sql.gz")]
    if new is None:
        del files[name]
    else:
        body = gzip.compress(new.encode())
        files[name] = (files[name][0], body)
        lines.append(f"{hashlib.sha256(body).hexdigest()}  supabase/rights.sql.gz")
    files[man] = (files[man][0], ("\n".join(lines) + "\n").encode())
    with tarfile.open(arch, "w:gz") as t:
        for m, body in files.values():
            if body is None:
                t.addfile(m)
            else:
                m.size = len(body)
                t.addfile(m, io.BytesIO(body))


@needs_pg
def test_o8_3_a_restore_without_rights_or_with_open_ones_fails_the_drill(prod):
    r, env, home, db = prod
    sh(["bash", "scripts/backup_local.sh"], r, env)
    arch = _archive(home)
    _without(arch, lambda s: "\n".join(ln for ln in s.splitlines() if "kb_notify_claim" not in ln
                                       and "alter default" not in ln and "kaibot.event " not in ln))
    d = drill(r, env, "--no-code")
    assert d.returncode == 1 and "anon or authenticated may call every function a later migration creates, " \
                                 "kb_notify_claim" in d.stdout, d.stdout
    assert "service_role cannot write kaibot.event" in d.stdout
    _without(arch, lambda s: None)
    d = drill(r, env, "--no-code")
    assert d.returncode == 1 and "no rights part" in d.stdout, d.stdout


def test_o8_3_an_encrypted_part_without_its_key_is_a_note_and_a_missing_one_a_failure(tmp_path):
    m = _drill_mod()
    d = m.Drill()
    (tmp_path / "rights.sql.gz.age").write_bytes(b"x")
    m.check_rights(tmp_path, None, "", d)
    assert d.failures == []
    (tmp_path / "rights.sql.gz.age").unlink()
    m.check_rights(tmp_path, None, "", d)
    assert len(d.failures) == 1
    m.check_rights(tmp_path, "x", "", d)  # the questions were not answered: never "ok"
    assert len(d.failures) == 2


@needs_pg
def test_another_copys_backup_reads_its_own_rights_file_not_the_pinned_engines(prod, tmp_path):
    """The engine's checkout is an older release without the file; the copy that runs the backup has it."""
    r, env, home, db = prod
    (r / "scripts" / "backup_rights.sql").unlink()
    tools = tmp_path / "tools" / "scripts"
    tools.mkdir(parents=True)
    for n in ("backup_local.sh", "backup_rights.sql"):
        shutil.copy(SCRIPTS / n, tools)
    x = sh(["bash", "scripts/backup_local.sh"], tools.parent, {**env, "KAIBOT_ENGINE_CHECKOUT": str(r)})
    assert "backup: database dump supabase/rights.sql.gz" in x.stdout, x.stdout + x.stderr
