"""R10-APP-2 (audit loop, round 10), the engine's half: a paused week says once what it holds back, and so does the
next one.

The live daily path compared the text of a send with the last one it had said, without the session: a second order week
that was paused with the same buys wrote no `multi_day_orders` event at all, so its plan had no answer on the page and
on the phone. With the session in the text alone, every paused day of the carry-over would write one, and production's
notifier says "Buy of X not sent" for each of them.

The events here are the ones the live path writes (the harness of tests/unit/test_live_daily.py: decision, send window
and carry-over, session by session); the notifier is the SQL of migrations/ in a scratch Postgres (KAIBOT_TEST_PG)."""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "unit"))
import test_live_daily as tl  # noqa: E402
import test_push_notifications_sql as push  # noqa: E402

from kaibot.broker.sim import NY  # noqa: E402
from kaibot.engine import daily  # noqa: E402
from kaibot.engine import live_daily as ld  # noqa: E402
from kaibot.engine.daily import momentum_limits  # noqa: E402
from kaibot.strategies import momentum as mom  # noqa: E402
from kaibot.strategies.base import TargetList  # noqa: E402

PAUSED = "the run is paused"
data, owner = tl.data, push.owner  # the fixtures (owner: seeds the account's owner)


@dataclass(frozen=True)
class Same(mom.TrendMomentum):
    """trend_momentum with its own order days; it wants the same two stocks every week."""

    def on_event(self, ctx):
        want = WANT
        return TargetList(self.name, ctx.fill_session, dict.fromkeys(want, 1.0), features={
            "keep": [s for s in want if s in ctx.held], "buy": [s for s in want if s not in ctx.held],
            "sell": {}}, resize=False)

    def signals(self, v):  # every name may be carried
        n = len(v.symbols)
        return np.zeros(n), np.ones(n, dtype=bool), lambda j: None


WANT: list[str] = []


class Weeks(tl.Harness):
    """`blocks`: session index -> why buys are blocked (None: they are not)."""

    blocks: dict[int, str]
    fresh = False  # a new process every morning

    def build(self) -> None:
        super().build()
        self.account.entry_block = lambda: self.blocks.get(self.i())

    def i(self) -> int:
        return self.d.index_of(self.clock().astimezone(NY).date())

    def maybe(self, where, i) -> None:
        if self.fresh and where == "after_decision":
            self.restart()

    def orders(self) -> dict[int, list[dict]]:
        out: dict[int, list[dict]] = {}
        for k, b in self.events:
            if k == "multi_day_orders":
                out.setdefault(self.d.index_of(date.fromisoformat(b["session"])), []).append(b)
        return out


@pytest.fixture
def weeks(data, tmp_path, monkeypatch):
    """Three order weeks; returns play(blocks, fresh) -> (harness, the index of each week's order day)."""
    s = Same()
    i0 = next(i for i in range(tl.I0, tl.I1) if s.decision_day(data.day(i - 1), data.day(i)))
    fills = [i for i in range(i0, tl.I1) if s.decision_day(data.day(i - 1), data.day(i))][:4]
    monkeypatch.setattr(tl, "I0", i0)
    monkeypatch.setattr(tl, "I1", fills[3] - 1)
    monkeypatch.setattr(daily, "market_weak", lambda *a, **k: False)
    WANT[:] = [x for x in sorted(data.symbols) if x not in ("SPY", data.symbols[data.spy])
               and np.isfinite(data.raw_c[i0 - 1:fills[3] + 1, data.col(x)]).all()][:2]
    n = iter(range(9))

    def play(blocks, fresh=False):
        path = tmp_path / str(next(n))
        path.mkdir()
        h = Weeks.__new__(Weeks)
        h.blocks, h.fresh = blocks(fills) if callable(blocks) else blocks, fresh
        h.__init__(data, s, ld.live_builder(s, momentum_limits(s, tl.POL, 100.0)), path)
        h.run()
        return h, fills

    return play


def paused(fills) -> dict[int, str]:
    return dict.fromkeys(range(fills[0], fills[2]), PAUSED)


@pytest.mark.parametrize("fresh", [False, True])
def test_each_paused_order_week_says_once_what_it_holds_back(weeks, fresh):
    h, fills = weeks(paused, fresh)
    said = h.orders()
    assert fills[2] - fills[0] >= 8  # two whole weeks
    # A process that runs on says it on the order day only. One that is new every morning says it again each morning: it
    # does not know what the one before it said, only that the buys are still due. Silence there hid a new reason (the
    # second person's NO on 1b989d9e); the notifier drops the repeat (migration 0124)
    days = list(range(fills[0], fills[2])) if fresh else fills[:2]
    assert [i for i in said if i < fills[2]] == days
    for i in days:
        (b,) = said[i]
        assert b["sent"] == [] and sorted(b["skipped"]) == [[s, f"entries blocked: {PAUSED}"] for s in sorted(WANT)]
    # resumed on the third order day: the buys go out
    assert {x["symbol"] for b in said[fills[2]] for x in b["sent"]} == set(WANT)


@pytest.mark.parametrize("fresh", [False, True])
def test_a_carry_day_still_says_what_goes_out_and_a_new_reason(weeks, fresh):
    def blocks(f):
        return {**dict.fromkeys(range(f[0], f[0] + 2), PAUSED), f[0] + 2: "halted: engine_errors"}

    h, fills = weeks(blocks, fresh)
    said, i = h.orders(), fills[0]
    assert (i + 1 in said) is fresh and {x["symbol"] for b in said[i + 3] for x in b["sent"]} == set(WANT)
    # the new reason is said, also by a new process (it was hidden there: its journal has the buys still due, not why)
    (b,) = said[i + 2]
    assert sorted(b["skipped"]) == [[x, "entries blocked: halted: engine_errors"] for x in sorted(WANT)]


def test_a_pause_that_begins_after_the_order_day_is_said_once(weeks, data):
    """The order day's buys are refused for another reason first; the pause comes on the next day."""
    h, fills = weeks(lambda f: {f[0]: "daily stop", **dict.fromkeys(range(f[0] + 1, f[1]), PAUSED)})
    assert [i for i in h.orders() if i < fills[1]] == [fills[0], fills[0] + 1]


@push.needs_pg
@pytest.mark.parametrize("fresh", [False, True])
def test_the_phone_hears_of_each_paused_week_once(weeks, fresh):
    """Three restarts inside one send window write three equal events: a stock is pushed at most once a day all the
    same. With the notifier of 0112 (production until 0124) a restart on a paused day after the order day repeats the
    push of each held-back buy, and the day's summary, once that day; with 0124 it is silent."""
    h, fills = weeks(paused, fresh)
    steps = []
    for i in range(fills[0] - 1, fills[2]):
        day = h.d.day(i)

        def at(t: time, d=day) -> str:
            return datetime.combine(d, t, NY).astimezone(UTC).isoformat()

        for k, b in h.events:
            if k == "multi_day_orders" and b["session"] == str(day):
                steps += [push._ev(at(time(15, 50 + 2 * n, 12)), k, json.loads(json.dumps(b, default=str)))
                          for n in range(3 if fresh else 1)]
        steps.append(f"select kaibot.notify_tick('{at(time(16, 30))}'::timestamptz);")
        for k, b in h.events:
            if k == "multi_day_decision" and b["session"] == str(day):
                steps.append(push._ev(at(time(20, 30)), k, json.loads(json.dumps(b, default=str))))
    last = datetime.combine(h.d.day(fills[2]), time(9), NY) - timedelta(hours=12)
    msgs = [m for m in push.run(steps, [last.astimezone(UTC).isoformat()]) if m["category"] in ("order", "summary")]
    days = [str(h.d.day(i)) for i in fills[:2]]
    assert {d for d in days if any(d in m["key"] for m in msgs)} == set(days)
    repeats = [m["key"] for m in msgs if not any(d in m["key"] for d in days)]
    known = fresh and not list((push.ROOT / "migrations").glob("0124_*.sql"))
    later = [str(h.d.day(i)) for i in range(fills[0], fills[2]) if i not in fills[:2]] if known else []
    assert sorted(repeats) == sorted(k for d in later for k in (
        *(f"order:{mom.TrendMomentum().name}:{d}:{x}:buy" for x in WANT), f"summary:{mom.TrendMomentum().name}:{d}"))
    assert len(msgs) == len({m["key"] for m in msgs})
