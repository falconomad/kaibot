"""Seed 2797242447 (10k run 49248654489, march_gap, book loop; the #1179 group): D held 15 over its 2-for-1 ex-date,
the paper venue kept the pre-split 15 and a fail-safe stop sold them, so the ledger kept the split's 15 new shares and
the venue held none. "Flatten and stop" then ended the run (`_nothing_to_sell`: a sleeve the venue holds nothing of
does not keep it), and support's correction credited the 15 shares to a run that no longer trades: the book ended
holding D after the owner's flatten.

A sleeve the venue holds fewer shares of than the ledger, in a stock the run booked a split of in the last
`SPLIT_CREDIT_WAIT_DAYS` days, keeps the command pending: support's correction is due and the flatten sells the shares
when they arrive. Bounded, so a correction that never comes does not hold the command for ever."""

from __future__ import annotations

from test_m9_flatten_unbooked import _engine

from kaibot.engine import core


def _with_splits(e, *rows):
    e.journal = type("J", (), {"entries": lambda self, kinds=(): [(0, 0, "split", r) for r in rows]
                                if "split" in kinds else []})()
    e._split_credit_due = lambda symbols, have: core.Engine._split_credit_due(e, symbols, have)
    return e


def flat(e) -> bool:
    return core.Engine._nothing_to_sell(e)


def _split(day: str, run_id=7):
    return {"run_id": run_id, "symbol": "D", "ex_date": day, "ratio": 2.0}


def test_a_split_s_new_shares_still_due_at_the_paper_venue_keep_the_flatten_pending():
    e = _with_splits(_engine(venue={}, ledger={"D": 15.0}, sleeves=("D",)), _split("2026-07-31"))
    assert not flat(e)


def test_without_a_recent_split_the_venue_s_shortfall_ends_the_run_as_before():
    assert flat(_with_splits(_engine(venue={}, ledger={"D": 15.0}, sleeves=("D",))))
    old = _with_splits(_engine(venue={}, ledger={"D": 15.0}, sleeves=("D",)), _split("2026-07-01"))
    assert flat(old)  # support's correction is long overdue: the owner's command is not held for ever
    other_run = _with_splits(_engine(venue={}, ledger={"D": 15.0}, sleeves=("D",)), _split("2026-07-31", run_id=6))
    assert flat(other_run)
