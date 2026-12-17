"""Audit 6 area A, the P3 checklist (#1587: A6-8 .. A6-13) and A6-5's Edge Function half (#1515).

A6-7 (the daily note's facts-only check) is in tests/test_daily_note.py. The file checks run everywhere; the SQL
checks need the scratch Postgres of tests/pg_scratch.py (KAIBOT_TEST_PG; CI and KAIBOT_TEST_PG_AUTO=1 build one)."""

# ruff: noqa: E501  (the SQL reads best whole)
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
import yaml

from kaibot.agents.gateway import MIN_TTL_S, TTL_MARGIN_S, LLMConfig, Price

ROOT = Path(__file__).resolve().parents[1]
MIG = ROOT / "migrations"
RULE_DRAFT = ROOT / "supabase" / "functions" / "rule-draft" / "index.ts"
NOTIFY = ROOT / "supabase" / "functions" / "notify-send" / "index.ts"
SUMMARY = ROOT / "apps" / "web" / "api" / "summary.ts"
LLM = yaml.safe_load((ROOT / "config" / "llm.yaml").read_text())


def _last_def(name: str) -> str:
    """The body of the newest migration's definition of `name`."""
    files = [p for p in sorted(MIG.glob("[0-9][0-9][0-9][0-9]_*.sql")) if f"create or replace function {name}(" in p.read_text()]
    assert files, name
    text = files[-1].read_text()
    i = text.rindex(f"create or replace function {name}(")
    return text[i:text.index("$$;", i)]


# ---------------------------------------------------------------- A6-13: one model id and price everywhere


def test_a6_13_the_cheap_model_and_its_price_agree_in_every_file():
    model = LLM["models"]["triage"]
    price = LLM["prices"][model]
    assert LLM["models"]["note"] == model
    ts_model = re.compile(r'export const MODEL = "([^"]+)"')
    assert ts_model.search(RULE_DRAFT.read_text()).group(1) == model
    s = SUMMARY.read_text()
    assert ts_model.search(s).group(1) == model
    m = re.search(r"export const PRICE = \{ input: ([\d.]+), output: ([\d.]+) \}", s)
    assert (float(m.group(1)), float(m.group(2))) == (price["input"], price["output"])
    sql = _last_def("kaibot.rule_draft_price")
    m = re.search(r"\('([^']+)', ([\d.]+)::numeric, ([\d.]+)::numeric\)", sql)
    assert m.group(1) == model and (float(m.group(2)), float(m.group(3))) == (price["input"], price["output"])


def test_a6_13_no_stale_budget_numbers_in_sources_yaml():
    text = (ROOT / "config" / "sources.yaml").read_text()
    assert "monthly_hard_stop_usd" not in text and "monthly_alert_usd: 150" not in text


def _cfg(ttl=300, prices=None, limits=None) -> LLMConfig:
    return LLMConfig(1.0, 20.0, 25.0, ttl, {"triage": "m"},
                     prices if prices is not None else {"m": Price(0.1, 0.5, 0.01, 0.125)},
                     limits if limits is not None else {"preopen": {"timeout_s": 90}, "note": {"timeout_s": 20}})


@pytest.mark.parametrize("ttl", [1, 0, -5, 60, float("nan")])
def test_a6_13_the_reservation_ttl_is_never_shorter_than_the_longest_call(ttl):
    c = _cfg(ttl)
    assert c.reservation_ttl_s >= 90 + TTL_MARGIN_S and c.reservation_ttl_s >= MIN_TTL_S
    assert _cfg(900).reservation_ttl_s == 900  # longer is tighter: kept
    assert LLMConfig.load().reservation_ttl_s == LLM["budget"]["reservation_ttl_s"]  # today's config is unchanged


@pytest.mark.parametrize("bad", [Price(0, 0.5, 0, 0), Price(0.1, 0, 0, 0), Price(-1, 0.5, 0, 0),
                                 Price(float("nan"), 0.5, 0, 0), Price(0.1, 0.5, -0.01, 0)])
def test_a6_13_a_zero_or_broken_price_is_no_price_and_the_call_is_refused(bad):
    from fakes import FakeLLM, FakeStore

    from kaibot.agents.gateway import Gateway

    c = _cfg(prices={"m": bad})
    assert "m" not in c.prices
    llm = FakeLLM({"t": {"ok": True}})
    report: dict = {}
    r = Gateway(FakeStore(), llm, c).call("triage", "m", "sys", "user",
                                          {"name": "t", "description": "d", "input_schema": {"type": "object"}},
                                          100, 5, report=report)
    assert r is None and report["reason"] == "no_price" and llm.calls == []
    assert set(LLMConfig.load().prices) == set(LLM["prices"])  # the real prices all pass


# ---------------------------------------------------------------- A6-5, A6-11: the Edge Function rule-draft


def test_a6_5_rule_draft_settles_a_call_without_usage_at_its_worst_case():
    s = RULE_DRAFT.read_text()
    assert "if (sent && !usageRead) [tin, tout] = worstTokens(probeChars + text.length);" in s
    # worstTokens mirrors 0085's reservation: input at 3 characters a token, all output, plus 10%
    m = re.search(r"return \[Math.ceil\(Math.ceil\(promptChars / 3\) \* 1.1\), Math.ceil\(MAX_TOKENS \* 1.1\)\];", s)
    assert m, "worstTokens changed: keep it equal to kb_rule_draft_reserve's worst case"


def test_a6_11_rule_draft_measures_the_prompt_first_and_keeps_the_api_reason():
    s = RULE_DRAFT.read_text()
    assert s.index('"kb_rule_draft_menu"') < s.index('"kb_rule_draft_reserve"')
    assert "throw new Error(apiError(r.status, j))" in s and 'throw new Error(`HTTP ${r.status}`)' not in s
    assert "e.type, e.message" in s


def test_a6_5_summary_settles_a_failed_call_at_its_reservation():
    """apps/web/api/summary.ts already books a failed call that read no usage at `worst` (frontend owns api/)."""
    assert "const cost = answer.error && !answer.usage.input ? worst : costOf(" in SUMMARY.read_text()


# ---------------------------------------------------------------- A6-12: notify-send needs the database's secret


def test_a6_12_notify_send_refuses_a_caller_without_the_secret():
    s = NOTIFY.read_text()
    serve = s[s.index("Deno.serve("):]
    assert serve.index("callerAllowed(req") < serve.index("vapid()") and "status: 401" in serve
    assert '"x-kaibot-notify-secret"' in s and 'Deno.env.get("NOTIFY_SEND_SECRET")' in s
    body = _last_def("kaibot.notify_poke")
    assert "x-kaibot-notify-secret" in body and "kaibot_notify_send_secret" in body and "where true" in body


# ---------------------------------------------------------------- the SQL (scratch Postgres)

PG_TESTS = pytest.importorskip("test_rule_drafter_sql")
needs_pg = PG_TESTS.pytestmark


@pytest.fixture
def drafter():
    PG_TESTS.psql(PG_TESTS.SETUP, uid=None)
    yield PG_TESTS
    PG_TESTS.psql(PG_TESTS.RESET, uid=None)


@needs_pg
def test_a6_8_the_dashboard_state_ignores_a_refusal_at_a_callers_own_cap(drafter):
    t = drafter
    t.psql("""insert into kaibot.budget_day (day, spent_usd, state)
              values ((now() at time zone 'America/New_York')::date, 0.30, 'rules_only');""", None)
    b = t.call("public.kb_llm_budget()")
    assert b["state"] == "ok" and b["day_usd"] == 0.3
    t.psql("update kaibot.budget_day set spent_usd = 1.0 where day = (now() at time zone 'America/New_York')::date;", None)
    assert t.call("public.kb_llm_budget()")["state"] == "rules_only"  # the global cap still shows


@needs_pg
def test_a6_9_the_plan_says_what_the_drafter_may_suggest(drafter):
    t = drafter
    a = t.draft({"draft": t.DRAFT})
    note = t.one(f"select kaibot.rule_draft_note({a['logged_id']});")
    assert "The drafter may suggest how many stocks the rule holds; it never sets price, size of a position, stop or exit." in note
    assert "it cannot set price, size, stop or exit" not in note


@needs_pg
def test_a6_5_a_failed_call_without_usage_is_booked_at_its_reservation(drafter):
    t = drafter
    r = t.reserve()
    t.settle(r["draft_id"], None, 0, 0, "TimeoutError: no answer in 20 s")
    got = t.one(f"""select c.actual_usd = c.reserved_usd and c.actual_usd > 0 from kaibot.rule_draft d
                    join kaibot.llm_call c on c.id = d.llm_call_id where d.id = {r['draft_id']};""")
    assert got == "t"


@needs_pg
def test_a6_10_the_settled_cost_has_a_floor_whatever_the_caller_reports(drafter):
    t = drafter
    r = t.reserve()
    t.settle(r["draft_id"], {"draft": t.DRAFT}, 0, 0)
    cost = float(t.one(f"""select c.actual_usd from kaibot.rule_draft d join kaibot.llm_call c on c.id = d.llm_call_id
                           where d.id = {r['draft_id']};"""))
    text = "Buy the steadiest risers in the S&P 500 once a week"
    assert cost > 0 and cost == pytest.approx(-(-(2000 + len(text)) // 4) * 0.10 / 1e6, abs=1e-5)
    # real counts above the floor are booked as they are
    r2 = t.reserve()
    t.settle(r2["draft_id"], {"draft": t.DRAFT}, 1200, 150)
    assert float(t.one(f"""select c.actual_usd from kaibot.rule_draft d join kaibot.llm_call c on c.id = d.llm_call_id
                           where d.id = {r2['draft_id']};""")) == pytest.approx((1200 * 0.10 + 150 * 0.50) / 1e6, abs=1e-5)


@needs_pg
def test_a6_11_the_menu_and_lists_before_the_reservation(drafter):
    t = drafter
    m = t.call("public.kb_rule_draft_menu()")
    assert [x["name"] for x in m["lists"]] == ["Mine"] and m["menu"] == t.reserve()["menu"]
    assert "42501" in t.error("public.kb_rule_draft_menu()", t.OTHER)
    assert t.one("select has_function_privilege('anon', 'public.kb_rule_draft_menu()', 'execute');") == "f"
    assert t.one("select count(*) from kaibot.rule_draft;") == "1"  # the read itself counts no draft


@needs_pg
def test_a6_12_the_poke_sends_the_secret_only_when_vault_has_it(drafter):
    t = drafter
    rec = """create or replace function net.http_post(url text, body jsonb default '{}', params jsonb default '{}',
               headers jsonb default '{}', timeout_milliseconds int default 5000) returns bigint language sql as
               $f$ insert into net.calls (method, url, params, body) values ('POST', url, headers, body) returning id $f$;
             update kaibot.notify_config set sender_url = 'https://example.supabase.co/functions/v1/notify-send' where true;"""
    out = t.psql(f"""begin;
      {rec}
      select kaibot.notify_poke() is not null;
      select params->>'x-kaibot-notify-secret' is null from net.calls order by id desc limit 1;
      insert into vault.secrets (name, secret) values ('kaibot_notify_send_secret', 's3cret-value');
      select kaibot.notify_poke() is not null;
      select params->>'x-kaibot-notify-secret' from net.calls order by id desc limit 1;
      rollback;""", None).stdout.split()
    assert out[-4:] == ["t", "t", "t", "s3cret-value"]
    assert json.loads(t.one("select '{}'::jsonb;")) == {}
