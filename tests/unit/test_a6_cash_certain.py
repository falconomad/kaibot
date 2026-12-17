"""Audit 6, E16-2 (#1531) and R6-2 (#1560): the live cash budget spends only cash that is certain.

E16-2: a buy the venue reported filled whose FILL activity had not arrived yet was neither working (`left` 0) nor in
the ledger's cash: its cost dropped out of the room and a withheld buy went out whole (the audit's repro: room
$39,000 while A worked, $99,000 once A was filled and unbooked). R6-2: the room counted every working sale at its
bid, including sales the venue never confirmed (`intent`, `submitted`, `unknown`) and the unfilled rest of a partly
filled sale; a buy those proceeds "funded" filled on the lending paper account although the sale might never fill.

Now the room is the ledger's cash, less every working buy's shares left and every filled-but-unbooked buy, plus only
the filled-but-unbooked shares of sales, less the floor. A buy that would fit only with the unfilled shares of a
working sale waits for them (withheld this pass, no cut); the research venue still makes its own cut at the print."""

from __future__ import annotations

from datetime import UTC, datetime

from kaibot.broker.protocol import OrderRequest
from kaibot.engine.execution import WITHHELD, CashBudget, CashCut
from kaibot.engine.journal import Journal
from kaibot.engine.orders import OrderManager, OrderRecord, St
from kaibot.engine.targets import Target, budget_presend

DAY = "2026-12-16"
NOW = datetime(2026, 12, 16, 20, 51, tzinfo=UTC)


class _Venue:
    """The audit's stub venue (e1_scratch/t1.py): orders are answered `accepted`; the test moves them."""

    def __init__(self):
        self.o: dict = {}

    def submit(self, req):
        o = {"id": "v-" + req.client_order_id, "client_order_id": req.client_order_id, "status": "accepted",
             "filled_qty": "0", "qty": str(req.qty), "symbol": req.symbol, "side": req.side}
        self.o[o["id"]] = o
        return o

    def order(self, oid):
        return self.o[oid]

    def order_by_client_id(self, c):
        return next((o for o in self.o.values() if o["client_order_id"] == c), None)

    def activities(self, after=None, types=("FILL",)):
        return []  # the FILL activity lags the order's status

    def open_orders(self):
        return []

    def positions(self):
        return {}


def _om():
    b = _Venue()
    return b, OrderManager(b, Journal(":memory:"), lambda: NOW, run_id=1)


def _fill(b, om, coid: str, qty: float, px: float = 100.0, status: str = "filled") -> None:
    o = b.o["v-" + coid]
    o.update(status=status, filled_qty=str(qty), filled_avg_price=str(px))
    om.sync()


def test_e16_2_a_buy_filled_at_the_venue_but_not_booked_still_uses_the_room():
    b, om = _om()
    cash = 100_000.0
    check = budget_presend(om, DAY, cash=lambda: cash, floor=1_000.0, price=lambda s, side: 100.0)
    tc = Target("r", "CCC", 600, "buy", {})
    coid = "kb1-r-AAA-20261216-buy-1"
    om.submit(OrderRequest("AAA", "buy", 600, "market", "day", coid), strategy="r", purpose="buy", session=DAY)
    working = check(tc, "buy", 600)
    assert isinstance(working, CashCut) and working.shares == 390  # 100,000 - 60,000 - 1,000
    _fill(b, om, coid, 600)
    r = om.orders[coid]
    assert r.state == St.FILLED and r.cum == 600 and r.booked == 0 and coid in om.settling
    after = check(tc, "buy", 600)  # before the fix: None, room 99,000 (the buy went out whole)
    assert isinstance(after, CashCut) and after.shares == 390
    assert check.budget.last["room"] == 39_000.0


def test_e16_2_a_partly_filled_unbooked_buy_counts_its_whole_order():
    b, om = _om()
    check = budget_presend(om, DAY, cash=lambda: 100_000.0, floor=1_000.0, price=lambda s, side: 100.0)
    coid = "kb1-r-AAA-20261216-buy-1"
    om.submit(OrderRequest("AAA", "buy", 600, "market", "day", coid), strategy="r", purpose="buy", session=DAY)
    _fill(b, om, coid, 200, status="partially_filled")
    check(Target("r", "CCC", 600, "buy", {}), "buy", 600)
    assert check.budget.last["room"] == 39_000.0


def _rec(side: str, qty: float, state: St, *, cum: float = 0.0, booked: float = 0.0, symbol: str = "OLD",
         purpose: str = "target") -> OrderRecord:
    return OrderRecord(coid=f"kb1-m-{symbol}-20261216-{purpose}-1", strategy="m", symbol=symbol, side=side, qty=qty,
                       purpose=purpose, session=DAY, state=state, cum=cum, booked=booked,
                       created="2026-12-16T20:51:00+00:00")


class _Stub:
    def __init__(self, *recs):
        self.recs = list(recs)
        self.settling = {r.coid: r for r in recs if not r.open and r.cum > r.booked}

    def working(self):
        return [r for r in self.recs if r.open]


def _check(om, cash=0.0, floor=1_000.0):
    return budget_presend(om, DAY, cash=lambda: cash, floor=floor, price=lambda s, side: 100.0)


def test_r6_2_an_unconfirmed_sale_funds_no_buy():
    for st in (St.INTENT, St.SUBMITTED, St.UNKNOWN, St.ACCEPTED):
        chk = _check(_Stub(_rec("sell", 100, st)))
        why = chk(Target("m", "NEW", 85), "buy", 85)  # before the fix: None, room 9,000
        assert isinstance(why, str) and why.startswith(WITHHELD), st
        assert chk.budget.last["room"] == -1_000.0


def test_r6_2_a_buy_that_working_sales_would_fund_waits_for_them_and_is_not_cut():
    chk = _check(_Stub(_rec("sell", 100, St.ACCEPTED)), cash=5_000.0)
    why = chk(Target("m", "NEW", 85), "buy", 85)  # 4,000 certain; 14,000 once the sale fills
    assert isinstance(why, str) and "until the working sales fill" in why


def test_r6_2_a_partly_filled_sale_funds_only_its_filled_shares():
    chk = _check(_Stub(_rec("sell", 100, St.PARTIAL, cum=40)))
    why = chk(Target("m", "NEW", 85), "buy", 85)
    assert chk.budget.last["room"] == 3_000.0  # 40 x 100 - 1,000
    assert isinstance(why, str) and "until the working sales fill" in why


def test_r6_2_a_filled_unbooked_sale_funds_a_buy():
    chk = _check(_Stub(_rec("sell", 100, St.FILLED, cum=100)))
    assert chk(Target("m", "NEW", 85), "buy", 85) is None
    assert chk.budget.last["room"] == 9_000.0


def test_r6_2_a_booked_fill_is_counted_once():
    # booked: in the ledger's cash already, so neither the sale's nor the buy's booked part counts again
    chk = _check(_Stub(_rec("sell", 100, St.FILLED, cum=100, booked=100),
                       _rec("buy", 10, St.FILLED, cum=10, booked=10, symbol="X")), cash=10_000.0)
    assert chk(Target("m", "NEW", 85), "buy", 85) is None
    assert chk.budget.last["room"] == 9_000.0


def test_r6_2_with_no_sale_working_a_buy_that_does_not_fit_is_still_cut():
    chk = _check(_Stub(), cash=5_000.0)
    why = chk(Target("m", "NEW", 85), "buy", 85)
    assert isinstance(why, CashCut) and why.shares == 40


def test_the_pure_budget_waits_for_pending_proceeds_rather_than_cutting():
    b = CashBudget(cash=500.0, floor=0.0)
    why = b.check("A", 10, 100.0, working=(), pending=600.0)  # 500 certain, 1,100 once the sales fill: wait
    assert isinstance(why, str) and "until the working sales fill" in why
    cut = b.check("A", 10, 100.0, working=(), pending=400.0)  # 900 even with them: cut now to what is certain
    assert isinstance(cut, CashCut) and cut.shares == 5
    assert isinstance(b.check("A", 10, 100.0, working=()), CashCut)
