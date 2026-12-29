"""#546 (weekly mutation testing), target `flatten` (engine/flatten.py): the multi-day flatten sales' submission,
their recovery at start-up and their sync, case by case, on a fake engine (the mixin's methods read the engine's
attributes only). Written for the survivors of run 47654169044 (6 Dec 2026): `_rebuild_md_exits`,
`_md_exit_submit`, `_sync_md_exits` and their helpers had no test that read what they write."""

from __future__ import annotations

import logging
import time
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from kaibot.broker.alpaca import CANCEL_POLL_S
from kaibot.broker.protocol import BrokerError
from kaibot.engine.core_common import CLOSE_MAX_S, FLATTEN_BUDGET_S, FlattenIncomplete
from kaibot.engine.flatten import Flatten

NOW = datetime(2026, 8, 3, 19, 53, tzinfo=UTC)  # 15:53 ET, 3 Aug 2026
RID = 7


class Journal:
    def __init__(self, entries=()):
        self.rows = [(i, "t", kind, dict(body)) for i, (kind, body) in enumerate(entries)]

    def entries(self, kinds=()):
        return [r for r in self.rows if r[2] in kinds]

    def append(self, kind, body):
        self.rows.append((len(self.rows), "t", kind, dict(body)))

    def of(self, kind):
        return [b for _, _, k, b in self.rows if k == kind]


class Store:
    def __init__(self):
        self.events = []

    def event(self, kind, body, rid):
        self.events.append((kind, body, rid))


class Rec(SimpleNamespace):
    pass


class OM:
    def __init__(self, records=None, state="accepted"):
        self.records = dict(records or {})
        self.state, self.submitted, self.syncs, self.n = state, [], 0, 0

    def next_coid(self, rid, strategy, sym, session, purpose):
        self.n += 1
        return f"kb{rid}-{strategy}-{sym}-{session.replace('-', '')}-{purpose}-{self.n}"

    def submit(self, req, **kw):
        self.submitted.append((req, kw))
        return SimpleNamespace(state=self.state, reason="insufficient qty")

    def sync(self):
        self.syncs += 1

    def get(self, coid):
        return self.records.get(coid)


class Engine(Flatten):
    def __init__(self, *, journal=None, broker=None, om=None, daily=True, rid=RID):
        self.journal = journal or Journal()
        self.broker = broker or SimpleNamespace()
        self.store = Store()
        self._md_exits = {}
        self.om = om or OM()
        self.daily = SimpleNamespace(manager_for=lambda r: self.om if r is not None else None) if daily else None
        self._rid_v = rid
        self.booked = []
        self.refused = []

    def now(self):
        return NOW

    def _rid(self):
        return self._rid_v

    def _split_credit_due(self, symbols, have):
        return set()  # engine/commands.py: no split owes shares here

    def _book(self, kind, body):
        self.booked.append((kind, body))
        self.journal.append(kind, body)

    def _venue_fees(self, oid, ts, submitted):
        return 0.3

    def _payload_refused(self, key, msg):
        self.refused.append((key, msg))


# ------------------------------------------------------------------ _md_om, _md_exit_submit, _md_exit_sent
def test_md_om_needs_the_daily_path_and_a_run():
    e = Engine()
    assert e._md_om(RID) is e.om
    assert e._md_om(None) is None
    assert Engine(daily=False)._md_om(RID) is None


def test_md_exit_submit_sends_one_sale_per_sleeve_under_the_managers_id():
    e = Engine()
    e._md_exit_submit("B", [(("trend_momentum", "B"), 23.0), (("mom_12_1_band", "B"), 5.0)], "drawdown", RID)
    c1, c2 = "kb7-trend_momentum-B-20260803-flatten-1", "kb7-mom_12_1_band-B-20260803-flatten-2"
    assert e._md_exits == {
        c1: {"run_id": RID, "keys": [(("trend_momentum", "B"), 23.0)], "reason": "drawdown", "om": c1},
        c2: {"run_id": RID, "keys": [(("mom_12_1_band", "B"), 5.0)], "reason": "drawdown", "om": c2}}
    (r1, k1), (r2, k2) = e.om.submitted
    assert (r1.symbol, r1.side, r1.qty, r1.type, r1.time_in_force, r1.client_order_id) == (
        "B", "sell", 23.0, "market", "day", c1)
    assert k1 == {"strategy": "trend_momentum", "purpose": "flatten", "session": "2026-08-03",
                  "meta": {"reason": "drawdown"}, "override_block": True}
    assert (r2.qty, r2.client_order_id, k2["strategy"]) == (5.0, c2, "mom_12_1_band")


def test_md_exit_submit_without_a_manager_raises_before_any_call():
    e = Engine(daily=False)
    with pytest.raises(RuntimeError, match=r"^B: no order manager for run 7 \(no daily path\)"):
        e._md_exit_submit("B", [(("trend_momentum", "B"), 23.0)], "drawdown", RID)
    assert e._md_exits == {}


def test_md_exit_submit_raises_when_the_venue_refuses():
    e = Engine(om=OM(state="rejected"))
    with pytest.raises(BrokerError) as ei:
        e._md_exit_submit("B", [(("trend_momentum", "B"), 23.0)], "drawdown", RID)
    assert ei.value.status == 403
    assert "B: the venue refused the flatten sale kb7-trend_momentum-B-20260803-flatten-1 (insufficient qty)" in str(
        ei.value)


def test_md_exit_sent_journals_the_sale():
    e = Engine()
    e._md_exit_sent({"id": "o1", "client_order_id": "kbfl-1"}, RID, [(("t", "B"), 3.0)], "new_run")
    assert e._md_exits == {"o1": {"run_id": RID, "keys": [(("t", "B"), 3.0)], "reason": "new_run"}}
    assert e.journal.of("md_exit") == [{"order_id": "o1", "run_id": RID, "coid": "kbfl-1", "keys": [[["t", "B"], 3.0]],
                                        "reason": "new_run", "ts": NOW.isoformat()}]


# ------------------------------------------------------------------ _rebuild_md_exits
def test_rebuild_an_old_intent_found_at_the_venue_is_journalled_and_held():
    j = Journal([("md_exit_intent", {"coid": "kbfl-1", "run_id": RID, "keys": [[["t", "B"], 3]], "reason": "r"})])
    e = Engine(journal=j, broker=SimpleNamespace(order_by_client_id=lambda c: {"id": "o1", "client_order_id": c}))
    e._rebuild_md_exits()
    assert e._md_exits == {"o1": {"run_id": RID, "keys": [(("t", "B"), 3.0)], "reason": "r"}}
    assert e.store.events == [("multi_day_exit_recovered", {"coid": "kbfl-1", "order_id": "o1"}, RID)]
    assert [b["order_id"] for b in j.of("md_exit")] == ["o1"]


def test_rebuild_an_old_intent_the_venue_never_got_is_closed():
    j = Journal([("md_exit_intent", {"coid": "kbfl-1", "run_id": RID, "keys": None})])
    e = Engine(journal=j, broker=SimpleNamespace(order_by_client_id=lambda c: None))
    e._rebuild_md_exits()
    assert e._md_exits == {} and e.store.events == []
    assert j.of("md_exit_done") == [{"coid": "kbfl-1", "order_id": None, "state": "never_sent"}]


def test_rebuild_skips_an_intent_already_sent_or_closed_and_goes_on():
    asked = []

    def by_coid(c):
        asked.append(c)
        return {"id": "o3", "client_order_id": c}

    j = Journal([("md_exit", {"order_id": "o1", "coid": "kbfl-1", "run_id": RID, "keys": [[["t", "A"], 1]],
                              "reason": "r"}),
                 ("md_exit_done", {"order_id": "o2", "coid": "kbfl-2", "state": "booked"}),
                 ("md_exit_intent", {"coid": "kbfl-1", "run_id": RID, "keys": []}),
                 ("md_exit_intent", {"coid": "kbfl-2", "run_id": RID, "keys": []}),
                 ("md_exit_intent", {"coid": "kbfl-3", "run_id": RID, "keys": [[["t", "C"], 2]], "reason": "r"})])
    e = Engine(journal=j, broker=SimpleNamespace(order_by_client_id=by_coid))
    e._rebuild_md_exits()
    assert asked == ["kbfl-3"]
    assert set(e._md_exits) == {"o1", "o3"}


def test_rebuild_an_unreadable_intent_is_left_for_the_next_start(caplog):
    def boom(c):
        raise RuntimeError("venue down")

    j = Journal([("md_exit_intent", {"coid": "kbfl-1", "run_id": RID, "keys": []}),
                 ("md_exit_intent", {"coid": "kbfl-2", "run_id": RID, "keys": []})])
    e = Engine(journal=j, broker=SimpleNamespace(order_by_client_id=boom))
    with caplog.at_level(logging.ERROR):
        e._rebuild_md_exits()
    assert e._md_exits == {} and j.of("md_exit_done") == []
    assert [r.getMessage() for r in caplog.records].count("flatten sale kbfl-1: lookup by client id failed") == 1
    assert "flatten sale kbfl-2: lookup by client id failed" in caplog.text  # the next one is still tried


def test_rebuild_holds_journalled_sales_not_done():
    j = Journal([("md_exit", {"order_id": "o1", "coid": "c1", "run_id": RID, "keys": [[["t", "A"], 4]],
                              "reason": "r1"}),
                 ("md_exit", {"order_id": "o2", "coid": "c2", "run_id": RID, "keys": [[["t", "B"], 2]],
                              "reason": "r2"}),
                 ("md_exit_done", {"order_id": "o1", "state": "booked"})])
    e = Engine(journal=j)
    e._rebuild_md_exits()
    assert e._md_exits == {"o2": {"run_id": RID, "reason": "r2", "keys": [(("t", "B"), 2.0)]}}


def test_rebuild_holds_the_managers_flatten_sales_not_closed():
    coid = "kb7-trend_momentum-B-20260803-flatten-1"
    j = Journal([("om_intent", {"coid": coid, "purpose": "flatten", "strategy": "trend_momentum", "symbol": "B",
                                "qty": 23, "meta": {"reason": "drawdown"}}),
                 ("om_intent", {"coid": "kb7-trend_momentum-C-20260803-flatten-2", "purpose": "flatten",
                                "strategy": "trend_momentum", "symbol": "C", "qty": 5, "meta": {}}),
                 ("om_intent", {"coid": "kb7-trend_momentum-D-20260803-flatten-3", "purpose": "flatten",
                                "strategy": "trend_momentum", "symbol": "D", "qty": 5}),
                 ("om_intent", {"coid": "kb7-trend_momentum-E-20260803-target-1", "purpose": "target",
                                "strategy": "trend_momentum", "symbol": "E", "qty": 5}),
                 ("om_intent", {"coid": "kbfl-9", "purpose": "flatten", "strategy": "t", "symbol": "F", "qty": 1}),
                 ("om_intent", {"coid": "kb7-trend_momentum-G-20260803-flatten-4", "purpose": "flatten",
                                "strategy": "trend_momentum", "symbol": "G", "qty": 1}),
                 ("md_exit_done", {"coid": "kb7-trend_momentum-G-20260803-flatten-4", "order_id": "og",
                                   "state": "filled"})])
    e = Engine(journal=j)
    e._rebuild_md_exits()
    assert e._md_exits == {
        coid: {"run_id": 7, "om": coid, "keys": [(("trend_momentum", "B"), 23.0)], "reason": "drawdown"},
        "kb7-trend_momentum-C-20260803-flatten-2": {"run_id": 7, "om": "kb7-trend_momentum-C-20260803-flatten-2",
                                                    "keys": [(("trend_momentum", "C"), 5.0)], "reason": "flatten"},
        "kb7-trend_momentum-D-20260803-flatten-3": {"run_id": 7, "om": "kb7-trend_momentum-D-20260803-flatten-3",
                                                    "keys": [(("trend_momentum", "D"), 5.0)], "reason": "flatten"}}
    e = Engine(journal=j, daily=False)  # no daily path: the manager's sales are not held
    e._rebuild_md_exits()
    assert e._md_exits == {}


def test_rebuild_finds_an_old_direct_sale_by_its_client_id():
    j = Journal([("intent", {"coid": "kbfl-1", "action": "sell", "run_id": RID, "strategy": "t", "symbol": "B",
                             "qty": 3, "reason": "drawdown"}),
                 ("intent", {"coid": "kbfl-2", "action": "buy", "run_id": RID, "strategy": "t", "symbol": "C",
                             "qty": 3}),
                 ("intent", {"coid": "kb7-t-D-20260803-target-1", "action": "sell", "run_id": RID, "strategy": "t",
                             "symbol": "D", "qty": 3}),
                 ("intent", {"coid": "kbfl-4", "action": "sell", "run_id": RID, "strategy": "t", "symbol": "E",
                             "qty": 3})])
    asked = []

    def by_coid(c):
        asked.append(c)
        return {"id": {"kbfl-1": "o1", "kbfl-4": "o4"}[c], "client_order_id": c}

    e = Engine(journal=j, broker=SimpleNamespace(order_by_client_id=by_coid))
    e._rebuild_md_exits()
    assert asked == ["kbfl-1", "kbfl-4"]
    assert e._md_exits == {"o1": {"run_id": RID, "keys": [(("t", "B"), 3.0)], "reason": "drawdown"},
                           "o4": {"run_id": RID, "keys": [(("t", "E"), 3.0)], "reason": "flatten"}}


def test_rebuild_an_old_direct_sale_already_journalled_or_done_is_not_sent_again(caplog):
    j = Journal([("md_exit", {"order_id": "o1", "coid": "kbfl-1", "run_id": RID, "keys": [], "reason": "r"}),
                 ("md_exit_done", {"order_id": "o2", "state": "booked"}),
                 ("intent", {"coid": "kbfl-1", "action": "sell", "run_id": RID, "strategy": "t", "symbol": "B",
                             "qty": 3}),
                 ("intent", {"coid": "kbfl-2", "action": "sell", "run_id": RID, "strategy": "t", "symbol": "C",
                             "qty": 3}),
                 ("intent", {"coid": "kbfl-3", "action": "sell", "run_id": RID, "strategy": "t", "symbol": "D",
                             "qty": 3}),
                 ("intent", {"coid": "kbfl-5", "action": "sell", "run_id": RID, "strategy": "t", "symbol": "F",
                             "qty": 3})])

    def by_coid(c):
        if c == "kbfl-3":
            raise RuntimeError("venue down")
        return {"kbfl-2": {"id": "o2"}, "kbfl-5": {"id": "o5"}}[c]

    e = Engine(journal=j, broker=SimpleNamespace(order_by_client_id=by_coid))
    with caplog.at_level(logging.ERROR):
        e._rebuild_md_exits()
    assert set(e._md_exits) == {"o1", "o5"}  # o2 is done; kbfl-3 unreadable (the next one is still read)
    assert "multi-day flatten sale kbfl-3: unreadable at the venue (the reconciliation decides)" in caplog.text


# ------------------------------------------------------------------ _md_exit_booked
def test_md_exit_booked_per_sleeve():
    j = Journal([("fill", {"order_id": "o1", "side": "sell", "strategy": "t", "symbol": "B"}),
                 ("fill", {"order_id": "o1", "side": "buy", "strategy": "u", "symbol": "B"})])
    e = Engine(journal=j)
    assert e._md_exit_booked("o1", "t", "B")
    assert not e._md_exit_booked("o1", "u", "B")  # a buy is not the sale
    assert not e._md_exit_booked("o1", "t", "C") and not e._md_exit_booked("o2", "t", "B")
    assert not e._md_exit_booked("o1", "v", "B")


# ------------------------------------------------------------------ _sync_md_exits: the manager's sales
def om_rec(**kw):
    base = dict(open=False, cum=23.0, booked=23.0, state="filled", order_id="o1", avg=101.5)
    return Rec(**{**base, **kw})


def held(e, coid, rid=RID, keys=None):
    e._md_exits[coid] = {"run_id": rid, "om": coid, "keys": keys or [(("t", "B"), 23.0)], "reason": "drawdown"}


def test_sync_a_filled_manager_sale_is_closed_once():
    e = Engine(om=OM({"c1": om_rec(), "c2": om_rec(order_id="o2", booked=5.0, cum=5.0, avg=50.0)}))
    held(e, "c1")
    held(e, "c2", keys=[(("t", "C"), 5.0), (("u", "C"), 1.0)])
    e._sync_md_exits()
    assert e.om.syncs == 1  # once per pass for the same manager
    assert e._md_exits == {}
    assert e.journal.of("md_exit_done") == [
        {"order_id": "o1", "coid": "c1", "state": "booked", "filled": 23.0},
        {"order_id": "o2", "coid": "c2", "state": "booked", "filled": 5.0}]
    assert e.store.events == [
        ("multi_day_sold", {"order_id": "o1", "coid": "c1", "px": 101.5, "qty": 23.0, "reason": "drawdown",
                            "keys": ["t|B"]}, RID),
        ("multi_day_sold", {"order_id": "o2", "coid": "c2", "px": 50.0, "qty": 5.0, "reason": "drawdown",
                            "keys": ["t|C", "u|C"]}, RID)]


def test_sync_a_working_or_unbooked_manager_sale_waits():
    e = Engine(om=OM({"c1": om_rec(open=True), "c2": om_rec(cum=23.0, booked=20.0)}))
    held(e, "c1")
    held(e, "c2")
    e._sync_md_exits()
    assert set(e._md_exits) == {"c1", "c2"} and e.journal.of("md_exit_done") == [] and e.store.events == []


def test_sync_a_manager_sale_cancelled_after_a_partial_fill_and_one_never_sent():
    e = Engine(om=OM({"c1": om_rec(state="canceled", cum=10.0, booked=10.0)}))
    e._rid_v = None  # the event takes the sale's own run when the engine has none
    held(e, "c1", rid=9)
    held(e, "c2", rid=9)
    e.om.records["c3"] = om_rec(state="canceled", cum=0.0, booked=0.0)
    held(e, "c3", rid=9)
    e._sync_md_exits()
    assert e.journal.of("md_exit_done") == [
        {"order_id": "o1", "coid": "c1", "state": "canceled", "filled": 10.0},
        {"order_id": None, "coid": "c2", "state": "never_sent", "filled": 0.0},
        {"order_id": "o1", "coid": "c3", "state": "canceled", "filled": 0.0}]
    assert [ev[0] for ev in e.store.events] == ["multi_day_sold"] and e.store.events[0][2] == 9  # c3 sold nothing
    assert e._md_exits == {}


def test_sync_a_manager_sale_without_a_manager_waits():
    e = Engine(daily=False)
    held(e, "c1")
    e._sync_md_exits()
    assert set(e._md_exits) == {"c1"}


# ------------------------------------------------------------------ _sync_md_exits: the older direct sales
def direct(e, oid="o1", rid=RID, keys=None):
    e._md_exits[oid] = {"run_id": rid, "keys": keys or [(("t", "B"), 3.0), (("u", "B"), 1.0)], "reason": "drawdown"}


def test_sync_a_filled_direct_sale_books_each_sleeve_with_its_share_of_the_fee():
    order = {"status": "filled", "filled_avg_price": "100.5", "filled_at": "2026-08-03T19:54:00Z",
             "client_order_id": "kbfl-1", "submitted_at": "2026-08-03T19:53:00Z"}
    e = Engine(broker=SimpleNamespace(order=lambda oid: order))
    direct(e)
    e._sync_md_exits()
    assert e.booked == [
        ("fill", {"run_id": RID, "strategy": "t", "symbol": "B", "side": "sell", "qty": 3.0, "px": 100.5,
                  "fees": pytest.approx(0.3 * 3 / 4), "coid": "kbfl-1", "order_id": "o1",
                  "ts": "2026-08-03T19:54:00Z", "reason": "drawdown"}),
        ("fill", {"run_id": RID, "strategy": "u", "symbol": "B", "side": "sell", "qty": 1.0, "px": 100.5,
                  "fees": pytest.approx(0.3 / 4), "coid": "kbfl-1", "order_id": "o1",
                  "ts": "2026-08-03T19:54:00Z", "reason": "drawdown"})]
    assert e.store.events == [("multi_day_sold", {"order_id": "o1", "keys": ["t|B", "u|B"], "px": 100.5,
                                                  "reason": "drawdown"}, RID)]
    assert e.journal.of("md_exit_done") == [{"order_id": "o1", "state": "booked"}] and e._md_exits == {}


def test_sync_a_direct_sale_books_only_the_sleeves_not_yet_booked():
    order = {"status": "filled", "filled_avg_price": "100.5", "filled_at": "x", "client_order_id": "kbfl-1"}
    j = Journal([("fill", {"order_id": "o1", "side": "sell", "strategy": "t", "symbol": "B"})])
    e = Engine(journal=j, broker=SimpleNamespace(order=lambda oid: order))
    direct(e)
    e._sync_md_exits()
    assert [(b["strategy"], b["qty"]) for _, b in e.booked] == [("u", 1.0)]
    e2 = Engine(journal=Journal([("fill", {"order_id": "o1", "side": "sell", "strategy": s, "symbol": "B"})
                                 for s in ("t", "u")]), broker=SimpleNamespace(order=lambda oid: order))
    direct(e2)
    e2._sync_md_exits()  # all booked before a crash: nothing booked again, no second event, closed
    assert e2.booked == [] and e2.store.events == [] and e2.journal.of("md_exit_done") == [
        {"order_id": "o1", "state": "booked"}]


def test_sync_a_direct_sale_without_a_run_books_no_fee():
    order = {"status": "filled", "filled_avg_price": "100.5", "filled_at": "x", "client_order_id": "kbfl-1"}
    e = Engine(broker=SimpleNamespace(order=lambda oid: order))
    direct(e, rid=None)
    e._sync_md_exits()
    assert e.booked == [] and e.journal.of("md_exit_done") == [{"order_id": "o1", "state": "booked"}]


def test_sync_a_direct_sale_with_an_unreadable_price_stays_held():
    order = {"status": "filled", "filled_avg_price": "nan", "filled_at": "x"}
    e = Engine(broker=SimpleNamespace(order=lambda oid: order))
    direct(e)
    e._sync_md_exits()
    assert e.booked == [] and "o1" in e._md_exits and e.journal.of("md_exit_done") == []
    assert e.refused and e.refused[0][0] == "order:o1" and e.refused[0][1].startswith("multi-day sale o1: ")


@pytest.mark.parametrize("status", ["canceled", "expired", "rejected"])
def test_sync_a_direct_sale_that_ended_unfilled_is_closed(status):
    e = Engine(broker=SimpleNamespace(order=lambda oid: {"status": status}))
    direct(e)
    e._sync_md_exits()
    assert e._md_exits == {} and e.journal.of("md_exit_done") == [{"order_id": "o1", "state": status}]


def test_sync_a_working_direct_sale_waits():
    e = Engine(broker=SimpleNamespace(order=lambda oid: {"status": "partially_filled"}))
    direct(e)
    e._sync_md_exits()
    assert "o1" in e._md_exits and e.journal.of("md_exit_done") == []


# ------------------------------------------------------------------ _md_exits_closed, _md_stops
def test_md_exits_closed_never_raises_and_does_nothing_without_sales(caplog):
    e = Engine(broker=SimpleNamespace(order=lambda oid: (_ for _ in ()).throw(RuntimeError("down"))))
    e._md_exits_closed()  # nothing held: the broker is not read
    direct(e)
    with caplog.at_level(logging.ERROR):
        e._md_exits_closed()
    assert "multi-day flatten sales not synced (market closed); tried again at the next tick" in caplog.text
    e = Engine(broker=SimpleNamespace(order=lambda oid: {"status": "expired"}))
    direct(e)
    e._md_exits_closed()
    assert e._md_exits == {}


def test_md_stops_reads_the_resting_multi_day_stops(monkeypatch):
    from kaibot.engine import failsafe

    monkeypatch.setattr(failsafe, "multi_day_names", lambda: ("trend_momentum",))
    orders = [{"type": "stop", "side": "sell", "client_order_id": "kb7-trend_momentum-B-20260803-stop-1",
               "stop_price": "90.5"},
              {"type": "stop", "side": "sell", "client_order_id": "kb7-trend_momentum-C-20260803-stop-1",
               "stop_price": None},
              {"type": "limit", "side": "sell", "client_order_id": "kb7-trend_momentum-D-20260803-stop-1",
               "stop_price": "1"}]
    e = Engine(broker=SimpleNamespace(open_orders=lambda: orders))
    assert e._md_stops() == {("trend_momentum", "B"): 90.5}


def test_md_stops_unreadable_is_empty(caplog):
    e = Engine(broker=SimpleNamespace(open_orders=lambda: (_ for _ in ()).throw(RuntimeError("down"))))
    with caplog.at_level(logging.ERROR):
        assert e._md_stops() == {}
    assert "open orders unreadable (stop state of the multi-day sleeves)" in caplog.text


# ------------------------------------------------------------------ _flatten_md: the sleeves' sales in a full flatten


class Pos:
    def __init__(self, held=None):
        self.held = held or {}

    def on(self, sym):
        return [SimpleNamespace(qty=q) for q in self.held.get(sym, [])]


class Venue:
    """Positions, open orders (a cancel takes `lag` reads to disappear) and the calls made."""

    def __init__(self, positions=None, orders=(), lag=0, positions_fail=False):
        self._pos, self.orders = dict(positions or {}), [dict(o) for o in orders]
        self.lag, self.fail = lag, positions_fail
        self.cancelled, self.reads, self.pos_reads = [], 0, 0

    def positions(self):
        self.pos_reads += 1
        if self.fail and self.pos_reads == 1:
            raise RuntimeError("positions unreadable")
        return {s: {"qty": str(q)} for s, q in self._pos.items()}

    def open_orders(self):
        self.reads += 1
        gone = [o for o in self.orders if o["id"] in self.cancelled and o.get("_left", self.lag) <= 0]
        for o in self.orders:
            if o["id"] in self.cancelled:
                o["_left"] = o.get("_left", self.lag) - 1
        self.orders = [o for o in self.orders if o not in gone]
        return [{k: v for k, v in o.items() if k != "_left"} for o in self.orders]

    def cancel_order(self, oid):
        self.cancelled.append(oid)


class FEngine(Engine):
    def __init__(self, *, sleeves, venue, pos=None, clock=None, rid=RID, daily=True, **kw):
        super().__init__(broker=venue, rid=rid, daily=daily, **kw)
        self.sleeves = sleeves
        self.pos = Pos(pos)
        self.day = SimpleNamespace(run_id=11)
        self.clock = clock or [0.0]
        self.slept, self.beats, self.orders_sent, self.submits = [], [], [], []

    def _md_sleeves(self):
        return {k: SimpleNamespace(qty=q) for k, q in self.sleeves.items()}

    def monotonic(self):
        return self.clock[0]

    def sleep(self, s):
        self.slept.append(s)

    def on_progress(self, beat):
        self.beats.append(beat)

    def _order(self, action, call, **body):
        self.orders_sent.append((action, body))
        return call()

    def _md_exit_submit(self, sym, keys, reason, rid):
        self.submits.append((sym, keys, reason, rid))
        if sym in getattr(self, "submit_fail", ()):
            raise BrokerError(403, f"{sym}: refused")


def md(e, reason="drawdown"):
    failed = {}
    e._flatten_md(reason, failed, 0.0)
    return failed


def test_flatten_md_without_a_daily_path_sends_nothing_and_fails_every_symbol():
    v = Venue({"B": 10})
    e = FEngine(sleeves={("t", "B"): 10, ("t", "C"): 5}, venue=v, daily=False)
    failed = md(e)
    why = "no order manager for run 7 (no daily path): the multi-day sale is not sent"
    assert failed == {"B": f"B: {why}", "C": f"C: {why}"}
    assert v.pos_reads == 0 and v.reads == 0 and e.submits == []


def test_flatten_md_takes_the_days_run_without_a_current_one():
    v = Venue({"B": 10})
    e = FEngine(sleeves={("t", "B"): 10}, venue=v, rid=None)
    assert md(e) == {} and e.submits == [("B", [(("t", "B"), 10)], "drawdown", 11)]
    e = FEngine(sleeves={("t", "B"): 10}, venue=Venue({"B": 10}), rid=None)
    e.day = None
    assert md(e)["B"].startswith("B: no order manager for run None")


def test_flatten_md_skips_a_sleeve_whose_sale_is_pending_and_one_the_venue_does_not_hold():
    v = Venue({"C": 0})
    e = FEngine(sleeves={("t", "B"): 10, ("t", "C"): 5}, venue=v)
    e._md_exits["c1"] = {"run_id": RID, "keys": [(("t", "B"), 10.0)], "reason": "r"}
    assert md(e) == {} and e.submits == [] and e.beats == []


def test_flatten_md_reads_nothing_without_sleeves():
    v = Venue()
    assert md(FEngine(sleeves={}, venue=v)) == {} and v.pos_reads == 0


def test_flatten_md_caps_the_sale_at_what_the_venue_holds_first_sleeve_first():
    v = Venue({"B": 12})
    e = FEngine(sleeves={("t", "B"): 10, ("u", "B"): 5}, venue=v)
    assert md(e) == {}
    assert e.submits == [("B", [(("t", "B"), 10.0), (("u", "B"), 2.0)], "drawdown", RID)]
    assert e.beats == [{"state": "flattening", "reason": "drawdown", "closing": "B", "left": 1}]


def test_flatten_md_a_venue_holding_exactly_the_sleeves_sells_them_whole():
    e = FEngine(sleeves={("t", "B"): 10, ("u", "B"): 5}, venue=Venue({"B": 15}))
    assert md(e) == {} and e.submits == [("B", [(("t", "B"), 10), (("u", "B"), 5)], "drawdown", RID)]


def test_flatten_md_cancels_the_symbols_orders_and_waits_for_them():
    orders = [{"id": "s1", "symbol": "B", "status": "new"}, {"id": "s2", "symbol": "B", "status": "pending_cancel"},
              {"id": "x1", "symbol": "C", "status": "new"}]
    v = Venue({"B": 10}, orders, lag=2)
    v.cancelled.append("s2")  # already being cancelled: not cancelled again
    e = FEngine(sleeves={("t", "B"): 10}, venue=v)
    assert md(e) == {}
    assert [(a, b["order_id"], b["symbol"], b["strategy"]) for a, b in e.orders_sent] == [("cancel", "s1", "B", "t")]
    assert e.slept == [0.5, 0.5] and e.submits == [("B", [(("t", "B"), 10)], "drawdown", RID)]


def test_flatten_md_a_cancel_not_confirmed_in_time_leaves_the_symbol_failed():
    v = Venue({"B": 10}, [{"id": "s1", "symbol": "B", "status": "new"}], lag=99)
    e = FEngine(sleeves={("t", "B"): 10}, venue=v)
    assert md(e) == {"B": "B: waiting for 1 cancel(s) before the sale"}
    assert len(e.slept) == 10 and e.submits == []


def test_flatten_md_the_cancel_wait_stops_at_the_time_budget():
    v = Venue({"B": 10}, [{"id": "s1", "symbol": "B", "status": "new"}], lag=99)
    clock = [0.0]
    e = FEngine(sleeves={("t", "B"): 10}, venue=v, clock=clock)
    e.sleep = lambda s: (e.slept.append(s), clock.__setitem__(0, clock[0] + 5.0))
    assert md(e) == {"B": "B: waiting for 1 cancel(s) before the sale"}
    assert len(e.slept) < 10


def test_flatten_md_positions_unreadable_reads_each_symbol_again():
    v = Venue({"B": 4}, positions_fail=True)
    e = FEngine(sleeves={("t", "B"): 10}, venue=v)
    assert md(e) == {}
    assert v.pos_reads == 2 and e.submits == [("B", [(("t", "B"), 4.0)], "drawdown", RID)]
    v = Venue({}, positions_fail=True)
    e = FEngine(sleeves={("t", "B"): 10}, venue=v)
    assert md(e) == {} and e.submits == []  # nothing at the venue: not sold, not failed


def test_flatten_md_out_of_time_tries_nothing_more():
    e = FEngine(sleeves={("t", "B"): 10}, venue=Venue({"B": 10}), clock=[FLATTEN_BUDGET_S])
    assert md(e) == {"B": "not tried: flatten time budget (30 s) used"} and e.submits == []


def test_flatten_md_beside_an_intraday_position_sells_only_the_sleeves_shares():
    orders = [{"id": "m1", "symbol": "B", "side": "sell", "client_order_id": "kb7-t-B-20260803-stop-1",
               "status": "new"},
              {"id": "m2", "symbol": "B", "side": "sell", "client_order_id": "kb7-u-B-20260803-stop-1",
               "status": "new"},
              {"id": "i1", "symbol": "B", "side": "sell", "client_order_id": "kb-7-sig-1", "status": "new"},
              {"id": "m3", "symbol": "C", "side": "sell", "client_order_id": "kb7-t-C-20260803-stop-1",
               "status": "new"},
              {"id": "m4", "symbol": "B", "side": "buy", "client_order_id": "kb7-t-B-20260803-target-1",
               "status": "new"}]
    v = Venue({"B": 18}, orders)
    e = FEngine(sleeves={("t", "B"): 10, ("u", "B"): 5}, venue=v, pos={"B": [6]})  # 18 - 6 intraday = 12
    assert md(e) == {}
    assert [b["order_id"] for _, b in e.orders_sent] == ["m1", "m2"]  # each sleeve's own sales, nothing else
    assert e.submits == [("B", [(("t", "B"), 10.0)], "drawdown", RID), ("B", [(("u", "B"), 2.0)], "drawdown", RID)]


def test_flatten_md_beside_an_intraday_position_with_no_sleeve_shares_left_fails():
    e = FEngine(sleeves={("t", "B"): 10}, venue=Venue({"B": 6}), pos={"B": [6]})
    assert md(e) == {"B": "B: the broker holds no multi-day shares to sell"} and e.submits == []


def test_flatten_md_a_refused_sale_is_failed_and_the_next_symbol_still_goes(caplog):
    e = FEngine(sleeves={("t", "B"): 10, ("t", "C"): 5}, venue=Venue({"B": 10, "C": 5}))
    e.submit_fail = ("B",)
    with caplog.at_level(logging.WARNING):
        failed = md(e)
    assert set(failed) == {"B"} and isinstance(failed["B"], BrokerError)
    assert [s for s, *_ in e.submits] == ["B", "C"]
    assert "flatten (drawdown): selling the multi-day sleeves in B failed" in caplog.text


def test_flatten_md_a_success_clears_an_earlier_failure():
    e = FEngine(sleeves={("t", "B"): 10}, venue=Venue({"B": 10}))
    failed = {"B": "earlier"}
    e._flatten_md("drawdown", failed, 0.0)
    assert failed == {}


# ------------------------------------------------------------------ flatten_all, _flatten_beat
class AEngine(FEngine):
    def __init__(self, *, intraday_fail=None, md_fail=None, intraday=True, **kw):
        super().__init__(sleeves={}, venue=Venue(), **kw)
        self.intraday = intraday
        self.steps, self.calls = [], []
        self.intraday_fail, self.md_fail = intraday_fail or {}, md_fail or {}
        self.daily = SimpleNamespace(cancel_working=lambda sides, reason: self.calls.append(("cancel", sides, reason)))

    def _daily_step(self, name, fn):
        self.steps.append(name)
        fn()

    def _flatten_positions(self, reason, failed, t0):
        self.calls.append(("intraday", reason))
        failed.update(self.intraday_fail)

    def _flatten_md(self, reason, failed, t0):
        self.calls.append(("md", reason))
        failed.update(self.md_fail)


def test_flatten_all_at_the_close_leaves_the_daily_orders_and_sleeves():
    e = AEngine()
    e.flatten_all("time")
    assert e.calls == [("intraday", "time")] and e.steps == [] and e._flatten_slow == set()


def test_flatten_all_on_a_daily_stop_cancels_the_daily_buys_only():
    e = AEngine()
    e.flatten_all("daily_stop")
    assert e.steps == ["cancel"] and e.calls == [("cancel", ("buy",), "daily_stop"), ("intraday", "daily_stop")]


def test_flatten_all_in_full_cancels_both_sides_and_sells_the_sleeves():
    e = AEngine(intraday=False)
    e.flatten_all("drawdown")
    assert e.calls == [("cancel", ("buy", "sell"), "drawdown"), ("md", "drawdown")]
    e = AEngine()
    e.daily = None
    e.flatten_all("new_run")
    assert e.calls == [("intraday", "new_run"), ("md", "new_run")]


def test_flatten_all_raises_what_is_left_with_the_first_error_as_its_cause(caplog):
    err = BrokerError(403, "x" * 300)
    e = AEngine(intraday_fail={"A": "waiting for 1 cancel(s)"}, md_fail={"B": err, "C": RuntimeError("down")})
    with caplog.at_level(logging.ERROR), pytest.raises(FlattenIncomplete) as ei:
        e.flatten_all("drawdown")
    assert ei.value.__cause__ is err and ei.value.reason == "drawdown"
    assert ei.value.left["A"] == "waiting for 1 cancel(s)"
    assert ei.value.left["B"].startswith("BrokerError: ") and len(ei.value.left["B"]) == 160
    assert ei.value.left["C"] == "RuntimeError: down"
    assert e._flatten_slow == {"B", "C"}  # tried and failed; A only waits
    assert "flatten (drawdown) incomplete after 0.0 s, still open:" in caplog.text


def test_flatten_all_without_an_exception_raises_with_no_cause():
    e = AEngine(md_fail={"B": "not tried"})
    with pytest.raises(FlattenIncomplete) as ei:
        e.flatten_all("drawdown")
    assert ei.value.__cause__ is None and e._flatten_slow == set()


def test_flatten_beat_failing_does_not_stop_the_flatten(caplog):
    e = FEngine(sleeves={}, venue=Venue())
    e._flatten_beat("drawdown", "B", 3)
    assert e.beats == [{"state": "flattening", "reason": "drawdown", "closing": "B", "left": 3}]

    def boom(beat):
        raise RuntimeError("store down")

    e.on_progress = boom
    with caplog.at_level(logging.ERROR):
        e._flatten_beat("drawdown", "B", 3)
    assert "flatten heartbeat failed" in caplog.text


# ------------------------------------------------------------------ #546 sixth pass (8 Dec 2026): the survivors of
# the branch trial 48038541887 (flatten: 110 of 1,097). Each `continue` of the sale loop goes on to the next symbol;
# the venue caps at their edges; the calls a sale makes, field by field.
class NoQty(Venue):
    def positions(self):
        self.pos_reads += 1
        return {s: {} for s in self._pos}  # a position without a quantity


def test_flatten_md_a_position_without_a_quantity_holds_nothing():
    e = FEngine(sleeves={("t", "B"): 3}, venue=NoQty({"B": 3}))
    assert md(e) == {} and e.submits == []


def test_flatten_md_a_symbol_the_venue_does_not_list_is_skipped_and_one_share_is_sold():
    e = FEngine(sleeves={("t", "B"): 3, ("t", "C"): 1}, venue=Venue({"C": 1, "D": 4}))
    assert md(e) == {} and e.submits == [("C", [(("t", "C"), 1)], "drawdown", RID)]


def test_flatten_md_every_skip_goes_on_to_the_next_symbol():
    # B: beside an intraday position with no sleeve shares left; C: sold
    e = FEngine(sleeves={("t", "B"): 10, ("t", "C"): 5}, venue=Venue({"B": 6, "C": 5}), pos={"B": [6]})
    assert md(e) == {"B": "B: the broker holds no multi-day shares to sell"}
    assert [s for s, *_ in e.submits] == ["C"]
    # B: its cancel not confirmed; C: sold
    v = Venue({"B": 10, "C": 5}, [{"id": "s1", "symbol": "B", "status": "new"}], lag=99)
    e = FEngine(sleeves={("t", "B"): 10, ("t", "C"): 5}, venue=v)
    assert md(e) == {"B": "B: waiting for 1 cancel(s) before the sale"} and [s for s, *_ in e.submits] == ["C"]
    # both sold, one after the other
    e = FEngine(sleeves={("t", "B"): 10, ("t", "C"): 5}, venue=Venue({"B": 10, "C": 5}))
    assert md(e) == {} and [s for s, *_ in e.submits] == ["B", "C"]
    # out of time: every symbol is named, not only the first
    e = FEngine(sleeves={("t", "B"): 10, ("t", "C"): 5}, venue=Venue({"B": 10, "C": 5}), clock=[FLATTEN_BUDGET_S])
    assert set(md(e)) == {"B", "C"}


def test_flatten_md_positions_unreadable_a_symbol_without_shares_is_skipped_and_one_share_sold():
    v = Venue({"C": 1}, positions_fail=True)
    e = FEngine(sleeves={("t", "B"): 3, ("t", "C"): 1}, venue=v)
    assert md(e) == {} and e.submits == [("C", [(("t", "C"), 1)], "drawdown", RID)]


def test_flatten_md_positions_unreadable_caps_each_sale_at_the_symbols_own_read():
    for venue, want in ((12, [(("t", "B"), 10), (("u", "B"), 2.0)]), (10, [(("t", "B"), 10)]),
                        (11, [(("t", "B"), 10), (("u", "B"), 1.0)])):
        e = FEngine(sleeves={("t", "B"): 10, ("u", "B"): 5}, venue=Venue({"B": venue}, positions_fail=True))
        assert md(e) == {} and e.submits == [("B", want, "drawdown", RID)], venue


def test_flatten_md_positions_unreadable_beside_an_intraday_position_sells_the_sleeves_as_booked():
    e = FEngine(sleeves={("t", "B"): 4}, venue=Venue({"B": 10}, positions_fail=True), pos={"B": [6]})
    assert md(e) == {} and e.submits == [("B", [(("t", "B"), 4)], "drawdown", RID)]


def test_flatten_md_the_venue_is_read_once_for_every_symbol():
    v = Venue({"B": 10, "C": 5})
    e = FEngine(sleeves={("t", "B"): 10, ("t", "C"): 5}, venue=v)
    assert md(e) == {} and v.pos_reads == 1


def test_flatten_md_a_capped_sale_drops_sleeves_left_without_shares_and_keeps_one_share():
    e = FEngine(sleeves={("t", "B"): 10, ("u", "B"): 5}, venue=Venue({"B": 10}))
    assert md(e) == {} and e.submits == [("B", [(("t", "B"), 10.0)], "drawdown", RID)]
    e = FEngine(sleeves={("t", "B"): 10, ("u", "B"): 5}, venue=Venue({"B": 11}))
    assert md(e) == {} and e.submits == [("B", [(("t", "B"), 10.0), (("u", "B"), 1.0)], "drawdown", RID)]
    e = FEngine(sleeves={("t", "B"): 2, ("u", "B"): 10}, venue=Venue({"B": 11}))
    assert md(e) == {} and e.submits == [("B", [(("t", "B"), 2.0), (("u", "B"), 9.0)], "drawdown", RID)]
    e = FEngine(sleeves={("t", "B"): 0.5, ("u", "B"): 20}, venue=Venue({"B": 10}))  # a fractional sleeve
    assert md(e) == {} and e.submits == [("B", [(("t", "B"), 0.5), (("u", "B"), 9.5)], "drawdown", RID)]


def test_flatten_md_beside_an_intraday_position_one_share_left_is_sold():
    e = FEngine(sleeves={("t", "B"): 10}, venue=Venue({"B": 7}), pos={"B": [6]})
    assert md(e) == {} and e.submits == [("B", [(("t", "B"), 1.0)], "drawdown", RID)]
    e = FEngine(sleeves={("t", "B"): 10, ("u", "B"): 5}, venue=Venue({"B": 16}), pos={"B": [6]})
    assert md(e) == {} and e.submits == [("B", [(("t", "B"), 10.0)], "drawdown", RID)]  # nothing left for u


def test_flatten_md_beside_an_intraday_position_cancels_each_sleeves_stops_at_the_venue():
    orders = [{"id": "m1", "symbol": "B", "side": "sell", "client_order_id": "kb7-t-B-20260803-stop-1",
               "status": "new"},
              {"id": "m2", "symbol": "B", "side": "sell", "client_order_id": "kb7-u-B-20260803-stop-1",
               "status": "new"}]
    v = Venue({"B": 18}, orders)
    e = FEngine(sleeves={("t", "B"): 10, ("u", "B"): 2}, venue=v, pos={"B": [6]})
    failed = {"B": "earlier"}
    e._flatten_md("drawdown", failed, 0.0)
    assert failed == {}  # a success clears an earlier failure here too
    assert e.orders_sent == [("cancel", {"order_id": "m1", "symbol": "B", "strategy": "t"}),
                             ("cancel", {"order_id": "m2", "symbol": "B", "strategy": "u"})]
    assert v.cancelled == ["m1", "m2"]


def test_flatten_md_a_symbols_cancel_names_every_sleeve():
    v = Venue({"B": 15}, [{"id": "s1", "symbol": "B", "status": "new"}])
    e = FEngine(sleeves={("t", "B"): 10, ("u", "B"): 5}, venue=v)
    assert md(e) == {}
    assert e.orders_sent == [("cancel", {"order_id": "s1", "symbol": "B", "strategy": "t,u"})]


def test_flatten_md_the_time_left_is_counted_from_the_flatten_start():
    budget = FLATTEN_BUDGET_S - CLOSE_MAX_S
    # started at 100 s: a cancel is waited for
    v = Venue({"B": 10}, [{"id": "s1", "symbol": "B", "status": "new"}], lag=1)
    e = FEngine(sleeves={("t", "B"): 10}, venue=v, clock=[100.0])
    failed = {}
    e._flatten_md("drawdown", failed, 100.0)
    assert failed == {} and e.slept == [CANCEL_POLL_S]
    # exactly at the edge: the sale is still tried, but there is no time left to wait for a cancel
    v = Venue({"B": 10}, [{"id": "s1", "symbol": "B", "status": "new"}], lag=1)
    e = FEngine(sleeves={("t", "B"): 10}, venue=v, clock=[budget])
    assert md(e) == {"B": "B: waiting for 1 cancel(s) before the sale"} and e.slept == []


def test_flatten_md_the_cancel_wait_ends_at_the_budget_less_the_close():
    v = Venue({"B": 10}, [{"id": "s1", "symbol": "B", "status": "new"}], lag=99)
    clock = [0.0]
    e = FEngine(sleeves={("t", "B"): 10}, venue=v, clock=clock)
    e.sleep = lambda s: (e.slept.append(s), clock.__setitem__(0, clock[0] + 4.0))
    assert md(e) == {"B": "B: waiting for 1 cancel(s) before the sale"}
    assert len(e.slept) == 6  # 0, 4, ..., 20 s are under the 22 s left; at 24 s it stops


# ------------------------------------------------------------------ #546 sixth pass: _rebuild_md_exits, _sync_md_exits
def test_rebuild_an_intent_the_venue_never_got_does_not_stop_the_next():
    j = Journal([("md_exit_intent", {"coid": "kbfl-1", "run_id": RID, "keys": []}),
                 ("md_exit_intent", {"coid": "kbfl-2", "run_id": RID, "keys": [[["t", "B"], 3]], "reason": "r"})])
    e = Engine(journal=j, broker=SimpleNamespace(
        order_by_client_id=lambda c: None if c == "kbfl-1" else {"id": "o2", "client_order_id": c}))
    e._rebuild_md_exits()
    assert set(e._md_exits) == {"o2"}


def test_rebuild_does_not_look_up_a_direct_sale_already_journalled_or_found():
    asked = []

    def by_coid(c):
        asked.append(c)
        return {"id": "o2", "client_order_id": c}

    intent = {"action": "sell", "run_id": RID, "strategy": "t", "symbol": "B", "qty": 3}
    j = Journal([("md_exit", {"order_id": "o1", "coid": "kbfl-1", "run_id": RID, "keys": [], "reason": "r"}),
                 ("intent", {**intent, "coid": "kbfl-1"}), ("intent", {**intent, "coid": "kbfl-2"}),
                 ("intent", {**intent, "coid": "kbfl-2"})])
    e = Engine(journal=j, broker=SimpleNamespace(order_by_client_id=by_coid))
    e._rebuild_md_exits()
    assert asked == ["kbfl-2"] and set(e._md_exits) == {"o1", "o2"}


def test_sync_a_manager_sale_without_its_manager_does_not_stop_the_others():
    e = Engine(om=OM({"c2": om_rec()}))
    held(e, "c1", rid=None)  # no run: no manager for it
    held(e, "c2")
    e._sync_md_exits()
    assert set(e._md_exits) == {"c1"} and [b["coid"] for b in e.journal.of("md_exit_done")] == ["c2"]


def test_sync_a_manager_sale_waits_while_a_reported_fill_is_not_booked_and_goes_on():
    e = Engine(om=OM({"c1": om_rec(cum=5.0, booked=4.0), "c2": om_rec(order_id="o2")}))
    held(e, "c1")
    held(e, "c2")
    e._sync_md_exits()
    assert set(e._md_exits) == {"c1"} and [b["coid"] for b in e.journal.of("md_exit_done")] == ["c2"]


def test_sync_a_manager_sale_within_a_hair_of_its_booking_is_closed():
    e = Engine(om=OM({"c1": om_rec(state="canceled", cum=1e-9, booked=0.0)}))
    held(e, "c1")
    e._sync_md_exits()
    assert e._md_exits == {} and e.store.events == []  # nothing booked: no sale to announce


def test_sync_a_manager_sale_of_one_share_is_announced_and_a_hair_is_not():
    e = Engine(om=OM({"c1": om_rec(cum=1.0, booked=1.0), "c2": om_rec(state="canceled", cum=1e-9, booked=1e-9)}))
    held(e, "c1")
    held(e, "c2")
    e._sync_md_exits()
    assert [(k, b["coid"], b["qty"]) for k, b, _ in e.store.events] == [("multi_day_sold", "c1", 1.0)]


def test_sync_a_direct_sale_is_read_by_its_order_id_and_its_fee_asked_with_its_times():
    asked, fees = [], []
    orders = {"o1": {"status": "filled", "filled_avg_price": "nan", "filled_at": "x"},
              "o2": {"status": "filled", "filled_avg_price": "10", "filled_at": "t2", "created_at": "c2",
                     "client_order_id": "kbfl-2"},
              "o3": {"status": "filled", "filled_avg_price": "10", "filled_at": "t3", "submitted_at": "s3",
                     "created_at": "c3", "client_order_id": "kbfl-3"}}

    def order(oid):
        asked.append(oid)
        return orders[oid]

    e = Engine(broker=SimpleNamespace(order=order))
    e._venue_fees = lambda oid, ts, submitted: fees.append((oid, ts, submitted)) or 0.0
    for oid in ("o1", "o2", "o3"):
        direct(e, oid=oid)
    e._sync_md_exits()
    assert asked == ["o1", "o2", "o3"]
    assert "o1" in e._md_exits and "o2" not in e._md_exits  # a bad price does not stop the others
    assert fees == [("o2", "t2", "c2"), ("o3", "t3", "s3")]


def test_sync_a_direct_sale_without_a_run_asks_no_fee():
    fees = []
    order = {"status": "filled", "filled_avg_price": "100.5", "filled_at": "x", "client_order_id": "kbfl-1"}
    e = Engine(broker=SimpleNamespace(order=lambda oid: order))
    e._venue_fees = lambda *a: fees.append(a) or 0.0
    direct(e, rid=None)
    e._sync_md_exits()
    assert fees == [] and e.booked == []


def test_md_exit_submit_names_the_session_by_new_york_time(monkeypatch):
    monkeypatch.setenv("TZ", "Asia/Tokyo")
    time.tzset()
    try:
        e = Engine()
        e.now = lambda: datetime(2026, 8, 4, 1, 30, tzinfo=UTC)  # 21:30 New York, 3 Aug; 10:30 Tokyo, 4 Aug
        e._md_exit_submit("B", [(("t", "B"), 2.0)], "drawdown", RID)
        assert e.om.submitted[0][1]["session"] == "2026-08-03"
    finally:
        monkeypatch.undo()
        time.tzset()
