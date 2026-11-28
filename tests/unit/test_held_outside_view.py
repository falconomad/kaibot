"""Audit 3, finding E-2: a held name the evening's daily view has no column for must not stop the rule's decision.

The weekly decision looked every held name up in the view (strategies/momentum.py, `DailyView.col`: a plain dict
lookup). One held name without a column (a ticker change the ledger adopted, a spin-off's shares whose sale has not
filled by a decision evening, a key that left the store) raised KeyError on every decision evening: nothing was sold
by rank, trend or gap any more, nothing was bought, the unknown name itself was never sold, and the heartbeat said
"engine off then?".

What is registered (docs/prereg/trend_momentum.md, choice 6: a holding that drops out of the ranked universe is sold;
PR #275 "still not safe": a renamed holding is sold as `not_in_daily_view`; docs/ops/daily_bars.md): such a name is
sold. So the rule decides on the held names the view has, and the others are sales of that decision, each with its
reason (`not_in_daily_view`; `spin_off_adopted` for a spin-off's shares).

The harness is the parity harness of test_live_daily.py: the frozen rule on the committed fixture, on SimBroker.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import time

import numpy as np
import pytest
from test_live_daily import EQ0, I0, RID, Harness, _at, live_book_limits, venue_orders

from kaibot.broker.sim import AuctionImpactCosts
from kaibot.engine import daily_report as dr
from kaibot.engine import live_daily as ld
from kaibot.engine.daily import DailyData
from kaibot.engine.ledger import price_key
from kaibot.strategies import momentum as mom

NEWCO, DONOR, QTY, PX = "NEWCO", "P00", 10.0, 50.0
SECOND = I0 + 6  # the second weekly decision evening (Tue 7 Feb 2023): six names held, one sold by rank, one bought
THIRD = I0 + 11  # the third (Tue 14 Feb 2023)


@pytest.fixture(scope="module")
def data() -> DailyData:
    m, _ = dr.load_fixture(dr.FIXTURE)
    return DailyData.from_market(m)


def harness(data, tmp_path) -> Harness:
    """The parity harness; its venue can also trade NEWCO (the donor's bars and volatility), as a real venue trades
    a ticker the daily store does not have."""
    s = mom.TrendMomentum()
    tmp_path.mkdir(parents=True, exist_ok=True)
    h = Harness(data, s, ld.live_builder(s, live_book_limits(s)), tmp_path)
    h.broker.bars.frames[NEWCO] = h.broker.bars.frames[DONOR]
    h.broker.costs = AuctionImpactCosts(
        sigma=lambda sym, day: data.sigma_at(data.index_of(day), data.col(DONOR if sym == NEWCO else sym)), mult=1.0)
    return h


def mark(h: Harness, i: int) -> dict:
    """The close's marks of the names the daily data has (a name outside it has no daily close: held at cost)."""
    d, name = h.d, h.strategy.name
    prices = {price_key(name, s): float(d.raw_c[i, d.col(s)]) for s in h.account.held(name)
              if s in d._col and np.isfinite(d.raw_c[i, d.col(s)])}
    return {"run_id": RID, "session": str(d.day(i)), "prices": prices, "pnl_venue": 0.0, "pnl_shadow": 0.0}


def drive(h: Harness, first: int, last: int, before_evening=None) -> None:
    """`Harness.run`'s session loop for the sessions first..last: the window's ticks, the closing print, the booking,
    the mark, then the evening's decision. `before_evening(i)` runs after the mark, before the decision."""
    d = h.d
    for i in range(first, last + 1):
        day = d.day(i)
        h.account.recon.check("session_start")
        h.clock.set(_at(day, time(9, 30)))
        h.broker.advance(_at(day, time(9, 30)))
        for minute in (49, 50, 51, 52, 53, 55, 56, 57, 58):
            h.clock.set(_at(day, time(15, minute)))
            h.live.sync()
            h.live.send(day)
        h.clock.set(_at(day, time(15, 59)))
        h.broker.advance(_at(day, time(15, 59)))
        h.clock.set(_at(day, time(16, 30)))
        h.live.sync()
        m = mark(h, i)
        h.account.ledger.apply("mark", m)
        h.journal.append("mark", m)
        if before_evening is not None:
            before_evening(i)
        h.live.after_close(day)
        h.live.after_close(day)  # the next tick: decided once


def hold_newco(h: Harness, i: int) -> None:
    """The rule's book holds ten shares of NEWCO, and so does the venue (as after engine/corporate.py booked a
    `symbol_change`, or a `spinoff` whose sale has not filled): a name the daily view has no column for."""
    body = {"run_id": RID, "strategy": h.strategy.name, "symbol": NEWCO, "side": "buy", "qty": QTY, "px": PX,
            "fees": 0.0, "activity": "e2-newco", "session": str(h.d.day(i))}
    h.journal.append("fill", body)
    h.account.ledger.apply("fill", body)
    h.broker.pos[NEWCO] = {"qty": QTY, "avg_entry_price": PX}
    h.broker.cash -= QTY * PX  # the venue paid for them too: the books agree to the cent


def decisions(h: Harness) -> dict[str, dict]:
    return {b["session"]: b for *_, b in h.journal.entries(kinds=("md_decision",))
            if b["strategy"] == h.strategy.name}


def sends(h: Harness) -> dict[str, dict]:
    return {b["session"]: b for *_, b in h.journal.entries(kinds=("md_send",)) if b["strategy"] == h.strategy.name}


# ---------------------------------------------------------------- the auditor's probe 3, inverted


def test_a_held_name_outside_the_view_is_sold_and_the_other_holdings_are_judged_as_usual(data, tmp_path):
    """The book holds six names of the fixture and NEWCO on the second decision evening. The rule decides: NEWCO is
    a sale of that decision (`not_in_daily_view`), and every other holding gets exactly the judgement it gets in the
    same run without NEWCO (five kept, P25 sold by rank, P27 bought). The next session's send carries NEWCO's sale
    with the rest, the venue fills it, and the following decision is the one of the run without NEWCO."""
    ref = harness(data, tmp_path / "ref")
    ref.live.after_close(data.day(I0 - 1))
    drive(ref, I0, THIRD)
    h = harness(data, tmp_path / "newco")
    h.live.after_close(data.day(I0 - 1))
    drive(h, I0, THIRD, before_evening=lambda i: hold_newco(h, i) if i == SECOND else None)

    evening, fill, nxt = str(data.day(SECOND)), str(data.day(SECOND + 1)), str(data.day(THIRD))
    want, got = decisions(ref)[evening], decisions(h)[evening]
    assert want["target"] is not None and len(want["held"]) == 6 and want["target"]["sell"] == [["P25", "rank"]]
    assert got["target"] is not None, "the rule decided"
    assert got["held"] == {**want["held"], NEWCO: QTY}
    assert got["outside_view"] == {NEWCO: "not_in_daily_view"} and "outside_view" not in want
    # NEWCO: a sale of the decision, with its reason, after the rule's own sales
    assert got["target"]["sell"] == [*want["target"]["sell"], [NEWCO, "not_in_daily_view"]]
    assert f"sell {NEWCO}: not_in_daily_view" in got["target"]["reasons"]
    # every other holding and every buy: as in the run without NEWCO
    assert got["target"]["weights"] == want["target"]["weights"]
    for k in ("keep", "buy", "ranked", "sell_when", "resize"):
        assert got["target"]["features"][k] == want["target"]["features"][k], k
    assert NEWCO not in got["target"]["features"]["sell_when"]  # the rule has no reading of a name it cannot see

    # the send of the fill session: NEWCO's full sale beside the decision's own orders, which are unchanged
    a, b = sends(ref)[fill], sends(h)[fill]
    assert [t for t in b["targets"] if t[0] != NEWCO] == a["targets"]
    assert [t for t in b["targets"] if t[0] == NEWCO] == [[NEWCO, 0, "sell", "not_in_daily_view"]]
    day = fill
    mine = [o for o in venue_orders(h.broker) if o[0] == day]
    assert sorted(o for o in mine if o[1] != NEWCO) == [o for o in venue_orders(ref.broker) if o[0] == day]
    assert [o for o in mine if o[1] == NEWCO] == [(day, NEWCO, "sell", QTY, "day")]
    (order,) = [o for o in h.broker.orders.values() if o["symbol"] == NEWCO]
    assert order["status"] == "filled" and order["client_order_id"].endswith(f"-{NEWCO}-{day.replace('-', '')}-sell-1")
    assert NEWCO not in h.account.held(h.strategy.name) and NEWCO not in h.broker.positions()
    assert h.account.recon.check("test").diffs == []

    # the week after: nothing outside the view, the same decision as the run without NEWCO
    assert decisions(h)[nxt]["target"] == decisions(ref)[nxt]["target"] and "outside_view" not in decisions(h)[nxt]
    assert decisions(h)[nxt]["held"] == decisions(ref)[nxt]["held"]

    # the event and the heartbeat name the symbol and the reason
    (ev,) = [b for k, b in h.events if k == "multi_day_decision" and b["session"] == evening]
    assert ev["decides"] and ev["sell"] == {"P25": "rank", NEWCO: "not_in_daily_view"}
    assert ev["outside_view"] == {NEWCO: "not_in_daily_view"}
    assert not [b for k, b in h.events if k == "multi_day_error"]


def test_the_heartbeat_names_the_held_name_outside_the_view_on_its_fill_day(data, tmp_path):
    h = harness(data, tmp_path)
    h.live.after_close(data.day(I0 - 1))
    drive(h, I0, SECOND, before_evening=lambda i: hold_newco(h, i) if i == SECOND else None)
    fill = data.day(SECOND + 1)
    st = h.live.status(fill)
    note = st["rules"]["trend_momentum"]["note"]
    assert NEWCO in note and "not in the daily prices" in note and str(fill) in note
    assert NEWCO in st["note"]
    assert "note" not in h.live.status(data.day(SECOND + 2))["rules"]["trend_momentum"]  # the fill day's note only


def test_three_decision_evenings_with_only_a_name_outside_the_view_all_decide(data, tmp_path):
    """The probe as the auditor ran it: NEWCO in the ledger from the first evening, never at the venue (so its sale
    cannot go out: the reconciliation holds it back) and never in the view. Each of the three weekly decision
    evenings journals a target list, and each lists NEWCO as a sale: no evening raises."""
    h = harness(data, tmp_path)
    body = {"run_id": RID, "strategy": h.strategy.name, "symbol": NEWCO, "side": "buy", "qty": QTY, "px": PX,
            "fees": 0.0, "activity": "probe-1", "session": str(data.day(I0 - 1))}
    h.journal.append("fill", body)
    h.account.ledger.apply("fill", body)
    decided = []
    for i in range(I0 - 1, I0 + 12):
        day = data.day(i)
        h.clock.set(_at(day, time(16, 30)))
        decided += [(str(day), r) for r in h.live.after_close(day)]
    recs = decisions(h)
    lists = [d for d, b in recs.items() if b["target"] is not None]
    assert len(decided) == 13 and len(lists) == 3
    for d in lists:
        assert [NEWCO, "not_in_daily_view"] in recs[d]["target"]["sell"]
        assert NEWCO not in dict(recs[d]["target"]["weights"])
    assert not [b for k, b in h.events if k == "multi_day_error"]


# ---------------------------------------------------------------- a spin-off's shares still held on a decision evening


class AdoptedAccount:
    """The harness's account, with `Account.adopted`: NEWCO came from a spin-off (the engine's `EngineAccount`
    reads the sleeve's `origin`)."""

    def __init__(self, inner) -> None:
        self._inner = inner

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def adopted(self, strategy: str) -> dict[str, str]:
        return {NEWCO: "spin_off_adopted"} if NEWCO in self._inner.held(strategy) else {}


def test_a_spin_off_s_shares_still_held_on_a_decision_evening_keep_their_own_reason(data, tmp_path):
    """A spin-off's sale that has not filled by a decision evening: the same KeyError before. The shares are a sale
    of the decision under the reason the send gives them (`spin_off_adopted`: sold whatever the rule decided)."""
    h = harness(data, tmp_path)
    h.live.account = AdoptedAccount(h.account)
    h.live.after_close(data.day(I0 - 1))
    drive(h, I0, SECOND + 1, before_evening=lambda i: hold_newco(h, i) if i == SECOND else None)
    got = decisions(h)[str(data.day(SECOND))]
    assert got["target"] is not None and got["outside_view"] == {NEWCO: "spin_off_adopted"}
    assert got["target"]["sell"][-1] == [NEWCO, "spin_off_adopted"]
    b = sends(h)[str(data.day(SECOND + 1))]
    assert [t for t in b["targets"] if t[0] == NEWCO] == [[NEWCO, 0, "sell", "spin_off_adopted"]]
    assert NEWCO not in h.account.held(h.strategy.name)


# ---------------------------------------------------------------- a decision that cannot be taken says why


FAILS = {True}  # while it holds anything, `Raises` raises


@dataclass(frozen=True)
class Raises(mom.TrendMomentum):
    """trend_momentum's neighbour name and settings; its decision raises as the rule did on a held name it could
    not look up."""

    name: str = "trend_momentum~raises"
    symbol: str = "P18"

    def on_event(self, ctx):
        if not FAILS or not self.decision_day(ctx.session, ctx.fill_session):
            return super().on_event(ctx)
        raise KeyError(self.symbol)


def two_rules(data, tmp_path, first) -> Harness:
    """The harness with two rules: `first`, then the frozen rule."""
    h = harness(data, tmp_path)
    real = h.strategy
    rules = [ld.Rule(first, ld.live_builder(first, live_book_limits(real))), ld.Rule(real, h.builder)]
    h.live = ld.LiveDaily(h.broker, h.journal, h.clock, rules, lambda k, now: ld.as_of(data, data.index_of(k)),
                          h.account, next_session=lambda k: data.day(data.index_of(k) + 1),
                          prev_session=lambda k: data.day(data.index_of(k) - 1),
                          event=lambda kind, body: h.events.append((kind, body)))
    h.live.startup()
    return h


def test_one_rule_s_failed_decision_never_stops_another_rule_and_says_its_real_reason(data, tmp_path):
    """A rule whose decision raises (here KeyError('P18'), a name it holds): the rule after it still decides; the
    failing rule has no record (it is tried again), one `multi_day_error` event names the step, the rule, the
    session, the error and the symbol, however many ticks repeat it, and the heartbeat says the real reason from
    that evening on. At the send, the no-decision note says it too, not "engine off then?"."""
    bad = Raises()
    h = two_rules(data, tmp_path, bad)
    body = {"run_id": RID, "strategy": bad.name, "symbol": "P18", "side": "buy", "qty": 1.0, "px": 10.0, "fees": 0.0,
            "activity": "e2-p18", "session": str(data.day(I0 - 1))}
    h.journal.append("fill", body)
    h.account.ledger.apply("fill", body)
    for i in range(I0 - 1, I0 + 2):  # Fri 27, Mon 30, Tue 31 Jan: the third evening is the weekly decision
        h.clock.set(_at(data.day(i), time(16, 30)))
        done = h.live.after_close(data.day(i))
        h.live.after_close(data.day(i))  # the next tick
    evening, fill = data.day(I0 + 1), data.day(I0 + 2)
    assert done == ["trend_momentum"], "the frozen rule decided although the rule before it raised"
    assert h.live.decision("trend_momentum", evening)["target"] is not None
    assert h.live.decision(bad.name, evening) is None
    errors = [b for k, b in h.events if k == "multi_day_error"]
    assert errors == [{"step": "decision", "strategy": bad.name, "session": str(evening), "fill_session": str(fill),
                       "error": "KeyError: 'P18'", "symbol": "P18"}]
    row = h.live.status(evening)["rules"][bad.name]
    assert "KeyError: 'P18'" in row["note"] and "P18" in row["note"] and "failed" in row["note"]
    assert "engine off" not in row["note"]
    assert "note" not in h.live.status(evening)["rules"]["trend_momentum"]

    # the next session's window: still no decision for the failing rule; its note is the real reason
    for minute in (50, 51):
        h.clock.set(_at(fill, time(15, minute)))
        h.live.sync()
        h.live.send(fill)
    (miss,) = [b for k, b in h.events if k == "multi_day_no_decision" and b["strategy"] == bad.name]
    assert "KeyError: 'P18'" in miss["note"] and "engine off" not in miss["note"] and "P18" in miss["note"]
    note = h.live.status(fill)["rules"][bad.name]["note"]
    assert note.startswith("no decision today: the decision after the close of") and "KeyError: 'P18'" in note
    assert len([b for k, b in h.events if k == "multi_day_error" and b.get("step") == "decision"]) == 1


def test_a_decision_that_works_again_clears_the_failure(data, tmp_path):
    bad = Raises()
    h = two_rules(data, tmp_path, bad)
    evening = data.day(I0 + 1)
    h.clock.set(_at(evening, time(16, 30)))
    assert h.live.after_close(evening) == ["trend_momentum"]
    assert "failed" in h.live.status(evening)["rules"][bad.name]["note"]
    FAILS.clear()  # the next tick: the rule answers again
    try:
        assert h.live.after_close(evening) == [bad.name]
    finally:
        FAILS.add(True)
    assert h.live.decision(bad.name, evening)["target"] is not None
    assert "note" not in h.live.status(evening)["rules"][bad.name]
    assert len([b for k, b in h.events if k == "multi_day_error"]) == 1


def test_the_books_agree_after_the_sale(data, tmp_path):
    """The cash side of the first test: NEWCO bought at 50 and sold at the donor's closing print, to the cent."""
    h = harness(data, tmp_path)
    h.live.after_close(data.day(I0 - 1))
    drive(h, I0, SECOND + 1, before_evening=lambda i: hold_newco(h, i) if i == SECOND else None)
    assert h.account.cash() == pytest.approx(h.broker.cash, abs=0.01)
    assert h.account.cash() != pytest.approx(EQ0, abs=1.0)  # (the run trades)


def test_a_damaged_journal_is_never_turned_into_a_note(data, tmp_path, monkeypatch):
    """#551 stays as it was: journal damage met inside the decision step is raised to the engine's pass (which
    stops at that step), not kept as a rule's failed decision."""
    from kaibot.engine.journal import JournalCorrupt

    h = harness(data, tmp_path)
    evening = data.day(I0 + 1)
    h.clock.set(_at(evening, time(16, 30)))

    def damaged(self, closed, late=False, only=None):
        raise JournalCorrupt("entry 7 fails its checksum")

    monkeypatch.setattr(ld.LiveDaily, "_decide", damaged)
    with pytest.raises(JournalCorrupt):
        h.live.after_close(evening)

    def fails_on_damage(self, closed, late=False, only=None):
        self.journal.damage = JournalCorrupt("entry 7 fails its checksum")  # found by a read, then something else
        raise ValueError("unreadable entry")

    monkeypatch.setattr(ld.LiveDaily, "_decide", fails_on_damage)
    with pytest.raises(ValueError):
        h.live.after_close(evening)
    assert not [b for k, b in h.events if k == "multi_day_error"]
    assert "note" not in h.live.status(evening)["rules"]["trend_momentum"]
