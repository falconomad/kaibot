"""Audit 6: a new run trades nothing the old run decided, ends the old run by the checks of "Flatten and stop", and
every fill is booked to the run whose client order id sent it. Written before the fix (each test failed on e164991c).

- E16-1 (#1530): `decision`, `_decision_for`, `_send_entry` and `_pending` matched rule and session only, so a new
  run sized the old run's decision (case a) or sent the old run's journalled plan (case b) under its own id.
- E26-1 (#1533): `new_run` ended the old run when no position, sleeve or flatten sale was left, with orders still
  working or fills not booked, and cancelled nothing; a waiting "Flatten and stop" could then stop the new run.
- E16-6 (#1590): a fill of an old run's order read by the new run's order manager was booked to the new run.
- E46-2 (#1546): the cash check of a new run counted the old run's unpaid dividend (and then its payment).

Harness: tests/unit/test_live_daily.py (the repo's live daily path on SimBroker), as the auditor's repros
(/home/claude/work/audit6/e1_scratch/t2.py, t3.py, scratch_E2/t1.py, scratch_E4/t3.py)."""

from __future__ import annotations

import pathlib
from datetime import UTC, datetime, time
from types import SimpleNamespace

import pytest
from test_live_daily import EQ0, I0, POL, RID, Harness, _at
from test_m9_flatten_unbooked import _engine, _rec

from kaibot.broker.protocol import OrderRequest
from kaibot.engine import core, reconcile
from kaibot.engine import daily_report as dr
from kaibot.engine import live_daily as ld
from kaibot.engine.daily import DailyData, momentum_limits
from kaibot.engine.dividends import receivable
from kaibot.engine.journal import Journal
from kaibot.engine.ledger import LEDGER_KINDS, Ledger
from kaibot.engine.orders import OrderManager, St, run_of
from kaibot.strategies import momentum as mom

NEW = RID + 1


@pytest.fixture(scope="module")
def data() -> DailyData:
    m, _ = dr.load_fixture(dr.FIXTURE)
    return DailyData.from_market(m)


def _harness(data, tmp_path) -> tuple:
    s = mom.VERSIONS["trend_momentum"]
    h = Harness(data, s, ld.live_builder(s, momentum_limits(s, POL, 100.0)), pathlib.Path(tmp_path))
    return s, h


def _session(h, i) -> None:
    day = h.d.day(i)
    h.account.recon.check("session_start")
    h.clock.set(_at(day, time(9, 30)))
    h.broker.advance(_at(day, time(9, 30)))
    h.clock.set(_at(day, time(15, 50)))
    h.live.sync()
    h.live.send(day)
    h.clock.set(_at(day, time(15, 59)))
    h.broker.advance(_at(day, time(15, 59)))
    h.clock.set(_at(day, time(16, 30)))
    h.live.sync()
    mk = h.mark(i)
    h.account.ledger.apply("mark", mk)
    h.journal.append("mark", mk)
    h.live.after_close(day)


BUY_DAY = I0 + 2  # the fill session of the fixture's first decision with a target list (decision days are sparse)


def _to_buy_day(h):
    h.live.after_close(h.d.day(I0 - 1))
    for i in range(I0, BUY_DAY):
        _session(h, i)
    return h.d.day(BUY_DAY)


def _start_new_run(h, monkeypatch) -> None:
    """The owner's new run on the same journal and process (the old book is flat: run 2 holds nothing)."""
    h.journal.append("run", {"run_id": NEW, "amount": EQ0})
    h.account.ledger = Ledger.fold(h.journal.entries(kinds=LEDGER_KINDS))
    monkeypatch.setattr(h.account, "run_id", lambda: NEW)
    monkeypatch.setattr(type(h.account), "book", property(lambda self: self.ledger.book(NEW)))
    monkeypatch.setattr(h.account, "allows", lambda *a, **k: None)  # a clean account after the flatten


def _new_orders(h) -> list[dict]:
    return [o for o in h.broker.orders.values() if str(o.get("client_order_id", "")).startswith(f"kb{NEW}-")]


def _assert_only_own(h, s, day) -> None:
    """Every order run 2 sent comes from a plan run 2 journalled, sized from a decision run 2 took."""
    plan = h.live._send_entry(s.name, day)
    assert plan is not None and plan["run_id"] == NEW
    dec = h.live._decision_for(s.name, day)
    assert dec is not None and dec["run_id"] == NEW
    sends = [b for b in h.live._entries("md_send") if b.get("session") == str(day) and b.get("run_id") == NEW]
    assert len(sends) == 1
    want = {str(x[0]) for x in plan["targets"]}
    assert {o["symbol"] for o in _new_orders(h)} <= want
    st = h.live.standing(s.name, None, NEW)
    assert st is not None and st.decision["run_id"] == NEW


def test_E16_1_a_new_run_never_sends_the_old_runs_journalled_plan(data, tmp_path, monkeypatch):
    """Case (b): run 1 journalled `md_send` at 15:50 and its send stays open (every buy blocked this tick). At 15:52
    the owner's new run starts: it must not send run 1's share counts as its own `kb2-` orders."""
    s, h = _harness(data, tmp_path)
    day = _to_buy_day(h)
    h.account.recon.check("session_start")
    h.clock.set(_at(day, time(9, 30)))
    h.broker.advance(_at(day, time(9, 30)))
    h.clock.set(_at(day, time(15, 50)))
    h.live.sync()
    monkeypatch.setattr(h.account, "entry_block", lambda: "test: entries blocked")
    h.live.send(day)
    old = h.live._send_entry(s.name, day)
    assert old is not None and old["run_id"] == RID and any(int(q) > 0 for _, q, _, _ in old["targets"])
    assert h.live._send_entry(s.name, day, "md_sent") is None  # run 1's send is still open
    old_targets = [tuple(x) for x in old["targets"]]

    monkeypatch.setattr(h.account, "entry_block", lambda: None)
    _start_new_run(h, monkeypatch)
    h.clock.set(_at(day, time(15, 52)))
    h.live.sync()
    h.live.send(day)
    _assert_only_own(h, s, day)
    plan = h.live._send_entry(s.name, day)
    assert plan is not old and plan.get("decided") is not None
    assert h.live._decision_for(s.name, day).get("late") is True  # run 2 decided for itself, during the session
    assert [b for b in h.live._entries("md_send") if b.get("run_id") == RID][-1]["targets"] == [list(t) for t in
                                                                                                 old_targets]


def test_E16_1_a_new_run_never_sizes_the_old_runs_decision(data, tmp_path, monkeypatch):
    """Case (a): run 1 decided after the close; the owner starts run 2 before the next 15:50. Run 2 does not size
    run 1's target list (decided against run 1's book): it takes its own decision, and `standing` sees it."""
    s, h = _harness(data, tmp_path)
    day = _to_buy_day(h)
    old = h.live._decision_for(s.name, day)
    assert old is not None and old["run_id"] == RID and old["target"] is not None
    _start_new_run(h, monkeypatch)
    assert h.live._decision_for(s.name, day) is None  # run 1's record is not run 2's
    assert h.live.decision(s.name, data.day(BUY_DAY - 1)) is None
    h.account.recon.check("session_start")
    h.clock.set(_at(day, time(15, 50)))
    h.live.sync()
    h.live.send(day)
    _assert_only_own(h, s, day)


def test_E16_1_the_old_runs_sent_mark_does_not_skip_the_new_run(data, tmp_path, monkeypatch):
    """Run 1 finished its send of the session (`md_sent`); a new run started later that day is not skipped for the
    day by run 1's mark, and its `_pending` sales never read run 1's plan."""
    s, h = _harness(data, tmp_path)
    day = _to_buy_day(h)
    h.account.recon.check("session_start")
    h.clock.set(_at(day, time(15, 50)))
    h.live.sync()
    h.live.send(day)
    assert h.live._send_entry(s.name, day, "md_sent")["run_id"] == RID
    _start_new_run(h, monkeypatch)
    assert h.live._send_entry(s.name, day, "md_sent") is None
    held = {sym: (1.0, None) for b in h.live._entries("md_send") for sym, *_ in b["targets"]}
    assert h.live._pending(s.name, data.day(BUY_DAY + 1), held) == {}  # the last plan is run 1's: nothing to sell again
    h.clock.set(_at(day, time(15, 53)))
    h.live.sync()
    assert s.name in h.live.send(day)
    _assert_only_own(h, s, day)


# ---------------------------------------------------------------- E16-6 / E26-1: a fill goes to its own run


class _Venue:
    def __init__(self):
        self.o, self.acts = {}, []

    def submit(self, r):
        o = {"id": "v1", "client_order_id": r.client_order_id, "symbol": r.symbol, "side": r.side, "qty": str(r.qty),
             "status": "accepted", "filled_qty": "0"}
        self.o["v1"] = o
        return o

    def order(self, i):
        return self.o[i]

    def order_by_client_id(self, c):
        return next((o for o in self.o.values() if o["client_order_id"] == c), None)

    def activities(self, after=None, types=None):
        return list(self.acts)

    def open_orders(self):
        return [o for o in self.o.values() if o["status"] == "accepted"]

    def positions(self):
        return {}


def test_E16_6_a_late_fill_is_booked_to_the_run_that_sent_the_order():
    """scratch_E2/t1.py: run 1's buy is accepted; the new run's order manager (same journal) reads its fill. It is
    the ledger's `fill` of run 1 (the run in the client id), and the fill handed to the caller says so."""
    now = lambda: datetime(2026, 12, 16, 20, 51, tzinfo=UTC)  # noqa: E731
    j, b = Journal(), _Venue()
    om1 = OrderManager(b, j, now, run_id=1)
    r = om1.submit(OrderRequest("AAPL", "buy", 100, "market", "day", "kb1-trend-AAPL-20261216-target-1"),
                   strategy="trend", purpose="target", session="2026-12-16")
    assert r.state is St.ACCEPTED
    got = []
    om2 = OrderManager(b, j, now, run_id=2, on_fill=lambda f, rec: got.append(f))
    b.o["v1"].update(status="filled", filled_qty="100", filled_avg_price="200")
    b.acts = [{"id": "a1", "activity_type": "FILL", "order_id": "v1", "symbol": "AAPL", "side": "buy", "qty": "100",
               "price": "200", "transaction_time": "2026-12-16T20:51:30Z"}]
    om2.sync()
    fills = [(body["run_id"], body["coid"]) for _, _, _, body in j.entries(kinds=("fill",))]
    assert fills == [(1, "kb1-trend-AAPL-20261216-target-1")]
    assert [f.run_id for f in got] == [1]
    assert run_of("kb12-x-Y-20261216-target-1") == "12" and run_of("kb-x-1") is None and run_of(None) is None


def test_E16_6_a_run_id_longer_than_the_client_ids_part_is_found_by_its_run_entry():
    """A client id keeps 12 characters of the run id (dst runs have 16 digits): the run is found by its `run`
    entry, and the manager's own run when the id is its own."""
    now = lambda: datetime(2026, 12, 16, 20, 51, tzinfo=UTC)  # noqa: E731
    j, b = Journal(), _Venue()
    old, new = 8593864487075842, 9593864487075842
    j.append("run", {"run_id": old, "amount": 1.0})
    j.append("run", {"run_id": new, "amount": 1.0})
    om1 = OrderManager(b, j, now, run_id=old)
    coid = om1.next_coid(old, "trend", "AAPL", "2026-12-16", "target")
    om1.submit(OrderRequest("AAPL", "buy", 100, "market", "day", coid), strategy="trend", purpose="target",
               session="2026-12-16")
    assert om1.fill_run(om1.orders[coid]) == old
    om2 = OrderManager(b, j, now, run_id=new)
    assert om2.fill_run(om2.orders[coid]) == old


@pytest.mark.parametrize("gap", [40, 20000])  # the same 12 digits, and others
@pytest.mark.parametrize("journalled", ["now", "before the run id was in the order's entry"])
def test_an_ended_runs_late_fill_is_never_the_new_runs(tmp_path, gap, journalled):
    """Audit loop 3: a live run id has 16 digits and the client id keeps 12, so the runs of one journal share them.
    The owner wrote the fill off and started a new run; then the activity came after all: it was booked to the new
    run. The order's entry names its run now; for an older entry the journal's `run` entries place it."""
    now = lambda: datetime(2026, 12, 16, 20, 51, tzinfo=UTC)  # noqa: E731
    j, b = Journal(tmp_path / "j.sqlite"), _Venue()
    first, old, new = j.id_base + 10, j.id_base + 40, j.id_base + 40 + gap
    for rid in (first, old):
        j.append("run", {"run_id": rid, "amount": 1.0})
    om1 = OrderManager(b, j, now, run_id=old)
    coid = om1.next_coid(old, "trend", "AAPL", "2026-12-16", "target")
    if journalled != "now":  # what the release before this one wrote
        write = j.append
        om1.journal = SimpleNamespace(append=lambda k, x: write(k, {a: v for a, v in x.items() if a != "run_id"}))
    om1.submit(OrderRequest("AAPL", "buy", 100, "market", "day", coid), strategy="trend", purpose="target",
               session="2026-12-16")
    (sent,) = [x for *_, x in j.entries(kinds=("om_intent",))]
    assert sent.get("run_id") == (old if journalled == "now" else None)
    j.append("run", {"run_id": new, "amount": 1.0})
    om2 = OrderManager(b, j, now, run_id=new)
    b.o["v1"].update(status="filled", filled_qty="100", filled_avg_price="200")
    b.acts = [{"id": "a1", "activity_type": "FILL", "order_id": "v1", "symbol": "AAPL", "side": "buy", "qty": "100",
               "price": "200", "transaction_time": "2026-12-16T20:51:30Z"}]
    om2.sync()
    assert [x["run_id"] for *_, x in j.entries(kinds=("fill",))] == [old]
    own = om2.next_coid(new, "trend", "MSFT", "2026-12-16", "target")
    assert om2.fill_run(om2.submit(OrderRequest("MSFT", "buy", 1, "market", "day", own), strategy="trend",
                                   purpose="target", session="2026-12-16")) == new


def test_E16_6_live_daily_books_an_old_runs_fill_into_the_old_runs_book(data, tmp_path, monkeypatch):
    """On the live daily path: run 1's 15:50 buys fill at the close; the new run starts before they are booked.
    The fills land in run 1's ledger book, never in run 2's."""
    s, h = _harness(data, tmp_path)
    day = _to_buy_day(h)
    h.account.recon.check("session_start")
    h.clock.set(_at(day, time(9, 30)))
    h.broker.advance(_at(day, time(9, 30)))
    h.clock.set(_at(day, time(15, 50)))
    h.live.sync()
    h.live.send(day)
    assert [o for o in h.broker.orders.values() if o["client_order_id"].startswith(f"kb{RID}-")]
    _start_new_run(h, monkeypatch)
    h.clock.set(_at(day, time(15, 59)))
    h.broker.advance(_at(day, time(15, 59)))
    h.clock.set(_at(day, time(16, 30)))
    h.live.sync()
    fills = [b for b in h.live._entries("fill") if b.get("session") == str(day)]
    assert fills and {f["run_id"] for f in fills} == {RID}
    assert h.account.ledger.book(RID).sleeves and not h.account.ledger.book(NEW).sleeves


# ---------------------------------------------------------------- E26-1: new_run ends the old run as a flatten does


def _cmd_engine(records, venue=None, run=True):
    e = _engine(records=records, venue=venue or {})
    e.run = {"id": 7} if run else None
    e.flattens = []
    e.waits = []
    e.flatten_all = lambda reason: e.flattens.append(reason)
    e._cmd_wait = lambda cid, kind, why: e.waits.append((cid, kind, why))
    e._market_open_now = lambda: False
    e._cmd_unbooked_aged = lambda cid, kind: None
    e._cmd_note = {}
    e._nothing_to_sell = lambda: core.Engine._nothing_to_sell(e)
    e._flatten_step = lambda cid, kind: core.Engine._flatten_step(e, cid, kind)  # E26-3 (#1746) split it out
    e._end_must_wait = lambda cid, kind: (False, None)  # seed 611082: no corporate action to book
    return e


@pytest.mark.parametrize("rec", [
    _rec("kb7-trend_momentum-B-20260803-buy-1", state=St.ACCEPTED, cum=0.0),  # a buy still working
    _rec("kb7-trend_momentum-B-20260803-buy-1"),  # filled at the venue, its fill not booked yet
    _rec("kb7-trend_momentum-B-20260803-sell-1", side="sell"),  # a finished sale, not booked yet (#591)
])
def test_E26_1_a_new_run_waits_for_the_old_runs_orders_as_flatten_and_stop_does(rec):
    e = _cmd_engine([rec])
    assert core.Engine._flat_for_command(e, {"id": "c1"}, "new_run") is False
    assert core.Engine._flat_for_command(e, {"id": "c2"}, "flatten_and_stop") is False
    assert [w[1] for w in e.waits] == ["new_run", "flatten_and_stop"]


def test_E26_1_a_new_run_on_a_flat_book_still_cancels_the_old_runs_working_orders_once():
    """Nothing to sell (a resting protective stop only): the flatten runs once, as for "Flatten and stop" (#207),
    so the old run's working orders are cancelled before it is ended."""
    e = _cmd_engine([_rec("kb7-trend_momentum-B-20260803-stop-1", side="sell", state=St.ACCEPTED, cum=0.0,
                          purpose="stop")])
    assert core.Engine._flat_for_command(e, {"id": "c1"}, "new_run") is True
    assert e.flattens == ["manual"]
    e = _cmd_engine([], run=False)  # no run to end: nothing to cancel, the new run starts at once
    assert core.Engine._flat_for_command(e, {"id": "c1"}, "new_run") is True and e.flattens == []


def test_E26_1_a_new_run_waits_behind_an_older_flatten_command_that_waits():
    """A "Flatten and stop" still waiting must not be applied to the new run later: the new run waits behind it."""
    from kaibot.engine.commands import Commands

    class Store:
        def __init__(self):
            self.rows = [{"id": 1, "kind": "flatten_and_stop", "payload": {}},
                         {"id": 2, "kind": "new_run", "payload": {"amount_usd": 8000, "level": "balanced"}}]
            self.applied = []

        def pending_commands(self):
            return list(self.rows)

        def mark_applied(self, cid, *a):
            self.applied.append(cid)

        def event(self, *a, **k):
            pass

    class E(Commands):
        def __init__(self):
            self.store, self.run, self.policies = Store(), {"id": 7}, {"balanced": object()}
            self.started, self.waits = [], []
            self._cmd_waiting = {}  # E26-3 (#1746): apply_commands ends with sell_waiting_flattens
            self._cmd_refused = {}  # no journal here: no refusal waits to be saved

        def _journal_intact(self, cause=None):
            pass

        def _flat_for_command(self, c, kind):
            return kind == "new_run"  # the flatten waits (an unbooked fill); the new run's own test would pass

        def _cmd_wait(self, cid, kind, why):
            self.waits.append((cid, kind))

        def _new_run(self, amount, level):
            self.started.append((amount, level))

        def _cmd_done(self, cid):
            pass

        def _rid(self):
            return 7

    e = E()
    e.apply_commands()
    assert e.started == [] and e.store.applied == [] and ("2", "new_run") in e.waits


# ---------------------------------------------------------------- E46-2: the dividend of another run


def test_E46_2_a_new_run_does_not_inherit_the_old_runs_unpaid_dividend():
    """scratch_E4/t3.py: run 1 accrued 50 (unpaid) and booked it to its own cash; run 2 starts. Its cash check is
    clean before the payment and after it."""
    entries = [("run", {"run_id": 1, "amount": 10000.0}),
               ("div_accrual", {"ref": "exdiv:D:2026-12-02:0.5:0", "symbol": "D", "ex_date": "2026-12-02",
                                "pay_date": "2026-12-20", "amount": 50.0, "run_id": 1}),
               ("run", {"run_id": 2, "amount": 10000.0})]
    due = receivable(entries, run_id=2)
    r = reconcile.compare({}, {}, ledger_cash=10000.0, ledger_cash0=10000.0, broker_cash=50000.0,
                          broker_cash0=50000.0, receivable=due, equity=10000.0)
    assert r.ok, r.summary()
    entries.append(("div_paid", {"ref": "exdiv:D:2026-12-02:0.5:0", "activity": "alpaca:9", "net_amount": 50.0,
                                 "accrued": 50.0}))
    r = reconcile.compare({}, {}, ledger_cash=10000.0, ledger_cash0=10000.0, broker_cash=50050.0,
                          broker_cash0=50000.0, receivable=receivable(entries, run_id=2), equity=10000.0)
    assert r.ok, r.summary()


def test_E46_2_the_runs_own_accrual_and_an_old_payment_before_the_run_are_as_before():
    acc = {"ref": "exdiv:E:2026-12-02:1:0", "symbol": "E", "ex_date": "2026-12-02", "amount": 30.0}
    entries = [("run", {"run_id": 1, "amount": 1.0}), ("div_accrual", {**acc, "run_id": 1})]
    assert receivable(entries, run_id=1) == pytest.approx(30.0) == receivable(entries)  # its own: a receivable
    assert receivable(entries, run_id=2) == 0.0  # run 2 has not begun: nothing of run 1's counts
    paid = entries + [("div_paid", {"ref": acc["ref"], "net_amount": 30.0, "accrued": 30.0}),
                      ("run", {"run_id": 2, "amount": 1.0})]
    assert receivable(paid, run_id=2) == 0.0  # paid before run 2's baseline
    legacy = [("run", {"run_id": 2, "amount": 1.0}), ("div_accrual", acc)]  # an accrual with no run: as before
    assert receivable(legacy, run_id=2) == pytest.approx(30.0)
