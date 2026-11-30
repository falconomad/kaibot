"""Migration 0058 (#838, M22 ticket 10B.5; third audit O-11): a narrow sign-in for the calendar writer, and a service
key that can no longer write the owner or helper tables. (The heartbeat watcher's narrow read is 0057's, #852.)

The file checks run everywhere. The SQL checks need the scratch Postgres of tests/pg_scratch.py (KAIBOT_TEST_PG; CI
builds it). In them a signed-in user is what it is in production: the `authenticated` role with its user id."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from test_helper_role_sql import HELPER, OTHER, OWNER, needs_pg, psql, refused, seeded  # noqa: F401  (fixture)

ROOT = Path(__file__).resolve().parents[1]
M58 = ROOT / "migrations" / "0058_narrow_calendar_writer.sql"


def _code() -> str:
    return "\n".join(ln for ln in M58.read_text().splitlines() if not ln.lstrip().startswith("--")).lower()


# ---------------------------------------------------------------- the file


def test_0058_writes_no_row_and_its_function_checks_the_helper_first():
    s = _code()
    assert not re.search(r"\b(drop|truncate kaibot|alter function|delete from|insert into|update kaibot)\b", s)
    assert re.findall(r"create or replace function (\w+\.\w+)\(", s) == ["public.kb_helper_calendar_refresh"]
    head, body = s.split("as $$", 1)
    assert "security definer set search_path = ''" in head
    assert body.index("if not kaibot.is_helper() then raise exception 'not authorised'") < body.index(
        "return kaibot.earnings")
    assert " to anon" not in s and " to service_role" not in s
    for table in ("owner", "helper"):
        assert f"revoke insert, update, delete, truncate on kaibot.{table} from service_role;" in s
    # the service key's calendar path stays until the helper's works (no owner step, the card never goes stale)
    assert "earnings_calendar_refresh(jsonb, timestamptz) from service_role" not in s
    assert not any(re.match(r"^--\s*(NOT )?APPLIED\b", ln) for ln in M58.read_text().splitlines())


def test_the_writer_prefers_the_helper_and_never_works_around_a_broken_helper_file():
    av = (ROOT / "scripts" / "fetch_av_earnings.py").read_text()
    body = av[av.index("def write_calendar"):av.index("def run_calendar")]
    assert body.index("helper_factory or make_helper") < body.index("store_factory or make_store")
    assert 'raise RuntimeError(why)' in body  # a helper.env holding a service key: no fall-back
    helper = av[av.index("def make_helper"):av.index("def make_store")]
    assert "SERVICE" not in helper and "read_names" not in helper and "env_file" not in helper


# ---------------------------------------------------------------- the database


@pytest.fixture
def cal(seeded):  # noqa: F811
    psql("delete from kaibot.earnings_calendar;", role=None)
    yield
    psql("delete from kaibot.earnings_calendar;", role=None)


ROWS = ("jsonb_build_array(jsonb_build_object('symbol', 'ZZQ', 'fiscal_date_ending', '2026-12-31', "
        "'report_date', ((now() at time zone 'America/New_York')::date + 3)::text))")


@needs_pg
def test_the_service_role_cannot_write_the_owner_or_the_helper_list(cal):
    for table in ("owner", "helper"):
        for priv in ("insert", "update", "delete", "truncate"):
            assert psql(f"select has_table_privilege('service_role', 'kaibot.{table}', '{priv}');", role=None) == "f"
        assert psql(f"select has_table_privilege('service_role', 'kaibot.{table}', 'select');", role=None) == "t"
    refused(f"insert into kaibot.owner (user_id) values ('{OTHER}');", "permission denied", role="service_role")
    refused("delete from kaibot.owner;", "permission denied", role="service_role")
    refused(f"insert into kaibot.helper (user_id, name) values ('{OTHER}', 'x');", "permission denied",
            role="service_role")
    # the engine's own writes are untouched
    for table in ("heartbeat", "command"):
        assert psql(f"select has_table_privilege('service_role', 'kaibot.{table}', 'update');", role=None) == "t"


@needs_pg
def test_only_the_helper_writes_through_the_narrow_function_and_the_old_path_still_works(cal):
    out = json.loads(psql(f"select public.kb_helper_calendar_refresh({ROWS}, now());", uid=HELPER))
    assert out["upserted"] == 1 and out["rows"] == 1
    for uid in (OWNER, OTHER):
        refused(f"select public.kb_helper_calendar_refresh({ROWS}, now());", "not authorised", uid=uid)
    refused(f"select public.kb_helper_calendar_refresh({ROWS}, now());", "permission denied", role="anon")
    refused(f"select public.kb_helper_calendar_refresh({ROWS}, now());", "permission denied", role="service_role")
    # until helper.env exists the job keeps 0054's path with the service key (no owner step)
    out = json.loads(psql(f"select kaibot.earnings_calendar_refresh({ROWS}, now());", role="service_role"))
    assert out["upserted"] == 1 and out["rows"] == 1
    refused(f"select kaibot.earnings_calendar_refresh({ROWS}, now());", "permission denied", uid=HELPER)
    big = "(select jsonb_agg(jsonb_build_object('symbol', 'ZZQ')) from generate_series(1, 5001))"
    refused(f"select public.kb_helper_calendar_refresh({big}, now());", "at most 5000", uid=HELPER)
