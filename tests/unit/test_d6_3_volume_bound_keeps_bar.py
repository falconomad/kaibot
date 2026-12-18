"""D6-3 (#1524, audit 6): volume alone never deletes a bar.

Before: a bar above 50x the median volume of the 60 bars before it was a "bad print", and both readers of the daily
store (`DailyStore.bars`, `panel`) dropped it. 50x and more is what a real collapse or takeover trades, so the crash
days of a failing company vanished from the engine's view and from research; the gate never saw them; a held name
was then not rankable and sold for "rank" (verifier V, d63.py), and a false 50x volume print on a held name's
Tuesday bar sold a healthy holding (case E).

Now the readers keep such a bar and its prices, read its volume as unknown (NaN: a false print cannot inflate the
20-session dollar volume), log a warning and name it in `notes["volume_flagged"]`; the nightly check lists it as a
`volume_bound` warning; the live gate's checks read the stored volume (no `bad_volume` error from the NaN).
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, time

import numpy as np
import pandas as pd
import pytest
import test_live_daily as T

from kaibot.broker.sim import NY
from kaibot.engine import daily_report as dr
from kaibot.engine import live_daily as ld
from kaibot.engine.daily import DailyData, momentum_limits
from kaibot.ingest import daily_integrity as di
from kaibot.ingest import daily_store as ds
from kaibot.strategies import momentum as mom

S = mom.VERSIONS["trend_momentum"]
LIM = momentum_limits(S, T.POL, 100.0)
I0, KD, SYM = 280, 294, "P24"  # as verifier V: P24 is held from the start; KD is a Tuesday (decision) close


def _full(tmp, uni) -> DailyData:
    m, _ = dr.load_store(tmp, uni, "today", "2000-01-01", "2100-01-01")
    return DailyData.from_market(m)


@pytest.fixture(scope="module")
def base(tmp_path_factory) -> DailyData:
    tmp = tmp_path_factory.mktemp("base")
    return T._stamped_store(tmp)[1]


def _event(base: DailyData, mults, vmult):
    """P24's bars from the session before KD on: price x mults[n] from day n on, that day's volume x vmult[n]."""
    days = [base.day(KD - 1 + n) for n in range(len(mults))]

    def edit(sym, df):
        if sym == SYM:
            for n, d in enumerate(days):
                later = (df["date"] >= d).to_numpy()
                for c in ("o", "h", "l", "c"):
                    df.loc[later, c] = df.loc[later, c] * mults[n]
                df.loc[df["date"] == d, "v"] *= vmult[n]
        return df

    return edit, days


class _H(T.Harness):
    """The daily path on SimBroker over the real StoreLoader and its gate (verifier V's harness)."""

    def __init__(self, full, tmp, uni):
        self.tmp, self.uni = tmp, uni
        super().__init__(full, S, ld.live_builder(S, LIM), tmp)

    def build(self):
        self.account = T.SimAccount(self.journal, self.broker)
        d = self.d
        self.live = ld.LiveDaily(
            self.broker, self.journal, self.clock, [ld.Rule(self.strategy, self.builder)],
            ld.StoreLoader(self.tmp, self.uni, mode="today"), self.account,
            next_session=lambda k: d.day(d.index_of(k) + 1), prev_session=lambda k: d.day(d.index_of(k) - 1),
            event=lambda kind, body: self.events.append((kind, body)))
        self.live.startup()
        self.account.recon.check("startup")

    def go(self, i0, i1):
        d = self.d
        self.clock.set(T._at(d.day(i0 - 1), time(20, 30)))
        self.live.after_close(d.day(i0 - 1))
        for i in range(i0, i1 + 1):
            day = d.day(i)
            self.account.recon.check("session_start")
            self.clock.set(T._at(day, time(9, 30)))
            self.broker.advance(T._at(day, time(9, 30)))
            for minute in (49, 50, 51, 52, 53, 55, 56, 57, 58):
                self.clock.set(T._at(day, time(15, minute)))
                self.live.sync()
                self.live.send(day)
            self.clock.set(T._at(day, time(15, 59)))
            self.broker.advance(T._at(day, time(15, 59)))
            self.clock.set(T._at(day, time(16, 30)))
            self.live.sync()
            self.live.sync(force=True)
            self.account.ledger.apply("mark", self.mark(i))
            self.journal.append("mark", self.mark(i))
            self.clock.set(T._at(day, time(20, 30)))
            self.live.after_close(day)

    def decision(self, day) -> dict:
        for *_, b in self.journal.entries(kinds=("md_decision",)):
            if b["session"] == str(day) and b.get("target") is not None:
                t = b["target"]
                return {"sell": dict(r[5:].split(": ") for r in (t.get("reasons") or [])),
                        "keep": (t.get("features") or {}).get("keep") or []}
        return {}

    def sold(self, day) -> bool:
        return any(o["symbol"] == SYM and o["side"] == "sell" for o in self.broker.orders.values()
                   if datetime.fromisoformat(o["submitted_at"]).astimezone(NY).date() == day)


def test_d6_3_the_readers_keep_a_crash_on_heavy_volume_and_flag_its_volume(tmp_path, base, caplog):
    edit, days = _event(base, [0.4, 0.75, 0.83, 0.8], [60, 70, 80, 90])
    uni, _ = T._stamped_store(tmp_path, edit=edit)
    store = ds.DailyStore(tmp_path / "daily")
    with caplog.at_level(logging.WARNING, logger="kaibot.ingest.daily_store"):
        b = store.bars(SYM)
    read = pd.to_datetime(b["date"]).dt.date
    assert set(days) <= set(read)  # every crash day is read
    crash = b[read.isin(days).to_numpy()]
    assert crash["v"].isna().all() and crash["c"].notna().all()  # prices kept, the volume unknown
    assert b["v"].notna().sum() == len(b) - 4
    assert "bar kept, its volume above the bound of 50x is read as unknown" in caplog.text
    assert store.bars(SYM, bound=False)["v"].notna().all()  # the stored volume, for the checks

    p = store.panel([SYM, "SPY"])
    rows = np.searchsorted(p.dates, np.array(days, dtype="datetime64[D]"))
    assert np.isfinite(p.c[rows, 0]).all() and np.isnan(p.v[rows, 0]).all()
    assert len(p.notes["volume_flagged"]) == 4 and "volume_dropped" not in p.notes

    # the gate's error read sees no bad bar (a NaN volume is not `bad_volume`); the night check warns
    assert di.window_errors(store, days[0], days[-1], [SYM]).empty
    findings, _ = di.check_store(store, [SYM])
    vb = findings[findings["kind"] == "volume_bound"]
    assert sorted(vb["date"]) == sorted(str(d) for d in days) and set(vb["severity"]) == {"warn"}
    assert "the readers keep the bar" in vb["detail"].iloc[0]

    # the engine's view of the decision evening: the crash is in it, and P24 is rankable on its real price
    k = base.day(KD)
    v = ld.StoreLoader(tmp_path, uni, mode="today")(k, datetime.combine(k, time(20, 30), NY).astimezone(UTC))
    j = v.symbols.index(SYM)
    assert v.raw_c[-1, j] == pytest.approx(float(base.raw_c[KD, base.col(SYM)]) * 0.4 * 0.75, rel=1e-6)
    assert np.isfinite(v.adv[-1, j])  # the 20-session dollar volume is read without the flagged days


def test_d6_3_a_false_volume_print_on_a_held_names_decision_bar_does_not_sell_it(tmp_path, base):
    # verifier V case E: Tuesday's bar of the held name has 60x volume, its price unchanged
    edit, days = _event(base, [1.0, 1.0], [1, 60])
    uni, _ = T._stamped_store(tmp_path, edit=edit)
    full = _full(tmp_path, uni)
    h = _H(full, tmp_path, uni)
    h.go(I0, KD + 1)
    dec = h.decision(full.day(KD))
    assert dec and SYM not in dec["sell"] and SYM in dec["keep"]  # before: sold for "rank"
    assert not h.sold(full.day(KD + 1))


def test_d6_3_a_takeover_jump_on_heavy_volume_is_judged_on_its_price(tmp_path, base):
    # verifier V case C: +40% on 60x volume on Monday, 55x on Tuesday; the rule sees the jump (its "gap" rule)
    edit, _ = _event(base, [1.4, 1.0], [60, 55])
    uni, _ = T._stamped_store(tmp_path, edit=edit)
    full = _full(tmp_path, uni)
    h = _H(full, tmp_path, uni)
    h.go(I0, KD + 1)
    dec = h.decision(full.day(KD))
    assert dec["sell"].get(SYM) == "gap"  # before: "rank" (the bars were gone and P24 was not rankable)
    assert h.sold(full.day(KD + 1))


def test_d6_3_a_held_names_collapse_on_heavy_volume_is_sold_on_its_real_price(tmp_path, base):
    # verifier V case A: -60% on 60x volume, then -25%, -17%, -20% on 70-90x. Before: the bars were dropped and P24
    # sold for "rank"; with them kept, the 60% step is split-sized, and #1523's witness reads the heavy dollar
    # volume (stored volume, `bound=False`) as a real move: the rule decides on time and sells for its "gap" rule
    edit, _ = _event(base, [0.4, 0.75, 0.83, 0.8], [60, 70, 80, 90])
    uni, _ = T._stamped_store(tmp_path, edit=edit)
    full = _full(tmp_path, uni)
    h = _H(full, tmp_path, uni)
    h.go(I0, KD + 1)
    dec = h.decision(full.day(KD))
    assert dec["sell"].get(SYM) == "gap"
    assert h.sold(full.day(KD + 1))
