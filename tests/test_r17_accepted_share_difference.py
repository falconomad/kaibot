"""R17-QA-4 (audit loop, round 17): the owner accepted a share difference (#439: "Accept the difference and resume
buys"; docs/ops/ledger.md: "the same difference stays accepted"), the reconciliation was ok, and the drift check, which
knew no accept, kept `halted: drift` and raised it again every session: the buys due never went out.

The drift check now takes an accepted share difference as explained while its accept is in force, by the reconciler's
own rule (#179: this stock, exactly this amount, until a start or a session start finds it healed or changed), and the
halt raised before the accept ends with it, once. Everything here runs on the engine's own reconciliation inputs: the
difference is made at the venue."""

from __future__ import annotations

from datetime import timedelta

import pytest
from fakes import FakeStore
from hypothesis import given, settings
from hypothesis import strategies as st
from test_corporate_actions_engine import Held, SellsB, _rule
from test_failsafe_drills import DAY1, DAY2, MD, QTY, _open

from kaibot.broker.protocol import BrokerError
from kaibot.engine import reconcile
from kaibot.engine.core import Engine
from kaibot.engine.core_common import CLEAN_TICKS_TO_CLEAR
from kaibot.engine.journal import Journal
from kaibot.engine.ledger import Sleeve
from kaibot.engine.reconcile import Reconciler

DAY3 = "2026-08-05"


class Two(Held):
    """10 shares of A held since DAY1 (the rule's decision of DAY1: buy B, sent on DAY2 at 15:50)."""

    def __init__(self, tmp_path, monkeypatch, sym="A", qty=10):
        super().__init__(tmp_path, monkeypatch, None)
        self.sym, self.qty = sym, qty
        self.ticks(self.open1, 0, 30)
        px = float(self.eng.market.last_close(sym))
        self.broker.pos[sym] = {"qty": qty, "avg_entry_price": px}
        self.eng._book("fill", {"run_id": self.rid, "strategy": MD, "symbol": sym, "side": "buy", "qty": float(qty),
                                "px": px, "fees": 0.0, "coid": f"kb{self.rid}-{MD}-{sym}-20260803-buy-1",
                                "session": DAY1})
        self.ticks(self.open1, 30, 390)
        self.after_close(self.open1)

    def venue(self, extra, sym=None):
        """The venue holds `extra` shares more than the books."""
        s = sym or self.sym
        have = self.books(s)
        if have + extra:
            self.broker.pos[s] = {"qty": have + extra, "avg_entry_price": 90.0}
        else:
            self.broker.pos.pop(s, None)

    def books(self, sym):
        return self.eng.ledger.book(self.rid).qty_by_symbol().get(sym, 0.0)

    def accept(self, key="k-accept"):
        """The phone: what the heartbeat shows, sent back by `kb_command`, applied by the engine."""
        shown = [{"kind": d["kind"], "symbol": d["symbol"], "offset": d["offset"]}
                 for d in self.eng._daily_status({})["reconcile"].get("diffs", []) if d["offset"] is not None]
        self.store.insert("command", {"kind": "accept_reconcile", "payload": {"reason": "a gift", "shown": shown},
                                      "idempotency_key": key, "applied_at": None})
        self.eng.apply_commands()

    def said(self, kind):
        return [e["payload"] for e in self.store.tables["event"] if e["type"] == kind]

    def cleared(self):
        return [p for p in self.said("halt_cleared") if p["kind"] == "drift"]

    def halts(self):
        return [h for h in self.store.tables.get("halt", []) if h["kind"] == "drift"]

    def buys(self):
        return [(o["symbol"], o["status"]) for o in self.md_orders() if o["side"] == "buy"]

    def session3(self):
        """The night, and the engine's own start of the next session."""
        self.clock.t = _open(DAY3) + timedelta(minutes=1, seconds=7)
        self.eng._start_day(self.clock())


@pytest.mark.parametrize("extra", [2, -2, 0.25])
def test_the_accept_on_the_phone_ends_the_drift_halt_at_once_and_the_buy_due_goes_out(tmp_path, monkeypatch, extra):
    a = Two(tmp_path, monkeypatch)
    a.venue(extra)
    a.ticks(a.open2, 0, 5)
    assert a.eng.kill == "drift" and len(a.halts()) == 1
    a.accept()
    assert a.eng.kill is None and a.eng.entry_block() is None, "the page promises that buys start again"
    (c,) = a.cleared()
    assert c == {"kind": "drift", "day": DAY2, "why": "the owner accepted the share difference", "accepted": ["A"]}
    a.ticks(a.open2, 5, 390)
    assert a.buys() == [("B", "filled")] and len(a.cleared()) == 1 == len(a.halts())
    # (A is not in the daily prices of this rig, so its shares are sold at the close: the run's, not the others)
    assert float((a.broker.pos.get("A") or {}).get("qty") or 0) - a.books("A") == extra


def test_without_the_accept_nothing_is_bought(tmp_path, monkeypatch):
    a = Two(tmp_path, monkeypatch)
    a.venue(2)
    a.ticks(a.open2, 0, 390)
    assert a.eng.kill == "drift" and a.buys() == [] and not a.cleared()


def test_the_command_line_accept_is_seen_at_the_next_check_of_the_same_session(tmp_path, monkeypatch, capsys):
    a = Two(tmp_path, monkeypatch)
    a.venue(2)
    a.ticks(a.open2, 0, 5)
    other = Journal(a.jpath)  # another process, on the same file
    assert reconcile.main(["--accept", "a gift"], journal=other) == 0
    other.close()
    a.ticks(a.open2, 5, 17)  # the reconciliation is made again every 15 minutes while it differs
    assert a.eng.kill is None and a.eng.entry_block() is None and len(a.cleared()) == 1
    a.ticks(a.open2, 17, 390)
    assert a.buys() == [("B", "filled")] and len(a.cleared()) == 1 == len(a.halts())


def test_a_changed_amount_drifts_and_going_back_does_not_end_that_halt(tmp_path, monkeypatch):
    a = Two(tmp_path, monkeypatch)
    a.venue(2)
    a.ticks(a.open2, 0, 5)
    a.accept()
    a.venue(3)
    a.ticks(a.open2, 5, 6)
    assert a.eng.kill is None  # one minute is no drift, as ever
    a.ticks(a.open2, 6, 7)
    assert a.eng.kill == "drift" and len(a.halts()) == 2
    a.venue(2)  # the accepted amount again: the accept of before does not answer the halt raised after it
    a.ticks(a.open2, 7, 390)
    assert a.eng.kill == "drift" and len(a.cleared()) == 1 and a.buys() == []


def test_another_stock_drifts_and_keeps_the_halt(tmp_path, monkeypatch):
    a = Two(tmp_path, monkeypatch)
    a.venue(2)
    a.ticks(a.open2, 0, 5)
    a.broker.pos["XLK"] = {"qty": 2, "avg_entry_price": 90.0}  # after the screen was drawn; the same amount
    a.accept()
    assert a.eng.kill == "drift" and not a.cleared() and a.eng.recon.last.diffs, "all or nothing (#493)"
    a.accept("k-2")  # both are accepted now
    assert a.eng.recon.last.ok and a.eng.kill is None
    a.broker.pos["SPY"] = {"qty": 2, "avg_entry_price": 90.0}
    a.ticks(a.open2, 5, 7)
    assert a.eng.kill == "drift" and [d["diffs"] for d in a.said("halt") if d["kind"] == "drift"][-1].keys() == {"SPY"}


def test_an_accept_that_ended_covers_nothing_and_one_that_stands_covers_the_next_session(tmp_path, monkeypatch):
    a = held_b(tmp_path, monkeypatch, 2, sells=False)
    a.ticks(a.open2, 5, 390)
    a.after_close(a.open2)
    a.session3()
    assert a.eng.recon.last.ok and a.eng.entry_block() is None and not a.said("reconcile_expired")
    for _ in range(3):
        a.eng._check_drift()
    assert a.eng.kill is None and len(a.halts()) == 1
    a.venue(0)
    a.eng._startup_reconcile("session_start")  # healed: the accept ends (#179)
    assert a.said("reconcile_expired")
    a.venue(2)
    for _ in range(2):
        a.eng._check_drift()
    assert a.eng.kill == "drift" and len(a.halts()) == 2


def test_a_restart_and_an_accept_made_while_the_engine_is_off(tmp_path, monkeypatch, capsys):
    a = Two(tmp_path, monkeypatch)
    a.venue(2)
    a.ticks(a.open2, 0, 5)
    a.eng.journal.close()
    off = Journal(a.jpath)
    assert reconcile.main(["--accept", "a gift"], journal=off) == 0
    a.eng.journal = off
    a.restart()
    a.ticks(a.open2, 5, 20)
    assert a.eng.kill is None and a.eng.entry_block() is None and len(a.halts()) == 1
    a.restart()
    a.ticks(a.open2, 20, 390)
    assert a.eng.kill is None and a.buys() == [("B", "filled")] and len(a.halts()) == 1


def test_a_split_of_the_stock_changes_the_amount_and_it_is_asked_again(tmp_path, monkeypatch):
    """2-for-1 after the accept of 2: the books hold 20, the venue 24: 4 is not what was accepted."""
    a = Two(tmp_path, monkeypatch)
    a.venue(2)
    a.ticks(a.open2, 0, 5)
    a.accept()
    a.eng._book("split", {"run_id": a.rid, "symbol": "A", "ratio": 2.0, "ex_date": DAY2, "ref": f"split:A:{DAY2}:2"})
    a.broker.pos["A"]["qty"] = 24
    a.ticks(a.open2, 5, 8)
    assert a.books("A") == 20 and a.eng.kill == "drift"
    a.eng._startup_reconcile("session_start")
    (x,) = a.said("reconcile_expired")
    assert x["offsets"] == [{"kind": "quantity", "symbol": "A", "offset": 2.0}]
    a.accept("k-2")
    assert a.eng.kill is None and len(a.cleared()) == 2
    a.ticks(a.open2, 8, 390)
    assert a.buys() == [("B", "filled")] and len(a.halts()) == 2


def test_a_split_the_paper_account_did_not_apply_is_never_covered_by_an_accept(tmp_path, monkeypatch):
    """The accept of -20 (the venue showed none) and then a booked 2-for-1 that makes the same number: the
    reconciliation names it `split_not_applied_at_venue`, which cannot be accepted, and holds the stock's buys."""
    a = Two(tmp_path, monkeypatch, qty=20)
    a.venue(-20)
    a.ticks(a.open2, 0, 5)
    a.accept()
    assert a.eng.kill is None
    a.eng._book("split", {"run_id": a.rid, "symbol": "A", "ratio": 2.0, "ex_date": DAY2, "ref": f"split:A:{DAY2}:2"})
    a.broker.pos["A"] = {"qty": 20, "avg_entry_price": 90.0}
    a.ticks(a.open2, 5, 9)
    (d,) = a.eng.recon.last.diffs
    assert d.kind == reconcile.SPLIT_UNAPPLIED and a.eng.recon.allows("A", "buy") and a.eng.kill is None


# ---------------------------------------------------------------- what is sold with an accepted difference

def held_b(tmp_path, monkeypatch, extra, sells=True):
    if not sells:  # the rule wants B and has it
        a = Two(tmp_path, monkeypatch, sym="B", qty=QTY)
    else:
        a = object.__new__(Two)
        Held.__init__(a, tmp_path, monkeypatch, None)
        a.sym, a.qty = "B", QTY
        _rule(a, SellsB())
        a.hold()
    a.venue(extra)
    a.ticks(a.open2, 0, 5)
    assert a.eng.kill == "drift"
    a.accept()
    assert a.eng.kill is None
    return a


def sold(a):
    return sum(float(o["filled_qty"]) for o in a.broker.orders.values()
               if o["symbol"] == "B" and o["side"] == "sell" and o["status"] == "filled")


@pytest.mark.parametrize("extra, out, left, books", [(2, QTY, 2, 0)])
def test_a_sale_due_sells_the_runs_shares_that_are_there_and_no_other(tmp_path, monkeypatch, extra, out, left, books):
    a = held_b(tmp_path, monkeypatch, extra)
    a.ticks(a.open2, 5, 390)
    assert sold(a) == out and a.books("B") == books
    assert float((a.broker.pos.get("B") or {}).get("qty") or 0) == left
    assert not a.said("multi_day_sale_refused") and a.eng.kill is None
    assert a.eng.recon.check("test").ok, "what is left is the accepted difference, no more"


@pytest.mark.parametrize("extra, out, left", [(2, QTY, 2), (-2, QTY - 2, 0)])
def test_sell_everything_and_the_end_line_sell_the_runs_shares_that_are_there(tmp_path, monkeypatch, extra, out, left):
    a = held_b(tmp_path, monkeypatch, extra, sells=False)
    a.store.insert("command", {"kind": "flatten_and_stop", "payload": {}, "idempotency_key": "k9",
                               "applied_at": None})
    a.eng.apply_commands()
    a.ticks(a.open2, 5, 8)
    a.eng.apply_commands()
    assert a.store.tables["run"][0]["status"] == "stopped" and sold(a) == out
    assert float((a.broker.pos.get("B") or {}).get("qty") or 0) == left


@pytest.mark.parametrize("extra, out, left", [(2, QTY, 2), (-2, QTY - 2, 0)])
def test_the_book_end_sells_the_runs_shares_that_are_there(tmp_path, monkeypatch, extra, out, left):
    a = held_b(tmp_path, monkeypatch, extra, sells=False)
    for _ in range(3):
        a.eng._flatten_md("book_drawdown", {}, a.eng.monotonic())
        a.ticks(a.open2, 5, 6)
    assert sold(a) == out and float((a.broker.pos.get("B") or {}).get("qty") or 0) == left


@pytest.mark.parametrize("extra, stop", [(2, QTY), (-2, QTY - 2)])
def test_the_emergency_stop_covers_the_runs_shares_that_are_there(tmp_path, monkeypatch, extra, stop):
    a = held_b(tmp_path, monkeypatch, extra, sells=False)
    a.eng.daily.stops.ensure({(MD, "B"): float(QTY)}, {(MD, "B"): 50.0}, a.clock(), DAY2)
    (o,) = a.stop_b()
    assert float(o["qty"]) == stop


def test_a_new_run_starts_with_the_accept_in_force_and_the_account_guard_still_holds_it(tmp_path, monkeypatch):
    """The 2 shares nobody of the run bought stay at the venue: no drift, and nothing sells them. The account guard
    (docs/ops/failsafe.md: anything but the run's stocks blocks entries) is another hold and stays."""
    a = held_b(tmp_path, monkeypatch, 2, sells=False)
    a.store.insert("command", {"kind": "new_run", "payload": {"amount_usd": 8000, "level": "balanced"},
                               "idempotency_key": "k8", "applied_at": None})
    a.eng.apply_commands()
    a.ticks(a.open2, 5, 8)
    a.eng.apply_commands()
    assert a.eng.run["id"] != a.rid and sold(a) == QTY
    a.ticks(a.open2, 8, 30)
    assert a.eng.kill is None and a.eng.recon.last.ok and float(a.broker.pos["B"]["qty"]) == 2
    assert a.eng.entry_block() == "account not clean"
    a.venue(3)
    a.broker.pos["B"]["qty"] = 3
    a.ticks(a.open2, 30, 33)
    assert a.eng.kill == "drift"


# ---------------------------------------------------------------- another halt behind the drift halt

@pytest.mark.parametrize("kind", ["broker_rejects", "llm_budget", "engine_errors"])
def test_another_halt_asked_for_while_the_drift_halt_was_in_force_holds_after_it(tmp_path, monkeypatch, kind):
    a = Two(tmp_path, monkeypatch)
    a.venue(2)
    a.ticks(a.open2, 0, 5)
    a.eng._halt_entries(kind, "its own reason")
    assert a.eng.kill == "drift"
    a.accept()
    assert a.eng.kill == kind and len(a.cleared()) == 1


def _writes_fail(a, monkeypatch, *kinds):
    """The store refuses the events of these kinds (and rows of these tables)."""
    event, insert = a.store.event, a.store.insert

    def refuse(what, real):
        def call(name, *args, **kw):
            if name in kinds:
                raise RuntimeError(f"no {what} {name}")
            return real(name, *args, **kw)
        return call
    monkeypatch.setattr(a.store, "event", refuse("event", event))
    monkeypatch.setattr(a.store, "insert", refuse("row", insert))


@pytest.mark.parametrize("fails", [("halt_cleared",), ("halt",), ("halt_cleared", "halt")])
@pytest.mark.parametrize("road", ["accept", "corporate action"])
@pytest.mark.parametrize("first", [None, "engine_errors"])
def test_a_store_write_that_fails_while_the_drift_halt_ends_loses_no_hidden_halt(tmp_path, monkeypatch, fails, road,
                                                                                 first):
    """Round 18, must fix: the hidden halts were forgotten before `halt_cleared` was written; when that write failed
    the refused orders' halt was gone and a buy went out."""
    a = Two(tmp_path, monkeypatch)
    if first:
        a.eng._halt_entries(first, "3 loop errors in a row")
    a.venue(2)
    a.ticks(a.open2, 0, 3)
    assert a.eng.kill == "drift"
    a.eng._halt_entries("broker_rejects", "its own reason")
    with monkeypatch.context() as m:
        _writes_fail(a, m, *fails)
        if road == "accept":
            a.accept()
        else:
            with pytest.raises(RuntimeError):
                a.eng._lift_drift("a late corporate action was adopted")
    assert a.eng.kill == "broker_rejects" and a.eng._drift_hid == {}
    if road == "accept" and not first:
        a.ticks(a.open2, 3, 390)
        assert a.eng.kill == "broker_rejects" and a.buys() == []


def test_a_hidden_halt_that_cannot_be_set_keeps_the_drift_halt_in_its_place(tmp_path, monkeypatch):
    a = Two(tmp_path, monkeypatch)
    a.venue(2)
    a.ticks(a.open2, 0, 5)
    a.eng._halt_entries("calendar_stale", "its own reason")
    with monkeypatch.context() as m:
        m.setattr(a.eng, "profile_nets_off", lambda: 1 / 0)
        a.accept()
    assert a.eng.kill == "drift" and list(a.eng._drift_hid) == ["calendar_stale"]
    a.ticks(a.open2, 5, 7)
    assert a.eng.kill == "calendar_stale" and a.eng._drift_hid == {}


def test_loop_errors_that_ended_behind_the_drift_halt_do_not_come_back(tmp_path, monkeypatch):
    a = Two(tmp_path, monkeypatch)
    a.eng._halt_entries("engine_errors", "3 loop errors in a row")
    a.venue(2)
    a.ticks(a.open2, 0, 5)
    assert a.eng.kill == "drift"
    for _ in range(CLEAN_TICKS_TO_CLEAR):
        a.eng.on_tick_ok()
    a.accept()
    assert a.eng.kill is None


def test_loop_errors_that_come_back_from_behind_the_drift_halt_need_all_their_clean_ticks(tmp_path, monkeypatch):
    """Round 18, second person: the halt began with failed reads (one clean tick in the send window ends it), then the
    drift halt took over and real errors came. After the accept it ended after one clean tick instead of five."""
    a = Two(tmp_path, monkeypatch)
    monkeypatch.setattr(a.eng, "_in_send_window", lambda: True)
    for _ in range(3):
        a.eng.on_tick_error(BrokerError(503, "service unavailable"))
    assert a.eng.kill == "engine_errors" and a.eng._kill_reads
    a.venue(2)
    a.ticks(a.open2, 0, 5)
    assert a.eng.kill == "drift"
    for _ in range(3):
        a.eng.on_tick_error(ValueError("a real fault"))
    a.accept()
    for _ in range(CLEAN_TICKS_TO_CLEAR - 1):
        assert a.eng.kill == "engine_errors"
        a.eng.on_tick_ok()
    assert a.eng.kill == "engine_errors"
    a.eng.on_tick_ok()
    assert a.eng.kill is None


# ---------------------------------------------------------------- properties: random accepts, heals and changes

SYMS = ("B", "C", "Z")  # Z: the run holds none of it
BOOKS = {"B": 40.0, "C": 7.5}


class Small:
    """The engine's real drift check, halts and reconciler on a journal of its own; the venue is a dict."""

    def __init__(self):
        self.off = dict.fromkeys(SYMS, 0.0)
        self.store = FakeStore()
        e = self.eng = Engine(self, None, self.store, {}, set(), journal=Journal())
        e._md_sleeves = lambda *a: {(MD, s): Sleeve(MD, s, q, q, DAY1) for s, q in BOOKS.items()}
        e.recon = Reconciler(lambda: {"ledger_qty": BOOKS, "broker_positions": self.positions()}, e.journal)

    def positions(self):
        return {s: {"qty": str(BOOKS.get(s, 0) + o)} for s, o in self.off.items() if BOOKS.get(s, 0) + o}

    def events(self, kind):
        return sum(e["type"] == kind for e in self.store.tables.get("event", []))


STEP = st.one_of(
    st.tuples(st.just("venue"), st.sampled_from(SYMS), st.sampled_from([0.0, 1.0, 2.0, 0.25, 3.0])),
    st.tuples(st.just("venue"), st.sampled_from(SYMS[:2]), st.sampled_from([-1.0, -2.0])),
    st.just(("tick",)), st.just(("tick",)), st.just(("tick",)), st.just(("accept",)), st.just(("accept",)),
    st.just(("recheck",)), st.just(("session",)))


@settings(max_examples=400, deadline=None)
@given(st.lists(STEP, max_size=40))
def test_only_an_accept_in_force_explains_a_difference_and_only_a_later_accept_ends_the_halt(steps):
    w = Small()
    e = w.eng
    acc: dict = {}  # the model: what is accepted now, by #179's rule
    prev: dict = {}  # what differed unexplained at the last tick
    stands: dict = {}  # the stocks the halt stands on -> accepted again since they drifted?
    for step in steps:
        kill, cleared = e.kill, w.events("halt_cleared")
        open_ = {s: o for s, o in w.off.items() if o and acc.get(s) != o}
        if step[0] == "venue":
            w.off[step[1]] = step[2]
        elif step[0] == "accept":
            e.recon.check("recheck")
            if open_:
                e._accept_reconcile({"reason": "seen", "shown": [
                    {"kind": "quantity", "symbol": s, "offset": o} for s, o in open_.items()]})
                acc.update(open_)
                ends = any(s in open_ for s in stands) and all(s in open_ or not w.off[s] for s in stands)
                assert e.kill == (None if ends else kill)
                stands = {} if ends else {s: s in open_ or was for s, was in stands.items()}
                assert w.events("halt_cleared") == cleared + (ends and kill is not None)
                prev = {} if ends else prev
        elif step[0] == "recheck":
            e.recon.check("recheck")
        elif step[0] == "session":
            e.recon.check("session_start")
            acc = {s: o for s, o in acc.items() if w.off[s] == o}
        else:
            e._check_drift()
            same = {s for s, o in open_.items() if prev.get(s) == o}
            if same:
                assert e.kill == "drift", "a difference no accept explains, seen twice"
                stands = {**(stands if kill else {}), **dict.fromkeys(same, False)}
            elif kill is None:
                assert e.kill is None, "an accepted difference is no drift"
            elif e.kill is None:
                assert not open_ and any(stands.values()), "the halt ends only with an accept made after it"
                stands = {}
            prev = open_
        assert e.recon.accepted == {("quantity", s): o for s, o in acc.items()}
        if step[0] != "accept" and step[0] != "tick":
            assert (e.kill, w.events("halt_cleared")) == (kill, cleared)
