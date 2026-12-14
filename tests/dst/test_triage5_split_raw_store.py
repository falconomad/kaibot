"""Triage 5 (nightly soak run 49354192002): the world's daily store kept its raw bars raw across a split.

Seed 845492188 (thanksgiving, book loop, liveness): B is bought at 24 shares on 11-25. No-network and 429 ticks
delay that evening's decision until 11-27 10:11, after B's 1-for-2 reverse split at 09:25. The world's
`_on_action` rebuilt the daily store from the split-adjusted minute frames, raw columns included, so the view of
11-25 that the engine loaded after the split already held post-split dollars. `builder_sizing` then divided by the
ledger's split ratio a second time and resized B from 12 to 2 shares. Invariant 15f (correctly) said 5.

The real store never does this: ingest/daily_bars.py keeps the bars RAW as traded and adjusts only the signals at
read time, so a view reloaded after an ex-date still holds the raw close, and the one split division is right. The
world now does the same: on a split only the signal series (sig_*) are re-adjusted; the raw columns of the sessions
before the ex-date stay as traded. The 15/15f sizing view reads the adjusted series (the shares of now), which is
the raw series wherever no split has happened.
"""

from __future__ import annotations

import numpy as np
from world import WEEKS, Scenario, World

from kaibot.broker.faulty import DEFAULT_FAULTS

SEED = 845492188


def test_the_late_decision_after_a_reverse_split_resizes_to_the_right_size():
    week = next(w for w in WEEKS if w.name == "thanksgiving")
    w = World(Scenario.from_seed(SEED, DEFAULT_FAULTS, week=week, book_loop=True, liveness=True))
    res = w.run()
    assert res.ok, res.report()
    # the resize went out at the checker's size (5 shares after the split), not the doubly divided 2
    assert ("2026-11-27", "B", 12.0, 5) in [(f, s, float(h), q) for f, s, h, q in w.check.resized], w.check.resized
    data, j = w.daily_all, w.daily_all.col("B")
    ex = data.index_of(np.datetime64("2026-11-27", "D").astype(object))
    before = data.index_of(np.datetime64("2026-11-25", "D").astype(object))
    # the store's raw close of 11-25 is as traded (B was bought near 99), its signal close in post-split shares
    assert 90 < float(data.raw_c[before, j]) < 110, data.raw_c[before, j]
    assert abs(float(data.sig_c[before, j]) / float(data.raw_c[before, j]) - 2.0) < 1e-9
    assert abs(float(data.sig_c[ex, j]) - float(data.raw_c[ex, j])) < 1e-9
