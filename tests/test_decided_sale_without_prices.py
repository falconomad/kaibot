"""#2087: a sale the rule decided goes out also when the send cannot use the evening's prices any more: the engine
restarted since the decision and the store moved or lost its marker, or a stock of the plan fails the price check now.
Both branches planned only the sales left from an earlier send, so the decided sale waited for the late send of the next
session with usable prices (M9 1.4). A sale needs no price; buys and resizes do, and they still wait for the late send
(tests/unit/test_m9_late_send.py: nothing is sold or bought twice)."""

from __future__ import annotations

from datetime import date

import pytest
from test_held_outside_view_engine import DAY2, DAY3, _decisions, _renamed

from kaibot.engine import live_daily as ld
from kaibot.strategies.base import TargetList

SALE = ["B2", 0, "sell", "not_in_daily_view"]


def _gone(a, how):
    """The prices as the restarted engine finds them."""
    read = a.load

    def load(k, now):
        if how == "gone":
            raise ld.DataNotReady(f"the daily store has no SPY bar for {k}")
        if how == "failed check":
            raise ld.StoreFailedCheck("SPY bad_price")
        view = read(k, now)
        view.dropped = {"B2": "1 bad bar in 1 key: B2 bad_price"}
        return view

    if how != "fine":
        a.load = load


@pytest.mark.parametrize("how", ["fine", "gone", "failed check", "a stock of the plan fails"])
def test_a_restarted_engine_plans_the_decided_sale_whatever_became_of_the_prices(tmp_path, monkeypatch, how):
    a = _renamed(tmp_path, monkeypatch)
    assert _decisions(a)[DAY2]["target"]["sell"] == [SALE[::3]]
    _gone(a, how)
    a.restart()
    body = a.eng.daily._plan(a.eng.daily.rules[0], date.fromisoformat(DAY3), a.rid)
    assert body["decided"] == DAY2 and body["targets"] == [SALE]
    waiting = [e for e in a.store.tables["event"] if e["type"] == "multi_day_waiting"]
    assert bool(waiting) is (how != "fine")  # and it says that the rest of the plan waits


def test_only_what_the_decision_sells_is_sold():
    tl = TargetList("r", date(2026, 8, 4), {"KEEP": 1.0, "BUY": 1.0, "ASIS": 1.0}, features={
        "sell": {"RANK": "rank"}, "kept_as_is": {"ASIS": "failed the check"}})
    held = {s: (5.0, 10.0) for s in ("KEEP", "ASIS", "RANK", "LATE")}
    # LATE: held, not wanted and without a reason of its own (a buy booked late): sold as "rank", as in the full plan
    assert ld.decided_sales(tl, held) == {"RANK": "rank", "LATE": "rank"}
    odd = TargetList("r", date(2026, 8, 4), {"KEEP": 1.0}, features={"kept_as_is": {"ASIS": "x"}})
    assert ld.decided_sales(odd, held) == {"RANK": "rank", "LATE": "rank"}
    assert ld.decided_sales(tl, {}) == {}
