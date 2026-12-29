"""Migration 0071 (#1353, from the Rule page design #1338): kb_rule_card, the Rule page's read-only fields.

The file checks run everywhere: the verdict and its date equal strategies/registry.EVIDENCE, the review date equals
config/profiles.yaml, the numbers in the five lines equal the rule's code. The SQL checks need the scratch Postgres of
tests/pg_scratch.py (KAIBOT_TEST_PG; CI and KAIBOT_TEST_PG_AUTO=1 build one; skipped otherwise)."""

# ruff: noqa: E501
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from test_tape_multiday_fills_sql import OWNER, PG, owner, psql  # noqa: F401  (owner: the autouse seed)

ROOT = Path(__file__).resolve().parents[1]
M71 = ROOT / "migrations" / "0071_rule_card.sql"
FN = "public.kb_rule_card(bigint)"
needs_pg = pytest.mark.skipif(not PG, reason="set KAIBOT_TEST_PG to a scratch Postgres with migration 0071 applied")


def _code() -> str:
    return "\n".join(ln for ln in M71.read_text().splitlines() if not ln.lstrip().startswith("--")).lower()


def test_0071_is_additive_and_owner_only():
    s = _code()
    assert not re.search(r"\b(drop|truncate|alter|delete from|insert into|update|create table)\b", s)
    assert re.findall(r"create or replace function (\w+\.\w+)\(", s) == ["public.kb_rule_card"]
    assert "language plpgsql stable security definer set search_path = '' as $$" in s
    assert "if not kaibot.is_owner() then raise exception 'not authorised'" in s
    assert f"revoke all on function {FN} from public, anon;" in s and f"grant execute on function {FN} to authenticated;" in s
    assert " to anon" not in s


def test_the_verdict_review_date_and_the_lines_numbers_are_the_codes():
    from kaibot.engine import daily
    from kaibot.risk.profiles import load_multi_day_rules
    from kaibot.strategies import momentum, registry

    s = M71.read_text()
    ev = registry.EVIDENCE["trend_momentum"]
    assert ev.status == registry.FAILED_GATE_B and not ev.real_money and ev.experiment
    assert f"'decided', '{ev.decided}'::date" in s and "'passed', false" in s
    assert f"'ends_on', '{load_multi_day_rules()['trend_momentum'].experiment_ends_on}'::date" in s
    rule = registry.get("trend_momentum")
    assert (rule.reg_window, rule.max_names, rule.exit_top, rule.enter_top) == (90, 30, 0.2, 0.2)
    assert (momentum.SMA_STOCK, momentum.SMA_MARKET, momentum.MOVE_WINDOW, momentum.MOVE_MAX) == (100, 200, 90, 0.15)
    assert (daily.MIN_PRICE, daily.MIN_ADV) == (5.0, 50e6)
    for words in ("at least $5", "$50 million a day", "last 90 trading days", "up to 30 stocks", "top fifth",
                  "100-day average", "more than 15% in one day within the last 90 trading days", "200-day average",
                  "from 15:50 to 15:57 ET"):
        assert words in s, words


@needs_pg
def test_rule_card_without_a_registry_copy_and_with_one():
    # another file's rows may stand in the shared scratch database; the delete is undone with the rest
    out = psql(f"""begin;
      set local session_replication_role = replica; delete from kaibot.trial_registry; set local session_replication_role = origin;
      insert into kaibot.run (amount_usd, status, level) values (10000, 'running', 'balanced') returning id as r1 \\gset
      set local test.uid = '{OWNER}'; set local role authenticated;
      select public.kb_rule_card(:r1)::text;
      reset role;
      insert into kaibot.trial_registry (trial_id, strategy, n_trials, "row") values
        ('a', 'trend_momentum', 6, '{{}}'), ('b', 'trend_momentum~reg60', 1, '{{}}'), ('c', 'dip_reversal', 12, '{{}}');
      set local role authenticated;
      select public.kb_rule_card()::text;
      rollback;""").splitlines()
    before, after = json.loads(out[-2]), json.loads(out[-1])
    assert [ln["label"] for ln in before["lines"]] == ["Picks from", "Looks for", "Holds", "Decides", "Stays out when"]
    assert (before["test"]["passed"], before["test"]["decided"], before["experiment"]["ends_on"]) == (False, "2026-11-13", "2027-01-31")
    assert before["ideas_tested"]["count"] is None and "0068" in before["ideas_tested"]["reason"]
    assert (before["run"]["level"], before["run"]["limits"]["retire_drawdown_pct"]) == ("balanced", 21)
    assert [lv["level"] for lv in before["level_change"]["levels"]] == ["conservative", "balanced", "aggressive"]
    assert (after["ideas_tested"]["count"], after["ideas_tested"]["configurations"], after["run"]) == (2, 19, None)


@needs_pg
def test_owner_only():
    with pytest.raises(AssertionError, match="not authorised"):
        psql("set role authenticated; select public.kb_rule_card();", uid="00000000-0000-0000-0000-000000000002")
