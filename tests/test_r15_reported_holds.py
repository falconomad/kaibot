"""R15-APP-3, R15-APP-4: three holds of buys the heartbeat did not name (it said "nothing blocks"): the paper account is
restricted, shorting is on in it, and a Custom rule's own stop on buying. `Engine.trading_detail` names them now
(engine/state.py `REPORTED_HOLDS`). A report only: `entry_reason`, `entry_block` and `trading_state`, which decide on
a buy, answer as before."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime

import pytest
from test_failsafe_drills import DAY1, DAY2, MD
from test_live_daily_engine import SEND, DailyAccount

from kaibot.engine import live_daily as ld
from kaibot.engine.owner_limits import Past
from kaibot.engine.state import BLOCK_CODES, REPORTED_HOLDS


def _said(a):
    """(code, words) of the heartbeat, with what decides on a buy unchanged beside it."""
    assert a.eng.entry_reason() is None and a.eng.entry_block() is None
    d = a.eng.trading_detail()
    assert d["trading_state"] == a.eng.trading_state().state.value == "active"
    return d["entry_block"], d["entry_block_why"]


def _filter_off(a):
    a.eng.journal.append("md_send", {"run_id": a.rid, "strategy": MD, "session": DAY1, "targets": [],
                                     "carry": {"of": DAY1, "carried": [], "skipped": {}, "risk_off": True}})


def test_the_reported_holds_are_no_block_codes():
    assert REPORTED_HOLDS == ("account_restricted", "shorting_on", "rule_pause")
    assert not set(REPORTED_HOLDS) & set(BLOCK_CODES)


def test_a_restricted_account_is_named_until_it_is_seen_open_again(tmp_path, monkeypatch):
    a = DailyAccount(tmp_path, monkeypatch)
    a.broker.trading_blocked = a.broker.shorting_enabled = True
    a.ticks(a.open1, 0, 390)
    assert _said(a) == ("account_restricted", "the paper account is restricted: trading_blocked")  # before shorting
    _filter_off(a)  # it holds the carried buys only: the account's own hold is the wider one
    assert _said(a)[0] == "account_restricted"
    a.eng.kill = "drift"  # a block of the engine is said first
    assert a.eng.trading_detail()["entry_block"] == "halted"
    a.eng.kill = None
    a.after_close(a.open1)
    a.ticks(a.open2, 0, SEND + 2)
    assert a.md_orders() == [] and _said(a)[0] == "account_restricted"
    a.broker.trading_blocked = a.broker.shorting_enabled = False
    a.eng.daily._shorting_day = None
    a.ticks(a.open2, SEND + 2, SEND + 4)
    assert [o["side"] for o in a.md_orders()] == ["buy"] and _said(a) == (None, None)


def test_shorting_that_is_on_is_named_and_an_account_that_was_not_read_is_not_called_that(tmp_path, monkeypatch):
    a = DailyAccount(tmp_path, monkeypatch)
    a.broker.shorting_enabled = True
    a.ticks(a.open1, 0, 390)
    assert _said(a) == ("shorting_on", "shorting is on at the paper account")
    real = a.broker.account

    def down():
        raise RuntimeError("503")

    a.broker.account = down
    a.eng.daily._read_shorting()  # nothing new is known: it was on when last read, and buys are still held
    assert a.eng.daily.shorting is True and _said(a)[0] == "shorting_on"
    a.broker.account, a.broker.shorting_enabled = real, False
    a.eng.daily._read_shorting()
    assert a.eng.daily.shorting is False and _said(a) == (None, None)
    a.broker.account = down
    a.eng.daily._read_shorting()  # held until a read works (as before), but nobody saw shorting on
    assert a.eng.daily.shorting is True and _said(a) == (None, None)


@pytest.mark.parametrize("limit, value, past, words", [
    ("week_loss", 0.07, Past(100.0, ((DAY1, 92.0),)), "week loss: 7% or more, no buys for the rest of the week"),
    ("month_loss", 0.05, Past(100.0, ((DAY1, 92.0),)), "month loss: 5% or more, no buys for the rest of the month"),
    ("losing_sales", 2, Past(100.0, ((DAY1, 99.0),), ((DAY1, "C", -1.0), (DAY1, "D", -1.0))),
     "losing sales: 2 in a row, no buys for 5 sessions"),
])
def test_a_rules_own_stop_on_buying_is_named_while_it_holds(tmp_path, monkeypatch, limit, value, past, words):
    a = DailyAccount(tmp_path, monkeypatch)
    a.ticks(a.open1, 0, 390)
    a.after_close(a.open1)
    assert _said(a) == (None, None)
    d = a.eng.daily
    a.rule = ld.Rule(replace(a.rule.strategy, **{limit: value}), a.rule.builder)
    d._rules = lambda: [a.rule]
    monkeypatch.setattr(d.account, "past", lambda strategy: past)
    assert _said(a) == ("rule_pause", words)  # the evening before: the next session's buys are held
    a.ticks(a.open2, 0, SEND + 2)
    assert a.md_orders() == [] and _said(a) == ("rule_pause", words)
    plan = [e["payload"] for e in a.store.tables["event"] if e["type"] == "multi_day_plan"][-1]
    assert plan["session"] == DAY2 and plan["paused"] == limit  # the send held them for this reason
    _filter_off(a)
    assert _said(a)[0] == "rule_pause"
    a.broker.shorting_enabled = True
    d._read_shorting()
    assert _said(a)[0] == "shorting_on"


def test_the_pause_is_said_for_the_session_whose_buys_are_next():
    """DAY1 is Monday 3 Aug 2026. A week's loss holds the buys to Friday's send; from then on Monday's are next."""
    at = lambda s: datetime.fromisoformat(s).replace(tzinfo=ld.NY).astimezone(UTC)  # noqa: E731
    assert ld.sending_session(at("2026-08-07 15:56")) == date(2026, 8, 7)
    assert ld.sending_session(at("2026-08-07 15:57")) == date(2026, 8, 10)
    assert ld.sending_session(at("2026-08-08 12:00")) == date(2026, 8, 10)
    assert ld.sending_session(at("2026-11-26 12:00")) == date(2026, 11, 27)  # Thanksgiving, then an early close
    assert ld.sending_session(at("2026-11-27 12:57")) == date(2026, 11, 30)
    assert ld.sending_session(at("2030-01-02 12:00")) is None  # no local calendar


def test_with_two_rules_the_pause_of_one_does_not_stop_every_buy(tmp_path, monkeypatch):
    a = DailyAccount(tmp_path, monkeypatch)
    a.ticks(a.open1, 0, 390)
    d, free = a.eng.daily, a.rule
    held = ld.Rule(replace(free.strategy, week_loss=0.01), free.builder)
    monkeypatch.setattr(d.account, "past", lambda strategy: Past(100.0, ((DAY1, 92.0),)))
    a.after_close(a.open1)
    monkeypatch.setattr(d, "active", lambda: [held, free])
    assert _said(a) == (None, None)
    monkeypatch.setattr(d, "active", lambda: [held])
    assert _said(a)[0] == "rule_pause"
    monkeypatch.setattr(d, "active", lambda: [])
    assert _said(a) == (None, None)


def test_the_report_asks_the_broker_nothing(tmp_path, monkeypatch):
    a = DailyAccount(tmp_path, monkeypatch)
    a.ticks(a.open1, 0, 30)
    d = a.eng.daily
    a.rule = ld.Rule(replace(a.rule.strategy, week_loss=0.01), a.rule.builder)
    d._rules = lambda: [a.rule]

    def never(*x):
        raise AssertionError("a report must not read the broker")

    for name in ("account", "calendar", "clock", "positions"):
        monkeypatch.setattr(a.broker, name, never)
    d.next_session = d.prev_session = d.session_close = never
    assert d.reported_hold() is None
