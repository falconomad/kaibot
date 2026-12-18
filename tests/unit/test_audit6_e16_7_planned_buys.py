"""#1590 E16-7 (audit 6). Written before the fix.

`_before_send` gave the fail-safes the planned buys of (rule, session) from its FIRST call only. A buy left out of
that pass (a name waiting for a fail-safe stop's cancel, an add decided on tick 2) was never written as planned
multi-day shares: filled after the engine died, the dead-man could take them for intraday shares and sell them. Now
the hook runs again whenever a pass plans a buy (or more shares) it was not given."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

from kaibot.engine.live_daily import LiveDaily
from kaibot.engine.targets import Target

DAY = date(2026, 8, 4)


def _live():
    seen: list = []
    obj = SimpleNamespace(account=SimpleNamespace(before_send=lambda r, s, p: seen.append(dict(p))),
                          _presend={}, event=lambda *a, **k: None)
    return obj, seen


def _send(obj, targets, held=None):
    LiveDaily._before_send(obj, "rule", DAY, targets, held or {})


def test_e16_7_a_buy_planned_on_a_later_pass_is_given_to_the_fail_safes():
    obj, seen = _live()
    _send(obj, [Target("rule", "A", 10, "buy")])
    _send(obj, [Target("rule", "A", 10, "buy"), Target("rule", "B", 5, "buy")])
    assert seen == [{"A": 10}, {"A": 10, "B": 5}]


def test_e16_7_more_shares_of_a_planned_buy_are_given_again():
    obj, seen = _live()
    _send(obj, [Target("rule", "A", 10, "buy")])
    _send(obj, [Target("rule", "A", 12, "buy")])
    assert seen[-1] == {"A": 12}


def test_e16_7_the_same_plan_is_written_once():
    obj, seen = _live()
    for _ in range(3):
        _send(obj, [Target("rule", "A", 10, "buy")])
    _send(obj, [Target("rule", "A", 8, "buy")])  # fewer shares: already covered
    assert seen == [{"A": 10}]


def test_e16_7_a_failed_write_is_tried_again_at_the_next_pass():
    calls: list = []

    def hook(r, s, p):
        calls.append(dict(p))
        if len(calls) == 1:
            raise RuntimeError("store down")

    obj = SimpleNamespace(account=SimpleNamespace(before_send=hook), _presend={}, event=lambda *a, **k: None)
    _send(obj, [Target("rule", "A", 10, "buy")])
    _send(obj, [Target("rule", "A", 10, "buy")])
    assert calls == [{"A": 10}, {"A": 10}]
