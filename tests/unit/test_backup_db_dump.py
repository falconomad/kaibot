# ruff: noqa: F811
"""Audit 3 O-15 (#889): the database has a backup on the free plan. The nightly archive holds a logical dump of the
schemas kaibot and public and of the migration history (supabase/kaibot.sql.gz, in MANIFEST.sha256; encrypted in
the archive too when an age key is set up), and the restore drill loads it into a throwaway Postgres and prints the
row counts of kaibot.run, kaibot.ledger and kaibot.trade.

"Production" is a copy of the CI scratch database with every migration applied (tests/pg_scratch.py), reached
through a libpq service file as on the Mac; never Supabase. Without that database (KAIBOT_TEST_PG_BASE) the
end-to-end tests skip; the not-set-up and failure paths run everywhere."""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import tarfile

import pytest
from test_backup_restore import age_key, drill, mac, names, sh  # noqa: F401, F811 (mac: a fixture)

BASE = os.environ.get("KAIBOT_TEST_PG_BASE")
needs_pg = pytest.mark.skipif(not BASE or not shutil.which("pg_dump"),
                              reason="needs the CI scratch Postgres (KAIBOT_TEST_PG_AUTO=1) and pg_dump")


def _psql(db: str, q: str) -> str:
    r = subprocess.run(["psql", *shlex.split(BASE), "-d", db, "-X", "-q", "-At", "-v", "ON_ERROR_STOP=1"], input=q,
                       capture_output=True, text=True, check=True)
    return r.stdout.strip()


@pytest.fixture
def prod(mac, tmp_path):
    """A copy of the scratch database with some rows and a migration history, and a libpq service file for it."""
    r, env, home = mac
    db = f"kb_dump_{os.getpid()}"
    _psql("postgres", f"drop database if exists {db}")
    _psql("postgres", f"create database {db} template kb_all")
    _psql(db, """
      insert into kaibot.run (amount_usd, status) values (5000, 'ended'), (7000, 'running');
      insert into auth.users (id, email) values ('00000000-0000-0000-0000-0000000000aa', 'o@example.com');
      insert into kaibot.owner (user_id) values ('00000000-0000-0000-0000-0000000000aa');
      -- audit 6 O-4 (#1552): production's Vault holds the dead-man's paper pair; the drill checks its names
      insert into vault.secrets (name, secret) values ('kaibot_alpaca_paper_key_id', 'PKTEST'),
        ('kaibot_alpaca_paper_secret', 'paper-secret-test');
      create schema if not exists supabase_migrations;
      create table if not exists supabase_migrations.schema_migrations (version text primary key, name text);
      insert into supabase_migrations.schema_migrations values ('20261130084337', '0056_tape_every_sale_broker_time');
    """)
    a = dict(zip(shlex.split(BASE)[::2], shlex.split(BASE)[1::2], strict=True))
    svc = tmp_path / "pg_service.conf"
    svc.write_text(f"[kaibot-test]\nhost={a['-h']}\nport={a.get('-p', '5432')}\nuser={a.get('-U', 'postgres')}\n"
                   f"dbname={db}\n")
    env = {**env, "KAIBOT_BACKUP_DB": "1", "KAIBOT_MIGRATIONS_PGSERVICE": "kaibot-test", "PGSERVICEFILE": str(svc)}
    yield r, env, home, db
    _psql("postgres", f"drop database if exists {db}")


def _archive(home):
    (a,) = sorted((home / "Projects" / "kaibot-backups").glob("kaibot-*.tar.gz"))
    return a


@needs_pg
def test_the_archive_lists_the_dump_and_the_drill_loads_it_and_prints_row_counts(prod):
    r, env, home, db = prod
    x = sh(["bash", "scripts/backup_local.sh"], r, env)
    assert x.returncode == 3, x.stdout + x.stderr  # the off-box copy is not set up here: that warning only
    assert "backup: database dump supabase/kaibot.sql.gz" in x.stdout and "database dump" not in x.stderr
    arch = _archive(home)
    assert "kaibot/supabase/kaibot.sql.gz" in names(arch)
    with tarfile.open(arch) as t:
        manifest = t.extractfile("kaibot/MANIFEST.sha256").read().decode()
        dump = t.extractfile("kaibot/supabase/kaibot.sql.gz").read()
    assert " supabase/kaibot.sql.gz\n" in manifest
    import gzip

    text = gzip.decompress(dump).decode()
    assert "CREATE TABLE \"kaibot\".\"run\"" in text and "schema_migrations" in text
    assert "vault" not in text.lower().split("create schema")[0]  # no Vault, auth or cron schema is dumped
    assert 'CREATE SCHEMA "vault"' not in text and 'CREATE SCHEMA "auth"' not in text
    d = drill(r, env, "--no-code")
    assert "ok    database: dump loaded into a scratch Postgres" in d.stdout, d.stdout + d.stderr
    assert "kaibot.run 2, kaibot.ledger 0, kaibot.trade 0 rows" in d.stdout and "1 migration history rows" in d.stdout
    assert "auth.users is not in the dump" in d.stdout  # the owner row's link to auth.users: noted, not a failure
    assert d.returncode == 0, d.stdout


@needs_pg
def test_with_an_age_key_the_dump_is_encrypted_in_the_archive_and_the_drill_loads_it_with_the_identity(prod):
    r, env, home, db = prod
    ident = age_key(home)
    x = sh(["bash", "scripts/backup_local.sh"], r, env)
    assert x.returncode == 3 and "supabase/kaibot.sql.gz.age" in x.stdout, x.stdout + x.stderr
    n = names(_archive(home))
    assert "kaibot/supabase/kaibot.sql.gz.age" in n and "kaibot/supabase/kaibot.sql.gz" not in n
    d = drill(r, env, "--no-code")
    assert "the dump is age-encrypted in the archive; give --identity" in d.stdout
    d = drill(r, env, "--no-code", "--identity", str(ident))
    assert "kaibot.run 2," in d.stdout and d.returncode == 0, d.stdout


def test_not_set_up_is_a_warning_and_the_drill_notes_it(mac):
    r, env, home = mac
    env = {**env, "KAIBOT_BACKUP_DB": "1"}
    x = sh(["bash", "scripts/backup_local.sh"], r, env)
    assert x.returncode == 3 and "backup: WARNING no database dump, not set up" in x.stdout, x.stdout + x.stderr
    assert not [m for m in names(_archive(home)) if "supabase/" in m and m.endswith(".gz")]
    d = drill(r, env, "--no-code")
    assert "database: no dump in this archive (not set up" in d.stdout


def test_a_dump_that_is_set_up_and_fails_is_a_failure(mac, tmp_path):
    r, env, home = mac
    svc = tmp_path / "pg_service.conf"
    svc.write_text(f"[nowhere]\nhost={tmp_path / 'no-socket'}\nport=1\nuser=x\ndbname=x\n")
    (home / "Projects" / "kaibot-secrets" / "backup.pass").write_text("pw\n")
    env = {**env, "KAIBOT_BACKUP_DB": "1", "KAIBOT_BACKUP_PGSERVICE": "nowhere", "PGSERVICEFILE": str(svc),
           "KAIBOT_BACKUP_OFFBOX_DIR": str(tmp_path / "disk")}
    x = sh(["bash", "scripts/backup_local.sh"], r, env)
    assert x.returncode == 1 and "database dump FAILED" in x.stderr, x.stdout + x.stderr
    assert list((tmp_path / "disk").glob("kaibot-*.tar.gz.enc"))  # the rest of the backup is still written


def test_the_dump_is_off_on_purpose_without_a_warning(mac):
    r, env, home = mac
    x = sh(["bash", "scripts/backup_local.sh"], r, env)  # the fixture sets KAIBOT_BACKUP_DB=0
    assert "database dump off (KAIBOT_BACKUP_DB=0)" in x.stdout and "no database dump" not in x.stdout


@pytest.mark.parametrize("says,line", [("", "pg_dump failed: no error text"),
                                       ("Killed", "pg_dump failed: Killed"),
                                       ("pg_dump: error: no route", "pg_dump failed: pg_dump: error: no route")])
def test_a_failed_dump_always_says_something(mac, tmp_path, says, line):
    r, env, _home = mac
    b = tmp_path / "dumpbin"
    b.mkdir()
    (b / "pg_dump").write_text(f"#!/bin/sh\n[ -z '{says}' ] || echo '{says}' >&2\nexit 1\n")
    (b / "pg_dump").chmod(0o755)
    x = sh(["bash", "scripts/backup_local.sh"], r, {**env, "PATH": f"{b}{os.pathsep}{env['PATH']}",
                                                    "KAIBOT_BACKUP_DB": "1", "KAIBOT_MIGRATIONS_PGSERVICE": "x"})
    assert x.returncode == 1 and f"database dump FAILED: {line}\n" in x.stderr, x.stdout + x.stderr
