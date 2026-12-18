"""#1779 (DST seed 130 with dividends, invariant 7b). Written before the fix.

A stock C held over the close spins off CW (one CW per two C) and pays a cash dividend, both on the same ex-date. The
spin-off's CW shares arrive at that open: they were not held over the last close, so a dividend of CW going ex the
same day is not theirs (the venue pays none). The ex-date accrual took every CW share the sleeves held when it ran
and booked 0.25 x 19 = 4.75 the venue never paid: the ledger's cash stayed 4.75 above the venue's for good.

The same holds for the acquirer's shares a stock-for-stock merger credits on the ex-date. Shares a corporate action
delivered BEFORE the ex-date were held over the close and do accrue."""

from __future__ import annotations

import pytest
from test_audit4_1394_1395_dividends import HELD, _bought_today

from kaibot.engine.dividends import ExDividend, receivable

PARENT_DIV, CHILD_DIV = 0.5, 0.25


def _ex(eng, on: str, per: dict[str, float]):
    eng.ex_dividends = lambda day, syms: [ExDividend(s, str(day), per[s], "2026-08-20")
                                          for s in sorted(syms) if s in per and str(day) == on]


def _spin(eng, b, on: str, qty: float = 9.0):
    eng._book("spinoff", {"run_id": b.run_id, "symbol": "A", "new_symbol": "AW", "ex_date": on, "qty": qty,
                          "cost": 9.0, "ref": f"spin:A:AW:{on}"})


def _accruals(eng) -> dict[str, dict]:
    return {x["symbol"]: x for *_, x in eng.journal.entries(kinds=("div_accrual",))}


def test_1779_a_spin_off_on_the_dividend_ex_date_accrues_nothing_on_the_new_shares(tmp_path):
    eng, broker, clock, store, b = _bought_today(tmp_path)
    day = str(clock().date())
    _spin(eng, b, day)
    assert sum(s.qty for s in b.holders("AW")) == pytest.approx(9.0)
    _ex(eng, day, {"A": PARENT_DIV, "AW": CHILD_DIV})
    cash0 = b.cash
    eng._corporate_actions(clock().date())
    eng._corporate_actions(clock().date())  # the late re-run of the same session
    acc = _accruals(eng)
    assert "AW" not in acc, acc
    assert acc["A"]["amount"] == pytest.approx(PARENT_DIV * HELD)  # the parent's held-over shares only (#1395)
    assert b.cash - cash0 == pytest.approx(PARENT_DIV * HELD)
    assert receivable(eng.journal.entries(kinds=("div_accrual", "div_paid"))) == pytest.approx(PARENT_DIV * HELD)


def test_1779_spun_off_shares_held_over_the_close_accrue(tmp_path):
    """The spin-off went ex the session before: its shares were held over the last close and earn the dividend."""
    eng, broker, clock, store, b = _bought_today(tmp_path)
    day = str(clock().date())
    _spin(eng, b, "2026-08-03")
    held = sum(s.qty for s in b.holders("AW"))
    _ex(eng, day, {"AW": CHILD_DIV})
    eng._corporate_actions(clock().date())
    assert _accruals(eng)["AW"]["amount"] == pytest.approx(CHILD_DIV * held)


def test_1779_a_stock_merger_on_the_ex_date_accrues_nothing_on_the_acquirers_new_shares(tmp_path):
    eng, broker, clock, store, b = _bought_today(tmp_path)
    day = str(clock().date())
    eng._book("stock_merger", {"run_id": b.run_id, "symbol": "A", "new_symbol": "ACQ", "ex_date": day,
                               "ratio": 0.5, "qty": float(int(sum(s.qty for s in b.holders("A")) * 0.5)),
                               "ref": f"merge:A:ACQ:{day}"})
    assert b.holders("ACQ") and not b.holders("A")
    _ex(eng, day, {"ACQ": CHILD_DIV})
    eng._corporate_actions(clock().date())
    assert "ACQ" not in _accruals(eng)
