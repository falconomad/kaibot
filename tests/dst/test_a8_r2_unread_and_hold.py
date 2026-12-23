"""Audit 8, round 2, on the whole engine (#2087's PR):

- E9-1: an order of an earlier day is unread, the venue holds its shares, and the owner accepts the difference, as the
  alarm offered. The buy went out again (46 held, target 23). It waits until the order is read, and the alarm says so.
- E9-2: the alarm about buys that waited to the end of the window comes also when the engine dies while writing it.
- E9-4: while the store is held for a person's check, a decided buy that cannot be carried says the hold's reason and
  its cure, not "run the fetch again", and the heartbeat says it on days without a decision too."""

from __future__ import annotations

import pytest
from scenarios import quiet
from test_a8_t8_2_unread_day_order import _events, _orders, _unread
from world import D1, D2, Outage, World, et

from kaibot.broker.faulty import Forced
from kaibot.engine import live_daily as ld
from kaibot.ingest import data_alarms as da


class Owner(World):
    """The owner accepts at `look` exactly what the Engine page shows (the heartbeat's differences)."""

    look = None

    def owner(self) -> None:
        super().owner()
        if self.look is None or self.eng is None or self.clock() < self.look:
            return
        self.look, shown = None, self.eng._recon_status().get("diffs") or []
        assert shown, "nothing to accept"
        self.replica.insert("command", {
            "kind": "accept_reconcile", "idempotency_key": "a8-accept", "applied_at": None,
            "payload": {"reason": "looks right to me",
                        "shown": [{k: d.get(k) for k in ("kind", "symbol", "offset")} for d in shown]}})


@pytest.mark.parametrize("accept", [True, False])
def test_e9_1_an_accepted_difference_does_not_release_the_buy_of_a_stock_with_an_unread_order(accept):
    w = Owner(quiet({D1: ("B",)}, book_loop=True))
    _unread(w, D1, D2)
    w.look = et(D2, "11:00") if accept else None
    res = w.run()
    accepted = [e for e in w.replica.tables["command"] if e["kind"] == "accept_reconcile"]
    assert len(accepted) == accept and all(c["applied_at"] and "error" not in c["payload"] for c in accepted)
    assert _orders(w, D1) == [("B", "buy", 23.0)] and _orders(w, D2) == [], res.report()
    assert not [v for v in res.violations if "beyond the target" in v], res.report()
    (said,) = _events(w, "buys_not_checked")
    assert said["symbols"] == ["B"]
    if accept:
        assert "still unread" in said["error"] and "accepted" in said["error"]
    blocked = [e["payload"] for e in w.replica.tables["event"] if e["type"] == "reconcile_blocked"
               and e["payload"].get("diffs")]
    assert blocked and all(b["unread_orders"] == ["B"] and "still unread" in b["action"] for b in blocked)
    assert not any("or the owner accepts the difference" in b["action"] for b in blocked)


@pytest.mark.parametrize("effects", range(5, 13))
def test_e9_2_the_alarm_comes_whenever_the_engine_dies_while_writing_it(effects):
    w = World(quiet({D1: ("B",)}, book_loop=True, outages=(Outage(et(D2, "15:56"), 1, kill=True, effects=effects,
                                                                   after=False),)))
    _unread(w, D1, D2, late=True)
    res = w.run()
    assert _orders(w, D2) == [], res.report()
    assert _events(w, "buys_not_checked"), res.report()  # twice is better than never


class Held:
    """The world's daily prices behind a hold that opened after the decision; the marker stays a session behind."""

    WHY = da.held_reason({"values": 506})

    def __init__(self, w, since):
        self.w, self.since, self.read = w, since, w.load

    def held(self):
        return self.WHY if self.w.clock() >= self.since else None

    def available(self, k, now):
        return self.held()

    def stored(self, k, now):
        if self.held():
            raise ld.DataNotReady(f"the daily fetch for {k} has not finished (run ./scripts/fetch_daily.sh)")
        return self.read(k, now)

    def __call__(self, k, now):
        if self.held():
            raise ld.StoreHeld(self.held())
        return self.read(k, now)


class Watched(World):
    """Reads the heartbeat's multi-day block through D2's session (no decision day)."""

    beats = ()

    def owner(self) -> None:
        super().owner()
        if self.eng is not None and et(D2, "09:31") <= self.clock() < et(D2, "15:58"):
            self.beats = (*self.beats, self.eng.daily.status())


def test_e9_4_a_carry_that_waits_for_a_held_store_says_the_hold_and_its_cure():
    w = Watched(quiet({D1: ("B",)}, book_loop=True, forced=(Forced("hold", f"-B-{D1.replace('-', '')}-buy", "never"),)))
    w.load = Held(w, et(D1, "15:55"))
    res = w.run()
    ev = [(e["type"], e["payload"]) for e in w.replica.tables["event"]]
    waits = [p for t, p in ev if t == "multi_day_waiting" and p["session"] == D2 and "no carry-over" in p["why"]]
    carry = [p for t, p in ev if t == "multi_day_carry" and p["session"] == D2 and p.get("unread")]
    assert waits and carry, res.report()
    for text in (waits[0]["why"], carry[0]["unread"]):
        assert "--confirm-revisions" in text and da.HELD in text and "has not finished" not in text
    assert len(w.beats) > 300
    for b in w.beats:
        (late,) = b["data_late"]
        assert late["held"] is True and "--confirm-revisions" in late["why"] and "--confirm-revisions" in b["note"]
        assert late["session"] in (D1, D2)
