"""#1523 (audit 6, D6-2): a real one-day fall of a split's size in a held stock froze the whole rule.

Before: a held stock whose close fell 17-70% with no split in the corporate-actions table was "a split the table
lacks"; the gate dropped it and `LiveDaily._decide` skipped the rule (`continue`): no sale or buy of ANY name for up
to 5 sessions, so the week's rebalance was lost (`md_decision_lost`). Now:
- a second witness tells a real move from a missing split (`daily_integrity.split_witness`: heavy dollar volume,
  Alpaca's adjusted series), and the owner can confirm a real move (ingest/real_moves.csv), never with a fake split;
- a held name still dropped is kept exactly as it is and the rule decides the rest (`live_daily.kept_held`).
Scenario as the verifier's (V_repro/d62.py): the fixture store, trend_momentum, SimBroker; held P24 falls 22% on
Monday 6 March 2023; the weekly decision reads Tuesday's close."""

from __future__ import annotations

import logging
from datetime import datetime, time

import numpy as np
import pandas as pd
import pytest
import test_live_daily as T

from kaibot.engine import daily_report as dr
from kaibot.engine import live_daily as ld
from kaibot.engine.daily import DailyData, momentum_limits
from kaibot.ingest import daily_integrity as di
from kaibot.ingest.daily_store import DailyStore
from kaibot.strategies import momentum as mom

S = mom.VERSIONS["trend_momentum"]
I0, KD, SYM = 280, 294, "P24"  # KD: the Tuesday decision; KD - 1: the Monday of the fall


def _fall(q: float, vol: float, x):
    def edit(s, df):
        if s == SYM:
            later = (df["date"] >= x).to_numpy()
            for c in ("o", "h", "l", "c"):
                df.loc[later, c] = df.loc[later, c] * q
            df.loc[df["date"] == x, "v"] *= vol
        return df
    return edit


class _H(T.Harness):
    """T.Harness on the real StoreLoader (the live gate included), as the verifier ran it."""

    def __init__(self, full, root, uni):
        self.root, self.uni = root, uni
        super().__init__(full, S, ld.live_builder(S, momentum_limits(S, T.POL, 100.0)), root)

    def build(self):
        self.account = T.SimAccount(self.journal, self.broker)
        d = self.d
        self.live = ld.LiveDaily(self.broker, self.journal, self.clock, [ld.Rule(self.strategy, self.builder)],
                                 ld.StoreLoader(self.root, self.uni, mode="today"), self.account,
                                 next_session=lambda k: d.day(d.index_of(k) + 1),
                                 prev_session=lambda k: d.day(d.index_of(k) - 1),
                                 event=lambda kind, body: self.events.append((kind, body)))
        self.live.startup()
        self.account.recon.check("startup")

    def evening(self, i):
        day = self.d.day(i)
        self.clock.set(T._at(day, time(20, 30)))
        self.live.after_close(day)

    def session(self, i):
        d = self.d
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
        self.evening(i)

    def decision(self, day):
        for *_, b in self.journal.entries(kinds=("md_decision",)):
            if b["session"] == str(day):
                return b
        return None

    def orders_on(self, day):
        return sorted((o["symbol"], o["side"]) for o in self.broker.orders.values()
                      if datetime.fromisoformat(o["submitted_at"]).astimezone(T.NY).date() == day)


def _run(tmp_path, q, vol, confirm=False):
    logging.disable(logging.CRITICAL)
    try:
        x = T._stamped_store(tmp_path / "probe")[1].day(KD - 1)
        uni, _ = T._stamped_store(tmp_path, edit=_fall(q, vol, x))
        m, _ = dr.load_store(tmp_path, uni, "today", "2000-01-01", "2100-01-01")
        full = DailyData.from_market(m)
        h = _H(full, tmp_path, uni)
        T.sales_fill_at_once(h)  # as the paper account: the plan's buys wait for the room its sales make
        h.evening(I0 - 1)
        for i in range(I0, KD - 1):
            h.session(i)
        assert SYM in h.account.held(S.name)  # the precondition: the rule holds the falling stock
        if confirm:
            di.REAL_MOVES = tmp_path / "real_moves.csv"
            di.REAL_MOVES.write_text(f"key,date,note\n{SYM},{x},owner: real fall\n")
        for i in range(KD - 1, KD + 2):
            h.session(i)
        return h, full
    finally:
        logging.disable(logging.NOTSET)


@pytest.fixture
def _owner_file(monkeypatch, tmp_path):
    monkeypatch.setattr(di, "REAL_MOVES", tmp_path / "no_real_moves.csv")


def test_d6_2_a_heavy_real_fall_is_not_read_as_a_split_and_the_rule_decides_on_time(tmp_path, _owner_file):
    """22% down on 9x the shares (7x the dollar volume): a real fall. Tuesday's decision is taken, P24 is sold for
    its gap on Wednesday with the rest of the week's orders (before: no decision, all a week late)."""
    h, full = _run(tmp_path, 0.78, 9.0)
    dec = h.decision(full.day(KD))
    assert dec is not None and dec["target"] is not None
    sell = dict(dec["target"]["sell"])
    assert sell.get(SYM) == "gap"
    wed = h.orders_on(full.day(KD + 1))
    assert (SYM, "sell") in wed and any(side == "buy" for _, side in wed)
    assert not [b for *_, b in h.journal.entries(kinds=("md_decision_lost",))]


def test_d6_2_a_suspected_split_keeps_the_holding_and_the_rule_decides_the_rest(tmp_path, _owner_file):
    """22% down on normal volume (no witness either way): P24 is kept exactly as it is, the rule still decides the
    rest on Tuesday and its other orders go out on Wednesday; the event says so."""
    h, full = _run(tmp_path, 0.78, 1.0)
    dec = h.decision(full.day(KD))
    assert dec is not None and dec["target"] is not None
    f = dec["target"]["features"]
    assert SYM in f["kept_as_is"] and "split_not_applied" in f["kept_as_is"][SYM] and SYM in f["keep"]
    assert SYM not in dict(dec["target"]["sell"]) and dec["target"]["weights"][0] == [SYM, 1.0]
    wed = h.orders_on(full.day(KD + 1))
    assert wed and SYM not in {s for s, _ in wed}  # the other sales and buys of the week are sent on time
    assert SYM in h.account.held(S.name)
    kept = [b for k, b in h.events if k == "multi_day_held_kept"]
    assert kept and SYM in kept[0]["kept"]
    assert not [b for *_, b in h.journal.entries(kinds=("md_decision_lost",))]


def test_d6_2_the_owner_confirms_a_real_move_without_a_fake_split(tmp_path, monkeypatch):
    """The same quiet fall, confirmed by the owner in ingest/real_moves.csv: the rule judges P24 again (gap sale)."""
    monkeypatch.setattr(di, "REAL_MOVES", di.REAL_MOVES)  # restored after the test
    h, full = _run(tmp_path, 0.78, 1.0, confirm=True)
    dec = h.decision(full.day(KD))
    assert dec is not None and dict(dec["target"]["sell"]).get(SYM) == "gap"
    assert "kept_as_is" not in dec["target"]["features"]
    actions = pd.read_parquet(tmp_path / "daily" / "corporate_actions.parquet")
    assert not ((actions["key"] == SYM) & actions["type"].str.contains("split")).any()  # no fake split row


def _bars(c, v):
    d = pd.bdate_range("2026-01-05", periods=len(c))
    return pd.DataFrame({"date": d.date, "c": c, "v": v})


def test_d6_2_the_witness_reads_dollar_volume_and_alpacas_adjusted_series():
    c = np.r_[np.full(30, 100.0), 78.0]
    quiet, heavy = np.r_[np.full(30, 1e6), 1.1e6], np.r_[np.full(30, 1e6), 9e6]
    day = str(_bars(c, quiet)["date"].iloc[-1])
    assert di.split_witness(_bars(c, heavy), None, day, 0.78)[0] == "real"
    assert di.split_witness(_bars(c, quiet), None, day, 0.78)[0] == "unknown"
    b = _bars(np.r_[np.full(30, 100.0), 50.0], np.r_[np.full(30, 1e6), 2e6])  # a 2-for-1 split, dollar volume as before
    assert di.split_witness(b, None, str(b["date"].iloc[-1]), 0.5)[0] == "unknown"
    ref_split = pd.DataFrame({"date": b["date"], "c": b["c"] * np.r_[np.full(30, 0.5), 1.0], "v": 1e6})
    heavy_split = _bars(b["c"].to_numpy(), np.r_[np.full(30, 1e6), 9e6])
    assert di.split_witness(heavy_split, ref_split, str(b["date"].iloc[-1]), 0.5)[0] == "split"  # Alpaca says split
    ref_none = pd.DataFrame({"date": b["date"], "c": b["c"], "v": 1e6})
    kind, why = di.split_witness(heavy_split, ref_none, str(b["date"].iloc[-1]), 0.5)
    assert kind == "real" and "no split" in why


def test_d6_2_split_holds_on_the_store(tmp_path, monkeypatch):
    monkeypatch.setattr(di, "REAL_MOVES", tmp_path / "none.csv")
    x = T._stamped_store(tmp_path / "probe")[1].day(KD - 1)
    T._stamped_store(tmp_path / "a", edit=_fall(0.78, 9.0, x))
    T._stamped_store(tmp_path / "b", edit=_fall(0.78, 1.0, x))
    store_a, store_b = DailyStore(tmp_path / "a" / "daily"), DailyStore(tmp_path / "b" / "daily")
    assert di.split_holds(store_a, "2022-01-01", x, [SYM]) == {}
    held = di.split_holds(store_b, "2022-01-01", x, [SYM])
    assert list(held) == [SYM] and f"{SYM},{x} in ingest/real_moves.csv" in held[SYM] and len(held[SYM]) <= 200
    assert di.split_holds(store_b, "2022-01-01", x, [SYM], confirmed=frozenset({(SYM, str(x))})) == {}


def test_d6_2_the_shipped_owner_file_is_empty_and_readable():
    assert di.real_moves() == frozenset()
    assert di.REAL_MOVES.name == "real_moves.csv" and di.REAL_MOVES.exists()


def test_d6_2_kept_held_keeps_the_name_first_and_out_of_the_buys():
    from datetime import date

    tl = ld.TargetList("r", date(2026, 12, 23), {"A": 1.0, "Z": 1.0},
                       features={"keep": ["A"], "buy": ["Z", "K"], "sell": {"Q": "rank"}})
    out = ld.kept_held(tl, {"K": "K 2026-12-21 split_not_applied"})
    assert list(out.weights) == ["K", "A", "Z"] and out.features["keep"] == ["K", "A"]
    assert out.features["buy"] == ["Z"] and out.features["kept_as_is"] == {"K": "K 2026-12-21 split_not_applied"}
    assert ld.kept_held(tl, {}) is tl and ld.kept_held(None, {"K": "x"}) is None
