# ruff: noqa: F811
"""R2-OPS-1: a restored database keeps Kaibo's triggers and policies on tables of other schemas.

A dump of kaibot and public holds none of them, so a database restored from it let anyone sign up, and the drill said
PASSED. The backup now has a guards part (scripts/backup_guards.sql), the drill loads it and names what is missing, and
scripts/restore_guards.sql stands in for a backup made before the part existed.

"Production" is a copy of the CI scratch database, never Supabase."""

from __future__ import annotations

import io
import os
import subprocess
import tarfile

import pytest
from test_backup_db_dump import _archive, _psql, needs_pg, prod  # noqa: F401 (prod: a fixture)
from test_backup_restore import SCRIPTS, age_key, drill, mac, names, sh  # noqa: F401 (mac: a fixture)
from test_backup_rights_o8_3 import RIGHTS, _restored
from test_restore_drill_o6_4 import _drill_mod

GUARDS = (SCRIPTS / "backup_guards.sql").read_text()
STRANGER = ("set kaibot.allow_direct_signup = 'off'; insert into auth.users (id, email) "
            "values ('00000000-0000-0000-0000-0000000000bb', 'stranger@example.com');")


@needs_pg
@pytest.mark.parametrize("source", ["the backup's part", "restore_guards.sql"])
def test_a_restored_database_has_productions_triggers_and_policies(prod, source):
    *_, db = prod
    target = f"kb_guards_{os.getpid()}"
    try:
        before = _psql(db, GUARDS)
        assert len(before.splitlines()) == 7, before
        m = _drill_mod()
        assert len(m.GUARDS) == 7 and set(m.GUARDS) <= set(_psql(db, m.GUARDS_Q).splitlines())
        rights = _psql(db, RIGHTS)
        _restored(db, target)
        _psql(target, rights)
        _psql(target, "insert into auth.users (id, email) values ('00000000-0000-0000-0000-0000000000aa', 'o@x.com')")
        assert _psql(target, GUARDS) == ""  # the finding
        _psql(target, f"begin; {STRANGER} rollback;")  # ... and anyone gets in
        part = before if source == "the backup's part" else (SCRIPTS / "restore_guards.sql").read_text()
        _psql(target, part)
        assert _psql(target, GUARDS) == before
        with pytest.raises(subprocess.CalledProcessError) as e:
            _psql(target, STRANGER)
        assert "sign-up is by invite only" in e.value.stderr
        _psql(target, part)  # loaded twice: no error, no second copy
        assert _psql(target, GUARDS) == before
    finally:
        _psql("postgres", f"drop database if exists {target}")


@needs_pg
@pytest.mark.parametrize("age", [False, True])
def test_the_backup_has_the_part_and_the_drill_checks_it(prod, age):
    r, env, home, db = prod
    key = ["--identity", str(age_key(home))] if age else []
    x = sh(["bash", "scripts/backup_local.sh"], r, env)
    assert f"backup: database dump supabase/guards.sql.gz{'.age' if age else ''}" in x.stdout, x.stdout + x.stderr
    d = drill(r, env, "--no-code", *key)
    assert d.returncode == 0, d.stdout + d.stderr
    assert "ok    database: guards part loaded: sign-up by invite only, 7 triggers and policies" in d.stdout


def _drop_part(arch) -> None:
    """The archive as it was before the part existed."""
    with tarfile.open(arch) as t:
        files = [(m, t.extractfile(m).read() if m.isfile() else None) for m in t.getmembers()]
    with tarfile.open(arch, "w:gz") as t:
        for m, body in files:
            if m.name.endswith("/guards.sql.gz"):
                continue
            if m.name.endswith("MANIFEST.sha256"):
                body = b"".join(ln for ln in body.splitlines(keepends=True) if b"guards.sql.gz" not in ln)
                m.size = len(body)
            t.addfile(m, None if body is None else io.BytesIO(body))


@needs_pg
def test_an_older_backup_fails_the_drill_with_the_file_to_load_and_everything_else_restores(prod):
    r, env, home, _db = prod
    sh(["bash", "scripts/backup_local.sh"], r, env)
    arch = _archive(home)
    _drop_part(arch)
    d = drill(r, env, "--no-code")
    fails = [ln for ln in d.stdout.splitlines() if ln.startswith("FAIL")]
    assert d.returncode == 1 and len(fails) == 1, d.stdout
    assert "ANYONE SIGN UP" in fails[0] and "scripts/restore_guards.sql" in fails[0]
    assert "ok    database: dump loaded into a scratch Postgres" in d.stdout


@needs_pg
def test_a_trigger_or_policy_that_production_lost_fails_the_drill(prod):
    r, env, _home, db = prod
    _psql(db, 'drop trigger kaibot_invite_admit on auth.users; drop policy "kb mfa required" on realtime.messages; '
              "alter table auth.users disable trigger kaibot_invite_redeem;")
    sh(["bash", "scripts/backup_local.sh"], r, env)
    d = drill(r, env, "--no-code")
    (line,) = [ln for ln in d.stdout.splitlines() if ln.startswith("FAIL")]
    assert d.returncode == 1 and "kaibot_invite_admit" in line and "kb mfa required" in line, d.stdout
    assert "kaibot_invite_redeem" in line and "kaibot_change_log" not in line


@needs_pg
def test_the_nightly_backup_does_not_fail_without_the_part_but_says_so(prod):
    r, env, home, _db = prod
    (r / "scripts" / "backup_guards.sql").unlink()
    x = sh(["bash", "scripts/backup_local.sh"], r, env)
    assert x.returncode == 3 and "FAILED" not in x.stderr, x.stdout + x.stderr  # 3: no off-box copy here, as before
    assert "backup: WARNING no guards part in the dump" in x.stdout
    n = names(_archive(home))
    assert "kaibot/supabase/kaibot.sql.gz" in n and "kaibot/supabase/guards.sql.gz" not in n


def test_an_encrypted_part_without_its_key_is_a_note_and_no_answer_is_never_ok(tmp_path):
    m = _drill_mod()
    d = m.Drill()
    (tmp_path / "guards.sql.gz.age").write_bytes(b"x")
    m.check_guards(tmp_path, None, "", d)
    assert d.failures == []
    m.check_guards(tmp_path, "x", "?", d)
    assert len(d.failures) == 1
