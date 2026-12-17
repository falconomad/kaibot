"""Audit 6, E46-4 (#1548). Written before the fix.

A live split is matched to Alpaca's announced record within SPLIT_MATCH_DAYS and booked by the ledger as of the
ANNOUNCED ex-date (its `ref` split:<symbol>:<ex date>:<ratio>), while the journal entry's `ex_date` is the SPLIT
row's own `date`. Alpaca documents that date only as "the date on which the activity occurred or on which the
transaction associated with the activity settled" (Account Activities, NTA object; fetched 17 Dec 2026), and its
split events are processed the evening before the ex-date. The send step asked "which splits were booked for this
session" by the row's date: with a row dated the day before, the held name was sized at the unsplit close on the
ex-date. Now every reader takes the day from one helper, `split_ex_date`, as the ledger does."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

from kaibot.engine.ledger import Ledger, actions_from_activities, split_ex_date
from kaibot.engine.live_daily import EngineAccount, LiveDaily

ROW = {"activity_type": "SPLIT", "symbol": "S", "id": "a1", "date": "2026-12-01"}  # the row, the day before
ANNOUNCED = {"S": [("2026-12-02", 2.0)]}  # the announced ex-date


def _entry(run_id=7):
    (a,) = actions_from_activities([ROW], {"S": 100}, {"S": 100}, announced=ANNOUNCED)
    kind, body = a.entry(run_id)
    assert kind == "split" and body["ex_date"] == "2026-12-01" and body["ref"] == "split:S:2026-12-02:2"
    return body


class _Journal:
    def __init__(self, entries):
        self.rows = entries

    def entries(self, kinds=()):
        return [(i, None, k, b) for i, (k, b) in enumerate(self.rows) if not kinds or k in kinds]


def test_E46_4_split_ex_date_is_the_announced_one():
    assert split_ex_date(_entry()) == "2026-12-02"
    assert split_ex_date({"ex_date": "2026-12-03T00:00:00", "ref": "daily:9"}) == "2026-12-03"  # research
    assert split_ex_date({"ex_date": "2026-12-03", "ref": "alpaca:x"}) == "2026-12-03"  # inferred (no record)


def test_E46_4_the_send_step_finds_the_split_on_the_announced_ex_date():
    body = _entry()
    eng = SimpleNamespace(journal=_Journal([("split", body)]), _rid=lambda: 7)
    acct = EngineAccount(eng)
    assert acct.splits(date(2026, 12, 2)) == {"S": 2.0}  # the ledger's shares are on the new basis this session
    assert acct.splits(date(2026, 12, 1)) == {}


def test_E46_4_the_ledger_and_the_send_step_agree_on_the_day():
    led = Ledger()
    led.apply("run", {"run_id": 7, "amount": 10000.0})
    led.apply("fill", {"run_id": 7, "strategy": "tm", "symbol": "S", "side": "buy", "qty": 100, "px": 20.0,
                       "fees": 0, "session": "2026-11-30"})
    body = _entry()
    led.apply("split", body)
    (sp,) = led.book(7).splits["S"]
    eng = SimpleNamespace(journal=_Journal([("split", body)]), _rid=lambda: 7)
    assert sp["on"] == "2026-12-02" and EngineAccount(eng).splits(date.fromisoformat(sp["on"])) == {"S": 2.0}


def test_E46_4_an_old_target_is_on_the_old_basis_by_the_announced_ex_date():
    body = _entry()
    stub = SimpleNamespace(_entries=lambda kind: [body] if kind == "split" else [])
    # a target sent on 1 Dec (the row's day) is on the old basis: the split takes effect on 2 Dec
    assert LiveDaily._split_ratio_since(stub, 7, "2026-12-01", date(2026, 12, 2)) == {"S": 2.0}
    assert LiveDaily._split_ratio_since(stub, 7, "2026-12-02", date(2026, 12, 3)) == {}
