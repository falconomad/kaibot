"""Audit 6 B6-2 (#1518, migration 0090): the service key writes only the tables the engine and the night jobs write.

Before 0090, 0004's default privilege gave service_role insert/update/delete on 61 of 67 kaibot tables, whatever
narrower grant a later file wrote. Here:

- the expected rights of service_role on every kaibot table, after every migration (scratch Postgres);
- a table a later migration creates starts with select only (0004's default is now select);
- every kaibot function that writes a table is SECURITY DEFINER, so no kb_* function relies on the key's rights;
- the inventory: every table the code writes with the PostgREST store (src/ and scripts/: each
  `insert/upsert/update/delete("<table>", ...)`, and the journal's replicated tables) has the rights it needs.
  A new write to a closed table fails here, before it fails in production.

The SQL checks need KAIBOT_TEST_PG (CI and KAIBOT_TEST_PG_AUTO=1 build it); the inventory needs nothing."""

from __future__ import annotations

import ast
import os
import shlex
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PG = os.environ.get("KAIBOT_TEST_PG")

IU = {"insert", "update"}
# service_role's write rights per kaibot table after 0090 (select on every table; tables not named: none)
WRITES: dict[str, set[str]] = {
    **{t: IU for t in ("command", "daily_close", "daily_result", "gate_run", "headline", "heartbeat",
                       "history_request", "ledger", "ledger_day", "ledger_position", "market_notice", "order",
                       "replay_job", "room_session", "run", "segment", "signal", "ticker_check", "trade", "fill",
                       "halt", "news_item", "trial")},
    "news_cluster": IU | {"delete"},
    **{t: {"insert"} for t in ("event", "gate_random", "gate_report", "trial_registry")},
}
NO_SELECT = {"change_log",  # 0077: the change log is for the owner's functions only
             "deadman_key_probe",  # 0093: the dead-man's key probe is the database's own (revoke all)
             "agreement_text", "agreement_record"}  # 0123: read and written by the database's own functions only
# the audit's examples: each must be closed to writes with the key
CLOSED = ("level_limit", "config", "config_draft", "config_theme", "config_universe", "strategy_registry",
          "market_calendar_exception", "deadman_pass", "deadman_mark", "invite", "profile", "monitor_key", "user_rule",
          "rule_test_request", "rule_experiment", "rule_draft", "notify_device", "notify_config")

STORE_WRITES = {"insert": "insert", "upsert": "insert", "update": "update", "delete": "delete"}


def _store_writes() -> dict[str, set[str]]:
    """Table -> rights, from every `.insert/.upsert/.update/.delete("<table>", ...)` in src/ and scripts/ (a module
    constant as the table counts too). An upsert needs insert and update."""
    out: dict[str, set[str]] = {}
    for p in [*(ROOT / "src").rglob("*.py"), *(ROOT / "scripts").rglob("*.py")]:
        tree = ast.parse(p.read_text())
        consts = {t.id: n.value.value for n in ast.walk(tree) if isinstance(n, ast.Assign)
                  and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str)
                  for t in n.targets if isinstance(t, ast.Name)}
        for n in ast.walk(tree):
            if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in STORE_WRITES
                    and n.args):
                continue
            a = n.args[0]
            name = (a.value if isinstance(a, ast.Constant) and isinstance(a.value, str)
                    else consts.get(a.id) if isinstance(a, ast.Name) else None)
            if name is None or not name.replace("_", "").isalpha() or not name.islower():
                continue
            rights = out.setdefault(name, set())
            rights.add(STORE_WRITES[n.func.attr])
            if n.func.attr == "upsert":
                rights.add("update")
    return out


def test_b6_2_every_store_write_in_the_code_has_its_right():
    from kaibot.engine import journal

    found = _store_writes()
    for t in journal.LOCAL_TABLES:  # the replicator inserts every one of them (and applies the journal's updates)
        found.setdefault(t, set()).update({"insert"} if t in {"event", "gate_random", "gate_report"} else IU)
    assert {"heartbeat", "halt", "ledger_position", "news_cluster", "command"} <= set(found)  # the scan works
    missing = {t: sorted(r - WRITES.get(t, set())) for t, r in found.items() if r - WRITES.get(t, set())}
    assert not missing, (f"the code writes these with the service key but 0090 does not grant it: {missing}; "
                         "grant it in a new migration and add it to WRITES")


def test_b6_2_the_audits_tables_are_not_in_the_write_list():
    assert not set(CLOSED) & set(WRITES)


# ------------------------------------------------------------------ against a scratch Postgres

def _psql(sql: str) -> str:
    r = subprocess.run(["psql", *shlex.split(PG or ""), "-X", "-q", "-At", "-F", "|", "-v", "ON_ERROR_STOP=1"],
                       input=sql, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-2000:]
    return r.stdout.strip()


needs_pg = pytest.mark.skipif(not PG, reason="set KAIBOT_TEST_PG to a scratch Postgres")


@needs_pg
def test_b6_2_service_role_has_exactly_the_expected_rights_on_every_table():
    rows = _psql("""select c.relname,
        has_table_privilege('service_role', c.oid, 'select'),
        concat_ws(',', case when has_table_privilege('service_role', c.oid, 'insert') then 'insert' end,
                       case when has_table_privilege('service_role', c.oid, 'update') then 'update' end,
                       case when has_table_privilege('service_role', c.oid, 'delete') then 'delete' end,
                       case when has_table_privilege('service_role', c.oid, 'truncate') then 'truncate' end)
      from pg_class c where c.relnamespace = 'kaibot'::regnamespace and c.relkind in ('r', 'v', 'p') order by 1;""")
    actual = {}
    for line in rows.splitlines():
        name, sel, rights = line.split("|")
        actual[name] = (sel == "t", set(filter(None, rights.split(","))))
    assert len(actual) >= 67 and set(CLOSED) <= set(actual) and set(WRITES) <= set(actual)
    wrong = {t: got for t, got in actual.items()
             if got != (t not in NO_SELECT, WRITES.get(t, set()) if t not in {"engine_lease", "owner", "helper"}
                        else set())}
    assert not wrong, f"service_role rights differ from 0090's list: {wrong}"


@needs_pg
def test_b6_2_a_new_kaibot_table_starts_with_select_only():
    out = _psql("""begin;
      create table kaibot.b6_2_probe (id int);
      select has_table_privilege('service_role', 'kaibot.b6_2_probe', 'select'),
             has_table_privilege('service_role', 'kaibot.b6_2_probe', 'insert'),
             has_table_privilege('service_role', 'kaibot.b6_2_probe', 'update'),
             has_table_privilege('service_role', 'kaibot.b6_2_probe', 'delete');
      rollback;""")
    assert out == "t|f|f|f"


@needs_pg
def test_b6_2_every_kaibot_function_that_writes_is_security_definer():
    out = _psql(r"""select n.nspname || '.' || p.proname from pg_proc p join pg_namespace n on n.oid = p.pronamespace
      where n.nspname in ('kaibot', 'public') and not p.prosecdef
        and lower(p.prosrc) ~ '(insert\s+into|update\s+(kaibot\.)?[a-z_"]+\s+set|delete\s+from)';""")
    assert out == "", f"these write as the caller, so they would depend on service_role's table rights: {out}"


@needs_pg
def test_b6_2_the_key_cannot_raise_a_ceiling_or_add_a_holiday():
    for sql in ("update kaibot.level_limit set max_positions = max_positions",
                "insert into kaibot.market_calendar_exception (day) values (current_date)",
                "insert into kaibot.monitor_key (sha256) values (repeat('a', 64))"):
        r = subprocess.run(["psql", *shlex.split(PG or ""), "-X", "-q", "-At", "-v", "ON_ERROR_STOP=1"],
                           input=f"begin; set local role service_role; {sql}; rollback;", capture_output=True,
                           text=True, timeout=60)
        assert r.returncode != 0 and "permission denied" in r.stderr, (sql, r.stderr)
