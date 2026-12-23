# ruff: noqa: F811
"""Audit 6 O-4 (#1552): the dump holds everything a restore needs, and the drill proves it loads.

Beyond kaibot and public, the nightly dump now holds the kaibot pg_cron jobs (supabase/cron.sql.gz) and, only
age-encrypted, auth's accounts (supabase/auth.sql.gz.age) and the Vault secrets (supabase/vault.sql.gz.age). The
restore drill loads them into its scratch Postgres in a real restore's order (auth, the kaibot dump, Vault, cron) and
checks that the dead-man's two jobs are there and active and that the paper key pair is in Vault, printing names
only, never a secret.

"Production" is a copy of the CI scratch database (tests/pg_scratch.py; KAIBOT_TEST_PG_BASE), never Supabase."""

from __future__ import annotations

import gzip
import importlib.util
import shutil
import tarfile
from pathlib import Path

from test_backup_db_dump import _archive, _psql, needs_pg, prod  # noqa: F401 (prod: a fixture)
from test_backup_restore import SCRIPTS, age_key, drill, mac, names, sh  # noqa: F401 (mac: a fixture)

SECRET = "s3cr3t-paper-value-o64"


def _drill_mod():
    spec = importlib.util.spec_from_file_location("restore_drill_o64", SCRIPTS / "restore_drill.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _seed(db: str) -> None:
    _psql(db, f"""
      update vault.secrets set secret = 'PKO64TEST' where name = 'kaibot_alpaca_paper_key_id';
      update vault.secrets set secret = '{SECRET}' where name = 'kaibot_alpaca_paper_secret';
      insert into vault.secrets (name, secret) values ('kaibot_deadman_healthchecks_url', 'https://hc-ping.com/x');
    """)


def test_o6_4_auth_standin_adds_the_named_columns_only():
    m = _drill_mod()
    sql = ('insert into auth.users (id, email, "encrypted_password", aud) select 1;\n'
           "insert into auth.identities (id, user_id, provider) select 1;\n"
           "insert into auth.users (id, x; drop table y) select 1;\n")
    out = m.auth_standin(sql)
    assert 'alter table auth.users add column if not exists "encrypted_password" text;' in out
    assert 'alter table auth.identities add column if not exists "provider" text;' in out
    assert "drop" not in out and '"id"' not in out


def test_o6_4_backup_script_never_writes_auth_or_vault_in_plain():
    s = (SCRIPTS / "backup_local.sh").read_text()
    assert "extra_part auth 1 " in s and "extra_part vault 1 " in s and "extra_part cron 0 " in s
    assert "gzip -9 | age -R" in s  # the secret parts go straight from psql into age


@needs_pg
def test_o6_4_with_an_age_key_auth_vault_and_cron_are_dumped_and_the_drill_restores_them(prod):
    r, env, home, db = prod
    _seed(db)
    ident = age_key(home)
    x = sh(["bash", "scripts/backup_local.sh"], r, env)
    assert x.returncode == 3, x.stdout + x.stderr  # the off-box copy is not set up here: that warning only
    n = names(_archive(home))
    for part in ("auth", "vault", "cron"):
        assert f"kaibot/supabase/{part}.sql.gz.age" in n, (part, n, x.stdout)
        assert f"kaibot/supabase/{part}.sql.gz" not in n
    with tarfile.open(_archive(home)) as t:
        for m in t.getmembers():
            if m.isfile():
                assert SECRET.encode() not in t.extractfile(m).read(), m.name  # never in plain, not even gzipped
    d = drill(r, env, "--no-code", "--identity", str(ident), "--keep")
    out = d.stdout + d.stderr
    # the scratch Postgres held them in plain: gone, also with --keep
    kept = Path(d.stdout.split("restored into ")[1].strip())
    left = sorted(p.name for p in kept.iterdir())
    shutil.rmtree(kept)
    assert left == ["kaibot-runner", "unpacked"], out
    assert d.returncode == 0, out
    assert "ok    database: auth part loaded: 1 accounts" in out
    assert "ok    database: Vault part loaded: 3 secrets" in out
    assert "ok    database: cron part loaded:" in out and "kaibot_deadman, kaibot_deadman_watch active" in out
    assert "auth.users is not in the dump" not in out  # the owner row's link now restores
    assert SECRET not in out and "PKO64TEST" not in out


@needs_pg
def test_o6_4_without_an_age_key_only_cron_is_added_and_secrets_are_left_out(prod):
    r, env, home, db = prod
    _seed(db)
    x = sh(["bash", "scripts/backup_local.sh"], r, env)
    assert "no auth part in the dump: it is written only age-encrypted" in x.stdout
    assert "no vault part in the dump: it is written only age-encrypted" in x.stdout
    with tarfile.open(_archive(home)) as t:
        cron = gzip.decompress(t.extractfile("kaibot/supabase/cron.sql.gz").read()).decode()
        assert all(SECRET.encode() not in t.extractfile(m).read() for m in t.getmembers() if m.isfile())
    assert "select cron.schedule('kaibot_deadman', '* 13-21 * * 1-5', 'select kaibot.deadman_tick()');" in cron
    d = drill(r, env, "--no-code")
    assert d.returncode == 0 and "no vault part in this archive (written only age-encrypted)" in d.stdout, d.stdout


@needs_pg
def test_o6_4_a_dump_without_the_dead_mans_job_or_keys_fails_the_drill(prod):
    r, env, home, db = prod
    _psql(db, "update cron.job set active = false where jobname = 'kaibot_deadman_watch'; "
              "delete from vault.secrets where name = 'kaibot_alpaca_paper_secret';")
    ident = age_key(home)
    sh(["bash", "scripts/backup_local.sh"], r, env)
    d = drill(r, env, "--no-code", "--identity", str(ident))
    assert d.returncode == 1, d.stdout
    assert "MISSING kaibot_alpaca_paper_secret: the dead-man could not act" in d.stdout
    assert "MISSING or off: kaibot_deadman_watch" in d.stdout


def test_o6_4_a_drill_record_older_than_35_days_is_flagged(tmp_path):
    spec = importlib.util.spec_from_file_location("drill_age_o64", SCRIPTS / "restore_drill_age.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    rec = tmp_path / "drill_records"
    rec.mkdir()
    assert m.check(rec, today="2026-12-17")[0] == 1  # none yet: flagged
    (rec / "2026-11-01-restore.md").write_text("x")
    code, msg = m.check(rec, today="2026-12-17")
    assert code == 1 and "46 days" in msg
    (rec / "2026-12-01-restore.md").write_text("x")
    assert m.check(rec, today="2026-12-17") == (0, "newest restore drill record: 2026-12-01-restore.md (16 days old)")
