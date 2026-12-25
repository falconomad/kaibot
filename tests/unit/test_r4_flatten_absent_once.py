"""R4-ENGINE-1: a holding the broker does not show was one critical alarm (and one push message) at every engine pass
while a stop or a new run waited for a split's new shares: now once per run, day, stock and number of shares."""

from __future__ import annotations

from datetime import datetime

from kaibot.engine.flatten import Flatten


class Flat(Flatten):
    def __init__(self, due=()):
        self.day, self.rid, self.due, self.events = "2026-12-30", 1, set(due), []
        self.broker = type("B", (), {"positions": lambda s: {}})()
        self.store = type("S", (), {"event": lambda s, kind, body, rid=None: self.events.append((rid, body))})()

    def now(self):
        return datetime.fromisoformat(f"{self.day}T16:00:00+00:00")

    def _rid(self):
        return self.rid

    def _split_credit_due(self, symbols, have):
        return self.due & set(symbols)


def test_a_holding_the_broker_does_not_show_is_said_once_a_day():
    e = Flat()
    passes = lambda sym="A", q=5.0: [e._flatten_absent("manual", sym, [("s", q)], {}) for _ in range(9)]  # noqa: E731
    assert passes() == [None] * 9 and len(e.events) == 1
    assert "check the paper account" in e.events[0][1]["action"]
    for change in (lambda: passes("B"), lambda: passes(q=6.0), lambda: (setattr(e, "day", "2026-12-31"), passes()),
                   lambda: (setattr(e, "rid", 2), passes())):  # another stock, difference, day or run: said again
        n = len(e.events)
        change()
        assert len(e.events) == n + 1


def test_shares_a_split_still_owes_are_said_as_waiting_for_alpaca():
    e = Flat(due={"A"})
    e._flatten_absent("manual", "A", [("s", 5.0)], {})
    assert "waiting for Alpaca" in e.events[0][1]["action"]
