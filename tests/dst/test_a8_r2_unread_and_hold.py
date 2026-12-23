"""Audit 8, round 2, on the whole engine (#2087's PR):

- E9-1: an order of an earlier day is unread, the venue holds its shares, and the owner accepts the difference, as the
  alarm offered. The buy went out again (46 held, target 23). It waits until the order is read, and the alarm says so.
- E9-2: the alarm about buys that waited to the end of the window comes also when the engine dies while writing it.
- E9-4: while the store is held for a person's check, a decided buy that cannot be carried says the hold's reason and
  its cure, not "run the fetch again", and the heartbeat says it on days without a decision too.
- E10-1 (round 3): yesterday's sale is unread, the venue no longer has the shares, and the owner accepted the
  difference: the sale is not sent again. The broker refused it every day, with a critical event each time."""

from __future__ import annotations

import pytest
from scenarios import quiet
from test_a8_t8_2_unread_day_order import _events, _orders, _unread
from world import D1, D2, D3, Outage, World, et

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


@pytest.mark.parametrize("accept", [True, False])
def test_e10_1_a_sale_the_venue_has_already_made_is_not_sent_again_after_an_accepted_difference(accept):
    w = Owner(quiet({D1: ("B",), D2: ("C",), D3: ("C",)}, book_loop=True))
    _unread(w, D2, D3)
    w.look = et(D3, "11:00") if accept else None
    res = w.run()
    assert ("B", "sell", 23.0) in _orders(w, D2)
    ev = [(e["type"], e["payload"]) for e in w.replica.tables["event"]]
    again = [o for o in _orders(w, D3) if o[:2] == ("B", "sell")]
    if not accept:  # as before: a sale never waits for an open difference
        return
    assert again == [], res.report()
    assert not [p for t, p in ev if t == "multi_day_sale_refused"], res.report()
    said = [p for t, p in ev if t == "multi_day_waiting" and p["session"] == D3 and "B" in p["why"]]
    assert len(said) == 1 and "sale" in said[0]["why"] and "still unread" in said[0]["why"]


class _Account:
    def __init__(self, held, accepted, clean=True):
        self._held, self._accepted, self.asked, self.clean = held, accepted, [], clean

    def held(self, rule):
        return {s: (q, 10.0) for s, q in self._held.items()}

    def fresh_reconcile(self, symbols):
        self.asked.append(symbols)
        if not self.clean:
            self._accepted = {}
        return {}

    def accepted_shares(self):
        return self._accepted


@pytest.mark.parametrize("case,held,accepted,sides,clean,goes", [
    ("the venue has none", 23, {"B": 0}, {"sell"}, True, False),
    ("the venue has fewer than the sale", 23, {"B": 10}, {"sell"}, True, False),
    ("the venue has them all: a real sale", 23, {"B": 23}, {"sell"}, True, True),
    ("more than the sale", 23, {"B": 33}, {"sell"}, True, True),
    ("nothing accepted", 23, {}, {"sell"}, True, True),
    ("only a buy is unread", 23, {"B": 0}, {"buy"}, True, True),
    ("no unread order", 23, {"B": 0}, set(), True, True),
    ("the check fails now: the sale goes, as always", 23, {"B": 0}, {"sell"}, False, True)])
def test_e10_1_only_a_sale_the_venue_cannot_fill_is_left_out(monkeypatch, case, held, accepted, sides, clean, goes):
    from datetime import date
    from types import SimpleNamespace

    from kaibot.engine.targets import Target

    said = []
    d = SimpleNamespace(account=_Account({"B": held, "C": 5}, accepted, clean), _said={},
                        event=lambda k, b: said.append((k, b)),
                        _unread_orders=lambda om, session: {"B": sides} if sides else {})
    targets = [Target("r", "B", 0, "sell", {}), Target("r", "C", 0, "sell", {}), Target("r", "D", 7, "buy", {})]
    for _ in range(2):  # every tick of the window
        out = ld.LiveDaily._without_made_sales(d, None, "r", date(2026, 8, 5), targets)
        assert [t.symbol for t in out] == (["B"] if goes else []) + ["C", "D"], case
    assert len(said) == (0 if goes else 1)
