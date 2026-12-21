"""Nightly soak of 12-13 Dec 2026 (dst.yml run 49135274574, main 9070f8f), seed 626374707 (thanksgiving_no_calendar,
book loop): the paper venue left a 2-for-1 split of C unapplied (#1179), the run sold its 38 shares, and support's
correction credited the 38 new shares. The engine books them as one `split_credit` entry (#1181,
`CorporateActions._adopt_split_credits`) and sells them at the next closing auction. The checker's fold of the
journal never folded that kind, so it read the ledger's 38 credited shares as shares with no journalled fill (and,
after their sale, a short of 38). Checker fix: the `split_credit` entry is folded once per split key. The planted bugs
below prove a ledger that books the credit wrongly (not at all, or twice the shares) is still caught."""

from __future__ import annotations

import pytest
from world import WEEKS, Scenario, run_scenario

from kaibot.broker.faulty import DEFAULT_FAULTS
from kaibot.engine import ledger as lg

# Audit 6 (E36-2 #1539, E36-7 #1544): many of these worlds rest a fail-safe stop on the live rule, which the
# fail-safes no longer place (and the engine now cancels at its next sync): they run in the world they were written
# for (tests/conftest.py `failsafes_before_audit6`); the new behaviour: tests/test_audit6_e36_2_e36_7_failsafe_rule.py
pytestmark = pytest.mark.usefixtures("failsafes_before_audit6")

# 14 Dec (10k run 49248654489): with the session's corporate actions read again after a failed read, seed 626374707
# books C's split on its ex-date and sells the 76 shares after support's correction (no credit any more: it passes in
# regression_seeds.txt). Seed 2797244405 (march_gap) meets the credit legitimately: a buy's fill and a fail-safe's sale
# booked after the session's read, support's credit adopted on the flat book; the planted bugs are caught there.
SEED, WEEK = 2797244405, next(w for w in WEEKS if w.name == "march_gap")


def _run():
    return run_scenario(Scenario.from_seed(SEED, DEFAULT_FAULTS, week=WEEK, book_loop=True))


def _fold_violations(res) -> list[str]:
    return [v for v in res.violations if "are not the fold of its journalled fills" in v]


def test_the_split_credit_is_folded_and_the_seed_passes():
    res = _run()
    assert res.ok, res.report()
    assert any("split_credit_adopted" in t for t in res.trace), res.report()  # the path under test ran


def test_a_ledger_that_ignores_the_split_credit_is_caught(monkeypatch):
    monkeypatch.setattr(lg.Ledger, "_split_credit", lambda self, b, e: None)
    assert _fold_violations(_run())


def test_a_ledger_that_credits_twice_the_shares_is_caught(monkeypatch):
    real = lg.Ledger._split_credit

    def double(self, b, e):
        real(self, b, {**e, "qty": 2 * float(e["qty"])})

    monkeypatch.setattr(lg.Ledger, "_split_credit", double)
    assert _fold_violations(_run())
