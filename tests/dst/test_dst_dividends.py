"""Audit 4, T-7 (#1215): cash dividends at the simulated venue (tests/dst/dividends.py), and the DST world seeing them.

The venue (`Dividends` over the DST world's `FaultyBroker`) declares a dividend for an ex-date, entitles the shares it
holds at that session's open, and pays one to three sessions later with a `DIV` activity: sometimes a different net
amount, sometimes listed twice. The engine accrues it at the ex-date from its ex-date source (`ex_dividends`, as
`engine/dividends.ExDateDividends` serves it live) and matches the payment to the accrual (S78, #118).

The world (tests/dst/world.py) wires the venue and its ex-date record into its engine; its cash checks (invariant 1:
the ledger's cash against its journalled fills and dividends; 7 and 7b: against the venue's cash plus what the venue
owes on the accruals the engine journalled) see a dividend dropped or booked twice; a share of the seeds draw
dividends (`DIVIDEND_SHARE`, their own stream). A payment at a different net amount leaves the ledger's cash at the
accrued amount: fixed by #1307 (the engine books the difference); its scenario passes.
"""
from __future__ import annotations

from datetime import date

import pandas as pd
import pytest
import world
from dividends import Dividends
from scenarios import quiet
from world import (
    D1,
    D2,
    D3,
    DIVIDEND_IN_SEEDS,
    DIVIDEND_SHARE,
    Outage,
    Scenario,
    Venue,
    World,
    dividend_draw,
    et,
    minute_frames,
    run_scenario,
)

from kaibot.broker.faulty import NO_FAULTS, FaultyBroker, Forced
from kaibot.broker.protocol import OrderRequest
from kaibot.engine import corporate
from kaibot.engine.clock import SimClock
from kaibot.engine.ledger import Ledger
from kaibot.replay.history import HistoricalData


class DividendBroker(Dividends, FaultyBroker):
    pass


def venue(*forced: Forced):
    """B bought on D1 (10 shares), then the first bar of D2: the dividend of D2 is entitled before it."""
    frames = dict(minute_frames(1))
    clock = SimClock(et(D1, "09:40", 7))
    data = HistoricalData(frames, clock)
    sim = Venue(data.history, clock)
    b = DividendBroker(sim, 1, NO_FAULTS, forced=forced)
    b.advance(pd.Timestamp(et(D1, "09:39")))
    b.submit(OrderRequest("B", "buy", 10, "market", "day", "kb1-s-B-20260803-buy-1"))
    b.advance(pd.Timestamp(et(D1, "09:40")))
    assert sim.pos["B"]["qty"] == 10
    return b, sim, clock


def to(b, clock, day: str) -> None:
    clock.set(et(day, "09:30", 7))
    b.advance(pd.Timestamp(et(day, "09:30")))


def test_no_dividend_unless_forced_or_drawn():
    b, sim, clock = venue()
    to(b, clock, D2)
    to(b, clock, D3)
    assert b.ex_dividends(date.fromisoformat(D2), ["B"]) == [] and not b.receivable()
    assert not [a for a in sim.non_trade if a["activity_type"] == "DIV"]


def test_the_ex_date_is_known_before_the_open_and_the_payment_comes_sessions_later():
    b, sim, clock = venue(Forced("ca_dividend", f"B|{D2}", 0.25), Forced("ca_dividend_pay", f"B|{D2}", 2))
    asked = b.ex_dividends(date.fromisoformat(D2), ["B", "C"])  # the engine may ask before the venue's first bar
    assert [(x.symbol, x.ex_date, x.per_share) for x in asked] == [("B", D2, 0.25)]
    cash = sim.cash
    to(b, clock, D2)
    assert b.receivable() == 2.5 and sim.cash == cash  # entitled at the ex-date, not paid
    assert b.ex_dividends(date.fromisoformat(D2), ["B"]) == asked  # the same answer after the open
    to(b, clock, D3)
    assert not [a for a in sim.non_trade if a["activity_type"] == "DIV"]  # two sessions: not on D3
    nxt = asked[0].pay_date
    assert nxt > D3
    to(b, clock, nxt)
    rows = [a for a in sim.non_trade if a["activity_type"] == "DIV"]
    assert len(rows) == 1 and rows[0]["date"] == nxt and rows[0]["symbol"] == "B"
    assert float(rows[0]["net_amount"]) == 2.5 and sim.cash == pytest.approx(cash + 2.5)
    assert b.receivable() == 0
    assert [f for _, f, _ in b.log] == ["ca_dividend"]


def test_a_different_net_amount_and_a_row_listed_twice():
    b, sim, clock = venue(Forced("ca_dividend", f"B|{D2}", 0.5), Forced("ca_dividend_pay", f"B|{D2}", 1),
                          Forced("ca_dividend_net", f"B|{D2}", 0.9), Forced("ca_dividend_twice", f"B|{D2}", True))
    cash = sim.cash
    to(b, clock, D2)
    to(b, clock, D3)
    assert sim.cash == pytest.approx(cash + 4.5)  # 90% of 5.00, credited once
    rows = [a for a in b.activities(None, types=("DIV",))]
    assert len(rows) == 2 and rows[0] == rows[1] and rows[0]["net_amount"] == "4.5"
    assert len([a for a in sim.non_trade if a["activity_type"] == "DIV"]) == 1  # one payment at the venue


def test_a_symbol_not_held_at_the_open_earns_nothing():
    b, sim, clock = venue(Forced("ca_dividend", f"C|{D2}", 0.25))
    to(b, clock, D2)
    assert not b.receivable() and [f for _, f, _ in b.log] == []


def test_the_draw_is_the_seeds_and_stops_when_disarmed():
    b, sim, clock = venue()
    b.dividend_p = 1.0
    x = b.declared("B", D2)
    assert x is not None and x.per_share in (0.12, 0.25, 0.37, 0.5) and b.declared("B", D2) is x
    b2, _, _ = venue()
    b2.dividend_p, b2.armed = 1.0, False
    assert b2.declared("B", D2) is None


# ---------------------------------------------------------------- the engine against the dividend venue (part 2)
# B is bought in D1's window and held over D1's close; it goes ex on D2 at 0.37 a share and is paid on D3
EX_D2 = (Forced("ca_dividend", f"B|{D2}", 0.37), Forced("ca_dividend_pay", f"B|{D2}", 1))


def run(scenario: Scenario) -> tuple[World, world.Result]:
    w = World(scenario)
    return w, w.run()


def paid(w: World) -> list[dict]:
    return [a for a in w.sim.non_trade if a["activity_type"] == "DIV"]


def test_a_dividend_accrued_at_the_ex_date_and_paid_later_keeps_every_invariant():
    w, res = run(quiet({D1: ("B",)}, forced=EX_D2))
    assert res.ok, res.report()
    got = paid(w)
    assert len(got) == 1 and got[0]["date"] == D3 and float(got[0]["net_amount"]) > 0, got
    assert w.check.accrued == {("B", D2)} and w.check.kinds.get("div_accrual") == 1, w.check.kinds
    assert w.check.kinds.get("div_paid") == 1 and w.check.kinds.get("dividend") == 1, w.check.kinds


def test_a_dividend_still_owed_at_the_end_counts_as_the_venues():
    """Paid three sessions after D2, after the run: at quiescence the ledger has it, the venue's cash does not, and
    the venue's receivable on the engine's accrual makes up the difference."""
    w, res = run(quiet({D1: ("B",)}, forced=(EX_D2[0], Forced("ca_dividend_pay", f"B|{D2}", 3))))
    assert res.ok, res.report()
    assert not paid(w) and w.faulty.receivable(w.check.accrued) > 0


def test_a_dividend_listed_twice_is_booked_once():
    """The DIV row in every read twice (the same id), at the declared amount: the books still equal the venue.
    #1394 fixed (lane engine2c, #1439): no longer an xfail; `world.DIVIDEND_TWICE_IN_SEEDS` is still off."""
    w, res = run(quiet({D1: ("B",)}, forced=EX_D2 + (Forced("ca_dividend_twice", f"B|{D2}", True),)))
    assert res.ok, res.report()
    assert len(paid(w)) == 1


def test_a_dropped_dividend_is_caught(monkeypatch):
    """T-6's plant 5: the ledger never books a dividend. Its cash is no longer the fold of its journal (invariant
    1), and the venue's cash plus what it owes is more than the ledger's (7, 7b)."""
    monkeypatch.setattr(Ledger, "_dividend", lambda self, b, e: None)
    _, res = run(quiet({D1: ("B",)}, forced=EX_D2))
    assert not res.ok, f"the dropped dividend went unnoticed\n{res.report()}"
    assert any("the ledger's cash moved" in v for v in res.violations), res.report()


def test_a_doubled_dividend_is_caught(monkeypatch):
    """Plant: the payment is not matched to its accrual (S78 taken away), so it is booked a second time."""
    monkeypatch.setattr(corporate.CorporateActions, "_match_dividend_payments", lambda self, rows: list(rows))
    _, res = run(quiet({D1: ("B",)}, forced=EX_D2))
    assert not res.ok, f"the doubled dividend went unnoticed\n{res.report()}"
    assert any("the ledger's cash moved" in v for v in res.violations), res.report()


def test_a_dividend_paid_at_a_different_net_amount_keeps_the_books_equal():
    """Paid at 90% of the declared amount. The engine journals `dividend_difference`; its books must
    then follow the venue's cash (invariant 7). #1307 fixed (lane engine2a, #1430): no longer an xfail;
    `world.DIVIDEND_NET_IN_SEEDS` (the seeds' share) is still off, for its own change."""
    _, res = run(quiet({D1: ("B",)}, forced=EX_D2 + (Forced("ca_dividend_net", f"B|{D2}", 0.9),)))
    assert res.ok, res.report()


SOLD_BEFORE_IT_PAYS = {D1: ("B",), D2: ()}  # B is held over D2's open and sold in D2's window; paid on D3


def test_a_different_net_amount_after_the_stock_was_sold_is_no_violation():
    """Round 19, seed 20009: the true-up of a dividend of a stock no longer held is booked as an amount (`by`), and the
    ledger takes it whoever holds the stock. The checker's own fold skipped it: a violation that was none."""
    w, res = run(quiet(SOLD_BEFORE_IT_PAYS, forced=EX_D2 + (Forced("ca_dividend_net", f"B|{D2}", 0.9),)))
    assert res.ok, res.report()
    assert w.check.kinds.get("dividend") == 2 and w.check.fills_qty.get("B", 0) == 0, w.check.kinds


@pytest.mark.parametrize("factor", [2.0, 0.0])
def test_a_wrong_or_missing_difference_after_the_stock_was_sold_is_still_caught(monkeypatch, factor):
    """Plant: the difference is booked twice over, or not at all. The checker folds what the journal says, so the
    venue's cash is what shows it (invariants 7 and 7b)."""
    real = corporate.CorporateActions._true_up_dividend
    monkeypatch.setattr(corporate.CorporateActions, "_true_up_dividend",
                        lambda self, accrual, aid, diff: real(self, accrual, aid, factor * diff))
    _, res = run(quiet(SOLD_BEFORE_IT_PAYS, forced=EX_D2 + (Forced("ca_dividend_net", f"B|{D2}", 0.9),)))
    assert any("the ledger's cash moved" in v for v in res.violations), res.report()


def test_a_difference_the_ledger_does_not_book_after_the_sale_is_still_caught(monkeypatch):
    """Plant: it is journalled and not folded. The checker's fold has it, the ledger does not (invariant 1)."""
    monkeypatch.setattr(Ledger, "_dividend_by", staticmethod(lambda b, symbol, amount, by: None))
    _, res = run(quiet(SOLD_BEFORE_IT_PAYS, forced=EX_D2 + (Forced("ca_dividend_net", f"B|{D2}", 0.9),)))
    assert any("is not the run's amount plus its journalled fills" in v for v in res.violations), res.report()


@pytest.mark.parametrize("pay,down", [(1, 1410), (1, 1500), (3, 1410)])
def test_an_ex_date_the_engine_slept_through_is_accrued_at_its_next_session_and_paid_once(pay, down):
    """R19-ENGINE-4: down from before D2's open to D3 (09:10, or 10:40, when the payment is already there). Before, the
    payment alone booked it, or nothing at a venue that never pays."""
    w, res = run(quiet({D1: ("B",)}, forced=(EX_D2[0], Forced("ca_dividend_pay", f"B|{D2}", pay)),
                       outages=(Outage(et(D2, "09:20"), down),)))
    assert res.ok, res.report()
    assert w.check.accrued == {("B", D2)} and w.check.kinds.get("div_accrual") == 1, w.check.kinds
    assert w.check.kinds.get("dividend") == 1 and w.check.kinds.get("div_paid", 0) == (pay == 1), w.check.kinds


def test_a_share_of_the_seeds_draws_dividends_from_its_own_stream():
    """The seeds' dividends: about DIVIDEND_SHARE of the seeds draw them, only on the live process's engine with three
    stocks (not the big book, not the retired intraday build), and nothing else a seed draws moves (the plan, the
    outages, the faults are the same with the draw on and off)."""
    drawn = [s for s in range(1, 401) if dividend_draw(s)[0] > 0]
    assert 0.2 * 400 < len(drawn) < 0.4 * 400, len(drawn)
    assert DIVIDEND_SHARE == 0.3
    for s in drawn[:20]:
        on, off = Scenario.from_seed(s, dividends=True), Scenario.from_seed(s, dividends=False)
        assert on.dividend_p == dividend_draw(s)[0] and off.dividend_p == 0
        assert Scenario.from_seed(s).dividend_p == (on.dividend_p if DIVIDEND_IN_SEEDS else 0)
        assert Scenario.from_seed(s, book_loop=False, dividends=True).dividend_p == 0
        assert (on.plan, on.ready, on.outages, on.flatten, on.profile, on.watchdog, on.forced) == (
            off.plan, off.ready, off.outages, off.flatten, off.profile, off.watchdog, off.forced)
    assert all(Scenario.from_seed(s, book=80, rule="scripted", dividends=True).dividend_p == 0 for s in drawn[:3])


def test_shares_bought_in_the_ex_date_session_earn_nothing():
    """B is bought in D2's window and goes ex on D2: the venue held none at D2's open and pays nothing; the engine's
    books must not carry the dividend either (invariant 7, 7b). #1395 fixed (lane engine2c, #1439): no longer an
    xfail; `world.DIVIDEND_IN_SEEDS` is still off."""
    w, res = run(quiet({D2: ("B",)}, forced=(Forced("ca_dividend", f"B|{D2}", 0.37),)))
    assert not paid(w) and not w.faulty.receivable()
    assert res.ok, res.report()


def test_seed_130_with_dividends_keeps_the_books_equal_1779():
    """`run_seed.py 130 --dividends`: the seed's own draw with every dividend kind on. #1779 is fixed (a dividend and a
    spin-off of C on one ex-date no longer leave the ledger above the venue), so this is a plain regression test now.
    Still to do (#1841): turn world.DIVIDEND_*_IN_SEEDS on and make `dividend` a required row of reach.py again."""
    res = run_scenario(Scenario.from_seed(130, dividends=True))
    assert res.ok, res.report()
