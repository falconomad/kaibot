"""Audit 4, S-1 (P1): the pre-send gate's running cash budget (engine/execution.CashBudget).

Before it, the gate checked each buy alone (a fresh quote within 10% of the sizing close, a value under the name cap)
and nothing added a decision's buys up against the cash; the paper account lends (multiplier 4), so on an up-day the
send spent more than the pot (the audit's probe: buys 4.7% above their sizing close, gross 101.5%, cash -$1,429), and
`all_levels.allow_leverage: false` was read by no code. Now the gate keeps a budget: the run's cash, plus what the
session's working sales will bring, less what its working buys will cost, less the book's cash floor; buys are walked
in the plan's order (sales, resizes, buys best first), the first that does not fit is cut to the whole shares that
do (or withheld), and every buy after it waits. `allow_leverage` is now read, and true is refused."""

from __future__ import annotations

import math
from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml

from kaibot.engine.execution import WITHHELD, CashBudget, CashCut, ExecutionPolicy, PreSendGate, Quote

NOW = datetime(2026, 12, 16, 20, 51, tzinfo=UTC)


# ---------------------------------------------------------------- the pure budget
def test_a_buy_that_fits_goes_out_whole():
    b = CashBudget(cash=10_000.0, floor=100.0)
    assert b.check("A", 50, 100.0, working=()) is None
    assert b.stopped is None


def test_the_first_buy_that_does_not_fit_is_cut_to_whole_shares_and_every_later_one_waits():
    b = CashBudget(cash=10_000.0, floor=100.0)  # room 9,900
    assert b.check("A", 60, 100.0, working=()) is None  # 6,000
    cut = b.check("B", 50, 100.0, working=[("buy", 60, 100.0)])  # room 3,900: 39 of 50
    assert isinstance(cut, CashCut) and cut.shares == 39 and "39 of 50" in cut.why
    # a cheaper, lower-ranked buy that would still fit is NOT bought ahead of the cut one: rank order
    why = b.check("C", 1, 1.0, working=[("buy", 60, 100.0), ("buy", 39, 100.0)])
    assert isinstance(why, str) and why.startswith(WITHHELD) and "B" in why


def test_a_buy_with_no_room_for_one_share_is_withheld():
    b = CashBudget(cash=1_000.0, floor=950.0)
    why = b.check("A", 5, 100.0, working=())
    assert isinstance(why, str) and why.startswith(WITHHELD) and "cash" in why


def test_working_sales_fund_and_working_buys_use_the_room():
    b = CashBudget(cash=1_000.0, floor=0.0)
    assert b.check("A", 10, 100.0, working=[("sell", 5, 100.0)]) is None  # 1,000 + 500 >= 1,000
    b = CashBudget(cash=1_000.0, floor=0.0)
    assert isinstance(b.check("A", 10, 100.0, working=[("buy", 5, 100.0)]), CashCut)  # 1,000 - 500: 5 of 10


def test_a_working_buy_without_a_price_withholds_every_buy():
    b = CashBudget(cash=1_000_000.0, floor=0.0)
    why = b.check("A", 1, 1.0, working=[("buy", 5, None)])
    assert isinstance(why, str) and why.startswith(WITHHELD)


def test_a_buy_without_a_price_is_withheld():
    for px in (None, math.nan, 0.0, -1.0):
        why = CashBudget(cash=1_000.0, floor=0.0).check("A", 1, px, working=())
        assert isinstance(why, str) and why.startswith(WITHHELD)


def test_a_working_sale_without_a_price_brings_nothing():
    b = CashBudget(cash=100.0, floor=0.0)
    assert isinstance(b.check("A", 2, 100.0, working=[("sell", 5, None)]), CashCut)


# ---------------------------------------------------------------- the audit's probe, as a regression test
def _probe(up: float) -> tuple[float, float, int, int]:
    """30 buys sized at the prior close to 97% of a $95,000 pot (every name $10, equal shares); at 15:50 every quote
    is `up` above that close. Returns (spent, gross at live prices / equity at live prices, withheld, cut)."""
    pot, n = 95_000.0, 30
    shares = math.floor(pot * 0.97 / n / 10.0)
    gate, budget = PreSendGate(), CashBudget(cash=pot, floor=pot * 0.01)
    spent, working, withheld, cut = 0.0, [], 0, 0
    px = 10 * (1 + up)
    for i in range(n):
        q = Quote(px - 0.01, px, NOW)
        why = gate.check("buy", shares, close=10.0, quote=q, now=NOW, max_value=pot * 0.20 * 1.10)
        assert why is None  # inside the collar and under the cap: the per-order gate lets every buy through
        got = budget.check(f"S{i}", shares, q.ask, working=working)
        if isinstance(got, str):
            withheld += 1
            continue
        qty = got.shares if isinstance(got, CashCut) else shares
        cut += isinstance(got, CashCut)
        working.append(("buy", qty, px))
        spent += qty * px
    return spent, spent / pot, withheld, cut  # equity at live prices = cash left + value bought = the pot


@pytest.mark.parametrize("up", [0.0, 0.047, 0.099])
def test_the_probe_send_never_spends_more_than_the_pot(up):
    spent, gross, withheld, cut = _probe(up)
    assert spent <= 95_000 * 0.99 + 1e-6, spent  # the cash floor (1%) is kept: cash never below zero
    assert gross <= 1.0  # allow_leverage false: gross at live prices at most 100% of equity at live prices
    if up == 0.0:
        assert withheld == 0 and cut == 0  # a send at the sizing prices is untouched
    else:
        assert withheld + cut >= 1


def test_the_probe_without_the_budget_overspends():
    """What the audit measured: without the budget the +4.7% send spends $96,429 of $95,000."""
    pot, n = 95_000.0, 30
    shares = math.floor(pot * 0.97 / n / 10.0)
    assert round(n * shares * 10.47) == 96_429 > pot


# ---------------------------------------------------------------- allow_leverage is read, and only false is allowed
def test_allow_leverage_is_read_and_false_in_the_repository():
    from kaibot.risk.profiles import allow_leverage

    assert allow_leverage() is False


def test_allow_leverage_true_is_refused(tmp_path: Path):
    from kaibot.risk.profiles import DEFAULT_PATH, allow_leverage

    cfg = yaml.safe_load(DEFAULT_PATH.read_text())
    cfg["all_levels"]["allow_leverage"] = True
    p = tmp_path / "profiles.yaml"
    p.write_text(yaml.safe_dump(cfg))
    with pytest.raises(ValueError, match="allow_leverage"):
        allow_leverage(p)
    cfg["all_levels"].pop("allow_leverage")
    p.write_text(yaml.safe_dump(cfg))
    assert allow_leverage(p) is False  # a file without the key: no leverage


# ---------------------------------------------------------------- the target loop sends the cut, keeps it working
def test_the_target_loop_sends_a_cut_buy_and_does_not_cancel_it_at_the_next_pass():
    from test_order_manager import DAY, et, manager, venue

    from kaibot.engine.targets import Target, reconcile_targets

    b, clock = venue()
    om, _, _ = manager(b, clock)
    clock.set(et(DAY, "15:50", 7))
    pol = ExecutionPolicy("near_close")
    t = Target("rule", "A", 10, "buy")

    def presend(tg, side, qty):
        return CashCut(4, f"{WITHHELD}cash: reduced to 4 of {qty:g} shares") if side == "buy" else None

    res = reconcile_targets(om, pol, [t], {}, now=clock(), session=DAY, sells_first=False, presend=presend)
    assert [(r.symbol, r.qty) for r in res.sent] == [("A", 4)]
    assert [(k, side) for k, side, _ in res.withheld] == [(t.key, "buy")]  # the rest is withheld (journalled once)
    n = len(b.orders)
    # the next pass: the cut buy still works; it is not cancelled for the 6 shares it does not add
    res2 = reconcile_targets(om, pol, [t], {}, now=clock(), session=DAY, sells_first=False, presend=presend)
    assert not res2.canceled and not res2.sent and len(b.orders) == n
    assert [k for k, _, _ in res2.withheld] == [t.key]


