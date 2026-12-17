"""Migration 0086 (#1619, audit 7 B7-2): "what this rule would pick today".

The file checks run everywhere; the database checks need the scratch Postgres of tests/pg_scratch.py
(KAIBOT_TEST_PG; CI builds it). The helper publishes a snapshot of places, the owner asks for a draft's picks: the
draft is checked exactly as kb_rule_save checks it, the answer holds stocks and ranks only, nothing else is written
(no rule, no trial, no test request, no test spent), and the 61st call of a day is refused with KB429."""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
M86 = ROOT / "migrations" / "0086_rule_preview.sql"
PG = os.environ.get("KAIBOT_TEST_PG")
needs_pg = pytest.mark.skipif(not PG, reason="set KAIBOT_TEST_PG to a scratch Postgres with migration 0086 applied")
OWNER, HELPER, OTHER = (f"00000000-0000-0000-0000-00000000000{i}" for i in (1, 2, 3))
RULE = {"name": "Calm momentum", "universe": {"kind": "sp500"}, "signals": ["mom_12_1"],
        "holds": {"top": 5, "keep_until_rank": 10}, "cadence": {"every": "week", "day": "wed"},
        "filter": "index_trend", "why": "Steady winners keep winning for a few months."}
FNS = ["kaibot.rule_preview_ord", "kaibot.rule_preview_fields", "public.kb_helper_rule_preview_symbols",
       "public.kb_helper_rule_preview_publish", "public.kb_rule_preview"]
SIGNALS = ("trend_90", "mom_12_1", "mom_6_1", "near_high", "above_avg_100", "calm")


def _code() -> str:
    return "\n".join(ln for ln in M86.read_text().splitlines() if not ln.lstrip().startswith("--")).lower()


# ---------------------------------------------------------------- the file


def test_0086_is_additive_and_every_public_function_checks_its_caller_first():
    s = _code()
    assert not re.search(r"\b(drop|truncate|alter function|delete from|update kaibot)\b", s)
    assert not re.search(r"alter table (?!kaibot\.rule_(signal_snapshot(_run)?|preview_use) enable row level)", s)
    assert re.findall(r"create or replace function (\w+\.\w+)\(", s) == FNS
    for body in s.split("create or replace function public.")[1:]:
        head, code = body.split("as $$", 1)
        assert "security definer set search_path = ''" in head
        first = code.split("\nbegin\n", 1)[1].lstrip()
        who = "is_owner" if head.startswith("kb_rule_preview") else "is_helper"
        assert first.startswith(f"if not kaibot.{who}() then raise exception 'not authorised'")
    assert " to anon" not in s and " to service_role" not in s


def test_the_preview_writes_no_rule_trial_or_test_request():
    s = _code()
    preview = s.split("create or replace function public.kb_rule_preview(")[1]
    for table in ("user_rule", "rule_test_request", "trial_registry", "rule_experiment", "rule_draft"):
        assert not re.search(rf"\b(insert into|update|delete from) kaibot\.{table}\b", preview), table
    assert re.findall(r"insert into kaibot\.(\w+)", preview) == ["rule_preview_use"]
    assert "rule_budget" not in preview  # no test is spent or counted


def test_the_snapshot_stores_places_never_values():
    s = _code()
    table = s.split("create table if not exists kaibot.rule_signal_snapshot (")[1].split(");")[0]
    cols = re.findall(r"^\s+(\w+)\s", table, re.M)
    assert [c for c in cols if c.startswith("o_")] == [f"o_{k}" for k in SIGNALS]
    assert not [c for c in cols if re.search(r"price|close|ret|score|value", c)]
    # the signal keys are 0073's menu
    menu = (ROOT / "migrations" / "0073_rule_builder_store.sql").read_text()
    menu = menu.split("function kaibot.rule_signals()")[1].split("$$;")[0]
    assert re.findall(r"'key', '(\w+)'", menu) == list(SIGNALS)


def test_the_field_checks_are_kb_rule_saves():
    """Every raise of kb_rule_save's field checks is in kaibot.rule_preview_fields with the same words, except the
    50-rule cap (nothing is stored)."""
    m73 = (ROOT / "migrations" / "0073_rule_builder_store.sql").read_text()
    save = m73.split("create or replace function public.kb_rule_save(")[1].split("\nend $$;")[0]
    fields = M86.read_text().split("create or replace function kaibot.rule_preview_fields(")[1].split("\nend $$;")[0]
    raises = {re.sub(r"\s+", " ", x) for x in re.findall(r"raise exception ('(?:[^']|'')*')", save)}
    mine = {re.sub(r"\s+", " ", x) for x in re.findall(r"raise exception ('(?:[^']|'')*')", fields)}
    assert raises - mine == {"'not authorised'", "'rule: you can keep at most 50 rules'",
                              "'no such rule'"}
    assert mine <= raises


def test_the_migration_record_lists_0086():
    doc = (ROOT / "docs" / "ops" / "migrations_pending.md").read_text()
    assert re.search(r"^- 0086: \*\*(pending|applied [^*]*2026[^*]*)\*\*", doc, re.M)
    assert "migrations/0086_rule_preview.sql" in doc


# ---------------------------------------------------------------- the database


def psql(sql: str, uid: str | None = None, check: bool = True):
    r = subprocess.run(["psql", *shlex.split(PG), "-tA", "-q", "-v", "ON_ERROR_STOP=1"],
                       input=f"set test.uid = '{uid or ''}';\n{sql}", capture_output=True, text=True)
    if check and r.returncode:
        raise AssertionError(r.stderr)
    return r


def lit(v: object) -> str:
    return "'" + json.dumps(v).replace("'", "''") + "'::jsonb"


def call(sql: str, uid: str | None):
    out = psql(f"select {sql};", uid).stdout.strip().splitlines()
    return json.loads(out[-1]) if out and out[-1] else None


def error(sql: str, uid: str | None) -> str:
    r = psql(f"select {sql};", uid, check=False)
    assert r.returncode, "expected an error"
    return r.stderr


def row(sym: str, pos: int, places: dict, in_index: bool = True, list_ok: bool = True, name: str | None = None):
    return {"symbol": sym, "name": name, "pos": pos, "in_index": in_index, "list_ok": list_ok,
            **{f"o_{k}": places.get(k) for k in SIGNALS}}


# eight stocks; mom_12_1 places 1..8 in alphabetical order, calm the reverse; ZZ is only on a list
ROWS = [row(s, i, {"mom_12_1": i + 1, "calm": 8 - i}, name=f"{s} Inc") for i, s in enumerate("ABCDEFGH")] + \
       [row("ZZ", 8, {"mom_12_1": 9}, in_index=False), row("YY", 9, {}, in_index=False, list_ok=True)]


def today() -> str:
    return psql("select (now() at time zone 'America/New_York')::date;").stdout.strip()


@pytest.fixture
def db():
    psql(f"""
      set session_replication_role = replica;
      delete from kaibot.rule_preview_use; delete from kaibot.rule_signal_snapshot;
      delete from kaibot.rule_signal_snapshot_run; delete from kaibot.rule_test_request; delete from kaibot.user_rule;
      delete from kaibot.ticker_list;
      set session_replication_role = origin;
      insert into auth.users (id) values ('{OWNER}'), ('{HELPER}'), ('{OTHER}') on conflict do nothing;
      insert into kaibot.owner (user_id) values ('{OWNER}') on conflict do nothing;
      insert into kaibot.helper (user_id, name) values ('{HELPER}', 'mac helpers') on conflict do nothing;""")
    lid = psql(f"insert into kaibot.ticker_list (owner, name, symbols) values ('{OWNER}', 'mine', "
               "array['B','D','ZZ','YY','QQ']) returning id;").stdout.strip().splitlines()[-1]
    return int(lid)


def publish(rows=ROWS, on: bool = True, day: str | None = None):
    return call(f"public.kb_helper_rule_preview_publish('{day or today()}', {lit({'market_on': on})}, {lit(rows)})",
                HELPER)


def counts() -> str:
    return psql("select (select count(*) from kaibot.user_rule), (select count(*) from kaibot.rule_test_request), "
                "(select count(*) from kaibot.trial_registry);").stdout.strip()


@needs_pg
def test_only_the_owner_previews_and_only_the_helper_publishes(db):
    for uid in (HELPER, OTHER, None):
        assert "not authorised" in error(f"public.kb_rule_preview({lit(RULE)})", uid)
    for uid in (OWNER, OTHER, None):
        assert "not authorised" in error("public.kb_helper_rule_preview_symbols()", uid)
        assert "not authorised" in error("public.kb_helper_rule_preview_publish(current_date, '{}', '[]')", uid)
    out = psql("""select has_function_privilege('anon', 'public.kb_rule_preview(jsonb)', 'execute'),
                         has_function_privilege('authenticated', 'public.kb_rule_preview(jsonb)', 'execute'),
                         has_function_privilege('service_role',
                           'public.kb_helper_rule_preview_publish(date, jsonb, jsonb)', 'execute'),
                         has_table_privilege('authenticated', 'kaibot.rule_signal_snapshot', 'select');""").stdout
    assert out.strip() == "f|t|f|f"


@needs_pg
def test_before_any_snapshot_it_says_so(db):
    a = call(f"public.kb_rule_preview({lit(RULE)})", OWNER)
    assert a["as_of"] is None and a["picks"] == [] and a["universe_size"] == 0 and "No ranking yet" in a["note"]


@needs_pg
def test_the_picks_are_stocks_and_ranks_only(db):
    assert publish()["published"] is True
    before = counts()
    a = call(f"public.kb_rule_preview({lit(RULE)})", OWNER)
    assert set(a) == {"as_of", "picks", "universe_size", "note", "market_filter"}
    assert a["as_of"] == today() and a["universe_size"] == 8
    assert a["picks"] == [{"symbol": s, "name": f"{s} Inc", "rank": i + 1} for i, s in enumerate("ABCDE")]
    assert a["market_filter"] == {"chosen": True, "today": "buying"}
    assert "no returns and no test spent" in a["note"]
    assert not re.search(r"\d+(\.\d+)?\s*%", a["note"])
    assert counts() == before  # no rule, no test request, no trial
    budget = call("public.kb_rule_budget()", OWNER)
    assert budget["used"] == 0


@needs_pg
def test_two_signals_and_a_list(db):
    publish()
    two = {**RULE, "signals": ["mom_12_1", "calm"]}
    a = call(f"public.kb_rule_preview({lit(two)})", OWNER)
    # reverse orders: every stock scores the same mean, so the column order decides
    assert [p["symbol"] for p in a["picks"]] == list("ABCDE")
    lst = {**RULE, "universe": {"kind": "list", "list_id": db}, "filter": "none"}
    b = call(f"public.kb_rule_preview({lit(lst)})", OWNER)
    assert [p["symbol"] for p in b["picks"]] == ["B", "D", "ZZ"] and b["universe_size"] == 3
    assert "Not ranked: QQ, YY" in b["note"] and b["market_filter"] == {"chosen": False, "today": None}


@needs_pg
def test_the_market_filter_staying_out_is_said(db):
    publish(on=False)
    a = call(f"public.kb_rule_preview({lit(RULE)})", OWNER)
    assert a["market_filter"]["today"] == "staying_out" and "buy nothing new" in a["note"]


@needs_pg
@pytest.mark.parametrize("bad", [
    {**RULE, "size": 10},
    {**RULE, "holds": {"top": 4, "keep_until_rank": 10}},
    {**RULE, "holds": {"top": 10, "keep_until_rank": 5}},
    {**RULE, "signals": ["mom_12_1", "mom_12_1"]},
    {**RULE, "signals": ["magic"]},
    {**RULE, "universe": {"kind": "list", "list_id": 999999}},
    {**RULE, "cadence": {"every": "week"}},
    {**RULE, "filter": "vix"},
    {**RULE, "colour": "red"},
    {**RULE, "universe": {"kind": "sp500", "stop_loss": 1}},
])
def test_a_wrong_field_is_refused_exactly_as_kb_rule_save_refuses_it(db, bad):
    publish()
    mine = error(f"public.kb_rule_preview({lit(bad)})", OWNER)
    theirs = error(f"public.kb_rule_save({lit(bad)}, null)", OWNER)
    first = [ln for ln in mine.splitlines() if ln.startswith("ERROR")]
    assert first and first == [ln for ln in theirs.splitlines() if ln.startswith("ERROR")]
    assert psql("select count(*) from kaibot.rule_preview_use;").stdout.strip() == "0"  # a refused call is not counted


@needs_pg
def test_a_draft_without_a_name_can_be_previewed(db):
    publish()
    a = call(f"public.kb_rule_preview({lit({k: v for k, v in RULE.items() if k != 'name'})})", OWNER)
    assert len(a["picks"]) == 5


@needs_pg
def test_sixty_a_day_then_kb429(db):
    publish()
    psql(f"insert into kaibot.rule_preview_use (owner, day, n) values ('{OWNER}', '{today()}', 59);")
    call(f"public.kb_rule_preview({lit(RULE)})", OWNER)
    e = error(f"public.kb_rule_preview({lit(RULE)})", OWNER)
    assert "KB429" in psql(f"\\set VERBOSITY verbose\nselect public.kb_rule_preview({lit(RULE)});", OWNER,
                           check=False).stderr
    assert "60 previews of today" in e
    assert psql("select n from kaibot.rule_preview_use;").stdout.strip() == "60"


@needs_pg
def test_publish_takes_places_only_and_once(db):
    assert "not a field of the snapshot" in error(
        f"public.kb_helper_rule_preview_publish(current_date, {lit({'market_on': True})}, "
        f"{lit([{**ROWS[0], 'mom_12_1_value': 0.31}])})", HELPER)
    assert "place or null" in error(
        f"public.kb_helper_rule_preview_publish(current_date, {lit({'market_on': True})}, "
        f"{lit([{**ROWS[0], 'o_calm': 0.5}])})", HELPER)
    assert "p_meta: unknown key" in error(
        f"public.kb_helper_rule_preview_publish(current_date, {lit({'market_on': True, 'spy_close': 600})}, "
        f"{lit(ROWS)})", HELPER)
    assert "not in the future" in error(
        f"public.kb_helper_rule_preview_publish(current_date + 3, {lit({'market_on': True})}, {lit(ROWS)})", HELPER)
    assert publish()["published"] is True
    again = publish(rows=ROWS[:2])
    assert again == {"as_of": today(), "published": False, "already": True}
    assert psql("select count(*) from kaibot.rule_signal_snapshot;").stdout.strip() == str(len(ROWS))
    assert call("public.kb_helper_rule_preview_symbols()", HELPER) == ["B", "D", "QQ", "YY", "ZZ"]
