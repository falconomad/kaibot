"""Migration 0070 (#1349, from the Results design #1321): kb_results (the pot per week and per stock) and the levels'
book limits as data (kaibot.book_level_limits, kb_level_limits).

The file checks run everywhere (the limits are compared with what the live engine builds from config/profiles.yaml);
the SQL checks need the scratch Postgres of tests/pg_scratch.py (KAIBOT_TEST_PG; CI and KAIBOT_TEST_PG_AUTO=1 build
one; skipped otherwise)."""

# ruff: noqa: E501  (the SQL lines and the expected rows read best whole)
from __future__ import annotations

import json
import math
import re
from pathlib import Path

import pytest
from test_tape_multiday_fills_sql import OWNER, PG, _ev, owner, psql  # noqa: F401  (owner: the autouse seed)

ROOT = Path(__file__).resolve().parents[1]
M70 = ROOT / "migrations" / "0070_results_and_level_limits.sql"
FNS = ["public.kb_level_limits(bigint)", "public.kb_results(bigint, date, date)"]
needs_pg = pytest.mark.skipif(not PG, reason="set KAIBOT_TEST_PG to a scratch Postgres with migration 0070 applied")


def _code(path: Path) -> str:
    return "\n".join(ln for ln in path.read_text().splitlines() if not ln.lstrip().startswith("--")).lower()


def _limits_in_file() -> list[dict]:
    s = M70.read_text()
    i = s.index("select '[", s.index("function kaibot.book_level_limits()"))
    return json.loads(s[i + len("select '"):s.index("]'::jsonb", i) + 1])


# ---------------------------------------------------------------- the file


def test_0070_is_additive_owner_only_and_stable():
    s = _code(M70)
    assert not re.search(r"\b(drop|truncate|alter|delete from|insert into|update|create table|create temp)\b", s)
    assert re.findall(r"create or replace function (\w+\.\w+)\(", s) == [
        "kaibot.book_level_limits", "public.kb_level_limits", "public.kb_results"]
    assert s.count("language plpgsql stable security definer set search_path = '' as $$") == 2
    assert s.count("if not kaibot.is_owner() then raise exception 'not authorised'") == 2
    assert "revoke all on function kaibot.book_level_limits() from public, anon, authenticated;" in s
    assert f"revoke all on function {', '.join(FNS)} from public, anon;" in s
    assert f"grant execute on function {', '.join(FNS)} to authenticated;" in s
    assert " to anon" not in s


def test_the_levels_limits_are_what_the_live_engine_enforces():
    """The copy in 0070 equals the live builder's limits per level (engine/live_daily.rules_for at each level's
    policy: profiles.yaml multi_day.levels tightened by the rule's exposure cap and retirement line)."""
    from kaibot.engine.live_daily import rules_for
    from kaibot.risk.profiles import load_multi_day_rules, load_profiles

    pol, rule = load_profiles(), load_multi_day_rules()["trend_momentum"]
    rows = _limits_in_file()
    assert [r["level"] for r in rows] == ["conservative", "balanced", "aggressive"]
    labels = {"conservative": "Steady", "balanced": "Balanced", "aggressive": "Hunter"}
    for r in rows:
        b = rules_for(["trend_momentum"], pol[r["level"]], r["level"])[0].builder
        lim = b.limits
        assert r == {"level": r["level"], "label": labels[r["level"]], "rule": "trend_momentum",
                     "max_exposure_pct": min(lim.max_gross_pct, lim.max_overnight_pct), "max_name_pct": lim.max_name_pct,
                     "max_sector_pct": lim.max_sector_pct, "max_names": lim.max_names, "min_cash_pct": lim.min_cash_pct,
                     "cash_reserve_pct": round(b.cash_reserve * 100, 6), "retire_drawdown_pct": lim.run_drawdown_end_pct}
        assert r["max_exposure_pct"] == rule.max_exposure_pct[r["level"]]
        assert r["retire_drawdown_pct"] == min(rule.retire_drawdown_pct[r["level"]], lim.run_drawdown_end_pct)


# ---------------------------------------------------------------- on a scratch Postgres

SESSIONS = ["2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-07", "2026-12-08"]
SPY = [0.01, -0.005, 0.002, 0.0, 0.003, -0.01, 0.004]
AAA = [100, 102, 104, 95, 105, 106, 110]            # 10 shares from Mon 30 Nov; 5 sold at 108 on Tue 8 Dec (a resize)
BBB = [50, 51, 52, 53, 54]                           # 20 shares from Mon 30 Nov; all sold at 55 on Mon 7 Dec
AAA_QTY = [10, 10, 10, 10, 10, 10, 5]
AAA_DIV = [0, 0, 0, 5, 5, 5, 5]                      # a $5 dividend on Thu 3 Dec
CASH = [8000, 8000, 8000, 8005, 8005, 9105, 9645]


def _ledger():
    days, pos = [], []
    for i, s in enumerate(SESSIONS):
        inv = AAA_QTY[i] * AAA[i] + (20 * BBB[i] if i < len(BBB) else 0)
        eq = CASH[i] + inv
        days.append((s, eq, inv))
        pos.append((s, "AAA", AAA_QTY[i], 100, AAA[i], AAA_DIV[i]))
        if i < len(BBB):
            pos.append((s, "BBB", 20, 50, BBB[i], 0))
    return days, pos


def _fills():
    fill = lambda sym, side, q, px, s, purpose: {"strategy": "trend_momentum", "symbol": sym, "side": side, "qty": q,  # noqa: E731
                                                  "px": px, "coid": f"kb1-trend_momentum-{sym}-{s.replace('-', '')}-{purpose}-1"}
    decision = {"strategy": "trend_momentum", "fill_session": "2026-12-07", "decides": True, "sell": {"BBB": "below_average"}}
    return [_ev("2026-11-30 20:55:00+00", fill("AAA", "buy", 10, 100.0, "2026-11-30", "buy")),
            _ev("2026-11-30 20:55:30+00", fill("BBB", "buy", 20, 50.0, "2026-11-30", "buy")),
            _ev("2026-12-07 20:51:00+00", fill("BBB", "sell", 12, 55.0, "2026-12-07", "sell")),
            _ev("2026-12-07 20:51:02+00", fill("BBB", "sell", 8, 55.0, "2026-12-07", "sell")),  # one order, two fills
            _ev("2026-12-08 20:52:00+00", fill("AAA", "sell", 5, 108.0, "2026-12-08", "resize")),
            _ev("2026-12-04 22:00:00+00", decision, typ="multi_day_decision")]


def call(sql_calls: list[str], level: str = "aggressive", extra: str = "") -> list:
    days, pos = _ledger()
    d = ",".join(f"(:r1, '{s}', 0, {eq}, {eq}, {CASH[i]}, {inv}, 0, 0, 0, 0, {inv / eq}, {inv / eq}, 0, '{s}T21:00:00Z')"
                 for i, (s, eq, inv) in enumerate(days))
    r = ",".join(f"(:r1, '{s}', 0, 0, {SPY[i]})" for i, s in enumerate(SESSIONS))
    p = ",".join(f"(:r1, '{s}', 'trend_momentum', '{sym}', {q}, {c}, {m}, true, '2026-11-30', {dv}, null, 'none_by_design')"
                 for s, sym, q, c, m, dv in pos)
    sel = "\n".join(f"select coalesce({c}, 'null'::jsonb)::text;" for c in sql_calls)
    out = psql(f"""begin;
      insert into kaibot.run (amount_usd, status, level) values (10000, 'running', '{level}') returning id as r1 \\gset
      insert into kaibot.ledger_day (run_id, session, start_equity, close_equity, close_equity_venue, cash, invested,
        realized_venue, pnl_venue, pnl_shadow, dividends, gross, overnight, positions, ts) values {d};
      insert into kaibot.daily_result (run_id, session, pnl_venue, pnl_shadow, spy_ret) values {r};
      insert into kaibot.ledger_position (run_id, session, strategy, symbol, qty, avg_cost, mark, priced, opened_session,
        dividends, stop_px, stop_state) values {p};
      insert into kaibot.event (ts, run_id, type, payload, hash) values {",".join(_fills())};
      {extra}
      set local test.uid = '{OWNER}'; set local role authenticated;
      {sel}
      rollback;""").splitlines()
    return [json.loads(x) for x in out[-len(sql_calls):]]


def _expected_week(idx: list[int]):
    """SPY compounded, and SPY held at the pot's invested share of the close before (lib/book.mtmCurve)."""
    days, _ = _ledger()
    gross = [0.0] + [inv / eq for _, eq, inv in days]
    spy = math.prod(1 + SPY[i] for i in idx) - 1
    same = math.prod(1 + gross[i] * SPY[i] for i in idx) - 1
    return spy, same


@needs_pg
def test_weeks_newest_first_with_spy_the_same_amount_in_spy_and_the_orders():
    [res] = call(["public.kb_results(:r1)"])
    assert (res["from"], res["to"], res["sessions"], res["so_far"], res["level"]) == ("2026-11-30", "2026-12-08", 7, True, "aggressive")
    assert res["limits"]["retire_drawdown_pct"] == 27 and res["limits"]["max_exposure_pct"] == 100
    new, old = res["weeks"]
    assert (old["week_of"], old["from"], old["to"], old["sessions"], old["so_far"]) == ("2026-11-30", "2026-11-30", "2026-12-04", 5, False)
    assert (new["week_of"], new["from"], new["to"], new["sessions"], new["so_far"]) == ("2026-12-07", "2026-12-07", "2026-12-08", 2, True)
    assert (old["start_equity"], old["end_equity"], old["pot_usd"]) == (10000, 10135, 135)
    assert (new["start_equity"], new["end_equity"], new["pot_usd"]) == (10135, 10195, 60)
    for w, idx in ((old, [0, 1, 2, 3, 4]), (new, [5, 6])):
        spy, same = _expected_week(idx)
        assert w["spy_ret"] == pytest.approx(spy, abs=1e-6) and w["same_spy_ret"] == pytest.approx(same, abs=1e-6)
    # Thu 3 Dec: 10015 against the peak 10080
    assert old["max_below_peak_pct"] == pytest.approx(65 / 10080 * 100, abs=0.01) and new["max_below_peak_pct"] == 0
    assert (old["bought"], old["sold"], [b["symbol"] for b in old["buys"]], old["sales"]) == (2, 0, ["AAA", "BBB"], [])
    assert (new["bought"], new["sold"]) == (0, 2)  # two orders: BBB's two fills are one order
    bbb, aaa = new["sales"]
    assert {k: bbb[k] for k in ("symbol", "session", "qty", "avg_px", "avg_cost", "pnl_usd", "closed", "reason")} == \
        {"symbol": "BBB", "session": "2026-12-07", "qty": 20, "avg_px": 55, "avg_cost": 50, "pnl_usd": 100, "closed": True, "reason": "below_average"}
    assert (aaa["symbol"], aaa["qty"], aaa["pnl_usd"], aaa["closed"], aaa["reason"]) == ("AAA", 5, 40, False, None)


@needs_pg
def test_week_sums_equal_the_range_and_stocks_add_up_to_the_pot_change():
    [res] = call(["public.kb_results(:r1)"])
    t = res["total"]
    assert (t["start_equity"], t["end_equity"], t["pot_usd"], t["other_usd"]) == (10000, 10195, 195, 0)
    assert sum(w["pot_usd"] for w in res["weeks"]) == t["pot_usd"]
    assert (t["sold"], t["bought"]) == (sum(w["sold"] for w in res["weeks"]), sum(w["bought"] for w in res["weeks"]))
    assert math.prod(1 + w["spy_ret"] for w in res["weeks"]) - 1 == pytest.approx(t["spy_ret"], abs=1e-5)
    assert math.prod(1 + w["same_spy_ret"] for w in res["weeks"]) - 1 == pytest.approx(t["same_spy_ret"], abs=1e-5)
    s = {x["symbol"]: x for x in res["stocks"]}
    assert [x["symbol"] for x in res["stocks"]] == ["BBB", "AAA"]  # best first
    assert (s["AAA"]["state"], s["AAA"]["contribution_usd"], s["AAA"]["dividends"], s["AAA"]["qty"]) == ("open", 95, 5, 5)
    assert (s["BBB"]["state"], s["BBB"]["contribution_usd"], s["BBB"]["contribution_pct"]) == ("sold", 100, 10)
    assert s["AAA"]["open_gain_usd"] == 5 * 10 + 5 and s["AAA"]["realized_usd"] == 40
    assert sum(x["contribution_usd"] for x in res["stocks"]) == t["pot_usd"]


@needs_pg
def test_a_range_starts_from_the_close_before_it():
    [res] = call(["public.kb_results(:r1, '2026-12-05', '2026-12-31')"])
    assert (res["from"], res["to"], res["sessions"], len(res["weeks"])) == ("2026-12-07", "2026-12-08", 2, 1)
    assert (res["total"]["start_equity"], res["total"]["pot_usd"], res["total"]["other_usd"]) == (10135, 60, 0)
    s = {x["symbol"]: x for x in res["stocks"]}
    assert (s["AAA"]["start_value"], s["AAA"]["contribution_usd"], s["AAA"]["dividends"]) == (1050, 40, 0)
    assert (s["BBB"]["start_value"], s["BBB"]["contribution_usd"], s["BBB"]["bought_usd"]) == (1080, 20, 0)


@needs_pg
def test_a_range_without_a_closed_session_and_an_unknown_run():
    empty, unknown = call(["public.kb_results(:r1, '2027-01-04')", "public.kb_results(-1)"])
    assert (empty["sessions"], empty["weeks"], empty["stocks"], empty["total"]) == (0, [], [], None)
    assert empty["limits"]["level"] == "aggressive"
    assert unknown is None


@needs_pg
def test_level_limits_with_the_run_and_a_change_sent_for_later():
    seg = "insert into kaibot.segment (run_id, level, from_session, policy_hash) values (:r1, 'balanced', '2099-01-05', 'h');"
    plain, run = call(["public.kb_level_limits()", "public.kb_level_limits(:r1)"], extra=seg)
    assert plain["levels"] == _limits_in_file() and plain["run"] is None
    assert (run["run"]["level"], run["run"]["limits"]["max_name_pct"]) == ("aggressive", 20)
    assert (run["run"]["next"]["level"], run["run"]["next"]["from_session"], run["run"]["next"]["limits"]["retire_drawdown_pct"]) == \
        ("balanced", "2099-01-05", 21)


@needs_pg
def test_owner_only():
    for fn in ("public.kb_results(1)", "public.kb_level_limits()"):
        with pytest.raises(AssertionError, match="not authorised"):
            psql(f"set role authenticated; select {fn};", uid="00000000-0000-0000-0000-000000000002")
    with pytest.raises(AssertionError, match="permission denied"):
        psql("set role authenticated; select kaibot.book_level_limits();", uid=OWNER)
