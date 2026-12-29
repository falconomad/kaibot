"""R2-APP-1: the rule builder's "What it would pick" and "Could hold" are what the real rule can do. The rows of
apps/web/src/profiles/builder/counts.fixture.json are made here by `TrendMomentum.on_event`, on the fullest books it can
meet; the website's own test (example.test.ts) reads the same rows. After a change of the band or its rounding:

    PYTHONPATH=src python -m tests.unit.test_builder_counts   # writes the file again"""

from __future__ import annotations

import dataclasses
import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from kaibot.strategies.momentum import DailyContext, Event, TrendMomentum

FILE = Path(__file__).resolve().parents[2] / "apps/web/src/profiles/builder/counts.fixture.json"
# stocks, buy from the top %, keep in the top %, most stocks, new ones at a time, shortest time held, checks on
CASES = [(21, 20, 20, 30, None, None, False), (6, 20, 20, 30, None, None, False), (500, 20, 20, 30, None, None, False),
         (100, 7, 7, 50, None, None, False), (29, 10, 40, 30, None, None, False), (82, 20, 50, 30, 3, None, False),
         (21, 20, 20, 30, None, 10, False), (21, 20, 20, 30, None, None, True), (60, 15, 30, 50, None, None, True),
         (5, 5, 5, 30, None, None, False), (50, 50, 100, 1, None, None, False), (20, 14, 28, 50, 2, None, True)]


@dataclasses.dataclass(frozen=True)
class Ranked(TrendMomentum):
    """The real rule on a ranking given by hand: stock 0 is the best; `fit` says which pass the owner's checks."""

    fit: tuple | None = None

    def signals(self, v):
        n = len(v.symbols)
        return -np.arange(n, dtype=float), np.ones(n, bool), lambda j: None

    def buyable(self, v):
        return None if self.fit is None else np.array(self.fit)


DAYS = np.arange(np.datetime64("2026-01-01"), np.datetime64("2026-12-01"))


def decide(rule: Ranked, syms: list[str], held: list[str]) -> list[str]:
    """The book after one decision: what is kept, then the buys while there is a place."""
    v = SimpleNamespace(symbols=syms, spy=0, k=300, col=syms.index, close=lambda m: np.ones((m, len(syms))),
                        d=SimpleNamespace(dates=DAYS))
    t = rule.on_event(DailyContext(Event.AFTER_CLOSE, date(2026, 12, 15), date(2026, 12, 16), v,
                                   dict.fromkeys(held, 1.0), dict.fromkeys(held, str(DAYS[299]))))
    keep, buy = t.features["keep"], t.features["buy"]
    return [*keep, *buy[:max(0, rule.max_names - len(keep))]]


def rows() -> list[dict]:
    out = []
    for n, enter, leave, most, new, young, checks in CASES:
        rule = Ranked(enter_top=enter / 100, exit_top=leave / 100, max_names=most, new_names=new, min_hold=young,
                      market_filter=False)
        syms = [f"S{i}" for i in range(n)]
        pick = len(decide(rule, syms, []))
        hold = 0
        for own in range(min(n, most) + 1):  # a book of the best ones, and with checks: every other stock passes
            r = dataclasses.replace(rule, fit=tuple(i >= own for i in range(n)) if checks else None)
            hold = max(hold, len(decide(r, syms, syms[:own])), len(decide(r, syms, syms[n - own:])))
        out.append({"stocks": n, "enter_top_pct": enter, "exit_top_pct": leave, "max_names": most,
                    "new_names_max": new, "min_hold_days": young, "checks": checks, "pick": pick, "hold": hold})
    return out


def text() -> str:
    return "[\n" + ",\n".join(json.dumps(r) for r in rows()) + "\n]\n"


def test_the_builders_counts_are_the_rules_own() -> None:
    assert FILE.read_text() == text()


def test_a_book_never_grows_past_them() -> None:
    """Weeks of random rankings: no book is larger than the row says."""
    rng = np.random.default_rng(3)
    for r in rows():
        n, held = r["stocks"], []
        rule = Ranked(enter_top=r["enter_top_pct"] / 100, exit_top=r["exit_top_pct"] / 100, max_names=r["max_names"],
                      new_names=r["new_names_max"], min_hold=r["min_hold_days"], market_filter=False)
        for _ in range(40):
            fit = tuple(rng.random(n) < 0.5) if r["checks"] else None
            held = decide(dataclasses.replace(rule, fit=fit), [f"S{i}" for i in rng.permutation(n)], held)
            assert len(held) <= r["hold"], r


if __name__ == "__main__":
    FILE.write_text(text())
