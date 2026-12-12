"""T-3 (fourth audit, P1; soak seed 2797083388): a buy fills in three executions, one execution's activity arrives
after a split has been booked. The venue split the whole holding; the ledger had split the shares it had booked and
then added the late execution at its pre-split quantity (11 x 3 = 33 at the venue, 7 x 3 + 4 = 25 in the books), so
the reconciliation stayed not ok and the next decision's buys were never made.

The rule (`ledger.in_split_terms`): a fill folded after a booked split whose trade time is before that split's ex-date
is booked in post-split terms exactly once (quantity x ratio, price / ratio, the cash unchanged); a whole split whose
fraction the venue paid in cash is re-trued to the venue's whole count. Forward and reverse, whole and fractional.

The checker's own fold of the journal (world.py, `fills_qty`) learns the same rule in QA's change (see the T-3
issue); until then its "fold of its journalled fills" message is the only violation these runs may show."""

from __future__ import annotations

import pytest
from scenarios import quiet_in
from world import D1, D2, D3, SUMMER
from world import run_scenario as run

from kaibot.broker.faulty import Forced

BUY = f"-B-{D1.replace('-', '')}-buy"  # D1's buy of B (not the carry of the rest)
CHECKER_FOLD = "fold of its journalled fills"  # the checker's fold before QA's T-3 change


def _late_execution_after_split(ratio: float, mode: str = "cash_in_lieu"):
    # D1 15:50: buy B, filled 11 of 23 in three executions (4, 4, 3); the first execution's activity is invisible for
    # 1100 minutes (after the split before D2's open); B splits before D2's first bar
    return quiet_in(SUMMER, {D1: ("B",), D3: ("B", "C")},
                    forced=(Forced("partial_fill", BUY, 0.5), Forced("partial_n", BUY, 3),
                            Forced("fill_dropped", "::1|B|buy", 1100), Forced("ca_split", f"B|{D2}", ratio),
                            Forced("ca_split_fraction", f"B|{D2}", mode)))


@pytest.mark.parametrize("ratio, mode", [(3.0, "cash_in_lieu"), (1.5, "cash_in_lieu"), (1.5, "kept"),
                                         (0.5, "cash_in_lieu"), (0.5, "kept")],
                         ids=["3-for-1", "3-for-2-cash", "3-for-2-kept", "1-for-2-cash", "1-for-2-kept"])
def test_a_late_execution_after_a_split_is_booked_in_post_split_terms(ratio, mode):
    res = run(_late_execution_after_split(ratio, mode))
    trace = "\n".join(res.trace)
    assert f"fault ca_split B {ratio:g}" in trace, res.report()
    assert "partial_fill" in trace and " in 3" in trace, res.report()
    split_at = next(i for i, t in enumerate(res.trace) if "fault ca_split B" in t)
    late = [i for i, t in enumerate(res.trace) if " fill " in t and "::1 " in t and BUY in t]
    assert late and late[0] > split_at, res.report()  # the execution's activity came after the split
    bad = [v for v in res.violations if CHECKER_FOLD not in v]
    assert not bad, res.report()  # books equal to the venue (7b), reconciliation ok, the later decision's buys made
