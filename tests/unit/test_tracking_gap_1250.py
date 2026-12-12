"""#1250 (audit 4 R-11): a session with no ledger row is flagged on the tracking page, never differenced across.

Live: `kaibot.ledger_day` has no row for Wed 2 Dec 2026 (the engine was down); 3 Dec's close-over-close return then
spans two sessions, and the page of 4 Dec compared it with the replay's one session (+81.4 bp)."""

from __future__ import annotations

import pandas as pd

from kaibot.evaluation import tracking

DAYS = [{"session": s, "start_equity": 95000.0, "close_equity": c} for s, c in (
    ("2026-11-27", 95000.0), ("2026-11-30", 95100.0), ("2026-12-01", 95000.0),
    # no 2026-12-02
    ("2026-12-03", 95800.0), ("2026-12-04", 95700.0))]


def test_the_2_dec_gap_is_named_and_3_dec_is_not_a_return():
    assert tracking.ledger_gaps(DAYS) == [{"missing": ["2026-12-02"], "carried_by": "2026-12-03"}]
    r = tracking.live_returns(DAYS)
    assert pd.isna(r[pd.Timestamp("2026-12-03")])
    assert abs(r[pd.Timestamp("2026-12-04")] - (95700 / 95800 - 1)) < 1e-12  # the next one is a normal session
    # a weekend or Thanksgiving (26 Nov) is not a gap: only NYSE sessions count
    assert tracking.ledger_gaps(DAYS[:3]) == []
    assert tracking.ledger_gaps([{"session": "2026-11-25", "start_equity": 1, "close_equity": 1}, DAYS[0]]) == []
    # the old reading stays available
    assert abs(tracking.live_returns(DAYS, calendar=None)[pd.Timestamp("2026-12-03")] - (95800 / 95000 - 1)) < 1e-12


def test_tracking_leaves_the_gap_session_out_and_says_so():
    live = tracking.live_returns(DAYS)
    replay = pd.Series(0.0, index=live.index)
    t = tracking.tracking(live, replay)
    assert t["gap_sessions"] == ["2026-12-03"] and "2026-12-03" not in t["dates"]
    assert t["sessions"] == 4 and t["missing_in_replay"] == []
    page = tracking.render("trend_momentum", {"id": 1}, [{"first": "2026-11-27", "last": "2026-12-04",
                                                         "universe": "x", "tracking": t}], [], "2026-12-04",
                           gaps=tracking.ledger_gaps(DAYS))
    assert "**Missing session: 2026-12-02** has no ledger row" in page
    assert "the live return of 2026-12-03 spans 2 sessions" in page
    assert "Not compared (the session before has no ledger row): 2026-12-03" in page
    assert "| 2026-12-03 |" not in page
