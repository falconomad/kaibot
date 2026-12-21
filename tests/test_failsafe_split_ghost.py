"""Soak seed 772049902 (10,000-seed run 49280849688, thanksgiving_no_calendar, book_loop): the fail-safe flatten must
not sell a paper split's ghost shares.

The paper venue left a 1-for-2 reverse split of D unapplied (#1179/#1180: the venue kept 16 old shares, the ledger
booked 8 new ones). The engine sold its 8; the venue then still showed 8 shares that do not exist in post-split
terms (support's correction later takes them away). The engine went stale before the early close and the watchdog's
close-5 flatten sold those 8 as "intraday" shares no sleeve explains: a wrong order, and the venue's cash ended
2384.67 above the ledger's (invariant 7b).

Rule (Product, 14 Dec): at the flatten, a symbol with a split in the last `failsafe.SPLIT_HOLD_DAYS` days, booked by
the ledger (the local journal's `split` rows) or posted by the venue (a SPLIT activity), whose venue count differs from
the book's, is not sold; it is reported as held with an alarm. Everything else the flatten does is unchanged.

Only a REVERSE split can leave ghost shares (the venue shows more than exist). A forward split left unapplied shows
fewer shares than exist; the flatten sells them as before (seed 2797244405, tests/dst/test_dst_split_credit_fold.py:
the fail-safe's sale and support's credit adopted on the flat book). The booked ratio tells; for a split only the
venue posted (its SPLIT row has no ratio) the venue's entry and current prices tell, and with no usable price the
symbol is held.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest
from fakes import FakeStore

from kaibot.engine import failsafe
from kaibot.engine.watchdog import Watchdog

# Audit 6 (E36-2 #1539, E36-7 #1544): this module tests the fail-safes' stop and intraday-sale machinery, which runs for
# a rule pre-registered with a stop and with the intraday path on (tests/conftest.py)
pytestmark = pytest.mark.usefixtures("md_rule_has_stop", "intraday_on")


MD = "trend_momentum"
TODAY = date(2026, 11, 27)


def _pos(entry="149.0", last="298.0", **q) -> dict:
    """Positions; by default the prices of a 1-for-2 reverse split the venue has not applied (entry on the old basis,
    the current price on the new one)."""
    return {s: {"symbol": s, "qty": str(v), "avg_entry_price": entry, "current_price": last} for s, v in q.items()}


def _book(sleeves=(), splits=None) -> failsafe.BookView:
    """`splits`: symbol -> booked ratio; a set of names means 1-for-2 reverse splits."""
    splits = splits or {}
    ratios = dict(splits) if isinstance(splits, dict) else dict.fromkeys(splits, 0.5)
    return failsafe.BookView([failsafe.SleeveView(MD, s, q) for s, q in sleeves], "journal", 1, split_names=ratios)


# ------------------------------------------------------------------ the pure plan


def test_a_ghost_after_a_booked_split_is_not_sold_at_the_flatten():
    p = failsafe.plan(_pos(D=8), [], _book([("D", 0.0)], splits={"D"}), flatten=True)
    assert "D" not in p.close and not [x for x in p.sell if x[0] == "D"]
    assert p.split_held == {"D": 8.0}
    assert any("D" in a and "split" in a for a in p.alarms)


def test_a_partly_sold_sleeve_after_a_split_keeps_its_venue_excess_unsold():
    # ledger 5 (post-split), the venue 18 (an unapplied 1-for-2: 23 old, 5 sold; 18/5 is no split ratio, so #291's
    # split_like does not explain it): nothing sold, all held
    p = failsafe.plan(_pos(D=18), [], _book([("D", 5.0)], splits={"D"}), flatten=True)
    assert not p.close and not p.sell
    assert p.split_held == {"D": 18.0}


def test_without_a_recent_split_an_unexplained_position_is_still_closed():
    p = failsafe.plan(_pos(D=8), [], _book([("D", 0.0)]), flatten=True)
    assert p.close == ["D"] and not p.split_held


def test_a_recent_split_whose_counts_agree_changes_nothing():
    p = failsafe.plan(_pos(D=8), [], _book([("D", 8.0)], splits={"D"}), flatten=True)
    assert not p.close and not p.sell and not p.split_held and p.multi_day == {"D": 8.0}


def test_the_venues_split_names_count_like_the_books():
    p = failsafe.plan(_pos(D=8), [], _book([("D", 0.0)]), flatten=True, split_names={"D"})
    assert not p.close and p.split_held == {"D": 8.0}


def test_other_symbols_are_flattened_as_before():
    p = failsafe.plan(_pos(D=8, E=5), [], _book([("D", 0.0)], splits={"D"}), flatten=True)
    assert p.close == ["E"] and p.split_held == {"D": 8.0}


def test_a_forward_split_the_ledger_booked_is_flattened_as_before():
    # seed 2797244405's shape: a 2-for-1 the venue left unapplied shows FEWER shares than exist; all of them are real
    p = failsafe.plan(_pos(D=16, entry="150.0", last="75.0"), [], _book([("D", 0.0)], splits={"D": 2.0}),
                      flatten=True)
    assert p.close == ["D"] and not p.split_held


def test_a_venue_only_split_with_forward_prices_is_flattened_as_before():
    p = failsafe.plan(_pos(D=16, entry="150.43", last="75.2"), [], _book([("D", 0.0)]), flatten=True,
                      split_names={"D"})
    assert p.close == ["D"] and not p.split_held


def test_a_venue_only_split_with_no_usable_price_is_held():
    for entry, last in (("150.0", None), (None, "75.0"), ("150.0", "0"), ("x", "75")):
        p = failsafe.plan(_pos(D=16, entry=entry, last=last), [], _book([("D", 0.0)]), flatten=True,
                          split_names={"D"})
        assert not p.close and p.split_held == {"D": 16.0}, (entry, last)


def test_the_booked_ratio_wins_over_the_prices():
    # a booked reverse split holds even when the prices look forward; a booked forward one sells even when they
    # look reverse
    p = failsafe.plan(_pos(D=8, entry="150.0", last="75.0"), [], _book([("D", 0.0)], splits={"D": 0.5}),
                      flatten=True, split_names={"D"})
    assert p.split_held == {"D": 8.0}
    p = failsafe.plan(_pos(D=8), [], _book([("D", 0.0)], splits={"D": 2.0}), flatten=True, split_names={"D"})
    assert p.close == ["D"] and not p.split_held


def test_outside_the_flatten_nothing_changes():
    p = failsafe.plan(_pos(D=8), [], _book([("D", 0.0)], splits={"D"}), flatten=False)
    assert not p.close and not p.split_held


# ------------------------------------------------------------------ the book's recent splits (the local journal)


class _Journal:
    def __init__(self, rows):
        self.rows = rows

    def entries(self, kinds=None, **_):
        return [r for r in self.rows if kinds is None or r[2] in kinds]


def test_recent_splits_reads_the_runs_split_rows_of_the_last_days():
    rows = [(1, "", "split", {"run_id": 1, "symbol": "D", "ex_date": "2026-11-27", "ratio": 0.5}),
            (2, "", "split", {"run_id": 1, "symbol": "OLD", "ex_date": "2026-11-01", "ratio": 2.0}),
            (3, "", "split", {"run_id": 2, "symbol": "X", "ex_date": "2026-11-26", "ratio": 2.0})]
    assert failsafe.recent_splits(_Journal(rows), 1, TODAY) == {"D": 0.5}


def test_recent_splits_keeps_the_smallest_ratio_and_reads_the_date_from_the_key():
    rows = [(1, "", "split", {"run_id": 1, "symbol": "D", "ref": "split:D:2026-11-25:2", "ratio": 2.0}),
            (2, "", "split", {"run_id": 1, "symbol": "D", "ex_date": "2026-11-26", "ratio": 0.5}),
            (3, "", "split", {"run_id": 1, "symbol": "E", "ex_date": "2026-11-26", "ratio": "x"})]
    assert failsafe.recent_splits(_Journal(rows), 1, TODAY) == {"D": 0.5, "E": 0.0}


def test_recent_splits_never_raises():
    class Bad:
        def entries(self, **_):
            raise RuntimeError("journal gone")

    assert failsafe.recent_splits(Bad(), 1, TODAY) == {}


# ------------------------------------------------------------------ the watchdog's flatten


class _Venue:
    """What the watchdog's flatten reads and sends; records every close."""

    def __init__(self, positions, split_rows=(), activities_fail=False):
        self.pos, self.split_rows, self.fail = positions, list(split_rows), activities_fail
        self.closed: list[str] = []
        self.asked: list[tuple] = []

    def positions(self):
        return self.pos

    def open_orders(self):
        return []

    def activities(self, after=None, types=("FILL",)):
        self.asked.append(tuple(types))
        if self.fail:
            raise RuntimeError("activities down")
        return [r for r in self.split_rows if r["activity_type"] in types]

    def close_position(self, symbol):
        self.closed.append(symbol)
        return {"id": f"close-{symbol}"}


def _wd(venue, book) -> Watchdog:
    now = datetime(2026, 11, 27, 17, 55, tzinfo=UTC)
    return Watchdog(venue, FakeStore(), now=lambda: now, book=lambda: book)


def test_the_watchdog_keeps_a_ghost_of_a_booked_split():
    v = _Venue(_pos(D=8))
    out = {"closed": []}
    _wd(v, _book([("D", 0.0)], splits={"D"}))._flatten(TODAY, 1, out)
    assert v.closed == [] and out["closed"] == [] and out["split_held"] == {"D": 8.0}


def test_the_watchdog_keeps_a_ghost_of_a_split_only_the_venue_posted():
    v = _Venue(_pos(D=8), [{"activity_type": "SPLIT", "symbol": "D", "date": "2026-11-27", "qty": "0"}])
    out = {"closed": []}
    _wd(v, _book([("D", 0.0)]))._flatten(TODAY, 1, out)
    assert v.closed == [] and out["split_held"] == {"D": 8.0}
    assert ("SPLIT",) in v.asked


def test_the_watchdog_still_closes_an_unexplained_position_without_a_split():
    v = _Venue(_pos(D=8))
    out = {"closed": []}
    _wd(v, _book([("D", 0.0)]))._flatten(TODAY, 1, out)
    assert v.closed == ["D"]


def test_an_unreadable_split_read_does_not_stop_the_flatten():
    v = _Venue(_pos(D=8, E=3), activities_fail=True)
    out = {"closed": []}
    _wd(v, _book([("D", 0.0)], splits={"D"}))._flatten(TODAY, 1, out)
    assert v.closed == ["E"]  # the book's split still holds D; E is closed as before
