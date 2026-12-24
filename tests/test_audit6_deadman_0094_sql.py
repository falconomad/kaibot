"""Audit 6, migration 0094: the database dead-man's protection matches the rule, and it never sells the multi-day
book at the flatten (B6-5 #1521; the SQL half of E36-2 #1539 and E36-7 #1544).

- E36-2: a sleeve of a rule pre-registered without a stop (trend_momentum) gets no emergency stop from the dead-man;
  a rule with a stop still does.
- B6-5: with the intraday path off (`kaibot.deadman_intraday_on()` false, as config/profiles.yaml), shares no
  multi-day sleeve explains are NOT sold in the close-minus-4 flatten (they can only be multi-day shares the
  Supabase copy of the book does not show yet, a run without rows, or the owner's): listed under `unexplained`, with an
  alarm. With the book unknown (no ledger rows) nothing is sold either, also with the intraday path on.

A throwaway local Postgres (tests/pg_harness.py), never Supabase. The pg_net answers are written by hand.
"""

from __future__ import annotations

import json
import re
from datetime import timedelta
from pathlib import Path

import pandas as pd
import pytest
from pg_harness import DeadmanDb

from kaibot.engine import failsafe
from kaibot.risk.profiles import intraday_enabled

ROOT = Path(__file__).resolve().parents[1]
M87 = ROOT / "migrations" / "0094_deadman_rule_stops_no_book_sale.sql"
ET = "America/New_York"
DAY, YESTERDAY = "2026-11-25", "2026-11-24"
MD = "trend_momentum"
R = 7
BASE = "https://paper-api.alpaca.markets"


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    d = DeadmanDb(tmp_path_factory.mktemp("dm0094"))
    d.sql("create table if not exists kaibot.event (id bigint generated always as identity primary key, ts timestamptz "
          "not null default now(), run_id bigint, type text not null, payload jsonb not null, prev_hash text, "
          "hash text not null default '')")
    # a multi-day rule WITH a pre-registered stop (none is live today): the stop machinery stays for it
    d.sql("insert into kaibot.strategy_holding (name, holding) values ('stop_rule', 'multi_day') "
          "on conflict do nothing")
    d.run(R)
    yield d
    d.stop()


def _pass(db, positions, book=(), at="15:57", intraday=False, n=0):
    """One read and one act. `book`: (strategy, symbol, qty) ledger rows of yesterday's session ([]: none at all)."""
    db.sql("delete from kaibot.ledger_position; delete from kaibot.deadman_pass; delete from net.calls; "
           "delete from net._http_response; delete from kaibot.heartbeat; delete from kaibot.event")
    db.sql("create or replace function kaibot.deadman_intraday_on() returns boolean language sql immutable "
           f"set search_path = '' as $$ select {str(intraday).lower()} $$")
    if book:
        db.ledger(R, YESTERDAY, [(st, s, q, None) for st, s, q in book])
    t = pd.Timestamp(f"{DAY} {at}", tz=ET).to_pydatetime() + timedelta(seconds=n)
    flatten = at >= "15:56"
    assert db.check(t, force=True, flatten=flatten).endswith("reading the account")
    ps, os_, ss = db.sql("select req_positions, req_orders, coalesce(req_splits, 0) from kaibot.deadman_pass "
                         "order by id desc limit 1")[0].split("|")
    pos = [{"symbol": s, "qty": str(q), "current_price": "100"} for s, q in positions.items()]
    for i, body in ((ps, pos), (os_, []), (ss, [])):
        if i != "0":
            db.sql(f"insert into net._http_response (id, status_code, content) values ({i}, 200, "
                   f"'{json.dumps(body)}')")
    db.check(t + timedelta(minutes=1), force=True, flatten=flatten)
    r = db.last_result()
    calls = db.sql("select method || ' ' || replace(url, '" + BASE + "', '') from net.calls where method <> 'GET' "
                   "order by id")
    db.sql("create or replace function kaibot.deadman_intraday_on() returns boolean language sql immutable "
           "set search_path = '' as $$ select false $$")
    return r, calls


def test_b6_5_shares_the_book_copy_does_not_show_yet_are_not_sold(db):
    """Monday's buy of C filled at the close; the replica is behind (the book copy shows A only). At 15:57 on
    Tuesday, with the engine down, C is not sold: it is listed with an alarm."""
    r, calls = _pass(db, {"A": 10, "C": 7}, book=[(MD, "A", 10)])
    assert r["closed"] == [] and r["sold"] == [] and calls == []
    assert r["unexplained"] == {"C": 7} and r["multi_day"] == {"A": 10}
    assert any("NOT sold" in a and "intraday path is off" in a for a in r["alarms"])


def test_b6_5_no_book_rows_at_all_never_sells_the_account(db):
    for intraday in (False, True):
        r, calls = _pass(db, {"A": 10, "B": 5}, book=[], intraday=intraday, n=int(intraday))
        assert calls == [], "no DELETE /v2/positions, no sale: the book is unknown"
        assert r["unexplained"] == {"A": 10, "B": 5}
        assert any("book is unknown" in a for a in r["alarms"])


def test_b6_5_with_the_intraday_path_on_and_a_book_the_flatten_is_as_before(db):
    r, calls = _pass(db, {"A": 10, "C": 7}, book=[(MD, "A", 10)], intraday=True)
    assert r["closed"] == ["C"] and r["unexplained"] == {}
    assert calls == ["DELETE /v2/positions/C"]


def test_e36_2_no_emergency_stop_for_a_rule_without_stops_but_one_for_a_rule_with_a_stop(db):
    r, calls = _pass(db, {"A": 10, "S": 4}, book=[(MD, "A", 10), ("stop_rule", "S", 4)], at="11:00")
    assert [(s["strategy"], s["symbol"], int(s["qty"]), float(s["stop"])) for s in r["stops"]] == [
        ("stop_rule", "S", 4, 90.0)]
    assert r["multi_day"] == {"A": 10, "S": 4} and r["unprotected"] == {}
    assert calls == ["POST /v2/orders"]


def test_the_sql_lists_match_the_python_ones():
    sql = M87.read_text()
    newest = (ROOT / "migrations" / "0113_run_profile_own_rule.sql").read_text()  # its last definition
    listed = set(re.findall(r"'([a-z0-9_]+)'", re.search(r"not in \(([^)]*)\)", newest).group(1)))
    assert listed == {k for k, v in failsafe.PREREG_STOP_ATR.items() if v is None}
    # deadman_intraday_on() is false: config/profiles.yaml must say the same (turning the intraday path on needs a
    # migration that makes the dead-man's switch true)
    assert re.search(r"deadman_intraday_on\(\) returns boolean\s+language sql immutable set search_path = '' as \$\$\s+"
                     r"select false", sql)
    assert intraday_enabled() is False


def test_0094_refuses_to_apply_twice(db):
    with pytest.raises(RuntimeError, match="0094: kaibot.deadman_act is not 0080"):
        db.file(M87)
    assert db.one("select kaibot.deadman_wants_stop('trend_momentum~reg60')") == "f"
    assert db.one("select kaibot.deadman_wants_stop('stop_rule')") == "t"
