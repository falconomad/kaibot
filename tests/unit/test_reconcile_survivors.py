"""#546 (weekly mutation testing): `engine/reconcile.py`, the rules the engine-level tests pass through without
pinning (the weekly run 47782157104 on 865fd5f: 261 survivors). Fast tests of the module itself:

- a difference's offset (broker minus ledger) and what it blocks: never an exit, a stop, a cancel or a flatten;
  cash stops every buy; a share difference stops buys and any sale above min(ledger, broker) in its stock;
- the cash tolerance ($1, or 0.05 % of equity);
- `compare`: shares per symbol, fills on unknown orders, unbooked fills (aged once the order's New York day is
  over), the cash change since the run began less the receivables, and the owner's accepted offsets;
- the accepted offsets and fills folded from the journal (the latest resolution wins, an expiry removes one);
- the owner's word on unbooked fills (`unbooked_plan`, `apply_unbooked`);
- `resolve_last` (the command line) and `Reconciler`: what is journalled, when offsets expire, what is allowed,
  the heartbeat's status, and the dashboard's all-or-nothing acceptance (#179, #439, #522);
- the command line (`main`).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from kaibot.engine import reconcile as R
from kaibot.engine.journal import Journal
from kaibot.engine.reconcile import Difference, Reconciler, compare

NOW = datetime(2026, 12, 8, 18, 0, tzinfo=UTC)  # 13:00 in New York


def qd(symbol="AAPL", ledger=10.0, broker=7.0):
    return Difference("quantity", symbol, {"ledger": ledger, "broker": broker})


def cd(ledger_change=0.0, broker_change=-5.0, tolerance=1.0):
    return Difference("cash", None, {"ledger_change": ledger_change, "broker_change": broker_change,
                                     "receivable": 0.0, "tolerance": tolerance})


def entries(j, kind):
    return [b for *_, b in j.entries(kinds=(kind,))]


# ------------------------------------------------------------------ Difference
def test_the_offset_is_broker_minus_ledger_for_shares_and_cash_and_none_otherwise():
    assert qd(ledger="10", broker="7").offset == -3.0
    assert cd(ledger_change="2.5", broker_change="-1").offset == -3.5
    assert Difference("foreign_fill", "AAPL", {"activity": "a1"}).offset is None
    assert Difference("unbooked", "AAPL", {"coid": "c"}).offset is None
    assert qd().key == ("quantity", "AAPL") and cd().key == ("cash", None)


@pytest.mark.parametrize("purpose", R.NEVER_BLOCKED)
def test_no_difference_ever_blocks_an_exit_a_stop_a_cancel_or_a_flatten(purpose):
    for d in (qd(), cd(), Difference("foreign_fill", "AAPL", {}), Difference("unbooked", "AAPL", {})):
        assert d.blocks("AAPL", "buy", purpose) is False
        assert d.blocks("AAPL", "sell", purpose, 1000) is False


def test_a_cash_difference_blocks_every_buy_and_no_sale():
    d = cd()
    assert d.blocks("MSFT", "buy", "target") is True
    assert d.blocks("MSFT", "sell", "target", 5) is False


def test_a_share_difference_blocks_buys_and_sales_above_the_smaller_count_in_its_stock_only():
    d = qd(ledger=10.0, broker=7.0)
    assert d.blocks("MSFT", "buy", "target") is False
    assert d.blocks("AAPL", "buy", "target") is True
    assert d.blocks("AAPL", "sell", "target", 7) is False  # min(10, 7): only reduces
    assert d.blocks("AAPL", "sell", "target", 7 + R.QTY_EPS / 2) is False
    assert d.blocks("AAPL", "sell", "target", 7.01) is True
    assert d.blocks("AAPL", "sell", "target", "8") is True
    assert d.blocks("AAPL", "sell", "target") is False  # no quantity: nothing to compare
    assert qd(ledger=3.0, broker=9.0).blocks("AAPL", "sell", "target", 4) is True


def test_a_fill_difference_blocks_buys_in_its_stock_and_no_sale():
    for kind in ("foreign_fill", "unbooked"):
        d = Difference(kind, "AAPL", {"ledger": 0, "broker": 0})
        assert d.blocks("AAPL", "buy", "target") is True
        assert d.blocks("AAPL", "sell", "target", 1000) is False
        assert d.blocks("MSFT", "buy", "target") is False


def test_a_split_the_paper_venue_did_not_apply_blocks_buys_in_its_stock_and_caps_its_sales():
    """#1179: symbol-only like the fill differences, and a share difference for the sales."""
    assert R.SPLIT_UNAPPLIED in R.SYMBOL_ONLY
    d = Difference(R.SPLIT_UNAPPLIED, "AAPL", {"ledger": 20.0, "broker": 10.0, "ratio": 2.0})
    assert d.blocks("AAPL", "buy", "target") is True and d.blocks("MSFT", "buy", "target") is False
    assert d.blocks("AAPL", "sell", "target", 10) is False and d.blocks("AAPL", "sell", "target", 11) is True


def test_a_reconciliation_is_ok_without_differences_and_summarises_both_lists():
    r = R.Reconciliation()
    assert r.ok is True and r.summary() == {"ok": True, "diffs": [], "accepted": []}
    r = R.Reconciliation(diffs=[qd()], accepted=[cd()])
    assert r.ok is False
    assert r.summary() == {"ok": False,
                           "diffs": [{"kind": "quantity", "symbol": "AAPL", "ledger": 10.0, "broker": 7.0}],
                           "accepted": [{"kind": "cash", "symbol": None, "ledger_change": 0.0,
                                         "broker_change": -5.0, "receivable": 0.0, "tolerance": 1.0}]}


@pytest.mark.parametrize("equity, tol", [(None, 1.0), (0.0, 1.0), (1000.0, 1.0), (2000.0, 1.0), (4000.0, 2.0),
                                         (100_000.0, 50.0), (-100_000.0, 50.0)])
def test_the_cash_tolerance_is_a_dollar_or_five_hundredths_of_a_percent_of_equity(equity, tol):
    assert R.cash_tolerance(equity) == pytest.approx(tol)


# ------------------------------------------------------------------ compare
def test_shares_are_compared_per_symbol_in_order_with_no_tolerance():
    out = compare({"MSFT": 5.0, "AAPL": 10.0, "NVDA": 0.0, "TINY": 1e-7, "GONE": 3.0},
                  {"AAPL": {"qty": "7"}, "MSFT": {"qty": 5}, "ZM": {"qty": None}, "META": {"qty": "2"}})
    assert [(d.kind, d.symbol, d.detail) for d in out.diffs] == [
        ("quantity", "AAPL", {"ledger": 10.0, "broker": 7.0}),
        ("quantity", "GONE", {"ledger": 3.0, "broker": 0.0}),
        ("quantity", "META", {"ledger": 0.0, "broker": 2.0}),
    ]
    assert out.accepted == [] and out.ok is False


def test_shares_within_a_millionth_agree_and_two_millionths_do_not():
    assert compare({"A": 1.0}, {"A": {"qty": 1.0 + 5e-7}}).ok is True
    assert compare({"A": 1.0}, {"A": {"qty": 1.0 + 2e-6}}).ok is False
    assert compare({"A": 2e-6}, {}).ok is False


def test_an_accepted_share_offset_covers_that_difference_only_at_that_value():
    acc = {("quantity", "AAPL"): -3.0}
    out = compare({"AAPL": 10.0}, {"AAPL": {"qty": 7}}, accepted=acc)
    assert out.ok is True and [d.symbol for d in out.accepted] == ["AAPL"]
    out = compare({"AAPL": 10.0}, {"AAPL": {"qty": 7.5}}, accepted=acc)
    assert [d.symbol for d in out.diffs] == ["AAPL"] and out.accepted == []
    out = compare({"AAPL": 10.0}, {"AAPL": {"qty": 7}}, accepted={("quantity", "MSFT"): -3.0})
    assert out.ok is False


def om_with(foreign=None, orders=()):
    return SimpleNamespace(foreign=foreign or {}, orders={r.coid: r for r in orders})


def rec(coid, symbol="AAPL", cum=10.0, booked=10.0, waived=0.0, open_=False, created="2026-12-07T15:00:00+00:00"):
    return SimpleNamespace(coid=coid, symbol=symbol, cum=cum, booked=booked, waived=waived, open=open_,
                           created=created)


def test_fills_on_unknown_orders_are_differences_in_activity_order_unless_accepted_by_id():
    om = om_with(foreign={"a2": {"symbol": "MSFT", "order_id": "o2", "qty": "3", "side": "sell"},
                          "a1": {"symbol": "AAPL", "order_id": "o1", "qty": "2", "side": "buy"}})
    out = compare({}, {}, om=om)
    assert [(d.kind, d.symbol, d.detail) for d in out.diffs] == [
        ("foreign_fill", "AAPL", {"activity": "a1", "order_id": "o1", "qty": "2", "side": "buy"}),
        ("foreign_fill", "MSFT", {"activity": "a2", "order_id": "o2", "qty": "3", "side": "sell"}),
    ]
    out = compare({}, {}, om=om, accepted_fills={"a1"})
    assert [d.detail["activity"] for d in out.diffs] == ["a2"]
    assert [d.detail["activity"] for d in out.accepted] == ["a1"]


def test_a_numeric_activity_id_is_accepted_by_its_text():
    om = om_with(foreign={7: {"symbol": "AAPL", "order_id": "o", "qty": 1, "side": "buy"}})
    out = compare({}, {}, om=om, accepted_fills={"7"})
    assert out.ok is True and len(out.accepted) == 1


def test_an_order_with_more_venue_fills_than_booked_is_unbooked_unless_the_owner_waived_them():
    om = om_with(orders=[rec("c3", "NVDA", cum=5.0, booked=2.0),
                         rec("c1", "AAPL", cum=10.0, booked=10.0),
                         rec("c2", "MSFT", cum=4.0, booked=0.0, waived=4.0),
                         rec("c4", "META", cum=4.0, booked=4.0 - R.QTY_EPS / 2),
                         rec("c0", "AMD", cum=6.0, booked=1.0, waived=3.0)])
    out = compare({}, {}, om=om)
    assert [(d.kind, d.symbol, d.detail) for d in out.diffs] == [
        ("unbooked", "AMD", {"coid": "c0", "venue": 6.0, "booked": 1.0}),
        ("unbooked", "NVDA", {"coid": "c3", "venue": 5.0, "booked": 2.0}),
    ]


def test_an_order_record_without_a_waived_field_counts_its_booked_shares():
    r = SimpleNamespace(coid="c", symbol="AAPL", cum=3.0, booked=1.0, open=False, created="")
    assert [d.detail for d in compare({}, {}, om=om_with(orders=[r])).diffs] == [
        {"coid": "c", "venue": 3.0, "booked": 1.0}]


def test_an_unbooked_fill_is_aged_once_its_order_is_finished_and_its_new_york_day_is_over():
    om = om_with(orders=[rec("a", cum=2.0, booked=0.0, created="2026-12-07T15:00:00+00:00"),
                         rec("b", cum=2.0, booked=0.0, created="2026-12-08T15:00:00+00:00"),
                         rec("c", cum=2.0, booked=0.0, open_=True, created="2026-12-07T15:00:00+00:00")])
    aged = {d.detail["coid"]: d.detail["aged"] for d in compare({}, {}, om=om, now=NOW).diffs}
    assert aged == {"a": True, "b": False, "c": False}
    assert all("aged" not in d.detail for d in compare({}, {}, om=om).diffs)


def cash(ledger_cash=1000.0, ledger_cash0=1000.0, broker_cash=1000.0, broker_cash0=1000.0, **kw):
    return dict(ledger_cash=ledger_cash, ledger_cash0=ledger_cash0, broker_cash=broker_cash,
                broker_cash0=broker_cash0, **kw)


def test_cash_compares_the_changes_since_the_run_began_less_the_receivables():
    out = compare({}, {}, **cash(ledger_cash=1100.0, ledger_cash0=1000.0, broker_cash=5090.0, broker_cash0=5000.0,
                                 receivable=4.0, equity=None))
    # the ledger's change 100 less 4 receivable = 96; the broker's 90: off by 6 > $1
    assert [(d.kind, d.symbol, d.detail) for d in out.diffs] == [
        ("cash", None, {"ledger_change": 96.0, "broker_change": 90.0, "receivable": 4.0, "tolerance": 1.0})]
    assert out.diffs[0].offset == -6.0


def test_cash_amounts_are_rounded_to_cents_in_the_record():
    out = compare({}, {}, **cash(ledger_cash=1000.0, ledger_cash0=1000.0, broker_cash=1002.3456,
                                 broker_cash0=1000.0, receivable=0.004))
    assert out.diffs[0].detail == {"ledger_change": -0.0, "broker_change": 2.35, "receivable": 0.0, "tolerance": 1.0}


def test_cash_within_the_tolerance_agrees_and_the_tolerance_follows_equity():
    assert compare({}, {}, **cash(broker_cash=1001.0)).ok is True  # exactly $1
    assert compare({}, {}, **cash(broker_cash=1001.5)).ok is False
    assert compare({}, {}, **cash(broker_cash=1040.0, equity=100_000.0)).ok is True
    assert compare({}, {}, **cash(broker_cash=1060.0, equity=100_000.0)).ok is False
    assert compare({}, {}, **cash(ledger_cash=1003.0, receivable=3.0)).ok is True  # receivable explains it


@pytest.mark.parametrize("missing", ["ledger_cash", "ledger_cash0", "broker_cash", "broker_cash0"])
def test_cash_is_not_compared_without_all_four_amounts(missing):
    kw = cash(broker_cash=900.0)
    kw[missing] = None
    assert compare({}, {}, **kw).ok is True


def test_an_accepted_cash_offset_covers_the_difference_within_the_tolerance():
    acc = {("cash", None): -100.0}
    out = compare({}, {}, **cash(broker_cash=900.5), accepted=acc)
    assert out.ok is True and [d.kind for d in out.accepted] == ["cash"]
    out = compare({}, {}, **cash(broker_cash=902.0), accepted=acc)
    assert [d.kind for d in out.diffs] == ["cash"] and out.accepted == []


# ------------------------------------------------------------------ the journal's accepted offsets and fills
def test_accepted_offsets_fold_resolutions_and_expiries_in_order():
    assert R.accepted_offsets(None) == {}
    j = Journal()
    j.append("reconcile", {"offsets": [{"kind": "quantity", "symbol": "X", "offset": 1}]})  # not a resolution
    j.append("reconcile_resolved", {"offsets": [{"kind": "quantity", "symbol": "AAPL", "offset": "-3"},
                                                {"kind": "cash", "offset": -50}]})
    j.append("reconcile_resolved", {"offsets": None})
    j.append("reconcile_resolved", {})
    assert R.accepted_offsets(j) == {("quantity", "AAPL"): -3.0, ("cash", None): -50.0}
    j.append("reconcile_resolved", {"offsets": [{"kind": "quantity", "symbol": "AAPL", "offset": -4}]})
    j.append("reconcile_expired", {"offsets": [{"kind": "cash", "symbol": None, "offset": -50},
                                               {"kind": "quantity", "symbol": "NOPE", "offset": 1}]})
    assert R.accepted_offsets(j) == {("quantity", "AAPL"): -4.0}
    j.append("reconcile_resolved", {"offsets": [{"kind": "cash", "offset": -60}]})
    assert R.accepted_offsets(j) == {("quantity", "AAPL"): -4.0, ("cash", None): -60.0}


def test_accepted_foreign_fills_are_the_activity_ids_of_every_resolution():
    assert R.accepted_foreign(None) == set()
    j = Journal()
    j.append("reconcile_expired", {"foreign": ["x"]})
    j.append("reconcile", {"foreign": ["y"]})
    j.append("reconcile_resolved", {"foreign": ["a1", 7]})
    j.append("reconcile_resolved", {"foreign": None})
    j.append("reconcile_resolved", {"foreign": ["a2"]})
    assert R.accepted_foreign(j) == {"a1", "7", "a2"}


# ------------------------------------------------------------------ #529: the owner's word on unbooked fills
class OwnerOM:
    def __init__(self):
        self.checked, self.booked, self.waived = [], [], []

    def owner_check(self, coid, venue, booked, now):
        self.checked.append((coid, venue, booked, now))
        return SimpleNamespace(coid=coid, symbol="AAPL", cum=5.0, booked=2.0), {"filled_avg_price": 9.5}

    def book_missing(self, r, o, *, by, reason):
        self.booked.append((r.coid, by, reason))
        return SimpleNamespace(qty=r.cum - r.booked, px=o["filled_avg_price"])

    def waive(self, r, *, by, reason):
        self.waived.append((r.coid, by, reason))


def unbooked(coid, aged=True):
    return Difference("unbooked", "AAPL", {"coid": coid, "venue": 5.0, "booked": 2.0, "aged": aged})


def test_the_unbooked_plan_reads_every_aged_unbooked_order_again_in_order():
    om = OwnerOM()
    last = [unbooked("c2"), unbooked("c1"), unbooked("young", aged=False), qd()]
    rows = [{"coid": "c2", "action": "accept", "venue": 5, "booked": 2},
            {"coid": "c1", "action": "book", "venue": 5.0, "booked": 2.0}]
    plan = R.unbooked_plan(om, last, rows, NOW)
    assert [x["coid"] for x, _, _ in plan] == ["c1", "c2"]
    assert om.checked == [("c1", 5.0, 2.0, NOW), ("c2", 5, 2, NOW)]
    assert plan[0][0] == rows[1] and plan[0][0] is not rows[1]


@pytest.mark.parametrize("row", [["c1"], {"coid": "c1"}, {"coid": "c1", "action": "ignore"}, {"action": "book"},
                                 {"coid": "", "action": "book"}])
def test_an_unbooked_row_that_does_not_say_book_or_accept_is_refused(row):
    with pytest.raises(ValueError, match="does not say what to do with an unbooked fill"):
        R.unbooked_plan(OwnerOM(), [unbooked("c1")], [row], NOW)


def test_the_unbooked_plan_needs_an_order_book_and_exactly_the_aged_orders_shown():
    with pytest.raises(ValueError, match="no order book"):
        R.unbooked_plan(None, [unbooked("c1")], [{"coid": "c1", "action": "book"}], NOW)
    om = OwnerOM()
    for last, rows in (([unbooked("c1"), unbooked("c2")], [{"coid": "c1", "action": "book"}]),
                       ([unbooked("c1", aged=False)], [{"coid": "c1", "action": "book"}]),
                       ([unbooked("c1")], [{"coid": "c1", "action": "book"}, {"coid": "c9", "action": "book"}])):
        with pytest.raises(ValueError, match="have changed since they were shown"):
            R.unbooked_plan(om, last, rows, NOW)
    assert om.checked == []


def test_applying_the_plan_books_or_accepts_each_order():
    om = OwnerOM()
    r = SimpleNamespace(coid="c1", symbol="AAPL", cum=5.0, booked=2.0)
    plan = [({"action": "book"}, r, {"filled_avg_price": 9.5}), ({"action": "accept"}, r, {})]
    done = R.apply_unbooked(om, plan, by="owner", reason="checked")
    assert done == [{"coid": "c1", "action": "book", "qty": 3.0, "px": 9.5, "symbol": "AAPL"},
                    {"coid": "c1", "action": "accept", "qty": 3.0, "symbol": "AAPL"}]
    assert om.booked == [("c1", "owner", "checked")] and om.waived == [("c1", "owner", "checked")]


# ------------------------------------------------------------------ what the owner was shown
def test_the_same_difference_is_the_same_key_at_the_same_value():
    assert R._same(qd(), qd()) is True
    assert R._same(qd(), qd(broker=7.5)) is False
    assert R._same(qd(), qd(symbol="MSFT")) is False
    assert R._same(cd(broker_change=-5.0), cd(broker_change=-5.9)) is True  # within the $1 tolerance
    assert R._same(cd(broker_change=-5.0), cd(broker_change=-6.5)) is False
    assert R._same(cd(broker_change=-5.0, tolerance=None), cd(broker_change=-5.9, tolerance=None)) is False
    assert R._same(cd(broker_change=-5.0, tolerance=2.0), cd(broker_change=-6.5, tolerance=None)) is True
    assert R._same(cd(broker_change=-5.0, tolerance=None), cd(broker_change=-6.5, tolerance=2.0)) is True
    f = Difference("foreign_fill", "AAPL", {"activity": "a"})
    assert R._same(f, f) is False


def test_what_was_shown_must_be_exactly_what_is_open_at_the_same_values():
    have = [qd(), cd()]
    ok = [{"kind": "quantity", "symbol": "AAPL", "offset": -3}, {"kind": "cash", "symbol": None, "offset": "-5.5"}]
    assert R._shown_mismatch(have, ok) is None
    assert R._shown_mismatch(have, [{"kind": "quantity", "symbol": "AAPL", "offset": -3},
                                    {"kind": "cash", "offset": -5.0}]) is None  # no symbol: None
    unsaid = "the command does not say which differences were shown"
    for bad in (None, [], [{"kind": "cash"}], [{"offset": 1}], [{"kind": "cash", "offset": "x"}], [5]):
        assert R._shown_mismatch(have, bad) == unsaid
    assert R._shown_mismatch([], ok) == "the difference has healed"
    changed = "the difference has changed since it was shown: check again and accept the new value"
    assert R._shown_mismatch(have, [ok[0]]) == changed
    assert R._shown_mismatch(have, [{"kind": "quantity", "symbol": "AAPL", "offset": -3 + 2e-6}, ok[1]]) == changed
    assert R._shown_mismatch(have, [ok[0], {"kind": "cash", "symbol": None, "offset": -6.5}]) == changed
    assert R._shown_mismatch([qd()], ok) == ("a difference that was shown has healed: check again and accept what "
                                             "is left")


# ------------------------------------------------------------------ resolve_last (the command line)
def test_resolve_last_accepts_the_offsets_and_unknown_fills_of_the_last_check():
    j = Journal()
    j.append("reconcile", {"diffs": [{"kind": "quantity", "symbol": "X", "ledger": 1, "broker": 0}]})
    diffs = [{"kind": "quantity", "symbol": "AAPL", "ledger": 10.0, "broker": 7.0},
             {"kind": "foreign_fill", "symbol": "MSFT", "activity": "a9", "order_id": "o"},
             {"kind": "foreign_fill", "symbol": "MSFT", "activity": "a1", "order_id": "o"},
             {"kind": "unbooked", "symbol": "NVDA", "coid": "c"}]
    j.append("reconcile", {"diffs": diffs})
    j.append("fill", {"diffs": []})
    got = R.resolve_last(j, "  a broker fee  ", by="me")
    assert got == [{"kind": "quantity", "symbol": "AAPL", "offset": -3.0},
                   {"kind": "foreign_fill", "activity": "a1"}, {"kind": "foreign_fill", "activity": "a9"}]
    assert entries(j, "reconcile_resolved") == [{"reason": "a broker fee", "by": "me",
                                                 "offsets": [{"kind": "quantity", "symbol": "AAPL", "offset": -3.0}],
                                                 "foreign": ["a1", "a9"], "diffs": diffs}]
    R.resolve_last(j, "again")
    assert entries(j, "reconcile_resolved")[-1]["by"] == "owner"


def test_resolve_last_refuses_without_a_reason_or_anything_to_accept():
    j = Journal()
    for reason in ("", "   ", None):
        with pytest.raises(ValueError, match="needs a reason"):
            R.resolve_last(j, reason)
    with pytest.raises(ValueError, match="no reconciliation check in the journal"):
        R.resolve_last(j, "why")
    j.append("reconcile", {"diffs": []})
    with pytest.raises(ValueError, match=r"the last check found no difference \(it has healed\)"):
        R.resolve_last(j, "why")
    j.append("reconcile", {})
    with pytest.raises(ValueError, match="no difference"):
        R.resolve_last(j, "why")
    j.append("reconcile", {"diffs": [{"kind": "unbooked", "symbol": "B", "coid": "c"},
                                     {"kind": "unbooked", "symbol": "A", "coid": "d"}]})
    with pytest.raises(ValueError) as e:
        R.resolve_last(j, "why")
    assert str(e.value) == ("nothing to accept: these differences cannot be accepted (unbooked); they heal only when "
                            "the books agree")
    assert entries(j, "reconcile_resolved") == []


# ------------------------------------------------------------------ Reconciler
class Venue:
    """What `read` answers: mutable, so a test can change the venue between checks."""

    def __init__(self, ledger=None, broker=None, **kw):
        self.kw = {"ledger_qty": ledger or {}, "broker_positions": broker or {}, **kw}
        self.reads = 0

    def __call__(self):
        self.reads += 1
        return dict(self.kw)


def short(n=7.0):
    return Venue({"AAPL": 10.0}, {"AAPL": {"qty": n}})


def test_before_the_first_check_sales_go_out_and_buys_wait():
    rc = Reconciler(short())
    assert rc.checked is False and rc.last.ok is True
    assert rc.allows("AAPL", "sell") is None
    assert rc.allows("AAPL", "buy") == "not reconciled yet"
    assert rc.allows("AAPL", "buy", "stop") is None
    assert rc.status() == {"ok": True, "checked": False}


def test_a_check_with_a_difference_blocks_and_names_it():
    rc = Reconciler(Venue({"AAPL": 10.0}, {"AAPL": {"qty": 7}}, **cash(broker_cash=900.0)))
    rc.check()
    assert rc.checked is True
    assert rc.allows("MSFT", "buy") == "unresolved cash difference"
    assert rc.allows("AAPL", "sell", "target", 8) == "unresolved quantity difference in AAPL"
    assert rc.allows("AAPL", "sell", "target", 7) is None
    assert rc.allows("AAPL", "buy", "exit") is None
    assert rc.blocks_every_buy() is True


def test_fill_differences_with_a_stock_stop_buys_in_that_stock_only():
    om = om_with(foreign={"a1": {"symbol": "AAPL", "order_id": "o", "qty": 1, "side": "buy"}})
    rc = Reconciler(Venue(om=om))
    rc.check()
    assert rc.blocks_every_buy() is False
    assert rc.allows("AAPL", "buy") == "unresolved foreign_fill difference in AAPL"
    assert rc.allows("MSFT", "buy") is None
    om.foreign["a1"]["symbol"] = None  # a fill that names no stock stops every buy
    rc.check()
    assert rc.blocks_every_buy() is True
    assert rc.allows("MSFT", "buy") is None  # (its own `blocks` names no stock to match)
    assert Reconciler(Venue()).blocks_every_buy() is False


def test_the_status_lists_the_differences_with_their_offsets_up_to_the_limit():
    rc = Reconciler(Venue({"A": 1.0, "B": 2.0, "C": 3.0}, {}))
    rc.check()
    assert rc.status() == {"ok": False, "checked": True, "diffs": [
        {"kind": "quantity", "symbol": "A", "ledger": 1.0, "broker": 0.0, "offset": -1.0},
        {"kind": "quantity", "symbol": "B", "ledger": 2.0, "broker": 0.0, "offset": -2.0},
        {"kind": "quantity", "symbol": "C", "ledger": 3.0, "broker": 0.0, "offset": -3.0}]}
    st = rc.status(limit=2)
    assert [d["symbol"] for d in st["diffs"]] == ["A", "B"] and st["more"] == 1
    assert "more" not in rc.status(limit=3)
    many = Reconciler(Venue({f"S{i:02d}": 1.0 for i in range(25)}, {}))
    many.check()
    st = many.status()
    assert len(st["diffs"]) == 20 and st["more"] == 5
    clean = Reconciler(Venue())
    clean.check()
    assert clean.status() == {"ok": True, "checked": True}


def test_a_periodic_check_is_journalled_only_with_differences_or_when_it_heals():
    j = Journal()
    v = short()
    rc = Reconciler(v, j)
    v.kw["broker_positions"] = {"AAPL": {"qty": 10.0}}
    rc.check()  # clean, nothing before it: not journalled
    assert entries(j, "reconcile") == []
    v.kw["broker_positions"] = {"AAPL": {"qty": 7.0}}
    rc.check()
    assert [e["ok"] for e in entries(j, "reconcile")] == [False]
    assert entries(j, "reconcile")[0]["when"] == "periodic"
    v.kw["broker_positions"] = {"AAPL": {"qty": 10.0}}
    rc.check("tick")
    rc.check("tick")  # still clean: once is enough
    assert [(e["when"], e["ok"]) for e in entries(j, "reconcile")] == [("periodic", False), ("tick", True)]


def test_the_start_up_check_is_always_journalled():
    j = Journal()
    Reconciler(Venue(), j).check("startup")
    assert entries(j, "reconcile") == [{"when": "startup", "ok": True, "diffs": [], "accepted": []}]


def test_a_restart_after_a_journalled_difference_journals_the_clean_check_that_heals_it():
    j = Journal()
    j.append("reconcile", {"when": "periodic", "ok": False, "diffs": [{"kind": "cash", "symbol": None}]})
    j.append("fill", {"diffs": []})
    rc = Reconciler(Venue(), j)
    rc.check()
    assert [e["ok"] for e in entries(j, "reconcile")] == [False, True]
    rc.check()
    assert len(entries(j, "reconcile")) == 2
    j2 = Journal()
    j2.append("reconcile", {"when": "periodic", "ok": True, "diffs": []})
    Reconciler(Venue(), j2).check()
    assert len(entries(j2, "reconcile")) == 1


def test_a_session_start_expires_the_offsets_whose_difference_healed_or_changed():
    j = Journal()
    j.append("reconcile_resolved", {"offsets": [{"kind": "quantity", "symbol": "AAPL", "offset": -3.0},
                                                {"kind": "quantity", "symbol": "MSFT", "offset": 2.0},
                                                {"kind": "cash", "symbol": None, "offset": -100.0}]})
    v = Venue({"AAPL": 10.0, "MSFT": 1.0}, {"AAPL": {"qty": 7}, "MSFT": {"qty": 1}}, **cash(broker_cash=880.0))
    rc = Reconciler(v, j)
    rc.check("periodic")  # not a session check: nothing expires
    assert entries(j, "reconcile_expired") == []
    rc.check("session_start")
    assert entries(j, "reconcile_expired") == [{"when": "session_start", "why": "healed or changed at the session "
                                                "start", "offsets": [{"kind": "cash", "symbol": None,
                                                                      "offset": -100.0},
                                                                     {"kind": "quantity", "symbol": "MSFT",
                                                                      "offset": 2.0}]}]
    assert rc.accepted == {("quantity", "AAPL"): -3.0}
    assert [d.kind for d in rc.last.diffs] == ["cash"]
    rc.check("startup")  # nothing more to expire
    assert len(entries(j, "reconcile_expired")) == 1


def test_without_a_journal_the_owner_accepts_in_memory_and_a_session_start_expires_it():
    v = short()
    rc = Reconciler(v)
    rc.check()
    rc.resolve("fee")
    assert rc.accepted == {("quantity", "AAPL"): -3.0} and rc.last.ok is True
    assert rc.allows("AAPL", "buy") is None
    v.kw["broker_positions"] = {"AAPL": {"qty": 10.0}}
    rc.check("session_start")
    assert rc.accepted == {}
    v.kw["broker_positions"] = {"AAPL": {"qty": 7.0}}
    rc.check("periodic")
    assert rc.allows("AAPL", "buy") == "unresolved quantity difference in AAPL"


def test_the_owner_accepts_with_a_reason_and_the_acceptance_is_journalled():
    j = Journal()
    v = Venue({"AAPL": 10.0, "MSFT": 1.0}, {"AAPL": {"qty": 7}, "MSFT": {"qty": 1}})
    rc = Reconciler(v, j)
    rc.check()
    rc.resolve("  a broker correction ", by="dash")
    res = entries(j, "reconcile_resolved")
    assert res == [{"reason": "a broker correction", "by": "dash",
                    "diffs": [{"kind": "quantity", "symbol": "AAPL", "ledger": 10.0, "broker": 7.0}],
                    "offsets": [{"kind": "quantity", "symbol": "AAPL", "offset": -3.0}], "foreign": []}]
    assert [(e["when"], e["ok"]) for e in entries(j, "reconcile")] == [("periodic", False), ("resolve", False)]
    assert rc.last.ok is True and rc.allows("AAPL", "buy") is None
    rc.resolve("nothing open")  # nothing to accept: nothing happens
    assert len(entries(j, "reconcile_resolved")) == 1
    rc.check()  # the clean check after the dirty "resolve" record is journalled: it healed
    assert [(e["when"], e["ok"]) for e in entries(j, "reconcile")][-1] == ("periodic", True)


def test_a_resolution_needs_a_reason():
    rc = Reconciler(short())
    rc.check()
    for reason in ("", "  ", None):
        with pytest.raises(ValueError, match="needs a reason"):
            rc.resolve(reason)


def test_a_difference_that_healed_before_the_owner_accepted_is_not_accepted():
    j = Journal()
    v = short()
    rc = Reconciler(v, j)
    rc.check()
    v.kw["broker_positions"] = {"AAPL": {"qty": 10.0}}
    with pytest.raises(ValueError) as e:
        rc.resolve("fee")
    assert str(e.value) == "nothing to accept: the difference has healed"
    assert entries(j, "reconcile_resolved") == []
    assert entries(j, "reconcile")[-1] == {"when": "resolve", "ok": True, "diffs": [], "accepted": []}
    assert rc.last.ok is True and rc.checked is True
    rc.check()  # the "resolve" record was clean: a clean check after it is not journalled again
    assert len(entries(j, "reconcile")) == 2


def test_a_difference_that_changed_before_the_owner_accepted_is_not_accepted():
    j = Journal()
    v = short()
    rc = Reconciler(v, j)
    rc.check()
    v.kw["broker_positions"] = {"AAPL": {"qty": 6.0}}
    with pytest.raises(ValueError) as e:
        rc.resolve("fee")
    assert str(e.value) == ("nothing to accept: the difference has changed since it was shown: check again and "
                            "accept the new value")
    assert entries(j, "reconcile_resolved") == []
    assert entries(j, "reconcile")[-1]["diffs"] == [{"kind": "quantity", "symbol": "AAPL", "ledger": 10.0,
                                                     "broker": 6.0}]
    assert rc.last.diffs[0].detail["broker"] == 6.0
    v.kw["broker_positions"] = {"AAPL": {"qty": 10.0}}
    rc.check()  # the "resolve" record was dirty: the clean check is journalled
    assert entries(j, "reconcile")[-1]["ok"] is True


def test_without_a_journal_a_refused_acceptance_still_takes_the_fresh_read():
    v = short()
    rc = Reconciler(v)
    rc.check()
    v.kw["broker_positions"] = {"AAPL": {"qty": 6.0}}
    with pytest.raises(ValueError, match="has changed"):
        rc.resolve("fee")
    assert rc.last.diffs[0].detail["broker"] == 6.0 and rc.accepted == {}


def test_a_new_difference_beside_the_one_accepted_stays_open():
    j = Journal()
    v = short()
    rc = Reconciler(v, j)
    rc.check()
    v.kw["ledger_qty"] = {"AAPL": 10.0, "MSFT": 4.0}
    rc.resolve("fee")
    assert entries(j, "reconcile_resolved")[0]["offsets"] == [{"kind": "quantity", "symbol": "AAPL", "offset": -3.0}]
    assert entries(j, "reconcile_resolved")[0]["diffs"] == [
        {"kind": "quantity", "symbol": "AAPL", "ledger": 10.0, "broker": 7.0}]
    assert [d.symbol for d in rc.last.diffs] == ["MSFT"]
    assert rc.allows("MSFT", "buy") == "unresolved quantity difference in MSFT"
    assert rc.allows("AAPL", "buy") is None


def test_fills_on_unknown_orders_are_accepted_alone_by_their_activity_ids():
    j = Journal()
    om = om_with(foreign={"a1": {"symbol": "AAPL", "order_id": "o", "qty": 1, "side": "buy"}})
    v = Venue(om=om)
    rc = Reconciler(v, j)
    rc.check()
    om.foreign["a2"] = {"symbol": "MSFT", "order_id": "o", "qty": 2, "side": "buy"}  # arrived after the check
    rc.resolve("my own test order")
    res = entries(j, "reconcile_resolved")
    assert res == [{"reason": "my own test order", "by": "owner", "offsets": [], "foreign": ["a1"],
                    "diffs": [{"kind": "foreign_fill", "symbol": "AAPL", "activity": "a1", "order_id": "o",
                               "qty": 1, "side": "buy"}]}]
    assert rc.accepted_fills == {"a1"}
    assert [d.detail["activity"] for d in rc.last.diffs] == ["a2"]


def test_fills_on_unknown_orders_are_accepted_in_memory_without_a_journal():
    om = om_with(foreign={"a1": {"symbol": "AAPL", "order_id": "o", "qty": 1, "side": "buy"}})
    rc = Reconciler(Venue(om=om))
    rc.check()
    rc.resolve("ok")
    assert rc.accepted_fills == {"a1"} and rc.last.ok is True


def test_fills_on_unknown_orders_that_left_the_book_are_not_accepted():
    j = Journal()
    om = om_with(foreign={"a1": {"symbol": "AAPL", "order_id": "o", "qty": 1, "side": "buy"}})
    rc = Reconciler(Venue(om=om), j)
    rc.check()
    om.foreign.clear()
    with pytest.raises(ValueError) as e:
        rc.resolve("ok")
    assert str(e.value) == "nothing to accept: the difference has healed"
    assert entries(j, "reconcile_resolved") == []


def test_the_dashboard_accepts_exactly_what_its_screen_showed():
    j = Journal()
    rc = Reconciler(short(), j)
    rc.check()
    shown = [{"kind": "quantity", "symbol": "AAPL", "offset": -3.0}]
    rc.resolve("fee", by="owner (dashboard)", shown=shown)
    assert entries(j, "reconcile_resolved")[0]["offsets"] == shown
    assert rc.last.ok is True


@pytest.mark.parametrize("shown, why", [
    ([], "the command does not say which differences were shown"),
    ([{"kind": "quantity", "symbol": "AAPL", "offset": -2.0}],
     "the difference has changed since it was shown: check again and accept the new value"),
    ([{"kind": "quantity", "symbol": "AAPL", "offset": -3.0}, {"kind": "cash", "symbol": None, "offset": 5}],
     "a difference that was shown has healed: check again and accept what is left"),
])
def test_the_dashboard_command_is_refused_before_the_venue_is_read_again_when_the_screen_differs(shown, why):
    j = Journal()
    v = short()
    rc = Reconciler(v, j)
    rc.check()
    with pytest.raises(ValueError) as e:
        rc.resolve("fee", shown=shown)
    assert str(e.value) == "nothing accepted: " + why
    assert v.reads == 1 and entries(j, "reconcile_resolved") == []


def test_the_dashboard_command_is_all_or_nothing_when_a_difference_appeared_after_the_screen():
    j = Journal()
    v = short()
    rc = Reconciler(v, j)
    rc.check()
    v.kw["ledger_qty"] = {"AAPL": 10.0, "MSFT": 4.0}
    with pytest.raises(ValueError) as e:
        rc.resolve("fee", shown=[{"kind": "quantity", "symbol": "AAPL", "offset": -3.0}])
    assert str(e.value) == ("nothing accepted: the difference has changed since it was shown: check again and accept "
                            "the new value")
    assert entries(j, "reconcile_resolved") == []
    assert entries(j, "reconcile")[-1]["when"] == "resolve"
    assert [d.symbol for d in rc.last.diffs] == ["AAPL", "MSFT"]
    # the command line (no screen) accepts what is still there and leaves the new one open
    rc2 = Reconciler(v, Journal())
    v.kw["ledger_qty"] = {"AAPL": 10.0}
    rc2.check()
    v.kw["ledger_qty"] = {"AAPL": 10.0, "MSFT": 4.0}
    rc2.resolve("fee")
    assert [d.symbol for d in rc2.last.diffs] == ["MSFT"]


def test_the_check_reads_the_accepted_offsets_and_fills_at_every_check():
    j = Journal()
    om = om_with(foreign={"a1": {"symbol": "AAPL", "order_id": "o", "qty": 1, "side": "buy"}})
    v = Venue({"AAPL": 10.0}, {"AAPL": {"qty": 7}}, om=om)
    rc = Reconciler(v, j)
    rc.check()
    assert len(rc.last.diffs) == 2
    j.append("reconcile_resolved", {"offsets": [{"kind": "quantity", "symbol": "AAPL", "offset": -3.0}],
                                    "foreign": ["a1"]})  # written by the owner's command while the engine runs
    rc.check()
    assert rc.last.ok is True and len(rc.last.accepted) == 2


# ------------------------------------------------------------------ the owner's command line
def test_the_command_line_shows_the_last_check_and_the_accepted_offsets(capsys):
    j = Journal()
    assert R.main(["--status"], journal=j) == 0
    assert json.loads(capsys.readouterr().out) == {"last": None, "accepted": []}
    j.append("reconcile", {"when": "periodic", "ok": False,
                           "diffs": [{"kind": "quantity", "symbol": "AAPL", "ledger": 10.0, "broker": 7.0}]})
    j.append("reconcile_resolved", {"offsets": [{"kind": "cash", "symbol": None, "offset": -5.0}]})
    assert R.main([], journal=j) == 0
    assert json.loads(capsys.readouterr().out) == {
        "last": {"when": "periodic", "ok": False,
                 "diffs": [{"kind": "quantity", "symbol": "AAPL", "ledger": 10.0, "broker": 7.0}]},
        "accepted": [{"kind": "cash", "symbol": None, "offset": -5.0}]}


def test_the_command_line_accepts_the_last_check_with_a_reason(capsys):
    j = Journal()
    j.append("reconcile", {"diffs": [{"kind": "quantity", "symbol": "AAPL", "ledger": 10.0, "broker": 7.0}]})
    assert R.main(["--accept", "a fee"], journal=j) == 0
    assert json.loads(capsys.readouterr().out) == {"accepted": [{"kind": "quantity", "symbol": "AAPL",
                                                                 "offset": -3.0}]}
    assert entries(j, "reconcile_resolved")[0]["by"] == "owner (command line)"
    assert entries(j, "reconcile_resolved")[0]["reason"] == "a fee"


def test_the_command_line_says_why_nothing_was_accepted(capsys):
    assert R.main(["--accept", "a fee"], journal=Journal()) == 2
    out = capsys.readouterr()
    assert out.out == "" and out.err == "nothing to accept: no reconciliation check in the journal\n"


def test_the_command_line_opens_the_journal_it_is_given(tmp_path, capsys):
    path = tmp_path / "j.sqlite"
    j = Journal(path)
    j.append("reconcile", {"when": "startup", "ok": True, "diffs": []})
    j.close() if hasattr(j, "close") else None
    assert R.main(["--journal", str(path), "--status"]) == 0
    assert json.loads(capsys.readouterr().out)["last"] == {"when": "startup", "ok": True, "diffs": []}


def test_the_command_line_opens_the_engines_journal_in_its_data_folder(tmp_path, monkeypatch, capsys):
    from kaibot.engine import config

    j = Journal(tmp_path / "journal.sqlite")
    j.append("reconcile", {"when": "startup", "ok": True, "diffs": []})
    monkeypatch.setattr(config.Settings, "from_env", classmethod(lambda cls, **kw: SimpleNamespace(data_dir=tmp_path)))
    assert R.main(["--status"]) == 0
    assert json.loads(capsys.readouterr().out)["last"] == {"when": "startup", "ok": True, "diffs": []}


# ------------------------------------------------------------------ the boundaries, exactly
def test_each_band_holds_at_exactly_its_width():
    # a share difference of exactly one millionth is no difference; a sale exactly at min + a millionth goes out
    assert compare({"A": R.QTY_EPS}, {"A": {"qty": 0}}).ok is True
    assert qd(ledger=10.0, broker=7.0).blocks("AAPL", "sell", "target", 7.0 + R.QTY_EPS) is False
    # an order with exactly a millionth more filled than booked is booked
    om = om_with(orders=[rec("c", cum=4.0 + R.QTY_EPS, booked=4.0)])
    assert compare({}, {}, om=om).ok is True
    # an accepted cash offset covers a difference exactly the tolerance away
    out = compare({}, {}, **cash(broker_cash=899.0), accepted={("cash", None): -100.0})
    assert out.ok is True
    # the same cash difference exactly the tolerance away, and a share difference within a millionth
    assert R._same(cd(broker_change=-5.0), cd(broker_change=-6.0)) is True
    assert R._same(qd(broker=7.0), qd(broker=7.0 + 5e-7)) is True
    # what was shown, exactly the tolerance away (cash) or within a millionth (shares)
    assert R._shown_mismatch([cd()], [{"kind": "cash", "symbol": None, "offset": -6.0}]) is None
    assert R._shown_mismatch([qd()], [{"kind": "quantity", "symbol": "AAPL", "offset": -3.0 + 5e-7}]) is None


def test_a_cash_difference_without_a_tolerance_must_be_shown_at_its_exact_value():
    d = cd(tolerance=None)
    assert R._shown_mismatch([d], [{"kind": "cash", "symbol": None, "offset": -5.0}]) is None
    assert R._shown_mismatch([d], [{"kind": "cash", "symbol": None, "offset": -5.5}]) == (
        "the difference has changed since it was shown: check again and accept the new value")


def test_an_order_record_without_a_waived_field_is_unbooked_by_less_than_a_share():
    r = SimpleNamespace(coid="c", symbol="AAPL", cum=0.5, booked=0.0, open=False, created="")
    assert [d.detail for d in compare({}, {}, om=om_with(orders=[r])).diffs] == [
        {"coid": "c", "venue": 0.5, "booked": 0.0}]


def test_cash_that_moved_the_same_way_on_both_sides_agrees():
    assert compare({}, {}, **cash(ledger_cash=1050.0, broker_cash=1050.0)).ok is True
    assert compare({}, {}, **cash(ledger_cash=950.0, broker_cash=950.0)).ok is True


def test_the_cash_record_keeps_cents():
    out = compare({}, {}, **cash(ledger_cash=1096.456, broker_cash=1090.0, receivable=0.254))
    assert out.diffs[0].detail == {"ledger_change": 96.2, "broker_change": 90.0, "receivable": 0.25,
                                   "tolerance": 1.0}
    out = compare({}, {}, **cash(ledger_cash=1000.0, broker_cash=1002.37, receivable=1.666))
    assert out.diffs[0].detail["ledger_change"] == -1.67 and out.diffs[0].detail["receivable"] == 1.67


def test_the_refusals_say_exactly_why():
    def why(f, *a, **kw):
        with pytest.raises(ValueError) as e:
            f(*a, **kw)
        return str(e.value)

    assert why(R.resolve_last, Journal(), "") == "a resolution needs a reason"
    j = Journal()
    j.append("reconcile", {"diffs": []})
    assert why(R.resolve_last, j, "x") == "nothing to accept: the last check found no difference (it has healed)"
    j.append("reconcile", {"diffs": [{"kind": "unbooked", "symbol": "A", "coid": "c"},
                                     {"kind": "other", "symbol": "B"}]})
    assert why(R.resolve_last, j, "x") == ("nothing to accept: these differences cannot be accepted (other, "
                                           "unbooked); they heal only when the books agree")
    rc = Reconciler(short())
    rc.check()
    assert why(rc.resolve, " ") == "a resolution needs a reason"
    assert why(R.unbooked_plan, OwnerOM(), [], [{"coid": "c"}], NOW) == (
        "the command does not say what to do with an unbooked fill (book or accept)")
    assert why(R.unbooked_plan, None, [], [], NOW) == "the engine has no order book to look the order up in"
    assert why(R.unbooked_plan, OwnerOM(), [unbooked("c")], [], NOW) == (
        "the unbooked fills have changed since they were shown: check again and decide again")


def test_resolution_records_only_the_foreign_fills_the_owner_was_shown_1106():
    """#1106: a second fill on an unknown order in the same stock that arrives after the owner's screen shares the
    shown fill's (kind, symbol) key; the record's `diffs` names only the shown one, as `foreign` does."""
    om = SimpleNamespace(foreign={"a1": {"symbol": "AAPL", "order_id": "o", "qty": 1, "side": "buy"}}, orders={})
    j = Journal()
    rc = Reconciler(lambda: {"ledger_qty": {"MSFT": 5.0}, "broker_positions": {"MSFT": {"qty": 3.0}}, "om": om}, j)
    rc.check()  # the owner is shown a1 and the MSFT share difference
    om.foreign["a2"] = {"symbol": "AAPL", "order_id": "o2", "qty": 2, "side": "buy"}  # arrives after the screen
    rc.resolve("my own test order")
    rec = entries(j, "reconcile_resolved")[-1]
    assert rec["foreign"] == ["a1"]
    assert [d.get("activity") for d in rec["diffs"] if d["kind"] == "foreign_fill"] == ["a1"]
    assert [(d["kind"], d["symbol"]) for d in rec["diffs"] if d["kind"] != "foreign_fill"] == [("quantity", "MSFT")]
    assert rec["offsets"] == [{"kind": "quantity", "symbol": "MSFT", "offset": -2.0}]
    assert [d.detail["activity"] for d in rc.last.diffs] == ["a2"]  # still open, still blocks buys in AAPL
