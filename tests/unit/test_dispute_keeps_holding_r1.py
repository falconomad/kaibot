"""R1-QUANT-1 (audit loop), the engine's part: a held stock whose split is in dispute is kept as it is, never sold for
the doubt, never bought; the owner's stop loss still sells it. The real StoreLoader, LiveDaily and SimBroker."""

from __future__ import annotations

import logging
from dataclasses import replace

import pytest
import test_live_daily as T
from test_d6_2_held_split_suspect import _H, I0, KD, S
from test_dispute_in_view_r1 import dispute
from test_profile_rules import prof

from kaibot.engine import daily_report as dr
from kaibot.engine import profile_rules as pr
from kaibot.engine.daily import DailyData

STOP = replace(S, stop_loss=0.02)


@pytest.fixture(autouse=True)
def _quiet():
    logging.disable(logging.CRITICAL)
    yield
    logging.disable(logging.NOTSET)


def _run(tmp_path, monkeypatch, sym=None, rule=S, edit=None, last=KD):
    uni, _ = T._stamped_store(tmp_path, edit=edit)
    m, _ = dr.load_store(tmp_path, uni, "today", "2000-01-01", "2100-01-01")
    full = DailyData.from_market(m)
    monkeypatch.setattr("test_d6_2_held_split_suspect.S", rule)
    h = _H(full, tmp_path, uni)
    T.sales_fill_at_once(h)
    h.evening(I0 - 1)
    for i in range(I0, last):
        h.session(i)
    if sym is not None:
        assert sym in h.account.held(rule.name)
        dispute(tmp_path / "daily", sym, full.day(last))
    h.session(last)
    h.session(last + 1)
    return h, full


def test_a_held_stock_in_dispute_is_kept_and_the_rest_is_decided(tmp_path, monkeypatch):
    h, full = _run(tmp_path / "a", monkeypatch)
    sym = h.decision(full.day(KD))["target"]["features"]["keep"][0]
    h, full = _run(tmp_path / "b", monkeypatch, sym)
    target = h.decision(full.day(KD))["target"]
    f = target["features"]
    assert list(f["kept_as_is"]) == [sym] and sym in f["keep"] and sym not in dict(target["sell"])
    assert sym not in f["buy"]
    sent = h.orders_on(full.day(KD + 1))
    assert sent and sym not in {s for s, _ in sent} and sym in h.account.held(S.name)
    assert sym in [b for k, b in h.events if k == "multi_day_held_kept"][0]["kept"]


def test_the_owners_stop_loss_still_sells_a_stock_in_dispute(tmp_path, monkeypatch):
    first, full = _run(tmp_path / "a", monkeypatch, rule=STOP)
    held = [s for s in first.decision(full.day(KD))["target"]["features"]["keep"]]
    sym, day = held[0], full.day(KD)

    def fall(s, df):  # 10% down on the evening of the decision: no split's size, the integrity gate lets it through
        if s == sym:
            later = (df["date"] >= day).to_numpy()
            for c in ("o", "h", "l", "c"):
                df.loc[later, c] *= 0.90
        return df

    h, full = _run(tmp_path / "b", monkeypatch, sym, rule=STOP, edit=fall)
    dec = h.decision(day)
    assert sym in dec["target"]["features"]["kept_as_is"] and dec["exits"] == {sym: "stop_loss"}
    assert "not_judged" not in dec
    assert (sym, "sell") in h.orders_on(full.day(KD + 1)) and sym not in h.account.held(STOP.name)


def test_a_stock_in_dispute_the_owner_put_on_the_never_hold_list_is_sold(tmp_path, monkeypatch):
    """NO-3 (audit loop): it was kept for the dispute, for as long as that lasted."""
    first, full = _run(tmp_path / "a", monkeypatch)
    sym, day = first.decision(full.day(KD))["target"]["features"]["keep"][0], full.day(KD)
    build, never = _H.build, prof({"universe_exclude": [sym]})

    def built(self):
        build(self)
        self.live.profile_view = lambda d: d if d.dates[-1].astype(object) < day else pr.profile_view(never, d)

    monkeypatch.setattr(_H, "build", built)
    h, _ = _run(tmp_path / "b", monkeypatch, sym)
    target = h.decision(day)["target"]
    assert sym in dict(target["sell"]) and "kept_as_is" not in target["features"]
    assert (sym, "sell") in h.orders_on(full.day(KD + 1)) and sym not in h.account.held(S.name)
