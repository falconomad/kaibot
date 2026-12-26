"""#1590 E16-4 (audit 6). Written before the fix.

With an open share difference (ledger 100 X, broker 60), a sale is refused when its quantity is above
min(ledger, broker). The target loop always asks to sell the sleeve's whole count, so nothing went out on any tick
and the 60 shares the venue holds stayed until the owner accepted the difference. Rule now: when the share cap is
the only block, the sale goes out for the whole shares under the cap (and says so); the rest waits."""

from __future__ import annotations

from test_order_manager import DAY, manager, venue

from kaibot.engine.execution import ExecutionPolicy
from kaibot.engine.reconcile import Difference, Reconciler, Reconciliation
from kaibot.engine.targets import Target, reconcile_targets

POL, Q = ExecutionPolicy("marketable_limit"), {"B": (64.9, 65.0)}


def _rec(*diffs: Difference) -> Reconciler:
    r = Reconciler(lambda: {})
    r.last, r.checked = Reconciliation(list(diffs)), True
    return r


def _qty(ledger: float, broker: float, sym="B") -> Difference:
    return Difference("quantity", sym, {"ledger": ledger, "broker": broker})


def _loop(targets, held, rec):
    b, clock = venue()
    om, _, _ = manager(b, clock)
    return reconcile_targets(om, POL, targets, held, now=clock(), session=DAY, quotes=Q, reconciler=rec)


def test_e16_4_a_sale_above_the_brokers_count_goes_out_for_the_brokers_count():
    res = _loop([Target("rule", "B", 0, "sell")], {("rule", "B"): 100.0}, _rec(_qty(100, 60)))
    (r,) = res.sent
    assert (r.side, r.qty) == ("sell", 60)
    assert res.capped and res.capped[0][0] == ("rule", "B") and "60" in res.capped[0][1]


def test_e16_4_the_cap_is_whole_shares_and_shared_by_the_sleeves_of_the_symbol():
    res = _loop([Target("a", "B", 0, "sell"), Target("b", "B", 0, "sell")],
                {("a", "B"): 50.0, ("b", "B"): 50.0}, _rec(_qty(100, 60.5)))
    assert sorted(r.qty for r in res.sent) == [10, 50]
    assert sum(r.qty for r in res.sent) <= 60


def test_e16_4_a_sale_under_the_cap_is_unchanged():
    res = _loop([Target("rule", "B", 50, "sell")], {("rule", "B"): 100.0}, _rec(_qty(100, 60)))
    (r,) = res.sent
    assert r.qty == 50 and not res.capped


def test_e16_4_nothing_at_the_venue_still_sends_nothing():
    res = _loop([Target("rule", "B", 0, "sell")], {("rule", "B"): 100.0}, _rec(_qty(100, 0)))
    assert not res.sent and res.skipped


def test_e16_4_a_buy_stays_blocked():
    res = _loop([Target("rule", "B", 120, "buy")], {("rule", "B"): 100.0}, _rec(_qty(100, 60)))
    assert not res.sent and res.skipped


def test_e16_4_sale_cap_unit():
    rec = _rec(_qty(100, 60), Difference("cash", None, {"broker_change": 1.0, "ledger_change": 0.0}))
    assert rec.sale_cap("B", "target") == 60
    assert rec.sale_cap("C", "target") is None
    assert _rec(_qty(100, 60), _qty(40, 70)).sale_cap("B", "target") == 40


def test_e16_4_a_used_cap_sends_no_more_in_the_pass():
    res = _loop([Target("a", "B", 0, "sell"), Target("b", "B", 0, "sell")],
                {("a", "B"): 60.0, ("b", "B"): 40.0}, _rec(_qty(100, 60)))
    assert [r.qty for r in res.sent] == [60]
    assert any("already sold" in why for _, why in res.skipped)


def test_missing_shares_that_were_accepted_are_not_asked_for_again_when_none_is_left():
    """R17-QA-4: the live gate caps a sale at the venue's count when the owner accepted that shares are missing."""
    class Gate:
        def allows(self, *a):
            return None

        def sale_cap(self, *a):
            return 0.0

    b, clock = venue()
    om, _, _ = manager(b, clock)
    res = reconcile_targets(om, POL, [Target("rule", "B", 0, "sell")], {("rule", "B"): 2.0}, now=clock(), session=DAY,
                            quotes=Q, reconciler=Gate())
    assert not res.sent and not res.skipped and "holds none of them" in res.capped[0][1]
