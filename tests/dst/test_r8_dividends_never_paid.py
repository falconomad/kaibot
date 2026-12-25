"""R8-ENGINE-1: the paper account pays no dividends, so an unpaid one is no cash difference. Written before the fix.

Ten days after its pay date an unpaid dividend left the expected cash (E46-7): from about 10 January every buy would
have been blocked, with a critical alarm each time, until the owner accepted money that can never come. Now the venue
says whether it pays dividends at all (`pays_dividends`). Where it never does, the unpaid one stays in the expected cash
and is said once as information. Where it does, the old rule stands. Nothing else is tolerated: the cash check's
tolerance is the same and any other difference still blocks."""

from __future__ import annotations

import random
from datetime import date, timedelta

import pytest
import world as W
from test_ledger_engine import D2, carried, rows

from kaibot.broker.alpaca import AlpacaPaper
from kaibot.broker.faulty import NO_FAULTS
from kaibot.engine.dividends import ExDividend, receivable_date, venue_pays
from kaibot.engine.fence import FencedBroker

DAYS = ("2026-12-28", "2026-12-29", "2026-12-30", "2026-12-31", "2027-01-04", "2027-01-05", "2027-01-06", "2027-01-07",
        "2027-01-08", "2027-01-11", "2027-01-12", "2027-01-13", "2027-01-14")


# ---------------------------------------------------------------- the whole engine, over the New Year
class LongWeek(W.Week):
    evenings = property(lambda self: tuple(self.days)[:-1])
    sessions = property(lambda self: tuple(self.days)[1:-1])


class Days(tuple):
    """The world names a week's last two days by position (3 and 4)."""

    def __getitem__(self, i):
        return tuple.__getitem__(self, {3: -2, 4: -1}.get(i, i) if isinstance(i, int) else i)


def new_year(monkeypatch, pays: bool, restart: str | None = None):
    """B and C bought on 29 Dec, ex-date 30 Dec, pay date 31 Dec, D bought on 13 Jan. No dividend is ever paid; `pays`
    is only what the venue says of itself."""
    monkeypatch.setattr(W, "HISTORY_DAYS", len(DAYS) + 3)
    wk = LongWeek("new year", Days(DAYS), closes=(("2026-12-24", "13:00"),), holidays=("2026-12-25", "2027-01-01"))
    plan = {**dict.fromkeys(wk.sessions), "2026-12-29": ("B", "C"), "2027-01-06": ("B", "C"),
            "2027-01-13": ("B", "C", "D")}
    ready = {e: W.et(e, wk.close(e)) + timedelta(minutes=70) for e in wk.evenings}
    w = W.World(W.Scenario(62, plan, ready, profile=NO_FAULTS, week=wk, book_loop=True, lease=True))
    w.sim.pays_dividends = pays
    w.faulty._pay_dividends = lambda day: None
    w.faulty.declared = lambda sym, day: ExDividend(sym, day, 0.55, pay_date="2026-12-31") if day == DAYS[2] else None
    monkeypatch.setenv("KAIBOT_MULTIDAY", "on")
    rng = random.Random(1)
    w.evening(DAYS[0])
    for d in DAYS[1:-1]:
        w.session(d, rng)
        w.evening(d)
        if d == restart:
            w.die("restart")
            w.down_until = None
        if d == "2026-12-31":
            w.closed_day("2027-01-01")
    return w


def said(w, *types: str) -> list[dict]:
    return [e["payload"] for e in w.replica.tables["event"] if e["type"] in types]


def bought(w) -> set[str]:
    return {o["symbol"] for o in w.sim.orders.values() if o["side"] == "buy"}


@pytest.mark.parametrize("restart", [None, "2027-01-11"])
def test_a_buy_goes_out_after_dividends_the_paper_account_never_pays(monkeypatch, restart):
    w = new_year(monkeypatch, pays=False, restart=restart)
    assert not w.violations
    assert bought(w) == {"B", "C", "D"}
    assert not said(w, "reconcile_blocked", "ledger_mismatch", "dividend_difference")
    assert sorted((x["symbol"], x["ex_date"], x["pay_date"]) for x in said(w, "dividend_unpaid")) == [
        ("B", DAYS[2], "2026-12-31"), ("C", DAYS[2], "2026-12-31")]


def test_a_venue_that_pays_dividends_keeps_the_rule_for_one_that_never_comes(monkeypatch):
    w = new_year(monkeypatch, pays=True)
    assert bought(w) == {"B", "C"} and said(w, "reconcile_blocked") and not said(w, "dividend_unpaid")
    assert [x["overdue"] for x in said(w, "dividend_difference")] == [True, True]


# ---------------------------------------------------------------- the check itself
EX, LATE = date.fromisoformat(D2), date.fromisoformat(D2) + timedelta(days=30)


@pytest.fixture
def held(tmp_path):
    """A held over the ex-date, $12 a share accrued with a pay date two days later, then thirty days on."""
    eng, broker, clock, store = carried(tmp_path)
    broker.pays_dividends = False
    eng.ex_dividends = lambda day, syms: [ExDividend("A", str(EX), 12.0, str(EX + timedelta(days=2)))]
    eng._accrue_dividends(eng.ledger.book(eng._rid()), EX)
    eng.ex_dividends = lambda day, syms: []
    clock.set(clock() + timedelta(days=(LATE - clock().date()).days))
    (acc,) = [x for *_, x in eng.journal.entries(kinds=("div_accrual",))]
    assert acc["amount"] > 50  # far above the tolerance
    b, account = eng.ledger.book(eng._rid()), broker.account  # the fake keeps no cash book: one that agrees, unpaid
    b.broker_cash0, broker.purse = 50_000.0, 50_000.0 + b.cash - b.amount - acc["amount"]
    broker.account = lambda: {**account(), "cash": str(broker.purse)}
    return eng, broker, clock, store, acc


def cash(eng, when: str = "periodic") -> list[tuple]:
    return [(d.kind, d.offset) for d in eng.recon.check(when).diffs]


def paid_in(broker, clock, amount: float) -> None:
    broker.purse += amount
    broker.non_trade.append({"activity_type": "DIV", "id": "late::1", "date": str(clock().date()), "symbol": "A",
                             "created_at": clock().isoformat(), "net_amount": str(amount), "qty": "1"})


def test_an_unrelated_cash_difference_still_blocks_at_the_same_tolerance(held):
    eng, broker, clock, store, acc = held
    assert cash(eng, "startup") == []
    assert eng._reconcile(eng.ledger.book(eng._rid()))["ok"]
    tol = max(1.0, 0.0005 * eng.ledger.book(eng._rid()).amount)
    broker.purse -= tol - 0.01
    assert cash(eng) == []
    broker.purse -= 0.02
    assert [k for k, _ in cash(eng)] == ["cash"] and "cash" in eng.recon.allows("B", "buy")
    assert eng._reconcile(eng.ledger.book(eng._rid()))["ok"] is False


def test_a_late_payment_closes_its_own_dividend_and_is_counted_once(held):
    eng, broker, clock, store, acc = held
    b = eng.ledger.book(eng._rid())
    before = b.cash
    eng._corporate_actions(clock().date())
    paid_in(broker, clock, acc["amount"])
    eng._corporate_actions(clock().date())
    eng._corporate_actions(clock().date())
    assert [x["ref"] for *_, x in eng.journal.entries(kinds=("div_paid",))] == [acc["ref"]]
    assert b.cash == pytest.approx(before) and cash(eng) == []
    ev = [e["payload"] for e in rows(store, "event") if e["type"] in ("dividend_unpaid", "dividend_difference")]
    assert [x["ref"] for x in ev] == [acc["ref"]]


def test_one_the_owner_accepted_before_is_not_counted_twice(held):
    """Accepted while the old rule showed it: the accepted offset ends at the next start's check, so it can hide no
    other difference of that size, and the dividend is not taken off a second time."""
    eng, broker, clock, store, acc = held
    broker.pays_dividends = True
    assert cash(eng) == [("cash", pytest.approx(-acc["amount"], abs=0.01))]
    eng.recon.resolve("the paper account pays none")
    assert cash(eng) == [] and eng.recon.accepted
    broker.pays_dividends = False  # the engine is started with the new rule
    assert cash(eng, "startup") == [] and not eng.recon.accepted
    broker.purse -= acc["amount"]
    assert cash(eng) == [("cash", pytest.approx(-acc["amount"], abs=0.01))]


def test_a_new_run_starts_without_the_ended_runs_unpaid_dividend(held):
    eng, broker, clock, store, acc = held
    entries = [*[(k, b) for *_, k, b in eng.journal.entries(kinds=("run", "div_accrual"))], ("run", {"run_id": 99})]
    from kaibot.engine.dividends import receivable

    assert receivable(entries, as_of=receivable_date(broker, LATE), run_id=99) == 0.0
    assert receivable(entries, as_of=receivable_date(broker, LATE), run_id=acc["run_id"]) == acc["amount"]


def test_which_venue_pays():
    """The paper adapter says so itself, also through the engine's fence; a venue that says nothing pays."""
    paper = AlpacaPaper("k", "s")
    assert not venue_pays(paper) and not venue_pays(FencedBroker(paper, None))
    assert venue_pays(object()) and receivable_date(object(), LATE) == LATE and receivable_date(paper, LATE) is None
