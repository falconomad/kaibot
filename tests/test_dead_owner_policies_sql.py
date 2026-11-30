"""Migration 0060 (#892, third audit O-16): the owner-select policies on kaibot.headline and kaibot.earnings_calendar
are gone. They could never apply (no USAGE on kaibot, no table privilege for authenticated). RLS stays on, and only
the service_role policies remain. The owner reads through the definer functions, as before.

The file check runs everywhere; the SQL checks need the scratch Postgres of tests/pg_scratch.py (KAIBOT_TEST_PG)."""

from __future__ import annotations

import re
from pathlib import Path

from test_helper_role_sql import needs_pg, psql

ROOT = Path(__file__).resolve().parents[1]
M60 = ROOT / "migrations" / "0060_drop_dead_owner_policies.sql"


def test_0060_drops_only_the_two_owner_select_policies():
    s = "\n".join(ln for ln in M60.read_text().splitlines() if not ln.lstrip().startswith("--")).lower()
    assert re.findall(r"drop policy if exists \"([^\"]+)\" on (kaibot\.\w+);", s) == [
        ("owner reads headlines", "kaibot.headline"), ("owner reads earnings calendar", "kaibot.earnings_calendar")]
    assert not re.search(r"\b(grant|revoke|disable|truncate|delete|alter table|drop table)\b", s)


@needs_pg
def test_only_the_service_role_policies_remain_and_rls_stays_on():
    rows = psql("select tablename || ':' || policyname || ':' || array_to_string(roles, ',') from pg_policies "
                "where schemaname = 'kaibot' and tablename in ('headline', 'earnings_calendar') order by 1;",
                role=None).splitlines()
    assert rows == ["earnings_calendar:runner writes earnings calendar:service_role",
                    "headline:engine writes headlines:service_role"]
    assert psql("select bool_and(relrowsecurity) from pg_class where oid in ('kaibot.headline'::regclass, "
                "'kaibot.earnings_calendar'::regclass);", role=None) == "t"
    assert psql("select has_schema_privilege('authenticated', 'kaibot', 'usage');", role=None) == "f"
