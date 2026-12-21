"""#1450 (migration 0080): the database dead-man never sells a paper reverse split's ghost shares at the flatten.

The SQL twin of #1448 (tests/test_failsafe_split_ghost.py, the watchdog). Soak seed 772049902: the paper venue left a
1-for-2 reverse split of D unapplied; the engine sold its post-split shares and the venue still showed 8 shares that
do not exist. With the engine silent, the close-minus-4 flatten sold them as intraday shares (a wrong order).

Rule (failsafe.plan, `split_reverse_like`): at the flatten, a symbol whose venue count differs from the book's and
that had a REVERSE split in the last 10 days is not sold, it is reported in `split_held` with an alarm. The ledger's
booked ratio (its `split_booked` events) decides; for a split only the venue posted (a SPLIT activity, no ratio) the
position's entry / current price below 0.75 decides, and no usable price holds. Forward splits sell as before.

A throwaway local Postgres (tests/pg_harness.py), never Supabase. The pg_net answers are written by hand.
"""

from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path

import pandas as pd
import pytest
from pg_harness import DeadmanDb

from kaibot.engine import failsafe

ROOT = Path(__file__).resolve().parents[1]
M80 = ROOT / "migrations" / "0080_deadman_split_ghost_hold.sql"
ET = "America/New_York"
DAY = "2026-11-25"  # a Wednesday, a full session
YESTERDAY = "2026-11-24"
MD = "trend_momentum"
R = 7
BASE = "https://paper-api.alpaca.markets"

# #1713: the watchdog twin runs in the same world (a rule with a stop, the intraday path on; tests/conftest.py)
pytestmark = pytest.mark.usefixtures("md_rule_has_stop", "intraday_on")


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    d = DeadmanDb(tmp_path_factory.mktemp("dm1450"))
    # #1713 (audit 6, B6-5 #1521 / E36-7 #1544): 0094's flatten sells nothing while the intraday path is off; the
    # split-ghost hold (#1450) is about what the flatten sells when it does, so 0094's body runs with its switches on
    d.rule_has_stop_and_intraday_on()
    # the engine's events as 0001 makes them (the dead-man reads their `split_booked` rows)
    d.sql("create table kaibot.event (id bigint generated always as identity primary key, ts timestamptz not null "
          "default now(), run_id bigint, type text not null, payload jsonb not null, prev_hash text, "
          "hash text not null default '')")
    d.run(R)
    yield d
    d.stop()


def _pos(entry="149.0", last="298.0", **q) -> list[dict]:
    """Alpaca's positions; by default the prices of a 1-for-2 reverse split the venue has not applied."""
    return [{"symbol": s, "qty": str(v), "avg_entry_price": entry, "current_price": last} for s, v in q.items()]


def _flatten(db, positions, book=(), booked=(), venue=(), splits_status=200, flatten=True, n=0):
    """One read and one act at 15:57 ET (the flatten window). `book`: (symbol, qty) multi-day ledger rows;
    `booked`: (symbol, ex_date, ratio, run) split_booked events; `venue`: symbols of the venue's SPLIT rows."""
    db.sql("delete from kaibot.ledger_position; delete from kaibot.deadman_pass; delete from net.calls; "
           "delete from net._http_response; delete from kaibot.heartbeat; delete from kaibot.event")
    db.ledger(R, YESTERDAY, [(MD, s, q, None) for s, q in book] or [(MD, "ZZZ", 0, None)])
    for sym, ex, ratio, run in booked:
        db.sql(f"insert into kaibot.event (ts, run_id, type, payload) values ('{ex} 13:00+00', {run}, "
               f"'split_booked', '{json.dumps({'symbol': sym, 'ex_date': ex, 'ratio': ratio})}')")
    t = pd.Timestamp(f"{DAY} 15:57", tz=ET).to_pydatetime() + timedelta(seconds=n)
    assert db.check(t, force=True, flatten=flatten).endswith("reading the account")
    pid, ps, os_, ss = db.sql("select id, req_positions, req_orders, req_splits from kaibot.deadman_pass "
                              "order by id desc limit 1")[0].split("|")
    acts = [{"activity_type": "SPLIT", "symbol": s, "date": DAY, "qty": "0"} for s in venue]
    for i, status, body in ((ps, 200, positions), (os_, 200, []), (ss, splits_status, acts)):
        content = json.dumps(body) if status == 200 else '{"message": "internal error"}'
        db.sql(f"insert into net._http_response (id, status_code, content) values ({i}, {status}, '{content}')")
    db.check(t + timedelta(minutes=1), force=True, flatten=flatten)
    r = db.last_result()
    calls = db.sql("select method || ' ' || replace(url, '" + BASE + "', '') from net.calls where method <> 'GET' "
                   "order by id")
    return r, calls


# ------------------------------------------------------------------ the seed and the rule


def test_a_ghost_after_a_booked_reverse_split_is_not_sold(db):
    r, calls = _flatten(db, _pos(D=8), book=[("D", 0)], booked=[("D", DAY, 0.5, R)])
    assert r["split_held"] == {"D": 8} and r["closed"] == [] and r["sold"] == []
    assert calls == []  # neither the blanket close nor a close of D
    assert any("D" in a and "split" in a for a in r["alarms"])


def test_a_partly_sold_sleeve_keeps_its_venue_excess_unsold(db):
    # ledger 5 (post-split), the venue 18 (23 old, 5 sold; 18/5 is no split ratio, so #291's split_like misses it)
    r, calls = _flatten(db, _pos(D=18), book=[("D", 5)], booked=[("D", DAY, 0.5, R)])
    assert r["split_held"] == {"D": 18} and r["sold"] == [] and r["closed"] == []
    # the sleeve's 5 get their protective stop as before; nothing is sold
    assert db.sql("select body->>'type' || ' ' || (body->>'qty') from net.calls where method = 'POST'") == ["stop 5"]


def test_without_a_recent_split_an_unexplained_position_is_still_flattened(db):
    r, calls = _flatten(db, _pos(D=8), book=[("D", 0)])
    assert r["closed"] == ["D"] and r["split_held"] == {}
    assert calls == ["DELETE /v2/positions"]  # the blanket close, as before


def test_a_recent_split_whose_counts_agree_changes_nothing(db):
    r, calls = _flatten(db, _pos(D=8), book=[("D", 8)], booked=[("D", DAY, 0.5, R)])
    assert r["split_held"] == {} and r["closed"] == [] and r["sold"] == [] and r["multi_day"] == {"D": 8}


def test_a_split_only_the_venue_posted_holds_too(db):
    r, calls = _flatten(db, _pos(D=8), book=[("D", 0)], venue=["D"])
    assert r["split_held"] == {"D": 8} and r["closed"] == [] and calls == []


def test_other_symbols_are_closed_one_by_one(db):
    r, calls = _flatten(db, _pos(D=8, E=5), book=[("D", 0)], booked=[("D", DAY, 0.5, R)])
    assert r["split_held"] == {"D": 8} and r["closed"] == ["E"]
    assert calls == ["DELETE /v2/positions/E"]  # never the blanket DELETE /v2/positions, which would sell D


def test_a_forward_split_the_ledger_booked_is_flattened_as_before(db):
    # seed 2797244405's shape: a 2-for-1 the venue left unapplied shows FEWER shares than exist; all are real
    r, calls = _flatten(db, _pos(D=16, entry="150.0", last="75.0"), book=[("D", 0)], booked=[("D", DAY, 2.0, R)])
    assert r["closed"] == ["D"] and r["split_held"] == {} and calls == ["DELETE /v2/positions"]


def test_a_venue_only_split_with_forward_prices_is_flattened_as_before(db):
    r, _ = _flatten(db, _pos(D=16, entry="150.43", last="75.2"), book=[("D", 0)], venue=["D"])
    assert r["closed"] == ["D"] and r["split_held"] == {}


@pytest.mark.parametrize("entry,last", [("150.0", None), (None, "75.0"), ("150.0", "0"), ("x", "75")])
def test_a_venue_only_split_with_no_usable_price_is_held(db, entry, last):
    r, calls = _flatten(db, _pos(D=16, entry=entry, last=last), book=[("D", 0)], venue=["D"])
    assert r["split_held"] == {"D": 16} and r["closed"] == [] and calls == []


def test_the_booked_ratio_wins_over_the_prices(db):
    r, _ = _flatten(db, _pos(D=8, entry="150.0", last="75.0"), book=[("D", 0)], booked=[("D", DAY, 0.5, R)],
                    venue=["D"])
    assert r["split_held"] == {"D": 8}
    r, _ = _flatten(db, _pos(D=8), book=[("D", 0)], booked=[("D", DAY, 2.0, R)], venue=["D"])
    assert r["closed"] == ["D"] and r["split_held"] == {}


def test_a_booked_row_without_a_usable_ratio_holds(db):
    r, _ = _flatten(db, _pos(D=8, entry="150.0", last="75.0"), book=[("D", 0)], booked=[("D", DAY, "x", R)])
    assert r["split_held"] == {"D": 8}


def test_an_old_split_or_another_runs_split_does_not_hold(db):
    r, _ = _flatten(db, _pos(D=8), book=[("D", 0)], booked=[("D", "2026-11-01", 0.5, R)])
    assert r["closed"] == ["D"] and r["split_held"] == {}
    r, _ = _flatten(db, _pos(D=8), book=[("D", 0)], booked=[("D", DAY, 0.5, R + 1)])
    assert r["closed"] == ["D"] and r["split_held"] == {}


def test_outside_the_flatten_nothing_changes(db):
    r, calls = _flatten(db, _pos(D=8), book=[("D", 0)], booked=[("D", DAY, 0.5, R)], flatten=False)
    assert r["split_held"] == {} and r["closed"] == [] and calls == []


def test_an_unread_split_answer_does_not_stop_the_flatten(db):
    # the ledger's booked split still holds D; E is closed as before; a venue-only split is not known
    r, calls = _flatten(db, _pos(D=8, E=3), book=[("D", 0)], booked=[("D", DAY, 0.5, R)], venue=["E"],
                        splits_status=500)
    assert r["split_held"] == {"D": 8} and r["closed"] == ["E"] and calls == ["DELETE /v2/positions/E"]
    assert r["split_activities"] == "unread"


def test_the_read_asks_alpaca_for_the_last_ten_days_split_rows(db):
    _flatten(db, _pos(D=8), book=[("D", 0)])
    row = db.one("select params::text from net.calls where url = '" + BASE + "/v2/account/activities'")
    p = json.loads(row)
    assert p["activity_types"] == "SPLIT" and p["after"] == "2026-11-15T20:57:00Z"


# ------------------------------------------------------------------ one rule, both fail-safes


CASES = {
    "booked reverse ghost": (dict(D=8), [("D", 0)], {"D": 0.5}, ()),
    "venue-only reverse ghost": (dict(D=8), [("D", 0)], {}, ("D",)),
    "booked forward": (dict(D=16), [("D", 0)], {"D": 2.0}, ()),
    "no split": (dict(D=8, E=5), [("D", 0)], {}, ()),
    "held next to a closed one": (dict(D=8, E=5), [("D", 0)], {"D": 0.5}, ()),
    "partly sold": (dict(D=18), [("D", 5)], {"D": 0.5}, ()),
}


@pytest.mark.parametrize("case", list(CASES))
def test_the_dead_man_and_the_watchdog_hold_the_same_names(db, case):
    qty, book, booked, venue = CASES[case]
    fwd = booked.get("D", 0.5) > 1
    entry, last = ("150.0", "75.0") if fwd else ("149.0", "298.0")
    positions = {s: {"qty": str(q), "avg_entry_price": entry, "current_price": last} for s, q in qty.items()}
    bv = failsafe.BookView([failsafe.SleeveView(MD, s, q) for s, q in book], "store", R, split_names=booked)
    py = failsafe.plan(positions, [], bv, flatten=True, split_names=venue)
    r, _ = _flatten(db, _pos(entry=entry, last=last, **qty), book=book,
                    booked=[(s, DAY, x, R) for s, x in booked.items()], venue=venue, n=len(case))
    assert {k: float(v) for k, v in r["split_held"].items()} == py.split_held, case
    assert sorted(r["closed"]) == sorted(py.close), case
    assert sorted((s["symbol"], int(s["qty"])) for s in r["sold"]) == sorted((s, q) for s, q, _ in py.sell), case


# ------------------------------------------------------------------ the migration file


def test_0080_refuses_a_second_apply_and_changes_nothing(db):
    before = db.one("select md5(prosrc) from pg_proc where proname = 'deadman_act'")
    with pytest.raises(RuntimeError, match="0080: kaibot.deadman_act is not 0044"):
        db.file(M80)
    assert db.one("select md5(prosrc) from pg_proc where proname = 'deadman_act'") == before


def test_0080_keeps_the_functions_private(db):
    for f in ("kaibot.deadman_act(bigint, jsonb, boolean, timestamptz)",
              "kaibot.deadman_check(boolean, boolean, timestamptz)",
              "kaibot.deadman_recent_splits(bigint, date, integer)",
              "kaibot.deadman_split_reverse_like(text, jsonb, jsonb, text[])"):
        assert db.one(f"select has_function_privilege('authenticated', '{f}', 'execute')") == "f", f


def test_0080_states_the_watchdogs_constants():
    sql = M80.read_text()
    assert failsafe.SPLIT_HOLD_DAYS == 10 and "interval '10 days'" in sql and "days integer default 10" in sql
    assert failsafe.SPLIT_REVERSE_PRICE == 0.75 and "< 0.75" in sql


def test_the_header_check_queries_answer_as_written(db):
    assert db.one("select kaibot.deadman_split_reverse_like('D', '{\"avg_entry_price\": \"149\", "
                  "\"current_price\": \"298\"}', '{}', array['D']), kaibot.deadman_split_reverse_like('D', "
                  "'{\"avg_entry_price\": \"150\", \"current_price\": \"75\"}', '{}', array['D']), "
                  "kaibot.deadman_split_reverse_like('D', '{}', '{\"D\": 2}', '{}')") == "t|f|f"
    assert db.one("select prosrc like '%split_held%' and prosrc like '%deadman_split_reverse_like%' "
                  "and prosrc like '%.g%' from pg_proc where proname = 'deadman_act'") == "t"
    assert db.one("select prosrc like '%activity_types%' from pg_proc where proname = 'deadman_check'") == "t"


def test_recent_splits_reads_the_ex_date_from_the_ref_and_keeps_the_smallest_ratio(db):
    db.sql("delete from kaibot.event")
    for payload in ({"symbol": "D", "ref": "split:D:2026-11-24:2", "ratio": 2},
                    {"symbol": "D", "ex_date": DAY, "ratio": 0.5}, {"symbol": "E", "ex_date": DAY, "ratio": "x"}):
        db.sql(f"insert into kaibot.event (ts, run_id, type, payload) values ('{DAY} 13:00+00', {R}, 'split_booked', "
               f"'{json.dumps(payload)}')")
    got = json.loads(db.one(f"select kaibot.deadman_recent_splits({R}, '{DAY}')"))
    assert {k: float(v) for k, v in got.items()} == {"D": 0.5, "E": 0.0}
