"""#1183 (audit 4, T-1): 12d's share check takes its "held" baseline as the book BEFORE the window's own buys.

The 10,000-seed dispatch on f3c6770 (run 48978052893) and that night's soak failed 15 seeds on one shape: a kill in
the send minute; the restarted engine adopts the day's buy and books its first (partial) execution before the
checker's first look at the window, so that execution was counted as "held" and the one order of exactly the
target read as oversized ("the due buy of C is 27 shares (36 wanted, 9 held), the venue was sent buys of 36").
The baseline now subtracts what the window's own market buys have booked (`Checker.own_buys_booked`). The seeds are
in regression_seeds.txt; these tests prove the check still has its teeth: a real over-buy in exactly that shape
(the remainder after the partial fill re-sent as the whole target) and a real short book (a carry top-up that
never goes out) are still violations."""
from __future__ import annotations

from dataclasses import replace

from scenarios import D1, quiet
from world import SUMMER, run_scenario, run_seed

from kaibot.broker.faulty import Forced
from kaibot.engine import live_daily as ld


def _remainder_sent_as_target(mp) -> None:
    """The plant: a buy of a name that already holds part of its target (the window's own partial fill, booked at
    the restart) is sent for the whole target again, not the rest."""
    real = ld.reconcile_targets

    def planted(om, policy, targets, held, **kw):
        out = []
        for t in targets:
            have = float(held.get(t.key, 0.0))
            if 0.0 < have < t.shares:
                t = replace(t, shares=int(have + t.shares))
            out.append(t)
        return real(om, policy, out, held, **kw)

    mp.setattr(ld, "reconcile_targets", planted)


def _carry_top_up_dropped(mp) -> None:
    """The plant: a carried buy that would top up a part-filled holding is never sent (the book stays short, and
    the engine journals no withheld buy, no lost buy and no fail-safe sale that would explain it)."""
    real = ld.reconcile_targets

    def planted(om, policy, targets, held, **kw):
        out = []
        for t in targets:
            have = float(held.get(t.key, 0.0))
            if t.purpose == ld.CARRY and 0.0 < have < t.shares:
                t = replace(t, shares=int(have))
            out.append(t)
        return real(om, policy, out, held, **kw)

    mp.setattr(ld, "reconcile_targets", planted)


def test_the_send_minute_kill_seed_passes_with_one_order_of_the_target():
    """Seed 2797087236 (fresh dispatch): C's buy of 39 fills 29, the engine is killed in the send minute and sends
    the rest (10) after its restart: 39 shares in all, exactly the target; no violation."""
    res = run_seed(2797087236, week=SUMMER, book_loop=True, liveness=True)
    assert res.ok, res.report()


def test_an_over_buy_after_the_send_minute_kill_is_still_found(monkeypatch):
    """The same seed with the rest re-sent as the whole target (29 filled + 39 sent > 39 due): 12d's size check."""
    _remainder_sent_as_target(monkeypatch)
    res = run_seed(2797087236, week=SUMMER, book_loop=True, liveness=True)
    assert any("invariant 12d: the due buy of C on 2026-08-03 is 39 shares (39 wanted, 0 held), the venue was sent "
               "buys of" in v for v in res.violations), res.report()


def test_a_short_book_without_a_reason_is_still_found(monkeypatch):
    """D1's buy of B fills half; D2's carry top-up is planted away: the end state is short by the missing half with
    nothing the engine journalled to excuse it."""
    _carry_top_up_dropped(monkeypatch)
    res = run_scenario(quiet({D1: ("B",)}, forced=(Forced("partial_fill", f"-B-{D1.replace('-', '')}-buy-", 0.5),)))
    assert any("shares of B; the latest journalled targets want" in v for v in res.violations), res.report()


def _late_send_keeps_old_target(mp) -> None:
    """The plant for the T-12 excuse's narrowness: no decision is ever journalled as decided, so a late send cannot
    stand for one; the part-filled buy's short book must then be reported again."""
    from world import Checker

    real = Checker.journal_tail

    def planted(self):
        real(self)
        self.decided_send.clear()

    mp.setattr(Checker, "journal_tail", planted)


def test_the_late_send_excuse_is_narrow(monkeypatch):
    """T-12 (#1218): seed 2797085753 passes because 08-05's late send of 08-04's decision replaced the plan. Without
    a decision's send to point at, the same book (11 of 23) is a violation: the excuse needs that send."""
    assert run_seed(2797085753, week=SUMMER, book_loop=True).ok
    _late_send_keeps_old_target(monkeypatch)
    res = run_seed(2797085753, week=SUMMER, book_loop=True)
    assert any("holds 11 shares of B; the latest journalled targets want 23" in v for v in res.violations), \
        res.report()


def test_the_split_excuse_is_narrow(monkeypatch):
    """T-13 (#1219): only a split of THAT name booked after its latest target excuses a short book. With the carry
    planted away, a split of another name, or of B before its target, excuses nothing."""
    from world import Checker

    _carry_top_up_dropped(monkeypatch)
    real = Checker.journal_tail

    def planted(self):
        real(self)
        self.split_ex.setdefault("C", set()).add("2099-01-01")  # another name, after everything
        self.split_ex.setdefault("B", set()).add("2000-01-01")  # this name, before its target

    monkeypatch.setattr(Checker, "journal_tail", planted)
    res = run_scenario(quiet({D1: ("B",)}, forced=(Forced("partial_fill", f"-B-{D1.replace('-', '')}-buy-", 0.5),)))
    assert any("shares of B; the latest journalled targets want" in v for v in res.violations), res.report()
