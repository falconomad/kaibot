"""Audit 3, finding E-2, end to end in the engine: a held stock changes its ticker, the ledger adopts the change, and
the next weekly decision is still taken.

Alpaca renames the position before the open (B becomes B2). At the session start engine/corporate.py adopts it from
the venue's positions and the sourced record: the ledger's sleeve is renamed (`symbol_change`). The daily store keys
by the old ticker, so the evening's view has a column B (with no bar since the rename) and none for B2. The frozen
rule looked every held name up in the view: `KeyError: 'B2'` on every decision evening from then on, one
`multi_day_error` per process, no decision, and the renamed stock itself never sold.

Now the rule decides on the names the view has, and B2 is a sale of that decision (`not_in_daily_view`), as PR #275
said it would be ("a renamed holding is sold at the next close as `not_in_daily_view` until the daily store carries
the new ticker") and docs/ops/daily_bars.md says of a held stock missing from the store.

The venue is the two-session one of the #266 tests (test_corporate_actions_engine.Held); DAY2 is a Tuesday, so its
evening is the frozen rule's own weekly decision (for Wednesday's fill): the rule is `mom.TrendMomentum()` itself.
"""

from __future__ import annotations

from datetime import date

import numpy as np
from test_corporate_actions_engine import Feed, Held, _kinds, _rule
from test_failsafe_drills import DAY1, DAY2, MD, QTY
from test_live_daily_engine import daily_view

from kaibot.engine.daily import DailyData
from kaibot.strategies import momentum as mom

DAY3 = "2026-08-05"  # Wednesday: the fill session of DAY2's decision
RENAME = {"name_changes": [{"old_symbol": "B", "new_symbol": "B2", "process_date": DAY2, "id": "n1"}]}


def view_of_day2(px_b: float, b_has_a_bar: bool = False) -> DailyData:
    """The daily view of DAY2's evening: the columns the store has, B and SPY. After the rename Alpaca has no bar
    under the old ticker, so B's raw bar of DAY2 is missing and its adjusted close is the carried one (`b_has_a_bar`:
    the store still got one, for the test of that case)."""
    base = daily_view(px_b)  # 300 sessions to DAY1
    spy = float(base.raw_c[-1, 1]) * 1.001
    b = float(base.raw_c[-1, 0]) * 1.002 if b_has_a_bar else float("nan")

    def add(a, row):
        return np.vstack([a[1:], np.array([row], dtype=float)])

    carried = b if b_has_a_bar else float(base.sig_c[-1, 0])
    vol = float(base.raw_v[-1, 0]) if b_has_a_bar else float("nan")
    return DailyData(
        dates=np.r_[base.dates[1:], np.array([np.datetime64(DAY2, "D")])], symbols=list(base.symbols),
        sig_c=add(base.sig_c, [carried, spy]), sig_h=add(base.sig_h, [b * 1.01, spy * 1.01]),
        sig_l=add(base.sig_l, [b * 0.99, spy * 0.99]), raw_o=add(base.raw_o, [b, spy]),
        raw_c=add(base.raw_c, [b, spy]), raw_h=add(base.raw_h, [b * 1.01, spy * 1.01]),
        raw_l=add(base.raw_l, [b * 0.99, spy * 0.99]), v_first=add(base.v_first, [vol * 0.02, 4e4]),
        v_last=add(base.v_last, [vol * 0.02, 4e4]), raw_v=add(base.raw_v, [vol, 2e6]), stocks=base.stocks,
        spy=base.spy, sig_unfilled_c=add(base.sig_unfilled_c, [b, spy]))


class Renamed(Held):
    """The #266 account whose daily store also has DAY2's evening (still under the old ticker)."""

    b_has_a_bar = False

    def load(self, k: date, now):
        if str(k) == DAY2:
            return view_of_day2(self.px_b, self.b_has_a_bar)
        return super().load(k, now)


def _decisions(a) -> dict[str, dict]:
    return {x["session"]: x for *_, x in a.eng.journal.entries(kinds=("md_decision",)) if x["strategy"] == MD}


def _renamed(tmp_path, monkeypatch, cls=Renamed):
    """B held by the frozen rule since DAY1; renamed to B2 before DAY2's open; DAY2 run to its evening."""
    a = cls(tmp_path, monkeypatch, Feed(RENAME))
    _rule(a, mom.TrendMomentum())
    a.hold()
    assert _decisions(a)[DAY1]["note"] == "not a decision day"  # Monday evening: the weekly rule does not decide
    a.broker.symbol_change("B", "B2", day=DAY2)  # Alpaca, before DAY2's open
    a.ticks(a.open2, 0, 2)  # the session start: engine/corporate.py adopts the change
    b = a.eng.ledger.book(a.rid)
    assert (MD, "B") not in b.sleeves and b.sleeves[(MD, "B2")].qty == QTY
    assert "symbol_change_adopted" in _kinds(a) and a.eng.account_clean and a.eng.recon.last.diffs == []
    a.ticks(a.open2, 2, 390)
    a.after_close(a.open2)  # Tuesday evening: the weekly decision, for Wednesday's fill
    return a


def test_after_a_ticker_change_the_weekly_decision_is_taken_and_sells_the_renamed_holding(tmp_path, monkeypatch):
    a = _renamed(tmp_path, monkeypatch)
    assert "multi_day_error" not in _kinds(a), [e for e in a.store.tables["event"] if e["type"] == "multi_day_error"]
    dec = _decisions(a)[DAY2]
    assert dec["fill_session"] == DAY3 and dec["target"] is not None, "the rule decided"
    assert dec["held"] == {"B2": QTY} and dec["outside_view"] == {"B2": "not_in_daily_view"}
    assert dec["target"]["sell"] == [["B2", "not_in_daily_view"]]
    assert dec["target"]["reasons"] == ["sell B2: not_in_daily_view"]
    # the old ticker has no bar since the rename: outside the ranked universe, so never bought back under it
    assert dec["target"]["weights"] == [] and dec["target"]["features"]["ranked"] == 0
    assert dec["target"]["features"]["keep"] == [] and dec["target"]["features"]["buy"] == []
    (ev,) = [e["payload"] for e in a.store.tables["event"] if e["type"] == "multi_day_decision"
             and e["payload"]["session"] == DAY2]
    assert ev["decides"] and ev["sell"] == {"B2": "not_in_daily_view"} and ev["outside_view"] == dec["outside_view"]
    assert not [o for o in a.broker.orders.values() if o["symbol"] in ("B", "B2")]  # nothing sent on the evening

    # what the send of Wednesday's window will carry: B2 to zero. (The two-session venue has no Wednesday to send
    # it on; the send of such a sale runs on the fixture in tests/unit/test_held_outside_view.py and in the
    # simulation, tests/dst/test_dst_corporate_actions.py.)
    body = a.eng.daily._plan(a.rule, date.fromisoformat(DAY3), a.rid)
    assert body["decided"] == DAY2 and body["targets"] == [["B2", 0, "sell", "not_in_daily_view"]]
    assert "not_sent" not in body

    # the heartbeat of the fill day names the stock and the reason (also after a restart: it is read off the journal)
    for restarted in (False, True):
        eng = a.restart() if restarted else a.eng
        st = eng.daily.status(date.fromisoformat(DAY3))
        note = st["rules"][MD]["note"]
        assert "B2 (not in daily view)" in note and "not in the daily prices" in note and DAY3 in note
        assert "B2" in st["note"] and "engine off" not in st["note"]
        assert st["rules"][MD]["last_decision"] == DAY2


class StillHasABar(Renamed):
    b_has_a_bar = True


def test_when_the_store_still_has_a_bar_under_the_old_ticker_the_renamed_holding_is_still_sold(tmp_path,
                                                                                              monkeypatch):
    """The other way a store can look after a rename: the old key still got DAY2's bar. The renamed holding is sold
    all the same (the view has no B2). The rule then ranks the old ticker like any stock it does not hold (here it
    is the only one and is a buy): what the venue answers to an order under a ticker it no longer has is not this
    test's business (audit 3, E-1 and the corporate-action guard)."""
    a = _renamed(tmp_path, monkeypatch, StillHasABar)
    assert "multi_day_error" not in _kinds(a)
    dec = _decisions(a)[DAY2]
    assert dec["target"]["sell"] == [["B2", "not_in_daily_view"]] and dec["outside_view"] == {"B2": "not_in_daily_view"}
    assert dec["target"]["weights"] == [["B", 1.0]] and dec["target"]["features"]["ranked"] == 1
