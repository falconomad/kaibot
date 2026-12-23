"""Audit 8 (review of #2082): an open revision hold stops NEW decisions only. A decision already in the journal is sent,
sales and buys, also by an engine that restarted since. After a restart the send reads the evening's view again; the
loader refused it while the store was held, so the plan of the session came out empty and the decided
sale waited for a later session."""

from __future__ import annotations

from datetime import date

import pytest
from test_held_outside_view_engine import DAY2, DAY3, _decisions, _renamed
from test_live_daily_engine import SEND, DailyAccount

from kaibot.engine import live_daily as ld
from kaibot.ingest import data_alarms as da

WHY = da.held_reason({"values": 506})


class Store:
    """The account's daily prices behind a hold, with `StoreLoader`'s three questions."""

    def __init__(self, a):
        self.read, self.hold = a.load, None
        a.load = a.eng.daily.load = self

    def held(self):
        return self.hold

    def available(self, k, now):
        return self.hold

    def stored(self, k, now):
        return self.read(k, now)

    def __call__(self, k, now):
        if self.hold:
            raise ld.StoreHeld(self.hold)
        return self.read(k, now)


@pytest.mark.parametrize("restart", [False, True])
@pytest.mark.parametrize("hold", [None, WHY])
def test_a_decided_sale_is_planned_whatever_the_hold(tmp_path, monkeypatch, hold, restart):
    a = _renamed(tmp_path, monkeypatch)
    assert _decisions(a)[DAY2]["target"]["sell"] == [["B2", "not_in_daily_view"]]
    Store(a).hold = hold
    if restart:
        a.restart()
    body = a.eng.daily._plan(a.eng.daily.rules[0], date.fromisoformat(DAY3), a.rid)
    assert body["decided"] == DAY2 and body["targets"] == [["B2", 0, "sell", "not_in_daily_view"]]


@pytest.mark.parametrize("restart", [False, True])
def test_a_decided_buy_is_sent_at_the_close_whatever_the_hold(tmp_path, monkeypatch, restart):
    a = DailyAccount(tmp_path, monkeypatch)
    store = Store(a)
    a.ticks(a.open1, 0, 390)
    a.after_close(a.open1)
    store.hold = WHY  # opened after the evening's decision
    if restart:
        a.restart()
    a.ticks(a.open2, 0, SEND + 1)
    (o,) = a.md_orders()
    assert (o["symbol"], o["side"]) == ("B", "buy")
    a.ticks(a.open2, SEND + 1, 390)
    # and the next decision waits, though this process has read a view during the hold
    a.after_close(a.open2)
    decided = [b["session"] for *_, b in a.eng.journal.entries(kinds=("md_decision",))]
    assert decided == [a.open1.date().isoformat()]
    (late,) = a.eng.daily.status()["data_late"]
    assert late["held"] is True and late["why"] == WHY[:200]


def test_no_new_decision_on_a_view_the_send_has_read_during_the_hold(tmp_path, monkeypatch):
    a = DailyAccount(tmp_path, monkeypatch)
    store, k = Store(a), a.open1.date()
    a.ticks(a.open1, 0, 389)  # the last tick before the close: the decision comes with the next
    store.hold = WHY
    assert a.eng.daily._view(k, a.eng.now()) is not None  # the send's read
    a.after_close(a.open1)
    assert a.eng.daily.decision(a.eng.daily.rules[0].name, k) is None
    store.hold = None  # confirmed
    a.after_close(a.open1)
    assert a.eng.daily.decision(a.eng.daily.rules[0].name, k) is not None
