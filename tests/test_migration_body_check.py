"""Audit 6 B6-4 (#1520) and O6-9 (#1557): scripts/migration_body_check.py compares the live function bodies with the
final definitions in migrations/, and the record carries its result for every migration applied from 0090 on.

Before: nothing compared content. The history table proved that a name was recorded, not that its text went in; one
body went live different from its file (0085, 16 Dec 2026) and was found by luck.

The parser and the normalisation need nothing; the end-to-end checks need KAIBOT_TEST_PG (a scratch database built
from every file: the check must find 0 differences there, and find each kind of tampering)."""

from __future__ import annotations

import importlib.util
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("migration_body_check", ROOT / "scripts" / "migration_body_check.py")
bc = importlib.util.module_from_spec(spec)
sys.modules["migration_body_check"] = bc
spec.loader.exec_module(bc)
PG = os.environ.get("KAIBOT_TEST_PG")


@pytest.mark.parametrize("args, sig", [
    ("p_holder text, p_ttl_s integer default 90", "text, integer"),
    ("pass_id bigint, hdr jsonb, flatten boolean, t timestamptz", "bigint, jsonb, boolean, timestamp with time zone"),
    ("p_limit int default 100", "integer"),
    ("p_limit integer DEFAULT 100", "integer"),
    ("x text, out y integer", "text"),
    ("double precision, text[]", "double precision, text[]"),
    ("p numeric(12, 2) = 0, q varchar(10)", "numeric, character varying"),
    ("", ""),
])
def test_b6_4_signatures_match_the_catalogue_form(args, sig):
    assert bc.signature(args) == sig


def test_b6_4_comments_and_whitespace_do_not_count_anything_else_does():
    a = "begin\n  -- why\n  return 1;  /* note */\nend"
    assert bc.fingerprint(a) == bc.fingerprint("begin return 1; end")
    assert bc.fingerprint(a) != bc.fingerprint("begin return 2; end")
    assert bc.fingerprint("select 'a\u200bb'") != bc.fingerprint("select 'ab'")  # an invisible character counts


def test_b6_4_the_files_final_definition_wins_and_drops_remove(tmp_path):
    (tmp_path / "0001_a.sql").write_text(
        "create or replace function kaibot.f(p int) returns int language sql as $$ select 1 $$;\n"
        "create function kaibot.g() returns int language sql as $f$ select 'create function x' $f$;\n"
        "do $d$ begin execute 'create function kaibot.h() returns int as $x$ select 1 $x$'; end $d$;\n")
    (tmp_path / "0002_b.sql").write_text(
        "-- create or replace function kaibot.f(p int) in a comment is no definition\n"
        "create or replace function kaibot.f(p integer default 3) returns int language sql as $$ select 2 $$;\n"
        "drop function if exists kaibot.g();\n")
    got = bc.expected(tmp_path)
    assert set(got) == {"kaibot.f(integer)"}
    assert got["kaibot.f(integer)"].file == "0002_b.sql" and got["kaibot.f(integer)"].fingerprint == \
        bc.fingerprint(" select 2 ")


def test_b6_4_every_migration_function_is_found():
    got = bc.expected()
    assert len(got) > 150
    assert "kaibot.deadman_act(bigint, jsonb, boolean, timestamp with time zone)" in got
    assert got["public.kb_notify_claim(integer)"].file.startswith("0121")


def test_b6_4_json_answers_in_the_shapes_agents_save():
    rows = [{"schema": "kaibot", "name": "f", "args": "p integer", "fingerprint": "x"}]
    for text in (json.dumps(rows), json.dumps({"result": rows}), json.dumps([{"json_agg": rows}])):
        assert bc.rows_from_json(text) == rows
    with pytest.raises(ValueError):
        bc.rows_from_json(json.dumps([{"name": "f"}]))


def test_b6_4_print_sql_is_read_only(capsys):
    assert bc.main(["--print-sql"]) == 0
    sql = capsys.readouterr().out.lower()
    assert sql.startswith("select") and not any(w in sql for w in ("insert", "update ", "delete", "create", "drop"))


# ------------------------------------------------------------------ against a scratch Postgres

def _psql(db: str, sql: str) -> str:
    r = subprocess.run(["psql", *shlex.split(PG or ""), "-d", db, "-X", "-q", "-At", "-v", "ON_ERROR_STOP=1"],
                       input=sql, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-2000:]
    return r.stdout.strip()


@pytest.fixture
def db():
    if not PG:
        pytest.skip("set KAIBOT_TEST_PG to a scratch Postgres")
    name = f"kb_body_check_{os.getpid()}"
    _psql("postgres", f"drop database if exists {name};")
    _psql("postgres", f"create database {name} template kb_all;")
    try:
        yield name
    finally:
        _psql("postgres", f"drop database if exists {name};")


def _check(db: str) -> list[str]:
    rows = bc.rows_from_psql([*shlex.split(PG or ""), "-d", db])
    return bc.check(rows)[0]


def test_b6_4_a_database_built_from_the_files_has_no_difference(db):
    rows = bc.rows_from_psql([*shlex.split(PG or ""), "-d", db])
    diffs, n = bc.check(rows)
    assert diffs == []
    assert n == len(bc.expected()) and n > 150


def test_b6_4_python_and_postgres_normalise_alike(db):
    tricky = "begin\n\t-- a /* b\n  x := 'c -- d';  /* e\n f */ return\r\n 1;\fend"
    _psql(db, "set check_function_bodies = off; "
              f"create function kaibot.b64_probe() returns int language plpgsql as $q${tricky}$q$;")
    rows = [r for r in bc.rows_from_psql([*shlex.split(PG or ""), "-d", db]) if r["name"] == "b64_probe"]
    assert rows[0]["fingerprint"] == bc.fingerprint(tricky)


def test_b6_4_a_changed_line_is_found_and_a_reformat_is_not(db):
    src = _psql(db, "select prosrc from pg_proc where proname = 'is_owner';")
    assert "aal2" in src or "mfa" in src
    _psql(db, "create or replace function kaibot.is_owner() returns boolean language sql stable security definer "
              f"set search_path = '' as $q$\n-- reformatted\n{src}\n\n$q$;")
    assert _check(db) == []
    _psql(db, "create or replace function kaibot.is_owner() returns boolean language sql stable security definer "
              "set search_path = '' as $q$ select true $q$;")
    diffs = _check(db)
    assert len(diffs) == 1 and diffs[0].startswith("differs: kaibot.is_owner()")


def test_b6_4_a_missing_and_an_extra_function_are_found(db):
    _psql(db, "drop function kaibot.deadman_clean(text); "
              "create function public.kb_hand_made() returns int language sql as $q$ select 1 $q$;")
    diffs = _check(db)
    assert any(d.startswith("missing: kaibot.deadman_clean(text)") for d in diffs)
    assert any(d.startswith("extra: public.kb_hand_made()") for d in diffs)
    assert len(diffs) == 2


def test_b6_4_the_json_path_gives_the_same_answer(db, tmp_path):
    out = _psql(db, bc.LIVE_SQL)
    f = tmp_path / "answer.json"
    f.write_text(json.dumps([{"json_agg": json.loads(out)}]))
    assert bc.main(["--json", str(f)]) == 0


# ------------------------------------------------------------------ the record (O6-9, #1557) and the weekly job

rc_spec = importlib.util.spec_from_file_location("migration_record_check",
                                                 ROOT / "scripts" / "migration_record_check.py")
rc = importlib.util.module_from_spec(rc_spec)
sys.modules["migration_record_check"] = rc
rc_spec.loader.exec_module(rc)


def _record(entry: str) -> str:
    return f"# x\n\n## What production has now\n\n{entry}\n\n## Apply in this order\n"


def test_o6_9_an_applied_entry_from_0090_on_must_carry_a_clean_body_check():
    files, hist = ["0088", "0090"], [("20261218000000", "0088_x"), ("20261218000100", "0090_y")]
    plain = _record("- 0088: **applied by Product on 18 Dec 2026**\n- 0090: **applied by Product on 18 Dec 2026**")
    diffs = rc.compare(files, hist, rc.record_status(plain), rc.record_dates(plain), [], rc.record_bodies(plain))
    assert diffs == [d for d in diffs if "0090" in d] and len(diffs) == 1 and "body-check" in diffs[0]
    ok = plain.replace("- 0090: **applied by Product on 18 Dec 2026**",
                       "- 0090: **applied by Product on 18 Dec 2026; body check: 0 differences (201 functions)**")
    assert rc.compare(files, hist, rc.record_status(ok), rc.record_dates(ok), [], rc.record_bodies(ok)) == []


def test_b6_4_the_weekly_record_job_prints_the_body_check_as_a_report_only(tmp_path, monkeypatch, capsys):
    rows = [{"schema": "kaibot", "name": "nobody_defines_me", "args": "", "fingerprint": "0"}]
    psql = tmp_path / "psql"
    psql.write_text("#!/bin/sh\ncase \"$*\" in *json_agg*) echo '" + json.dumps(rows) + "' ;;\n"
                    "*) printf '20261101000001\\t0001_m\\n' ;; esac\n")
    psql.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    code = rc.main(["--service", "kaibot-prod"])
    out = capsys.readouterr().out
    assert "body check (report only): extra: kaibot.nobody_defines_me()" in out
    assert "body check (report only): " in out.splitlines()[-1]
    assert code == 1  # the record's own differences (a one-row history), not the body check's
    psql.write_text("#!/bin/sh\ncase \"$*\" in *json_agg*) exit 2 ;; *) printf '20261101000001\\t0001_m\\n' ;; esac\n")
    rc.main(["--service", "kaibot-prod"])
    assert "body check (report only): could not run" in capsys.readouterr().out
