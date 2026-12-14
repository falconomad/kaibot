"""Migration 0068 (#1246, audit 4 R-7): the trial registry off the one disk, through the helper's narrow functions.

Before the change `kaibot.trial_registry` (0015) could only be written with the service key, which the research
runner does not hold, and held 0 rows in production. The file checks run everywhere; the SQL checks need the scratch
Postgres of tests/pg_scratch.py (KAIBOT_TEST_PG; CI builds it)."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest
from test_helper_role_sql import HELPER, OTHER, OWNER, needs_pg, psql, refused, seeded  # noqa: F401  (fixture)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from kaibot.evaluation import trials  # noqa: E402

M68 = ROOT / "migrations" / "0068_trial_registry_mirror.sql"
FNS = ["public.kb_helper_trial_registry_missing", "public.kb_helper_trial_registry_digest",
       "public.kb_helper_trial_registry_append"]


def _code() -> str:
    return "\n".join(ln for ln in M68.read_text().splitlines() if not ln.lstrip().startswith("--")).lower()


# ---------------------------------------------------------------- the file


def test_0068_is_additive_and_every_function_checks_the_helper_first():
    s = _code()
    assert not re.search(r"\b(drop|truncate|alter table|alter function|delete from|update kaibot)\b", s)
    assert re.findall(r"create or replace function (\w+\.\w+)\(", s) == FNS
    for body in s.split("create or replace function ")[1:]:
        head, code = body.split("as $$", 1)
        assert "security definer set search_path = ''" in head
        first = code.split("\nbegin\n", 1)[1].lstrip()
        assert first.startswith("if not kaibot.is_helper() then raise exception 'not authorised'")
    assert " to anon" not in s and " to service_role" not in s
    assert s.count("from public, anon, service_role;") == 3
    assert "on conflict (trial_id) do nothing" in s  # insert only: 0015's triggers refuse every update
    assert not any(re.match(r"^--\s*(NOT )?APPLIED\b", ln) for ln in M68.read_text().splitlines())


def test_the_migration_record_lists_0068_as_applied():
    """0068 was pending until Product applied it on 12 Dec 2026 (history row 20261212174102, read 14 Dec)."""
    doc = (ROOT / "docs" / "ops" / "migrations_pending.md").read_text()
    assert re.search(r"^- 0068: \*\*applied by Product on 12 Dec 2026", doc, re.M)
    assert "migrations/0068_trial_registry_mirror.sql" in doc


# ---------------------------------------------------------------- the database


@pytest.fixture
def reg(seeded):  # noqa: F811
    wipe = "set session_replication_role = replica; delete from kaibot.trial_registry;"  # append-only otherwise
    psql(wipe, role=None)
    yield
    psql(wipe, role=None)


def _rows(*ids: str, n: int = 1) -> list[dict]:
    return [trials.db_row({"trial_id": i, "strategy": "trend_momentum", "n_trials": n, "ts": "2026-12-01T10:00:00Z",
                           "prereg_sha256": "ab", "metrics": {"x": 1.5}}) for i in ids]


def _lit(x) -> str:
    return "'" + json.dumps(x).replace("'", "''") + "'::jsonb"


def _ids(ids: list[str]) -> str:
    return "array[" + ",".join("'" + i.replace("'", "''") + "'" for i in ids) + "]::text[]"


@needs_pg
def test_the_helper_backfills_once_and_the_digest_equals_the_files(reg):
    ids = ["b_20261201T100000", "a_20261201T100000", "Z_upper", "ü_after_z"]  # code-point order, not the locale's
    assert set(json.loads(psql("select to_jsonb(public.kb_helper_trial_registry_missing(" + _ids(ids) + "));",
                               uid=HELPER))) == set(ids)
    out = json.loads(psql(f"select public.kb_helper_trial_registry_append({_lit(_rows(*ids, n=3))});", uid=HELPER))
    assert out["received"] == 4 and out["added"] == 4 and out["rows"] == 4 and out["configurations_logged"] == 12
    assert out["ids_sha256"] == trials.ids_sha256(ids)
    # a second mirror adds nothing and changes nothing (insert only, on conflict do nothing)
    out = json.loads(psql(f"select public.kb_helper_trial_registry_append({_lit(_rows(*ids, n=9))});", uid=HELPER))
    assert out["added"] == 0 and out["rows"] == 4 and out["configurations_logged"] == 12
    assert json.loads(psql("select to_jsonb(public.kb_helper_trial_registry_missing(" + _ids([*ids, "new"]) + "));",
                           uid=HELPER)) == ["new"]
    d = json.loads(psql("select public.kb_helper_trial_registry_digest();", uid=HELPER))
    assert d["rows"] == 4 and d["ids_sha256"] == trials.ids_sha256(ids)
    row = json.loads(psql("select row::text from kaibot.trial_registry where trial_id = 'Z_upper';", role=None))
    assert row["metrics"] == {"x": 1.5}
    # the copy stays append-only
    refused("update kaibot.trial_registry set n_trials = 0;", "append-only", role=None)


@needs_pg
def test_an_empty_table_has_the_digest_of_an_empty_file(reg):
    d = json.loads(psql("select public.kb_helper_trial_registry_digest();", uid=HELPER))
    assert d["rows"] == 0 and d["configurations_logged"] == 0 and d["ids_sha256"] == trials.ids_sha256([])


@needs_pg
def test_only_the_helper_may_call_them(reg):
    calls = [f"select public.kb_helper_trial_registry_append({_lit(_rows('x'))});",
             "select public.kb_helper_trial_registry_digest();",
             "select public.kb_helper_trial_registry_missing(array['x']);"]
    for sql in calls:
        for uid in (OWNER, OTHER):
            refused(sql, "not authorised", uid=uid)
        refused(sql, "permission denied", role="anon")
        refused(sql, "permission denied", role="service_role")
    assert psql("select count(*) from kaibot.trial_registry;", role=None) == "0"


@needs_pg
def test_a_bad_row_or_a_big_batch_writes_nothing(reg):
    bad = [*_rows("good"), {"trial_id": "nostrategy", "row": {}}]
    refused(f"select public.kb_helper_trial_registry_append({_lit(bad)});", "row", uid=HELPER)
    refused(f"select public.kb_helper_trial_registry_append({_lit({'trial_id': 'x'})});", "json array", uid=HELPER)
    big = [r for i in range(501) for r in _rows(f"t{i}")]
    refused(f"select public.kb_helper_trial_registry_append({_lit(big)});", "at most 500", uid=HELPER)
    assert psql("select count(*) from kaibot.trial_registry;", role=None) == "0"
