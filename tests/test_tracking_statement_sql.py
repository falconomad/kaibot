"""Migrations 0078 and 0079: live against the replay (kb_tracking, #1363 / #1291) and the monthly statement with its
fills (kb_statement, #1290); the loader that turns a tracking report into kaibot.tracking_day rows.

The file checks and the loader tests run everywhere; the SQL checks need the scratch Postgres of tests/pg_scratch.py
(KAIBOT_TEST_PG; CI and KAIBOT_TEST_PG_AUTO=1 build one; skipped otherwise)."""

# ruff: noqa: E501
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from test_tape_multiday_fills_sql import OWNER, PG, _ev, owner, psql  # noqa: F401  (owner: the autouse seed)

from kaibot.evaluation import tracking, tracking_load

ROOT = Path(__file__).resolve().parents[1]
M78 = ROOT / "migrations" / "0078_tracking_and_statement.sql"
M79 = ROOT / "migrations" / "0079_tracking_report_2026_12_04.sql"
REPORT = ROOT / "tests" / "fixtures" / "tracking_report_2026_12_04.json"  # the report 0079 loaded; the runner writes newer ones
needs_pg = pytest.mark.skipif(not PG, reason="set KAIBOT_TEST_PG to a scratch Postgres with migrations 0078-0079 applied")

# kaibot.ledger_day of run 1283812969414991 to 4 Dec 2026 (read from Supabase on 14 Dec 2026): what 0079 was built from
LEDGER = [("2026-11-16", 95000, 95000), ("2026-11-17", 95000, 95000), ("2026-11-18", 95000, 94996.1),
          ("2026-11-19", 94996.1, 94809.71), ("2026-11-20", 94809.71, 94766.47), ("2026-11-23", 94766.47, 94821.32),
          ("2026-11-24", 94821.32, 95218.53), ("2026-11-25", 95218.53, 95160.3), ("2026-11-27", 95160.3, 95224.12),
          ("2026-11-30", 95224.12, 95191.91), ("2026-12-01", 95191.91, 95080.52), ("2026-12-03", 95080.52, 95693.7),
          ("2026-12-04", 95693.7, 95777.9)]
LEDGER_ROWS = [{"session": s, "start_equity": a, "close_equity": b} for s, a, b in LEDGER]


def _code(path: Path) -> str:
    return "\n".join(ln for ln in path.read_text().splitlines() if not ln.lstrip().startswith("--")).lower()


# ---------------------------------------------------------------- the files


def test_0078_is_additive_and_owner_only():
    s = _code(M78)
    assert not re.search(r"\b(drop|truncate|alter function|delete from|insert into)\b", s)
    assert re.findall(r"create table if not exists (\w+\.\w+)", s) == ["kaibot.tracking_day"]
    assert "alter table kaibot.tracking_day enable row level security;" in s
    assert "revoke all on kaibot.tracking_day from public, anon, authenticated;" in s
    assert re.findall(r"create or replace function (\w+\.\w+)\(", s) == ["kaibot.tracking_day_guard", "public.kb_tracking", "public.kb_statement"]
    for fn in ("public.kb_tracking(bigint, text)", "public.kb_statement(bigint, date)"):
        assert f"revoke all on function {fn} from public, anon;" in s and f"grant execute on function {fn} to authenticated;" in s
    assert s.count("language plpgsql stable security definer set search_path = '' as $$") == 2
    assert s.count("if not kaibot.is_owner() then raise exception 'not authorised'") == 2
    assert " to anon" not in s
    assert not any(re.match(r"^--\s*(NOT )?APPLIED\b", ln) for ln in M78.read_text().splitlines())


def test_0078_uses_the_stop_rule_of_tracking_py():
    s = _code(M78)
    assert f"c_tol constant double precision := {tracking.STOP_BP:g};" in s
    assert f"c_roll constant int := {tracking.ROLLING};" in s and f"c_breach constant int := {tracking.BREACH_SESSIONS};" in s


def test_0079_only_inserts_the_report_and_equals_the_loader():
    s = _code(M79)
    assert not re.search(r"\b(drop|truncate|alter|delete from|update|create)\b", s)
    assert s.count("insert into kaibot.tracking_day") == 1 and "on conflict (run_id, rule, computed_at, session) do nothing" in s
    rows = tracking_load.rows(json.loads(REPORT.read_text()), LEDGER_ROWS)
    lines = [ln.strip().rstrip(",") for ln in M79.read_text().splitlines() if ln.strip().startswith("(1283812969414991,")]
    want = ["(" + ", ".join(tracking_load._lit(r[c]) for c in tracking_load.COLS) + ")" for r in rows]
    assert lines == want and len(lines) == 13


# ---------------------------------------------------------------- the loader


def test_loader_reads_a_new_report_as_it_is():
    live = [0.01, -0.02, 0.005]
    rep = [0.009, -0.021, 0.004]
    rep_ = tracking.tracking(*(tracking.pd.Series(v, index=tracking.pd.to_datetime(["2026-12-07", "2026-12-08", "2026-12-09"]))
                               for v in (live, rep)))
    assert rep_["live_daily"] == live and rep_["replay_daily"] == rep
    report = {"rule": "trend_momentum", "run": {"id": 7}, "as_of": "2026-12-11",
              "segments": [{"first": "2026-12-07", "last": "2026-12-09", "universe": "all", "tracking": rep_}],
              "targets": [{"session": "2026-12-08", "same": True}]}
    rows = tracking_load.rows(report)
    assert [(r["session"], r["live_ret"], r["replay_ret"], r["targets_match"]) for r in rows] == [
        ("2026-12-07", 0.01, 0.009, None), ("2026-12-08", -0.02, -0.021, True), ("2026-12-09", 0.005, 0.004, None)]
    assert rows[0]["computed_at"] == "2026-12-11T00:00:00Z" and rows[0]["segment"] == 1
    sql = tracking_load.sql(rows, "x.json")
    assert sql.startswith("-- kaibot.tracking_day") and "begin;" in sql and sql.rstrip().endswith("commit;")
    assert sql.count("(7, 'trend_momentum', '2026-12-11T00:00:00Z'") == 3


def test_loader_names_gap_sessions_without_a_return():
    t = {"dates": ["2026-12-03"], "daily_bp": [10.0], "rolling_bp": [None], "live_daily": [0.002], "replay_daily": [0.001],
         "gap_sessions": ["2026-12-04"], "missing_in_replay": []}
    report = {"rule": "r", "run": {"id": 1}, "as_of": "2026-12-05",
              "segments": [{"first": "2026-12-01", "last": "2026-12-04", "tracking": t}]}
    gap = [r for r in tracking_load.rows(report) if r["session"] == "2026-12-04"][0]
    assert (gap["live_ret"], gap["replay_ret"], gap["diff_bp"]) == (None, None, None)


def test_an_older_report_needs_the_ledger_and_must_match_it():
    report = json.loads(REPORT.read_text())
    with pytest.raises(ValueError, match="--ledger"):
        tracking_load.rows(report)
    wrong = [dict(r, close_equity=r["close_equity"] + (50 if r["session"] == "2026-11-30" else 0)) for r in LEDGER_ROWS]
    with pytest.raises(ValueError, match="not the report's record"):
        tracking_load.rows(report, wrong)


def test_sql_literals_are_quoted():
    assert tracking_load._lit("it's") == "'it''s'" and tracking_load._lit(None) == "null"
    assert tracking_load._lit(float("nan")) == "null" and tracking_load._lit(True) == "true" and tracking_load._lit(3) == "3"


# ---------------------------------------------------------------- kb_tracking on a scratch Postgres


def _tracking(rows: list[tuple], calls: list[str], extra: str = "") -> list:
    vals = ",".join(f"(:r1, 'trend_momentum', '{at}', '{s}', {seg}, 'all', {lv}, {rp}, {d}, {rb}, null, null)"
                    for at, s, seg, lv, rp, d, rb in rows)
    sel = "\n".join(f"select coalesce({c}, 'null'::jsonb)::text;" for c in calls)
    ins = f"""insert into kaibot.tracking_day (run_id, rule, computed_at, session, segment, universe, live_ret, replay_ret,
        diff_bp, rolling_bp, targets_match, cause) values {vals};""" if rows else ""
    out = psql(f"""begin;
      insert into kaibot.run (amount_usd, status) values (10000, 'running') returning id as r1 \\gset
      {ins}
      {extra}
      set local test.uid = '{OWNER}'; set local role authenticated;
      {sel}
      rollback;""").splitlines()
    return [json.loads(x) for x in out[-len(calls):]]


def _days(n: int, start: int = 1) -> list[str]:
    import pandas as pd

    return [d.date().isoformat() for d in pd.bdate_range("2026-09-01", periods=n + start - 1)[start - 1:]]


@needs_pg
def test_no_report_is_no_data():
    [t] = _tracking([], ["public.kb_tracking(:r1)"])
    assert (t["verdict"], t["sessions"], t["computed_at"]) == ("no_data", [], None)


@needs_pg
def test_the_newest_report_and_its_verdict_not_judged():
    old = [("2026-12-01T00:00:00Z", s, 1, 0.01, 0.0, 100.0, "null") for s in _days(3)]
    new = [("2026-12-04T00:00:00Z", s, 1, 0.002, 0.001, 10.0, "null") for s in _days(5)]
    led = ",".join(f"(:r1, '{s}', 1, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0, '{s}T21:00:00Z')" for s in _days(7))
    [t] = _tracking(old + new, ["public.kb_tracking(:r1)"], extra=f"""insert into kaibot.ledger_day (run_id, session,
        start_equity, close_equity, close_equity_venue, cash, invested, realized_venue, pnl_venue, pnl_shadow, gross,
        overnight, positions, ts) values {led};""")
    assert t["computed_at"].startswith("2026-12-04") and len(t["sessions"]) == 5 and t["compared"] == 5
    assert (t["verdict"], t["reason"]) == ("not_judged", "5 of 20 sessions so far.")
    assert t["sessions"][0] == {"session": _days(1)[0], "live_ret": 0.002, "replay_ret": 0.001, "diff_bp": 10.0,
                                "mad_bp": None, "segment": 1, "targets_match": None, "cause": None}
    assert t["newer_sessions"] == 2 and t["mean_abs_bp"] == 10.0 and t["tolerance_bp"] == 10
    seg = t["segments"][0]
    assert seg["compared"] == 5 and abs(seg["live_ret"] - (1.002 ** 5 - 1)) < 1e-6


@needs_pg
def test_tracking_and_not_tracking():
    at = "2026-12-04T00:00:00Z"
    days = _days(30)
    # rolling mean above 10 bp on 9 sessions in a row: judged, tracking (the stop rule needs 10)
    ok = [(at, s, 1, 0.0, 0.0, 0.0, "null" if i < 19 else (12 if 19 <= i < 28 else 5)) for i, s in enumerate(days)]
    bad = [(at, s, 1, 0.0, 0.0, 0.0, "null" if i < 19 else 12) for i, s in enumerate(days)]
    [t] = _tracking(ok, ["public.kb_tracking(:r1)"])
    assert (t["verdict"], t["longest_breach"]) == ("tracking", 9) and len(t["rolling_bp"]) == 11
    assert t["reason"] == "Within 10 bp over the last 20 sessions."
    [t] = _tracking(bad, ["public.kb_tracking(:r1)"])
    assert (t["verdict"], t["longest_breach"]) == ("not_tracking", 11)
    assert t["reason"] == "Outside 10 bp for 11 sessions in a row (the stop rule is 10)."


@needs_pg
def test_a_report_is_never_revised_and_owner_only():
    with pytest.raises(AssertionError, match="never revised"):
        _tracking([("2026-12-04T00:00:00Z", "2026-12-01", 1, 0.0, 0.0, 0.0, "null")], ["public.kb_tracking(:r1)"],
                  extra="update kaibot.tracking_day set diff_bp = 1;")
    with pytest.raises(AssertionError, match="not authorised"):
        psql("set role authenticated; select public.kb_tracking(1);", uid="00000000-0000-0000-0000-000000000002")
    with pytest.raises(AssertionError, match="permission denied"):
        psql("set role authenticated; select * from kaibot.tracking_day;", uid=OWNER)


# ---------------------------------------------------------------- kb_statement on a scratch Postgres

# (session, start, close, cash, realized, dividends, gross): Nov ends at 10,050; Dec chains from it, but 8 Dec starts
# 20 above 7 Dec's close (a break the statement must name)
DAYS = [("2026-11-27", 10000, 10000, 10000, 0, 0, 0), ("2026-11-30", 10000, 10050, 9000, 0, 0, 0.1),
        ("2026-12-01", 10050, 10040, 9000, 0, 0, 0.1), ("2026-12-02", 10040, 10100, 9512.5, 12.5, 0, 0.06),
        ("2026-12-07", 10100, 10110, 9515.5, 0, 3, 0.06), ("2026-12-08", 10130, 10120, 9515.5, 0, 0, 0.06)]


def _statement(calls: list[str], days=DAYS, events=None, before: str = "") -> list:
    d = ",".join(f"(:r1, '{s}', {a}, {b}, {b}, {c}, {b - c}, {r}, {r}, {r}, {div}, {g}, 0, 0, '{s}T21:00:00Z')"
                 for s, a, b, c, r, div, g in days)
    spy = ",".join(f"(:r1, '{s}', 0, 0, 0.01)" for s, *_ in days)
    events = events if events is not None else [
        _ev("2026-11-30 20:50:00+00", {"strategy": "trend_momentum", "symbol": "XOM", "side": "buy", "qty": 10, "px": 100, "coid": "c1"}),
        _ev("2026-12-02 20:50:00+00", {"strategy": "trend_momentum", "symbol": "XOM", "side": "sell", "qty": 5, "px": 102.5, "coid": "c2", "fees": 0.0}),
        _ev("2026-12-07 15:00:00+00", {"symbol": "XOM", "amount": 3}, typ="dividend_booked"),
        _ev("2026-12-09 20:50:00+00", {"strategy": "trend_momentum", "symbol": "XOM", "side": "sell", "qty": 5, "px": 99, "coid": "c3"})]
    sel = "\n".join(f"select coalesce({c}, 'null'::jsonb)::text;" for c in calls)
    out = psql(f"""begin;
      insert into kaibot.run (amount_usd, status) values (10000, 'running') returning id as r1 \\gset
      insert into kaibot.ledger_day (run_id, session, start_equity, close_equity, close_equity_venue, cash, invested,
        realized_venue, pnl_venue, pnl_shadow, dividends, gross, overnight, positions, ts) values {d};
      insert into kaibot.daily_result (run_id, session, pnl_venue, pnl_shadow, spy_ret) values {spy};
      insert into kaibot.event (ts, run_id, type, payload, hash) values {",".join(events)};
      {before}
      set local test.uid = '{OWNER}'; set local role authenticated;
      {sel}
      rollback;""").splitlines()
    return [json.loads(x) for x in out[-len(calls):]]


@needs_pg
def test_a_closed_month_reconciles_to_the_cent():
    [nov] = _statement(["public.kb_statement(:r1, '2026-11-15')"])
    assert (nov["month"], nov["closed"], nov["sessions"], nov["start_usd"], nov["end_usd"]) == ("2026-11", True, 2, 10000, 10050)
    assert nov["pnl_usd"] == 50 and nov["check"] == {"reconciles": True, "diff_usd": 0} and nov["breaks"] == []
    assert nov["start_usd"] + nov["deposits_usd"] - nov["withdrawals_usd"] + nov["pnl_usd"] == nov["end_usd"]
    assert [(f["symbol"], f["side"], f["qty"], f["px"], f["value_usd"]) for f in nov["fills"]] == [("XOM", "buy", 10, 100, 1000)]
    assert nov["cash_check"] == {"start_usd": 10000, "end_usd": 9000, "expected_end_usd": 9000, "diff_usd": 0}
    assert nov["months"] == ["2026-12", "2026-11"]
    assert abs(nov["spy_ret"] - (1.01 ** 2 - 1)) < 1e-6 and abs(nov["same_spy_ret"]) < 1e-9  # nothing invested at the close before either session


@needs_pg
def test_a_break_in_the_chain_is_named_and_the_fills_stop_at_the_last_close():
    [dec] = _statement(["public.kb_statement(:r1, '2026-12-01')"])
    assert (dec["start_usd"], dec["end_usd"], dec["last"]) == (10050, 10120, "2026-12-08")
    assert dec["pnl_usd"] == 50 and dec["check"] == {"reconciles": False, "diff_usd": 20}
    assert dec["breaks"] == [{"session": "2026-12-08", "start_usd": 10130, "previous_close_usd": 10110, "diff_usd": 20}]
    assert (dec["realized_usd"], dec["dividends_usd"], dec["held_change_usd"]) == (12.5, 3, 34.5)
    # 9 Dec's sale is after the month's last closed session (8 Dec): not read
    assert [(f["session"], f["side"]) for f in dec["fills"]] == [("2026-12-02", "sell")]
    assert dec["cash_check"]["diff_usd"] == 0 and dec["cash_check"]["expected_end_usd"] == 9515.5
    assert [(c["type"], c["symbol"]) for c in dec["corporate_actions"]] == [("dividend_booked", "XOM")]


@needs_pg
def test_a_month_without_sessions_and_owner_only():
    [jan] = _statement(["public.kb_statement(:r1, '2027-01-10')"])
    assert (jan["month"], jan["sessions"], jan["fills"], jan["check"]) == ("2027-01", 0, [], None)
    with pytest.raises(AssertionError, match="not authorised"):
        psql("set role authenticated; select public.kb_statement(1, null);", uid="00000000-0000-0000-0000-000000000002")
