"""R25-ENGINE-1: a start during the session took the book's peak on one reading of the last close's marks plus what was
booked today: B's gain, sold at 15:50, counted in full while C's fall of the same day was not seen. The peak never comes
down, so a Custom run with a near line was sold out and its rule retired. Written before the fix."""

from __future__ import annotations

import pytest
from scenarios import quiet
from world import D1, D2, World, et

from kaibot.engine import journal as J
from kaibot.risk.gate import CUSTOM_BOOK_KEYS


@pytest.fixture
def peaks(monkeypatch):
    got, real = [], J.Journal.append

    def append(self, kind, body, *a, **k):
        if kind == "md_book_peak":
            got.append(float(body["peak"]))
        return real(self, kind, body, *a, **k)

    monkeypatch.setattr(J.Journal, "append", append)
    return got


def _run(peaks, restart, up, down, **kw):
    peaks.clear()
    w = World(quiet({D1: ("B", "C"), D2: ("C",)}, book_loop=True, moves=(("B", D2, up), ("C", D2, down)),
                    level="aggressive", **kw))
    if kw.get("custom"):  # 0.5% risk a stock: positions large enough for the near line
        from dataclasses import replace

        b = w.rules[0].builder
        object.__setattr__(b, "k", 0.005)
        object.__setattr__(b, "limits", replace(b.limits, atr_risk_pct=0.5))
    real, due = w.at, [et(D2, restart)] if restart else []

    def at(t, *a, **k):
        if due and due[0] <= t and w.eng is not None:
            due.pop()
            w.die("restart")
            w.down_until = None
        return real(t, *a, **k)

    w.at = at
    res = w.run()
    # 17b: the level's settings row does not know the risk a stock that this test sets on the rule itself
    assert not [v for v in res.violations if not (kw.get("custom") and "invariant 17b" in v)], res.report()
    assert not due
    return w, max(peaks)


@pytest.mark.parametrize("restart", ["09:45", "11:00", "15:55"])
def test_a_restart_in_the_session_gives_the_same_peak(peaks, restart):
    _, want = _run(peaks, None, 1.2, 0.8)
    _, got = _run(peaks, restart, 1.2, 0.8)
    assert got == pytest.approx(want, abs=1.0)


def test_a_restart_after_a_winning_sale_ends_no_custom_run(peaks):
    limits = {"max_name_pct": 40, "max_sector_pct": 100, "max_exposure_pct": 100, "run_end_pct": 2,
              "daily_loss_pct": None, "max_gap_loss_pct": 100}
    custom = tuple(sorted((k, v) for k, v in limits.items() if k in CUSTOM_BOOK_KEYS))
    for restart in (None, "15:55"):
        w, _ = _run(peaks, restart, 1.12, 0.9, custom=custom)
        assert not [h for h in w.replica.tables.get("halt", []) if h["kind"] == "book_drawdown"], restart
        assert [f["symbol"] for f in w.sim.activities() if f.get("side") == "sell"] == ["B"], restart
