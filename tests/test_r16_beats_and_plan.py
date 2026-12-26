"""Round 16 of the audit loop, engine part. Reports only: no order, hold, size or timing changes.

R15-APP-4 (rest): the `multi_day_plan` event names the buys a Custom rule's "orders at most" limit left out
(`over_orders_max`, the plan's own list, only when not empty).

The change is run against the same scripted days without it: the orders, the journal, the rows sent to the store,
the holds and the times are the same."""

from __future__ import annotations

import json
from dataclasses import replace

from test_failsafe_drills import DAY2
from test_live_daily_engine import DailyAccount

from kaibot.engine import live_daily as ld

MEASURED = ("cost_ms", "generated_at")  # wall-clock measurements of a run: never the same twice


def _account(tmp_path, monkeypatch, name, make=DailyAccount):
    (tmp_path / name).mkdir()
    a = make(tmp_path / name, monkeypatch)
    a.beats = []
    a.eng.on_progress = lambda st: a.beats.append(dict(st))
    return a


def _wrote(a) -> dict:
    """All the engine did: the venue's orders and positions, every journal line in its order (its body carries the
    engine's times; the row's own stamp is the wall clock's), every row sent to the store (the heartbeat aside), and
    what holds a buy now."""

    def scrub(x):
        if isinstance(x, dict):
            return {k: scrub(v) for k, v in x.items() if k not in MEASURED}
        return [scrub(v) for v in x] if isinstance(x, list | tuple) else x

    out = {"orders": a.broker.orders, "positions": a.broker.pos,
           "journal": [[kind, body] for _, _, kind, body in a.eng.journal.entries()],
           "store": {k: v for k, v in a.store.tables.items() if k != "heartbeat"},
           "holds": [a.eng.kill, a.eng.entry_block(), a.eng.account_clean, bool(a.eng.day and a.eng.day.halted)]}
    return json.loads(json.dumps(scrub(out), default=str, sort_keys=True))


def _plans(a) -> list[dict]:
    return [e["payload"] for e in a.store.tables["event"] if e["type"] == "multi_day_plan"]


# ------------------------------------------------------------------ R15-APP-4: the plan event names the limit's buys


def _limit_days(a, most):
    a.ticks(a.open1, 0, 390)
    a.after_close(a.open1)
    if most is not None:  # a Custom rule's "orders at most"
        a.rule = ld.Rule(replace(a.rule.strategy, orders=most), a.rule.builder)
        a.eng.daily._rules = lambda: [a.rule]
    a.ticks(a.open2, 0, 390)
    a.after_close(a.open2)


def test_the_plan_event_names_the_buys_the_orders_limit_left_out(tmp_path, monkeypatch):
    a = _account(tmp_path, monkeypatch, "limit")
    _limit_days(a, 0)
    plan = _plans(a)[-1]
    assert plan["session"] == DAY2 and plan["targets"] == [] and plan["over_orders_max"] == ["B"]
    sent = [b for *_, b in a.eng.journal.entries(kinds=("md_send",))][-1]
    assert sent["over_orders_max"] == ["B"]  # the plan's own list
    assert a.md_orders() == []


def test_a_plan_the_limit_left_whole_has_no_such_key(tmp_path, monkeypatch):
    a, b = _account(tmp_path, monkeypatch, "none"), _account(tmp_path, monkeypatch, "room")
    _limit_days(a, None)
    _limit_days(b, 5)
    for x in (a, b):
        assert [o["side"] for o in x.md_orders()] == ["buy"]
        assert all("over_orders_max" not in p for p in _plans(x))


def test_naming_them_changes_no_order_no_journal_line_and_no_other_row(tmp_path, monkeypatch):
    a, b = _account(tmp_path, monkeypatch, "with"), _account(tmp_path, monkeypatch, "without")
    event = b.eng.daily.event
    b.eng.daily.event = lambda kind, payload, *x: event(  # the event as it was written before
        kind, {k: v for k, v in payload.items() if (kind, k) != ("multi_day_plan", "over_orders_max")}, *x)
    _limit_days(a, 0)
    _limit_days(b, 0)
    with_, without = _wrote(a), _wrote(b)
    assert with_["journal"] == without["journal"] and with_["orders"] == without["orders"] == {}
    assert with_["holds"] == without["holds"]
    for row in with_["store"]["event"]:
        if row["type"] == "multi_day_plan":
            row["payload"].pop("over_orders_max", None)
    assert with_ == without
