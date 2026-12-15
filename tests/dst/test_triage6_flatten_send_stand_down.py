"""Triage 6 (soak 49376274106 on 4cff0bc9): "Flatten and stop" pressed at 15:50, inside the daily send window, on a book
whose sleeve was below its target (an earlier buy filled only in part). Every pass of the send (15:50-15:57) still ran
`reconcile_targets`, saw the flatten's sale as an order against its `carry` target and cancelled it; the flatten sent it
again the next pass. Sold in 8 sales (flatten-1 .. flatten-8, the first seven cancelled unfilled), flat only after the
window closed. No share was sold twice (the sum was the position), but the owner's flatten waited on the send window:
with a window that runs to the close the book would have been carried overnight. Invariant 14b (one sale per sleeve)
caught it and is right. Now the daily send stands down while a flatten_and_stop (or new_run) command is pending: no
reconcile cancels, no top-ups, no carry targets for that run."""

from __future__ import annotations

from datetime import time

import pytest
from world import NY, WEEKS, Scenario, run_scenario

from kaibot.broker.faulty import DEFAULT_FAULTS
from kaibot.engine.live_daily import LiveDaily

SEEDS = [(867374175, "summer", "C", "2026-08-05"), (867474325, "thanksgiving", "D", "2026-11-30")]


def _run(seed: int, week: str):
    wk = next(w for w in WEEKS if w.name == week)
    return run_scenario(Scenario.from_seed(seed, DEFAULT_FAULTS, week=wk, book_loop=True))


def _flatten_lines(res, symbol: str, day: str) -> list[str]:
    tag = f"-trend_momentum-{symbol}-{day.replace('-', '')}-flatten-"
    return [t for t in res.trace if "om_intent" in t and tag in t]


@pytest.mark.parametrize(("seed", "week", "symbol", "day"), SEEDS, ids=[f"{s}-{w}" for s, w, _, _ in SEEDS])
def test_flatten_in_the_send_window_is_one_sale(seed, week, symbol, day):
    res = _run(seed, week)
    assert res.ok, res.report()
    intents = _flatten_lines(res, symbol, day)
    assert len(intents) == 1 and intents[0].endswith("type=market") and "flatten-1 " in intents[0], intents
    assert not any("pending_cancel" in t and "-flatten-" in t for t in res.trace)  # nothing cancels the flatten


@pytest.mark.parametrize(("seed", "week", "symbol", "day"), SEEDS, ids=[f"{s}-{w}" for s, w, _, _ in SEEDS])
def test_flatten_completes_when_the_send_window_runs_to_the_close(monkeypatch, seed, week, symbol, day):
    """The send window stretched to the close's last minute: before the fix the send cancelled the flatten's sale on
    every pass to the close and the sleeve stayed at the venue overnight (invariant 14 and 14b)."""
    monkeypatch.setattr(LiveDaily, "send_until", lambda self, d: time(15, 59, 59))
    res = _run(seed, week)
    assert res.ok, res.report()
    intents = _flatten_lines(res, symbol, day)
    assert len(intents) == 1, intents
    # the one sale filled in the session it was sent, minutes after the press
    fills = [t for t in res.trace if " fill " in t and f"{symbol}-{day.replace('-', '')}-flatten-1" in t]
    assert fills and all(t.split()[1] < "15:55" for t in fills), fills
    assert NY  # the trace's times are New York time
